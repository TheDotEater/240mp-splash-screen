# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for bin/240mp-splash-install, using a fake root and a command recorder."""
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
os.environ.setdefault("SPLASH_ROOT", "/nonexistent")
_loader = importlib.machinery.SourceFileLoader("splash_install", str(REPO / "bin/240mp-splash-install"))
_spec = importlib.util.spec_from_loader("splash_install", _loader)
inst = importlib.util.module_from_spec(_spec)
_loader.exec_module(inst)

THEMES = json.loads((REPO / "themes/themes.json").read_text())
NAMES = [t["file"] for t in THEMES["themes"]] + [THEMES["default"]["file"]]
STOCK = ("console=serial0,115200 console=tty1 root=PARTUUID=fe458cfc-02 rootfstype=ext4 "
         "fsck.repair=yes rootwait cfg80211.ieee80211_regdom=US\n")
CONFIG = """# For more options and information see http://rptl.io/configtxt
dtparam=audio=on
camera_auto_detect=1
display_auto_detect=1
auto_initramfs=1
dtoverlay=vc4-kms-v3d
max_framebuffers=2
arm_64bit=1
disable_overscan=1

[cm4]
otg_mode=1

[all]
enable_uart=1
"""
TGA = bytes([0, 0, 2] + [0] * 9) + (720).to_bytes(2, "little") + (480).to_bytes(2, "little") \
    + bytes([24, 0x20]) + b"\0" * 30


class Pure(unittest.TestCase):
    def test_splash_cmdline_from_stock(self):
        out = inst.splash_cmdline(STOCK.split(), "240mp-amber.tga")
        self.assertNotIn("console=tty1", out)
        self.assertEqual(out[0], "console=serial0,115200")
        for t in ("quiet", "fullscreen_logo=1", "fullscreen_logo_name=240mp-amber.tga",
                  "vt.global_cursor_default=0", "udev.log_level=3"):
            self.assertIn(t, out)
        self.assertEqual(inst.splash_cmdline(out, "240mp-amber.tga"), out)   # idempotent

    def test_splash_cmdline_details(self):
        out = inst.splash_cmdline("root=x loglevel=3 console=tty0 fullscreen_logo_name=old.tga"
                                  .split(), "new.tga", trial_id="7")
        self.assertEqual(out[0], "console=serial0,115200")             # added: none left
        self.assertNotIn("loglevel=3", out)
        self.assertNotIn("console=tty0", out)
        self.assertEqual([t for t in out if t.startswith("fullscreen_logo_name=")],
                         ["fullscreen_logo_name=new.tga"])
        self.assertEqual(out[-1], "240mp_splash.trial=7")
        serial = "console=ttyAMA0,115200 root=x".split()
        self.assertNotIn("console=serial0,115200", inst.splash_cmdline(serial, "a.tga"))

    def test_splash_enabled(self):
        self.assertFalse(inst.splash_enabled(STOCK.split()))
        on = inst.splash_cmdline(STOCK.split(), "240mp-amber.tga")
        self.assertTrue(inst.splash_enabled(on))
        self.assertTrue(inst.splash_enabled(inst.splash_cmdline(on, "240mp-terminal.tga")))
        self.assertTrue(inst.splash_enabled(on + ["240mp_splash.trial=1"]))
        self.assertFalse(inst.splash_enabled(on + ["console=tty1"]))

    def test_unsplash_restores_original_and_keeps_later_edits(self):
        orig = STOCK.split()
        on = inst.splash_cmdline(orig, "240mp-amber.tga") + ["usbhid.mousepoll=0"]
        back = inst.unsplash_cmdline(on, orig)
        self.assertEqual(sorted(back), sorted(orig + ["usbhid.mousepoll=0"]))
        self.assertLess(back.index("console=serial0,115200"), back.index("console=tty1"))

    def test_unsplash_keeps_settings_the_user_had(self):
        orig = (STOCK.strip() + " quiet loglevel=3").split()
        back = inst.unsplash_cmdline(inst.splash_cmdline(orig, "a.tga"), orig)
        self.assertEqual(sorted(back), sorted(orig))

    def test_unsplash_without_backup(self):
        back = inst.unsplash_cmdline(inst.splash_cmdline(STOCK.split(), "a.tga"))
        self.assertIn("console=tty1", back)
        self.assertFalse(any(t.startswith("fullscreen_logo") for t in back))

    def test_unconditional_value(self):
        text = "a=1\n[pi4]\nb=1\n[all]\nc=1 # note\n#d=1\n[cm4]\na=0\n"
        self.assertEqual(inst.unconditional_value(text, "a"), "1")
        self.assertIsNone(inst.unconditional_value(text, "b"))
        self.assertEqual(inst.unconditional_value(text, "c"), "1")
        self.assertIsNone(inst.unconditional_value(text, "d"))

    def test_config_needs(self):
        self.assertEqual(inst.config_needs(CONFIG), [])
        text = CONFIG.replace("auto_initramfs=1\n", "").replace("[all]\nenable_uart=1", "[pi4]\nenable_uart=1")
        self.assertEqual(inst.config_needs(text), ["auto_initramfs=1", "enable_uart=1"])

    def test_block_round_trip(self):
        added = inst.add_block(CONFIG, ["auto_initramfs=1"])
        self.assertIn(inst.CONFIG_BEGIN, added)
        self.assertTrue(added.startswith(CONFIG))
        self.assertEqual(inst.strip_block(added), CONFIG)
        twice = inst.add_block(added, ["enable_uart=1"])
        self.assertEqual(twice.count(inst.CONFIG_BEGIN), 1)
        self.assertNotIn("auto_initramfs=1\n" + inst.CONFIG_END, twice)
        self.assertEqual(inst.add_block(CONFIG, []), CONFIG)

    def test_tryboot_text(self):
        t = inst.tryboot_text(CONFIG, ["auto_initramfs=1"])
        self.assertTrue(t.startswith(inst.TRYBOOT_HEADER))
        self.assertIn(CONFIG, t)
        self.assertIn("cmdline=240mp-splash-cmdline.txt\n", t)


