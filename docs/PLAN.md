# 240-MP Boot Splash: Planning & Handoff

> Handoff document for continuing this project in Claude Code. It captures the research, decisions, architecture, assumptions and test plan from the planning conversation. **Nothing has been built yet.** Treat everything under "Unverified" as a hypothesis to test on real hardware before relying on it.

Last updated: 2026-12-11

---

## 1. Goal

Build a custom, 240-MP-specific boot splash screen for Raspberry Pi, so the device shows a static image instead of scrolling boot text, and **the image matches the user's current 240-MP color scheme** (read from 240-MP's `config.json`).

Primary targets: **Raspberry Pi 3B+ and Raspberry Pi 4**, both with composite (CRT) and HDMI output. Later models (Pi 5+) are best effort. The 3B+ is the development/test device; the Pi 4 is the real-world validation device.

If the project never gets past Phase 1 (static, theme-aware image), that is still a success.

## 2. Constraints & principles

1. **Do not modify 240-MP.** The 240-MP maintainer wants the app self-contained and does not want features that modify the user's device. We assume **no integration support** from 240-MP and must work as an independent add-on.
2. **Read-only access to 240-MP data.** We only read `~/.local/share/240-MP/config.json` (and `custom_color_scheme.json`). We never write there and never edit 240-MP's installed files or systemd units (`240mp.service` etc.).
3. **Document where integration would help**, everywhere it would (see section 11), so a future conversation with the maintainer is easy.
4. **Graceful degradation.** Any failure should end in the default splash or normal boot text, never a blank or unbootable device.
5. **Retro/CRT first**, HDMI still supported.
6. **Dependencies:** only what 240-MP's own installer already requires (see section 4).

## 3. Decisions log

