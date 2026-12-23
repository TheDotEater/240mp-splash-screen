# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for the hardware test kit. Run from the repo root:

    python3 -m unittest discover -s hwtest/tests -v
"""
import io
import json
import os
import struct
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))
os.environ["SPLASHKIT_ROOT"] = "/nonexistent"  # never touch the real system

import make_test_tgas  # noqa: E402
import splashkit  # noqa: E402

# The maintainer's cmdline from discussion #210 (PARTUUID shortened).
CMDLINE = ("console=serial0,115200 root=PARTUUID=abcd-02 rootfstype=ext4 fsck.repair=yes "
           "rootwait cfg80211.ieee80211_regdom=US console=tty1 loglevel=3\n")
CONFIG = "auto_initramfs=1\nenable_tvout=1\nsdtv_mode=0\n\n[pi4]\narm_boost=1\n"


class Pure(unittest.TestCase):
    def setUp(self):
        self.profiles = splashkit.load_profiles()

    def build(self, pid, via="tryboot"):
        return splashkit.build_cmdline(splashkit.parse_cmdline(CMDLINE), self.profiles[pid], via)

    def test_profiles_valid(self):
        for p in self.profiles.values():
            img = splashkit.splash_image(p)
            if img:
                self.assertIn(img, make_test_tgas.IMAGES, p["id"])
            keeps_tty1 = "console=tty1" not in p["cmdline"]["remove"]
            self.assertEqual(p["risk"] == "safe", keeps_tty1, p["id"])

    def test_multiline_cmdline_rejected(self):
        with self.assertRaises(splashkit.KitError):
            splashkit.parse_cmdline("a b\nc d\n")

    def test_tryboot_check_only_adds_markers(self):
        out = self.build("tryboot-check")
        self.assertEqual(out[:-2], CMDLINE.split())
        self.assertEqual(out[-2:], ["splashkit.profile=tryboot-check", "splashkit.via=tryboot"])

    def test_serial_only(self):
        out = self.build("serial-only")
        self.assertNotIn("console=tty1", out)
        self.assertIn("console=serial0,115200", out)
        self.assertFalse([t for t in out if t.startswith("loglevel=")])
        self.assertIn("fullscreen_logo_name=splashkit-a.tga", out)
        self.assertIn("root=PARTUUID=abcd-02", out)

    def test_added_key_replaces_existing(self):
        out = self.build("serial-uart-loglevel4")
        self.assertEqual([t for t in out if t.startswith("loglevel=")], ["loglevel=4"])

    def test_console_added_alongside(self):
        out = self.build("serial-tty3")
        self.assertEqual([t for t in out if t.startswith("console=")],
                         ["console=serial0,115200", "console=tty3"])

    def test_markers_not_stacked(self):
        once = self.build("serial-uart")
        again = splashkit.build_cmdline(once, self.profiles["serial-uart-b"], "direct")
        self.assertEqual(sum(t.startswith("splashkit.profile=") for t in again), 1)
        self.assertIn("splashkit.via=direct", again)

    def test_tryboot_config(self):
        text = splashkit.build_tryboot(CONFIG, self.profiles["serial-uart"])
        self.assertTrue(text.startswith(splashkit.OUR_HEADER))
        self.assertIn(CONFIG, text)
        tail = text[text.rindex("[all]"):]
        self.assertIn("cmdline=splashkit-cmdline.txt", tail)
        self.assertIn("enable_uart=1", tail)

    def test_direct_config_unchanged_without_config_lines(self):
        self.assertEqual(splashkit.build_config(CONFIG, self.profiles["splash-tty1"], False), CONFIG)

    def test_uart_forced_off_after_existing_setting(self):
        text = splashkit.build_tryboot(CONFIG + "[all]\nenable_uart=1\n", self.profiles["serial-only"])
        self.assertGreater(text.rindex("enable_uart=0"), text.rindex("enable_uart=1"))

    def test_hdmi_profiles_add_option2_settings_last(self):
        for pid in ("hdmi-noredraw", "hdmi-candidate"):
            tail = splashkit.build_tryboot(CONFIG, self.profiles[pid]).split("# splashkit profile")[-1]
            for line in ("hdmi_force_hotplug=1", "enable_tvout=0", "enable_uart=1"):
                self.assertIn(line, tail, pid)
            # enable_tvout=0 must come after the baseline's enable_tvout=1 to win.
            text = splashkit.build_tryboot(CONFIG, self.profiles[pid])
            self.assertGreater(text.rindex("enable_tvout=0"), text.rindex("enable_tvout=1"))
        self.assertIn("fullscreen_logo_name=splashkit-d.tga", self.build("hdmi-noredraw"))
        self.assertNotIn("splashkit.redraw=1", self.build("hdmi-noredraw"))
        self.assertIn("splashkit.redraw=1", self.build("hdmi-candidate"))

    def test_markers(self):
        self.assertEqual(splashkit.cmdline_markers("a splashkit.profile=x splashkit.via=tryboot b"),
                         {"splashkit.profile": "x", "splashkit.via": "tryboot"})


class Commands(unittest.TestCase):
    """Drive the commands against a fake root."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        os.environ["SPLASHKIT_ROOT"] = str(root)
        self.p = splashkit.Paths(root)
        self.p.boot.mkdir(parents=True)
        self.p.cmdline.write_text(CMDLINE)
        self.p.config.write_text(CONFIG)
        (self.p.boot / "initramfs8").write_bytes(b"")
        self.p.proc_cmdline.parent.mkdir(parents=True)
        self.p.proc_cmdline.write_text(CMDLINE)
        self.results = root / "results"

    def tearDown(self):
        os.environ["SPLASHKIT_ROOT"] = "/nonexistent"
        self.tmp.cleanup()

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = splashkit.main(list(argv))
        return code, out.getvalue() + err.getvalue()

    def boot(self, via):
        """Simulate a reboot: the firmware uses the tryboot cmdline or the normal one."""
        src = self.p.try_cmdline if via == "tryboot" else self.p.cmdline
        self.p.proc_cmdline.write_text(src.read_text())

    def collect(self):
        return self.cli("collect", "--no-prompt", "--out", str(self.results))

    def test_setup_backs_up_and_installs(self):
        code, _ = self.cli("setup")
        self.assertEqual(code, 0)
        self.assertEqual((self.p.backup / "cmdline.txt").read_text(), CMDLINE)
        self.assertTrue((self.p.backup / "RECOVERY.txt").exists())
        self.assertEqual(sorted(f.name for f in self.p.firmware.glob("*.tga")), sorted(make_test_tgas.IMAGES))
        self.assertIn("add_firmware", self.p.hook.read_text())
        self.assertIn("splashkit.redraw=1", self.p.redraw_unit.read_text())
        self.assertTrue((self.p.redraw_dir / "splashkit_redraw.py").exists())

    def test_setup_refuses_while_product_installed(self):
        self.p.product.parent.mkdir(parents=True)
        self.p.product.write_text("")
        code, out = self.cli("setup")
        self.assertNotEqual(code, 0)
        self.assertIn("--uninstall", out)
        self.assertFalse(self.p.backup.exists())

    def test_setup_refuses_without_auto_initramfs(self):
        self.p.config.write_text("enable_tvout=1\n")
        code, out = self.cli("setup")
        self.assertEqual(code, 2)
        self.assertIn("auto_initramfs=1 missing", out)
        self.assertFalse(self.p.backup.exists())

    def test_new_baseline(self):
        self.cli("setup")
        self.p.config.write_text(CONFIG + "hdmi_force_hotplug=1\n")
        self.cli("setup")                                   # plain setup keeps the old backup
        self.assertNotIn("hdmi_force_hotplug", (self.p.backup / "config.txt").read_text())
        self.assertEqual(self.cli("setup", "--new-baseline")[0], 0)
        self.assertIn("hdmi_force_hotplug", (self.p.backup / "config.txt").read_text())
        self.assertEqual(len(list(self.p.backup.glob("previous-*/config.txt"))), 1)
        self.cli("try", "tryboot-check")
        self.assertIn("hdmi_force_hotplug", self.p.tryboot.read_text())

    def test_new_baseline_refuses_while_applied(self):
        self.cli("setup")
        self.cli("apply", "splash-tty1")
        code, out = self.cli("setup", "--new-baseline")
        self.assertEqual(code, 2)
        self.assertIn("restore first", out)

    def test_extra_images_and_image_override(self):
        src = Path(self.tmp.name) / "built"
        src.mkdir()
        (src / "240mp-video-1.tga").write_bytes(make_test_tgas.tga_bytes(make_test_tgas.render("A", 8, 8, make_test_tgas.PALETTES["video-1"])))
        self.assertEqual(self.cli("setup", "--extra-images", str(src))[0], 0)
        self.assertTrue((self.p.firmware / "splashkit-240mp-video-1.tga").exists())
        self.p.state.write_text('{"tryboot_confirmed": true}')
        self.assertEqual(self.cli("try", "candidate", "--image", "240mp-video-1.tga")[0], 0)
        line = self.p.try_cmdline.read_text()
        self.assertIn("fullscreen_logo_name=splashkit-240mp-video-1.tga", line)
        self.assertNotIn("splashkit-a.tga", line)
        self.assertIn("quiet", line.split())
        code, out = self.cli("try", "candidate", "--image", "missing.tga")
        self.assertEqual(code, 2)
        self.assertIn("not installed", out)
        code, out = self.cli("try", "tryboot-check", "--image", "240mp-video-1.tga")
        self.assertEqual(code, 2)

    def test_extra_images_rejects_non_tga(self):
        src = Path(self.tmp.name) / "junk"
        src.mkdir()
        (src / "x.tga").write_bytes(b"not a tga at all, definitely not")
        code, out = self.cli("setup", "--extra-images", str(src))
        self.assertEqual(code, 2)
        self.assertIn("not an uncompressed", out)

    def test_try_requires_setup(self):
        code, out = self.cli("try", "tryboot-check")
        self.assertEqual(code, 2)
        self.assertIn("setup", out)

    def test_risky_try_needs_confirmed_tryboot(self):
        self.cli("setup")
        code, out = self.cli("try", "serial-only")
        self.assertEqual(code, 2)
        self.assertIn("tryboot-check", out)

    def test_tryboot_flow_leaves_normal_files_alone(self):
        self.cli("setup")
        self.assertEqual(self.cli("try", "tryboot-check")[0], 0)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)
        self.assertEqual(self.p.config.read_text(), CONFIG)
        self.boot("tryboot")
        code, out = self.collect()
        self.assertEqual(code, 0)
        self.assertIn("tryboot works", out)
        state = json.loads(self.p.state.read_text())
        self.assertTrue(state["tryboot_confirmed"])
        self.assertNotIn("pending", state)
        # Now risky profiles may be tried.
        self.assertEqual(self.cli("try", "serial-only")[0], 0)
        self.assertIn("console=tty1", self.p.cmdline.read_text())
        self.assertNotIn("console=tty1", self.p.try_cmdline.read_text())

    def test_tryboot_not_honoured(self):
        self.cli("setup")
        self.cli("try", "tryboot-check")
        self.boot("normal")
        code, out = self.collect()
        self.assertIn("used the normal files", out)
        self.assertFalse(json.loads(self.p.state.read_text()).get("tryboot_confirmed"))
        summary = json.loads(next(self.results.glob("*/summary.json")).read_text())
        self.assertTrue(summary["label"].endswith("-NOT-BOOTED"))

    def test_direct_apply_refuses_risky_without_force(self):
        self.cli("setup")
        code, out = self.cli("apply", "serial-uart")
        self.assertEqual(code, 2)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)

    def test_apply_then_restore(self):
        self.cli("setup")
        self.assertEqual(self.cli("apply", "serial-uart", "--force")[0], 0)
        self.assertIn("splashkit.via=direct", self.p.cmdline.read_text())
        self.assertIn("enable_uart=1", self.p.config.read_text())
        self.assertEqual(len(self.p.cmdline.read_text().splitlines()), 1)
        self.cli("try", "tryboot-check")
        self.assertEqual(self.cli("restore")[0], 0)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)
        self.assertEqual(self.p.config.read_text(), CONFIG)
        self.assertFalse(self.p.tryboot.exists())
        self.assertFalse(self.p.try_cmdline.exists())

    def test_foreign_tryboot_txt_untouched(self):
        self.cli("setup")
        self.p.tryboot.write_text("someone else's\n")
        self.assertEqual(self.cli("try", "tryboot-check")[0], 2)
        self.cli("restore")
        self.assertEqual(self.p.tryboot.read_text(), "someone else's\n")

    def test_teardown(self):
        self.cli("setup")
        self.cli("apply", "splash-tty1")
        self.assertEqual(self.cli("teardown")[0], 0)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)
        self.assertFalse(self.p.backup.exists())
        self.assertFalse(self.p.hook.exists())
        self.assertFalse(self.p.redraw_unit.exists())
        self.assertFalse(list(self.p.firmware.glob("*.tga")))


