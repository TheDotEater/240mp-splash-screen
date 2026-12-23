# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for tools/make_release.py and install.sh's download mode. Run from the repo root:

    python3 -m unittest discover -s tools/tests -v

Uses fake images, so ImageMagick isn't needed. The install.sh tests need bash,
curl, sha256sum and tar, and are skipped without them.
"""
import hashlib
import importlib.machinery
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "tools"))
import make_release as mr  # noqa: E402

_loader = importlib.machinery.SourceFileLoader("rel_install", str(REPO / "bin/240mp-splash-install"))
_spec = importlib.util.spec_from_loader("rel_install", _loader)
inst = importlib.util.module_from_spec(_spec)
_loader.exec_module(inst)

TGA = bytes([0, 0, 2] + [0] * 9) + (720).to_bytes(2, "little") + (480).to_bytes(2, "little") \
    + bytes([24, 0x20]) + b"\0" * 30
HAVE_SHELL = all(shutil.which(t) for t in ("bash", "curl", "sha256sum", "tar"))


def fake_images(d, names):
    d.mkdir(parents=True, exist_ok=True)
    for n in names:
        (d / n).write_bytes(TGA + n.encode())
    (d / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256((d / n).read_bytes()).hexdigest()}  {n}\n" for n in names))


class Release(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.dist, self.out = d / "dist", d / "release"
        self.images = self.dist / "splash"
        self.names = mr.image_names()
        for sub in mr.IMAGE_SETS:
            fake_images(self.dist / sub, self.names)
        os.environ["SOURCE_DATE_EPOCH"] = "1700000000"

    def tearDown(self):
        del os.environ["SOURCE_DATE_EPOCH"]
        self.tmp.cleanup()

    def build(self, out=None):
        return mr.make_release(dist=self.dist, out=out or self.out, allow_dirty=True)

    def members(self):
        with tarfile.open(self.out / mr.TARBALL) as tar:
            return {m.name: m for m in tar.getmembers()}

    def test_version_matches_programs(self):
        v = mr.version()
        self.assertEqual(v, (REPO / "VERSION").read_text().strip())
        self.assertEqual(v, inst.VERSION)

    def test_version_mismatch_is_caught(self):
        repo = Path(self.tmp.name) / "repo"
        (repo / "bin").mkdir(parents=True)
        (repo / "VERSION").write_text("0.2.0\n")
        for p in mr.VERSIONED:
            (repo / "bin" / p).write_text('VERSION = "0.1.0"\n')
        with self.assertRaises(mr.ReleaseError):
            mr.version(repo)

    def test_assets_and_checksums(self):
        v, _, out = self.build()
        self.assertEqual(sorted(f.name for f in out.iterdir()),
                         ["240mp-splash-screen.tar.gz", "SHA256SUMS", "install.sh"])
        self.assertTrue(os.access(out / "install.sh", os.X_OK))
        for line in (out / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split()
            self.assertEqual(hashlib.sha256((out / name).read_bytes()).hexdigest(), digest)

    def test_tarball_contents(self):
        v, _, _ = self.build()
        m = self.members()
        top = f"240mp-splash-screen-{v}"
        for rel in ["install.sh", "VERSION", "LICENSE", "bin/240mp-splash-install",
                    "hooks/240mp-splash-hook.sh", "systemd/240mp-splash-sync.path.in",
                    "systemd/240mp-splash-promote.service", "dist/splash/SHA256SUMS",
                    "dist/splash-hdmi/SHA256SUMS",
                    *(f"dist/splash/{n}" for n in self.names),
                    *(f"dist/splash-hdmi/{n}" for n in self.names)]:
            self.assertIn(f"{top}/{rel}", m)
        for name, info in m.items():
            self.assertTrue(name == top or name.startswith(top + "/"), name)
            self.assertEqual((info.uid, info.gid, info.mtime), (0, 0, 1700000000))
            for bad in ("/tests/", "/tools/", "/docs/", "/hwtest/", "/scratch/", "__pycache__"):
                self.assertNotIn(bad, name)
        self.assertEqual(m[f"{top}/bin/240mp-splash-sync"].mode, 0o755)
        self.assertEqual(m[f"{top}/themes/themes.json"].mode, 0o644)

    def test_reproducible(self):
        self.build()
        first = (self.out / mr.TARBALL).read_bytes()
        self.build(Path(self.tmp.name) / "again")
        self.assertEqual(first, (Path(self.tmp.name) / "again" / mr.TARBALL).read_bytes())

    def test_unpacked_release_passes_installer_source_check(self):
        self.build()
        dest = Path(self.tmp.name) / "unpacked"
        with tarfile.open(self.out / mr.TARBALL) as tar:
            tar.extractall(dest, filter="data") if hasattr(tarfile, "data_filter") \
                else tar.extractall(dest)
        src = next(dest.iterdir())
        self.assertEqual(inst.Source(src).check(), self.names)

    def test_image_problems(self):
        cases = {
            "missing": lambda: (self.images / self.names[0]).unlink(),
            "changed": lambda: (self.images / self.names[0]).write_bytes(TGA + b"other"),
            "no sums": lambda: (self.images / "SHA256SUMS").unlink(),
            "not tga": lambda: (self.images / self.names[0]).write_bytes(b"PNG..."),
            "hdmi missing": lambda: (self.dist / "splash-hdmi" / self.names[0]).unlink(),
        }
        for name, break_it in cases.items():
            with self.subTest(name):
                for sub in mr.IMAGE_SETS:
                    fake_images(self.dist / sub, self.names)
                break_it()
                with self.assertRaises(mr.ReleaseError):
                    self.build()


@unittest.skipUnless(HAVE_SHELL, "needs bash, curl, sha256sum and tar")
class InstallScript(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.release = d / "release"
        for sub in mr.IMAGE_SETS:
            fake_images(d / "dist" / sub, mr.image_names())
        mr.make_release(dist=d / "dist", out=self.release, allow_dirty=True)
        self.script = d / "elsewhere" / "install.sh"      # not next to a repo: download mode
        self.script.parent.mkdir()
        shutil.copy(self.release / "install.sh", self.script)

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, script, url, *args):
        env = dict(os.environ, SPLASH_RELEASE_URL=url, SPLASH_INSTALL_PRINT="1")
        return subprocess.run(["bash", str(script), *args], capture_output=True, text=True,
                              env=env)

    def test_download_verify_and_run(self):
        res = self.run_script(self.script, self.release.as_uri(), "--yes")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Verified 240mp-splash-screen.tar.gz", res.stdout)
        self.assertIn(f"Version {mr.version()}", res.stdout)
        self.assertRegex(res.stdout, r"would run: python3 -I \S+/src/bin/240mp-splash-install "
                                     r"--source \S+/src --yes")

    def test_corrupt_download_is_refused(self):
        with open(self.release / mr.TARBALL, "ab") as f:
            f.write(b"x")
        res = self.run_script(self.script, self.release.as_uri())
        self.assertEqual(res.returncode, 1)
        self.assertIn("doesn't match SHA256SUMS", res.stderr)
        self.assertNotIn("would run", res.stdout)

    def test_missing_release_is_refused(self):
        res = self.run_script(self.script, (Path(self.tmp.name) / "nowhere").as_uri())
        self.assertEqual(res.returncode, 1)
        self.assertIn("couldn't download", res.stderr)

    def test_published_script_fetches_its_own_release(self):
        published = (self.release / "install.sh").read_text()
        self.assertIn(f'RELEASE_TAG="v{mr.version()}"', published)
        self.assertIn('RELEASE_TAG=""', (REPO / "install.sh").read_text())
        # Without settings it downloads from its own tag. A fake curl fails
        # at once, so nothing goes to the network.
        fake = Path(self.tmp.name) / "fakebin"
        fake.mkdir()
        (fake / "curl").write_text("#!/bin/sh\nexit 22\n")
        (fake / "curl").chmod(0o755)
        env = {k: v for k, v in os.environ.items()
               if k not in ("SPLASH_RELEASE_URL", "SPLASH_VERSION")}
        env.update(PATH=f"{fake}:{os.environ['PATH']}", SPLASH_INSTALL_PRINT="1")
        res = subprocess.run(["bash", str(self.script)], capture_output=True, text=True, env=env)
        self.assertEqual(res.returncode, 1)
        self.assertIn("Downloading 240mp-splash-screen from https://github.com/TheDotEater/"
                      f"240mp-splash-screen/releases/download/v{mr.version()}", res.stdout)
        # SPLASH_VERSION still wins.
        env["SPLASH_VERSION"] = "v9.9.9"
        res = subprocess.run(["bash", str(self.script)], capture_output=True, text=True, env=env)
        self.assertIn("releases/download/v9.9.9", res.stdout)

    def test_tarball_keeps_the_repository_install_sh(self):
        with tarfile.open(self.release / mr.TARBALL) as t:
            name = next(n for n in t.getnames() if n.endswith("/install.sh"))
            self.assertEqual(t.extractfile(name).read(), (REPO / "install.sh").read_bytes())

    def test_build_refuses_install_sh_without_the_tag_line(self):
        bad = Path(self.tmp.name) / "install.sh"
        bad.write_text("#!/bin/sh\n")
        with self.assertRaises(mr.ReleaseError):
            mr.stamp_install(bad, "1.0.0")

    def test_repo_copy_installs_from_itself(self):
        res = self.run_script(REPO / "install.sh", "file:///unused", "--status")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(f"--source {REPO} --status", res.stdout)
        self.assertNotIn("Downloading", res.stdout)


if __name__ == "__main__":
    unittest.main()