| # | Decision | Notes |
|---|---|---|
| D1 | Phase 1 = static per-theme splash via kernel `fullscreen_logo` | Same mechanism as `raspberrypi/rpi-splash-screen-support`, reimplemented with attribution; we do not depend on that package |
| D2 | Theme selection by rewriting one token (`fullscreen_logo_name=`) in `/boot/firmware/cmdline.txt` | No initramfs rebuild per theme change; all theme TGAs are baked into the initramfs once |
| D3 | Reading `config.json` happens **after boot/at runtime** via a root helper, not inside the initramfs | The root FS (where `~/.local/share/240-MP` lives) is not mounted early enough |
| D4 | Our own systemd units; **never** edit `240mp.service` | Earlier idea of `ExecStopPost` on 240-MP's unit was rejected |
| D5 | Helper written in **Python 3, standard library only** | 240-MP's `install.sh` already requires python3 (`python3 -c "import sys, json; ..."` appears in it). No jq dependency |
| D6 | Prebuilt TGAs ship in releases; ImageMagick is a build/dev-time tool only | Device needs only python3 + standard tooling |
| D7 | **Branded fallback splash** whenever the theme can't be determined or something breaks (unknown theme name, unreadable/corrupt config, helper error). Uses the **Video 1 palette** and the same kiosk layout as the theme splashes (logo, "240-MP"), plus a short notice and troubleshooting line, with the GitHub repo URL in the footer. **Revised 2026-12-12:** 240-MP branding, not "240-MP Splash Screen" | Decided 2026-12-12 (Q8). It is a notice to the user, not a silent substitute, so it must not appear on a healthy system (see Q11). Needs text rendering in the asset pipeline (section 8) |
| D8 | **Custom** and named custom color schemes show the plain **`video-1`** splash in v1 (Q11) | On-device rendering would need ImageMagick and an initramfs rebuild; deferred |
| D9 | **Installer gate:** refuse to install if 240-MP is not detected (`--force` overrides) | No dedicated "240-MP not detected" splash in v1; listed as future work |
| D10 | Install via SSH script, same pattern as 240-MP | `bash <(curl -fsSL <release-url>/install.sh)`; release assets + `SHA256SUMS` |
| D11 | Repo starts **private**; initial commit = scaffolding only; made public at first release | See section 12 |
| D12 | Phase 2 = Plymouth backend (progress bar/animation); Phase 3 = integration via 240-MP's scripts module only | See sections 9 and 10 |
| D13 | Output-profile question (NTSC/PAL/HDMI image sizes) is **deferred until test results** | One image per theme to start **Decided 2026-12-22 (D26):** one composite and one HDMI image set; PAL is still open (section 9a) |
| D14 | **GPL-3.0-or-later**, compatible with 240-MP's GPL-3.0 | Decided 2026-12-12. Source files get an `SPDX-License-Identifier: GPL-3.0-or-later` header. Bundled fonts keep their own licenses (D15). Reusing 240-MP's logo still needs the maintainer's OK (U10, D16) |
| D15 | **Fonts:** VCR OSD Mono (primary) and GNU Unifont (fallback), the same fonts 240-MP uses. Bundled with their license files in `assets/fonts/` | Decided 2026-12-12. Rendering is build-time (D6), so the repo copy is the one actually used; fonts already on the device only matter if on-device rendering is added later (D8). **VCR OSD Mono licence, decided 2026-12-15:** rely on dafont's "100% Free" label, the only stated terms (no readme in the download, no licence in the font's metadata), as 240-MP does; recorded in `assets/fonts/LICENSE-vcr-osd-mono.txt`. The release tarball holds only rendered images, not the font |
| D16 | **Stand-in logo** until the 240-MP maintainer approves reusing the real one (U10). It must match `logo.svg`'s format so swapping is a file replace: SVG, 44x24 viewBox, single solid `#ffffff` shape (recolored per theme) | Decided 2026-12-12. GPL-3.0 doesn't clearly cover the art. The user is sourcing the stand-in. **Resolved 2026-12-16:** the maintainer allowed the real logo with a credit back to 240-MP (discussion #131). `assets/logo.svg` is now 240-MP's `assets/images/logo.svg`, unmodified. Its edges are on half units, so the build samples it on an 88x48 grid at the same size |
| D17 | **Composite is the primary target; HDMI is a possible future goal** | Decided 2026-12-12. Hardware testing covers composite; the HDMI-only setup (240-MP's "Option 2" config) is deferred **Superseded 2026-12-22 by D26:** HDMI (Option 2) is supported from v1.0.0 |
| D18 | **Files on the Pi as in section 6.3:** the program and `themes.json` in `/opt/240mp-splash/`, settings in `/etc/240mp-splash/splash.conf`, state (last decision, initramfs manifest) in `/var/lib/240mp-splash/` | Decided 2026-12-13 |
| D19 | **The installer finds the 240-MP data folder once** (`User=` and any `DATA_ROOT` from `240mp.service`) and writes it to `splash.conf` as `data_dir`. The helper reads only `splash.conf` | Decided 2026-12-13. The `.path` unit needs that fixed path anyway, so one source of truth keeps them in step |
| D20 | **The redraw service is a separate program** (`240mp-splash-redraw`), not a mode of the sync helper | Decided 2026-12-13. It runs early in boot and only needs the cmdline image name and `/lib/firmware`, so it stays small and independent of 240-MP's config. It also blanks the console framebuffer once 240-MP is on screen, so the splash doesn't return when 240-MP exits (I3 in `docs/HARDWARE-RESULTS.md`) |
| D21 | **The first release targets NTSC composite only.** PAL is untested and not guaranteed to work. That's stated publicly (README, and the GitHub description once public), with a call for PAL testers. PAL support is future work (section 9a) | Decided 2026-12-14. Nobody on the project can test PAL. `tools/build_assets.py` can already build PAL-sized images (`--height 576 --pixel-aspect 16:15`), but they've never been on PAL hardware. Nothing in v1 is built against PAL |
| D22 | **The installer applies the boot settings through tryboot first** (Q10). It writes the new cmdline and a `tryboot.txt` (a full copy of `config.txt` plus `cmdline=`), then reboots with `reboot '0 tryboot'`. A one-time unit on that trial boot sees the marker in `/proc/cmdline` and only then writes the settings into the real `cmdline.txt` (and `config.txt`). A hang is undone by a power cycle. The console checks (U11) run first as well | Decided 2026-12-15. It catches hangs, not ugly results. Promotion is automatic. The installer must detect a trial boot that never happened (finding 13, or old firmware) and say nothing was changed. Uninstall doesn't use tryboot. Pi 4 tryboot verified 2026-12-15 |
| D23 | **If `auto_initramfs=1` is missing, the installer asks before adding it** (`[y/N]`; `--yes` for unattended installs). On yes, it adds the line under an explicit `[all]` section, marked as ours, and the change goes through the same tryboot trial (D22). On no, it stops and explains why the splash needs it. Uninstall removes the line only if we added it | Decided 2026-12-15. Before the trial it rebuilds with `update-initramfs -u -k all` (about 75 s on a 3B+) and checks that the initramfs matches the running kernel. The boot-time cost of loading an initramfs isn't measured yet |
| D24 | **Semantic versioning** (`MAJOR.MINOR.PATCH`, tags `vX.Y.Z`), not 240-MP's calendar versions. **Major:** anything that needs more than re-running the installer to upgrade (e.g. an uninstall first), or that changes what the installer writes to the boot partition in a way users must act on (cmdline layout, theme or image names, dropping a Pi model). **Minor:** new or changed images (new themes, the real logo replacing the stand-in), new options or hardware support. **Patch:** fixes. Every release's notes say "Requires 240-MP vYYYY.MM.DD or later" and which 240-MP version it was tested on. **First public release:** `v1.0.0` if Pi 4 testing passes; `v0.1.0` if Pi 4 issues would hold the release up too long | Decided 2026-12-15. Separate numbers avoid implying the splash's version should match 240-MP's date. Re-running the installer is the update path (it rebuilds the initramfs), so a logo swap (D16) is a minor release |
| D25 | **Before v1.0.0, people install a beta pre-release** (`v1.0.0-beta.1`, GitHub `--prerelease`), not a repository clone. It is published as the very last step, after the repo goes public. `tools/make_release.py` writes the release tag into the published `install.sh` (`RELEASE_TAG`), so each release's `install.sh` fetches its own release; GitHub's `releases/latest` links skip pre-releases. The README gives the beta command, says it won't be needed after v1.0.0, and points developers to `tools/README.md` | Decided 2026-12-16. A clone has no built images (`dist/` is ignored) and building needs ImageMagick. Against committing the images: the beta gives a one-command, checksum-verified install and exercises the real release path before v1.0.0. Cost: a new beta release for each fix. **2026-12-16:** v1.0.0 waits for a 240-MP release that includes the I2 fix (PR #327); until then changes ship as `1.0.0-beta.N` (beta.2: the real logo) |
| D26 | **HDMI support (240-MP's "Option 2: HDMI" config) in v1.0.0.** Two image sets with the **same file names**: composite (720x480, 8:9 pixels) in `dist/splash/` and HDMI (1920x1080, square pixels, layout scaled by 2.25 to keep the CRT proportions) in `dist/splash-hdmi/`. The release carries both; the **installer installs only the chosen set**, so composite installs are unchanged (no extra disk use or boot time). The installer asks "1) Composite / 2) HDMI", suggesting one from `config.txt` (`enable_tvout`/`sdtv_mode` → composite; `hdmi_force_hotplug`/`hdmi_group`/`hdmi_mode` → HDMI; else the previous install's choice, else composite); `--output composite\|hdmi` skips the question. The choice is saved as `output` in `splash.conf`; switching = re-running the installer. Sync helper, hook and redraw are unchanged | Decided 2026-12-22. Hardware results in `docs/HARDWARE-RESULTS.md` (HDMI, 2026-12-22). With all 9 HDMI images in the initramfs the kernel stage took about 0.25 s longer (2 runs each), which is why only the chosen set is installed |
| D27 | **A selected named custom scheme whose definition is gone shows the branded fallback (D7), not `video-1`**, although 240-MP itself shows Video 1 for it. The fallback tells the user something is off. (A missing single `Custom` file still maps to `video-1`; 240-MP resets that setting to Video 1 on its next start) | Decided 2026-12-23 after the custom-theme hardware test |

## 4. Verified facts (from reading project docs/source)

**240-MP**
- Retro VCR-style frontend; C++ Qt6 + QML; launches **mpv** as a subprocess. Targets Pi 3B/3B+/4/5, macOS ARM, SteamOS/Linux x86_64.
- On Pi OS Lite there is no display server: Qt uses **EGLFS** directly on KMS/DRM. A `DisplayHandoff` class does VT switch + `drmDropMaster` when handing the screen to mpv/scripts, and restores afterward. Whatever Qt last drew stays on screen during a handoff.
- Config path on Pi: `~/.local/share/240-MP/config.json`. Shape: `{"app": {"color_scheme": "Video 1"}, "modules": {...}}`. The value is a **display name** string.
- Built-in color schemes (wiki, Customizations): **Video 1, Late Night, Synthwave, Terminal, T-120, Amber, Kinescope**, plus **Custom** (user file `custom_color_scheme.json` with `primary`, `secondary`, `tertiary`, `surface`, `accent`, each `#RRGGBB`).
- Module logos are single-color `#ffffff` SVGs recolored by the active scheme.
- Recommended `config.txt` already contains `disable_splash=1`, `auto_initramfs=1`, `disable_overscan=1`. Composite (NTSC) uses `enable_tvout=1`, `sdtv_mode=0`, `sdtv_aspect=1`. Pi 3/3B+/4 use `dtoverlay=vc4-fkms-v3d,cma-256` (fake KMS); Pi 5 uses full KMS.
- Install: Raspberry Pi OS Lite 64-bit (Trixie), then `bash <(curl -fsSL https://github.com/anthonycaccese/240-mp/releases/latest/download/install.sh)`. Optional prompt: `Install systemd autostart service? [y/N]`. Autostart creates `240mp.service` (plus `240mp-terminal.service`, `/usr/local/bin/240mp-stop`) and masks `getty@tty1`. The service's `ExecStopPost=240mp-stop` powers the Pi off when the app quits.
- Uninstall paths (useful for detection): `/opt/240mp`, `/usr/local/bin/240mp`, `/etc/systemd/system/240mp.service`.
- Release assets include `install.sh`, tarballs, `SHA256SUMS`.
- The `install.sh` uses `python3` for JSON parsing (so python3 is a de facto requirement). `jq` was not found in the docs.
- 240-MP has a **Scripts module** (user scripts launched in `console` or `takeover` mode via `ScriptLauncher`/`DisplayHandoff`). Its exact script format has **not** been read yet; check the wiki page "Module: Scripts".
- Discussion #131 ("Add 240-MP logo boot splash screen"): the maintainer said he'd explore it via the autostart script, is wary of changing OS-level behavior, and would offer manual setup instructions for non-autostart users. A commenter pointed to `rpi-splash-screen-support` and Plymouth.

**Research update (2026-12-11), details and citations in `docs/RESEARCH-240MP.md`**
- There are **8** built-in schemes. The 8th is `SMPTE ECR 1-1978`, which is missing from the wiki.
- Named custom schemes live in `custom_color_schemes.json` and **can override a built-in name**.
- `DATA_ROOT` env overrides the data dir.
- Upstream **shipped this exact mechanism** (via `rpi-splash-screen-support` + `assets/images/boot-splash.tga`) in `12195e6`, then **removed it** in `14bd96d` as out of scope (discussion #210). This confirms the add-on approach and gives prior art for image sizing: 1920x1080 canvas, logo about 440x240, centred.
- Scripts module format is known: `user_scripts/*.sh` + `.txt` sidecar, runs as the app user (no root).

**rpi-splash-screen-support (raspberrypi/rpi-splash-screen-support)**
- Static image, drawn early by the kernel. Requirements: **24-bit TGA, <= 1920x1080, <= 224 colors**.
- Example ImageMagick conversion from its README: `convert logo.png -flip -colors 224 -depth 8 -type TrueColor -alpha off -compress none -define tga:bits-per-sample=8 logo.tga` (note `-flip`: TGA is bottom-up).
- `configure-splash` (bash, run as root):
  1. Copies the TGA to `/lib/firmware/logo.tga`.
  2. Installs an initramfs hook to `/etc/initramfs-tools/hooks/splash-screen-hook.sh`. The hook's entire payload is `add_firmware <filename>` using `/usr/share/initramfs-tools/hook-functions`.
  3. Runs `update-initramfs -k all -u`.
  4. Edits `/boot/firmware/cmdline.txt`: backs it up to `cmdline.txt.bak` (only if no backup exists), strips `console=tty1`, `plymouth.ignore-serial-consoles` and `quiet`, and appends `fullscreen_logo=1 fullscreen_logo_name=logo.tga vt.global_cursor_default=0`.
- This is a Raspberry Pi kernel/initramfs mechanism. Plymouth and this approach are effectively alternatives (the script removes Plymouth-related cmdline entries).

**Other**
- Raspberry Pi also published an unrelated early-boot splash for SPI/I2C displays (bootloader "splashasm"). Not relevant to composite/HDMI.

## 5. Unverified assumptions (MUST be tested on hardware)

| # | Assumption | Why it matters |
|---|---|---|
| U1 | `fullscreen_logo` is supported by the kernel on Pi 3B+ and Pi 4 and **draws on `vc4-fkms-v3d` composite and HDMI**. **Update 2026-12-11:** RPi engineers say yes on HDMI and composite (Pi 0–3 composite only with HDMI unplugged; Pi 4 needs `enable_tvout=1`; Pi 5 HDMI only). **But users report boot hangs on 3B+ and Pi 4** (see `docs/RESEARCH-SPLASH-FAILURES.md`). **Confirmed on Pi 3B+ (2026-12-12) and Pi 4 (2026-12-15), composite NTSC with fkms:** draws in every safe profile; the hangs are U11 | The whole of Phase 1 depends on it |
| U2 | `fullscreen_logo_name` can select **any** file baked into the initramfs, not only the default name | Core of the theme-switching trick (D2) |
| U3 | Firmware files must be flat names in `/lib/firmware` (subdirectories may not resolve) | Naming scheme; we use flat `240mp-<slug>.tga` |
| U4 | How the kernel positions/scales the image at composite 480i (NTSC) and PAL resolutions, and on HDMI | Decides image sizes and whether output profiles are needed **HDMI (3B+, 2026-12-22):** the firmware framebuffer and `vc4drmfb` are both the TV's 1920x1080; the kernel draws the image unscaled and centered, and `disable_overscan=1` plus the TV's defaults showed the whole image. A 1920x1080 image fills the screen with square pixels |
| U5 | ~~The exact `color_scheme` strings equal the display names~~ **Resolved from source (2026-12-11):** display names, exact/case-sensitive. A spot-check on device is still worthwhile. See `docs/RESEARCH-240MP.md` | Mapping table |
| U6 | `.path` units reliably fire when 240-MP saves `config.json`. **Source shows an in-place truncate+write, not an atomic rename**, so watch the file with `PathChanged=` and tolerate partial JSON. Timing still needs hardware testing | Primary trigger design; a shutdown/boot catch-up trigger covers misses |
| U7 | ~~Where the built-in palettes are defined~~ **Resolved:** `Main.qml` `themes` object; 8 schemes, values in `themes/themes.json` | Asset generation |
| U8 | Raspberry Pi OS Lite does not ship Plymouth; whether python3 is preinstalled | Phase 2 and installer preflight |
| U9 | Hiding boot text fully also needs `loglevel`/`quiet`-style tuning and `console=tty1` handling that doesn't interfere with 240-MP's autostart (getty masked). **Known now:** `quiet` or `loglevel<=4` suppresses the splash entirely (240-MP's default cmdline has `loglevel=3`); any tty console overlays kernel text. Replaced by the cmdline test matrix in `docs/RESEARCH-SPLASH-FAILURES.md` | Clean boot appearance |
| U11 | **Hang hypothesis:** removing `console=tty1` leaves no usable console when `serial0` doesn't resolve (no `enable_uart=1`), and the boot hangs (same `backtrace:` line as `console=null`). **Confirmed on Pi 3B+ 2026-12-12:** with the UART off and `console=tty1` removed the boot hangs; with the UART on it boots. See `docs/HARDWARE-RESULTS.md` | Determines a safe cmdline; brick risk |
| U12 | Raspberry Pi `tryboot` works on Pi 3B+ and Pi 4 and honours `cmdline=` in `tryboot.txt`, so a first splash boot can fall back automatically on power cycle. **Confirmed on Pi 3B+ 2026-12-12** (Rev 1.3, Trixie, kernel 6.18.60, firmware 2026-09-14): the `cmdline=` file named in `tryboot.txt` was used (hwtest `tryboot-check`). One-shot confirmed, and a power cycle out of a hang returns to the normal files. **Confirmed on the Pi 4 2026-12-15** (bootloader 2026-11-17): one-shot, and a power cycle out of a hang returns to the normal files | Brick-safe enablement |
| U14 | The splash stays on screen until 240-MP starts. **False on Pi 3B+ 2026-12-12:** the logo disappears when `vc4` (fkms) replaces the firmware framebuffer, about 14 s after the kernel starts, roughly 15 s before 240-MP appears. **Workaround works:** a userspace service redraws the image on `vc4drmfb` (16 bpp) right after the handover (hwtest `serial-uart-redraw`); after a fix, the image is back 80 ms after the handover, with a subtle rolling flicker (probably the CRT re-syncing). **Pi 4 2026-12-15:** the same, with the handover at about 6.3 s and the redraw 40–90 ms after it | Whether Phase 1 alone looks finished **HDMI (3B+, 2026-12-22):** same behavior: `vc4` clears the screen to black at the handover and the redraw puts the image back about 0.25 s later (read back from the framebuffer); the TV re-syncs, so the gap looks about 1–2 s |
| U13 | Image size noticeably affects boot time. **Not for our images (2026-12-12):** all 9 flat-colour 720x480 TGAs add 20 KB to the compressed initramfs; no measurable boot-time change (an upstream report saw +3.4 s kernel time with 1080p) | Image dimensions **HDMI (3B+, 2026-12-22):** all 9 1920x1080 images add 25 KB to the compressed initramfs but about 0.25 s of kernel time (2 runs each), so only the chosen output's set is installed (D26) |
| U10 | 240-MP is **GPL-3.0** (only vs or-later unstated); no separate logo/trademark terms found. Whether to reuse the logo is still worth asking the maintainer **Answered 2026-12-16:** the maintainer allowed using the logo with a simple credit back to 240-MP (discussion #131) | Public release readiness |

## 6. Phase 1 architecture

### 6.1 How it works

1. **Build time (dev machine/CI):** `tools/build_assets.py` renders one TGA per theme from the logo SVG (`assets/logo.svg`) and each theme's palette, plus the branded fallback.
2. **Install time (on the Pi, via SSH script):** TGAs are copied to `/lib/firmware`, a hook with one `add_firmware` line per file is installed, the initramfs is rebuilt once, and `cmdline.txt` is updated with `fullscreen_logo=1`, `fullscreen_logo_name=<default>`, `vt.global_cursor_default=0` (and the conflicting entries are removed as `configure-splash` does).
3. **Whenever the theme changes (runtime):** a root Python helper reads `app.color_scheme`, maps it to a splash file, and rewrites **only** the `fullscreen_logo_name=` token in `cmdline.txt` if it changed. Cmdline is on the FAT boot partition, so no initramfs rebuild is needed.
4. **On next boot:** the kernel loads the named TGA from the initramfs and draws it.

### 6.2 Repo layout (target)

```
240mp-splash-screen/
  README.md
  LICENSE                     GPL-3.0-or-later (D14)
  .gitignore
  docs/
    PLAN.md                   (this document, trimmed)
    DECISIONS.md
    INTEGRATION-OPPORTUNITIES.md
    TEST-PLAN.md
  themes/
    themes.json               theme display name -> slug, palette, output file
  assets/
    logo.svg                  240-MP's logo, used with permission (D16)
    fonts/                    VCR OSD Mono + Unifont and licenses (D15)
    fallback/                 default art source
  tools/
    build_assets.py           splash image builder (dev/CI only; ImageMagick for text)
    gen-hook.py               generates the initramfs hook from themes.json
  hooks/
    240mp-splash-hook.sh      generated; one add_firmware line per TGA
  bin/
    240mp-splash-sync         Python 3 helper (stdlib only)
  systemd/
    240mp-splash-sync.service
    240mp-splash-sync.path
  scripts/                    wrappers for 240-MP's Scripts module (format TBD)
  hwtest/                     Pi 3B+ hardware test kit (splashkit.py, profiles, test TGAs)
  install.sh
  uninstall.sh (or install.sh --uninstall)
  dist/                       build output, gitignored
```

### 6.3 Files on the Pi

| Location | Contents |
|---|---|
| `/opt/240mp-splash/` | `240mp-splash-sync`, `themes.json`, version file |
| `/etc/240mp-splash/splash.conf` | 240-MP username/home, active backend (`kernel-logo`), options |
| `/lib/firmware/240mp-<slug>.tga` | Per-theme images (flat names) plus `240mp-default.tga` |
| `/etc/initramfs-tools/hooks/240mp-splash` | Initramfs hook (distinct name so nothing clobbers it) |
| `/boot/firmware/cmdline.txt` | Only `fullscreen_logo_name=` changes at runtime; one-time backup `cmdline.txt.240mp-splash.bak` |
| `/etc/systemd/system/240mp-splash-sync.{service,path}` | Our units |

### 6.4 The sync helper (`bin/240mp-splash-sync`)

- Python 3, **standard library only**. Logs to the journal.
- Inputs: `splash.conf` (to find the 240-MP user's data dir), `config.json` (`app.color_scheme`), `themes.json`, `custom_color_scheme.json` (only to detect Custom).
- Mapping: **exact, case-sensitive** match of `color_scheme` against `themes.json` names (section 7).
  - **`video-1`** (normal states, Q11): `config.json` missing, `app.color_scheme` key missing, `Custom`, or a name defined in `custom_color_schemes.json`.
  - **`default`**, the branded fallback (D7): `config.json` present but unreadable or invalid after retries, unknown name, or any helper error.
- Verifies the chosen file is in its manifest of baked-in images before writing. Never writes a name that isn't in the initramfs.
  - **Implemented 2026-12-13:** the manifest (`/var/lib/240mp-splash/initramfs.json`) records which images each `/boot/firmware/initramfs*` holds (via `lsinitramfs`). An image counts only if it's in *every* initramfs file. The manifest is reused while the files' size and mtime are unchanged, and is rebuilt automatically after they change (for example, after a kernel update). The installer runs `--refresh-manifest` after rebuilding the initramfs.
  - If the chosen image isn't available, the helper uses the fallback. If the fallback isn't available either, it changes nothing and reports an error.
- Writes only if the value changed. Edits only the `fullscreen_logo_name=` token, keeps `cmdline.txt` a single line, writes atomically (temp file + replace), restores from backup on any validation failure.
- Idempotent; safe to run any number of times; exits 0 on "nothing to do".

### 6.5 Triggers (use both)

1. **Path unit** watching `~/.local/share/240-MP/config.json` (and its directory) fires the helper when the app saves a theme change. Verify atomic-rename behavior (U6).
2. **Catch-up trigger:** a oneshot service with `RemainAfterExit=yes` whose `ExecStart` syncs at boot and whose `ExecStop` syncs at shutdown/reboot. This covers missed path events and unclean situations. Verify ordering so `/boot/firmware` is still mounted and writable at stop.
3. **Manual:** an "Apply boot splash now" script exposed through 240-MP's Scripts module (format TBD) and a plain CLI `240mp-splash-sync --now`.

Because 240-MP's autostart service powers the Pi off on quit, the shutdown-time sync must complete reliably in that path; test it explicitly.

**Implemented 2026-12-14** (`systemd/`, see `systemd/README.md`). It differs from the sketch above in three ways:
- **The boot-time sync is a timer** (`240mp-splash-sync.timer`, 90 s after boot, idle priority), not the shutdown unit's `ExecStart`. `240mp.service` is `After=multi-user.target`, so a sync in the boot transaction would delay 240-MP. The shutdown unit's `ExecStart` is `/bin/true`.
- **The path unit also watches `custom_color_schemes.json`**, since a custom scheme can override a built-in name. It's a template (`.path.in`), filled in from `data_dir` by the installer (D19).
- **No `--now` flag:** a plain `240mp-splash-sync` run already syncs immediately.
- **Each trigger has its own service** (changed 2026-12-15): the timer starts `240mp-splash-sync-catchup.service` and the path unit `240mp-splash-sync.service`, each setting `SPLASH_TRIGGER`. With one shared service, systemd's `TRIGGER_UNIT` kept the timer's value, so path-started syncs were labelled `timer` in `--status` (found on the Pi 4).

### 6.6 Installer (`install.sh`)

- Run as: `bash <(curl -fsSL https://github.com/<owner>/<repo>/releases/latest/download/install.sh)`. **This only works after the repo is public**; during development, `scp` or `git clone` to the 3B+ and run locally.
- Release assets: `install.sh`, a tarball (helper, `themes.json`, prebuilt TGAs, units, hook), `SHA256SUMS`. The installer verifies checksums.
- Preflight: running as root/sudo; Raspberry Pi OS Trixie-ish arm64; `python3` present; `/boot/firmware/cmdline.txt` exists; kernel/initramfs prerequisites.
- **Required: `auto_initramfs=1` in `config.txt`.** Without it the firmware loads no initramfs, so the splash TGAs never load and the splash silently does nothing. 240-MP's recommended configs include it, but hand-written configs may not (found on the test 3B+, 2026-12-12). The installer must check for it, and also check that an initramfs in `/boot/firmware` matches the running kernel. Turning it on adds an initramfs to every boot; doing that safely means `update-initramfs -u -k all` first. **Decided (D23):** ask, then add it through the tryboot trial; stop and explain if the answer is no.
- **240-MP detection gate (D9):** look for `/opt/240mp`, `/usr/local/bin/240mp`, `/etc/systemd/system/240mp.service`. If none exist, abort before modifying anything, with a clear message. `--force` overrides.
- Determine the 240-MP user: read `User=` from `240mp.service` (read-only); otherwise prompt.
- `[y/N]` confirmation like 240-MP's installer. Idempotent; re-running updates. One-time `cmdline.txt` backup. `--uninstall` fully reverses: removes files, units and hook, rebuilds the initramfs, restores `cmdline.txt` from backup (or removes our tokens).
- **Implemented 2026-12-15:** `install.sh` (bash entry point) runs `bin/240mp-splash-install` (Python, standard library only); details in `bin/README.md`.
  - **Python rather than bash** for the real work: it reuses the kit's tested boot-file logic and is unit-tested against a fake root.
  - **Also checks `enable_uart=1`**, alongside `auto_initramfs=1`, with the same question. A serial console must remain once `console=tty1` is removed (U11); the kit's `candidate` profile had it too.
  - **Uninstall** restores only our tokens (compared with the backup) rather than the whole file, so other edits survive.
  - **Release packaging, implemented 2026-12-15:** `tools/make_release.py` builds `dist/release/` (`install.sh`, `240mp-splash-screen.tar.gz`, `SHA256SUMS`). Details in `tools/README.md`.
    - **Fixed asset names**, so `releases/latest/download/<name>` works; the version is a `VERSION` file in the tarball.
    - **Reproducible tarball.**
    - **`install.sh` downloads when run from `bash <(curl …)`:** it verifies the tarball against `SHA256SUMS`, unpacks it to a temp folder, and runs the installer with `sudo`.
    - `SPLASH_RELEASE_URL` (for example `file://`) allows testing before the repo is public; `SPLASH_VERSION` pins a release.
    - Publishing (`gh release create`) is manual and needs a public repo.

### 6.7 Fallback layers

1. **Install-time gate** (above) prevents installing without 240-MP.
2. **Runtime fallback (D7):** any doubt about the theme results in `240mp-default.tga`, the branded notice splash (Video 1 palette, project name, repo URL, troubleshooting hint). This also covers 240-MP being removed later. Its text is baked in at build time, so it can't say *what* went wrong; the helper should log the reason where the troubleshooting text points.
3. **Total failure:** if our setup is broken (missing TGA, failed hook, kernel lacks the feature) the system shows normal boot text. Never leave `cmdline.txt` referencing a file that isn't in the initramfs.
4. *Future work:* a dedicated "240-MP not detected" splash. The text rendering it needs now arrives in v1 with the fallback splash, so this is cheaper than before.

## 7. Theme mapping

**Now populated:** `themes/themes.json` holds all 8 built-in schemes with palettes, pinned to 240-MP `v2026.09.14`.

**Mapping rules for the helper** (from source research):
- Match `app.color_scheme` **exactly** (the app is case-sensitive).
- If the name is `Custom`, or is defined in `custom_color_schemes.json` (which can shadow a built-in name), use `video-1` (D8, Q11).
- Unknown name, corrupt config or helper error: use the branded fallback (D7, Q8 answered). The app shows Video 1 here, and the fallback keeps the Video 1 palette so it still fits.
- Missing key or missing `config.json`: use `video-1` (Q11). These are normal states, not errors: 240-MP only writes `config.json` when a setting changes (`AppCore::setConfig` -> `saveConfig`), so a healthy fresh install has none.

Original sketch (kept for reference):

```json
{
  "default": { "slug": "default", "file": "240mp-default.tga" },
  "themes": [
    { "name": "Video 1",    "slug": "video-1",    "palette": { "primary": "", "secondary": "", "tertiary": "", "surface": "", "accent": "" } },
    { "name": "Late Night", "slug": "late-night" },
    { "name": "Synthwave",  "slug": "synthwave" },
    { "name": "Terminal",   "slug": "terminal" },
    { "name": "T-120",      "slug": "t-120" },
    { "name": "Amber",      "slug": "amber" },
    { "name": "Kinescope",  "slug": "kinescope" }
  ],
  "unsupported_to_default": ["Custom"]
}
```

New 240-MP schemes appear over time (Amber and Kinescope were added in v2026.06.10), so the theme list must be easy to extend and an unrecognized name must always safely resolve to default.

## 8. Asset pipeline & CRT notes

- **Logo format (D16):** `logo.svg` is pixel art on a 44x24 grid (11:6). Scale it by whole numbers so the pixel edges stay sharp. Unifont is also a bitmap font, so render it at multiples of 16 px.
- **Built by `tools/build_assets.py` (2026-12-12):**
  - The logo is rasterised exactly in Python, one viewBox unit per cell. ImageMagick 6's SVG renderer shifted fractional edges of the real logo, so it isn't used for the logo.
  - ImageMagick renders only the text (VCR OSD Mono, no anti-aliasing: 2 colours) and the preview PNGs.
  - Python writes the TGA itself, in the format proven on the 3B+: top-down rows with the top-left flag, so no `-flip`.
  - Output goes to `dist/splash/` (composite) and `dist/splash-hdmi/` (HDMI, D26), each with `manifest.json` and `SHA256SUMS`. `dist/preview/` and `dist/preview-hdmi/` hold square-pixel previews.
  - Builds are reproducible (no timestamps).
- **Defaults:** 720x480, pixel aspect 8:9 (NTSC at 4:3), so logo cells are 9x8 and text is widened 9/8; theme images are the `accent` logo on `surface`. PAL would be `--height 576 --pixel-aspect 16:15` (D13).
- The <= 224 colors limit suits the retro aesthetic. Flat colors compress well inside the initramfs, but an uncompressed 720x480x24-bit TGA is about 1 MB each, so test smaller dimensions (U4).
- Keep logo content inside **title-safe margins** (roughly 10%); 240-MP's recommended config sets `disable_overscan=1`, so the CRT may crop edges.
- Pre-compensate for non-square pixels. 240-MP's own CRT guidance uses `monitorpixelaspect=0.888889` for mpv.
- **Splash layout (2026-12-12), kiosk style after 240-MP's app bar:** logo (`accent`) centred with "240-MP" (`primary`) under it, and an optional footer (`tertiary`, 16 px, 50 px from the bottom) where 240-MP shows its key hints. It currently says "LOADING..."; credits or the repo link are alternatives, and the footer could carry animation after the handover (section 9). The layout lives in `themes.json` -> `screen`.
- **Fallback splash text (D7):** the notice lines and the repo URL (in the footer), in Video 1 colors. Text must stay legible on a 240p/480i composite CRT: few words, large type, high contrast (`primary` or `accent` on `surface`), inside title-safe margins. Rendered once at build time, so the font must be bundled or pinned for reproducible builds. Keep the URL short.
- Design each splash as the logo on that theme's **surface color** so the cut to the app's own background is less jarring (the first frame can't be matched without app support, see section 10).
- **Output profiles (D13, D26):** composite NTSC (720x480, 8:9) and HDMI (1920x1080, 1:1, `--scale 2.25`) are separate image sets with the same names; the installer installs one. PAL (section 9a) would be a third set.

## 9. Phase 2 overview (progress bar / animation)

- Add Plymouth as a **second backend** next to `kernel-logo`, selected by a `backend` setting in `splash.conf`; installer offers it as opt-in.
- Reuse `themes.json`, the logo and the sync trigger; extend `tools/build_assets.py` to render progress-bar and animation frames per theme.
- **Hard part:** Plymouth theme selection likely requires an initramfs rebuild (`plymouth-set-default-theme -R`), because Plymouth's script plugin cannot (to our knowledge) read arbitrary files. Investigate whether a kernel parameter can select a theme, or ship one theme per color scheme and accept the rebuild time on theme change.
- **Handoff to EGLFS:** Plymouth holds DRM master; it must be released before `240mp.service` starts (e.g. `plymouth quit --retain-splash` with proper ordering, implemented via our own drop-in or unit, not by editing 240-MP's). Test on `vc4-fkms-v3d` composite.
- Lite probably doesn't ship Plymouth (verify with `dpkg -l plymouth`). `configure-splash` strips Plymouth-related cmdline entries, so the two backends are mutually exclusive.
- Keep Phase 1 intact as the fallback. Design Phase 1 with a clean separation: *decide which theme* / *apply it*.
- **Exploratory note (2026-12-12, from the user; not being pursued yet): start animations at the DRM handover.**
  - The kernel's static splash covers power-on to the `vc4` handover (~5–19 s on the 3B+, U14). Userspace can only draw after that point anyway.
  - So a two-stage design fits: the static image shows immediately, then from the handover a progress bar, spinner or text appears over or beside it until 240-MP starts. That is acceptable to the user.
  - The U14 redraw service (`hwtest/splashkit_redraw.py`) already runs at exactly this moment, so it could grow into the animation stage without Plymouth, writing frames to `/dev/fb0`.
  - Alternatively Plymouth could start only after the handover, if it can be kept from suppressing the kernel logo.

## 9a. Future: PAL support (D21)

Not for the first release; captured 2026-12-14 so it isn't lost.

**What's known:**
- The image builder can make PAL images: `python3 tools/build_assets.py --width 720 --height 576 --pixel-aspect 16:15`.
- How the kernel places them on a PAL composite signal is unknown (U4).

**What it needs:**
1. **Testers in PAL regions.** The README asks for them. Findings should cover:
   - Does the splash show?
   - Is it positioned and proportioned correctly?
   - Does the redraw after the handover work?
   - What `sdtv_mode` and other `config.txt` settings did the Pi use?
2. **PAL images** shipped next to the NTSC ones, e.g. `240mp-<theme>-pal.tga` (see the output-profile note in section 8 and D13). That means more initramfs entries, though flat images are tiny (U13).
3. **A way to choose PAL at install time.** Undecided; options include:
   - a flag passed to the install script (e.g. `--pal`);
   - an on-screen prompt during install;
   - a separate PAL install script;
   - a setting in `splash.conf` (e.g. `video = pal`) that the sync helper uses to pick `-pal` images.

   Detecting it from `config.txt` (`sdtv_mode=2` is PAL) is a possible default.
4. **Sync helper and hook:** choose the image set by standard; the hook generator lists both sets.

## 10. Phase 3 and integration approach

Without 240-MP support, integration is limited to:
- **Scripts module wrappers** ("Apply boot splash now", "Boot splash status"); needs a read of the Scripts module's format first.
- **Visual continuity** by designing splash art on the theme's surface color.

### 11. Integration opportunities (to document in `docs/INTEGRATION-OPPORTUNITIES.md`)

Places where official 240-MP support would improve things:
- A stable **theme ID** in `config.json` instead of display names.
- Exported **palettes and logo assets** (avoid extracting from source).
- A **theme-changed hook/event** (replace the path unit).
- A **first-frame match** so the app's first frame equals the splash (EGLFS keeps the last frame during handoff).
- An **exit/shutdown splash**.
- A **"ready" signal** to finish a progress bar at the true end of boot.
- An **install prompt** in 240-MP's installer (the maintainer already floated autostart-script integration in discussion #131).
- Support for rendering **Custom** schemes.

## 12. Repo and release plan

- **Private repo** until the first release is ready; then make it public.
- **Repo settings (2026-12-16):** Issues with forms (bug report, hardware/PAL test report; blank issues off; links to Q&A, Ideas, 240-MP's tracker and private security reports), Discussions with a form for Q&A; Ideas stays free-form (feature requests go there), topics, Projects and Wiki off, squash merges only (PR title and body; merged branches kept). `SECURITY.md`, `CONTRIBUTING.md` and a PR template.
- **Initial commit: scaffolding only:** README stub, `.gitignore`, `LICENSE` placeholder (pending D14), empty directory skeleton with `.gitkeep` files, and `docs/PLAN.md` (this document). No working code in the first commit.
- **Before going public:**
  - Scan files and history for secrets and personal paths.
  - Confirm 240-MP's license and whether its logo/art can be reused (U10); consider asking the maintainer.
  - ~~Choose a license~~ GPL-3.0-or-later (D14).
  - Add attribution for `raspberrypi/rpi-splash-screen-support` (mechanism and image requirements).
  - ~~Switch the installer docs to the `curl` one-liner once release assets exist.~~ The README gives the beta command (D25) and the `releases/latest` one-liner "once v1.0.0 is released"; at v1.0.0 make the latter the only one (a comment in the README marks it).
  - **Right after going public** (both need a public repo on the free plan): add the ruleset "Protect main" (block deletion and force-pushes on the default branch), and turn on private vulnerability reporting (Settings → Security, which `SECURITY.md` relies on).
  - **Last step after going public:** publish `v1.0.0-beta.1` as a pre-release (D25; see `tools/README.md`).
  - Publish: see `tools/README.md` "Publishing a release".
  - Verify uninstall fully reverses an install.
  - **Video standard (D21):** the README says NTSC is tested and PAL isn't. The GitHub repo description should say the same, briefly (e.g. "… NTSC tested; PAL testers wanted").
- Releases are tagged builds producing `install.sh`, a tarball and `SHA256SUMS`, versioned by D24 (semver). Release notes state the minimum and tested 240-MP versions.

## 13. Test plan (3B+ first, then Pi 4)

**Status 2026-12-15:** done for composite NTSC on both, using 240-MP's recommended `config.txt` (results in `docs/HARDWARE-RESULTS.md`). HDMI plugged in alongside the composite config was tried on both (the 3B+ switches to HDMI, the Pi 4 stays on composite). **Future work:** an HDMI config (240-MP's "Option 2: HDMI"), tested on both the 3B+ and the Pi 4 when HDMI support is considered (decided 2026-12-15). Also future work: the Pi 4 with the full KMS driver (`dtoverlay=vc4-kms-v3d,composite=1` plus a `video=Composite-1:…` cmdline entry). One user needed it when 240-MP's fkms config first gave no picture; it worked on a second try. With KMS the firmware may not drive composite before the kernel takes over, so the early splash may not show. Not needed for the first release.

**Status 2026-12-23:** HDMI with 240-MP's real Option 2 config passed on the 3B+ (hwtest HDMI profiles, then the product: install, theme change, menu Reboot, power off/on, uninstall). HDMI on the Pi 4 passed too (2026-12-23), including the 1/2 output question. Custom schemes (step 6) passed on the 3B+ on composite, see D27.

For each of Pi 3B+ and Pi 4, on **composite NTSC** and **HDMI**:

1. Baseline: install 240-MP with autostart using the documented `config.txt`; record the boot time and what is shown.
2. **U1/U2:** manually bake two test TGAs into the initramfs; set `fullscreen_logo=1` and `fullscreen_logo_name=` to each; confirm the splash draws and that switching the name via `cmdline.txt` alone works without a rebuild.
3. **U4:** record image placement/scaling at composite and HDMI; try several image sizes; check title-safe margins on the actual CRT.
4. **U5:** switch each 240-MP theme in the app; capture the exact `color_scheme` string from `config.json`.
5. **U6:** confirm the path unit fires on a theme change (atomic-rename check); confirm the boot/shutdown catch-up sync works, including through 240-MP's quit-powers-off path.
6. Fallbacks: delete/corrupt `config.json`; set an unknown theme; confirm the branded fallback appears. Delete `config.json`, remove the key, set Custom and set a named custom scheme; confirm the plain `video-1` splash appears. Remove 240-MP and confirm the installer gate; confirm `--force`.
7. Uninstall: confirm `cmdline.txt`, initramfs, firmware files and units are restored/removed.
8. Observe what text still flashes (kernel messages, systemd status, getty) and tune cmdline (U9).
9. Timing: how long before the splash appears after power-on; how the cut to 240-MP looks.

## 14. Open questions

1. Is the `fullscreen_logo` kernel feature present and working on fkms Pi 3B+/4? (U1/U4)
2. Where are the built-in palettes defined in 240-MP source? (U7)
3. What is the Scripts module's file format and install location? (read the wiki page "Module: Scripts")
4. 240-MP's license, and permission to reuse its logo art. (U10)
5. NTSC/PAL/HDMI output profiles needed? (D13)
6. Can a Plymouth theme be chosen without an initramfs rebuild? (Phase 2)
7. Distribution owner (repo name decided: `240mp-splash-screen`).
8. ~~Unknown name or missing config: `video-1` or `default`?~~ **Answered 2026-12-12:** a branded fallback in the Video 1 palette that doubles as a notice to the user (D7).
9. ~~What did the maintainer say in discussion #210?~~ **Answered:** users on a 3B+ and a Pi 4 got boot hangs or no splash; the maintainer couldn't reproduce and removed it as out of scope. See `docs/RESEARCH-SPLASH-FAILURES.md`.
10. ~~**Brick safety:** adopt `tryboot` for the first splash boot (if U12 holds), or rely on recovery instructions plus an installer self-test?~~ **Answered 2026-12-15:** tryboot first, with the console checks too (D22). `auto_initramfs=1` is added only after asking, through the same trial (D23).
11. ~~**States that aren't errors:** the fallback is a notice, so which normal states should *not* show it?~~ **Answered 2026-12-12:** all of the cases below show plain `video-1`.
    - Missing `config.json` / missing key: normal on a fresh 240-MP install (the file only appears after the first settings change). Show `video-1`, which matches the app exactly?
    - `Custom` or a named custom scheme: the theme is known, but we can't render its palette in v1 (D8). Showing a troubleshooting notice there would suggest something is broken. Show `video-1`, or the fallback with wording that covers it?

Answered 2026-12-11 (see `docs/RESEARCH-240MP.md`):
- Q2: palettes are in `Main.qml`.
- Q3: Scripts are `user_scripts/*.sh` + `.txt` sidecar and run as the app user.
- Q4: GPL-3.0; no separate logo terms.

## 15. Suggested first tasks for Claude Code

1. Create the private repo (`240mp-splash-screen`) with the scaffolding-only initial commit (section 12) and place this document at `docs/PLAN.md`.
2. On the 3B+, run the U1/U2/U4 experiments by hand with two test TGAs, **plus the cmdline/console matrix and the U11/U12 checks** from `docs/RESEARCH-SPLASH-FAILURES.md`. Keep a card reader handy for recovery. This de-risks everything else; adjust the plan based on results before writing the helper. **Tooling ready (2026-12-12):** `hwtest/` (`splashkit.py`, procedure in `hwtest/README.md`). Risky profiles run via tryboot once U12 passes.
3. Read 240-MP source for the theme palettes (U7) and the Scripts module format; fill `themes.json`.
4. Build `tools/build_assets.py` (done 2026-12-12), `tools/gen-hook.py`, and the first set of TGAs.
5. Implement and unit-test `bin/240mp-splash-sync` (Python, stdlib only), especially the fallback and cmdline-editing paths.
6. Write the systemd units, `install.sh` (with the detection gate, backups, `--force`, `--uninstall`) and run the test plan.
7. Write `docs/INTEGRATION-OPPORTUNITIES.md`, then prepare the public release checklist.