class Images(unittest.TestCase):
    def test_tga_header_and_size(self):
        for name, (letter, w, h, pal) in make_test_tgas.IMAGES.items():
            data = make_test_tgas.tga_bytes(make_test_tgas.render(letter, w, h, make_test_tgas.PALETTES[pal]))
            idlen, cmap, kind = data[0], data[1], data[2]
            width, height, bpp, desc = struct.unpack("<HHBB", data[12:18])
            self.assertEqual((idlen, cmap, kind, width, height, bpp, desc), (0, 0, 2, w, h, 24, 0x20))
            self.assertEqual(len(data), 18 + w * h * 3)
            colours = {data[i:i + 3] for i in range(18, len(data), 3)}
            self.assertLessEqual(len(colours), 224, name)

    def test_square_box_is_square(self):
        letter, w, h, pal = make_test_tgas.IMAGES["splashkit-d.tga"]
        rows = make_test_tgas.render(letter, w, h, make_test_tgas.PALETTES[pal], square=True).rows
        fg = make_test_tgas.hex_rgb(make_test_tgas.PALETTES[pal]["accent"])
        # The box's right edge is the rightmost accent column inside the title-safe area.
        sx, sy = w // 10, h // 10
        x = max(x for x in range(sx, w - sx) if rows[h - sy - h // 10][x] == fg)
        col = [y for y in range(sy, h - sy) if rows[y][x] == fg]
        row = [i for i in range(sx, w - sx) if rows[col[-1]][i] == fg]
        self.assertEqual(col[-1] - col[0], row[-1] - row[0])


if __name__ == "__main__":
    unittest.main()
