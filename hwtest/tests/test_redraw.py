# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for splashkit_redraw.py, using a fake framebuffer and sysfs."""
import io
import struct
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))
os.environ.setdefault("SPLASHKIT_ROOT", "/nonexistent")

import make_test_tgas  # noqa: E402
import splashkit  # noqa: E402
import splashkit_redraw as redraw  # noqa: E402


def write_sysfs(d, name, w=720, h=480, bpp=32, stride=None):
    d.mkdir(parents=True, exist_ok=True)
    (d / "virtual_size").write_text(f"{w},{h}\n")
    (d / "bits_per_pixel").write_text(f"{bpp}\n")
    (d / "stride").write_text(f"{stride or w * bpp // 8}\n")
    (d / "name").write_text(name + "\n")


class Convert(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        with redirect_stdout(io.StringIO()):
            make_test_tgas.main([str(self.dir)])

    def tearDown(self):
        self.tmp.cleanup()

    def test_read_tga_matches_render(self):
        w, h, bgr = redraw.read_tga(self.dir / "splashkit-c.tga")
        self.assertEqual((w, h, len(bgr)), (360, 240, 360 * 240 * 3))
        canvas = make_test_tgas.render("C", 360, 240, make_test_tgas.PALETTES["terminal"])
        r, g, b = canvas.rows[0][0]
        self.assertEqual(bgr[0:3], bytes((b, g, r)))

    def test_bottom_up_tga_is_flipped(self):
        data = bytearray((self.dir / "splashkit-c.tga").read_bytes())
        w, h, top_down = redraw.read_tga(self.dir / "splashkit-c.tga")
        rows = [data[18 + y * w * 3:18 + (y + 1) * w * 3] for y in range(h)]
        data[17] = 0x00
        data[18:] = b"".join(reversed(rows))
        (self.dir / "bu.tga").write_bytes(bytes(data))
        self.assertEqual(redraw.read_tga(self.dir / "bu.tga")[2], top_down)

    def test_centred_32bpp_with_padding(self):
        w, h, bgr = redraw.read_tga(self.dir / "splashkit-c.tga")
        stride = 720 * 4 + 64
        frame = redraw.to_fb(w, h, bgr, 720, 480, stride, 32)
        self.assertEqual(len(frame), stride * 480)
        # Image top-left lands at (180, 120); compare with the source pixel.
        off = 120 * stride + 180 * 4
        self.assertEqual(frame[off:off + 4], bgr[0:3] + b"\xff")
        # Outside the image: the fill colour (image corner colour).
        self.assertEqual(frame[0:4], bgr[0:3] + b"\xff")

    def test_crop_when_larger(self):
        w, h, bgr = redraw.read_tga(self.dir / "splashkit-a.tga")
        frame = redraw.to_fb(w, h, bgr, 360, 240, 360 * 2, 16)
        self.assertEqual(len(frame), 360 * 2 * 240)

    def test_bad_depth(self):
        with self.assertRaises(ValueError):
            redraw.to_fb(1, 1, b"\0\0\0", 1, 1, 3, 24)


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.fw, self.sysfs, self.fb, self.cmdline = d / "fw", d / "fb0", d / "dev-fb0", d / "cmdline"
        self.snaps = d / "snaps"
        with redirect_stdout(io.StringIO()):
            make_test_tgas.main([str(self.fw)])
        write_sysfs(self.sysfs, "simple")
        self.fb.write_bytes(b"\0" * 720 * 4 * 480)
        self.cmdline.write_text("console=ttyS0 fullscreen_logo_name=splashkit-a.tga splashkit.redraw=1\n")

    def tearDown(self):
        self.tmp.cleanup()

    def run_redraw(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out):
            code = redraw.main(["--cmdline", str(self.cmdline), "--firmware", str(self.fw),
                                "--sysfs", str(self.sysfs), "--fb", str(self.fb),
                                "--repeat", "0.05", "--poll", "0.01",
                                "--snapshots", str(self.snaps), "--late-snapshot", "0.1", *extra])
        return code, out.getvalue()

    def test_waits_for_handover_then_draws(self):
        threading.Timer(0.2, lambda: write_sysfs(self.sysfs, "vc4drmfb")).start()
        t0 = time.monotonic()
        code, out = self.run_redraw("--timeout", "5")
        self.assertEqual(code, 0)
        self.assertGreaterEqual(time.monotonic() - t0, 0.2)
        self.assertIn("prepared frame for 720x480 32bpp", out)
        self.assertIn("prepared frame for 720x480 16bpp", out)
        self.assertIn("handover seen: fb0 is now vc4drmfb", out)
        self.assertNotIn("converting now", out)
        w, h, bgr = redraw.read_tga(self.fw / "splashkit-a.tga")
        self.assertEqual(self.fb.read_bytes(), redraw.to_fb(w, h, bgr, 720, 480, 2880, 32))

    def test_16bpp_handover_uses_prepared_frame(self):
        threading.Timer(0.1, lambda: write_sysfs(self.sysfs, "vc4drmfb", bpp=16)).start()
        code, out = self.run_redraw("--timeout", "5")
        self.assertEqual(code, 0)
        self.assertNotIn("converting now", out)
        w, h, bgr = redraw.read_tga(self.fw / "splashkit-a.tga")
        self.assertEqual(self.fb.read_bytes()[:720 * 2 * 480], redraw.to_fb(w, h, bgr, 720, 480, 1440, 16))

    def test_snapshots_read_back_the_framebuffer(self):
        threading.Timer(0.1, lambda: write_sysfs(self.sysfs, "vc4drmfb", bpp=16)).start()
        code, out = self.run_redraw("--timeout", "5")
        self.assertEqual(code, 0)
        names = sorted(f.name for f in self.snaps.iterdir())
        self.assertEqual(names, ["fb0-1-after-handover.raw", "fb0-2-after-first-redraw.raw",
                                 "fb0-3-after-last-redraw.raw", "fb0-4-late-plus-0.1s.raw", "format.txt"])
        self.assertEqual((self.snaps / "format.txt").read_text(), "720 480 16 1440\n")
        frame = self.fb.read_bytes()[:720 * 2 * 480]
        self.assertNotEqual((self.snaps / "fb0-1-after-handover.raw").read_bytes(), frame)
        self.assertEqual((self.snaps / "fb0-4-late-plus-0.1s.raw").read_bytes(), frame)
        self.assertIn("snapshot 1-after-handover: DIFFERENT from", out)
        self.assertIn("snapshot 3-after-last-redraw: same as", out)

    def test_16bpp_pixel_values(self):
        frame = redraw.to_fb(1, 1, bytes((0x94, 0x00, 0x0A)), 1, 1, 2, 16)  # BGR of #0A0094
        self.assertEqual(frame, struct.pack("<H", (0x0A >> 3) << 11 | (0x00 >> 2) << 5 | (0x94 >> 3)))

    def test_format_change_reconverts(self):
        threading.Timer(0.1, lambda: write_sysfs(self.sysfs, "vc4drmfb", w=640, bpp=16)).start()
        code, out = self.run_redraw("--timeout", "5")
        self.assertEqual(code, 0)
        self.assertIn("converting now", out)
        self.assertIn("640x480 16bpp", out)

    def test_timeout_does_not_draw(self):
        code, out = self.run_redraw("--timeout", "0.1")
        self.assertEqual(code, 1)
        self.assertIn("timed out", out)
        self.assertEqual(self.fb.read_bytes(), b"\0" * 720 * 4 * 480)

    def test_no_logo_on_cmdline(self):
        self.cmdline.write_text("console=ttyS0\n")
        self.assertEqual(self.run_redraw()[0], 0)


class Profile(unittest.TestCase):
    def test_redraw_profile(self):
        prof = splashkit.load_profiles()["serial-uart-redraw"]
        tokens = splashkit.build_cmdline("console=serial0,115200 console=tty1 root=x".split(), prof, "tryboot")
        self.assertIn("splashkit.redraw=1", tokens)
        self.assertIn("ConditionKernelCommandLine=splashkit.redraw=1", splashkit.REDRAW_UNIT)


if __name__ == "__main__":
    unittest.main()
