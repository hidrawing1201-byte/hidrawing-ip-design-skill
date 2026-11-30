#!/usr/bin/env python3
"""Render explicit local board layers to embedded-font PDF and actual PDF PNG/JPG."""
from __future__ import annotations
import argparse
import json
import math
import re
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from render_common import (MM, artifact, canonical_hash, color, draw_image_top, draw_run,
    enclosing_box, finite, find_body_font, load_image, load_json, local_asset,
    project_surface, rasterize_pdf, safe_id, sha256, validate_design, write_json, publish_render)


def layer_texts(layers):
    for layer in layers:
        if layer.get("type") == "text":
            yield str(layer.get("text", ""))
        if layer.get("type") == "section":
            yield from layer_texts(layer.get("layers", []))


def wrap_text(metrics, text, size, width):
    lines = []
    for paragraph in text.replace("\r\n", "\n").expandtabs(4).split("\n"):
        line = ""
        for token in re.findall(r"\S+\s*|\s+", paragraph):
            bound = metrics.ink(line+token, size)
            if bound[2]-bound[0] <= width:
                line += token
                continue
            token_bound = metrics.ink(token.strip(), size)
            if line:
                lines.append(line.rstrip())
                line = ""
                token = token.lstrip()
            if token_bound[2]-token_bound[0] <= width:
                line = token
                continue
            # CJK strings and genuinely overlong words can break between characters.
            for char in token:
                bound = metrics.ink(line+char, size)
                if line and bound[2]-bound[0] > width:
                    lines.append(line.rstrip())
                    line = char
                else:
                    line += char
        lines.append(line)
    return lines


def draw_text(canvas, metrics, layer, box):
    text = layer.get("text")
    if not isinstance(text, str):
        raise ValueError("Text layers require an actual string")
    if layer.get("role", "body") not in {"body", "section", "caption", "label", "metadata"}:
        raise ValueError("Main titles must use a title layer referencing independent glyph geometry")
    missing = metrics.missing(text)
    if missing:
        raise ValueError("Body font is missing glyphs: " + "".join(missing[:24]))
    x, y, width, height = box
    points = finite(layer.get("font_size_pt", 12), "font_size_pt")
    if not 5 <= points <= 200:
        raise ValueError("font_size_pt must be within 5..200")
    size = points/MM
    leading = size*finite(layer.get("line_spacing", 1.4), "line_spacing")
    if leading < size:
        raise ValueError("Line spacing must be at least 1")
    lines = wrap_text(metrics, text, size, width)
    bounds = [metrics.ink(line, size) for line in lines]
    visible = [(index, bound) for index, bound in enumerate(bounds) if bound != (0, 0, 0, 0)]
    if not visible:
        return {"text": text, "lines": len(lines), "font_size_pt": points, "empty": True}
    ink_top = min(index*leading-bound[3] for index, bound in visible)
    ink_bottom = max(index*leading-bound[1] for index, bound in visible)
    if ink_bottom-ink_top > height+0.01 or any(bound[2]-bound[0] > width+0.01 for bound in bounds):
        raise ValueError("Text overflows its authored box; adjust the layout or declared font size")
    vertical, horizontal = layer.get("vertical_align", "center"), layer.get("align", "left")
    if horizontal not in {"left", "center", "right"} or vertical not in {"top", "center", "bottom"}:
        raise ValueError("Unknown text alignment")
    spare = height-(ink_bottom-ink_top)
    baseline = y+(0 if vertical == "top" else spare if vertical == "bottom" else spare/2)-ink_top
    canvas.setFillColor(color(layer.get("fill", "#111827")))
    painted = []
    for index, (line, bound) in enumerate(zip(lines, bounds)):
        offset = 0 if horizontal == "left" else width-bound[2]+bound[0] if horizontal == "right" else (width-bound[2]+bound[0])/2
        left, current_baseline = x+offset-bound[0], baseline+index*leading
        canvas.saveState()
        canvas.translate(left, current_baseline)
        canvas.scale(1, -1)
        canvas.setFont(metrics.name, size)
        canvas.drawString(0, 0, line)
        canvas.restoreState()
        painted.append({"line": line, "visible_ink_box_mm": [left+bound[0], current_baseline-bound[3], bound[2]-bound[0], bound[3]-bound[1]]})
    return {"text": text, "font_size_pt": points, "alignment": horizontal, "painted_lines": painted}


