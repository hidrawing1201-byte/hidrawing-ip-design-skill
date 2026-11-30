"""Shared local-only geometry, font, image and PDF raster helpers."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import os
import platform
import re
import shutil
import stat
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from xml.sax.saxutils import escape

from PIL import Image, ImageChops, ImageOps
from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont as ToolsFont
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont as PdfFont

MM = 72 / 25.4
PATH_RE = re.compile(r"^[MmLlHhVvCcSsQqTtAaZzEe0-9\s.,+\-]+$")
NUMBER_RE = re.compile(r"[-+]?(?:\d*\.?\d+)(?:[eE][-+]?\d+)?")
MEDIA = {".pdf": "application/pdf", ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".json": "application/json"}


def _linked_file(info) -> bool:
    # Windows junctions and other reparse points must not hide behind resolve().
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def _check_output_path(path: Path) -> None:
    for component in reversed((path, *path.parents)):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if _linked_file(info):
            raise ValueError("Output paths cannot contain symlinks, junctions or reparse points")
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("Output path and its ancestors must be directories")


def _output_tree(path: Path) -> dict:
    """Fingerprint regular files and directories without following any links."""
    _check_output_path(path)
    tree = {}

    def visit(directory):
        for child in directory.iterdir():
            info = child.lstat()
            name = child.relative_to(path).as_posix()
            if _linked_file(info):
                raise ValueError("Existing output trees cannot contain symlinks, junctions or reparse points")
            if stat.S_ISDIR(info.st_mode):
                tree[name] = ("directory",)
                visit(child)
            elif stat.S_ISREG(info.st_mode):
                digest = hashlib.sha256()
                with child.open("rb") as source:
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(block)
                tree[name] = ("file", info.st_size, digest.hexdigest())
            else:
                raise ValueError("Output trees must contain only regular files and directories")

    visit(path)
    return tree


def publish_render(output_dir: Path, renderer: Callable[[Path], dict]) -> dict:
    """Render privately, then publish a complete immutable version directory.

    Existing bytes are never opened for writing. An exact file-set/hash match is
    reusable; any change requires a new output directory. Concurrent publishers
    cannot replace a nonempty directory, including on POSIX.
    """
    requested = Path(output_dir).expanduser()
    if ".." in requested.parts or requested.drive and not requested.is_absolute():
        raise ValueError("Output directory must not use traversal or a drive-relative path")
    destination = requested if requested.is_absolute() else Path.cwd()/requested
    if destination == destination.parent:
        raise ValueError("Choose a dedicated version directory, not a filesystem root")
    _check_output_path(destination)
    if destination.exists():
        _output_tree(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _check_output_path(destination)
    parent_identity = destination.parent.stat()
    prefix = f".{destination.name}.render-"
    staging = Path(tempfile.mkdtemp(prefix=prefix, dir=destination.parent))
    staging_identity = staging.lstat()
    try:
        manifest = renderer(staging)
        generated = _output_tree(staging)
        if not generated:
            raise ValueError("Rendering produced no files; nothing was published")
        _check_output_path(destination)
        current_parent = destination.parent.stat()
        if not os.path.samestat(parent_identity, current_parent):
            raise ValueError("Output parent changed during rendering; nothing was published")
        if destination.exists():
            existing = _output_tree(destination)
            if existing:
                if existing == generated:
                    return manifest
                raise ValueError("Output directory contains different files. Choose a new version directory; existing outputs were preserved")
            # Only an empty directory may be removed. rmdir fails if another
            # process has added anything; no recursive removal of user work.
            destination.rmdir()
        try:
            staging.rename(destination)
        except OSError:
            # A competing completed publish may have won after our last check.
            # Never replace it: accept only an exact, link-free content match.
            _check_output_path(destination)
            if destination.is_dir():
                if _output_tree(destination) == generated:
                    return manifest
                raise ValueError("Output directory contains different files. Choose a new version directory; existing outputs were preserved")
            raise
        staging = None
        return manifest
    finally:
        if staging is not None:
            # This is our own random sibling, never the requested output tree.
            # Check its absolute target and identity before recursive cleanup.
            _check_output_path(staging)
            if (staging.resolve().parent != destination.parent.resolve()
                    or not staging.name.startswith(prefix)
                    or not os.path.samestat(staging_identity, staging.lstat())):
                raise RuntimeError("Staging path changed; cleanup refused")
            shutil.rmtree(staging)


def finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number")
    return float(value)


def color(value: str):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        raise ValueError("Colours must be explicit #RRGGBB values")
    return HexColor(value)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_hash(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def artifact(path: Path, output_dir: Path, role: str) -> dict:
    data = path.read_bytes()
    return {"path": path.relative_to(output_dir).as_posix(), "media_type": MEDIA.get(path.suffix.lower(), "application/octet-stream"),
            "sha256": sha256(data), "bytes": len(data), "role": role, "status": "draft"}


def safe_id(value: Any, fallback: str) -> str:
    value = str(value or fallback)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", value):
        raise ValueError("IDs must contain only letters, digits, hyphens or underscores")
    return value


def load_json(path: Path) -> dict:
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("JSON input exceeds 8 MB")
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError("Input must be a JSON object")
    if value.get("schema_version") != 1:
        raise ValueError("Expected schema_version 1")
    return value


def local_asset(value: Any, json_dir: Path, asset_root: Path) -> Path:
    if not isinstance(value, str) or not value or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", value) or value.lower().startswith(("data:", "javascript:", "file:")):
        raise ValueError("Assets must be local file paths, never URLs or data URIs")
    source = (json_dir / value).resolve() if not Path(value).is_absolute() else Path(value).resolve()
    try:
        source.relative_to(asset_root.resolve())
    except ValueError as exc:
        raise ValueError("Asset is outside the allowed asset root; explicitly pass --asset-root for your project") from exc
    if not source.is_file():
        raise ValueError(f"Local asset does not exist: {value}")
    if source.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("Individual asset exceeds 64 MB")
    return source


class FilledPathPen(BasePen):
    """Parse only geometry. Reject open or zero-area title skeletons."""

    def __init__(self):
        super().__init__(None)
        self.ops = []
        self.open = False
        self.contours = []
        self.points = []
        self.current = (0.0, 0.0)

    def _moveTo(self, point):
        if self.open:
            raise ValueError("Each title contour must close with Z")
        self.open = True
        self.current = point
        self.points = [point]
        self.ops.append(("M", point))

    def _lineTo(self, point):
        self.points.append(point)
        self.current = point
        self.ops.append(("L", point))

    def _curveToOne(self, first, second, end):
        start = self.current
        for index in range(1, 17):
            t = index / 16
            self.points.append(tuple((1-t)**3*start[d] + 3*(1-t)**2*t*first[d] + 3*(1-t)*t*t*second[d] + t**3*end[d] for d in (0, 1)))
        self.current = end
        self.ops.append(("C", first, second, end))

    def _closePath(self):
        self.ops.append(("Z",))
        self.contours.append(self.points)
        self.open = False

    def _endPath(self):
        raise ValueError("Each title contour must close with Z; stroked skeletons are not filled glyph designs")

    def check_area(self):
        area = 0.0
        for points in self.contours:
            area += abs(sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(points, points[1:]+points[:1]))) / 2
        if area <= 1e-8:
            raise ValueError("Glyph has no filled area")


def parse_glyph_path(value: Any):
    if not isinstance(value, str) or len(value) > 200_000 or not PATH_RE.fullmatch(value):
        raise ValueError("Glyph path must contain only SVG path commands and finite numeric coordinates")
    if not all(math.isfinite(float(match.group())) for match in NUMBER_RE.finditer(value)):
        raise ValueError("Non-finite path coordinates are forbidden")
    pen, bounds = FilledPathPen(), BoundsPen(None)
    try:
        parse_path(value, pen)
        parse_path(value, bounds)
        pen.check_area()
    except (ValueError, IndexError, AssertionError, TypeError) as exc:
        raise ValueError(f"Invalid filled glyph path: {exc}") from exc
    if bounds.bounds is None or not all(math.isfinite(number) for number in bounds.bounds):
        raise ValueError("Glyph path has no finite visible bounds")
    return pen.ops, tuple(bounds.bounds)


def enclosing_box(value: Any, label: str):
    if not isinstance(value, list) or len(value) != 4:
        raise ValueError(f"{label} must be [x,y,width,height]")
    x, y, width, height = [finite(number, label) for number in value]
    if width <= 0 or height <= 0:
        raise ValueError(f"{label} width and height must be positive")
    return x, y, width, height


def assert_contains(frame, bounds, label):
    x, y, width, height = frame
    left, top, right, bottom = bounds
    if left < x-1e-5 or top < y-1e-5 or right > x+width+1e-5 or bottom > y+height+1e-5:
        raise ValueError(f"{label} does not contain the actual path ink")


def validate_design(design: dict) -> list[dict]:
    if design.get("provenance") != "original-paths":
        raise ValueError("Only declared original-paths are accepted; converting a system font is not original glyph design")
    for field in ("theme", "skeleton_description", "theme_basis"):
        if not isinstance(design.get(field), str) or not design[field].strip():
            raise ValueError(f"Missing design rationale: {field}")
    runs = design.get("runs")
    if not isinstance(runs, list) or not 1 <= len(runs) <= 8:
        raise ValueError("Design requires 1 to 8 lettering runs")
    ids = set()
    result = []
    for run in runs:
        identifier = safe_id(run.get("id"), "run")
        if identifier in ids:
            raise ValueError("Duplicate lettering run ID")
        ids.add(identifier)
        view = enclosing_box(run.get("view_box"), "view_box")
        grid = run.get("grid", {})
        step, baseline = finite(grid.get("step"), "grid step"), finite(grid.get("baseline"), "grid baseline")
        if step <= 0 or max(view[2]/step, view[3]/step) > 200 or not view[1] <= baseline <= view[1]+view[3]:
            raise ValueError("Grid must use actual coordinate units and a baseline inside view_box; maximum 200 intervals per axis")
        glyphs = run.get("glyphs")
        if not isinstance(glyphs, list) or not 1 <= len(glyphs) <= 128:
            raise ValueError("Each run needs 1 to 128 actual glyph geometries")
        text = run.get("text")
        if not isinstance(text, str) or "".join(g.get("character", "") for g in glyphs).replace(" ", "") != "".join(text.split()):
            raise ValueError("Glyph characters must exactly reproduce the run text in order")
        prepared, all_bounds = [], []
        for glyph in glyphs:
            ops, bounds = parse_glyph_path(glyph.get("path"))
            assert_contains(view, bounds, "view_box")
            frame = enclosing_box(glyph["frame"], "glyph frame") if "frame" in glyph else (bounds[0], bounds[1], bounds[2]-bounds[0], bounds[3]-bounds[1])
            assert_contains(frame, bounds, "glyph frame")
            assert_contains(view, (frame[0], frame[1], frame[0]+frame[2], frame[1]+frame[3]), "view_box")
            advance, glyph_baseline = finite(glyph.get("advance"), "advance"), finite(glyph.get("baseline"), "glyph baseline")
            if advance <= 0 or not view[1] <= glyph_baseline <= view[1]+view[3]:
                raise ValueError("Advance must be positive and baseline must use the same path coordinate system")
            prepared.append({**glyph, "ops": ops, "ink_bounds": bounds, "frame": frame})
            all_bounds.append(bounds)
        ink = (min(b[0] for b in all_bounds), min(b[1] for b in all_bounds), max(b[2] for b in all_bounds), max(b[3] for b in all_bounds))
        result.append({**run, "id": identifier, "view_box": view, "glyphs": prepared, "ink_bounds": ink})
    return result


def run_transform(run, box, construction_grid=False):
    if construction_grid:
        left, top, width, height = run["view_box"]
    else:
        left, top, right, bottom = run["ink_bounds"]
        width, height = right-left, bottom-top
    x, y, box_width, box_height = box
    scale = min(box_width/width, box_height/height)
    return x+(box_width-width*scale)/2-left*scale, y+(box_height-height*scale)/2-top*scale, scale


def draw_run(canvas, run, box, fill="#111827", construction_grid=False):
    """Canvas coordinates at this entry point are SVG-like: top-left, y down."""
    ox, oy, scale = run_transform(run, box, construction_grid)
    canvas.saveState()
    canvas.translate(ox, oy)
    canvas.scale(scale, scale)
    if construction_grid:
        x, y, width, height = run["view_box"]
        step = run["grid"]["step"]
        canvas.setStrokeColor(color("#B7D7ED"))
        canvas.setLineWidth(0.15/scale)
        for index in range(math.ceil(x/step), math.floor((x+width)/step)+1):
            canvas.line(index*step, y, index*step, y+height)
        for index in range(math.ceil(y/step), math.floor((y+height)/step)+1):
            canvas.line(x, index*step, x+width, index*step)
    canvas.setFillColor(color(fill))
    for glyph in run["glyphs"]:
        path = canvas.beginPath()
        for op in glyph["ops"]:
            if op[0] == "M":
                path.moveTo(*op[1])
            elif op[0] == "L":
                path.lineTo(*op[1])
            elif op[0] == "C":
                path.curveTo(*(op[1]+op[2]+op[3]))
            elif op[0] == "Z":
                path.close()
        canvas.drawPath(path, fill=1, stroke=0, fillMode=1)
        if construction_grid:
            x, y, width, height = glyph["frame"]
            canvas.setStrokeColor(color("#2780AA"))
            canvas.setLineWidth(0.25/scale)
            canvas.rect(x, y, width, height, fill=0, stroke=1)
            canvas.setStrokeColor(color("#D95353"))
            canvas.line(x, glyph["baseline"], x+width, glyph["baseline"])
    if construction_grid:
        x, y, width, _ = run["view_box"]
        canvas.setStrokeColor(color("#B22F35"))
        canvas.setLineWidth(0.35/scale)
        canvas.line(x, run["grid"]["baseline"], x+width, run["grid"]["baseline"])
    canvas.restoreState()


def run_svg(run, box, fill="#111827", construction_grid=False):
    ox, oy, scale = run_transform(run, box, construction_grid)
    pieces = []
    if construction_grid:
        x, y, width, height = run["view_box"]
        step = run["grid"]["step"]
        for index in range(math.ceil(x/step), math.floor((x+width)/step)+1):
            pieces.append(f'<path d="M{index*step} {y}V{y+height}" fill="none" stroke="#B7D7ED" stroke-width="{0.15/scale}"/>')
        for index in range(math.ceil(y/step), math.floor((y+height)/step)+1):
            pieces.append(f'<path d="M{x} {index*step}H{x+width}" fill="none" stroke="#B7D7ED" stroke-width="{0.15/scale}"/>')
    for glyph in run["glyphs"]:
        pieces.append(f'<path d="{escape(glyph["path"], {chr(34): "&quot;"})}" fill="{fill}"/>')
        if construction_grid:
            x, y, width, height = glyph["frame"]
            pieces.append(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" fill="none" stroke="#2780AA" stroke-width="{0.25/scale}"/>')
            pieces.append(f'<path d="M{x} {glyph["baseline"]}H{x+width}" fill="none" stroke="#D95353" stroke-width="{0.25/scale}"/>')
    if construction_grid:
        x, _, width, _ = run["view_box"]
        pieces.append(f'<path d="M{x} {run["grid"]["baseline"]}H{x+width}" fill="none" stroke="#B22F35" stroke-width="{0.35/scale}"/>')
    return f'<g transform="translate({ox} {oy}) scale({scale})">{"".join(pieces)}</g>'


def rasterize_pdf(pdf_path: Path, output_dir: Path, prefix: str, expected_pages: int, dpi=300, engine="auto"):
    if not isinstance(dpi, int) or not 72 <= dpi <= 600:
        raise ValueError("DPI must be an integer from 72 to 600")
    if engine == "none":
        return [], {"engine": "none", "visual_review_required": True}
    fitz = None
    if engine in ("auto", "pymupdf"):
        try:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
        except ImportError:
            if engine == "pymupdf":
                raise ValueError("PyMuPDF is unavailable; install PyMuPDF or select pdftoppm")
    executable = shutil.which("pdftoppm") if fitz is None else None
    if fitz is None and executable is None:
        raise ValueError("No PDF rasterizer found. Install PyMuPDF with pip or install Poppler pdftoppm on PATH")
    if engine not in ("auto", "pymupdf", "pdftoppm"):
        raise ValueError("Unknown rasterizer")
    paths = []
    if fitz is not None:
        with fitz.open(pdf_path) as document:
            if len(document) != expected_pages:
                raise ValueError("PDF page count does not match requested render")
            for index, page in enumerate(document):
                png = output_dir / f"{prefix}-{index+1:02d}.png"
                pixmap = page.get_pixmap(matrix=fitz.Matrix(dpi/72, dpi/72), alpha=False)
                pixmap.set_dpi(dpi, dpi)
                pixmap.save(png)
                paths.append(png)
        info = {"engine": "pymupdf", "version": importlib.metadata.version("PyMuPDF")}
    else:
        for index in range(expected_pages):
            png = output_dir / f"{prefix}-{index+1:02d}.png"
            subprocess.run([executable, "-f", str(index+1), "-l", str(index+1), "-singlefile", "-r", str(dpi), "-png", str(pdf_path), str(png.with_suffix(""))],
                           check=True, timeout=120, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            paths.append(png)
        info = {"engine": "pdftoppm"}
    result = []
    for png in paths:
        with Image.open(png) as source:
            image = source.convert("RGB")
            image.save(png, dpi=(dpi, dpi))
            jpg = png.with_suffix(".jpg")
            image.save(jpg, quality=95, subsampling=0, dpi=(dpi, dpi))
            pixels = list(image.size)
        result.extend([png, jpg])
        info.setdefault("pages", []).append({"png": png.name, "jpg": jpg.name, "pixels": pixels, "dpi": dpi, "rendered_from_pdf_sha256": sha256(pdf_path.read_bytes())})
    return result, info


@dataclass
class FontMetrics:
    source: Path

    def __post_init__(self):
        self.raw = self.source.read_bytes()
        self.font = ToolsFont(self.source)
        if "glyf" not in self.font or "fvar" in self.font:
            raise ValueError("Body font must be a static TrueType face; supply a static .ttf font")
        self.cmap = self.font.getBestCmap() or {}
        self.glyph_set = self.font.getGlyphSet()
        self.units = self.font["head"].unitsPerEm
        self.name = "Body-" + sha256(self.raw)[:16]
        pdfmetrics.registerFont(PdfFont(self.name, str(self.source)))
        self.cache = {}

    def missing(self, text):
        return sorted({char for char in text if not char.isspace() and ord(char) not in self.cmap})

    def ink(self, text, size):
        pen_x = 0
        bounds = []
        for char in text:
            name = self.cmap.get(ord(char))
            if name is None:
                if char.isspace():
                    pen_x += self.units/3
                    continue
                raise ValueError("Body font is missing glyph: " + char)
            if name not in self.cache:
                pen = BoundsPen(self.glyph_set)
                self.glyph_set[name].draw(pen)
                self.cache[name] = pen.bounds
            bbox = self.cache[name]
            if bbox:
                bounds.append((pen_x+bbox[0], bbox[1], pen_x+bbox[2], bbox[3]))
            pen_x += self.font["hmtx"][name][0]
        scale = size/self.units
        if not bounds:
            return (0, 0, 0, 0)
        return tuple(value*scale for value in (min(b[0] for b in bounds), min(b[1] for b in bounds), max(b[2] for b in bounds), max(b[3] for b in bounds)))


def find_body_font(text: str, explicit: str | None = None) -> FontMetrics:
    if explicit:
        source = Path(explicit).expanduser().resolve()
        if not source.is_file():
            raise ValueError("The explicitly supplied --font file does not exist")
        metrics = FontMetrics(source)
        missing = metrics.missing(text)
        if missing:
            raise ValueError("The supplied font is missing glyphs: " + "".join(missing[:24]))
        return metrics
    roots = []
    system = platform.system()
    if system == "Windows":
        windows = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
        if windows:
            roots.append(Path(windows)/"Fonts")
        roots.append(Path.home()/"AppData/Local/Microsoft/Windows/Fonts")
    elif system == "Darwin":
        roots.extend([Path("/Library/Fonts"), Path("/System/Library/Fonts"), Path.home()/"Library/Fonts"])
    else:
        roots.extend([Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), Path.home()/".local/share/fonts", Path.home()/".fonts"])
    import reportlab
    roots.append(Path(reportlab.__file__).parent/"fonts")
    candidates = list(dict.fromkeys(path for root in roots if root.exists() for path in root.rglob("*.ttf")))
    preferences = ("notosanssc", "notosanscjk", "sourcehansans", "dejavusans", "liberationsans", "vera", "arial")
    candidates.sort(key=lambda file: (next((index for index, token in enumerate(preferences) if token in file.stem.lower().replace("-", "").replace(" ", "")), len(preferences)), file.as_posix()))
    for candidate in candidates[:2000]:
        try:
            font = ToolsFont(candidate, lazy=True)
            cmap = font.getBestCmap() or {}
            weight = font["OS/2"].usWeightClass if "OS/2" in font else 400
            acceptable = "glyf" in font and "fvar" not in font and 300 <= weight <= 700 and all(char.isspace() or ord(char) in cmap for char in text)
            font.close()
            if acceptable:
                return FontMetrics(candidate)
        except Exception:
            continue
    raise ValueError("No installed TrueType font covers all body characters. Supply --font path/to/static.ttf; no silent missing-glyph substitution is performed")


def external_svg_url(value):
    return any(not re.fullmatch(r"#[A-Za-z_][A-Za-z0-9_.:-]*", match.group(1).strip().strip(chr(34)+chr(39)).strip())
               for match in re.finditer(r"url\s*\(([^)]*)\)", value, re.IGNORECASE))


def validate_svg_source(data: bytes):
    if re.search(br"<!DOCTYPE|<!ENTITY", data, re.IGNORECASE):
        raise ValueError("SVG DOCTYPE and ENTITY declarations are forbidden")
    if re.search(br"<\?(?!xml(?:\s|\?>))", data, re.IGNORECASE):
        raise ValueError("SVG processing instructions such as external stylesheets are forbidden")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValueError("Invalid SVG source") from exc
    for node in root.iter():
        tag = node.tag.split("}")[-1].lower()
        if tag in {"script", "foreignobject", "text", "image", "iframe", "audio", "video", "animate", "set", "animatetransform"}:
            raise ValueError("SVG sources must be self-contained vector shapes with outlined text; no scripts, images or font-dependent text")
        for key, value in node.attrib.items():
            name = key.split("}")[-1].lower()
            if name.startswith("on") or name == "base" or name in {"href", "src"} and not value.startswith("#"):
                raise ValueError("External or executable SVG references are forbidden")
            if "\\" in value:
                raise ValueError("Obfuscated SVG attribute escapes are not supported")
            if external_svg_url(value):
                raise ValueError("SVG URLs must be local fragment references")
        if tag == "style" and ("\\" in (node.text or "") or re.search(r"@import", node.text or "", re.IGNORECASE) or external_svg_url(node.text or "")):
            raise ValueError("External SVG stylesheets are forbidden")


def load_image(source: Path, svg_dpi=300):
    data = source.read_bytes()
    if source.suffix.lower() == ".svg":
        validate_svg_source(data)
        try:
            try:
                import pymupdf as fitz
            except ImportError:
                import fitz
        except ImportError as exc:
            raise ValueError("SVG image sources require PyMuPDF; alternatively supply the original raster image") from exc
        document = fitz.open(stream=data, filetype="svg")
        page = document[0]
        intrinsic = [page.rect.width, page.rect.height]
        scale = min(svg_dpi/72, 6000/max(intrinsic))
        pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=True)
        image = Image.frombytes("RGBA", (pixmap.width, pixmap.height), pixmap.samples)
        document.close()
        return image, {"kind": "vector", "original_sha256": sha256(data), "source_pixels": None, "intrinsic_size_pt": intrinsic,
                       "embedding_pixels": [image.width, image.height], "embedding_rasterization_dpi": scale*72}
    with Image.open(source) as raw:
        if raw.width*raw.height > 80_000_000:
            raise ValueError("Raster asset exceeds 80 million pixels")
        metadata = {"kind": "raster", "original_sha256": sha256(data), "source_pixels": [raw.width, raw.height], "source_dpi_tag": list(raw.info.get("dpi", [])), "source_mode": raw.mode}
        image = ImageOps.exif_transpose(raw).convert("RGBA")
        metadata["display_pixels"] = [image.width, image.height]
    return image, metadata


def draw_image_top(canvas, image, x, y, width, height):
    canvas.saveState()
    canvas.translate(x, y+height)
    canvas.scale(1, -1)
    canvas.drawImage(ImageReader(image), 0, 0, width=width, height=height, mask="auto")
    canvas.restoreState()


def solve_linear(matrix):
    count = len(matrix)
    for column in range(count):
        pivot = max(range(column, count), key=lambda row: abs(matrix[row][column]))
        if abs(matrix[pivot][column]) < 1e-12:
            raise ValueError("Carrier corners define a degenerate perspective plane")
        matrix[column], matrix[pivot] = matrix[pivot], matrix[column]
        divisor = matrix[column][column]
        matrix[column] = [value/divisor for value in matrix[column]]
        for row in range(count):
            if row != column:
                factor = matrix[row][column]
                matrix[row] = [a-factor*b for a, b in zip(matrix[row], matrix[column])]
    return [row[-1] for row in matrix]


def project_surface(scene: Image.Image, artwork: Image.Image, corners, occlusion_mask=None):
    if not isinstance(corners, list) or len(corners) != 4 or any(not isinstance(point, list) or len(point) != 2 for point in corners):
        raise ValueError("Surface corners must be four normalized pairs ordered top-left, top-right, bottom-right, bottom-left")
    corners = [[finite(value, "surface corner") for value in point] for point in corners]
    if any(not 0 <= value <= 1 for point in corners for value in point):
        raise ValueError("Surface corners must lie inside 0..1")
    crosses = []
    for index, point in enumerate(corners):
        other, after = corners[(index+1)%4], corners[(index+2)%4]
        crosses.append((other[0]-point[0])*(after[1]-other[1])-(other[1]-point[1])*(after[0]-other[0]))
    if any(abs(value) < 1e-7 for value in crosses) or not (all(value > 0 for value in crosses) or all(value < 0 for value in crosses)):
        raise ValueError("Surface corners must form a convex non-crossing quadrilateral")
    width, height = scene.size
    destinations = [(point[0]*(width-1), point[1]*(height-1)) for point in corners]
    source = [(0, 0), (artwork.width-1, 0), (artwork.width-1, artwork.height-1), (0, artwork.height-1)]
    matrix = []
    for (x, y), (u, v) in zip(destinations, source):
        matrix.extend([[x, y, 1, 0, 0, 0, -u*x, -u*y, u], [0, 0, 0, x, y, 1, -v*x, -v*y, v]])
    coefficients = solve_linear(matrix)
    projected = artwork.convert("RGBA").transform(scene.size, Image.Transform.PERSPECTIVE, coefficients, resample=Image.Resampling.BICUBIC)
    # Perspective extrapolation outside the real carrier is explicitly masked away.
    from PIL import ImageDraw
    carrier_mask = Image.new("L", scene.size, 0)
    ImageDraw.Draw(carrier_mask).polygon(destinations, fill=255)
    alpha = ImageChops.multiply(projected.getchannel("A"), carrier_mask)
    if occlusion_mask is not None:
        mask = occlusion_mask.convert("RGBA").resize(scene.size, Image.Resampling.NEAREST)
        strength = ImageChops.multiply(mask.convert("L"), mask.getchannel("A"))
        alpha = ImageChops.multiply(alpha, ImageChops.invert(strength))
    projected.putalpha(alpha)
    return Image.alpha_composite(scene.convert("RGBA"), projected)
