# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for bin/240mp-splash-redraw, using a fake framebuffer, sysfs and debugfs."""
import importlib.machinery
import importlib.util
import io
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "hwtest"))
import make_test_tgas  # noqa: E402

_loader = importlib.machinery.SourceFileLoader("splash_redraw", str(REPO / "bin/240mp-splash-redraw"))
_spec = importlib.util.spec_from_loader("splash_redraw", _loader)
redraw = importlib.util.module_from_spec(_spec)
_loader.exec_module(redraw)

# Shapes as printed by the kernel (drm_atomic_print_new_state, drm clients file)
STATE = """crtc[95]: crtc-0
\tenable=1
\tactive=1
\tplane_mask=1
plane[31]: plane-0
\tcrtc={crtc}
\tfb={fb}
\t\tallocated by = {who}
\t\trefcount=2
\t\tformat=RG16 little-endian (0x36314752)
\t\tmodifier=0x0
\t\tsize=720x480
\t\tlayers:
\t\t\tsize[0]=720x480
\t\t\tpitch[0]=1440
plane[40]: plane-1
\tcrtc={cursor_crtc}
\tfb={cursor_fb}
connector[97]: Composite-1
\tcrtc=crtc-0
"""
CLIENTS_HEAD = ("             command  tgid dev master a   uid      magic"
                "                                                             name                   id\n")
CLIENT_240MP = ("               240mp   732   0   y    y  1000          0"
                "                                                          <unset>                    2\n")
CLIENT_OTHER = ("               other   800   0   n    y  1000          0"
                "                                                          <unset>                    3\n")


def state(fb, who="[fbcon]", crtc="crtc-0", cursor=0):
    return STATE.format(crtc=crtc, fb=fb, who=who, cursor_crtc="crtc-0" if cursor else "(null)",
                        cursor_fb=cursor)


def write_sysfs(d, name, w=720, h=480, bpp=16):
    d.mkdir(parents=True, exist_ok=True)
    (d / "virtual_size").write_text(f"{w},{h}\n")
    (d / "bits_per_pixel").write_text(f"{bpp}\n")
    (d / "stride").write_text(f"{w * bpp // 8}\n")
    (d / "name").write_text(name + "\n")


class Parsing(unittest.TestCase):
    def test_plane_fbs(self):
        self.assertEqual(redraw.plane_fbs(state(42)), {"plane[31]": 42})
        self.assertEqual(redraw.plane_fbs(state(42, cursor=7)), {"plane[31]": 42, "plane[40]": 7})
        self.assertEqual(redraw.plane_fbs(state(42, crtc="(null)")), {})
        self.assertEqual(redraw.plane_fbs(""), {})

    def test_connector_crtc_is_not_a_plane(self):
        text = "connector[1]: X\n\tcrtc=crtc-0\n\tfb=9\n"
        self.assertEqual(redraw.plane_fbs(text), {})

    def test_taken_over(self):
        splash = {"0": {"plane[31]": 98}}
        self.assertFalse(redraw.taken_over(splash, {"0": {"plane[31]": 98, "plane[40]": 7}}, True))
        self.assertTrue(redraw.taken_over(splash, {"0": {"plane[31]": 120}}, True))
        self.assertTrue(redraw.taken_over(splash, {"0": {}}, True))      # splash plane switched off
        self.assertFalse(redraw.taken_over(splash, {"0": {"plane[31]": 120}}, False))
        self.assertFalse(redraw.taken_over(splash, {}, True))            # debugfs unreadable

    def test_has_master(self):
        self.assertTrue(redraw.has_master(CLIENTS_HEAD + CLIENT_240MP))
        self.assertFalse(redraw.has_master(CLIENTS_HEAD + CLIENT_OTHER))
        self.assertFalse(redraw.has_master(CLIENTS_HEAD))
        spaced = CLIENT_240MP.replace("240mp", "my app")
        self.assertTrue(redraw.has_master(CLIENTS_HEAD + spaced))

    def test_image_from_cmdline(self):
        self.assertEqual(redraw.image_from_cmdline("a fullscreen_logo_name=x.tga b"), "x.tga")
        self.assertIsNone(redraw.image_from_cmdline("a fullscreen_logo_name= b"))
        self.assertIsNone(redraw.image_from_cmdline("a b"))


