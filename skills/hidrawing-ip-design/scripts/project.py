#!/usr/bin/env python3
"""Local, resumable design records. No provider, account, or network integration."""
from __future__ import annotations

import argparse
import contextlib
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import tempfile
import threading
import time
from datetime import datetime, timezone
import uuid
import xml.etree.ElementTree as ET
import zipfile
import zlib

STATE_FILE = "project.json"
ROLES = {"reference", "official-logo", "master", "hero", "module", "lettering", "board", "print", "document", "final", "other"}
ASSET_STATUSES = {"draft", "accepted", "rejected"}
JOB_STATUSES = {"reserved", "submitted", "completed", "failed", "unknown", "cancelled"}
STAGE_STATUSES = {"pending", "running", "completed", "failed"}
SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}$")
IMAGE_ROLES = {"reference", "official-logo", "master", "hero", "module", "lettering", "board"}
_THREAD_LOCKS: dict[Path, threading.RLock] = {}


class ProjectError(ValueError):
    """An actionable project error, without host paths or credentials."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def relative_path(value: str) -> str:
    if not isinstance(value, str) or not value or PureWindowsPath(value).drive:
        raise ProjectError("Use a nonempty project-relative path, never a drive or absolute path.")
    text = value.replace("\\", "/")
    parts = PurePosixPath(text).parts
    if text.startswith("/") or not parts or any(part == ".." for part in parts):
        raise ProjectError("Paths must stay inside the work project; parent traversal is not allowed.")
    for part in parts:
        if part.lower() == ".env" or part.lower().startswith(".env.") or part.lower().endswith((".pem", ".p12", ".pfx", ".key")):
            raise ProjectError("Credentials and private key files are not project inputs or deliverables.")
        if re.search(r'[<>:"|?*\x00-\x1f]', part) or part.endswith((".", " ")):
            raise ProjectError("Use a portable relative filename.")
        if re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", part, re.I):
            raise ProjectError("Reserved device filenames are not portable.")
    return PurePosixPath(*parts).as_posix()


def inside(project: Path | str, relative: str, *, exists: bool = False) -> Path:
    root = Path(project).resolve()
    name = relative_path(relative)
    candidate = root.joinpath(*PurePosixPath(name).parts)
    resolved = candidate.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ProjectError("A path or symbolic link points outside the work project.") from exc
    if exists and not resolved.is_file():
        raise ProjectError(f"Missing project file: {name}")
    return resolved


def assert_output_allowed(project: Path | str, output: str, state: dict, *, allow_metadata_write: bool = False) -> Path:
    """Protect all recorded sources, not only files selected for this package."""
    root = Path(project).resolve()
    name = relative_path(output)
    target = inside(root, name)
    protected = [STATE_FILE, ".project.lock"]
    protected.extend(asset["path"] for asset in state["assets"])
    protected.extend(asset["prompt_path"] for asset in state["assets"] if asset.get("prompt_path"))
    protected.extend(state.get("input_files", {}).values())
    for source in protected:
        if relative_path(source).casefold() == name.casefold():
            raise ProjectError("Output would overwrite a recorded artifact or active project bookkeeping; choose a different path.")
        try:
            source_path = inside(root, source)
        except ProjectError:
            # A broken, unselected source must not block repair of unrelated work.
            # The output itself was already constrained to the project above.
            continue
        if source_path == target:
            raise ProjectError("Output would overwrite a recorded artifact or active project bookkeeping; choose a different path.")
    if allow_metadata_write and root.joinpath(*PurePosixPath(name).parts).is_symlink():
        raise ProjectError("Receipt updates cannot replace a linked source or another workflow's bookkeeping.")
    own_receipt = allow_metadata_write and target.name == "delivery-receipt.json"
    if not own_receipt and target.is_file() and target.name in {"delivery-receipt.json", "lettering-manifest.json", "board-manifest.json"}:
        raise ProjectError("Output would overwrite existing workflow bookkeeping; choose a different path.")
    for spelling in {name, target.relative_to(root).as_posix()}:
        cursor = root
        for part in PurePosixPath(spelling).parts:
            cursor = cursor / part
            internal_file = cursor.is_file() and re.fullmatch(r"\.(?:atomic-[a-z0-9_]{8}|bundle-[a-z0-9_]{8}\.zip)", part)
            office_work = cursor.is_dir() and part.startswith(".legacy-doc-") and (cursor / "converted").is_dir() and (cursor / "analysis-prompts.docx").is_file()
            if internal_file or office_work:
                raise ProjectError("Output would overwrite an existing internal working file or active Office work area.")
    return target


def file_digest(path: Path) -> dict:
    digest, crc, length = hashlib.sha256(), 0, 0
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            crc = zlib.crc32(block, crc)
            length += len(block)
    return {"sha256": digest.hexdigest(), "bytes": length, "crc32": f"{crc & 0xffffffff:08x}"}


def atomic_bytes(path: Path, content: bytes) -> bool:
    if path.is_file() and path.read_bytes() == content:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".atomic-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return True


@contextlib.contextmanager
def _os_project_lock(root: Path):
    """OS locks release on process termination; a leftover lock file is harmless."""
    root.mkdir(parents=True, exist_ok=True)
    lock_path = inside(root, ".project.lock")
    with lock_path.open("a+b") as handle:
        handle.seek(0, 2)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        deadline = time.monotonic() + 10
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except (OSError, BlockingIOError) as exc:
                if time.monotonic() >= deadline:
                    raise ProjectError("Another process is updating this project; retry after it finishes.") from exc
                time.sleep(0.05)
        try:
            yield
        finally:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def project_lock(root: Path):
    with _THREAD_LOCKS.setdefault(root.resolve(), threading.RLock()):
        with _os_project_lock(root):
            yield


def validate_state(state: dict) -> None:
    if not isinstance(state, dict) or state.get("schema_version") != 1:
        raise ProjectError("Unsupported project.json schema_version; do not overwrite it.")
    if not isinstance(state.get("project_id"), str) or not isinstance(state.get("name"), str) or not isinstance(state.get("requirements"), str):
        raise ProjectError("Project identity and requirements must be saved as text.")
    if any(type(state.get(field)) is not int or state[field] < 1 for field in ["revision", "requirements_revision"]):
        raise ProjectError("Project and requirements revisions must be positive integers.")
    try:
        datetime.fromisoformat(state["created_at"])
    except (KeyError, ValueError, TypeError) as exc:
        raise ProjectError("The saved project creation time is invalid.") from exc
    for field, expected in [("assets", list), ("qa", list), ("stages", dict), ("scope", dict), ("budget", dict)]:
        if not isinstance(state.get(field), expected):
            raise ProjectError(f"Invalid project field: {field}")
    required = state["scope"].get("required_deliverables", [])
    if not isinstance(required, list) or any(not isinstance(value, str) or not SAFE_ID.fullmatch(value) for value in required):
        raise ProjectError("scope.required_deliverables must list stable asset IDs.")
    inputs = state.get("input_files", {})
    if not isinstance(inputs, dict) or any(key not in {"requirements", "scope"} or relative_path(value) != value for key, value in inputs.items()):
        raise ProjectError("Active brief and scope files must use project-relative paths.")
    seen = set()
    for asset in state["assets"]:
        if not isinstance(asset, dict) or not SAFE_ID.fullmatch(str(asset.get("id", ""))):
            raise ProjectError("Asset IDs must be stable portable identifiers.")
        version = asset.get("version")
        if type(version) is not int or version < 1 or (asset["id"], version) in seen:
            raise ProjectError("Asset id/version pairs must be unique positive versions.")
        seen.add((asset["id"], version))
        if relative_path(asset.get("path")) != asset["path"]:
            raise ProjectError("Stored asset paths must use canonical project-relative POSIX separators.")
        if asset.get("status") not in ASSET_STATUSES or asset.get("role") not in ROLES:
            raise ProjectError("Invalid asset role or status.")
        if not re.fullmatch(r"[0-9a-f]{64}", str(asset.get("sha256", ""))):
            raise ProjectError("An asset is missing its actual-byte SHA-256.")
        if type(asset.get("bytes")) is not int or asset["bytes"] < 1 or not isinstance(asset.get("media_type"), str):
            raise ProjectError("An asset is missing actual byte length or media type.")
        if type(asset.get("deliverable")) is not bool or ("review" in asset and not isinstance(asset["review"], dict)):
            raise ProjectError("Deliverable selection and acceptance evidence must be explicit structured values.")
        if "prompt_path" in asset:
            relative_path(asset["prompt_path"])
        if "actual_prompt" in asset and not isinstance(asset["actual_prompt"], str):
            raise ProjectError("Actual prompts must retain their recorded text.")
    budget = state["budget"]
    if type(budget.get("max_image_jobs")) is not int or budget["max_image_jobs"] < 0 or not isinstance(budget.get("jobs"), list):
        raise ProjectError("Invalid budget ledger.")
    jobs = set()
    for job in budget["jobs"]:
        if not isinstance(job, dict):
            raise ProjectError("Invalid job record.")
        if job.get("job_id") in jobs or not SAFE_ID.fullmatch(str(job.get("job_id", ""))) or job.get("status") not in JOB_STATUSES:
            raise ProjectError("Job IDs must be unique and their states explicit.")
        jobs.add(job["job_id"])
        if type(job.get("reserved_units")) is not int or job["reserved_units"] < 1:
            raise ProjectError("Job reservations must use positive integer units.")
        if type(job.get("released")) is not bool or (job["released"] and job["status"] != "cancelled"):
            raise ProjectError("Only a cancelled unsubmitted reservation may release units.")
    for stage in state["stages"].values():
        if not isinstance(stage, dict) or stage.get("status") not in STAGE_STATUSES or not isinstance(stage.get("note"), str) or not isinstance(stage.get("asset_ids"), list):
            raise ProjectError("Invalid stage record.")
    for qa in state["qa"]:
        if not isinstance(qa, dict) or qa.get("status") not in {"pass", "fail", "uncertain"} or not isinstance(qa.get("evidence"), str) or not isinstance(qa.get("axis"), str) or not isinstance(qa.get("target_id"), str) or type(qa.get("version")) is not int or (qa.get("target_id"), qa.get("version")) not in seen:
            raise ProjectError("QA must identify an actual asset version and explicit evidence status.")


def load_project(project: Path | str) -> dict:
    path = inside(project, STATE_FILE, exists=True)
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ProjectError("project.json is unreadable; preserve it and recover from a valid copy.") from exc
    validate_state(state)
    return state


def mutate(project: Path | str, operation):
    root = Path(project).resolve()
    with project_lock(root):
        state = load_project(root)
        previous = json_bytes(state)
        result = operation(state)
        validate_state(state)
        if json_bytes(state) != previous:
            state["revision"] += 1
            state["updated_at"] = now()
            atomic_bytes(inside(root, STATE_FILE), json_bytes(state))
        return copy.deepcopy(result if result is not None else state)


def init_project(project: Path | str, name: str, requirements: str = "", scope: dict | None = None, max_image_jobs: int = 24,
                 *, requirements_path: str | None = None, scope_path: str | None = None) -> dict:
    if not name.strip() or not isinstance(requirements, str) or type(max_image_jobs) is not int or max_image_jobs < 0 or (scope is not None and not isinstance(scope, dict)):
        raise ProjectError("Provide a project name, object scope and nonnegative image-job budget.")
    root = Path(project).resolve()
    with project_lock(root):
        if inside(root, STATE_FILE).exists():
            return load_project(root)
        inputs = {key: relative_path(value) for key, value in [("requirements", requirements_path), ("scope", scope_path)] if value is not None}
        for value in inputs.values():
            inside(root, value, exists=True)
        state = {"schema_version": 1, "project_id": str(uuid.uuid4()), "name": name.strip(), "revision": 1,
                 "created_at": now(), "updated_at": now(), "requirements_revision": 1, "requirements": requirements,
                 "scope": scope or {}, "input_files": inputs, "stages": {}, "assets": [], "qa": [],
                 "budget": {"max_image_jobs": max_image_jobs, "jobs": []}}
        validate_state(state)
        atomic_bytes(inside(root, STATE_FILE), json_bytes(state))
        return state


def latest_assets(state: dict) -> list[dict]:
    result = {}
    for asset in state["assets"]:
        if asset["id"] not in result or asset["version"] > result[asset["id"]]["version"]:
            result[asset["id"]] = asset
    return list(result.values())


def budget_summary(state: dict) -> dict:
    budget = state["budget"]
    used = sum(job["reserved_units"] for job in budget["jobs"] if not job.get("released", False))
    return {"max_image_jobs": budget["max_image_jobs"], "reserved_or_spent": used, "remaining": budget["max_image_jobs"] - used,
            "jobs": copy.deepcopy(budget["jobs"])}


def inspect_artifact(path: Path, role: str) -> tuple[str, dict]:
    suffix = path.suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff"}:
        from PIL import Image
        try:
            with Image.open(path) as image:
                metadata = {"width": image.width, "height": image.height, "format": image.format}
                media = Image.MIME.get(image.format, "application/octet-stream")
                image.verify()
            return media, metadata
        except Exception as exc:
            raise ProjectError("The recorded image is not a readable real image; a prompt or renamed text is not an output.") from exc
    if suffix == ".svg":
        try:
            tree = ET.parse(path)
            if tree.getroot().tag.rsplit("}", 1)[-1] != "svg":
                raise ValueError("Not SVG")
        except (ET.ParseError, ValueError) as exc:
            raise ProjectError("The SVG output is not valid SVG geometry.") from exc
        return "image/svg+xml", {}
    if suffix == ".pdf":
        try:
            import pymupdf as fitz
        except ImportError as exc:
            raise ProjectError("PyMuPDF is required to verify a real PDF output.") from exc
        try:
            with fitz.open(path) as document:
                if document.page_count < 1 or document.needs_pass:
                    raise ValueError("Empty or encrypted PDF")
                metadata = {"pages": document.page_count}
            return "application/pdf", metadata
        except Exception as exc:
            raise ProjectError("The recorded PDF is not a readable real PDF output.") from exc
    if suffix == ".json" and role == "lettering":
        try:
            from render_common import validate_design
        except ImportError as exc:
            raise ProjectError("The public rendering dependencies are required to verify editable lettering geometry.") from exc
        try:
            design = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(design, dict) or design.get("schema_version") != 1 or not SAFE_ID.fullmatch(str(design.get("id", ""))):
                raise ValueError("Invalid geometry identity/schema")
            runs = validate_design(design)
        except (ValueError, UnicodeError, KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
            raise ProjectError("Lettering JSON must contain validated actual glyph paths, provenance, frames and coordinate grids; a prompt JSON is not geometry.") from exc
        return "application/json", {"kind": "lettering-geometry", "geometry_id": design["id"], "runs": len(runs),
                                     "glyphs": sum(len(run["glyphs"]) for run in runs), "declared_provenance": design["provenance"]}
    if role in IMAGE_ROLES:
        raise ProjectError("This role needs a real image, SVG or PDF file, not a prompt or text placeholder.")
    if suffix == ".docx":
        try:
            with zipfile.ZipFile(path) as archive:
                if archive.testzip() or "word/document.xml" not in archive.namelist():
                    raise ValueError("Not an OOXML document")
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            raise ProjectError("The DOCX is not a readable OOXML output.") from exc
    if suffix == ".doc":
        content = path.read_bytes()
        if len(content) < 512 or content[:8] != bytes.fromhex("d0cf11e0a1b11ae1") or "WordDocument".encode("utf-16le") not in content:
            raise ProjectError("A renamed text/DOCX file is not a real Word 97 DOC.")
    return {".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".doc": "application/msword",
            ".json": "application/json", ".txt": "text/plain", ".zip": "application/zip"}.get(suffix, "application/octet-stream"), {}


def record_asset(project: Path | str, path: str, asset_id: str, role: str, *, version: int | None = None,
                 status: str = "draft", deliverable: bool = False, review_evidence: str = "", actual_prompt: str | None = None,
                 prompt_path: str | None = None, job_id: str | None = None) -> dict:
    if not SAFE_ID.fullmatch(asset_id) or role not in ROLES or status not in ASSET_STATUSES:
        raise ProjectError("Use a valid asset ID, role and status.")
    relative = relative_path(path)
    if relative in {STATE_FILE, ".project.lock"}:
        raise ProjectError("Project bookkeeping is not a deliverable asset.")
    source = inside(project, relative, exists=True)
    digest = file_digest(source)
    if not digest["bytes"]:
        raise ProjectError("An empty file is not a completed output.")
    media, metadata = inspect_artifact(source, role)
    if status == "accepted" and not review_evidence.strip():
        raise ProjectError("Accepted assets need actual review evidence; the prompt is not acceptance evidence.")
    if prompt_path is not None:
        prompt_path = relative_path(prompt_path)
        actual_prompt = inside(project, prompt_path, exists=True).read_text(encoding="utf-8")

    def update(state):
        history = [asset for asset in state["assets"] if asset["id"] == asset_id]
        latest = max(history, key=lambda asset: asset["version"]) if history else None
        selected_version = version if version is not None else (latest["version"] if latest and latest["path"] == relative and latest["sha256"] == digest["sha256"] else (latest["version"] + 1 if latest else 1))
        if type(selected_version) is not int or selected_version < 1:
            raise ProjectError("Versions must be positive integers.")
        existing = next((asset for asset in history if asset["version"] == selected_version), None)
        if existing and (existing["path"] != relative or existing["sha256"] != digest["sha256"] or existing["role"] != role):
            raise ProjectError("That id/version already identifies different bytes; save a new version at a new path.")
        if any(asset["path"] == relative and asset["sha256"] != digest["sha256"] for asset in state["assets"]):
            raise ProjectError("A recorded file was overwritten. Preserve completed files and save this revision at a new path.")
        if any(asset["path"].casefold() == relative.casefold() and asset["id"] != asset_id for asset in state["assets"]):
            raise ProjectError("One file path cannot identify two unrelated assets.")
        if job_id and not any(job["job_id"] == job_id for job in state["budget"]["jobs"]):
            raise ProjectError("Reserve and record the existing provider job ID before linking an output to it.")
        if job_id and any(job["job_id"] == job_id and (job["status"] == "cancelled" or job.get("released")) for job in state["budget"]["jobs"]):
            raise ProjectError("A cancelled reservation cannot be reused for a completed output.")
        asset = {"id": asset_id, "version": selected_version, "role": role, "path": relative, "sha256": digest["sha256"],
                 "bytes": digest["bytes"], "media_type": media, "metadata": metadata, "status": status,
                 "deliverable": bool(deliverable or role == "final" or existing and existing.get("deliverable")), "requirements_revision": state["requirements_revision"]}
        if existing:
            for field in ["actual_prompt", "prompt_path", "job_id"]:
                if field in existing:
                    asset[field] = existing[field]
        if actual_prompt is not None:
            asset["actual_prompt"] = actual_prompt
        if prompt_path:
            asset["prompt_path"] = prompt_path
        if job_id:
            asset["job_id"] = job_id
        if status == "accepted":
            asset["review"] = {"status": "pass", "evidence": review_evidence.strip(), "sha256": digest["sha256"],
                               "requirements_revision": state["requirements_revision"]}
        if existing:
            existing.clear()
            existing.update(asset)
        else:
            state["assets"].append(asset)
        return asset
    return mutate(project, update)


def record_job(project: Path | str, job_id: str, status: str, units: int = 1, note: str = "", provider_job_id: str | None = None) -> dict:
    if not SAFE_ID.fullmatch(job_id) or status not in JOB_STATUSES or type(units) is not int or units < 1:
        raise ProjectError("Provide a stable job ID, explicit status and positive reservation units.")
    if provider_job_id is not None and (not isinstance(provider_job_id, str) or not provider_job_id.strip() or len(provider_job_id) > 500 or any(ord(character) < 32 for character in provider_job_id)):
        raise ProjectError("Provider job identifiers must be nonempty text without control characters.")
    def update(state):
        jobs = state["budget"]["jobs"]
        existing = next((job for job in jobs if job["job_id"] == job_id), None)
        if existing is None:
            if status != "reserved":
                raise ProjectError("Reserve a job before any external submission; do not invent a replacement after interruption.")
            if budget_summary(state)["remaining"] < units:
                raise ProjectError("Image-job budget exhausted. Preserve existing outputs; do not submit another paid job.")
            existing = {"job_id": job_id, "reserved_units": units, "status": status, "released": False, "note": note}
            if provider_job_id:
                existing["provider_job_id"] = provider_job_id
            jobs.append(existing)
            return existing
        if existing["reserved_units"] != units:
            raise ProjectError("A job reservation cannot change units after creation.")
        if provider_job_id and existing.get("provider_job_id") not in {None, provider_job_id}:
            raise ProjectError("Do not replace a recorded provider job with a different remote submission.")
        if existing["status"] in {"completed", "failed", "cancelled"} and status != existing["status"]:
            raise ProjectError("A finished job cannot be reset or resubmitted; an authorized retry needs a new budgeted ID.")
        if status == "reserved" and existing["status"] != "reserved":
            raise ProjectError("Do not reset an existing submitted job to a new reservation.")
        if status == "cancelled" and existing["status"] == "reserved":
            if any(asset.get("job_id") == job_id for asset in state["assets"]):
                raise ProjectError("An actual output is already linked to this reservation; its units cannot be released as unsubmitted.")
            existing["released"] = True
        existing.update(status=status, note=note)
        if provider_job_id:
            existing["provider_job_id"] = provider_job_id
        return existing
    return mutate(project, update)


def record_stage(project: Path | str, stage: str, status: str, note: str, asset_ids: list[str] | None = None) -> dict:
    if not SAFE_ID.fullmatch(stage) or status not in STAGE_STATUSES or not note.strip():
        raise ProjectError("Stage updates need an ID, status and concrete evidence or failure note.")
    def update(state):
        if any(asset_id not in {asset["id"] for asset in state["assets"]} for asset_id in asset_ids or []):
            raise ProjectError("Stage asset_ids must refer to recorded actual outputs.")
        value = {"status": status, "note": note.strip(), "asset_ids": asset_ids or []}
        state["stages"][stage] = value
        return value
    return mutate(project, update)


def record_qa(project: Path | str, target_id: str, axis: str, status: str, evidence: str, *, version: int | None = None,
              observed_count: int | None = None, expected_count: int | None = None) -> dict:
    if not SAFE_ID.fullmatch(axis) or status not in {"pass", "fail", "uncertain"} or not evidence.strip():
        raise ProjectError("QA needs an axis, explicit status and actual visible evidence.")
    if any(value is not None and (type(value) is not int or value < 0) for value in [observed_count, expected_count]):
        raise ProjectError("Observed and planned quantities must be nonnegative integers.")
    if status == "pass" and expected_count is not None and observed_count != expected_count:
        raise ProjectError("A planned quantity cannot pass without an equal observed count.")
    def update(state):
        targets = [asset for asset in state["assets"] if asset["id"] == target_id and (version is None or asset["version"] == version)]
        if not targets:
            raise ProjectError("QA targets must be recorded real artifacts.")
        target = max(targets, key=lambda asset: asset["version"])
        if file_digest(inside(project, target["path"], exists=True))["sha256"] != target["sha256"]:
            raise ProjectError("The artifact changed after recording; QA cannot be attached to stale bytes.")
        value = {"target_id": target_id, "version": target["version"], "axis": axis, "status": status,
                 "evidence": evidence.strip(), "sha256": target["sha256"], "requirements_revision": state["requirements_revision"]}
        if observed_count is not None:
            value["observed_count"] = observed_count
        if expected_count is not None:
            value["expected_count"] = expected_count
        index = next((index for index, item in enumerate(state["qa"]) if (item["target_id"], item["version"], item["axis"]) == (target_id, target["version"], axis)), None)
        if index is None:
            state["qa"].append(value)
        else:
            state["qa"][index] = value
        return value
    return mutate(project, update)


def record_settings(project: Path | str, *, requirements: str | None = None, scope: dict | None = None, max_image_jobs: int | None = None,
                    requirements_path: str | None = None, scope_path: str | None = None):
    def update(state):
        if scope is not None and not isinstance(scope, dict):
            raise ProjectError("Scope must be a JSON object.")
        changed = (requirements is not None and requirements != state["requirements"]) or (scope is not None and scope != state["scope"])
        if requirements is not None:
            if requirements != state["requirements"] and requirements_path is None:
                state.get("input_files", {}).pop("requirements", None)
            state["requirements"] = requirements
        if scope is not None:
            if scope != state["scope"] and scope_path is None:
                state.get("input_files", {}).pop("scope", None)
            state["scope"] = scope
        for key, path in [("requirements", requirements_path), ("scope", scope_path)]:
            if path is not None:
                relative = relative_path(path)
                inside(project, relative, exists=True)
                state.setdefault("input_files", {})[key] = relative
        if changed:
            state["requirements_revision"] += 1
        if max_image_jobs is not None:
            if type(max_image_jobs) is not int or max_image_jobs < budget_summary(state)["reserved_or_spent"]:
                raise ProjectError("The budget cannot be reduced below reserved or spent units.")
            state["budget"]["max_image_jobs"] = max_image_jobs
    return mutate(project, update)


def asset_issues(project: Path | str, state: dict, asset: dict, *, require_accepted: bool = False) -> list[str]:
    issues = []
    try:
        source = inside(project, asset["path"], exists=True)
        actual = file_digest(source)
        if actual["sha256"] != asset["sha256"] or actual["bytes"] != asset["bytes"]:
            issues.append("Recorded bytes changed; do not reuse the old acceptance.")
        else:
            try:
                media, _metadata = inspect_artifact(source, asset["role"])
                if media != asset["media_type"]:
                    issues.append("The recorded media type does not match the actual file.")
            except ProjectError as exc:
                issues.append(str(exc))
    except (ProjectError, OSError):
        issues.append("The recorded file is missing or points outside the project.")
    if require_accepted or asset["status"] == "accepted":
        review = asset.get("review", {})
        if asset["status"] != "accepted" or review.get("status") != "pass" or not review.get("evidence") or review.get("sha256") != asset["sha256"]:
            issues.append("Actual review evidence is missing or not bound to these bytes.")
        if type(review.get("requirements_revision")) is not int or review.get("requirements_revision") != state["requirements_revision"]:
            issues.append("Requirements or scope changed; recheck the existing image before reusing it.")
    for qa in state["qa"]:
        if (qa.get("target_id"), qa.get("version")) == (asset["id"], asset["version"]):
            if qa.get("status") != "pass" or qa.get("sha256") != asset["sha256"] or type(qa.get("requirements_revision")) is not int or qa.get("requirements_revision") != state["requirements_revision"]:
                issues.append(f"Unresolved or stale QA axis: {qa.get('axis', 'unknown')}")
            if "expected_count" in qa and (type(qa["expected_count"]) is not int or type(qa.get("observed_count")) is not int or qa["expected_count"] != qa["observed_count"]):
                issues.append(f"Planned and actually observed quantities do not match: {qa.get('axis', 'unknown')}")
    return issues


def check_project(project: Path | str, *, all_versions: bool = False) -> dict:
    state = load_project(project)
    issues = [{"asset_id": asset["id"], "version": asset["version"], "path": asset["path"], "message": message}
              for asset in state["assets"] if all_versions or asset in latest_assets(state)
              for message in asset_issues(project, state, asset)]
    budget = budget_summary(state)
    if budget["remaining"] < 0:
        issues.append({"message": "The ledger exceeds its authorized budget."})
    for stage, value in state["stages"].items():
        if value["status"] == "failed":
            issues.append({"stage": stage, "message": "This stage has an unresolved recorded failure; preserve completed work and repair this stage."})
    try:
        accepted_deliverables(project, state)
        delivery_issues = []
    except ProjectError as exc:
        delivery_issues = [str(exc)]
    return {"ok": not issues, "issues": issues, "delivery_ready": not delivery_issues, "delivery_issues": delivery_issues, "budget": budget}


def accepted_deliverables(project: Path | str, state: dict | None = None) -> list[dict]:
    state = state or load_project(project)
    chosen = [asset for asset in latest_assets(state) if asset["status"] == "accepted" and asset.get("deliverable")]
    missing = set(state["scope"].get("required_deliverables", [])) - {asset["id"] for asset in chosen}
    if missing:
        raise ProjectError("Required deliverables are not accepted and selected: " + ", ".join(sorted(missing)))
    if not chosen:
        raise ProjectError("No accepted deliverable files are recorded; draft outputs are not a final package.")
    names = set()
    for asset in chosen:
        problems = asset_issues(project, state, asset, require_accepted=True)
        if problems:
            raise ProjectError(f"Cannot bundle {asset['id']} v{asset['version']}: {' '.join(problems)}")
        if asset["path"].casefold() in names:
            raise ProjectError("Delivery paths collide on a case-insensitive filesystem.")
        names.add(asset["path"].casefold())
    return sorted(chosen, key=lambda asset: asset["path"])


def bundle_project(project: Path | str, output: str = "delivery/final-bundle.zip", *, extra_files: list[str] | None = None,
                   expected_revision: int | None = None) -> dict:
    root = Path(project).resolve()
    state = load_project(root)
    if expected_revision is not None and state["revision"] != expected_revision:
        raise ProjectError("Project records changed during delivery generation; retry without replacing recorded work.")
    output_name = relative_path(output)
    output_path = assert_output_allowed(root, output_name, state)
    assets = accepted_deliverables(root, state)
    selected = [(asset["path"], asset) for asset in assets]
    selected.extend((relative_path(name), None) for name in extra_files or [])
    names = [name.casefold() for name, _asset in selected]
    if len(set(names)) != len(names) or "manifest.json" in names:
        raise ProjectError("Package entries must be unique and cannot replace manifest.json.")
    files = []
    for name, asset in selected:
        path = inside(root, name, exists=True)
        if path == output_path or path == inside(root, STATE_FILE) or path == inside(root, ".project.lock"):
            raise ProjectError("A package cannot overwrite or contain its own bookkeeping/output.")
        digest = file_digest(path)
        files.append({"path": name, **digest, "origin": "accepted-asset" if asset else "generated-record",
                      **({"asset_id": asset["id"], "version": asset["version"], "role": asset["role"], "status": "accepted"} if asset else {})})
    files.sort(key=lambda item: item["path"])
    manifest = {"schema_version": 1, "project_id": state["project_id"], "files": files,
                "content_sha256": hashlib.sha256(json_bytes(files)).hexdigest(),
                "self_excluded": "The manifest is excluded from its own recursive checksum."}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Revalidate after directory creation, including parent links.
    output_path = assert_output_allowed(root, output_name, state)
    descriptor, temporary = tempfile.mkstemp(prefix=".bundle-", suffix=".zip", dir=output_path.parent)
    os.close(descriptor)
    temporary_path = Path(temporary)
    try:
        with zipfile.ZipFile(temporary_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for item in files:
                info = zipfile.ZipInfo(item["path"], date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                with inside(root, item["path"], exists=True).open("rb") as source, archive.open(info, "w") as target:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
            info = zipfile.ZipInfo("manifest.json", date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, json_bytes(manifest))
        with zipfile.ZipFile(temporary_path) as archive:
            if archive.testzip() is not None:
                raise ProjectError("The package failed ZIP CRC verification.")
            for item in files:
                digest = hashlib.sha256()
                with archive.open(item["path"]) as handle:
                    for block in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(block)
                if digest.hexdigest() != item["sha256"] or archive.getinfo(item["path"]).CRC != int(item["crc32"], 16):
                    raise ProjectError("An input changed during packaging; the final archive was not published.")
        with project_lock(root):
            current = load_project(root)
            if current["revision"] != state["revision"]:
                raise ProjectError("Project records changed during packaging; retry with the preserved current records.")
            output_path = assert_output_allowed(root, output_name, current)
            unchanged = output_path.is_file() and file_digest(output_path)["sha256"] == file_digest(temporary_path)["sha256"]
            if not unchanged:
                os.replace(temporary_path, output_path)
        return {"path": output_name, **file_digest(output_path), "manifest": manifest, "unchanged": unchanged}
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(description=__doc__)
    commands = command.add_subparsers(dest="command", required=True)
    for action in ["init", "status", "record", "check", "bundle"]:
        sub = commands.add_parser(action)
        sub.add_argument("--project", required=True, help="User work directory; every recorded file path is relative to it.")
        if action == "init":
            sub.add_argument("--name", required=True)
            sub.add_argument("--requirements-file")
            sub.add_argument("--scope-file")
            sub.add_argument("--max-image-jobs", type=int, default=24)
        elif action == "record":
            sub.add_argument("--path")
            sub.add_argument("--id", dest="asset_id")
            sub.add_argument("--role", choices=sorted(ROLES))
            sub.add_argument("--version", type=int)
            sub.add_argument("--status", choices=sorted(ASSET_STATUSES), default="draft")
            sub.add_argument("--deliverable", action="store_true")
            sub.add_argument("--review-evidence", default="")
            sub.add_argument("--actual-prompt-file")
            sub.add_argument("--job-id")
            sub.add_argument("--provider-job-id")
            sub.add_argument("--job-status", choices=sorted(JOB_STATUSES))
            sub.add_argument("--units", type=int, default=1)
            sub.add_argument("--stage")
            sub.add_argument("--stage-status", choices=sorted(STAGE_STATUSES))
            sub.add_argument("--asset-id", action="append", default=[])
            sub.add_argument("--note", default="")
            sub.add_argument("--qa-target")
            sub.add_argument("--axis")
            sub.add_argument("--result", choices=["pass", "fail", "uncertain"])
            sub.add_argument("--evidence", default="")
            sub.add_argument("--observed-count", type=int)
            sub.add_argument("--expected-count", type=int)
            sub.add_argument("--requirements-file")
            sub.add_argument("--scope-file")
            sub.add_argument("--max-image-jobs", type=int)
        elif action == "check":
            sub.add_argument("--all-versions", action="store_true")
        elif action == "bundle":
            sub.add_argument("--output", default="delivery/final-bundle.zip")
    return command


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command == "init":
            root = Path(args.project)
            root.mkdir(parents=True, exist_ok=True)
            requirements = inside(root, args.requirements_file, exists=True).read_text(encoding="utf-8") if args.requirements_file else ""
            scope = json.loads(inside(root, args.scope_file, exists=True).read_text(encoding="utf-8")) if args.scope_file else {}
            result = init_project(root, args.name, requirements, scope, args.max_image_jobs,
                                  requirements_path=args.requirements_file, scope_path=args.scope_file)
        elif args.command == "status":
            state = load_project(args.project)
            result = {"project_id": state["project_id"], "name": state["name"], "revision": state["revision"], "scope": state["scope"],
                      "requirements_revision": state["requirements_revision"], "stages": state["stages"], "assets": latest_assets(state), "budget": budget_summary(state)}
        elif args.command == "check":
            result = check_project(args.project, all_versions=args.all_versions)
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return 0 if result["ok"] else 1
        elif args.command == "bundle":
            result = bundle_project(args.project, args.output)
        else:
            modes = [bool(args.path), bool(args.stage), bool(args.job_status), bool(args.qa_target), bool(args.requirements_file or args.scope_file or args.max_image_jobs is not None)]
            if sum(modes) != 1:
                raise ProjectError("Choose exactly one record mode: asset path, stage, job status, QA target, or requirements/scope/budget settings.")
            if args.path:
                result = record_asset(args.project, args.path, args.asset_id or "", args.role or "", version=args.version, status=args.status,
                                      deliverable=args.deliverable, review_evidence=args.review_evidence, prompt_path=args.actual_prompt_file, job_id=args.job_id)
            elif args.stage:
                result = record_stage(args.project, args.stage, args.stage_status, args.note, args.asset_id)
            elif args.job_status:
                result = record_job(args.project, args.job_id or "", args.job_status, args.units, args.note, args.provider_job_id)
            elif args.qa_target:
                result = record_qa(args.project, args.qa_target, args.axis or "", args.result, args.evidence, version=args.version,
                                   observed_count=args.observed_count, expected_count=args.expected_count)
            else:
                requirements = inside(args.project, args.requirements_file, exists=True).read_text(encoding="utf-8") if args.requirements_file else None
                scope = json.loads(inside(args.project, args.scope_file, exists=True).read_text(encoding="utf-8")) if args.scope_file else None
                result = record_settings(args.project, requirements=requirements, scope=scope, max_image_jobs=args.max_image_jobs,
                                         requirements_path=args.requirements_file, scope_path=args.scope_file)
        print(json.dumps(result, ensure_ascii=True, indent=2))
        return 0
    except (ProjectError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        # OS exceptions may contain private absolute paths; keep output portable.
        print(json.dumps({"error": str(exc) if isinstance(exc, ProjectError) else "A project file could not be read or written; existing records were preserved."}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
