#!/usr/bin/env python3
"""Create deterministic source/skill ZIPs using an explicit public-file allowlist."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.1.1"
PUBLIC = {"README.md", "LICENSE", "CONTRIBUTING.md", ".gitignore", ".gitattributes", "install.py", "requirements.txt", "requirements-dev.txt", ".github", "skills", "tests", "tools"}

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def public_files(root: Path) -> list[Path]:
    selected = []
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if rel.parts[0] not in PUBLIC or any(part in {"__pycache__", ".pytest_cache", ".venv"} for part in rel.parts) or path.suffix in {".pyc", ".pyo"}:
            continue
        if path.is_symlink():
            raise ValueError("Release sources may not be symlinks.")
        if path.is_file():
            selected.append(path)
    return selected

def write_zip(destination: Path, entries: dict[str, bytes]) -> dict:
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise ValueError("ZIP CRC verification failed.")
        for name, data in entries.items():
            if sha(archive.read(name)) != sha(data):
                raise ValueError("ZIP byte verification failed.")
    return {"file": destination.name, "bytes": destination.stat().st_size, "sha256": sha(destination.read_bytes()), "files": len(entries), "crc": "PASS"}

def package() -> dict:
    files = public_files(ROOT)
    output = ROOT/"dist"
    output.mkdir(exist_ok=True)
    all_entries = {"hidrawing-ip-design-skill/"+p.relative_to(ROOT).as_posix(): p.read_bytes() for p in files}
    skill_root = ROOT/"skills/hidrawing-ip-design"
    skill_entries = {"hidrawing-ip-design/"+p.relative_to(skill_root).as_posix(): p.read_bytes() for p in files if p.is_relative_to(skill_root)}
    manifests = [{"path": p.relative_to(ROOT).as_posix(), "bytes": p.stat().st_size, "sha256": sha(p.read_bytes())} for p in files]
    result = {"version": VERSION, "artifacts": [
        write_zip(output/f"hidrawing-ip-design-skill-v{VERSION}.zip", all_entries),
        write_zip(output/f"hidrawing-ip-design-v{VERSION}.zip", skill_entries)], "source_files": manifests}
    (output/"release-manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    return result

if __name__ == "__main__":
    result = package()
    print(json.dumps({"version": result["version"], "artifacts": result["artifacts"]}, indent=2))
