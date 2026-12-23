# Tools

## `build_assets.py`: build the splash images

Runs on a development machine, not on the Pi. Needs Python 3 and ImageMagick (`sudo apt install imagemagick`). ImageMagick only renders the text and the previews.

```
python3 tools/build_assets.py
```

It builds two image sets with the same file names, one per video output (D26 in `docs/PLAN.md`):

| Set | Size | Folder | Previews |
|---|---|---|---|
| Composite | 720x480, 8:9 pixels (NTSC at 4:3) | `dist/splash/` | `dist/preview/` |
| HDMI | 1920x1080, square pixels, layout scaled by 2.25 | `dist/splash-hdmi/` | `dist/preview-hdmi/` |

Each set has `240mp-<theme>.tga` for each 240-MP theme, plus `240mp-default.tga` (the fallback), along with `manifest.json` and `SHA256SUMS`. The previews are square-pixel PNGs of how each image looks on screen (for composite, on a 4:3 CRT). The installer installs only the set for the output the Pi uses.

`dist/` is ignored by git.

### Changing the look

Everything about the layout is in `themes/themes.json`:

| Key | What it controls |
|---|---|
| `screen.logo_cell` | Logo size: screen pixels per logo unit, vertically (6 makes the 44x24 logo 297x144). 240-MP's logo has edges on half units, so it's drawn with two cells per unit at the same size |
| `screen.title` | The text under the logo ("240-MP"): `text`, `size` (pixels at 480 lines; the HDMI set multiplies sizes by 2.25), `role` (palette color), `space_before` |
| `screen.footer` | The footer line, where 240-MP shows its key hints. Set `text` to `""` to hide it |
| `default.lines` | The fallback's extra notice lines |
| `default.screen` | The fallback's overrides of `screen`, e.g. its own footer |
| `themes[].palette` | Colors, copied from 240-MP. Re-check them when 240-MP releases |

**After any edit to `themes.json` or `assets/logo.svg`, run `python3 tools/build_assets.py` again to refresh `dist/preview/` and `dist/preview-hdmi/`.** Then look at the previews. The build stops with an error if anything would run off the title-safe area or into the footer.

Useful options:
- `--output composite` or `--output hdmi`: build only one set (the default is both).
- `--only video-1 default`: build only some images.
- `--no-preview`: skip the PNGs.
- `--out DIR`: write somewhere other than `dist/`.
- `--width`, `--height`, `--pixel-aspect` and `--scale` override a set's settings; they need `--output composite` or `--output hdmi`.
- `--output composite --height 576 --pixel-aspect 16:15`: PAL instead of NTSC. **Untested:** nobody on the project can test PAL, and the first release is NTSC-only (D21). See `docs/PLAN.md` section 9a for the plan and the call for PAL testers.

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

1. Build the images (`python3 tools/build_assets.py`). Copy `dist/splash/*.tga` (or `dist/splash-hdmi/*.tga` for HDMI) and `hooks/240mp-splash-hook.sh` to the Pi. Then, in that folder:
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

## `make_release.py`: build a release

```
python3 tools/build_assets.py          # the images (needs ImageMagick)
python3 tools/make_release.py          # -> dist/release/
```

It writes the three assets of a GitHub release to `dist/release/`. Their names stay the same from version to version, so `…/releases/latest/download/<name>` always points at the newest:

| File | What it is |
|---|---|
| `install.sh` | The installer entry point, for `bash <(curl -fsSL …/install.sh)` |
| `240mp-splash-screen.tar.gz` | Everything a Pi needs, in the layout the installer expects: `bin/`, `themes/`, `hooks/`, `systemd/`, and `dist/splash/` and `dist/splash-hdmi/` with the two image sets and their `SHA256SUMS`. About 166 KB |
| `SHA256SUMS` | Checksums of the two files above |

**It refuses to build if:**
- the `VERSION` file and the programs' `VERSION` constants disagree;
- the hook doesn't match `themes.json`;
- an image is missing, isn't a TGA, or doesn't match its set's `SHA256SUMS` (`dist/splash/` or `dist/splash-hdmi/`);
- there are uncommitted changes. `--allow-dirty` overrides that, for test builds only.

**The tarball is reproducible:** entries are sorted and owned by root, with fixed modes and the last commit's time. The same commit always gives the same bytes.

### How `install.sh` downloads a release

Run from a download (`bash <(curl …)`), it isn't next to a `bin/` folder:
1. It fetches `240mp-splash-screen.tar.gz` and `SHA256SUMS` from its own release. `make_release.py` writes that release's tag into the published `install.sh` (`RELEASE_TAG="v<VERSION>"`; empty in the repository, and the tarball keeps the repository's copy). So a beta's `install.sh` installs that beta, even though GitHub's `releases/latest` links skip pre-releases.
2. It checks the tarball against `SHA256SUMS`, and stops if they don't match.
3. It unpacks the tarball to a temporary folder and runs the installer from there with `sudo`.

The checksum catches a broken or incomplete download; HTTPS protects the download itself. Run from a repository copy or an unpacked release, it installs from that folder instead.

These environment variables change where it downloads from:
- `SPLASH_VERSION=v1.0.0`: a specific release instead of the script's own. (A script without a tag, i.e. the repository's, falls back to the latest release.)
- `SPLASH_RELEASE_URL=<url>`: any curl URL, for example `file:///home/pi/release` to test a local build.
- `SPLASH_INSTALL_PRINT=1`: print the installer command instead of running it.

### Publishing a release (manual)

The repository must be public first, because release downloads from a private repository need a login. Then:
1. **Bump the version** (semver; see D24 in `docs/PLAN.md` for what counts as major, minor or patch): change `VERSION`, and `VERSION = "…"` in `bin/240mp-splash-sync` and `bin/240mp-splash-install`. A test checks that they agree. Commit.
2. **Build:** `python3 tools/build_assets.py`, then `python3 tools/make_release.py`.
3. **Tag and publish** (the tag is `v` plus `VERSION`, e.g. `v1.0.0`; the published `install.sh` expects exactly that):
   ```
   git tag v1.0.0 && git push origin v1.0.0
   gh release create v1.0.0 dist/release/install.sh \
     dist/release/240mp-splash-screen.tar.gz dist/release/SHA256SUMS \
     --title "v1.0.0" --notes "..."
   ```
   The notes must include "Requires 240-MP vYYYY.MM.DD or later" and the 240-MP version it was tested on.
4. **Check it on a Pi:** `bash <(curl -fsSL https://github.com/TheDotEater/240mp-splash-screen/releases/latest/download/install.sh)`.

**A beta** is the same with a pre-release version, e.g. `VERSION` `1.0.0-beta.1` and tag `v1.0.0-beta.1`, published with **`--prerelease`**. Without it, GitHub would treat the beta as the latest release. Install and check it with its own link (see the README):
```
bash <(curl -fsSL https://github.com/TheDotEater/240mp-splash-screen/releases/download/v1.0.0-beta.1/install.sh)
```
For each new beta, update the beta command and version in the README to the new tag. When v1.0.0 comes out, update the README's install section (see the note there).

### Testing a release build on the Pi before publishing

Build with `python3 tools/make_release.py`, copy `dist/release/` to the Pi (for example to `~/release/`), then:
```
SPLASH_RELEASE_URL=file://$HOME/release bash <(cat ~/release/install.sh)
```
This takes the same path as `bash <(curl …)`, except that it reads the local folder.

### Tests

```
python3 -m unittest discover -s tools/tests -v
```