def box_at(layer, origin, extent):
    x, y, width, height = enclosing_box(layer.get("box"), "layer box")
    if x < 0 or y < 0 or x+width > extent[0]+1e-6 or y+height > extent[1]+1e-6:
        raise ValueError("Layer lies outside its authored page or section")
    return origin[0]+x, origin[1]+y, width, height


def render_board(input_path, output_dir, font_path=None, dpi=300, rasterizer="auto", asset_root=None):
    return publish_render(output_dir, lambda staging: _render_board(input_path, staging, font_path, dpi, rasterizer, asset_root))


def _render_board(input_path, output_dir, font_path, dpi, rasterizer, asset_root):
    specification = load_json(input_path)
    pages = specification.get("pages")
    if not isinstance(pages, list) or not 1 <= len(pages) <= 64:
        raise ValueError("Board input requires 1..64 explicitly authored pages")
    asset_root = Path(asset_root).resolve() if asset_root else input_path.parent.resolve()
    text = "\n".join(value for page in pages for value in layer_texts(page.get("layers", [])))
    metrics = find_body_font(text, str(font_path) if font_path else None) if text else None
    output_dir.mkdir(parents=True, exist_ok=True)
    identifier = safe_id(specification.get("id"), "boards")
    pdf_path = output_dir/f"{identifier}.pdf"
    canvas = Canvas(str(pdf_path), pageCompression=1, invariant=1)
    canvas.setTitle(str(specification.get("title", identifier)))
    canvas.setAuthor("Local IP design renderer")
    image_cache, geometry_cache, page_logs, warnings, seen_pages = {}, {}, [], [], set()

    def source_path(value):
        return local_asset(value, input_path.parent, asset_root)

    def image_source(value):
        source = source_path(value)
        if source not in image_cache:
            image_cache[source] = load_image(source, dpi)
        image, metadata = image_cache[source]
        return image, {**metadata, "path": source.relative_to(asset_root).as_posix()}

    def render_layers(layers, origin, extent, log, depth=0):
        if not isinstance(layers, list) or depth > 8:
            raise ValueError("Layers must be arrays with at most eight section nesting levels")
        for index, layer in enumerate(layers):
            if not isinstance(layer, dict):
                raise ValueError("Each layer must be an object")
            kind = layer.get("type")
            entry = {"type": kind, "index": index}
            if kind == "line":
                points = layer.get("points")
                if not isinstance(points, list) or len(points) != 2 or any(not isinstance(point, list) or len(point) != 2 for point in points):
                    raise ValueError("Line requires two points")
                points = [[finite(value, "line point") for value in point] for point in points]
                if any(not 0 <= point[0] <= extent[0] or not 0 <= point[1] <= extent[1] for point in points):
                    raise ValueError("Line is outside its page or section")
                stroke = finite(layer.get("width_mm", 0.3), "line width")
                if stroke <= 0:
                    raise ValueError("Line width must be positive")
                canvas.setStrokeColor(color(layer.get("stroke", "#111827")))
                canvas.setLineWidth(stroke)
                canvas.line(origin[0]+points[0][0], origin[1]+points[0][1], origin[0]+points[1][0], origin[1]+points[1][1])
                entry["points"] = points
                log.append(entry)
                continue
            box = box_at(layer, origin, extent)
            entry["box_mm"] = list(box)
            if kind == "section":
                if "background" in layer:
                    canvas.setFillColor(color(layer["background"]))
                    canvas.rect(*box, fill=1, stroke=0)
                entry["layers"] = []
                render_layers(layer.get("layers", []), box[:2], box[2:], entry["layers"], depth+1)
            elif kind == "rect":
                fill, stroke = layer.get("fill"), layer.get("stroke")
                if fill:
                    canvas.setFillColor(color(fill))
                if stroke:
                    canvas.setStrokeColor(color(stroke))
                    canvas.setLineWidth(finite(layer.get("width_mm", 0.3), "rectangle stroke"))
                canvas.rect(*box, fill=int(bool(fill)), stroke=int(bool(stroke)))
            elif kind == "text":
                if metrics is None:
                    raise ValueError("Text layer has no embedded TrueType font")
                entry.update(draw_text(canvas, metrics, layer, box))
            elif kind == "title":
                geometry = source_path(layer.get("geometry"))
                if geometry not in geometry_cache:
                    design = load_json(geometry)
                    geometry_cache[geometry] = (design, validate_design(design))
                design, runs = geometry_cache[geometry]
                run = next((value for value in runs if value["id"] == layer.get("run_id")), None)
                if run is None:
                    raise ValueError("Title layer references a missing lettering run")
                grid = layer.get("construction_grid", False)
                if not isinstance(grid, bool):
                    raise ValueError("construction_grid must be a boolean")
                draw_run(canvas, run, box, layer.get("fill", "#111827"), grid)
                entry.update({"geometry": geometry.relative_to(asset_root).as_posix(), "geometry_sha256": canonical_hash(design), "run_id": run["id"],
                              "text": run["text"], "actual_ink_bounds": run["ink_bounds"], "construction_grid": grid})
            elif kind in {"image", "logo", "surface"}:
                image, metadata = image_source(layer.get("source"))
                original_width, original_height = metadata.get("intrinsic_size_pt", image.size)
                fit, role = layer.get("fit", "contain"), layer.get("role", "subject")
                if fit not in {"contain", "cover"} or fit == "cover" and (role != "background" or kind != "image"):
                    raise ValueError("Cover is reserved for declared image backgrounds; subjects and logos must remain complete")
                if kind == "surface":
                    artwork, artwork_metadata = image_source(layer.get("artwork"))
                    mask, mask_metadata = image_source(layer["occlusion_mask"]) if layer.get("occlusion_mask") else (None, None)
                    image = project_surface(image, artwork, layer.get("corners"), mask)
                    entry["surface"] = {"artwork": artwork_metadata, "corners": layer["corners"], "occlusion_mask": mask_metadata,
                                        "projection": "inverse homography on the supplied real planar carrier"}
                scale = (max if fit == "cover" else min)(box[2]/original_width, box[3]/original_height)
                width, height = original_width*scale, original_height*scale
                x, y = box[0]+(box[2]-width)/2, box[1]+(box[3]-height)/2
                if fit == "cover":
                    canvas.saveState()
                    clip = canvas.beginPath()
                    clip.rect(*box)
                    canvas.clipPath(clip, fill=0, stroke=0)
                draw_image_top(canvas, image, x, y, width, height)
                if fit == "cover":
                    canvas.restoreState()
                ppi = 25.4/scale if metadata["kind"] == "raster" else None
                fill_ratio = min(width, box[2])*min(height, box[3])/(box[2]*box[3])
                entry.update({"source": metadata, "fit": fit, "role": role, "drawn_box_mm": [x, y, width, height],
                              "effective_ppi": ppi, "box_fill_ratio": fill_ratio, "original_file_unchanged": True})
                if ppi is not None and ppi < 150:
                    warnings.append({"code": "source-resolution", "source": metadata["path"], "effective_ppi": round(ppi, 2),
                                     "message": "Output DPI does not create additional source-image detail."})
                if kind != "logo" and fit == "contain" and fill_ratio < 0.5:
                    warnings.append({"code": "low-box-fill", "source": metadata["path"],
                                     "message": "Compare with the reference. Resize the authored region or supply a real background and complete foreground; do not crop the subject to hide empty space."})
                if kind == "surface" and artwork_metadata["kind"] == "raster":
                    points = [(point[0]*width, point[1]*height) for point in layer["corners"]]
                    edges = [math.dist(points[i], points[(i+1)%4]) for i in range(4)]
                    entry["surface"]["conservative_artwork_ppi"] = min(artwork.width/max(edges[0], edges[2])*25.4, artwork.height/max(edges[1], edges[3])*25.4)
            else:
                raise ValueError(f"Unsupported layer type: {kind}")
            log.append(entry)

    for index, page in enumerate(pages):
        identifier_page = safe_id(page.get("id"), f"page-{index+1}")
        if identifier_page in seen_pages:
            raise ValueError("Duplicate page ID")
        seen_pages.add(identifier_page)
        size = page.get("page_mm", specification.get("page_mm", [297, 420]))
        if not isinstance(size, list) or len(size) != 2:
            raise ValueError("page_mm must be [width,height]")
        _, _, width, height = enclosing_box([0, 0, *size], "page")
        if width > 1000 or height > 1000:
            raise ValueError("Page dimensions cannot exceed 1000 mm")
        canvas.setPageSize((width*MM, height*MM))
        canvas.saveState()
        canvas.translate(0, height*MM)
        canvas.scale(MM, -MM)
        background = page.get("background", specification.get("background", "#FFFFFF"))
        canvas.setFillColor(color(background))
        canvas.rect(0, 0, width, height, fill=1, stroke=0)
        page_log = {"id": identifier_page, "page": index+1, "page_mm": [width, height], "background": background, "layers": []}
        render_layers(page.get("layers", []), (0, 0), (width, height), page_log["layers"])
        canvas.restoreState()
        canvas.showPage()
        page_logs.append(page_log)
    canvas.save()
    images, raster_log = rasterize_pdf(pdf_path, output_dir, identifier, len(pages), dpi, rasterizer)
    manifest = {
        "schema_version": 1, "kind": "board-render", "status": "draft", "input_sha256": sha256(input_path.read_bytes()),
        "layout_sha256": canonical_hash(specification), "pdf_sha256": sha256(pdf_path.read_bytes()), "dpi": dpi, "color_space": "RGB working output",
        "font": {"family_file": metrics.source.name, "sha256": sha256(metrics.raw), "embedded": True} if metrics else None,
        "source_resolution_note": "PNG/JPG are actual renders of this PDF. Raster source detail remains limited by original pixels and displayed print size. SVG placements are rasterized; the original SVG source SHA is retained.",
        "visual_review_required": True, "pages": page_logs, "warnings": warnings, "rasterization": raster_log,
        "artifacts": [artifact(file, output_dir, "board") for file in [pdf_path, *images]],
    }
    write_json(output_dir/"board-manifest.json", manifest)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("layout", type=Path, help="Local board layout JSON with schema_version 1")
    parser.add_argument("--output-dir", required=True, type=Path, help="Version directory: identical results reuse it; changed results require a new directory")
    parser.add_argument("--font", type=Path, help="Local static TrueType font for body text; otherwise search installed fonts")
    parser.add_argument("--asset-root", type=Path, help="Allowed root for local assets; default the layout JSON directory")
    parser.add_argument("--dpi", type=int, default=300, help="Actual output DPI, 72 to 600; default 300")
    parser.add_argument("--rasterizer", choices=["auto", "pymupdf", "pdftoppm"], default="auto", help="Actual PDF rasterizer, never a simulated preview")
    args = parser.parse_args(argv)
    try:
        manifest = render_board(args.layout.resolve(), args.output_dir, args.font, args.dpi, args.rasterizer, args.asset_root)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(2, f"Board render failed: {exc}\n")
    print(json.dumps({"manifest": "board-manifest.json", "status": manifest["status"], "artifacts": len(manifest["artifacts"]), "warnings": len(manifest["warnings"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
