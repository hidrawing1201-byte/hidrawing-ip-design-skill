# Local rendering schema

Read this file when preparing JSON for the two deterministic renderers. These scripts consume agent-created geometry and layout decisions; they do not perform research, invent a visual direction, call image models, or certify originality.

## Run the tools

Run from the installed skill directory:

~~~sh
python scripts/render_lettering.py examples/lettering-geometry.json --output-dir WORK/outputs/lettering-v1
python scripts/render_board.py examples/board-layout.json --output-dir WORK/outputs/boards-v1
python scripts/render_board.py WORK/layout.json --asset-root WORK --font /your/static-font.ttf --output-dir WORK/outputs/boards-v1
~~~

Both CLIs support --help. Paths in JSON resolve relative to that JSON file. By default, referenced files must remain inside its directory. Pass --asset-root WORK explicitly when the JSON and assets occupy different subdirectories of the same project. HTTP URLs, file URLs, data URIs, shell commands, and paths escaping the allowed asset root are rejected. Font paths are an explicit CLI input and may point to an installed local font outside that root.

Dependencies are ordinary pip packages: reportlab, Pillow, fontTools. Actual PDF previews need PyMuPDF or Poppler pdftoppm on PATH. Self-contained SVG image/LOGO sources additionally need PyMuPDF. No HiDrawing account, service, private template, or bundled operating-system font is used.

The default output is 300dpi. --dpi accepts 72–600 for deliberately requested alternative renders; manifests report the actual value. --rasterizer auto selects PyMuPDF when installed, otherwise pdftoppm. The lettering CLI also accepts --rasterizer none as an explicit vector-only draft; it does not fabricate PNGs in that mode.

## Glyph geometry JSON

The schema is version 1. Each run has its own shared absolute coordinate system, with a top-left origin and downward y axis. Paths are already positioned in that coordinate system. The renderer does not translate each glyph by advance a second time.

~~~json
{
  "schema_version": 1,
  "id": "opaque-design-id",
  "theme": "Actual theme",
  "provenance": "original-paths",
  "skeleton_description": "Explain skeleton, weight and counter construction",
  "theme_basis": "Explain how documented theme structures informed those choices",
  "proof_page_mm": [297, 210],
  "runs": [{
    "id": "zh",
    "language": "zh",
    "text": "Actual characters",
    "view_box": [0, 0, 1000, 200],
    "grid": {"step": 20, "baseline": 180},
    "glyphs": [{
      "character": "One actual character",
      "path": "M ... Z",
      "advance": 200,
      "baseline": 180,
      "frame": [0, 0, 200, 200]
    }]
  }]
}
~~~

The ellipses above describe the schema and are not executable geometry. Use the complete, self-created example file for a runnable fixture.

Requirements:

- id and each run ID use ASCII letters, digits, underscores or hyphens. IDs are internal identifiers, not automatically printed labels.
- Supply 1–8 runs, each containing 1–128 glyphs. Joining glyph.character values must exactly recover run.text apart from spaces.
- Only SVG path d commands M L H V C S Q T A Z and their lowercase variants, finite numbers, spaces and numeric punctuation are accepted. No XML, SVG text node, image, external reference or executable expression is accepted as a glyph path.
- Every contour must close, and the path must have filled area. A single stroked centerline is rejected.
- Actual curve extrema are measured with fontTools BoundsPen. view_box and an optional frame must contain the complete measured ink, including curved extrema; disconnected outliers are not hidden by clipping.
- If frame is omitted, it is derived from the actual path bounds. Baselines, advances and grid steps remain explicit design measurements in the same coordinate units.
- The grid is limited to 200 intervals per axis. Its real baseline and each glyph baseline must fall inside the run view_box.
- provenance font-derived is rejected. Converting, outlining or recolouring an installed typeface is not accepted as original lettering.

The standalone proof optically fits measured visible ink. The grid proof fits the declared coordinate window so the entire construction frame remains visible. Within either proof, paths, frames, grid and baselines use the same drawing transform. Both transforms are logged. The board renderer references these exact same input paths.

Output files include editable proof/grid SVG, vector proof/grid PDF, PNG/JPG rendered from those PDFs, an editable geometry JSON copy, and lettering-manifest.json. The manifest binds geometry and files with SHA-256 and records measured glyph bounds. Mathematical geometry checks do not prove originality, recognisable characters, good spacing, or thematic quality. A real visual review is required before acceptance.

## Board layout JSON

All board and section boxes use millimetres: [x, y, width, height], top-left origin. Page size defaults to A3 portrait [297,420], but page_mm can be set globally or per page. There is no automatic column grid, colour theme, hero header, module count, caption, numbering or footer.

~~~json
{
  "schema_version": 1,
  "id": "boards",
  "page_mm": [297, 420],
  "pages": [{
    "id": "page-1",
    "background": "#FFFFFF",
    "layers": [
      {"type": "title", "geometry": "lettering.json", "run_id": "zh",
       "box": [15, 15, 267, 55], "fill": "#172A25"},
      {"type": "text", "role": "body", "text": "Exact approved copy",
       "box": [15, 80, 100, 25], "font_size_pt": 12, "fill": "#172A25"},
      {"type": "image", "role": "subject", "source": "assets/subject.png",
       "box": [125, 80, 157, 180], "fit": "contain"},
      {"type": "logo", "source": "assets/official-original.png",
       "box": [240, 290, 40, 20]}
    ]
  }]
}
~~~

