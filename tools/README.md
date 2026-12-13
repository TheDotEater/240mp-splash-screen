# Tools

## `build_assets.py`: build the splash images

Runs on a development machine, not on the Pi. Needs Python 3 and ImageMagick (`sudo apt install imagemagick`). ImageMagick only renders the text and the previews.

```
python3 tools/build_assets.py
```

Writes:
- `dist/splash/`: `240mp-<theme>.tga` for each 240-MP theme, plus `240mp-default.tga` (the fallback), along with `manifest.json` and `SHA256SUMS`.
- `dist/preview/<theme>.png`: square-pixel previews of how each image looks on a 4:3 CRT.

`dist/` is ignored by git.

### Changing the look

Everything about the layout is in `themes/themes.json`:

| Key | What it controls |
|---|---|
| `screen.logo_cell` | Logo size: screen pixels per logo pixel, vertically (6 makes the 44x24 logo 297x144) |
| `screen.title` | The text under the logo ("240-MP"): `text`, `size` (pixels at 480 lines), `role` (palette colour), `space_before` |
| `screen.footer` | The footer line, where 240-MP shows its key hints. Set `text` to `""` to hide it |
| `default.lines` | The fallback's extra notice lines |
| `default.screen` | The fallback's overrides of `screen`, e.g. its own footer |
| `themes[].palette` | Colours, copied from 240-MP. Re-check them when 240-MP releases |

**After any edit to `themes.json` or `assets/logo.svg`, run `python3 tools/build_assets.py` again to refresh `dist/preview/`.** Then look at the previews. The build stops with an error if anything would run off the title-safe area or into the footer.

Useful options:
- `--only video-1 default`: build only some images.
- `--no-preview`: skip the PNGs.
- `--out DIR`: write somewhere other than `dist/`.
- `--width 720 --height 576 --pixel-aspect 16:15`: PAL instead of NTSC (not yet tested on hardware).

### Testing the images on a Pi

Use the hardware test kit; see "Testing real splash images" in `hwtest/README.md`.

### Tests

```
python3 -m unittest discover -s tools/tests -v
```
