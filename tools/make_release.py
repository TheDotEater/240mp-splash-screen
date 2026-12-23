#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the release assets in dist/release/.

  python3 tools/make_release.py              build (images must be built first)
  python3 tools/make_release.py --build-images   run build_assets.py first

Writes three files, the assets of a GitHub release. Their names don't change
between versions, so .../releases/latest/download/<name> always works:

  install.sh                    the installer entry point (bash <(curl ...)),
                                with RELEASE_TAG set so it fetches this release
  240mp-splash-screen.tar.gz    what a Pi needs, in the layout the installer
                                expects (bin/, themes/, hooks/, systemd/,
                                dist/splash/ and dist/splash-hdmi/ with the
                                composite and HDMI images and their SHA256SUMS)
  SHA256SUMS                    checksums of the two above

Before building it checks that VERSION matches the programs, that the hook
matches themes.json, and that every image is built and matches its checksum.
The tarball is reproducible: entries are sorted, owned by root, with fixed
modes and the last commit's time, so the same commit gives the same bytes.
Publishing is a separate, manual step (see tools/README.md).
"""
import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
NAME = "240mp-splash-screen"
TARBALL = f"{NAME}.tar.gz"
PROGRAMS = ("240mp-splash-sync", "240mp-splash-redraw", "240mp-splash-install")
VERSIONED = ("240mp-splash-sync", "240mp-splash-install")   # have a VERSION constant
FILES = ["install.sh", "VERSION", "LICENSE", "README.md", "themes/themes.json",
         "hooks/240mp-splash-hook.sh", *(f"bin/{p}" for p in PROGRAMS)]
EXECUTABLE = {"install.sh", "hooks/240mp-splash-hook.sh", *(f"bin/{p}" for p in PROGRAMS)}
VERSION_RE = re.compile(r'^VERSION = "([^"]+)"$', re.M)


class ReleaseError(Exception):
    pass


def version(repo=REPO):
    v = (repo / "VERSION").read_text().strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", v):
        raise ReleaseError(f"VERSION isn't a version number: {v!r}")
    for p in VERSIONED:
        m = VERSION_RE.search((repo / "bin" / p).read_text())
        if not m or m.group(1) != v:
            raise ReleaseError(f"bin/{p} says VERSION {m.group(1) if m else '?'}, "
                               f"but the VERSION file says {v}")
    return v


# The image sets in the release, one per video output (see build_assets.py).
IMAGE_SETS = ("splash", "splash-hdmi")


def image_names(repo=REPO):
    themes = json.loads((repo / "themes/themes.json").read_text())
    return list(dict.fromkeys([t["file"] for t in themes["themes"]]
                              + [themes["default"]["file"]]))


def check_images(images, names):
    """Every image present, a TGA, and listed in a matching SHA256SUMS."""
    sums_file = images / "SHA256SUMS"
    if not sums_file.is_file():
        raise ReleaseError(f"{sums_file} is missing; build the images: "
                           "python3 tools/build_assets.py")
    sums = {}
    for line in sums_file.read_text().splitlines():
        if line.strip():
            digest, name = line.split(None, 1)
            sums[name.lstrip("*").strip()] = digest
    for n in names:
        f = images / n
        if not f.is_file():
            raise ReleaseError(f"{f} is missing; build the images: python3 tools/build_assets.py")
        data = f.read_bytes()
        if len(data) < 18 or data[2] != 2 or data[16] not in (24, 32):
            raise ReleaseError(f"{n} is not an uncompressed 24/32-bit TGA")
        if sums.get(n) != hashlib.sha256(data).hexdigest():
            raise ReleaseError(f"{n} doesn't match {sums_file}; rebuild the images")
    return "".join(f"{sums[n]}  {n}\n" for n in names)


def check_hook(repo=REPO):
    res = subprocess.run([sys.executable, str(repo / "tools/gen-hook.py"), "--check"],
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise ReleaseError("hooks/240mp-splash-hook.sh doesn't match themes.json; run "
                           "python3 tools/gen-hook.py")


def source_date(repo=REPO):
    """Timestamp for the tarball: SOURCE_DATE_EPOCH, else the last commit, else 0."""
    if os.environ.get("SOURCE_DATE_EPOCH", "").isdigit():
        return int(os.environ["SOURCE_DATE_EPOCH"])
    try:
        out = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%ct"],
                             capture_output=True, text=True, check=True).stdout.strip()
        return int(out)
    except (OSError, subprocess.CalledProcessError, ValueError):
        return 0


def commit(repo=REPO):
    try:
        out = subprocess.run(["git", "-C", str(repo), "describe", "--always", "--dirty"],
                             capture_output=True, text=True, check=True).stdout.strip()
        return out or "unknown"
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def entries(repo, dist, names, image_sums):
    """(path in the release, bytes, mode) for everything in the tarball.
    IMAGE_SUMS maps each image set (e.g. "splash-hdmi") to its SHA256SUMS text."""
    out = []
    for rel in FILES:
        out.append((rel, (repo / rel).read_bytes(), 0o755 if rel in EXECUTABLE else 0o644))
    for unit in sorted((repo / "systemd").iterdir()):
        if unit.suffix in (".service", ".timer", ".in"):
            out.append((f"systemd/{unit.name}", unit.read_bytes(), 0o644))
    for d in IMAGE_SETS:
        for n in names:
            out.append((f"dist/{d}/{n}", (dist / d / n).read_bytes(), 0o644))
        out.append((f"dist/{d}/SHA256SUMS", image_sums[d].encode(), 0o644))
    return sorted(out)


RELEASE_TAG_LINE = b'RELEASE_TAG=""\n'


def stamp_install(path, v):
    """The published install.sh: the repository's, with RELEASE_TAG set to this
    release's tag (v + VERSION), so it downloads its own release. Pre-releases
    such as 1.0.0-beta.1 are skipped by GitHub's releases/latest links."""
    text = path.read_bytes()
    if text.count(RELEASE_TAG_LINE) != 1:
        raise ReleaseError('install.sh needs exactly one line RELEASE_TAG="" for the build '
                           "to fill in")
    return text.replace(RELEASE_TAG_LINE, f'RELEASE_TAG="v{v}"\n'.encode())


