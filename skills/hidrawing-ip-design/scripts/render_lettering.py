#!/usr/bin/env python3
"""Render agent-authored filled glyph geometry without converting system fonts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.pdfgen.canvas import Canvas

from render_common import (MM, artifact, canonical_hash, color, draw_run, enclosing_box,
                           load_json, rasterize_pdf, run_svg, run_transform, safe_id,
                           sha256, validate_design, write_json, publish_render)


def render_lettering(input_path: Path, output_dir: Path, dpi: int = 300, rasterizer: str = "auto") -> dict:
    return publish_render(output_dir, lambda staging: _render_lettering(input_path, staging, dpi, rasterizer))


def _render_lettering(input_path: Path, output_dir: Path, dpi: int, rasterizer: str) -> dict:
    design = load_json(input_path)
    runs = validate_design(design)
    identifier = safe_id(design.get("id"), "lettering")
    page_mm = design.get("proof_page_mm", [297, 210])
    if not isinstance(page_mm, list) or len(page_mm) != 2:
        raise ValueError("proof_page_mm must be [width,height]")
    _, _, page_width, page_height = enclosing_box([0, 0, *page_mm], "proof page")
    if page_width > 1000 or page_height > 1000:
        raise ValueError("Proof page dimensions cannot exceed 1000 mm")
    output_dir.mkdir(parents=True, exist_ok=True)
    margin, gap = min(14, min(page_width, page_height)/12), 8
    row_height = (page_height-2*margin-gap*(len(runs)-1))/len(runs)
    if row_height <= 5:
        raise ValueError("Too many lettering runs for the proof page")
    placements = [(run, (margin, margin+index*(row_height+gap), page_width-2*margin, row_height))
                  for index, run in enumerate(runs)]
    files, transforms, raster_logs = [], {}, {}
    for construction in (False, True):
        suffix = "grid" if construction else "proof"
        pdf_path = output_dir/f"{identifier}-{suffix}.pdf"
        svg_path = output_dir/f"{identifier}-{suffix}.svg"
        canvas = Canvas(str(pdf_path), pagesize=(page_width*MM, page_height*MM), pageCompression=1, invariant=1)
        canvas.setTitle(design["theme"] + (" construction grid" if construction else " lettering proof"))
        canvas.setAuthor("Local IP design renderer")
        canvas.translate(0, page_height*MM)
        canvas.scale(MM, -MM)
        canvas.setFillColor(color("#FFFFFF"))
        canvas.rect(0, 0, page_width, page_height, fill=1, stroke=0)
        for run, box in placements:
            draw_run(canvas, run, box, construction_grid=construction)
            transforms.setdefault(run["id"], {})[suffix] = list(run_transform(run, box, construction))
        canvas.showPage()
        canvas.save()
        content = "".join(run_svg(run, box, construction_grid=construction) for run, box in placements)
        desc = escape("Agent-authored geometry. Originality is a declaration, not a mathematical certificate. " + design["theme_basis"])
        svg_path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_width}mm" height="{page_height}mm" viewBox="0 0 {page_width} {page_height}"><desc>{desc}</desc><rect width="100%" height="100%" fill="#FFFFFF"/>{content}</svg>\n', encoding="utf-8")
        images, raster_log = rasterize_pdf(pdf_path, output_dir, f"{identifier}-{suffix}", 1, dpi, rasterizer)
        raster_logs[suffix] = raster_log
        files.extend([svg_path, pdf_path, *images])
    geometry_path = output_dir/f"{identifier}-geometry.json"
    write_json(geometry_path, design)
    files.append(geometry_path)
    manifest = {
        "schema_version": 1, "kind": "lettering-render", "id": identifier, "status": "draft",
        "geometry_sha256": canonical_hash(design), "input_sha256": sha256(input_path.read_bytes()),
        "page_mm": [page_width, page_height], "dpi": dpi,
        "originality": {"declared_provenance": design["provenance"], "mathematically_proven": False,
                        "vision_legibility_and_originality_review_required": True},
        "coordinate_contract": "Each run uses shared absolute path coordinates. Grid, measured ink bounds, frames and baselines use those coordinates and the same drawing transform.",
        "runs": [{"id": run["id"], "text": run["text"], "view_box": run["view_box"], "ink_bounds": run["ink_bounds"],
                  "grid": run["grid"], "glyphs": [{"character": glyph["character"], "ink_bounds": glyph["ink_bounds"],
                  "frame": glyph["frame"], "advance": glyph["advance"], "baseline": glyph["baseline"]} for glyph in run["glyphs"]],
                  "transforms": transforms[run["id"]]} for run in runs],
        "rasterization": raster_logs, "artifacts": [artifact(file, output_dir, "lettering") for file in files],
    }
    write_json(output_dir/"lettering-manifest.json", manifest)
    return manifest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("geometry", type=Path, help="Local geometry JSON with schema_version 1")
    parser.add_argument("--output-dir", type=Path, required=True, help="Version directory: identical results reuse it; changed results require a new directory")
    parser.add_argument("--dpi", type=int, default=300, help="Actual preview DPI, 72 to 600; default 300")
    parser.add_argument("--rasterizer", choices=["auto", "pymupdf", "pdftoppm", "none"], default="auto",
                        help="Actual PDF rasterizer; none is an explicit vector-only draft")
    args = parser.parse_args(argv)
    try:
        manifest = render_lettering(args.geometry.resolve(), args.output_dir, args.dpi, args.rasterizer)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(2, f"Lettering render failed: {exc}\n")
    print(json.dumps({"manifest": "lettering-manifest.json", "status": manifest["status"], "artifacts": len(manifest["artifacts"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