Layer types:

| Type | Fields and behaviour |
| --- | --- |
| title | geometry local JSON path, run_id, box, fill. Optional construction_grid true draws the actual path grid for a typography module. Main lettering stays editable vector geometry. |
| text | text, box, font_size_pt, fill. role is body, section, caption, label or metadata. align is left/center/right; vertical_align is top/center/bottom; line_spacing defaults to 1.4. Explicit line breaks remain. Overflow raises an error instead of silently truncating or shrinking the text. |
| image | source local PNG/JPEG/WebP or self-contained SVG, box, fit contain or cover. cover is accepted only with role background. Complete subjects use contain. |
| logo | source original local image, box. Always keeps the entire original aspect ratio; cover is rejected. No recolouring or AI reconstruction occurs. SVG placement is rasterized for PDF embedding, while source SHA and intrinsic vector aspect ratio are retained. |
| section | box, optional background, and layers. Child boxes are local millimetres inside that section. Sections can nest up to eight levels. No titles, captions, borders, gaps or colours are invented. |
| rect | box, optional fill, optional stroke and width_mm. |
| line | points [[x1,y1],[x2,y2]], stroke, width_mm. Coordinates are local to the current page/section. |
| surface | source carrier image, artwork graphic, normalized corners, optional occlusion_mask, box. Uses an actual inverse homography; complete carrier stays contained. |

A surface's corners are [top-left, top-right, bottom-right, bottom-left] pairs in 0–1 coordinates of the supplied carrier image. They must form a convex, non-crossing quadrilateral. White mask pixels preserve the original foreground; black permits artwork, with intermediate values blending the occlusion strength. Mask alpha also controls its strength. The script does not infer carrier corners, create a true cup silhouette, add sticker die-cut paper, or solve cylindrical wrapping. Supply those real assets/composites and inspect the result. The included carrier is a synthetic test scene, not a photograph or finished product.

SVG image sources must be self-contained shape-based files with outlined lettering. Scripts, events, external resources, font-dependent text, image nodes, DOCTYPE/ENTITY declarations and remote stylesheets are rejected. Local fragment references such as gradients can remain. This restriction prevents silent brand-font substitution or hidden network requests.

## Fonts, colour and density

Body text uses an embedded static TrueType font. --font explicitly chooses the file. Otherwise, the script searches standard Windows, macOS and Linux font locations and ReportLab's installed fallback fonts for a face covering every character. It does not bundle a machine font, silently substitute missing CJK glyphs, or convert any font into an original title. Variable fonts and CFF-only faces require a static TrueType instance before use. Complex scripts may need a shaping-aware renderer beyond this helper.

Text placement uses measured visible glyph bounds rather than advance-box centring. English words wrap at spaces; CJK strings and overlong words can wrap by character. Final PDF pixels must still be inspected for recognition, optical alignment, clipping and overlap.

Working output is RGB, with no claim of print-shop ICC/CMYK certification. Source image pixels, source SHA, actual placement dimensions and effective PPI are logged. EXIF orientation is applied in memory; source files are not rewritten. A 300dpi export does not create additional source detail. Vector SVG sources have no native pixel PPI: their actual embedding rasterization is logged separately. Low source PPI and low contain fill ratios remain visible review warnings rather than being hidden by cropping.

## Output and project bookkeeping

Treat --output-dir as an immutable version directory. Rendering first completes in a private sibling staging directory. A new or empty destination receives the entire result in one directory rename, after successful PDF/preview/manifest generation. If rendering fails, no partial PDF, preview or manifest is published. A process killed before publication can leave a hidden .NAME.render-* staging directory; it is not a completed output or a source for delivery.

Repeating exactly the same inputs, sources, fonts, options and renderer dependencies in the same version directory is allowed only when the complete resulting file set and SHA-256 values match. Existing files are then left untouched, including their modification times. Changed geometry, layout, source assets, font, output DPI or dependencies can produce a different result: choose a new directory such as boards-v2. Additional user files or modified generated files also prevent reuse. The tool never repairs or overwrites a prior version, and there is no --force option. Register and review each new version separately in the project ledger.

Output paths containing symlinks, Windows junctions or other reparse points are rejected, including linked ancestors and entries inside existing output trees. Use the real dedicated directory path. Traversal and drive-relative output paths are also rejected. This prevents a version output from redirecting writes into another location; source assets remain governed by the separate allowed asset-root checks.

render_board.py writes one multi-page PDF plus each same-source PNG/JPG and board-manifest.json. A3 at 300dpi is normally 3508×4961 pixels; actual dimensions are read from the rendered image and recorded. Each preview records the exact source PDF SHA-256. The PDF is written in ReportLab invariant mode, so identical inputs and dependencies produce repeatable PDF bytes.

All output artifacts are marked draft. Geometry checks, real rasterization and a valid PDF do not mean the creative work passed review. After inspecting the proof/board against the references and approved copy, register actual files in the project ledger with project.py record, then accept them only with review evidence tied to their current SHA. Use build_delivery.py for the accepted final bundle. Do not use the self-made examples as a user's completed project.

Examples in examples/ are newly created CC0 fixtures: simple hand-built glyph geometry, a geometric subject, a placeholder mark and a synthetic carrier/mask. They contain no private materials, real official logo, imported competition artwork, machine font or paid generated media.