# 240-MP's INSTALL.md configs, trimmed to the lines that matter here.
COMPOSITE_240MP = """auto_initramfs=1
disable_splash=1
disable_overscan=1
dtparam=audio=on

# Composite
enable_tvout=1
sdtv_mode=0      # 0 = NTSC, 2 = PAL
sdtv_aspect=1    # 1 = 4:3

[pi3+]
dtoverlay=vc4-fkms-v3d,cma-256
[all]
"""
HDMI_240MP = """auto_initramfs=1
disable_splash=1
disable_overscan=1

# HDMI
display_auto_detect=1
hdmi_force_hotplug=1

[pi3+]
dtoverlay=vc4-fkms-v3d,cma-256
[all]
"""


class Output(unittest.TestCase):
    def test_detect(self):
        cases = {
            "240-MP composite": (COMPOSITE_240MP, "composite"),
            "240-MP HDMI": (HDMI_240MP, "hdmi"),
            "stock": (CONFIG, None),
            "both": (COMPOSITE_240MP + "hdmi_force_hotplug=1\n", None),
            "tvout off": ("enable_tvout=0\n", None),
            "commented": ("#sdtv_mode=2\n# hdmi_force_hotplug=1\n", None),
            "pal": ("sdtv_mode=2\n", "composite"),
            "only under [pi4]": ("[pi4]\nenable_tvout=1\n", "composite"),
        }
        for name, (text, want) in cases.items():
            with self.subTest(name):
                got, why = inst.detect_output(text)
                self.assertEqual(got, want, why)
                self.assertTrue(why)

    def test_source_picks_the_image_set(self):
        src = inst.Source(REPO)
        self.assertEqual(src.images, REPO / "dist/splash")
        src.set_output("hdmi")
        self.assertEqual(src.images, REPO / "dist/splash-hdmi")
        custom = inst.Source(REPO, "/x")
        custom.set_output("hdmi")
        self.assertEqual(custom.images, Path("/x"))


