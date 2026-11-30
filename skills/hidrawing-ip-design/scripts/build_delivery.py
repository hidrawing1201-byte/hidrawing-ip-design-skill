#!/usr/bin/env python3
"""Build a local DOCX design record and a verified ZIP of accepted deliverables."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from project import (ProjectError, accepted_deliverables, assert_output_allowed, atomic_bytes, budget_summary, bundle_project,
                     file_digest, inside, json_bytes, latest_assets, load_project, project_lock, relative_path)


class CapabilityError(ProjectError):
    pass


def word_text(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)
    return "".join(f"\\u{ord(character):04x}" if ord(character) < 32 and character not in "\t\n\r" else character for character in text)


def normalized_docx(content: bytes) -> bytes:
    """Fixed ZIP metadata makes the same report byte-for-byte repeatable."""
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(content)) as source, zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as target:
        for name in sorted(source.namelist()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, source.read(name))
    result = output.getvalue()
    with zipfile.ZipFile(io.BytesIO(result)) as archive:
        if archive.testzip() or "word/document.xml" not in archive.namelist():
            raise ProjectError("The generated DOCX failed OOXML/CRC verification.")
    return result


def build_docx(state: dict) -> bytes:
    try:
        from docx import Document
        from docx.shared import Inches, Pt
    except ImportError as exc:
        raise CapabilityError("python-docx is required for the analysis document; install the public requirements first.") from exc
    document = Document()
    section = document.sections[0]
    section.top_margin = section.bottom_margin = Inches(0.7)
    section.left_margin = section.right_margin = Inches(0.75)
    normal = document.styles["Normal"]
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15
    document.core_properties.title = word_text(state["name"] + " — Design record")
    document.core_properties.author = "Project design team"
    created = datetime.fromisoformat(state["created_at"]).astimezone(timezone.utc).replace(tzinfo=None)
    document.core_properties.created = document.core_properties.modified = created

    def paragraph(value):
        document.add_paragraph(word_text(value))

    def heading(value):
        document.add_heading(value, level=1)

    document.add_heading(word_text(state["name"]), level=0)
    paragraph("Design analysis, actual recorded prompts and QA")
    paragraph(f"Project ID: {state['project_id']}")
    paragraph("This report uses the saved local records. Missing evidence stays missing; prompts are not proof that images were produced. Control characters, if present, appear as visible \\u escapes.")
    heading("1. Requirements and agreed scope")
    paragraph(state.get("requirements") or "No requirements text was recorded.")
    paragraph(state["scope"])
    paragraph(f"Requirements revision: {state['requirements_revision']}")
    heading("2. Analysis, decisions and stage records")
    if not state["stages"]:
        paragraph("No stage analysis was recorded.")
    for stage, value in sorted(state["stages"].items()):
        document.add_heading(word_text(f"{stage} — {value['status']}"), level=2)
        paragraph(value["note"])
        if value.get("asset_ids"):
            paragraph("Recorded evidence assets: " + ", ".join(value["asset_ids"]))
    heading("3. Actual output inventory and original-byte hashes")
    table = document.add_table(rows=1, cols=4)
    table.style = "Light Shading Accent 1"
    for cell, label in zip(table.rows[0].cells, ["Asset / version", "Role / state", "Relative file", "SHA-256"]):
        cell.text = label
    assets = sorted(latest_assets(state), key=lambda asset: asset["id"])
    history = sorted(state["assets"], key=lambda asset: (asset["id"], asset["version"]))
    for asset in assets:
        cells = table.add_row().cells
        values = [f"{asset['id']} v{asset['version']}", f"{asset['role']} / {asset['status']}", "\n".join(asset["path"][index:index+24] for index in range(0, len(asset["path"]), 24)),
                  "\n".join(asset["sha256"][index:index+16] for index in range(0, 64, 16))]
        for cell, value in zip(cells, values):
            cell.text = word_text(value)
    paragraph("Original logos retain their recorded bytes. A generated concept is not evidence of a manufactured product. Print DPI does not create detail absent from source pixels.")
    heading("4. Actual recorded prompts — all versions")
    paragraph("Prompt history includes recorded draft and rejected versions. Their image bytes are not included unless that version independently qualifies for delivery.")
    for asset in history:
        document.add_heading(word_text(f"{asset['id']} v{asset['version']} — {asset['status']}"), level=2)
        paragraph(f"Recorded artifact: {asset['path']}; role: {asset['role']}")
        paragraph(asset["actual_prompt"] if "actual_prompt" in asset else "No actual prompt was recorded for this version; no replacement was invented.")
    if not any("actual_prompt" in asset for asset in history):
        paragraph("No actual prompt text was recorded; target descriptions were not substituted for it.")
    heading("5. QA and byte-bound acceptance evidence")
    for asset in assets:
        if asset.get("review"):
            paragraph(f"{asset['id']} v{asset['version']} — {asset['status']}")
            paragraph(asset["review"]["evidence"])
    for qa in state["qa"]:
        paragraph(f"{qa['target_id']} v{qa['version']} / {qa['axis']}: {qa['status']}")
        if "expected_count" in qa or "observed_count" in qa:
            paragraph(f"Planned: {qa.get('expected_count', 'not recorded')}; actually observed: {qa.get('observed_count', 'not confirmed')}")
        paragraph(qa["evidence"])
    if not state["qa"]:
        paragraph("No separate structured QA axes were recorded. Asset acceptance evidence is listed above.")
    heading("6. Image-job budget and interruption ledger")
    paragraph(budget_summary(state))
    heading("7. Delivery contents")
    paragraph("The ZIP selects only the latest accepted assets explicitly marked deliverable. Drafts, rejected attempts and unrelated work files are excluded. This generated report is included as a generated record and is not labeled as an independently reviewed design image.")
    paragraph("manifest.json lists each packaged relative path, SHA-256, byte length and ZIP CRC. The manifest does not include an absolute workstation directory or credentials.")
    output = io.BytesIO()
    document.save(output)
    return normalized_docx(output.getvalue())


def validate_word97(content: bytes) -> None:
    if len(content) < 512 or content[:8] != bytes.fromhex("d0cf11e0a1b11ae1") or "WordDocument".encode("utf-16le") not in content:
        raise CapabilityError("Legacy DOC conversion did not produce a Word 97 compound document. Renaming DOCX or text to .doc is not supported.")


def convert_legacy_doc(project: Path | str, docx: bytes, executable: str | None = None) -> bytes:
    command = executable or shutil.which("soffice")
    if not command:
        raise CapabilityError("LibreOffice soffice is unavailable. DOCX is supported; --legacy-doc requires a real Word 97 conversion capability.")
    root = Path(project).resolve()
    # The explicit profile and every intermediate file stay inside the work project.
    with tempfile.TemporaryDirectory(prefix=".legacy-doc-", dir=root) as directory:
        temporary = Path(directory)
        source = temporary / "analysis-prompts.docx"
        source.write_bytes(docx)
        converted = temporary / "converted"
        converted.mkdir()
        # Forward only public executable/OS settings, never provider credentials.
        environment = {key: os.environ[key] for key in ["PATH", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL"] if key in os.environ}
        for key, directory in {"HOME": "home", "USERPROFILE": "home", "XDG_CACHE_HOME": "cache", "XDG_CONFIG_HOME": "config",
                               "TMPDIR": "tmp", "TMP": "tmp", "TEMP": "tmp"}.items():
            location = temporary / directory
            location.mkdir(exist_ok=True)
            environment[key] = str(location)
        try:
            subprocess.run([command, "-env:UserInstallation=" + (temporary / "profile").as_uri(), "--headless", "--nologo",
                            "--nodefault", "--nolockcheck", "--convert-to", "doc:MS Word 97", "--outdir", str(converted), str(source)],
                           cwd=root, check=True, capture_output=True, timeout=60, env=environment)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CapabilityError("LibreOffice could not finish a real Word 97 conversion within 60 seconds; no renamed .doc was published.") from exc
        target = converted / "analysis-prompts.doc"
        if not target.is_file():
            raise CapabilityError("LibreOffice returned without producing the requested Word 97 .doc.")
        result = target.read_bytes()
        validate_word97(result)
        return result


def build_delivery(project: Path | str, output_dir: str = "delivery", *, legacy_doc: bool = False, converter=None) -> dict:
    root = Path(project).resolve()
    state = load_project(root)
    accepted_deliverables(root, state)
    directory = relative_path(output_dir)
    names = [f"{directory}/analysis-prompts.docx", f"{directory}/delivery.zip"]
    if legacy_doc:
        names.insert(1, f"{directory}/analysis-prompts.doc")
    receipt_name = f"{directory}/delivery-receipt.json"
    receipt_path = inside(root, receipt_name)
    for name in names:
        assert_output_allowed(root, name, state)
    # The report builder owns this receipt, but cannot replace an input/asset
    # that happens to use the same filename.
    assert_output_allowed(root, receipt_name, state, allow_metadata_write=True)
    semantic_state = {key: value for key, value in state.items() if key not in {"revision", "updated_at"}}
    fingerprint = hashlib.sha256(json_bytes({"schema_version": 1, "report_version": 2, "state": semantic_state, "legacy_doc": legacy_doc})).hexdigest()
    if receipt_path.is_file():
        try:
            prior = json.loads(receipt_path.read_text(encoding="utf-8"))
            if prior.get("schema_version") == 1 and prior.get("input_sha256") == fingerprint and len(prior["outputs"]) == len(names) and {item["path"] for item in prior["outputs"]} == set(names) and all(file_digest(inside(root, item["path"], exists=True))["sha256"] == item["sha256"] for item in prior["outputs"]):
                if legacy_doc:
                    validate_word97(inside(root, names[1], exists=True).read_bytes())
                return {**prior, "unchanged": True}
        except (ProjectError, OSError, ValueError, KeyError, TypeError):
            pass
    if legacy_doc and converter is None and shutil.which("soffice") is None:
        raise CapabilityError("LibreOffice soffice is unavailable; --legacy-doc cannot be fulfilled. No fake or renamed .doc was created.")
    docx = build_docx(state)
    legacy = (converter(root, docx) if converter else convert_legacy_doc(root, docx)) if legacy_doc else None
    if legacy is not None:
        validate_word97(legacy)
    records = [names[0]]
    if legacy is not None:
        records.append(names[1])
    with project_lock(root):
        current = load_project(root)
        if current["revision"] != state["revision"]:
            raise ProjectError("Project records changed during document generation; retry without replacing recorded work.")
        for name in names:
            assert_output_allowed(root, name, current)
        assert_output_allowed(root, receipt_name, current, allow_metadata_write=True)
        atomic_bytes(inside(root, names[0]), docx)
        if legacy is not None:
            atomic_bytes(inside(root, names[1]), legacy)
    bundled = bundle_project(root, names[-1], extra_files=records, expected_revision=state["revision"])
    result = {"schema_version": 1, "input_sha256": fingerprint, "legacy_doc": legacy_doc,
              "outputs": [{"path": name, **file_digest(inside(root, name, exists=True))} for name in names],
              "manifest_content_sha256": bundled["manifest"]["content_sha256"]}
    with project_lock(root):
        current = load_project(root)
        if current["revision"] != state["revision"]:
            raise ProjectError("Project records changed before the delivery receipt was saved; retry from current records.")
        receipt_path = assert_output_allowed(root, receipt_name, current, allow_metadata_write=True)
        atomic_bytes(receipt_path, json_bytes(result))
    return {**result, "unchanged": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--output", default="delivery", help="Project-relative output directory; use a new directory for a recorded revision.")
    parser.add_argument("--legacy-doc", action="store_true", help="Explicitly request actual LibreOffice Word 97 DOC conversion.")
    args = parser.parse_args(argv)
    try:
        result = build_delivery(args.project, args.output, legacy_doc=args.legacy_doc)
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 0
    except (ProjectError, OSError, UnicodeError) as exc:
        print(json.dumps({"error": str(exc) if isinstance(exc, ProjectError) else "Delivery files could not be written; existing recorded assets were preserved."}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
