#!/usr/bin/env python3
"""Explicitly create/update an isolated Python environment and install public dependencies."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys

def setup(destination: Path) -> dict:
    if sys.version_info < (3, 10):
        raise ValueError("Python 3.10 or newer is required.")
    if destination.is_symlink():
        raise ValueError("Select an actual environment directory, not a symlink.")
    destination = destination.expanduser().resolve()
    if destination.exists() and not (destination/"pyvenv.cfg").is_file():
        raise ValueError("Refusing to modify an existing directory that is not a Python virtual environment.")
    if not destination.exists():
        subprocess.run([sys.executable, "-m", "venv", str(destination)], check=True, timeout=120)
    python = destination/("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    requirements = Path(__file__).resolve().parents[1]/"requirements.txt"
    # No credentials, provider calls, or host configuration are introduced here.
    subprocess.run([str(python), "-m", "pip", "install", "-r", str(requirements)], check=True, timeout=600)
    return {"python": str(python), "requirements": "installed", "environment": str(destination)}

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--venv", required=True, type=Path, help="Private work-project environment directory. This command downloads packages.")
    args = parser.parse_args()
    try:
        print(json.dumps(setup(args.venv), ensure_ascii=True, indent=2))
        return 0
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=True))
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
