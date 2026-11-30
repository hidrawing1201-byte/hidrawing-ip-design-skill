#!/usr/bin/env python3
"""Read-only capability check. It cannot determine a Codex session's image-tool access."""
from __future__ import annotations
import argparse
import importlib.util
from importlib import metadata
import json
import shutil
import sys

PACKAGES = {"reportlab": "reportlab", "Pillow": "PIL", "fonttools": "fontTools", "python-docx": "docx", "PyMuPDF": "pymupdf"}

def diagnose(require_legacy_doc: bool = False) -> dict:
    packages = {}
    for name, module in PACKAGES.items():
        available = importlib.util.find_spec(module) is not None
        if name == "PyMuPDF" and not available:
            available = importlib.util.find_spec("fitz") is not None
        try:
            version = metadata.version(name) if available else None
        except metadata.PackageNotFoundError:
            version = None
        packages[name] = {"available": available, "version": version}
    missing = [name for name, value in packages.items() if not value["available"]]
    pdf = packages["PyMuPDF"]["available"] or shutil.which("pdftoppm") is not None
    office = shutil.which("soffice") is not None
    ready = sys.version_info >= (3, 10) and not missing and pdf and (office or not require_legacy_doc)
    return {"python": sys.version.split()[0], "python_supported": sys.version_info >= (3, 10), "packages": packages,
            "pdf_rasterizer": pdf, "legacy_doc_converter": office, "legacy_doc_required": require_legacy_doc,
            "image_generation": "Check the active Codex session tools; installing this skill does not grant image access.",
            "fonts": "Rendering verifies character coverage; provide an available static TrueType font when needed.",
            "ready": ready, "missing_packages": missing}

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-legacy-doc", action="store_true")
    args = parser.parse_args()
    result = diagnose(args.require_legacy_doc)
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result["ready"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
