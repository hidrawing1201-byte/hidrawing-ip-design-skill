"""Offline integration tests using only self-created geometry and temporary assets."""
from __future__ import annotations
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from PIL import Image
try:
    import pymupdf as fitz
except ImportError:
    import fitz

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT/"skills/hidrawing-ip-design"
sys.path.insert(0, str(SKILL/"scripts"))
from render_common import (MM, canonical_hash, find_body_font, load_image, local_asset,
                           parse_glyph_path, project_surface, rasterize_pdf, validate_design,
                           validate_svg_source, publish_render)
from render_lettering import render_lettering
from render_board import render_board, wrap_text


class RenderingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.font = find_body_font("Visible ink alignment Fixture body 123")

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name).resolve()
        self.geometry = json.loads((SKILL/"examples/lettering-geometry.json").read_text(encoding="utf-8-sig"))
        self.geometry_path = self.write_json("geometry.json", self.geometry)

    def tearDown(self):
        self.temporary.cleanup()

    def write_json(self, name, value):
        path = self.root/name
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return path

    def board(self, layers, **extra):
        return self.write_json("board.json", {"schema_version": 1, "id": "test-board", "pages": [
            {"id": "page-1", "background": "#FFFFFF", "layers": layers}], **extra})

    def output_bytes(self, output):
        return {file.relative_to(output).as_posix(): file.read_bytes()
                for file in output.rglob("*") if file.is_file()}

    def test_repeated_renders_reuse_bytes_and_changed_geometry_or_layout_preserves_every_file(self):
        lettering = self.root/"lettering-v1"
        proof = render_lettering(self.geometry_path, lettering, dpi=72)
        before = self.output_bytes(lettering)
        mtimes = {name: (lettering/name).stat().st_mtime_ns for name in before}
        self.assertEqual(proof, render_lettering(self.geometry_path, lettering, dpi=72))
        self.assertEqual(before, self.output_bytes(lettering))
        self.assertEqual(mtimes, {name: (lettering/name).stat().st_mtime_ns for name in before})
        self.geometry["theme_basis"] += " Revised design rationale."
        self.geometry["runs"][0]["glyphs"][0]["path"] = self.geometry["runs"][0]["glyphs"][0]["path"].replace("10", "12")
        self.write_json("geometry.json", self.geometry)
        with self.assertRaisesRegex(ValueError, "new version directory"):
            render_lettering(self.geometry_path, lettering, dpi=72)
        self.assertEqual(before, self.output_bytes(lettering))

        board = self.root/"board-v1"
        layout = self.board([{"type": "rect", "box": [2, 2, 12, 12], "fill": "#123456"}], page_mm=[30, 30])
        result = render_board(layout, board, dpi=72)
        before = self.output_bytes(board)
        mtimes = {name: (board/name).stat().st_mtime_ns for name in before}
        self.assertEqual(result, render_board(layout, board, dpi=72))
        self.assertEqual(mtimes, {name: (board/name).stat().st_mtime_ns for name in before})
        layout = self.board([{"type": "rect", "box": [2, 2, 12, 12], "fill": "#654321"}], page_mm=[30, 30])
        with self.assertRaisesRegex(ValueError, "new version directory"):
            render_board(layout, board, dpi=72)
        self.assertEqual(before, self.output_bytes(board))
        # An actual next version works while the earlier version remains intact.
        render_board(layout, self.root/"board-v2", dpi=72)
        self.assertEqual(before, self.output_bytes(board))

    def test_changed_source_extra_files_and_tampered_outputs_are_never_overwritten(self):
        source = self.root/"source.png"
        Image.new("RGB", (20, 20), "red").save(source)
        layout = self.board([{"type": "image", "source": "source.png", "box": [2, 2, 20, 20]}], page_mm=[30, 30])
        output = self.root/"immutable"
        render_board(layout, output, dpi=72)
        before = self.output_bytes(output)
        Image.new("RGB", (20, 20), "blue").save(source)
        with self.assertRaisesRegex(ValueError, "new version directory"):
            render_board(layout, output, dpi=72)
        self.assertEqual(before, self.output_bytes(output))
        Image.new("RGB", (20, 20), "red").save(source)
        (output/"user-note.txt").write_text("Keep this file", encoding="utf-8")
        before = self.output_bytes(output)
        with self.assertRaisesRegex(ValueError, "new version directory"):
            render_board(layout, output, dpi=72)
        self.assertEqual(before, self.output_bytes(output))
        (output/"user-note.txt").unlink()
        (output/"test-board.pdf").write_bytes(b"user modified this previously generated file")
        before = self.output_bytes(output)
        with self.assertRaisesRegex(ValueError, "new version directory"):
            render_board(layout, output, dpi=72)
        self.assertEqual(before, self.output_bytes(output))

    def test_failed_rasterization_publishes_nothing_and_preserves_existing_versions(self):
        layout = self.board([{"type": "rect", "box": [2, 2, 12, 12], "fill": "#123456"}], page_mm=[30, 30])

        def fail_after_partial_preview(pdf, staging, *args):
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
            (staging/"incomplete.png").write_bytes(b"incomplete preview")
            raise RuntimeError("Injected renderer failure")

        for module, call in [
            ("render_lettering", lambda out: render_lettering(self.geometry_path, out, dpi=72)),
            ("render_board", lambda out: render_board(layout, out, dpi=72)),
        ]:
            with self.subTest(renderer=module):
                existing = self.root/f"{module}-existing"
                call(existing)
                before = self.output_bytes(existing)
                fresh = self.root/f"{module}-fresh"
                empty = self.root/f"{module}-empty"
                empty.mkdir()
                with patch(f"{module}.rasterize_pdf", side_effect=fail_after_partial_preview):
                    for output in (existing, fresh, empty):
                        with self.assertRaisesRegex(RuntimeError, "Injected"):
                            call(output)
                self.assertEqual(before, self.output_bytes(existing))
                self.assertFalse(fresh.exists())
                self.assertEqual(list(empty.iterdir()), [])
        self.assertFalse(list(self.root.glob(".*.render-*")))

    def test_output_symlinks_junctions_and_linked_ancestors_are_rejected_before_writes(self):
        target = self.root/"do-not-touch"
        target.mkdir()
        (target/"sentinel.bin").write_bytes(b"Original bytes must remain intact")
        link = self.root/"redirect"
        try:
            link.symlink_to(target, target_is_directory=True)
        except OSError:
            if os.name != "nt":
                self.skipTest("This host cannot create directory symlinks")
            result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, timeout=20)
            if result.returncode != 0:
                self.skipTest("This host cannot create symlinks or junctions")
        before = self.output_bytes(target)
        layout = self.board([], page_mm=[30, 30])
        for output in (link, link/"nested"):
            with self.subTest(output=output), self.assertRaisesRegex(ValueError, "symlinks|junctions"):
                render_lettering(self.geometry_path, output, dpi=72)
        # Exercise the CLI too: resolving --output-dir first would conceal links.
        for script, source in (("render_lettering.py", self.geometry_path), ("render_board.py", layout)):
            result = subprocess.run([sys.executable, str(SKILL/"scripts"/script), str(source),
                                     "--output-dir", str(link/"nested"), "--dpi", "72"], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 2)
            self.assertRegex(result.stderr, "symlinks|junctions")
        if os.name == "nt":
            junction = self.root/"junction"
            result = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(target)], capture_output=True, timeout=20)
            self.assertEqual(result.returncode, 0)
            with self.assertRaisesRegex(ValueError, "symlinks|junctions"):
                render_board(layout, junction/"nested", dpi=72)
        container = self.root/"linked-tree"
        container.mkdir()
        # Move only our link itself, retaining its original target, inside a tree.
        link.rename(container/"redirect")
        with self.assertRaisesRegex(ValueError, "symlinks|junctions"):
            render_lettering(self.geometry_path, container, dpi=72)
        self.assertEqual(before, self.output_bytes(target))
        self.assertFalse((target/"nested").exists())

    def test_competing_publishers_reuse_identical_results_and_preserve_the_winning_version(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        for values in ((b"same", b"same"), (b"first", b"second")):
            output = self.root/("same" if values[0] == values[1] else "different")
            barrier = Barrier(2)

            def call(value):
                def render(staging):
                    (staging/"result.bin").write_bytes(value)
                    barrier.wait(timeout=10)
                    return {"content": value.decode()}
                try:
                    return publish_render(output, render)
                except ValueError as error:
                    return str(error)

            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(call, values))
            content = (output/"result.bin").read_bytes()
            self.assertIn(content, values)
            if values[0] == values[1]:
                self.assertTrue(all(isinstance(result, dict) for result in results))
            else:
                self.assertEqual(sum(isinstance(result, dict) for result in results), 1)
                self.assertTrue(any("new version directory" in str(result) for result in results))
        self.assertFalse(list(self.root.glob(".*.render-*")))

    def test_lettering_has_vector_paths_actual_grid_and_pdf_raster_proofs(self):
        output = self.root/"proof"
        manifest = render_lettering(self.geometry_path, output)
        self.assertFalse(manifest["originality"]["mathematically_proven"])
        self.assertEqual(manifest["status"], "draft")
        self.assertEqual(manifest["geometry_sha256"], canonical_hash(self.geometry))
        svg = ET.parse(output/"grid-study-grid.svg").getroot()
        self.assertFalse(any(node.tag.endswith("text") for node in svg.iter()))
        paths = [node.attrib.get("d") for node in svg.iter() if node.tag.endswith("path")]
        self.assertIn(self.geometry["runs"][0]["glyphs"][0]["path"], paths)
        self.assertIn('stroke="#B22F35"', (output/"grid-study-grid.svg").read_text())
        # The D's true cubic extremum is less than its x=235 control point.
        d_bounds = manifest["runs"][1]["glyphs"][3]["ink_bounds"]
        self.assertLess(d_bounds[2], 235)
        with fitz.open(output/"grid-study-proof.pdf") as document:
            self.assertEqual(document.page_count, 1)
            # ReportLab may declare its unused default font; there is no drawn title text.
            self.assertEqual(document[0].get_text(), "")
        with Image.open(output/"grid-study-proof-01.png") as image:
            self.assertEqual(image.size, (2481, 1749))
            self.assertAlmostEqual(image.info["dpi"][0], 300, delta=0.1)
            self.assertTrue(any(low < 50 for low, high in image.getextrema()))
        proof_pdf_sha = hashlib.sha256((output/"grid-study-proof.pdf").read_bytes()).hexdigest()
        self.assertEqual(manifest["rasterization"]["proof"]["pages"][0]["rendered_from_pdf_sha256"], proof_pdf_sha)
        for file in manifest["artifacts"]:
            self.assertEqual(file["sha256"], hashlib.sha256((output/file["path"]).read_bytes()).hexdigest())

    def test_original_geometry_pdf_is_repeatable_and_declared_font_derivatives_are_rejected(self):
        first = render_lettering(self.geometry_path, self.root/"one", rasterizer="none")
        second = render_lettering(self.geometry_path, self.root/"two", rasterizer="none")
        pdf_one = next(file["sha256"] for file in first["artifacts"] if file["path"].endswith("-proof.pdf"))
        pdf_two = next(file["sha256"] for file in second["artifacts"] if file["path"].endswith("-proof.pdf"))
        self.assertEqual(pdf_one, pdf_two)
        self.assertFalse(any(file["path"].endswith(".png") for file in first["artifacts"]))
        self.geometry["provenance"] = "font-derived"
        with self.assertRaisesRegex(ValueError, "original"):
            validate_design(self.geometry)

    def test_geometry_rejects_external_payloads_open_skeletons_and_hidden_outliers(self):
        for value in ["M0 0L10 10", "M0 0L10 10L20 20Z", 'M0 0H10V10Z<script href="https://invalid/">', "M0 0H1e309V10Z"]:
            with self.subTest(path=value), self.assertRaises(ValueError):
                parse_glyph_path(value)
        # An extra disconnected shape outside the viewport must not be hidden by a clipped SVG preview.
        self.geometry["runs"][0]["glyphs"][0]["path"] += " M1000 1000H1010V1010H1000Z"
        with self.assertRaisesRegex(ValueError, "actual path ink"):
            validate_design(self.geometry)
        ops, bounds = parse_glyph_path("M0 10Q10 0 20 10L20 20H0Z")
        self.assertTrue(any(op[0] == "C" for op in ops))
        self.assertEqual(bounds[1], 5)

    def test_board_embeds_font_has_real_a3_pixels_and_keeps_authored_unequal_sections(self):
        layout = self.board([
            {"type": "section", "box": [10, 10, 180, 50], "background": "#E9E1CB", "layers": [
                {"type": "text", "role": "body", "text": "Visible ink alignment", "box": [5, 5, 170, 25], "font_size_pt": 16, "align": "center"}]},
            {"type": "section", "box": [205, 10, 80, 90], "background": "#E3EEE8", "layers": [
                {"type": "title", "geometry": "geometry.json", "run_id": "zh", "box": [5, 5, 70, 80], "fill": "#173C37"}]},
        ])
        output = self.root/"board-output"
        manifest = render_board(layout, output, self.font.source)
        self.assertEqual(manifest["pages"][0]["layers"][0]["box_mm"][2], 180)
        self.assertEqual(manifest["pages"][0]["layers"][1]["box_mm"][2], 80)
        document = fitz.open(output/"test-board.pdf")
        self.assertAlmostEqual(document[0].rect.width, 297*MM, delta=0.01)
        self.assertIn("Visible ink alignment", document[0].get_text())
        fonts = document.get_page_fonts(0)
        self.assertTrue(any(document.extract_font(font[0])[3] for font in fonts))
        document.close()
        with Image.open(output/"test-board-01.png") as image:
            self.assertEqual(image.size, (3508, 4961))
            # Inspect real raster ink, not only the renderer's own alignment metadata.
            left, top = round(15/25.4*300), round(15/25.4*300)
            region = image.crop((left, top, round(185/25.4*300), round(40/25.4*300))).convert("L")
            ink = region.point(lambda value: 255 if value < 120 else 0).getbbox()
            self.assertIsNotNone(ink)
            self.assertAlmostEqual(left+(ink[0]+ink[2])/2, 100/25.4*300, delta=2.5)
            self.assertAlmostEqual(top+(ink[1]+ink[3])/2, 27.5/25.4*300, delta=2.5)
        with Image.open(output/"test-board-01.jpg") as image:
            self.assertEqual(image.size, (3508, 4961))
            self.assertEqual(image.info["dpi"], (300, 300))
        painted = manifest["pages"][0]["layers"][0]["layers"][0]["painted_lines"][0]["visible_ink_box_mm"]
        self.assertAlmostEqual(painted[0]+painted[2]/2, 100, places=5)
        self.assertNotIn(str(self.root), json.dumps(manifest))
        repeat = render_board(layout, self.root/"board-repeat", self.font.source)
        self.assertEqual(manifest["pdf_sha256"], repeat["pdf_sha256"])

    def test_image_contain_logo_colour_ratio_and_real_source_ppi(self):
        source = self.root/"subject.png"
        Image.new("RGBA", (100, 200), "#D94F35").save(source)
        original = source.read_bytes()
        output = self.root/"images"
        manifest = render_board(self.board([
            {"type": "image", "source": "subject.png", "box": [10, 10, 100, 100], "fit": "contain"},
            {"type": "logo", "source": "subject.png", "box": [130, 10, 40, 30]},
        ]), output, dpi=72)
        subject, logo = manifest["pages"][0]["layers"]
        self.assertEqual(subject["source"]["source_pixels"], [100, 200])
        self.assertAlmostEqual(subject["drawn_box_mm"][2], 50)
        self.assertAlmostEqual(subject["effective_ppi"], 50.8)
        self.assertAlmostEqual(logo["drawn_box_mm"][2]/logo["drawn_box_mm"][3], 0.5)
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(logo["source"]["original_sha256"], hashlib.sha256(original).hexdigest())
        self.assertTrue(any(warning["code"] == "source-resolution" for warning in manifest["warnings"]))
        with Image.open(output/"test-board-01.png") as image:
            point = (round(150/25.4*72), round(25/25.4*72))
            self.assertEqual(image.getpixel(point)[:3], (217, 79, 53))

    def test_only_backgrounds_can_cover_and_captions_do_not_auto_appear(self):
        Image.new("RGB", (100, 200), "blue").save(self.root/"source.png")
        for kind in ["image", "logo", "surface"]:
            with self.subTest(kind=kind), self.assertRaisesRegex(ValueError, "Cover"):
                render_board(self.board([{"type": kind, "source": "source.png", "box": [0, 0, 100, 100], "fit": "cover"}]), self.root/kind, dpi=72)
        manifest = render_board(self.board([{"type": "image", "role": "background", "source": "source.png", "box": [0, 0, 100, 100], "fit": "cover"}]), self.root/"background", dpi=72)
        self.assertEqual(manifest["pages"][0]["layers"][0]["fit"], "cover")
        document = fitz.open(self.root/"background/test-board.pdf")
        self.assertEqual(document[0].get_text(), "")
        document.close()

    def test_real_homography_and_foreground_occlusion_pixels(self):
        scene, artwork = Image.new("RGBA", (100, 100), "#2447C8"), Image.new("RGBA", (20, 20), "#E12A35")
        mask = Image.new("RGB", (100, 100), "black")
        from PIL import ImageDraw
        ImageDraw.Draw(mask).rectangle((40, 40, 60, 60), fill="white")
        result = project_surface(scene, artwork, [[.15, .2], [.85, .1], [.75, .9], [.25, .8]], mask)
        self.assertEqual(result.getpixel((30, 35))[:3], (225, 42, 53))
        self.assertEqual(result.getpixel((50, 50))[:3], (36, 71, 200))
        self.assertEqual(result.getpixel((2, 2))[:3], (36, 71, 200))
        with self.assertRaisesRegex(ValueError, "convex"):
            project_surface(scene, artwork, [[0, 0], [1, 1], [1, 0], [0, 1]])

    def test_missing_glyphs_external_paths_and_uncontrolled_svg_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing glyph"):
            find_body_font("Unknown \U0010FFFF", str(self.font.source))
        with self.assertRaisesRegex(ValueError, "outside"):
            local_asset("../outside.png", self.root, self.root)
        for value in ["https://invalid/image.png", "data:image/png;base64,AA", "file:///tmp/private.png"]:
            with self.subTest(source=value), self.assertRaises(ValueError):
                local_asset(value, self.root, self.root)
        for svg in ['<svg><script/></svg>', '<svg><image href="https://invalid/x"/></svg>', '<!DOCTYPE svg><svg/>', '<?xml-stylesheet href="https://invalid/x.css"?><svg/>', '<svg><text>Font dependency</text></svg>']:
            with self.subTest(svg=svg), self.assertRaises(ValueError):
                validate_svg_source(svg.encode())
        validate_svg_source(b'<svg><defs><linearGradient id="g"/></defs><rect fill="url( &quot;#g&quot; )"/></svg>')

    def test_svg_logo_keeps_intrinsic_ratio_and_has_no_claimed_native_pixels(self):
        source = self.root/"mark.svg"
        original = b'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80"><rect width="120" height="80" fill="#E12A35"/></svg>'
        source.write_bytes(original)
        manifest = render_board(self.board([{"type": "logo", "source": "mark.svg", "box": [10, 10, 40, 40]}]), self.root/"svg", dpi=72)
        logo = manifest["pages"][0]["layers"][0]
        self.assertAlmostEqual(logo["drawn_box_mm"][2]/logo["drawn_box_mm"][3], 1.5)
        self.assertIsNone(logo["source"]["source_pixels"])
        self.assertIsNone(logo["effective_ppi"])
        self.assertEqual(source.read_bytes(), original)

    def test_text_wrap_keeps_words_and_overflow_fails_instead_of_truncating(self):
        lines = wrap_text(self.font, "actual path coordinate system", 4, 28)
        self.assertTrue(all("p" != line.strip() for line in lines))
        self.assertEqual(" ".join(line.strip() for line in lines), "actual path coordinate system")
        with self.assertRaisesRegex(ValueError, "overflows"):
            render_board(self.board([{"type": "text", "text": "Large text", "box": [0, 0, 5, 2], "font_size_pt": 100}]), self.root/"overflow", self.font.source, dpi=72)
        with self.assertRaisesRegex(ValueError, "Main titles"):
            render_board(self.board([{"type": "text", "role": "main_title", "text": "Fake original", "box": [0, 0, 100, 30]}]), self.root/"title", self.font.source, dpi=72)

    @unittest.skipUnless(shutil.which("pdftoppm"), "Poppler not installed; PyMuPDF is tested above")
    def test_poppler_alternative_renders_the_same_real_pdf(self):
        output = self.root/"poppler"
        render_lettering(self.geometry_path, output, rasterizer="none")
        files, log = rasterize_pdf(output/"grid-study-proof.pdf", output, "poppler", 1, 72, "pdftoppm")
        self.assertEqual(log["engine"], "pdftoppm")
        self.assertEqual(len(files), 2)
        with Image.open(files[0]) as image:
            self.assertEqual(image.size, (596, 420))

    def test_every_published_cli_has_help(self):
        for name in ["render_lettering.py", "render_board.py"]:
            result = subprocess.run([sys.executable, str(SKILL/"scripts"/name), "--help"], capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0)
            self.assertIn("--output-dir", result.stdout)


if __name__ == "__main__":
    unittest.main()