def build_tarball(items, top, mtime):
    """A gzipped tar of ITEMS under TOP/, byte-for-byte reproducible."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        dirs = sorted({str(Path(rel).parent) for rel, _, _ in items} - {"."})
        dirs = sorted({str(p) for d in dirs for p in [Path(d), *Path(d).parents]} - {"."})
        for d in [""] + dirs:
            info = tarfile.TarInfo(f"{top}/{d}".rstrip("/"))
            info.type, info.mode = tarfile.DIRTYPE, 0o755
            info.mtime, info.uid, info.gid, info.uname, info.gname = mtime, 0, 0, "root", "root"
            tar.addfile(info)
        for rel, data, mode in items:
            info = tarfile.TarInfo(f"{top}/{rel}")
            info.size, info.mode = len(data), mode
            info.mtime, info.uid, info.gid, info.uname, info.gname = mtime, 0, 0, "root", "root"
            tar.addfile(info, io.BytesIO(data))
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", mtime=mtime, filename="") as gz:
        gz.write(raw.getvalue())
    return out.getvalue()


def make_release(repo=REPO, dist=None, out=None, allow_dirty=False):
    dist = Path(dist) if dist else repo / "dist"
    out = Path(out) if out else repo / "dist/release"
    v = version(repo)
    check_hook(repo)
    names = image_names(repo)
    image_sums = {d: check_images(dist / d, names) for d in IMAGE_SETS}
    rev = commit(repo)
    if rev.endswith("-dirty") and not allow_dirty:
        raise ReleaseError("the working tree has uncommitted changes; commit first, "
                           "or pass --allow-dirty for a test build")
    tar = build_tarball(entries(repo, dist, names, image_sums), f"{NAME}-{v}",
                        source_date(repo))
    install = stamp_install(repo / "install.sh", v)
    out.mkdir(parents=True, exist_ok=True)
    (out / TARBALL).write_bytes(tar)
    (out / "install.sh").write_bytes(install)
    os.chmod(out / "install.sh", 0o755)
    sums = "".join(f"{hashlib.sha256(d).hexdigest()}  {n}\n"
                   for n, d in (("install.sh", install), (TARBALL, tar)))
    (out / "SHA256SUMS").write_text(sums)
    return v, rev, out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the release assets in dist/release/.")
    ap.add_argument("--build-images", action="store_true",
                    help="run tools/build_assets.py first (needs ImageMagick)")
    ap.add_argument("--dist", help="folder holding the built splash/ and splash-hdmi/ "
                                   "image sets (default: dist)")
    ap.add_argument("--out", help="output folder (default: dist/release)")
    ap.add_argument("--allow-dirty", action="store_true",
                    help="allow uncommitted changes (test builds only)")
    args = ap.parse_args(argv)
    try:
        if args.build_images:
            subprocess.run([sys.executable, str(REPO / "tools/build_assets.py"), "--no-preview"],
                           check=True)
        v, rev, out = make_release(dist=args.dist, out=args.out,
                                   allow_dirty=args.allow_dirty)
    except (ReleaseError, OSError, ValueError, KeyError, subprocess.CalledProcessError) as e:
        print(f"make_release: {e}", file=sys.stderr)
        return 1
    print(f"make_release: version {v} ({rev}) -> {out}")
    for f in ("install.sh", TARBALL, "SHA256SUMS"):
        print(f"  {f}  {(out / f).stat().st_size} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
