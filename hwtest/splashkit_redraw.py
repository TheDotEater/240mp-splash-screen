#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""splashkit-redraw: put the splash back after the DRM driver takes over.

The kernel draws the fullscreen logo on the firmware framebuffer
("simple-framebuffer"). When vc4 loads, it replaces that framebuffer with
vc4drmfb and the logo is lost (U14 in docs/PLAN.md). This program:

1. reads the image named by fullscreen_logo_name= on the kernel cmdline,
2. converts it to framebuffer pixels in advance,
3. waits until fb0 becomes a DRM framebuffer,
4. writes the image, then writes it again a few times in case the console
   layer cleared the screen just after the handover.

It logs uptime stamps to stdout (the journal) so the gap can be measured.
Run by splashkit-redraw.service only when the cmdline has splashkit.redraw=1.
"""
import argparse
import struct
import sys
import time
from pathlib import Path


def log(msg):
    try:
        up = float(Path("/proc/uptime").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        up = -1.0
    print(f"splashkit-redraw [uptime {up:.2f}] {msg}", flush=True)


def read_tga(path):
    """Return (width, height, top-down BGR bytes) for an uncompressed 24/32-bit TGA."""
    data = Path(path).read_bytes()
    idlen, cmap, kind = data[0], data[1], data[2]
    width, height, bpp, desc = struct.unpack("<HHBB", data[12:18])
    if cmap != 0 or kind != 2 or bpp not in (24, 32):
        raise ValueError(f"unsupported TGA (colour map {cmap}, type {kind}, {bpp} bpp)")
    px = 3 if bpp == 24 else 4
    start = 18 + idlen
    rowlen = width * px
    rows = [data[start + y * rowlen:start + (y + 1) * rowlen] for y in range(height)]
    if not desc & 0x20:                          # bottom-up storage
        rows.reverse()
    if px == 4:                                  # drop alpha
        rows = [bytes(b for i, b in enumerate(r) if i % 4 != 3) for r in rows]
    return width, height, b"".join(rows)


def to_fb(width, height, bgr, fb_w, fb_h, stride, bpp):
    """Centre the image on an fb_w x fb_h framebuffer, filling with its corner colour."""
    if bpp == 32:
        def convert(row):
            n = len(row) // 3
            out = bytearray(n * 4)
            out[0::4], out[1::4], out[2::4] = row[0::3], row[1::3], row[2::3]
            out[3::4] = b"\xff" * n
            return bytes(out)
    elif bpp == 16:
        # RGB565. Splash images have few colours and many identical rows, so
        # cache both; this is the slow path on a Pi 3B+ (1.3 s uncached).
        pixels, rows = {}, {}

        def pixel(px):
            b, g, r = px
            return struct.pack("<H", ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3))

        def convert(row):
            done = rows.get(row)
            if done is None:
                parts = []
                for i in range(0, len(row), 3):
                    px = row[i:i + 3]
                    v = pixels.get(px)
                    if v is None:
                        v = pixels[px] = pixel(px)
                    parts.append(v)
                done = rows[row] = b"".join(parts)
            return done
    else:
        raise ValueError(f"unsupported framebuffer depth {bpp}")

    bytes_pp = bpp // 8
    fill = convert(bgr[0:3])
    blank_row = (fill * fb_w).ljust(stride, b"\0")
    # Crop if the image is larger than the screen, otherwise centre it.
    cw, ch = min(width, fb_w), min(height, fb_h)
    sx, sy = (width - cw) // 2, (height - ch) // 2
    dx, dy = (fb_w - cw) // 2, (fb_h - ch) // 2
    left = fill * dx
    right = fill * (fb_w - dx - cw)
    out = bytearray()
    for y in range(fb_h):
        iy = y - dy
        if 0 <= iy < ch:
            src = bgr[((sy + iy) * width + sx) * 3:((sy + iy) * width + sx + cw) * 3]
            row = left + convert(src) + right
            out += row.ljust(stride, b"\0")
        else:
            out += blank_row
    assert len(out) == stride * fb_h and fb_w * bytes_pp <= stride
    return bytes(out)


def fb_info(sysfs):
    w, h = (int(v) for v in (sysfs / "virtual_size").read_text().strip().split(","))
    bpp = int((sysfs / "bits_per_pixel").read_text().strip())
    stride = int((sysfs / "stride").read_text().strip())
    return w, h, bpp, stride


def image_from_cmdline(cmdline_text):
    for token in cmdline_text.split():
        if token.startswith("fullscreen_logo_name="):
            return token.split("=", 1)[1]
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Redraw the boot splash after the DRM handover.")
    ap.add_argument("--cmdline", default="/proc/cmdline", type=Path)
    ap.add_argument("--firmware", default="/lib/firmware", type=Path)
    ap.add_argument("--sysfs", default="/sys/class/graphics/fb0", type=Path)
    ap.add_argument("--fb", default="/dev/fb0", type=Path)
    ap.add_argument("--timeout", default=90.0, type=float, help="seconds to wait for the handover")
    ap.add_argument("--repeat", default="0.05,0.15,0.3,0.5,1,2,4",
                    help="extra redraws, in seconds after the first one")
    ap.add_argument("--poll", default=0.02, type=float)
    ap.add_argument("--snapshots", default="/run/splashkit-redraw", type=Path,
                    help="save read-backs of the framebuffer here (empty string: don't)")
    ap.add_argument("--late-snapshot", default=8.0, type=float,
                    help="seconds after the first redraw for a last read-back, without drawing")
    args = ap.parse_args(argv)

    name = image_from_cmdline(args.cmdline.read_text())
    if not name:
        log("no fullscreen_logo_name= on the cmdline; nothing to do")
        return 0
    width, height, bgr = read_tga(args.firmware / name)
    log(f"loaded {name} ({width}x{height}); waiting for a DRM framebuffer")

    # Convert now, using the current (firmware) framebuffer's format, so the
    # redraw itself is just a write. If the DRM framebuffer turns out to have
    # a different format we convert again after the handover.
    # On the Pi 3B+ the firmware framebuffer is 32 bpp but vc4drmfb is 16 bpp,
    # so prepare both depths at the current size.
    prepared = {}
    try:
        fb_w, fb_h, _, _ = fb_info(args.sysfs)
        for bpp in (16, 32):
            key = (fb_w, fb_h, bpp, fb_w * bpp // 8)
            prepared[key] = to_fb(width, height, bgr, fb_w, fb_h, key[3], bpp)
            log(f"prepared frame for {fb_w}x{fb_h} {bpp}bpp")
    except (OSError, ValueError) as e:
        log(f"could not prepare in advance ({e}); will convert after the handover")

    deadline = time.monotonic() + args.timeout
    fb_name = None
    while time.monotonic() < deadline:
        try:
            fb_name = (args.sysfs / "name").read_text().strip()
        except OSError:
            fb_name = None
        if fb_name and "drm" in fb_name:
            break
        time.sleep(args.poll)
    else:
        log(f"timed out after {args.timeout:.0f}s; fb0 is {fb_name!r}. Not drawing.")
        return 1
    log(f"handover seen: fb0 is now {fb_name}")

    fb_w, fb_h, bpp, stride = key = fb_info(args.sysfs)
    if key not in prepared:
        log("framebuffer format changed at the handover; converting now")
        prepared[key] = to_fb(width, height, bgr, fb_w, fb_h, stride, bpp)
    frame = prepared[key]

    def draw(label):
        with open(args.fb, "r+b", buffering=0) as f:
            f.write(frame)
        log(f"{label} drawn on {fb_w}x{fb_h} {bpp}bpp (stride {stride})")

    def snapshot(label):
        """Read the framebuffer back, so we can see what was really in it."""
        if not str(args.snapshots) or str(args.snapshots) == ".":
            return
        try:
            with open(args.fb, "rb") as f:
                data = f.read(len(frame))
            args.snapshots.mkdir(parents=True, exist_ok=True)
            (args.snapshots / f"fb0-{label}.raw").write_bytes(data)
            log(f"snapshot {label}: {'same as' if data == frame else 'DIFFERENT from'} the splash frame")
        except OSError as e:
            log(f"snapshot {label} failed: {e}")

    if str(args.snapshots) and str(args.snapshots) != ".":
        try:
            args.snapshots.mkdir(parents=True, exist_ok=True)
            (args.snapshots / "format.txt").write_text(f"{fb_w} {fb_h} {bpp} {stride}\n")
        except OSError as e:
            log(f"can't write snapshots: {e}")
    snapshot("1-after-handover")
    draw("first redraw")
    start = time.monotonic()
    snapshot("2-after-first-redraw")
    for t in (float(x) for x in args.repeat.split(",") if x.strip()):
        time.sleep(max(0.0, start + t - time.monotonic()))
        draw(f"redraw at +{t}s")
    snapshot("3-after-last-redraw")
    if args.late_snapshot > 0:
        time.sleep(max(0.0, start + args.late_snapshot - time.monotonic()))
        snapshot(f"4-late-plus-{args.late_snapshot:g}s")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # never fail loudly at boot; just log
        log(f"error: {e}")
        sys.exit(1)
