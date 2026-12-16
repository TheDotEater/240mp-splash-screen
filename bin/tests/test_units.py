# SPDX-License-Identifier: GPL-3.0-or-later
"""Checks on systemd/: units point at real programs, the template fills in, and
(where systemd-analyze exists) systemd accepts them."""
import configparser
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
UNITS = REPO / "systemd"
INSTALL_DIR = "/opt/240mp-splash/"


def render(template, data_dir="/home/pi/.local/share/240-MP"):
    return template.read_text().replace("@DATA_DIR@", data_dir)


def parse(text):
    cp = configparser.ConfigParser(strict=False, interpolation=None, delimiters=("=",))
    cp.optionxform = str
    # systemd allows repeated keys; keep the last, which is enough for these checks
    cp.read_string(text)
    return cp


def unit_files():
    return sorted(f for f in UNITS.iterdir() if f.suffix in (".service", ".timer", ".in"))


class Units(unittest.TestCase):
    def test_exec_lines_use_installed_programs(self):
        for f in unit_files():
            for line in f.read_text().splitlines():
                if line.startswith(("ExecStart=", "ExecStop=")) and INSTALL_DIR in line:
                    prog = line.split(INSTALL_DIR, 1)[1].split()[0]
                    with self.subTest(f.name):
                        self.assertTrue((REPO / "bin" / prog).is_file(), prog)

    def test_template_is_the_only_placeholder(self):
        for f in unit_files():
            with self.subTest(f.name):
                self.assertEqual("@DATA_DIR@" in f.read_text(), f.name.endswith(".in"))
        rendered = render(UNITS / "240mp-splash-sync.path.in")
        self.assertNotIn("@", rendered)
        self.assertIn("PathChanged=/home/pi/.local/share/240-MP/config.json", rendered)
        self.assertIn("PathChanged=/home/pi/.local/share/240-MP/custom_color_schemes.json",
                      rendered)

    def test_each_trigger_starts_its_own_labelled_service(self):
        # Pi 4, 2026-12-15: with one shared service, path-started runs were
        # labelled "timer" (systemd kept the timer's TRIGGER_UNIT).
        path = parse(render(UNITS / "240mp-splash-sync.path.in"))
        self.assertEqual(path["Path"]["Unit"], "240mp-splash-sync.service")
        timer = parse((UNITS / "240mp-splash-sync.timer").read_text())
        self.assertIn("OnBootSec", timer["Timer"])
        self.assertEqual(timer["Timer"]["Unit"], "240mp-splash-sync-catchup.service")
        for name, label in (("240mp-splash-sync.service", "path"),
                            ("240mp-splash-sync-catchup.service", "timer")):
            with self.subTest(name):
                u = parse((UNITS / name).read_text())
                self.assertEqual(u["Service"]["Environment"], f"SPLASH_TRIGGER={label}")
                self.assertEqual(u["Service"]["Type"], "oneshot")
                self.assertIn("240mp-splash-sync", u["Service"]["ExecStart"])
                self.assertFalse(u.has_section("Install"))   # started only by its trigger

    def test_sync_services_have_no_start_limit(self):
        # Seen on the 3B+ 2026-12-14: stepping through themes hit start-limit-hit.
        for name in ("240mp-splash-sync.service", "240mp-splash-sync-catchup.service"):
            with self.subTest(name):
                u = parse((UNITS / name).read_text())
                self.assertEqual(u["Unit"]["StartLimitIntervalSec"], "0")

    def test_shutdown_sync_stops_after_240mp_with_boot_mounted(self):
        u = parse((UNITS / "240mp-splash-sync-shutdown.service").read_text())
        self.assertIn("240mp.service", u["Unit"]["Before"].split())
        self.assertIn("/boot/firmware", u["Unit"]["RequiresMountsFor"].split())
        self.assertEqual(u["Service"]["Type"], "oneshot")
        self.assertEqual(u["Service"]["RemainAfterExit"], "yes")
        self.assertIn("240mp-splash-sync", u["Service"]["ExecStop"])
        self.assertEqual(u["Service"]["Environment"], "SPLASH_TRIGGER=shutdown")

    def test_nothing_delays_240mp_at_boot(self):
        # 240mp.service is After=multi-user.target, so anything multi-user.target
        # wants runs first. Only instant units may be wanted there.
        for f in unit_files():
            u = parse(render(f))
            wanted = u["Install"].get("WantedBy", "") if u.has_section("Install") else ""
            if "multi-user.target" in wanted and f.name.endswith(".service"):
                with self.subTest(f.name):
                    # Either instant, or only runs on the installer's one trial boot.
                    trial_only = u["Unit"].get("ConditionKernelCommandLine") == "240mp_splash.trial"
                    self.assertTrue(u["Service"].get("ExecStart") == "/bin/true" or trial_only)

    @unittest.skipUnless(shutil.which("systemd-analyze"), "systemd-analyze not installed")
    def test_systemd_analyze_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            names = []
            for f in unit_files():
                name = f.name[:-3] if f.name.endswith(".in") else f.name
                (tmp / name).write_text(render(f))
                names.append(str(tmp / name))
            res = subprocess.run(["systemd-analyze", "verify", *names],
                                 capture_output=True, text=True)
            self.assertEqual((res.returncode, res.stderr.strip()), (0, ""))


if __name__ == "__main__":
    unittest.main()
