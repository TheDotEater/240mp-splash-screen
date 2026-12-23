#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the splash images (one TGA per 240-MP theme, plus the fallback).

Run on a development machine, not on the Pi:

    python3 tools/build_assets.py            # writes dist/splash/ and dist/preview/

Inputs:
- themes/themes.json   palettes, output file names, the fallback's text
- assets/logo.svg      240-MP's logo: straight-line <path>s on a whole-number viewBox
- assets/fonts/        VCR OSD Mono (Unifont for lines with non-ASCII characters)

The logo is rasterised here, exactly, one viewBox unit per grid cell. If any
edge sits on a half unit (240-MP's logo does), it uses two cells per unit
instead, so the shape stays centred; the logo's size on screen is the same.
ImageMagick's SVG renderer shifts edges that aren't on whole units, so it isn't
used for the logo. ImageMagick (`magick` or `convert`) is only used to render
text with the TrueType fonts and to write the preview PNGs.

Output format (proven on a Pi 3B+, see docs/HARDWARE-RESULTS.md):
24-bit uncompressed TGA, rows top to bottom with the top-left origin flag,
<= 224 colours.

CRT pixels aren't square: 720x480 shown at 4:3 makes each pixel 8/9 as wide as
it is tall. The logo cells and the text are widened by 9/8 so they look right
on the screen.
"""
import argparse
import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT_PRIMARY = ROOT / "assets/fonts/VCR_OSD_MONO_1.001.ttf"
FONT_FALLBACK = ROOT / "assets/fonts/unifont.otf"
MAX_COLOURS = 224


class BuildError(Exception):
    pass


# ---------------------------------------------------------------------------
# Logo: parse a straight-line SVG path and rasterise it on its viewBox grid
# ---------------------------------------------------------------------------

def _num(tok):
    return float(tok)


def parse_path(d):
    """Return a list of closed polygons [(x, y), ...] from M/L/H/V/Z commands."""
    tokens = re.findall(r"[A-Za-z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", d)
    polys, cur, x, y, cmd, i = [], [], 0.0, 0.0, None, 0
    start = (0.0, 0.0)
    while i < len(tokens):
        t = tokens[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur:
                    polys.append(cur)
                cur = []
                x, y = start
                continue
            if cmd not in "MmLlHhVv":
                raise BuildError(f"logo path uses '{cmd}'; only straight lines (M L H V Z) are supported")
            continue
        if cmd is None:
            raise BuildError("logo path data must start with a command")
        rel = cmd.islower()
        c = cmd.upper()
        if c in "ML":
            nx, ny = _num(tokens[i]), _num(tokens[i + 1])
            i += 2
            x, y = (x + nx, y + ny) if rel else (nx, ny)
            if c == "M":
                if cur:
                    polys.append(cur)
                cur = [(x, y)]
                start = (x, y)
                cmd = "l" if rel else "L"   # further pairs after M are lines
            else:
                cur.append((x, y))
        elif c == "H":
            v = _num(tokens[i])
            i += 1
            x = x + v if rel else v
            cur.append((x, y))
        elif c == "V":
            v = _num(tokens[i])
            i += 1
            y = y + v if rel else v
            cur.append((x, y))
    if cur:
        polys.append(cur)
    return [p for p in polys if len(p) >= 3]


def _fill_rule(el, root):
    for node in (el, root):
        rule = node.get("fill-rule")
        style = node.get("style", "")
        m = re.search(r"fill-rule\s*:\s*(evenodd|nonzero)", style)
        if m:
            return m.group(1)
        if rule in ("evenodd", "nonzero"):
            return rule
    return "nonzero"


def _half_units(shapes):
    """True if any vertex sits on a half unit (x.5): such a logo is sampled on a
    grid twice as fine, so its edges land between cells instead of on centres."""
    return any(abs(v - int(v) - 0.5) < 1e-6
               for polys, _ in shapes for poly in polys for pt in poly for v in pt)


def load_logo(path):
    """Return (grid_w, grid_h, rows, sub): rows[y][x] is True for filled cells,
    and each viewBox unit is SUB x SUB cells (1, or 2 for half-unit logos)."""
    root = ET.parse(path).getroot()
    vb = root.get("viewBox")
    if not vb:
        raise BuildError(f"{path}: missing viewBox")
    min_x, min_y, vb_w, vb_h = (float(v) for v in vb.replace(",", " ").split())
    if vb_w != int(vb_w) or vb_h != int(vb_h):
        raise BuildError(f"{path}: viewBox size must be whole numbers (one unit = one logo pixel)")
    paths = [el for el in root.iter() if el.tag.split("}")[-1] == "path"]
    if not paths:
        raise BuildError(f"{path}: no <path> element")
    shapes = [(parse_path(el.get("d", "")), _fill_rule(el, root)) for el in paths]
    sub = 2 if _half_units(shapes) else 1
    gw, gh = int(vb_w) * sub, int(vb_h) * sub
    rows = []
    for gy in range(gh):
        cy = min_y + (gy + 0.5) / sub
        row = []
        for gx in range(gw):
            cx = min_x + (gx + 0.5) / sub
            row.append(any(_inside(cx, cy, polys, rule) for polys, rule in shapes))
        rows.append(row)
    return gw, gh, rows, sub


def _inside(x, y, polys, rule):
    winding, crossings = 0, 0
    for poly in polys:
        for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
            if (y1 > y) != (y2 > y):
                xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < xi:
                    crossings += 1
                    winding += 1 if y2 > y1 else -1
    return crossings % 2 == 1 if rule == "evenodd" else winding != 0


# ---------------------------------------------------------------------------
# Text: render with ImageMagick to a 1-bit mask
# ---------------------------------------------------------------------------

def imagemagick():
    for name in ("magick", "convert"):
        exe = shutil.which(name)
        if exe:
            return [exe]
    raise BuildError("ImageMagick not found (install it: sudo apt install imagemagick)")


def _label_text(text):
    # label: treats a leading '@' as a file name and expands '%' escapes.
    text = text.replace("\\", "\\\\").replace("%", "%%")
    return "\\" + text if text.startswith("@") else text


def read_pgm(data):
    m = re.match(rb"P5\s+(\d+)\s+(\d+)\s+(\d+)\s", data)
    if not m:
        raise BuildError("ImageMagick did not return a PGM image")
    w, h, maxval = (int(v) for v in m.groups())
    if maxval > 255:
        raise BuildError("unexpected 16-bit PGM")
    px = data[m.end():m.end() + w * h]
    return w, h, [[px[y * w + x] >= 128 for x in range(w)] for y in range(h)]


def render_text(text, pointsize, im=None):
    font = FONT_PRIMARY if text.isascii() else FONT_FALLBACK
    cmd = (im or imagemagick()) + [
        "-background", "black", "-fill", "white", "-font", str(font),
        "-pointsize", str(pointsize), "+antialias", "label:" + _label_text(text),
        "-depth", "8", "pgm:-"]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        raise BuildError(f"ImageMagick failed rendering {text!r}: {res.stderr.decode(errors='replace')}")
    return read_pgm(res.stdout)


def stretch(mask, factor):
    """Nearest-neighbour horizontal stretch of a mask by FACTOR (a Fraction)."""
    w = len(mask[0]) if mask else 0
    nw = round(w * factor)
    cols = [min(w - 1, int((j + Fraction(1, 2)) / factor)) for j in range(nw)]
    return [[row[c] for c in cols] for row in mask]


# ---------------------------------------------------------------------------
# Canvas and TGA output
# ---------------------------------------------------------------------------

def hex_rgb(value):
    v = value.lstrip("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", v):
        raise BuildError(f"bad colour {value!r}")
    return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))


class Canvas:
    def __init__(self, w, h, colour):
        self.w, self.h = w, h
        self.rows = [[colour] * w for _ in range(h)]

    def mask(self, x0, y0, mask, colour):
        for y, row in enumerate(mask):
            if 0 <= y0 + y < self.h:
                line = self.rows[y0 + y]
                for x, on in enumerate(row):
                    if on and 0 <= x0 + x < self.w:
                        line[x0 + x] = colour

    def colours(self):
        return {c for row in self.rows for c in row}


def tga_bytes(canvas):
    header = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, canvas.w, canvas.h, 24, 0x20)
    body = bytearray()
    for row in canvas.rows:
        for r, g, b in row:
            body += bytes((b, g, r))
    return header + bytes(body)


def spans(n, size):
    """Split n cells of SIZE pixels (may be fractional) into whole-pixel widths
    whose total is n * SIZE rounded, spreading the remainder evenly."""
    edges = [int(i * size + 0.5) for i in range(n + 1)]
    return [b - a for a, b in zip(edges, edges[1:])]


def scale_logo(rows, cell_w, cell_h):
    """Blow the logo up to CELL_W x CELL_H screen pixels per cell. Sizes may be
    fractional (aspect correction, half-unit grids); each cell then gets the
    nearest whole number of pixels, so the total size stays exact."""
    widths, heights = spans(len(rows[0]), cell_w), spans(len(rows), cell_h)
    out = []
    for row, h in zip(rows, heights):
        line = [on for on, w in zip(row, widths) for _ in range(w)]
        out.extend([line] * h)
    return out


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

class Layout:
    def __init__(self, width, height, pixel_aspect, logo_cell, safe_margin=0.10):
        self.w, self.h = width, height
        self.pa = pixel_aspect                       # pixel width / height
        self.widen = 1 / pixel_aspect                # draw this much wider
        self.cell_h = logo_cell
        self.cell_w = max(1, round(logo_cell * self.widen))
        self.safe_x = round(width * safe_margin)
        self.safe_y = round(height * safe_margin)
        self.safe_w = width - 2 * self.safe_x
        self.safe_h = height - 2 * self.safe_y

    def logo_mask(self, rows, cell_h=None, sub=1):
        """CELL_H is screen pixels per viewBox unit, vertically; a half-unit
        logo (SUB 2) has two cells per unit. Widths are corrected by the pixel
        aspect exactly (e.g. 6 * 9/8 = 6.75 px per unit)."""
        ch = (cell_h or self.cell_h) / sub
        return scale_logo(rows, ch * float(self.widen), ch)


FOOTER_MARGIN = 0.1041667   # 240-MP's footer sits 50 px above the bottom of 480


def text_mask(layout, spec, im=None, max_width=None):
    """Render one text spec ({"text", "size", ...}), shrinking it until it fits."""
    size = spec.get("size", 20)
    max_width = max_width or layout.safe_w
    while True:
        _, _, mask = render_text(spec["text"], size, im)
        mask = stretch(mask, layout.widen)
        if len(mask[0]) <= max_width:
            return mask
        size -= 2
        if size < 12:
            raise BuildError(f"text too long for the screen: {spec['text']!r}")


def render_screen(layout, logo_rows, palette, screen, lines=(), im=None, logo_sub=1):
    """Kiosk layout: logo, title and any extra lines centred; optional footer.

    SCREEN is themes.json's "screen" object (merged with the fallback's
    overrides): {"logo_cell", "title": spec|null, "footer": spec|null}.
    Each spec has "text", "size" (pixels at 480 lines), "role" (a palette
    colour) and optionally "space_before" (pixels).
    """
    c = Canvas(layout.w, layout.h, hex_rgb(palette["surface"]))

    footer_top = layout.h - layout.safe_y
    footer = screen.get("footer")
    if footer and footer.get("text"):
        fm = text_mask(layout, footer, im)
        fy = layout.h - round(layout.h * FOOTER_MARGIN) - len(fm)
        c.mask((layout.w - len(fm[0])) // 2, fy, fm, hex_rgb(palette[footer.get("role", "tertiary")]))
        footer_top = fy

    blocks = []
    logo = layout.logo_mask(logo_rows, screen.get("logo_cell", layout.cell_h), logo_sub)
    blocks.append((logo, hex_rgb(palette["accent"]), 0))
    title = screen.get("title")
    specs = ([title] if title and title.get("text") else []) + list(lines)
    for spec in specs:
        blocks.append((text_mask(layout, spec, im), hex_rgb(palette[spec.get("role", "primary")]),
                       spec.get("space_before", 8)))

    widest = max(len(m[0]) for m, _, _ in blocks)
    total = sum(len(m) + gap for m, _, gap in blocks)
    top, bottom = layout.safe_y, footer_top - layout.h // 40
    if widest > layout.safe_w or total > bottom - top:
        raise BuildError(f"content is {widest}x{total}px; the space available is "
                         f"{layout.safe_w}x{bottom - top}px. Lower logo_cell or the text sizes.")
    # Centre on the screen, but never run into the footer.
    y = min((layout.h - total) // 2, bottom - total)
    for mask, colour, gap in blocks:
        y += gap
        c.mask((layout.w - len(mask[0])) // 2, y, mask, colour)
        y += len(mask)
    return c


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def sha256(data):
    return hashlib.sha256(data).hexdigest()


def parse_aspect(text):
    m = re.fullmatch(r"(\d+):(\d+)", text)
    if not m or int(m.group(2)) == 0:
        raise argparse.ArgumentTypeError("use W:H, e.g. 8:9")
    return Fraction(int(m.group(1)), int(m.group(2)))


def scale_spec(spec, factor):
    """A copy of a text spec with its size and space_before multiplied by FACTOR."""
    if not spec:
        return spec
    out = dict(spec)
    for key in ("size", "space_before"):
        if key in out:
            out[key] = round(out[key] * factor)
    return out


def scale_screen(screen, factor):
    """A copy of a "screen" object with the logo cell and text specs scaled."""
    out = dict(screen)
    if "logo_cell" in out:
        out["logo_cell"] = out["logo_cell"] * factor
    for key in ("title", "footer"):
        if key in out:
            out[key] = scale_spec(out[key], factor)
    return out


# Image sets, one per video output. themes.json sizes are for 480 lines; HDMI
# scales them by 2.25 to keep the CRT proportions at 1080 lines.
OUTPUTS = {
    "composite": {"width": 720, "height": 480, "pixel_aspect": Fraction(8, 9), "scale": 1.0,
                  "suffix": ""},
    "hdmi": {"width": 1920, "height": 1080, "pixel_aspect": Fraction(1, 1), "scale": 2.25,
             "suffix": "-hdmi"},
}


def build(args):
    themes = json.loads(Path(args.themes).read_text())
    gw, gh, logo_rows, logo_sub = load_logo(args.logo)
    layout = Layout(args.width, args.height, args.pixel_aspect,
                    args.logo_cell or themes.get("screen", {}).get("logo_cell", 6))
    by_slug = {t["slug"]: t for t in themes["themes"]}
    im = imagemagick()

    scale = args.scale
    screen = dict(themes.get("screen", {}))
    screen.setdefault("logo_cell", layout.cell_h)
    if args.logo_cell:
        screen["logo_cell"] = args.logo_cell
    screen = scale_screen(screen, scale)
    jobs = []
    for t in themes["themes"]:
        jobs.append((t["slug"], t["file"], t["name"], t["palette"], screen, []))
    fb = themes["default"]
    src = fb.get("palette_from")
    if src not in by_slug:
        raise BuildError(f"default.palette_from must name a theme slug, got {src!r}")
    fb_screen = {**screen, **scale_screen(fb.get("screen", {}), scale)}
    fb_lines = [scale_spec(l, scale) for l in fb.get("lines", [])]
    jobs.append((fb["slug"], fb["file"], "(fallback)", by_slug[src]["palette"], fb_screen, fb_lines))
    if args.only:
        jobs = [j for j in jobs if j[0] in args.only]
        if not jobs:
            raise BuildError(f"no theme matches --only {args.only}")

    out = Path(args.out)
    suffix = OUTPUTS[args.output]["suffix"]
    splash_dir, preview_dir = out / f"splash{suffix}", out / f"preview{suffix}"
    splash_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "format": {"output": args.output, "width": layout.w, "height": layout.h, "bits": 24, "origin": "top-left",
                   "pixel_aspect": f"{layout.pa.numerator}:{layout.pa.denominator}",
                   "scale": args.scale,
                   },
        "sources": {name: sha256(Path(p).read_bytes()) for name, p in
                    (("themes.json", args.themes), ("logo.svg", args.logo),
                     (FONT_PRIMARY.name, FONT_PRIMARY), (FONT_FALLBACK.name, FONT_FALLBACK))},
        "images": [],
    }
    sums = []
    for slug, fname, name, palette, scr, lines in jobs:
        canvas = render_screen(layout, logo_rows, palette, scr, lines, im, logo_sub)
        n = len(canvas.colours())
        if n > MAX_COLOURS:
            raise BuildError(f"{fname}: {n} colours, the limit is {MAX_COLOURS}")
        data = tga_bytes(canvas)
        (splash_dir / fname).write_bytes(data)
        digest = sha256(data)
        sums.append(f"{digest}  {fname}\n")
        manifest["images"].append({"slug": slug, "name": name, "file": fname,
                                   "colours": n, "bytes": len(data), "sha256": digest})
        print(f"  {fname:<34} {name:<18} {n} colours")
        if not args.no_preview:
            preview_dir.mkdir(parents=True, exist_ok=True)
            # Square-pixel preview: what the 4:3 CRT shows.
            pw = round(layout.w * layout.pa)
            subprocess.run(im + [str(splash_dir / fname), "-filter", "point", "-resize",
                                 f"{pw}x{layout.h}!", str(preview_dir / f"{slug}.png")], check=True)
    (splash_dir / "SHA256SUMS").write_text("".join(sums))
    (splash_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(jobs)} images to {splash_dir}" + ("" if args.no_preview else f", previews in {preview_dir}"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the 240-MP splash TGAs.")
    ap.add_argument("--themes", default=str(ROOT / "themes/themes.json"))
    ap.add_argument("--logo", default=str(ROOT / "assets/logo.svg"))
    ap.add_argument("--out", default=str(ROOT / "dist"))
    ap.add_argument("--output", choices=("all", *OUTPUTS), default="all",
                    help="which image set to build: composite (720x480, 8:9 pixels) into "
                         "OUT/splash, hdmi (1920x1080, square pixels, scale 2.25) into "
                         "OUT/splash-hdmi, or all (default)")
    ap.add_argument("--width", type=int, help="override the output's width")
    ap.add_argument("--height", type=int, help="override the output's height")
    ap.add_argument("--pixel-aspect", type=parse_aspect,
                    help="override the displayed pixel width:height: 8:9 for NTSC 720x480 at "
                         "4:3, 16:15 for PAL 720x576 at 4:3, 1:1 for square pixels (HDMI)")
    ap.add_argument("--logo-cell", type=int,
                    help="screen pixels per logo pixel, vertically; overrides themes.json screen.logo_cell")
    ap.add_argument("--scale", type=float,
                    help="override the output's scale: multiply the logo cell, text sizes and spacing (themes.json sizes are "
                         "for 480 lines; e.g. 2.25 keeps the CRT proportions at 1080 lines)")
    ap.add_argument("--only", nargs="+", metavar="SLUG", help="build only these slugs")
    ap.add_argument("--no-preview", action="store_true")
    args = ap.parse_args(argv)
    overrides = ("width", "height", "pixel_aspect", "scale")
    if args.output == "all" and any(getattr(args, k) is not None for k in overrides):
        ap.error("--width, --height, --pixel-aspect and --scale need --output composite or hdmi")
    try:
        for name in (OUTPUTS if args.output == "all" else [args.output]):
            one = argparse.Namespace(**vars(args))
            one.output = name
            for k in overrides:
                if getattr(one, k) is None:
                    setattr(one, k, OUTPUTS[name][k])
            if build(one):
                return 1
        return 0
    except (BuildError, OSError, ET.ParseError) as e:
        print(f"build_assets: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
