from concurrent.futures import ThreadPoolExecutor
import hashlib
import copy
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
import zlib

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "hidrawing-ip-design" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import project


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve() / "private-work"
        project.init_project(self.root, "Synthetic design", "A clearly scoped synthetic board", {"board_count": 1}, 2)
        self.addCleanup(self.temporary.cleanup)

    def image(self, name="assets/master.png", color="#5588bb"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (40, 60), color).save(path)
        return name

    def accept(self, name="assets/master.png", asset_id="master", **kwargs):
        return project.record_asset(self.root, self.image(name), asset_id, "board", status="accepted", deliverable=True,
                                    review_evidence="The synthetic rectangle and expected dimensions were actually inspected.", **kwargs)

    def test_resume_retains_completed_images_and_job_budget_after_an_isolated_stage_failure(self):
        project.record_job(self.root, "job-1", "reserved")
        project.record_job(self.root, "job-1", "submitted")
        asset = self.accept(job_id="job-1", actual_prompt="Actual fixture prompt, not an output substitute")
        project.record_job(self.root, "job-1", "completed")
        project.record_stage(self.root, "assets", "completed", "Existing master pixels checked", ["master"])
        project.record_stage(self.root, "layout", "failed", "A missing local font stopped only layout")
        reloaded = project.load_project(self.root)
        self.assertEqual(reloaded["assets"][0]["sha256"], asset["sha256"])
        self.assertEqual(reloaded["assets"][0]["actual_prompt"], "Actual fixture prompt, not an output substitute")
        self.assertEqual(project.budget_summary(reloaded)["reserved_or_spent"], 1)
        self.assertEqual(reloaded["stages"]["assets"]["status"], "completed")
        self.assertEqual(reloaded["stages"]["layout"]["status"], "failed")
        before = (self.root / "project.json").read_bytes()
        project.record_job(self.root, "job-1", "completed")
        self.assertEqual(before, (self.root / "project.json").read_bytes())
        self.assertEqual(project.init_project(self.root, "Do not reset", max_image_jobs=999)["project_id"], reloaded["project_id"])

    def test_budget_does_not_release_unknown_or_failed_submissions_or_reset_completed_jobs(self):
        project.record_job(self.root, "job-1", "reserved")
        project.record_job(self.root, "job-1", "submitted")
        project.record_job(self.root, "job-1", "unknown", note="Submission response interrupted; reconcile this ID")
        project.record_job(self.root, "job-2", "reserved")
        project.record_job(self.root, "job-2", "failed")
        with self.assertRaisesRegex(project.ProjectError, "budget exhausted"):
            project.record_job(self.root, "job-3", "reserved")
        with self.assertRaises(project.ProjectError):
            project.record_job(self.root, "job-1", "reserved")
        with self.assertRaises(project.ProjectError):
            project.record_job(self.root, "job-2", "submitted")
        self.assertEqual(project.budget_summary(project.load_project(self.root))["remaining"], 0)

    def test_only_a_cancelled_unsubmitted_reservation_releases_its_units(self):
        project.record_job(self.root, "unused", "reserved", units=2)
        project.record_job(self.root, "unused", "cancelled", units=2)
        self.assertEqual(project.budget_summary(project.load_project(self.root))["remaining"], 2)
        project.record_job(self.root, "sent", "reserved")
        project.record_job(self.root, "sent", "submitted")
        project.record_job(self.root, "sent", "cancelled")
        self.assertEqual(project.budget_summary(project.load_project(self.root))["remaining"], 1)

    def test_an_output_recovered_before_the_submit_record_cannot_be_refunded_as_unused(self):
        project.record_job(self.root, "recovered", "reserved")
        self.accept(job_id="recovered")
        with self.assertRaisesRegex(project.ProjectError, "actual output is already linked"):
            project.record_job(self.root, "recovered", "cancelled")
        project.record_job(self.root, "unused", "reserved")
        project.record_job(self.root, "unused", "cancelled")
        with self.assertRaisesRegex(project.ProjectError, "cancelled reservation"):
            project.record_asset(self.root, self.image("assets/another.png"), "another", "module", job_id="unused")

    def test_atomic_failure_keeps_valid_previous_json_and_releases_the_os_lock(self):
        before = (self.root / "project.json").read_bytes()
        with mock.patch.object(project.os, "replace", side_effect=OSError("simulated interruption")):
            with self.assertRaises(OSError):
                project.record_stage(self.root, "qa", "running", "Checking actual pixels")
        self.assertEqual((self.root / "project.json").read_bytes(), before)
        self.assertEqual(list(self.root.glob(".atomic-*")), [])
        project.record_stage(self.root, "qa", "completed", "Retry after interruption saved correctly")
        self.assertEqual(project.load_project(self.root)["stages"]["qa"]["status"], "completed")

    def test_concurrent_stage_records_do_not_lose_each_others_updates(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda number: project.record_stage(self.root, f"stage-{number}", "completed", f"Actual evidence {number}"), range(8)))
        self.assertEqual(len(project.load_project(self.root)["stages"]), 8)

    def test_hash_changes_are_detected_and_new_versions_keep_independent_acceptance(self):
        first = self.accept()
        project.record_asset(self.root, first["path"], "master", "board", status="accepted", deliverable=True,
                             review_evidence="The synthetic rectangle and expected dimensions were actually inspected.")
        self.assertEqual(len(project.load_project(self.root)["assets"]), 1)
        self.image(first["path"], "#ee8866")
        self.assertFalse(project.check_project(self.root)["ok"])
        with self.assertRaises(project.ProjectError):
            project.record_asset(self.root, first["path"], "master", "board", version=1)
        with self.assertRaises(project.ProjectError):
            project.bundle_project(self.root)
        second_path = self.image("assets/master-v2.png", "#ee8866")
        second = project.record_asset(self.root, second_path, "master", "board", status="accepted", deliverable=True, review_evidence="New pixels actually reviewed")
        self.assertEqual(second["version"], 2)
        self.assertTrue(project.check_project(self.root)["ok"])
        self.assertFalse(project.check_project(self.root, all_versions=True)["ok"])

    def test_requirements_change_needs_rechecking_existing_bytes_without_recreating_an_image(self):
        asset = self.accept(actual_prompt="Keep this actual prompt")
        project.record_settings(self.root, requirements="A changed but reusable design scope")
        with self.assertRaisesRegex(project.ProjectError, "Requirements or scope changed"):
            project.bundle_project(self.root)
        project.record_asset(self.root, asset["path"], asset["id"], "board", status="accepted", review_evidence="Existing pixels meet the revised scope")
        self.assertEqual(len(project.load_project(self.root)["assets"]), 1)
        self.assertEqual(project.load_project(self.root)["assets"][0]["actual_prompt"], "Keep this actual prompt")
        self.assertTrue(project.check_project(self.root)["ok"])

    def test_prompt_text_and_fake_pdf_cannot_be_recorded_as_generated_images(self):
        for name, content in [("prompt.txt", b"A wonderful character"), ("fake.png", b"Draw a character"), ("fake.pdf", b"%PDF-1.7\nA prompt is not a PDF")]:
            (self.root / name).write_bytes(content)
            with self.assertRaises(project.ProjectError):
                project.record_asset(self.root, name, "fake", "board")
        self.assertEqual(project.load_project(self.root)["assets"], [])

    def test_portable_paths_reject_external_files_and_symlink_escapes(self):
        for name in ["../outside.png", "/tmp/private.png", "C:\\Users\\private.png", "C:relative.png", "\\\\host\\share\\secret.png", ".env", "secrets/private.key"]:
            with self.assertRaises(project.ProjectError, msg=name):
                project.relative_path(name)
        self.assertEqual(project.relative_path("assets\\source.png"), "assets/source.png")
        outside = Path(self.temporary.name) / "outside.png"
        Image.new("RGB", (10, 10), "red").save(outside)
        try:
            (self.root / "escape.png").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("This account cannot create symlinks")
        with self.assertRaises(project.ProjectError):
            project.record_asset(self.root, "escape.png", "escape", "master")

    def test_bundle_preserves_directory_bytes_sha_crc_and_is_idempotent_without_host_paths(self):
        with mock.patch.object(socket, "create_connection", side_effect=AssertionError("No network is allowed")):
            self.accept()
            logo_path = self.image("originals/logo.png", "#119944")
            original = (self.root / logo_path).read_bytes()
            project.record_asset(self.root, logo_path, "official", "official-logo", status="accepted", deliverable=True, review_evidence="Original bytes and visible logo checked")
            draft = self.image("drafts/rejected.png", "black")
            project.record_asset(self.root, draft, "draft", "module", status="rejected")
            first = project.bundle_project(self.root)
            before = (self.root / first["path"]).stat().st_mtime_ns
            second = project.bundle_project(self.root)
        self.assertTrue(second["unchanged"])
        self.assertEqual(first["sha256"], second["sha256"])
        self.assertEqual(before, (self.root / first["path"]).stat().st_mtime_ns)
        with zipfile.ZipFile(self.root / first["path"]) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()), {"assets/master.png", "originals/logo.png", "manifest.json"})
            self.assertEqual(archive.read("originals/logo.png"), original)
            manifest_bytes = archive.read("manifest.json")
            self.assertNotIn(str(self.root).encode(), manifest_bytes)
            for entry in json.loads(manifest_bytes)["files"]:
                content = archive.read(entry["path"])
                self.assertEqual(entry["sha256"], hashlib.sha256(content).hexdigest())
                self.assertEqual(entry["crc32"], f"{zlib.crc32(content) & 0xffffffff:08x}")

    def test_unconfirmed_qa_and_missing_required_deliverables_block_only_the_relevant_output(self):
        self.accept()
        with self.assertRaises(project.ProjectError):
            project.record_qa(self.root, "master", "image_count", "pass", "Only one visible", expected_count=2, observed_count=1)
        project.record_qa(self.root, "master", "occlusion", "uncertain", "The lower edge is not readable")
        with self.assertRaisesRegex(project.ProjectError, "Unresolved"):
            project.bundle_project(self.root)
        project.record_qa(self.root, "master", "occlusion", "pass", "Actual edge now inspected")
        project.record_settings(self.root, scope={"required_deliverables": ["missing-board"]})
        with self.assertRaisesRegex(project.ProjectError, "Required deliverables"):
            project.bundle_project(self.root)

    def test_cli_bundle_never_overwrites_ledger_any_asset_version_prompts_or_active_inputs(self):
        self.accept()
        for name, asset_id, status in [("draft.bin", "draft-data", "draft"), ("rejected.bin", "rejected-data", "rejected"),
                                       ("historical.bin", "history", "draft"), ("current.bin", "history", "rejected")]:
            (self.root / name).write_bytes(("Preserve " + name).encode())
            project.record_asset(self.root, name, asset_id, "other", status=status)
        (self.root / "prompts").mkdir()
        (self.root / "prompts/actual.txt").write_text("Actual recorded prompt", encoding="utf-8")
        project.record_asset(self.root, "assets/master.png", "master", "board", status="accepted", deliverable=True,
                             review_evidence="Actual fixture unchanged", prompt_path="prompts/actual.txt")
        state = project.load_project(self.root)
        (self.root / "brief.txt").write_text(state["requirements"], encoding="utf-8")
        (self.root / "scope.json").write_text(json.dumps(state["scope"]), encoding="utf-8")
        settings = subprocess.run([sys.executable, str(SCRIPTS / "project.py"), "record", "--project", str(self.root),
                                   "--requirements-file", "brief.txt", "--scope-file", "scope.json"], capture_output=True, text=True)
        self.assertEqual(settings.returncode, 0, settings.stdout + settings.stderr)
        self.assertEqual(project.load_project(self.root)["input_files"], {"requirements": "brief.txt", "scope": "scope.json"})
        protected = ["project.json", ".project.lock", "assets/master.png", "draft.bin", "rejected.bin", "historical.bin", "current.bin",
                     "prompts/actual.txt", "brief.txt", "scope.json"]
        before = {name: (self.root / name).read_bytes() for name in protected}
        for output in protected:
            with self.subTest(output=output):
                result = subprocess.run([sys.executable, str(SCRIPTS / "project.py"), "bundle", "--project", str(self.root), "--output", output],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("overwrite", json.loads(result.stdout)["error"])
                self.assertEqual({name: (self.root / name).read_bytes() for name in protected}, before)

    def test_initial_input_paths_and_existing_internal_bookkeeping_are_protected_without_banning_user_directories(self):
        other = self.root.parent / "tracked-inputs"
        other.mkdir()
        (other / "brief.txt").write_text("The actual current brief", encoding="utf-8")
        (other / "scope.json").write_text("{}", encoding="utf-8")
        result = subprocess.run([sys.executable, str(SCRIPTS / "project.py"), "init", "--project", str(other), "--name", "Tracked",
                                 "--requirements-file", "brief.txt", "--scope-file", "scope.json"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(project.load_project(other)["input_files"], {"requirements": "brief.txt", "scope": "scope.json"})
        self.accept()
        for name in ["delivery/delivery-receipt.json", "proofs/lettering-manifest.json", "boards/board-manifest.json", ".atomic-abcdefgh"]:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"Existing recovery bookkeeping")
            with self.assertRaisesRegex(project.ProjectError, "overwrite"):
                project.bundle_project(self.root, name)
            if name.endswith(("lettering-manifest.json", "board-manifest.json")):
                with self.assertRaisesRegex(project.ProjectError, "overwrite"):
                    project.assert_output_allowed(self.root, name, project.load_project(self.root), allow_metadata_write=True)
            self.assertEqual(path.read_bytes(), b"Existing recovery bookkeeping")
        # These are ordinary user output folders, not active Office work areas.
        for directory in [".bundle-reports", ".atomic-artwork", ".legacy-doc-design-notes"]:
            (self.root / directory).mkdir()
            bundled = project.bundle_project(self.root, f"{directory}/final.zip")
            self.assertTrue((self.root / bundled["path"]).is_file())
        active = self.root / ".legacy-doc-active"
        (active / "converted").mkdir(parents=True)
        (active / "analysis-prompts.docx").write_bytes(b"Office conversion in progress")
        with self.assertRaisesRegex(project.ProjectError, "active Office"):
            project.bundle_project(self.root, ".legacy-doc-active/converted/output.zip")

    def test_real_rendered_lettering_geometry_can_be_recorded_and_delivered_but_prompt_json_cannot(self):
        from render_lettering import render_lettering
        design = {"schema_version": 1, "id": "fixture-title", "theme": "Synthetic upright glyph", "provenance": "original-paths",
                  "skeleton_description": "One filled upright stem", "theme_basis": "Self-created test geometry",
                  "runs": [{"id": "en", "language": "en", "text": "I", "view_box": [0, 0, 100, 100], "grid": {"step": 10, "baseline": 80},
                            "glyphs": [{"character": "I", "path": "M10 10H25V80H10Z", "advance": 30, "baseline": 80, "frame": [10, 10, 15, 70]}]}]}
        source = self.root / "geometry.json"
        source.write_text(json.dumps(design), encoding="utf-8")
        manifest = render_lettering(source, self.root / "proofs", rasterizer="none")
        geometry = next(artifact for artifact in manifest["artifacts"] if artifact["path"].endswith("-geometry.json"))
        name = "proofs/" + geometry["path"]
        original = (self.root / name).read_bytes()
        record = project.record_asset(self.root, name, "title-geometry", geometry["role"], status="accepted", deliverable=True,
                                      review_evidence="Actual filled stem, bounds, baseline and construction coordinates checked")
        self.assertEqual(record["media_type"], "application/json")
        self.assertEqual(record["metadata"]["kind"], "lettering-geometry")
        self.assertEqual(record["metadata"]["glyphs"], 1)
        self.assertEqual((self.root / name).read_bytes(), original)
        archive = project.bundle_project(self.root)
        with zipfile.ZipFile(self.root / archive["path"]) as result:
            self.assertEqual(result.read(name), original)
        invalid = [{"prompt": "Draw a custom title"}, {**design, "provenance": "font-derived"}]
        malformed_frame = copy.deepcopy(design)
        malformed_frame["runs"][0]["glyphs"][0]["frame"] = [0, 0, 1, 1]
        invalid.append(malformed_frame)
        open_path = copy.deepcopy(design)
        open_path["runs"][0]["glyphs"][0]["path"] = "M10 10L20 20"
        invalid.append(open_path)
        for index, payload in enumerate(invalid):
            name = f"bad-geometry-{index}.json"
            (self.root / name).write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(project.ProjectError, "validated actual glyph"):
                project.record_asset(self.root, name, f"bad-{index}", "lettering")


if __name__ == "__main__":
    unittest.main()
