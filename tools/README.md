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
- `--width 720 --height 576 --pixel-aspect 16:15`: PAL instead of NTSC. **Untested:** nobody on the project can test PAL, and the first release is NTSC-only (D21). See `docs/PLAN.md` section 9a for the plan and the call for PAL testers.

### Testing the images on a Pi

Use the hardware test kit; see "Testing real splash images" in `hwtest/README.md`.

## `gen-hook.py`: generate the initramfs hook

```
python3 tools/gen-hook.py           # writes hooks/240mp-splash-hook.sh
python3 tools/gen-hook.py --check   # exit 1 if it's out of date
```

The kernel can only show a `fullscreen_logo_name=` image that's in the initramfs (D2). The hook has one `splash_image <file>` line per image in `themes/themes.json`: every theme, then the fallback. The installer copies it to `/etc/initramfs-tools/hooks/240mp-splash`.

**Re-run it after adding, removing or renaming a theme in `themes.json`.** The generated hook is committed. A test fails if it no longer matches `themes.json`.

**The hook never fails.** initramfs-tools runs it on every rebuild, including kernel updates, and a failing hook breaks `update-initramfs`. So a missing image prints `W: 240mp-splash: … is missing` and the hook carries on. `240mp-splash-sync` checks what each initramfs really holds, and falls back if an image isn't there. Image names must be flat (U3) and plain (`[A-Za-z0-9._-]`, ending `.tga`), because they go into a shell script.

### Testing the hook on the Pi (before the installer exists)

This replaces the kit's `splashkit-` copies with the real names, so `image_prefix` comes out of `splash.conf`. The kit's own hook stays installed alongside, which is harmless.

1. Build the images (`python3 tools/build_assets.py`). Copy `dist/splash/*.tga` and `hooks/240mp-splash-hook.sh` to the Pi. Then, in that folder:
   ```
   sudo install -m 644 *.tga /lib/firmware/
   sudo install -m 755 240mp-splash-hook.sh /etc/initramfs-tools/hooks/240mp-splash
   time sudo update-initramfs -u -k all
   ```
   Expect no `W: 240mp-splash` lines.
2. Check: `lsinitramfs /boot/firmware/initramfs8 | grep 240mp-` should list all 9 images (under `usr/lib/firmware/`).
3. Switch the helper to the real names, then check and sync:
   ```
   sudo sed -i '/^image_prefix/d' /etc/240mp-splash/splash.conf
   sudo /opt/240mp-splash/240mp-splash-sync --refresh-manifest   # 9 of 9
   sudo /opt/240mp-splash/240mp-splash-sync                      # splashkit-240mp-… -> 240mp-…
   ```
4. Reboot. The splash and the redraw should look as before, and `cat /proc/cmdline` should show `fullscreen_logo_name=240mp-….tga`.
5. **Missing image (optional):**
   - Run `sudo mv /lib/firmware/240mp-amber.tga /root/` and rebuild. Expect one warning and success.
   - `--refresh-manifest` should then report 8 of 9.
   - Put the file back and rebuild.

### Tests

```
python3 -m unittest discover -s tools/tests -v
```
