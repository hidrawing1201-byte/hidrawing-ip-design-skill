import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "hidrawing-ip-design" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import project
import build_delivery


def compound_signature_fixture():
    """Transport-validator fixture, not a claim that this stub is a rendered DOC."""
    content = bytearray(1024)
    content[:8] = bytes.fromhex("d0cf11e0a1b11ae1")
    label = "WordDocument".encode("utf-16le")
    content[512:512+len(label)] = label
    return bytes(content)


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name) / "work"
        project.init_project(self.root, "原创 Fixture", "One synthetic board; no copied third-party assets", {"required_deliverables": ["board-1"]}, 1)
        (self.root / "outputs").mkdir()
        Image.new("RGB", (24, 32), "#3877b1").save(self.root / "outputs/board.png")
        project.record_asset(self.root, "outputs/board.png", "board-1", "board", status="accepted", deliverable=True,
                             review_evidence="The actual 24×32 fixture pixels were checked", actual_prompt='Actual prompt <not invented> & "quotes"\n第二行')
        project.record_stage(self.root, "analysis", "completed", "Observed simple blue rectangle; no historical attribution invented", ["board-1"])
        project.record_qa(self.root, "board-1", "image_count", "pass", "One actual picture is visible", expected_count=1, observed_count=1)
        self.addCleanup(self.temporary.cleanup)

    def test_default_docx_is_readable_and_contains_real_prompt_qa_and_verified_bundle(self):
        from docx import Document
        # Unselected local notes and credentials must never be discovered or packaged.
        (self.root / ".env").write_text("FAKE_SECRET_DO_NOT_PACKAGE=fixture", encoding="utf-8")
        result = build_delivery.build_delivery(self.root)
        self.assertFalse(result["legacy_doc"])
        self.assertFalse((self.root / "delivery/analysis-prompts.doc").exists())
        docx = (self.root / "delivery/analysis-prompts.docx").read_bytes()
        document = Document(io.BytesIO(docx))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        self.assertIn('Actual prompt <not invented> & "quotes"\n第二行', text)
        self.assertIn("One actual picture is visible", text)
        self.assertIn("Observed simple blue rectangle", text)
        self.assertNotIn(str(self.root), text)
        with zipfile.ZipFile(self.root / "delivery/delivery.zip") as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()), {"outputs/board.png", "delivery/analysis-prompts.docx", "manifest.json"})
            self.assertEqual(archive.read("delivery/analysis-prompts.docx"), docx)
            self.assertEqual(archive.read("outputs/board.png"), (self.root / "outputs/board.png").read_bytes())
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual({entry["origin"] for entry in manifest["files"]}, {"accepted-asset", "generated-record"})
            self.assertNotIn("FAKE_SECRET", archive.read("manifest.json").decode())

    def test_repeated_delivery_reuses_unchanged_records_and_detects_modified_output(self):
        first = build_delivery.build_delivery(self.root)
        paths = {entry["path"]: entry["sha256"] for entry in first["outputs"]}
        second = build_delivery.build_delivery(self.root)
        self.assertTrue(second["unchanged"])
        self.assertEqual(paths, {entry["path"]: entry["sha256"] for entry in second["outputs"]})
        (self.root / "delivery/analysis-prompts.docx").write_bytes(b"interrupted partial write")
        repaired = build_delivery.build_delivery(self.root)
        self.assertFalse(repaired["unchanged"])
        self.assertEqual(paths, {entry["path"]: entry["sha256"] for entry in repaired["outputs"]})
        project.record_stage(self.root, "analysis", "completed", "A revised actual analysis note", ["board-1"])
        changed = build_delivery.build_delivery(self.root)
        self.assertNotEqual(first["input_sha256"], changed["input_sha256"])
        self.assertEqual(project.file_digest(self.root / "outputs/board.png")["sha256"], project.load_project(self.root)["assets"][0]["sha256"])

    def test_empty_or_modified_receipt_cannot_claim_missing_delivery_is_complete(self):
        result = build_delivery.build_delivery(self.root)
        receipt = self.root / "delivery/delivery-receipt.json"
        value = json.loads(receipt.read_text(encoding="utf-8"))
        value["outputs"] = []
        receipt.write_text(json.dumps(value), encoding="utf-8")
        (self.root / "delivery/delivery.zip").unlink()
        rebuilt = build_delivery.build_delivery(self.root)
        self.assertFalse(rebuilt["unchanged"])
        self.assertEqual(result["manifest_content_sha256"], rebuilt["manifest_content_sha256"])
        self.assertTrue((self.root / "delivery/delivery.zip").is_file())

    def test_missing_legacy_capability_is_explicit_and_never_renames_docx(self):
        with mock.patch.object(build_delivery.shutil, "which", return_value=None):
            with self.assertRaisesRegex(build_delivery.CapabilityError, "soffice is unavailable"):
                build_delivery.build_delivery(self.root, legacy_doc=True)
        self.assertFalse((self.root / "delivery/analysis-prompts.doc").exists())
        self.assertFalse((self.root / "delivery/analysis-prompts.docx").exists())

    def test_office_profile_cache_and_environment_are_isolated_inside_the_work_project(self):
        observed = {}
        def fake_converter(command, **kwargs):
            observed.update(kwargs)
            output = Path(command[command.index("--outdir") + 1]) / "analysis-prompts.doc"
            output.write_bytes(compound_signature_fixture())
        with mock.patch.dict(os.environ, {"FAKE_PROVIDER_API_KEY": "must-not-be-forwarded"}), mock.patch.object(build_delivery.subprocess, "run", side_effect=fake_converter):
            content = build_delivery.convert_legacy_doc(self.root, b"local test transport fixture", executable="public-soffice-test-command")
        self.assertEqual(content, compound_signature_fixture())
        self.assertNotIn("FAKE_PROVIDER_API_KEY", observed["env"])
        for key in ["HOME", "USERPROFILE", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "TMPDIR", "TMP", "TEMP"]:
                Path(observed["env"][key]).resolve().relative_to(self.root.resolve())
        self.assertEqual(list(self.root.glob(".legacy-doc-*")), [])

    def test_legacy_conversion_rejects_renamed_docx_before_publishing_any_output(self):
        with self.assertRaisesRegex(build_delivery.CapabilityError, "Renaming DOCX"):
            build_delivery.build_delivery(self.root, legacy_doc=True, converter=lambda _root, docx: docx)
        self.assertFalse((self.root / "delivery/analysis-prompts.doc").exists())
        self.assertFalse((self.root / "delivery/analysis-prompts.docx").exists())
        with self.assertRaises(build_delivery.CapabilityError):
            build_delivery.validate_word97(b"This is text, not a Word 97 document")

    def test_completed_legacy_outputs_are_reused_without_calling_a_converter_again(self):
        converter = mock.Mock(return_value=compound_signature_fixture())
        first = build_delivery.build_delivery(self.root, legacy_doc=True, converter=converter)
        with mock.patch.object(build_delivery.shutil, "which", return_value=None):
            second = build_delivery.build_delivery(self.root, legacy_doc=True, converter=converter)
        self.assertTrue(second["unchanged"])
        self.assertEqual(converter.call_count, 1)
        self.assertTrue(any(entry["path"].endswith(".doc") for entry in first["outputs"]))
        with zipfile.ZipFile(self.root / "delivery/delivery.zip") as archive:
            self.assertEqual(archive.read("delivery/analysis-prompts.doc"), compound_signature_fixture())

    def test_external_output_paths_and_recorded_outputs_are_not_overwritten(self):
        for output in ["../escape", "/tmp/escape", "C:\\private\\escape"]:
            with self.assertRaises(project.ProjectError):
                build_delivery.build_delivery(self.root, output)
        build_delivery.build_delivery(self.root)
        existing = self.root / "delivery/analysis-prompts.docx"
        digest = hashlib.sha256(existing.read_bytes()).hexdigest()
        project.record_asset(self.root, "delivery/analysis-prompts.docx", "report", "document", status="accepted", review_evidence="Report text reviewed")
        with self.assertRaisesRegex(project.ProjectError, "overwrite a recorded artifact"):
            build_delivery.build_delivery(self.root)
        self.assertEqual(hashlib.sha256(existing.read_bytes()).hexdigest(), digest)

    def test_report_retains_all_prompt_versions_and_statuses_without_packaging_unselected_pixels(self):
        from docx import Document
        original_prompt = project.load_project(self.root)["assets"][0]["actual_prompt"]
        project.record_asset(self.root, "outputs/board.png", "board-1", "board", status="rejected")
        for filename, status, prompt in [("board-v2.png", "rejected", "Actual failed second attempt prompt"),
                                         ("board-v3.png", "accepted", "Actual final third attempt prompt")]:
            Image.new("RGB", (24, 32), "#78a999").save(self.root / "outputs" / filename)
            project.record_asset(self.root, "outputs/" + filename, "board-1", "board", status=status, deliverable=status == "accepted",
                                 review_evidence="The actual final image was reviewed" if status == "accepted" else "", actual_prompt=prompt)
        Image.new("RGB", (10, 10), "#881122").save(self.root / "outputs/unselected.png")
        project.record_asset(self.root, "outputs/unselected.png", "unused", "module", status="draft", actual_prompt="Actual unselected draft prompt")
        project.record_qa(self.root, "board-1", "image_count", "pass", "One actual final picture checked", expected_count=1, observed_count=1)
        build_delivery.build_delivery(self.root)
        docx = (self.root / "delivery/analysis-prompts.docx").read_bytes()
        text = "\n".join(paragraph.text for paragraph in Document(io.BytesIO(docx)).paragraphs)
        for prompt in [original_prompt, "Actual failed second attempt prompt", "Actual final third attempt prompt", "Actual unselected draft prompt"]:
            self.assertIn(prompt, text)
        for heading in ["board-1 v1 — rejected", "board-1 v2 — rejected", "board-1 v3 — accepted", "unused v1 — draft"]:
            self.assertIn(heading, text)
        with zipfile.ZipFile(io.BytesIO(docx)) as document:
            self.assertFalse(any(name.startswith("word/media/") for name in document.namelist()))
        with zipfile.ZipFile(self.root / "delivery/delivery.zip") as archive:
            self.assertEqual(set(archive.namelist()), {"outputs/board-v3.png", "delivery/analysis-prompts.docx", "manifest.json"})

    def test_report_writes_cannot_overwrite_a_prompt_or_current_scope_file(self):
        blocked = self.root / "blocked"
        blocked.mkdir()
        prompt = blocked / "analysis-prompts.docx"
        prompt.write_text("A preserved actual prompt source", encoding="utf-8")
        project.record_asset(self.root, "outputs/board.png", "board-1", "board", status="accepted", deliverable=True,
                             review_evidence="The same final image remains accepted", prompt_path="blocked/analysis-prompts.docx")
        ledger_before = (self.root / "project.json").read_bytes()
        with self.assertRaisesRegex(project.ProjectError, "overwrite"):
            build_delivery.build_delivery(self.root, "blocked")
        self.assertEqual(prompt.read_text(encoding="utf-8"), "A preserved actual prompt source")
        self.assertEqual((self.root / "project.json").read_bytes(), ledger_before)
        scoped = self.root / "scoped"
        scoped.mkdir()
        scope_file = scoped / "delivery-receipt.json"
        scope = project.load_project(self.root)["scope"]
        scope_file.write_text(json.dumps(scope), encoding="utf-8")
        project.record_settings(self.root, scope=scope, scope_path="scoped/delivery-receipt.json")
        before = scope_file.read_bytes()
        with self.assertRaisesRegex(project.ProjectError, "overwrite"):
            build_delivery.build_delivery(self.root, "scoped")
        self.assertEqual(scope_file.read_bytes(), before)
        self.assertFalse((scoped / "analysis-prompts.docx").exists())

    def test_a_newly_registered_competing_draft_is_preserved_before_report_publication(self):
        real_builder = build_delivery.build_docx
        competing = self.root / "race/analysis-prompts.docx"
        retained = {}
        def concurrent_registration(state):
            generated = real_builder(state)
            competing.parent.mkdir()
            retained["bytes"] = real_builder({**state, "name": "Competing user's retained draft"})
            competing.write_bytes(retained["bytes"])
            project.record_asset(self.root, "race/analysis-prompts.docx", "competing-draft", "document", status="draft")
            return generated
        with mock.patch.object(build_delivery, "build_docx", side_effect=concurrent_registration):
            with self.assertRaisesRegex(project.ProjectError, "records changed"):
                build_delivery.build_delivery(self.root, "race")
        self.assertEqual(competing.read_bytes(), retained["bytes"])
        self.assertFalse((self.root / "race/delivery.zip").exists())
        self.assertEqual(project.load_project(self.root)["assets"][-1]["sha256"], hashlib.sha256(retained["bytes"]).hexdigest())

    @unittest.skipUnless(shutil.which("soffice"), "LibreOffice is optional and not installed on PATH")
    def test_real_local_soffice_produces_a_word97_signature(self):
        result = build_delivery.build_delivery(self.root, "legacy-real", legacy_doc=True)
        content = (self.root / "legacy-real/analysis-prompts.doc").read_bytes()
        build_delivery.validate_word97(content)
        self.assertEqual(content[:8], bytes.fromhex("d0cf11e0a1b11ae1"))
        self.assertTrue(result["legacy_doc"])


if __name__ == "__main__":
    unittest.main()