class Run(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.fw, self.sysfs, self.fb = d / "fw", d / "fb0", d / "dev-fb0"
        self.cmdline, self.dbg = d / "cmdline", d / "dri"
        with redirect_stdout(io.StringIO()):
            make_test_tgas.main([str(self.fw)])
        write_sysfs(self.sysfs, "vc4drmfb")          # handover already done
        self.fb.write_bytes(b"\x55" * 720 * 2 * 480)
        self.cmdline.write_text("quiet fullscreen_logo=1 fullscreen_logo_name=splashkit-a.tga\n")
        for name in ("0", "128"):
            (self.dbg / name).mkdir(parents=True)
        self.show(fb=40, who="[fbcon]", master=False)

    def tearDown(self):
        self.tmp.cleanup()

    def show(self, fb, who, master, cursor=0):
        (self.dbg / "0/state").write_text(state(fb, who, cursor=cursor))
        clients = CLIENTS_HEAD + (CLIENT_240MP if master else "")
        (self.dbg / "0/clients").write_text(clients)
        (self.dbg / "128/clients").write_text(clients)

    def run_redraw(self, *extra):
        out = io.StringIO()
        with redirect_stdout(out):
            code = redraw.main(["--cmdline", str(self.cmdline), "--firmware", str(self.fw),
                                "--sysfs", str(self.sysfs), "--fb", str(self.fb),
                                "--debugfs", str(self.dbg), "--repeat", "0.02", "--poll", "0.01",
                                "--watch-poll", "0.01", "--timeout", "2", "--blank-delay", "0.1",
                                *extra])
        return code, out.getvalue()

    def splash_frame(self):
        w, h, bgr = redraw.read_tga(self.fw / "splashkit-a.tga")
        return redraw.to_fb(w, h, bgr, 720, 480, 1440, 16)

    def test_blanks_once_240mp_shows_its_own_framebuffer(self):
        threading.Timer(0.3, lambda: self.show(fb=77, who="240mp", master=True)).start()
        code, out = self.run_redraw("--watch-timeout", "5")
        self.assertEqual(code, 0, out)
        self.assertIn("splash is on: 0: plane[31] fb 40", out)
        self.assertIn("blanked", out)
        self.assertEqual(self.fb.read_bytes(), bytes(720 * 2 * 480))

    def test_waits_blank_delay_and_rechecks(self):
        # The splash comes back within the delay: don't blank then; blank once it stays away.
        threading.Timer(0.2, lambda: self.show(fb=77, who="240mp", master=True)).start()
        threading.Timer(0.25, lambda: self.show(fb=40, who="[fbcon]", master=True)).start()
        threading.Timer(0.5, lambda: self.show(fb=78, who="240mp", master=True)).start()
        t0 = time.monotonic()
        code, out = self.run_redraw("--watch-timeout", "5", "--blank-delay", "0.3")
        self.assertGreaterEqual(time.monotonic() - t0, 0.8)
        self.assertIn("the splash is back on screen", out)
        self.assertIn("blanked", out)
        self.assertEqual(self.fb.read_bytes(), bytes(720 * 2 * 480))

    def test_master_alone_is_not_enough(self):
        # 240-MP opens the display (master) before its first frame: keep the splash.
        threading.Timer(0.2, lambda: self.show(fb=40, who="[fbcon]", master=True)).start()
        code, out = self.run_redraw("--watch-timeout", "0.6")
        self.assertIn("not blanking", out)
        self.assertEqual(self.fb.read_bytes(), self.splash_frame())

    def test_overlay_plane_before_splash_plane_is_not_enough(self):
        # Seen on the 3B+ 2026-12-14 (black gap): 240-MP holds master and its first
        # frames appear on an overlay plane while the splash's plane still shows it.
        threading.Timer(0.2, lambda: self.show(fb=40, who="[fbcon]", master=True, cursor=120)).start()
        threading.Timer(0.5, lambda: self.show(fb=77, who="240mp", master=True, cursor=120)).start()
        t0 = time.monotonic()
        code, out = self.run_redraw("--watch-timeout", "5")
        self.assertGreaterEqual(time.monotonic() - t0, 0.5)
        self.assertIn("plane[40] fb 120", out)                 # traced
        self.assertIn("blanked", out)
        self.assertEqual(self.fb.read_bytes(), bytes(720 * 2 * 480))

    def test_new_framebuffer_without_master_is_not_enough(self):
        threading.Timer(0.2, lambda: self.show(fb=41, who="[fbcon]", master=False)).start()
        code, out = self.run_redraw("--watch-timeout", "0.6")
        self.assertEqual(self.fb.read_bytes(), self.splash_frame())

    def test_no_debugfs_keeps_the_splash(self):
        for f in self.dbg.glob("*/*"):
            f.unlink()
        code, out = self.run_redraw("--watch-timeout", "0.2")
        self.assertEqual(code, 0)
        self.assertIn("can't read", out)
        self.assertEqual(self.fb.read_bytes(), self.splash_frame())

    def test_no_blank_option(self):
        self.show(fb=77, who="240mp", master=True)
        code, out = self.run_redraw("--no-blank")
        self.assertEqual(self.fb.read_bytes(), self.splash_frame())

    def test_waits_for_handover(self):
        write_sysfs(self.sysfs, "simple", bpp=32)
        threading.Timer(0.2, lambda: write_sysfs(self.sysfs, "vc4drmfb")).start()
        t0 = time.monotonic()
        code, out = self.run_redraw("--no-blank")
        self.assertEqual(code, 0)
        self.assertGreaterEqual(time.monotonic() - t0, 0.2)
        self.assertNotIn("converting now", out)
        self.assertEqual(self.fb.read_bytes(), self.splash_frame())

    def test_waits_for_device_node_after_sysfs_name(self):
        # Seen on the 3B+ 2026-12-14: sysfs said vc4drmfb 10 ms before /dev/fb0 existed.
        write_sysfs(self.sysfs, "simple", bpp=32)
        self.fb.unlink()

        def handover():
            write_sysfs(self.sysfs, "vc4drmfb")
            threading.Timer(0.15, lambda: self.fb.write_bytes(bytes(720 * 2 * 480))).start()
        threading.Timer(0.1, handover).start()
        code, out = self.run_redraw("--no-blank")
        self.assertEqual(code, 0, out)
        self.assertNotIn("failed", out)
        self.assertEqual(self.fb.read_bytes(), self.splash_frame())

    def test_write_fb_retries_until_device_appears(self):
        self.fb.unlink()
        threading.Timer(0.1, lambda: self.fb.write_bytes(b"\0\0")).start()
        redraw.write_fb(self.fb, b"ab", wait=2)
        self.assertEqual(self.fb.read_bytes(), b"ab")

    def test_write_fb_gives_up(self):
        self.fb.unlink()
        with self.assertRaises(FileNotFoundError):
            redraw.write_fb(self.fb, b"ab", wait=0.05)

    def test_no_logo_on_cmdline(self):
        self.cmdline.write_text("quiet\n")
        code, out = self.run_redraw()
        self.assertEqual(code, 0)
        self.assertIn("nothing to do", out)


if __name__ == "__main__":
    unittest.main()
