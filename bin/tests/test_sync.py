# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for bin/240mp-splash-sync, using a fake root and a fake lsinitramfs."""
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
HELPER = REPO / "bin/240mp-splash-sync"
os.environ.setdefault("SPLASH_ROOT", "/nonexistent")

_loader = importlib.machinery.SourceFileLoader("splash_sync", str(HELPER))
_spec = importlib.util.spec_from_loader("splash_sync", _loader)
sync = importlib.util.module_from_spec(_spec)
_loader.exec_module(sync)

THEMES = json.loads((REPO / "themes/themes.json").read_text())
ALL_IMAGES = [t["file"] for t in THEMES["themes"]] + [THEMES["default"]["file"]]
CMDLINE = ("console=serial0,115200 root=PARTUUID=abcd-02 rootfstype=ext4 fsck.repair=yes "
           "rootwait quiet fullscreen_logo=1 fullscreen_logo_name=240mp-video-1.tga "
           "vt.global_cursor_default=0\n")
DATA = "home/pi/.local/share/240-MP"
SCHEME = {"primary": "#FFFFFF", "secondary": "#C2BFE4", "tertiary": "#8480C9",
          "surface": "#0A0094", "accent": "#AECFFF"}


class FakeRoot(unittest.TestCase):
    """A fake root with 240-MP installed, splash enabled and every image baked in."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.old_root = os.environ.get("SPLASH_ROOT")
        os.environ["SPLASH_ROOT"] = str(self.root)
        self.p = sync.paths()
        for d in ("etc/240mp-splash", "opt/240mp-splash", "opt/240mp/bin", "boot/firmware",
                  "lib/firmware", DATA):
            (self.root / d).mkdir(parents=True)
        self.write_conf()
        shutil.copy(REPO / "themes/themes.json", self.p.themes)
        self.p.cmdline.write_text(CMDLINE)
        for name in ALL_IMAGES:
            (self.p.firmware / name).write_bytes(b"tga")
        self.initramfs = {"initramfs8": list(ALL_IMAGES), "initramfs_2712": list(ALL_IMAGES)}
        self.write_initramfs()
        self.scans = 0
        self.real_list, self.real_delay = sync.list_initramfs, sync.CONFIG_RETRY_DELAY
        sync.list_initramfs = self.fake_list
        sync.CONFIG_RETRY_DELAY = 0

    def tearDown(self):
        sync.list_initramfs, sync.CONFIG_RETRY_DELAY = self.real_list, self.real_delay
        if self.old_root is None:
            del os.environ["SPLASH_ROOT"]
        else:
            os.environ["SPLASH_ROOT"] = self.old_root
        self.tmp.cleanup()

    # helpers

    def write_conf(self, extra=""):
        self.p.conf.write_text(f"# test\ndata_dir = /{DATA}\n{extra}")

    def write_initramfs(self):
        for f in self.p.boot.glob("initramfs*"):
            f.unlink()
        for name, images in self.initramfs.items():
            (self.p.boot / name).write_text("\n".join(images) + "\n")

    def fake_list(self, path):
        self.scans += 1
        return ["kernel.ko"] + path.read_text().split()   # names, as list_initramfs returns

    def config(self, obj):
        text = obj if isinstance(obj, str) else json.dumps(obj, indent=4)
        (self.root / DATA / "config.json").write_text(text)

    def scheme(self, name):
        self.config({"app": {"color_scheme": name}, "modules": {}})

    def run_sync(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = sync.main(list(args))
        return code, out.getvalue()

    def cmdline_image(self):
        return sync.current_image(self.p.cmdline.read_text())

    def status(self):
        return json.loads(self.p.status.read_text())


class Choosing(FakeRoot):
    def check(self, image, kind):
        code, out = self.run_sync()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.cmdline_image(), image, out)
        self.assertEqual(self.status()["kind"], kind)
        return out

    def test_every_builtin_theme(self):
        for theme in THEMES["themes"]:
            with self.subTest(theme["name"]):
                self.scheme(theme["name"])
                self.check(theme["file"], "theme")

    def test_no_config_json_is_video_1(self):
        self.scheme("Amber")
        self.run_sync()
        (self.root / DATA / "config.json").unlink()
        self.check("240mp-video-1.tga", "video-1")

    def test_no_data_dir_is_video_1(self):
        shutil.rmtree(self.root / DATA)
        self.p.cmdline.write_text(CMDLINE.replace("240mp-video-1", "240mp-amber"))
        self.check("240mp-video-1.tga", "video-1")

    def test_missing_key_is_video_1(self):
        for cfg in ({"modules": {}}, {"app": {}}, {"app": {"color_scheme": ""}},
                    {"app": {"color_scheme": None}}):
            with self.subTest(cfg):
                self.p.cmdline.write_text(CMDLINE.replace("240mp-video-1", "240mp-amber"))
                self.config(cfg)
                self.check("240mp-video-1.tga", "video-1")

    def test_custom_is_video_1(self):
        self.scheme("Custom")
        self.p.cmdline.write_text(CMDLINE.replace("240mp-video-1", "240mp-amber"))
        self.check("240mp-video-1.tga", "video-1")

    def test_named_custom_scheme_is_video_1(self):
        (self.root / DATA / "custom_color_schemes.json").write_text(
            json.dumps({"My Theme": SCHEME}))
        self.scheme("My Theme")
        out = self.check("240mp-video-1.tga", "video-1")
        self.assertIn("custom_color_schemes.json", out)

    def test_custom_scheme_overrides_builtin_name(self):
        (self.root / DATA / "custom_color_schemes.json").write_text(json.dumps({"Amber": SCHEME}))
        self.scheme("Amber")
        self.check("240mp-video-1.tga", "video-1")

    def test_invalid_custom_schemes_are_ignored_like_240mp(self):
        bad = dict(SCHEME, accent="red")
        for content in ("{not json", json.dumps({"Amber": bad}), json.dumps({"Am": SCHEME}),
                        json.dumps({"Amber": {k: SCHEME[k] for k in list(SCHEME)[:4]}})):
            with self.subTest(content):
                (self.root / DATA / "custom_color_schemes.json").write_text(content)
                self.scheme("Amber")
                self.check("240mp-amber.tga", "theme")

    def test_unknown_or_wrong_case_is_fallback(self):
        for name in ("Nonexistent", "amber", "video 1"):
            with self.subTest(name):
                self.scheme(name)
                out = self.check("240mp-default.tga", "fallback")
                self.assertIn("unknown theme", out)

    def test_non_string_scheme_is_fallback(self):
        self.config({"app": {"color_scheme": 5}})
        self.check("240mp-default.tga", "fallback")

    def test_app_not_object_is_fallback(self):
        self.config({"app": "Amber"})
        self.check("240mp-default.tga", "fallback")

    def test_invalid_json_is_fallback_after_retries(self):
        for text in ("", "{\"app\": {\"color_sch", "[1, 2]", "\xff\xfe"):
            with self.subTest(text):
                self.config(text)
                out = self.check("240mp-default.tga", "fallback")
                self.assertIn("tries", self.status()["reason"])

    def test_half_written_config_recovers_on_retry(self):
        path = self.root / DATA / "config.json"
        good = json.dumps({"app": {"color_scheme": "Terminal"}})
        path.write_text(good[:10])
        real_sleep = sync.time.sleep

        def finish_write(_):
            path.write_text(good)
        sync.time.sleep = finish_write
        try:
            self.check("240mp-terminal.tga", "theme")
        finally:
            sync.time.sleep = real_sleep

    def test_240mp_not_installed_is_fallback(self):
        shutil.rmtree(self.root / "opt/240mp")
        self.scheme("Amber")
        out = self.check("240mp-default.tga", "fallback")
        self.assertIn("installed", out)

    def test_internal_error_is_fallback(self):
        real = sync.read_config
        sync.read_config = lambda *a, **k: 1 / 0
        try:
            self.check("240mp-default.tga", "fallback")
        finally:
            sync.read_config = real


class History(FakeRoot):
    def setUp(self):
        super().setUp()
        self.saved_env = {k: os.environ.pop(k, None) for k in ("SPLASH_TRIGGER", "TRIGGER_UNIT")}

    def tearDown(self):
        for k, v in self.saved_env.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v
        super().tearDown()

    def test_trigger_is_recorded(self):
        for env, expected in (({}, "manual"),
                              ({"SPLASH_TRIGGER": "path"}, "path (240-MP saved its settings)"),
                              ({"SPLASH_TRIGGER": "timer"}, "timer (catch-up after boot)"),
                              ({"SPLASH_TRIGGER": "shutdown"}, "shutdown"),
                              ({"SPLASH_TRIGGER": "install"}, "install")):
            with self.subTest(expected):
                os.environ.update(env)
                self.run_sync()
                self.assertEqual(self.status()["trigger"], expected)
                for k in env:
                    del os.environ[k]

    def test_stale_trigger_unit_is_ignored(self):
        # Pi 4, 2026-12-15: systemd kept TRIGGER_UNIT at the timer's value for
        # later path-started runs, so only SPLASH_TRIGGER counts.
        os.environ["TRIGGER_UNIT"] = "240mp-splash-sync.timer"
        os.environ["SPLASH_TRIGGER"] = "path"
        self.run_sync()
        self.assertEqual(self.status()["trigger"], "path (240-MP saved its settings)")
        del os.environ["SPLASH_TRIGGER"]
        self.run_sync()
        self.assertEqual(self.status()["trigger"], "manual")

    def test_history_keeps_earlier_syncs_newest_first(self):
        for name in ("Amber", "Terminal", "Synthwave"):
            self.scheme(name)
            self.run_sync()
        st = self.status()
        self.assertEqual(st["scheme"], "Synthwave")
        self.assertEqual([h["scheme"] for h in st["history"]], ["Terminal", "Amber"])
        self.assertNotIn("history", st["history"][0])

    def test_history_is_capped(self):
        for i in range(sync.HISTORY + 5):
            self.scheme("Amber" if i % 2 else "Terminal")
            self.run_sync()
        self.assertEqual(len(self.status()["history"]), sync.HISTORY)

    def test_status_shows_trigger_and_history(self):
        os.environ["SPLASH_TRIGGER"] = "shutdown"
        self.scheme("Amber")
        self.run_sync()
        del os.environ["SPLASH_TRIGGER"]
        os.environ["SPLASH_TRIGGER"] = "timer"
        self.run_sync()
        out = io.StringIO()
        with redirect_stdout(out):
            sync.main(["--status"])
        text = out.getvalue()
        self.assertIn("started by:    timer", text)
        self.assertIn("Earlier syncs (newest first):", text)
        self.assertRegex(text, r"changed  240mp-amber.tga  \[shutdown\]")

    def test_old_flat_status_file_is_accepted(self):
        self.p.state_dir.mkdir(parents=True)
        self.p.status.write_text(json.dumps({"time": "t", "action": "changed"}))
        self.scheme("Amber")
        self.run_sync()
        self.assertEqual(self.status()["history"][0]["time"], "t")


class Passes(FakeRoot):
    def test_change_during_sync_triggers_another_pass(self):
        self.scheme("Amber")
        real_sync, calls = sync.sync, []

        def sync_then_save(p, dry_run=False):
            result = real_sync(p, dry_run)
            calls.append(1)
            if len(calls) == 1:           # 240-MP saves again while we run
                self.scheme("Terminal")
            return result
        sync.sync = sync_then_save
        try:
            code, out = self.run_sync()
        finally:
            sync.sync = real_sync
        self.assertEqual((code, len(calls)), (0, 2), out)
        self.assertIn("syncing again", out)
        self.assertEqual(self.cmdline_image(), "240mp-terminal.tga")
        self.assertEqual(self.status()["scheme"], "Terminal")

    def test_gives_up_after_max_passes(self):
        self.scheme("Amber")
        real_sync, n = sync.sync, [0]

        def always_changing(p, dry_run=False):
            n[0] += 1
            self.config({"app": {"color_scheme": "Amber"}, "pad": "x" * n[0]})
            return real_sync(p, dry_run)
        sync.sync = always_changing
        try:
            code, out = self.run_sync()
        finally:
            sync.sync = real_sync
        self.assertEqual(n[0], sync.MAX_PASSES)
        self.assertIn("still changing", out)

    def test_one_pass_when_nothing_changes(self):
        self.scheme("Amber")
        code, out = self.run_sync()
        self.assertNotIn("syncing again", out)


class Initramfs(FakeRoot):
    def test_image_missing_from_initramfs_uses_fallback(self):
        self.initramfs["initramfs8"].remove("240mp-amber.tga")
        self.write_initramfs()
        self.scheme("Amber")
        code, out = self.run_sync()
        self.assertEqual((code, self.cmdline_image()), (0, "240mp-default.tga"), out)
        self.assertIn("isn't in the initramfs", self.status()["reason"])

    def test_nothing_usable_changes_nothing(self):
        self.initramfs = {"initramfs8": []}
        self.write_initramfs()
        self.scheme("Amber")
        code, out = self.run_sync()
        self.assertEqual(code, 1)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)
        self.assertEqual(self.status()["action"], "error")

    def test_no_initramfs_changes_nothing(self):
        self.initramfs = {}
        self.write_initramfs()
        self.scheme("Amber")
        self.assertEqual(self.run_sync()[0], 1)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)

    def test_manifest_is_reused_until_initramfs_changes(self):
        self.scheme("Amber")
        self.run_sync()
        first = self.scans
        self.scheme("Terminal")
        self.run_sync()
        self.assertEqual(self.scans, first)
        self.initramfs["initramfs8"].remove("240mp-synthwave.tga")
        self.initramfs["initramfs8"].append("extra")    # size changes
        self.write_initramfs()
        self.scheme("Synthwave")
        self.run_sync()
        self.assertGreater(self.scans, first)
        self.assertEqual(self.cmdline_image(), "240mp-default.tga")

    def test_image_prefix_for_the_test_kit(self):
        self.write_conf("image_prefix = splashkit-\n")
        self.initramfs = {"initramfs8": ["splashkit-" + n for n in ALL_IMAGES]}
        self.write_initramfs()
        self.p.cmdline.write_text(CMDLINE.replace("240mp-video-1", "splashkit-240mp-video-1"))
        self.scheme("Kinescope")
        code, out = self.run_sync()
        self.assertEqual((code, self.cmdline_image()), (0, "splashkit-240mp-kinescope.tga"), out)

    def test_refresh_manifest(self):
        code, out = self.run_sync("--refresh-manifest")
        self.assertEqual(code, 0, out)
        self.assertIn("9 of 9", out)
        self.assertEqual(json.loads(self.p.manifest.read_text())["files"]["initramfs8"]["images"],
                         sorted(ALL_IMAGES))


class CmdlineSafety(FakeRoot):
    def test_only_the_token_changes(self):
        self.scheme("T-120")
        self.run_sync()
        self.assertEqual(self.p.cmdline.read_text(),
                         CMDLINE.replace("240mp-video-1", "240mp-t-120"))

    def test_odd_spacing_and_no_newline_kept(self):
        odd = "console=serial0,115200  root=/dev/x   fullscreen_logo_name=240mp-video-1.tga\tquiet"
        self.p.cmdline.write_text(odd)
        self.scheme("Amber")
        self.run_sync()
        self.assertEqual(self.p.cmdline.read_text(), odd.replace("240mp-video-1", "240mp-amber"))

    def test_unchanged_is_not_written(self):
        self.scheme("Video 1")
        before = self.p.cmdline.stat().st_mtime_ns
        os.utime(self.p.cmdline, ns=(1, 1))
        code, out = self.run_sync()
        self.assertEqual(code, 0)
        self.assertEqual(self.p.cmdline.stat().st_mtime_ns, 1)
        self.assertEqual(self.status()["action"], "unchanged")

    def test_no_token_means_splash_not_enabled(self):
        text = CMDLINE.replace(" fullscreen_logo_name=240mp-video-1.tga", "")
        self.p.cmdline.write_text(text)
        self.scheme("Amber")
        code, out = self.run_sync()
        self.assertEqual(code, 0)
        self.assertEqual(self.p.cmdline.read_text(), text)
        self.assertEqual(self.status()["action"], "splash not enabled")

    def test_similar_tokens_are_not_touched(self):
        text = "x.fullscreen_logo_name=a fullscreen_logo_name=240mp-video-1.tga\n"
        self.p.cmdline.write_text(text)
        self.scheme("Amber")
        self.run_sync()
        self.assertEqual(self.p.cmdline.read_text(),
                         "x.fullscreen_logo_name=a fullscreen_logo_name=240mp-amber.tga\n")

    def test_refuses_multiline_or_duplicate_tokens(self):
        for text in (CMDLINE + "second line\n",
                     CMDLINE.replace("quiet", "fullscreen_logo_name=240mp-amber.tga")):
            with self.subTest(text):
                self.p.cmdline.write_text(text)
                self.scheme("Terminal")
                code, out = self.run_sync()
                self.assertEqual(code, 1)
                self.assertEqual(self.p.cmdline.read_text(), text)

    def test_dry_run_writes_nothing(self):
        self.scheme("Amber")
        code, out = self.run_sync("--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would change 240mp-video-1.tga -> 240mp-amber.tga", out)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)
        self.assertFalse(self.p.status.exists())
        self.assertFalse(self.p.manifest.exists())

    def test_bad_read_back_restores_original(self):
        real = sync.write_atomic
        calls = []

        def corrupting(path, text):
            if path == self.p.cmdline:
                calls.append(text)
                if len(calls) == 1:          # the new cmdline lands damaged
                    text += "junk\n"
            real(path, text)
        sync.write_atomic = corrupting
        try:
            self.scheme("Amber")
            code, out = self.run_sync()
        finally:
            sync.write_atomic = real
        self.assertEqual(code, 1)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)
        self.assertIn("put back", self.status()["error"])

    def test_no_temp_files_left(self):
        self.scheme("Amber")
        self.run_sync()
        self.assertEqual(sorted(f.name for f in self.p.boot.iterdir()),
                         ["cmdline.txt", "initramfs8", "initramfs_2712"])

    def test_check_edit_rejects_other_changes(self):
        with self.assertRaises(sync.SyncError):
            sync.check_edit(CMDLINE, CMDLINE.replace("quiet", "loud"), "240mp-video-1.tga")
        with self.assertRaises(sync.SyncError):
            sync.check_edit(CMDLINE, CMDLINE.replace(" quiet", ""), "240mp-video-1.tga")
        with self.assertRaises(sync.SyncError):
            sync.replace_image(CMDLINE, "two words.tga")


class PrintImage(FakeRoot):
    def test_prints_choice_without_changing_anything(self):
        self.scheme("Amber")
        code, out = self.run_sync("--print-image")
        self.assertEqual((code, out.strip()), (0, "240mp-amber.tga"))
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)
        self.assertFalse(self.p.status.exists())

    def test_works_before_the_splash_is_enabled(self):
        self.p.cmdline.write_text("console=serial0,115200 root=/dev/x\n")
        self.scheme("Terminal")
        self.assertEqual(self.run_sync("--print-image")[1].strip(), "240mp-terminal.tga")

    def test_falls_back_when_image_missing(self):
        self.initramfs["initramfs8"].remove("240mp-amber.tga")
        self.write_initramfs()
        self.scheme("Amber")
        self.assertEqual(self.run_sync("--print-image")[1].strip(), "240mp-default.tga")

    def test_fails_when_nothing_usable(self):
        self.initramfs = {"initramfs8": []}
        self.write_initramfs()
        code, out = self.run_sync("--print-image")
        self.assertEqual((code, out.strip()), (1, ""))


class Settings(FakeRoot):
    def test_missing_conf_is_an_error_and_changes_nothing(self):
        self.p.conf.unlink()
        self.scheme("Amber")
        code, out = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("re-run the installer", out)
        self.assertEqual(self.p.cmdline.read_text(), CMDLINE)

    def test_parse_conf(self):
        self.assertEqual(sync.parse_conf("# c\n\na = 1\nb='/x y'\nc=\n"),
                         {"a": "1", "b": "/x y", "c": ""})
        with self.assertRaises(sync.SyncError):
            sync.parse_conf("no equals sign\n")


class Status(FakeRoot):
    def status_out(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = sync.main(["--status"])
        return code, out.getvalue()

    def test_explains_the_fallback(self):
        self.config("{broken")
        self.run_sync()
        code, out = self.status_out()
        self.assertEqual(code, 0, out)
        self.assertIn("not valid JSON", out)
        self.assertIn("cmdline.txt shows: 240mp-default.tga", out)
        self.assertIn("initramfs8: 9 splash images, includes 240mp-default.tga", out)

    def test_before_any_sync(self):
        code, out = self.status_out()
        self.assertIn("none recorded yet", out)
        self.assertIn("a sync now would pick 240mp-video-1.tga", out)

    def test_flags_image_missing_from_initramfs(self):
        self.initramfs["initramfs_2712"].remove("240mp-video-1.tga")
        self.write_initramfs()
        code, out = self.status_out()
        self.assertEqual(code, 1)
        self.assertIn("initramfs_2712: 8 splash images, MISSING 240mp-video-1.tga", out)

    def test_splash_not_enabled(self):
        self.p.cmdline.write_text("console=serial0,115200 root=/dev/x\n")
        code, out = self.status_out()
        self.assertIn("splash isn't enabled", out)


if __name__ == "__main__":
    unittest.main()