class FakePi(unittest.TestCase):
    """Stock Raspberry Pi OS with 240-MP installed (autostart as pi)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "root"
        self.old_root = os.environ.get("SPLASH_ROOT")
        os.environ["SPLASH_ROOT"] = str(self.root)
        self.p = inst.paths()
        for d in ("boot/firmware", "etc/systemd/system", "opt/240mp", "proc/sys/kernel/random",
                  "proc/device-tree", "lib/firmware"):
            (self.root / d).mkdir(parents=True)
        self.p.cmdline.write_text(STOCK)
        self.p.config.write_text(CONFIG)
        (self.p.boot / "initramfs8").write_text("x")
        self.p.service_240mp.write_text("[Service]\nUser=pi\nExecStart=/usr/local/bin/240mp\n")
        self.p.proc_cmdline.write_text(STOCK)
        self.p.boot_id.write_text("boot-1\n")
        self.p.model.write_text("Raspberry Pi 3 Model B Plus Rev 1.3\0")
        self.images = Path(self.tmp.name) / "images"
        self.images.mkdir()
        for n in NAMES:
            (self.images / n).write_bytes(TGA)
        self.cmds, self.envs = [], []
        self.real = (inst.run, inst.home_of)
        inst.run, inst.home_of = self.fake_run, lambda user: f"/home/{user}"

    def tearDown(self):
        inst.run, inst.home_of = self.real
        if self.old_root is None:
            del os.environ["SPLASH_ROOT"]
        else:
            os.environ["SPLASH_ROOT"] = self.old_root
        self.tmp.cleanup()

    def fake_run(self, cmd, capture=False, check=True, env=None):
        self.cmds.append(cmd)
        self.envs.append(env)
        if "--print-image" in cmd:
            return "240mp-terminal.tga\n"
        return "" if capture else 0

    def ran(self, *words):
        """Recorded commands whose text contains every one of WORDS."""
        return [c for c in self.cmds if all(w in " ".join(c) for w in words)]

    def main(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = inst.main(["--source", str(REPO), "--images", str(self.images), *args])
        return code, out.getvalue()

    def state(self):
        return json.loads(self.p.state.read_text())

    def trial_boot(self):
        """Boot into the staged trial: /proc/cmdline is the trial cmdline, new boot id."""
        self.p.proc_cmdline.write_text(self.p.trial_cmdline.read_text())
        self.p.boot_id.write_text("boot-2\n")

    def normal_boot(self):
        self.p.proc_cmdline.write_text(self.p.cmdline.read_text())
        self.p.boot_id.write_text("boot-3\n")


class Install(FakePi):
    def test_tested_models_get_no_warning(self):
        for model, warned in (("Raspberry Pi 3 Model B Plus Rev 1.3", False),
                              ("Raspberry Pi 4 Model B Rev 1.4", False),
                              ("Raspberry Pi 5 Model B Rev 1.0", True)):
            with self.subTest(model):
                self.p.model.write_text(model + "\0")
                code, out = self.main("--yes", "--no-reboot")
                self.assertEqual(code, 0, out)
                self.assertEqual("hasn't been tested" in out, warned, out)

    def test_fresh_install_stages_trial_only(self):
        code, out = self.main("--yes")
        self.assertEqual(code, 0, out)
        # files
        for n in inst.PROGRAMS:
            self.assertTrue(os.access(self.p.opt / n, os.X_OK))
        self.assertTrue((self.p.bin / "240mp-splash-sync").is_symlink())
        self.assertIn("data_dir = /home/pi/.local/share/240-MP", self.p.conf.read_text())
        for n in NAMES:
            self.assertTrue((self.p.firmware / n).is_file())
        self.assertTrue(os.access(self.p.hook, os.X_OK))
        path_unit = (self.p.units / "240mp-splash-sync.path").read_text()
        self.assertIn("PathChanged=/home/pi/.local/share/240-MP/config.json", path_unit)
        self.assertNotIn("@", path_unit)
        for u in inst.STATIC_UNITS:
            self.assertTrue((self.p.units / u).is_file(), u)
        self.assertIn("240mp-splash-sync-catchup.service", inst.STATIC_UNITS)
        # commands
        self.assertTrue(self.ran("systemctl", "enable", "240mp-splash-promote.service"))
        self.assertTrue(self.ran("update-initramfs"))
        self.assertIn(inst.REBUILDING, out)
        self.assertTrue(self.ran("--refresh-manifest"))
        self.assertFalse(self.ran("240mp-splash-sync.timer", "start"))   # would fire at once
        self.assertFalse(self.ran("240mp-splash-sync.timer", "restart"))
        self.assertEqual(self.ran("0 tryboot"), [["reboot", "0 tryboot"]])
        # boot files: real ones untouched, trial staged
        self.assertEqual(self.p.cmdline.read_text(), STOCK)
        self.assertEqual(self.p.config.read_text(), CONFIG)
        trial = self.p.trial_cmdline.read_text().split()
        self.assertIn("fullscreen_logo_name=240mp-terminal.tga", trial)
        self.assertNotIn("console=tty1", trial)
        self.assertTrue(trial[-1].startswith("240mp_splash.trial="))
        self.assertTrue(inst.ours(self.p.tryboot))
        self.assertIn(CONFIG, self.p.tryboot.read_text())
        self.assertIn("cmdline=240mp-splash-cmdline.txt", self.p.tryboot.read_text())
        self.assertEqual((self.p.backup / "cmdline.txt").read_text(), STOCK)
        self.assertEqual(self.state()["state"], "pending")

    def test_no_reboot(self):
        code, out = self.main("--yes", "--no-reboot")
        self.assertEqual(code, 0)
        self.assertFalse(self.ran("reboot"))
        self.assertIn("sudo reboot '0 tryboot'", out)

    def test_missing_config_lines_declined_changes_nothing(self):
        self.p.config.write_text(CONFIG.replace("auto_initramfs=1\n", ""))
        code, out = self.main()              # no terminal in tests: answers no
        self.assertEqual(code, 1)
        self.assertIn("auto_initramfs=1: the splash images live in the initramfs", out)
        self.assertIn("Nothing was changed", out)
        self.assertFalse(self.p.opt.exists())
        self.assertEqual(self.cmds, [])

    def test_missing_config_lines_accepted_go_through_trial(self):
        self.p.config.write_text(CONFIG.replace("auto_initramfs=1\n", ""))
        self.main("--yes", "--no-reboot")
        self.assertNotIn(inst.CONFIG_BEGIN, self.p.config.read_text())
        block = self.p.tryboot.read_text().split(inst.CONFIG_BEGIN)[1]
        self.assertIn("\nauto_initramfs=1\n", block)
        self.assertNotIn("enable_uart", block)            # already set under [all]
        self.assertEqual(self.state()["trial"]["config_lines"], ["auto_initramfs=1"])

    def test_refusals(self):
        cases = {
            "kit": (lambda: self.p.cmdline.write_text(STOCK.strip() + " splashkit.via=direct\n"),
                    "splashkit.py restore"),
            "tryboot": (lambda: self.p.tryboot.write_text("someone else's\n"), "isn't ours"),
            "no 240-MP": (lambda: (shutil.rmtree(self.root / "opt/240mp"),
                                   self.p.service_240mp.unlink()), "--force"),
        }
        for name, (break_it, expect) in cases.items():
            with self.subTest(name):
                self.setUp()
                break_it()
                code, out = self.main("--yes")
                self.assertEqual(code, 1)
                self.assertIn(expect, out)
                self.assertFalse(self.p.opt.exists())
                self.tearDown()
        self.setUp()

    def test_force_without_240mp(self):
        shutil.rmtree(self.root / "opt/240mp")
        self.p.service_240mp.unlink()
        code, out = self.main("--yes", "--no-reboot", "--force", "--user", "pi")
        self.assertEqual(code, 0, out)
        self.assertIn("note: 240-MP doesn't seem to be installed", out)

    def test_user_and_data_root_from_service(self):
        self.p.service_240mp.write_text(
            "[Service]\nUser=arcade\nEnvironment=DATA_ROOT=/srv/240mp QT_QPA_PLATFORM=eglfs\n")
        self.main("--yes", "--no-reboot")
        self.assertIn("data_dir = /srv/240mp", self.p.conf.read_text())

    def test_missing_images(self):
        (self.images / "240mp-amber.tga").unlink()
        code, out = self.main("--yes")
        self.assertEqual(code, 1)
        self.assertIn("240mp-amber.tga", out)
        self.assertIn("build_assets.py", out)

    def test_checksum_mismatch(self):
        sums = "".join(f"{hashlib.sha256(TGA).hexdigest()}  {n}\n" for n in NAMES)
        (self.images / "SHA256SUMS").write_text(sums.replace(hashlib.sha256(TGA).hexdigest(), "0" * 64, 1))
        code, out = self.main("--yes")
        self.assertEqual(code, 1)
        self.assertIn("doesn't match SHA256SUMS", out)


class ChooseOutput(FakePi):
    def output(self):
        return inst.config_output(self.p)

    def test_stock_defaults_to_composite(self):
        code, out = self.main("--yes", "--no-reboot")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.output(), "composite")
        self.assertIn("composite is the usual", out)
        self.assertIn("composite (CRT) splash images", out)

    def test_detected_from_config(self):
        for config, want in ((COMPOSITE_240MP + "enable_uart=1\n", "composite"),
                             (HDMI_240MP + "enable_uart=1\n", "hdmi")):
            with self.subTest(want):
                self.p.config.write_text(config)
                code, out = self.main("--no-reboot")       # no terminal: takes the suggestion
                self.assertEqual(code, 0, out)
                self.assertEqual(self.output(), want)
                self.assertIn("config.txt has", out)

    def test_flag_wins(self):
        self.p.config.write_text(COMPOSITE_240MP + "enable_uart=1\n")
        code, out = self.main("--yes", "--no-reboot", "--output", "hdmi")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.output(), "hdmi")
        self.assertIn("output = hdmi", self.p.conf.read_text())

    def test_rerun_remembers_when_config_says_nothing(self):
        self.main("--yes", "--no-reboot", "--output", "hdmi")
        code, out = self.main("--yes", "--no-reboot")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.output(), "hdmi")
        self.assertIn("the last install used it", out)

    def test_prompt(self):
        import sys
        real_stdin = sys.stdin
        for answers, want in ((["", ], "composite"), (["2"], "hdmi"), (["h", "2"], "hdmi"),
                              (["1"], "composite"), (["HDMI"], "hdmi")):
            with self.subTest(answers):
                feed = iter(answers)
                inst.input = lambda prompt: next(feed)
                sys.stdin = type("TTY", (), {"isatty": lambda self: True})()
                try:
                    code, out = self.main("--no-reboot")
                finally:
                    sys.stdin = real_stdin
                    del inst.input
                # the config lines question isn't asked: stock CONFIG has both
                self.assertEqual(code, 0, out)
                self.assertEqual(self.output(), want)
                self.assertIn("Which video output", out)
                self.assertIn(f"Using {inst.OUTPUT_LABELS[want]}.", out)

    def test_status_shows_output(self):
        self.main("--yes", "--no-reboot", "--output", "hdmi")
        out = io.StringIO()
        with redirect_stdout(out):
            inst.main(["--status"])
        self.assertIn("video output: HDMI", out.getvalue())


class Trial(FakePi):
    def promote(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = inst.main(["--promote"])
        return code, out.getvalue()

    def status(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = inst.main(["--status"])
        return code, out.getvalue()

    def test_promote_on_trial_boot(self):
        self.p.config.write_text(CONFIG.replace("auto_initramfs=1\n", ""))
        self.main("--yes")
        self.trial_boot()
        code, out = self.promote()
        self.assertEqual(code, 0, out)
        cmd = self.p.cmdline.read_text().split()
        self.assertTrue(inst.splash_enabled(cmd))
        self.assertFalse(any(t.startswith("240mp_splash.trial") for t in cmd))
        self.assertIn("auto_initramfs=1\n" + inst.CONFIG_END, self.p.config.read_text())
        self.assertFalse(self.p.trial_cmdline.exists() or self.p.tryboot.exists())
        self.assertEqual(self.state()["state"], "installed")
        sync_runs = [e for c, e in zip(self.cmds, self.envs) if c[-1].endswith("240mp-splash-sync")]
        self.assertEqual(sync_runs, [{"SPLASH_TRIGGER": "install (trial boot)"}])
        self.assertEqual(self.status()[0], 0)

    def test_promote_ignores_other_boots(self):
        self.main("--yes")
        self.normal_boot()
        self.promote()
        self.assertEqual(self.p.cmdline.read_text(), STOCK)
        self.assertEqual(self.state()["state"], "pending")

    def test_status_pending_then_didnt_take(self):
        self.main("--yes", "--no-reboot")
        code, out = self.status()
        self.assertIn("trial pending", out)
        self.normal_boot()
        code, out = self.status()
        self.assertEqual(code, 1)
        self.assertIn("trial didn't take", out)
        self.assertIn("Nothing was changed", out)

    def test_rerun_after_install_needs_no_trial(self):
        self.main("--yes")
        self.trial_boot()
        self.promote()
        self.cmds.clear()
        code, out = self.main("--yes")
        self.assertEqual(code, 0, out)
        self.assertIn("no reboot needed", out)
        self.assertFalse(self.ran("reboot"))
        self.assertFalse(self.p.trial_cmdline.exists())

    def test_rerun_keeps_our_config_lines_without_asking(self):
        self.p.config.write_text(CONFIG.replace("auto_initramfs=1\n", ""))
        self.main("--yes")
        self.trial_boot()
        self.promote()
        code, out = self.main()            # no --yes and no terminal: fails if it asks
        self.assertEqual(code, 0, out)
        self.assertEqual(self.p.config.read_text().count(inst.CONFIG_BEGIN), 1)


class Uninstall(FakePi):
    def uninstall(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = inst.main(["--uninstall", "--yes"])
        return code, out.getvalue()

    def test_after_install_everything_goes(self):
        self.p.config.write_text(CONFIG.replace("auto_initramfs=1\n", ""))
        config_before = self.p.config.read_text()
        self.main("--yes")
        self.trial_boot()
        with redirect_stdout(io.StringIO()):
            inst.main(["--promote"])
        code, out = self.uninstall()
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(self.p.cmdline.read_text().split()), sorted(STOCK.split()))
        self.assertEqual(self.p.config.read_text(), config_before)
        for path in (self.p.opt, self.p.etc, self.p.state_dir, self.p.backup, self.p.hook,
                     self.p.bin / "240mp-splash-sync"):
            self.assertFalse(path.exists() or path.is_symlink(), path)
        self.assertEqual(list(self.p.firmware.glob("240mp-*")), [])
        self.assertFalse(list(self.p.units.glob("240mp-splash*")))
        self.assertTrue((self.p.units / "240mp.service").exists())
        disabled = self.ran("systemctl", "disable", "--now")
        self.assertEqual(len(disabled), 1)
        self.assertNotIn("240mp-splash-sync.service", disabled[0])     # no [Install]: stop only
        self.assertTrue(self.ran("systemctl", "stop", "240mp-splash-sync.service"))
        self.assertTrue(self.ran("systemctl", "stop", "240mp-splash-sync-catchup.service"))
        self.assertIn(inst.REBUILDING, out)
        self.assertTrue(self.ran("update-initramfs"))

    def test_during_pending_trial(self):
        self.main("--yes", "--no-reboot")
        code, out = self.uninstall()
        self.assertEqual(code, 0)
        self.assertEqual(self.p.cmdline.read_text(), STOCK)
        self.assertFalse(self.p.tryboot.exists() or self.p.trial_cmdline.exists())

    def test_leaves_foreign_tryboot(self):
        self.p.tryboot.write_text("someone else's\n")
        self.uninstall()
        self.assertTrue(self.p.tryboot.exists())

    def test_declined(self):
        self.main("--yes", "--no-reboot")
        out = io.StringIO()
        with redirect_stdout(out):
            code = inst.main(["--uninstall"])
        self.assertEqual(code, 1)
        self.assertTrue(self.p.opt.exists())


if __name__ == "__main__":
    unittest.main()
