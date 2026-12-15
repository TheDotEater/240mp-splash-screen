# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for tools/gen-hook.py and the hook it generates. Run from the repo root:

    python3 -m unittest discover -s tools/tests -v

The hook itself is run under sh with a fake hook-functions (add_firmware).
"""
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
_loader = importlib.machinery.SourceFileLoader("gen_hook", str(REPO / "tools/gen-hook.py"))
_spec = importlib.util.spec_from_loader("gen_hook", _loader)
gen = importlib.util.module_from_spec(_spec)
_loader.exec_module(gen)

THEMES = json.loads((REPO / "themes/themes.json").read_text())
HOOK = REPO / "hooks/240mp-splash-hook.sh"


def quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue() + err.getvalue()


class Generate(unittest.TestCase):
    def test_committed_hook_is_up_to_date(self):
        code, out = quiet(gen.main, ["--check"])
        self.assertEqual(code, 0, out)

    def test_every_image_once(self):
        names = gen.image_names(THEMES)
        self.assertEqual(len(names), len(THEMES["themes"]) + 1)
        self.assertEqual(names[-1], THEMES["default"]["file"])
        text = gen.render(THEMES)
        for n in names:
            self.assertEqual(text.count(f"\nsplash_image {n}\n"), 1)

    def test_duplicates_are_dropped(self):
        themes = json.loads(json.dumps(THEMES))
        themes["themes"].append(dict(themes["themes"][0]))
        self.assertEqual(gen.image_names(themes), gen.image_names(THEMES))

    def test_unsafe_names_rejected(self):
        for bad in ("a b.tga", "x;rm -rf /.tga", "sub/dir.tga", "../x.tga", "$(id).tga",
                    "x.png", ".hidden.tga"):
            with self.subTest(bad):
                themes = json.loads(json.dumps(THEMES))
                themes["themes"][0]["file"] = bad
                with self.assertRaises(ValueError):
                    gen.image_names(themes)

    def test_check_detects_stale_file(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "hook.sh"
            self.assertEqual(quiet(gen.main, ["--out", str(out), "--check"])[0], 1)
            self.assertEqual(quiet(gen.main, ["--out", str(out)])[0], 0)
            self.assertTrue(os.access(out, os.X_OK))
            self.assertEqual(quiet(gen.main, ["--out", str(out), "--check"])[0], 0)
            out.write_text(out.read_text() + "# edited\n")
            self.assertEqual(quiet(gen.main, ["--out", str(out), "--check"])[0], 1)


@unittest.skipUnless(shutil.which("sh"), "no sh")
class RunHook(unittest.TestCase):
    """Run the generated hook with a fake hook-functions and firmware folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.fw, self.log = d / "firmware", d / "added"
        self.fw.mkdir()
        funcs = d / "hook-functions"
        funcs.write_text(f'add_firmware() {{ [ "$1" != fail.tga ] && echo "$1" >> {self.log}; }}\n')
        text = gen.render(THEMES)
        text = text.replace(". /usr/share/initramfs-tools/hook-functions", f". {funcs}")
        text = text.replace("SPLASH_FIRMWARE_DIR=/lib/firmware", f"SPLASH_FIRMWARE_DIR={self.fw}")
        self.hook = d / "hook"
        self.hook.write_text(text)

    def tearDown(self):
        self.tmp.cleanup()

    def run_hook(self, *args):
        return subprocess.run(["sh", str(self.hook), *args], capture_output=True, text=True)

    def added(self):
        return self.log.read_text().split() if self.log.exists() else []

    def test_adds_every_present_image(self):
        names = gen.image_names(THEMES)
        for n in names:
            (self.fw / n).write_bytes(b"tga")
        res = self.run_hook()
        self.assertEqual((res.returncode, res.stderr), (0, ""))
        self.assertEqual(self.added(), names)

    def test_missing_images_warn_but_never_fail(self):
        (self.fw / "240mp-amber.tga").write_bytes(b"tga")
        res = self.run_hook()
        self.assertEqual(res.returncode, 0)
        self.assertEqual(self.added(), ["240mp-amber.tga"])
        self.assertIn("240mp-video-1.tga is missing", res.stderr)

    def test_add_firmware_failure_doesnt_fail_the_hook(self):
        text = self.hook.read_text().replace("splash_image 240mp-video-1.tga",
                                             "splash_image fail.tga")
        self.hook.write_text(text)
        (self.fw / "fail.tga").write_bytes(b"tga")
        res = self.run_hook()
        self.assertEqual(res.returncode, 0)
        self.assertIn("couldn't add fail.tga", res.stderr)

    def test_set_e_caller_still_succeeds(self):
        # mkinitramfs may run hooks in a shell with errexit; missing images must still pass.
        res = subprocess.run(["sh", "-e", str(self.hook)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

    def test_prereqs(self):
        res = self.run_hook("prereqs")
        self.assertEqual((res.returncode, res.stdout.strip()), (0, ""))
        self.assertEqual(self.added(), [])


if __name__ == "__main__":
    unittest.main()
