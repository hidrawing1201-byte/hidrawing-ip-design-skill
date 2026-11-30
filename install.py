#!/usr/bin/env python3
"""Install this skill locally, without network access or Codex configuration edits."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from datetime import datetime, timezone

NAME = "hidrawing-ip-design"
SOURCE = Path(__file__).resolve().parent / "skills" / NAME
ALLOWED = {"SKILL.md", "LICENSE", "requirements.txt", "agents", "scripts", "references", "examples"}

def source_files(source: Path) -> list[Path]:
    if not (source / "SKILL.md").is_file():
        raise ValueError("The complete skills/hidrawing-ip-design folder is required.")
    result = []
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source)
        if rel.parts[0] not in ALLOWED or "__pycache__" in rel.parts or path.suffix in {".pyc", ".pyo"}:
            continue
        if path.is_symlink():
            raise ValueError("Installation sources may not contain symlinks.")
        if path.is_file():
            result.append(path)
    return result

def digest_tree(root: Path, paths: list[Path]) -> dict[str, str]:
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}

def install(source: Path, target_root: Path, *, upgrade: bool = False, dry_run: bool = False) -> dict:
    source = source.resolve()
    target_root = target_root.expanduser().resolve()
    destination = target_root / NAME
    if destination.is_symlink():
        raise ValueError("Refusing to replace a symlinked installation; select its real skills directory.")
    if destination.resolve() == source:
        raise ValueError("Source and installation destination must differ.")
    paths = source_files(source)
    expected = digest_tree(source, paths)
    if destination.exists():
        if not destination.is_dir():
            raise ValueError("Installation destination is an existing file.")
        current = digest_tree(destination, source_files(destination))
        if current == expected:
            return {"status": "already-installed", "destination": str(destination), "files": len(expected)}
        if not upgrade:
            raise ValueError("A different installation exists. Use --upgrade to preserve it as a backup.")
    if dry_run:
        return {"status": "dry-run", "destination": str(destination), "files": len(expected), "backup_required": destination.exists()}
    target_root.mkdir(parents=True, exist_ok=True)
    staging_root = target_root.parent/".skill-staging"
    backup_root = target_root.parent/"skill-backups"
    if staging_root.is_symlink() or backup_root.is_symlink():
        raise ValueError("Installation staging and backup directories may not be symlinks.")
    staging_root.mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".hidrawing-install-", dir=staging_root))
    backup = None
    try:
        for path in paths:
            out = stage / path.relative_to(source)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, out)
        if digest_tree(stage, source_files(stage)) != expected:
            raise ValueError("Copied skill failed its byte-hash verification.")
        if destination.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            backup_root.mkdir(exist_ok=True)
            backup = backup_root / f"{NAME}.backup-{stamp}"
            os.replace(destination, backup)
        try:
            os.replace(stage, destination)
        except OSError:
            if backup and backup.exists() and not destination.exists():
                os.replace(backup, destination)
            raise
        return {"status": "installed", "destination": str(destination), "files": len(expected), "backup": str(backup) if backup else None}
    finally:
        # Remove only the temporary directory created above, never a user target.
        if stage.exists() and stage.resolve().parent == staging_root.resolve() and stage.name.startswith(".hidrawing-install-"):
            shutil.rmtree(stage)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", type=Path, default=Path.home()/".agents/skills", help="Parent skills directory; default ~/.agents/skills.")
    parser.add_argument("--upgrade", action="store_true", help="Back up a different existing installation before replacement.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(install(SOURCE, args.target, upgrade=args.upgrade, dry_run=args.dry_run), ensure_ascii=True, indent=2))
        return 0
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True))
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
