#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate the test TGAs for the 240mp-splash-screen hardware test kit.

Standard library only, so it runs on the Pi without ImageMagick.

Each image shows:
- a 4 px border at the very edge (is anything cropped?),
- a thin title-safe rectangle 10% in from each edge,
- a centre crosshair (is the image centred?),
- "TOP" in the top-left corner (is the image upside down?),
- a big letter (A to E) so you can tell which file the kernel loaded,
- the image size, e.g. "720X480",
- on the square-pixel images for HDMI (D and E), a box in the bottom-right
  corner that is exactly square in pixels: on screen it should look square.

Format: 24-bit uncompressed TGA, rows stored top to bottom with the
"top-left origin" flag set, and only a handful of colours (well under the
224 colour limit of rpi-splash-screen-support).
"""
import argparse
import struct
import sys
from pathlib import Path

# 5x7 bitmap glyphs, only the characters the labels need.
FONT = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00010", "00100", "01000", "11111"],
    "3": ["11110", "00001", "00001", "01110", "00001", "00001", "11110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    " ": ["00000"] * 7,
}

# Palettes copied from themes/themes.json (240-MP v2026.09.14) so this
# script also works when only hwtest/ is copied to the Pi.
PALETTES = {
    "video-1": {"surface": "#0A0094", "accent": "#AECFFF", "secondary": "#C2BFE4"},
    "amber": {"surface": "#000000", "accent": "#FFEE11", "secondary": "#B37B00"},
    "terminal": {"surface": "#000000", "accent": "#4AF626", "secondary": "#1A590E"},
}

# name -> (letter, width, height, palette)
IMAGES = {
    "splashkit-a.tga": ("A", 720, 480, "video-1"),
    "splashkit-b.tga": ("B", 720, 480, "amber"),
    "splashkit-c.tga": ("C", 360, 240, "terminal"),
    # HDMI (square pixels): a full 1080p screen, and a smaller 720p image to
    # see how the kernel places an image smaller than the screen.
    "splashkit-d.tga": ("D", 1920, 1080, "video-1"),
    "splashkit-e.tga": ("E", 1280, 720, "amber"),
}

# Images meant for square pixels; these get the square box.
SQUARE_PIXELS = {"splashkit-d.tga", "splashkit-e.tga"}


def hex_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


class Canvas:
    def __init__(self, width, height, colour):
        self.width = width
        self.height = height
        self.rows = [[colour] * width for _ in range(height)]

    def rect(self, x0, y0, x1, y1, colour):
        """Fill [x0, x1) x [y0, y1), clipped to the canvas."""
        for y in range(max(0, y0), min(self.height, y1)):
            row = self.rows[y]
            for x in range(max(0, x0), min(self.width, x1)):
                row[x] = colour

    def outline(self, x0, y0, x1, y1, thickness, colour):
        t = thickness
        self.rect(x0, y0, x1, y0 + t, colour)
        self.rect(x0, y1 - t, x1, y1, colour)
        self.rect(x0, y0, x0 + t, y1, colour)
        self.rect(x1 - t, y0, x1, y1, colour)

    def text(self, x, y, string, scale, colour):
        for ch in string:
            glyph = FONT[ch]
            for gy, line in enumerate(glyph):
                for gx, bit in enumerate(line):
                    if bit == "1":
                        self.rect(x + gx * scale, y + gy * scale,
                                  x + (gx + 1) * scale, y + (gy + 1) * scale, colour)
            x += 6 * scale


def text_width(string, scale):
    return (6 * len(string) - 1) * scale


def render(letter, width, height, palette, square=False):
    bg = hex_rgb(palette["surface"])
    fg = hex_rgb(palette["accent"])
    dim = hex_rgb(palette["secondary"])
    c = Canvas(width, height, bg)

    c.outline(0, 0, width, height, 4, fg)                      # edge border
    sx, sy = width // 10, height // 10                         # title-safe
    c.outline(sx, sy, width - sx, height - sy, 2, dim)
    cx, cy = width // 2, height // 2                           # crosshair
    arm = min(width, height) // 12
    c.rect(cx - arm, cy - 1, cx + arm, cy + 1, dim)
    c.rect(cx - 1, cy - arm, cx + 1, cy + arm, dim)

    small = max(1, height // 120)
    c.text(sx + 4 * small, sy + 4 * small, "TOP", small, fg)

    big = max(2, height // 16)                                 # 7 rows tall
    c.text(cx - text_width(letter, big) // 2, cy - 7 * big // 2 - 2 * small,
           letter, big, fg)
    label = f"{width}X{height}"
    c.text(cx - text_width(label, small * 2) // 2, cy + 7 * big // 2 + 2 * small,
           label, small * 2, fg)
    if square:                                                 # aspect check
        side = height // 5
        x1, y1 = width - sx - 4 * small, height - sy - 4 * small
        c.outline(x1 - side, y1 - side, x1, y1, max(2, small), fg)
    return c


def tga_bytes(canvas):
    header = struct.pack(
        "<BBBHHBHHHHBB",
        0,              # no image ID
        0,              # no colour map
        2,              # uncompressed true-colour
        0, 0, 0,        # colour map spec (unused)
        0, 0,           # x/y origin
        canvas.width,
        canvas.height,
        24,             # bits per pixel
        0x20,           # top-left origin, no alpha bits
    )
    lut = {}                                                   # few colours: look them up
    for row in canvas.rows:
        for colour in set(row):
            if colour not in lut:
                r, g, b = colour
                lut[colour] = bytes((b, g, r))                 # TGA is BGR
    body = b"".join(b"".join(map(lut.__getitem__, row))
                    for row in canvas.rows)                    # top to bottom
    return header + body


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("outdir", type=Path, help="directory to write the TGAs into")
    args = ap.parse_args(argv)
    args.outdir.mkdir(parents=True, exist_ok=True)
    for name, (letter, w, h, pal) in IMAGES.items():
        data = tga_bytes(render(letter, w, h, PALETTES[pal], square=name in SQUARE_PIXELS))
        (args.outdir / name).write_bytes(data)
        print(f"wrote {args.outdir / name} ({w}x{h}, {len(data)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
