# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for tools/build_assets.py. Run from the repo root:

    python3 -m unittest discover -s tools/tests -v

Tests that render text or previews are skipped if ImageMagick isn't installed.
"""
import io
import json
import shutil
import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from fractions import Fraction
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

import build_assets as ba  # noqa: E402

HAVE_IM = bool(shutil.which("magick") or shutil.which("convert"))


def svg(d, viewbox="0 0 4 2", rule="evenodd"):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{viewbox}" '
            f'style="fill-rule:{rule};"><path d="{d}"/></svg>')


class Logo(unittest.TestCase):
    def load(self, text, sub=1):
        with tempfile.NamedTemporaryFile("w", suffix=".svg", delete=False) as f:
            f.write(text)
        try:
            w, h, rows, got_sub = ba.load_logo(f.name)
        finally:
            Path(f.name).unlink()
        self.assertEqual(got_sub, sub)
        return w, h, rows

    def test_square_with_hole_evenodd(self):
        w, h, rows = self.load(svg("M0 0 H4 V2 H0 Z M1 0 V1 H3 V0 Z"))
        self.assertEqual((w, h), (4, 2))
        self.assertEqual(rows, [[True, False, False, True], [True, True, True, True]])

    def test_relative_commands(self):
        _, _, rows = self.load(svg("m1 0 l2 0 l0 2 l-2 0 z"))
        self.assertEqual(rows, [[False, True, True, False]] * 2)

    def test_nonzero_fills_same_direction_overlap(self):
        d = "M0 0 H4 V2 H0 Z M1 0 H3 V1 H1 Z"           # both clockwise
        self.assertEqual(self.load(svg(d, rule="nonzero"))[2], [[True] * 4] * 2)
        self.assertEqual(self.load(svg(d, rule="evenodd"))[2][0], [True, False, False, True])

    def test_fractional_edges_sample_cell_centres(self):
        # Cells are filled by their centre: cell 1's centre (1.5) is left of the 1.535 edge.
        _, _, rows = self.load(svg("M1.535 0 H4 V2 H1.535 Z"))
        self.assertEqual(rows[0], [False, False, True, True])

    def test_curves_rejected(self):
        with self.assertRaises(ba.BuildError):
            self.load(svg("M0 0 C1 1 2 2 3 3 Z"))

    def test_fractional_viewbox_rejected(self):
        with self.assertRaises(ba.BuildError):
            self.load(svg("M0 0 H1 V1 Z", viewbox="0 0 4.5 2"))

    def test_half_unit_edges_use_a_finer_grid(self):
        # A 0.5..1.5 square in a 2x2 viewBox: centred, so it needs half cells.
        w, h, rows = self.load(svg("M0.5 0.5 H1.5 V1.5 H0.5 Z", viewbox="0 0 2 2"), sub=2)
        self.assertEqual((w, h), (4, 4))
        self.assertEqual(rows, [[False] * 4, [False, True, True, False],
                                [False, True, True, False], [False] * 4])

    def test_near_whole_edges_keep_the_unit_grid(self):
        w, _, _ = self.load(svg("M1.535 0 H4 V2 H1.535 Z"), sub=1)
        self.assertEqual(w, 4)

    def test_repo_logo_is_240mps_and_centred(self):
        # 240-MP's logo (assets/logo.svg): a solid 44x24 block with the cassette
        # cut out, on half units, so it is sampled at 88x48.
        w, h, rows, sub = ba.load_logo(ba.ROOT / "assets/logo.svg")
        self.assertEqual((w, h, sub), (88, 48, 2))
        self.assertTrue(all(rows[0]) and all(rows[-1]))  # solid top and bottom
        cut = [y for y, row in enumerate(rows) if not all(row)]
        self.assertEqual((cut[0], h - 1 - cut[-1]), (9, 9))   # cut-out centred vertically
        cols = [x for x in range(w) if not all(row[x] for row in rows)]
        self.assertEqual((cols[0], w - 1 - cols[-1]), (12, 12))  # and horizontally


class Pieces(unittest.TestCase):
    def test_stretch_9_8(self):
        mask = [[i % 2 == 0 for i in range(8)]]
        out = ba.stretch(mask, Fraction(9, 8))
        self.assertEqual(len(out[0]), 9)

    def test_logo_cells_are_aspect_corrected(self):
        layout = ba.Layout(720, 480, Fraction(8, 9), 8)
        self.assertEqual((layout.cell_w, layout.cell_h), (9, 8))
        m = layout.logo_mask([[True, False]])
        self.assertEqual((len(m[0]), len(m)), (18, 8))

    def test_fractional_cells_keep_the_exact_size(self):
        # 6 px per unit at 9/8 is 6.75 px wide: 44 units -> 297 px, not 44 * 7.
        layout = ba.Layout(720, 480, Fraction(8, 9), 6)
        m = layout.logo_mask([[True] * 44] * 24)
        self.assertEqual((len(m[0]), len(m)), (297, 144))
        # A half-unit logo (88x48 cells) comes out the same size.
        m = layout.logo_mask([[True] * 88] * 48, sub=2)
        self.assertEqual((len(m[0]), len(m)), (297, 144))

    def test_spans_spread_the_remainder(self):
        self.assertEqual(ba.spans(4, 3.375), [3, 4, 3, 4])
        self.assertEqual(sum(ba.spans(88, 3.375)), 297)
        self.assertEqual(ba.spans(3, 2), [2, 2, 2])

    def test_label_escaping(self):
        self.assertEqual(ba._label_text("100%"), "100%%")
        self.assertEqual(ba._label_text("@etc/passwd"), "\\@etc/passwd")

    def test_tga_header(self):
        c = ba.Canvas(3, 2, (1, 2, 3))
        data = ba.tga_bytes(c)
        self.assertEqual(struct.unpack("<HHBB", data[12:18]), (3, 2, 24, 0x20))
        self.assertEqual(data[18:21], bytes((3, 2, 1)))  # BGR
        self.assertEqual(len(data), 18 + 3 * 2 * 3)

    def test_pgm(self):
        w, h, rows = ba.read_pgm(b"P5\n2 1\n255\n\x00\xff")
        self.assertEqual((w, h, rows), (2, 1, [[False, True]]))

    def test_bad_colour(self):
        with self.assertRaises(ba.BuildError):
            ba.hex_rgb("#12345")


@unittest.skipUnless(HAVE_IM, "ImageMagick not installed")
class Scale(unittest.TestCase):
    def test_scale_screen(self):
        screen = {"logo_cell": 6, "title": {"text": "T", "size": 48, "space_before": 20},
                  "footer": {"text": "F", "size": 16}, "other": 1}
        out = ba.scale_screen(screen, 2.25)
        self.assertEqual(out["logo_cell"], 13.5)
        self.assertEqual(out["title"], {"text": "T", "size": 108, "space_before": 45})
        self.assertEqual(out["footer"], {"text": "F", "size": 36})
        self.assertEqual(out["other"], 1)
        self.assertEqual(screen["title"]["size"], 48)          # input untouched

    def test_scale_one_is_identity(self):
        screen = {"logo_cell": 6, "title": {"text": "T", "size": 48, "space_before": 20}, "footer": None}
        self.assertEqual(ba.scale_screen(screen, 1.0), screen)


class FullBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_build(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = ba.main(["--out", str(self.out), *extra])
        return code, out.getvalue() + err.getvalue()

    def test_builds_every_theme_plus_fallback(self):
        code, log = self.run_build()
        self.assertEqual(code, 0, log)
        themes = json.loads((ba.ROOT / "themes/themes.json").read_text())
        expected = {t["file"] for t in themes["themes"]} | {themes["default"]["file"]}
        built = {p.name for p in (self.out / "splash").glob("*.tga")}
        self.assertEqual(built, expected)
        manifest = json.loads((self.out / "splash/manifest.json").read_text())
        self.assertEqual(len(manifest["images"]), len(expected))
        for img in manifest["images"]:
            data = (self.out / "splash" / img["file"]).read_bytes()
            self.assertEqual(struct.unpack("<HH", data[12:16]), (720, 480))
            self.assertLessEqual(img["colours"], ba.MAX_COLOURS)
        self.assertEqual(len((self.out / "splash/SHA256SUMS").read_text().splitlines()), len(expected))
        self.assertTrue((self.out / "preview/default.png").exists())

    def test_theme_image_colours(self):
        self.assertEqual(self.run_build("--only", "video-1", "--no-preview")[0], 0)
        data = (self.out / "splash/240mp-video-1.tga").read_bytes()
        px = {data[i:i + 3] for i in range(18, len(data), 3)}
        # surface, accent (logo), primary (title), tertiary (footer); BGR
        self.assertEqual(px, {bytes((0x94, 0x00, 0x0A)), bytes((0xFF, 0xCF, 0xAE)),
                              bytes((0xFF, 0xFF, 0xFF)), bytes((0xC9, 0x80, 0x84))})
        # Background at the corner, logo centred.
        self.assertEqual(data[18:21], bytes((0x94, 0x00, 0x0A)))

    def test_reproducible(self):
        self.run_build("--only", "default", "--no-preview")
        first = (self.out / "splash/240mp-default.tga").read_bytes()
        self.run_build("--only", "default", "--no-preview")
        self.assertEqual(first, (self.out / "splash/240mp-default.tga").read_bytes())

    def test_hidden_title_and_footer(self):
        themes = json.loads((ba.ROOT / "themes/themes.json").read_text())
        themes["screen"]["title"] = None
        themes["screen"]["footer"] = {"text": ""}
        tf = self.out / "themes.json"
        tf.write_text(json.dumps(themes))
        self.assertEqual(self.run_build("--themes", str(tf), "--only", "video-1", "--no-preview")[0], 0)
        data = (self.out / "splash/240mp-video-1.tga").read_bytes()
        self.assertEqual(len({data[i:i + 3] for i in range(18, len(data), 3)}), 2)   # logo only

    def test_content_too_big_fails(self):
        code, log = self.run_build("--logo-cell", "20", "--only", "video-1", "--no-preview")
        self.assertEqual(code, 1)
        self.assertIn("space available", log)

    def test_text_too_long_fails(self):
        themes = json.loads((ba.ROOT / "themes/themes.json").read_text())
        themes["default"]["lines"] = [{"text": "X" * 200, "role": "primary", "size": 20}]
        tf = self.out / "themes.json"
        tf.write_text(json.dumps(themes))
        code, log = self.run_build("--themes", str(tf), "--only", "default", "--no-preview")
        self.assertEqual(code, 1)
        self.assertIn("too long", log)


if __name__ == "__main__":
    unittest.main()
