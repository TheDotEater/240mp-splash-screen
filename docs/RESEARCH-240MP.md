# 240-MP source research

Facts read from 240-MP's source and wiki that this project depends on. Re-check them when 240-MP releases.

**Pinned to:**
- Latest release `v2026.09.14` (2026-09-14, commit `38f507dbc777dc5121f6953475db881fc787000a`).
- Upstream `main` at `39f39a1062eb9497675c21bb40508a6cc8cd66cf` (2026-12-07). The palettes and theme logic are identical to the release.
- Wiki at `8973227ebb06da3323bace56e1281d78975eb6c0`.

Line numbers refer to upstream `main` at the commit above. Researched 2026-12-11.

## Prior art: upstream shipped and then removed a boot splash

- `12195e6` (2026-07-31), "feat(rpi): add boot splash to autostart script":
  - Added an optional `Install boot splash screen? [y/N]` prompt to `scripts/install.sh`. It ran `apt-get install rpi-splash-screen-support` and then `configure-splash assets/images/boot-splash.tga`.
  - It warned when `config.txt` lacked `auto_initramfs=1`; without it the splash "silently does nothing".
- `14bd96d` (2026-08-03), "fix(rpi): remove boot splash from install script":
  - The maintainer called it "an OS configuration that is a bit outside of the scope" of 240-MP and said he would document it on the wiki instead.
  - Rationale: discussion #210, comment 17883175 (not yet read).
  - As of the pinned commit, the wiki has no boot-splash page.
- `assets/images/boot-splash.tga` is still in the repo. It is 1920x1080, 24-bit and uncompressed: a white logo on black, centred, "small enough to survive being centred/clipped on a 720x480 composite framebuffer".
- The generating command from the removed installer comment:
  ```
  magick -background none assets/images/logo.svg -resize 440x240 \
    -background black -alpha remove -alpha off -threshold 50% \
    -colorspace sRGB -type TrueColor -gravity center -extent 1920x1080 \
    -compress none assets/images/boot-splash.tga
  ```
- The removed installer comment also claims the image "replaces the Tux logo at fbcon init and, with `getty@tty1` masked by the autostart block, stays on screen right through to 240-MP's first frame".
  - This is the maintainer's own observation, evidence toward U1 and U9. It doesn't say which Pi model or output was tested.

**Implications for this project:**
- Our mechanism matches what the maintainer tried, so the "add-on, not integrated" stance (constraint 1) is confirmed.
- Discussion #210 should be read before going public.

## Color schemes (resolves U5, U7)

- **Where palettes live:** the built-in palettes are defined only in QML, in the `themes` object in `Main.qml` (lines 25–83). There are no JSON or C++ copies.
- **Roles:** there are exactly five: `primary`, `secondary`, `tertiary`, `surface`, `accent`.
- **Built-in schemes:** there are **8**. The 8th, `SMPTE ECR 1-1978`, is not shown on the wiki. `views/Settings.qml` line 44 lists all 8.
- **Our copy:** the values are copied into [`themes/themes.json`](../themes/themes.json).

**How the scheme is stored and matched:**
- `config.json` stores `app.color_scheme` as the **display name** string. Settings writes the option label (`views/Settings.qml` lines 56–60).
- Matching is an exact, **case-sensitive** JS object-key lookup: `allThemes[currentTheme]`.
- An **unknown name renders as Video 1** in the app, but stays stored as written (`Main.qml` lines 86–91).
- Missing key: the app uses `"Video 1"` (`Main.qml` line 133).
- Missing or corrupt `config.json`: `AppCore::loadConfig()` returns `{"app":{"color_scheme":"Video 1"},"modules":{}}` (`src/AppCore.cpp` lines 53–65).

**Data directory:**
- It is `QStandardPaths::AppDataLocation` for app name "240-MP", i.e. `~/.local/share/240-MP` (`src/main.cpp` lines 53–60, 76).
- **The `DATA_ROOT` environment variable overrides it.** The helper should honour a `DATA_ROOT` set in the 240-MP service environment.

### Custom schemes

There are two mechanisms, and both matter to the helper.

1. **`custom_color_scheme.json`** (single scheme, shown as "Custom"):
   - A flat object with exactly the five keys, each `^#[0-9A-Fa-f]{6}$` (`src/AppCore.cpp` lines 363–399).
   - If `color_scheme == "Custom"` and the file is missing or invalid, the app **rewrites the config to "Video 1"** at startup (`Main.qml` lines 134–136).
2. **`custom_color_schemes.json`** (named schemes):
   - Shaped `{ "Name": { five keys }, ... }`. Names are 3–28 characters (`src/AppCore.cpp` lines 401–431; `Main.qml` lines 115–124).
   - This is the form the wiki "Customizations" page documents.
   - **A custom scheme can reuse a built-in name** (e.g. "Video 1") and then **overrides the built-in palette** (`Main.qml` lines 116–122).

**Consequence:** "is the name in our built-in list?" isn't enough. The helper must also check that the name is not defined in `custom_color_schemes.json`. If it is, the app is showing a user palette, so we use the default splash (D8).

## How config.json is saved (resolves U6's premise)

- `AppCore::saveConfig` (`src/AppCore.cpp` lines 68–75) writes in place: `QFile::open(WriteOnly)`, which truncates, then `write()`. It doesn't use `QSaveFile` and doesn't rename. No `QSaveFile` appears anywhere in `src/`.
- **Every** setting change rewrites the whole file, not only theme changes.

**Implications:**
- A `.path` unit on the file itself works; no directory watch is needed for renames.
- Prefer `PathChanged=`, which fires on close-after-write, over `PathModified=`, which can fire mid-write.
- The helper must tolerate partial or invalid JSON with a short retry. It must also compare the resolved splash and do nothing if it is unchanged.
- Still needs hardware confirmation.

## Scripts module (answers open question 3)

From the wiki "Module: Scripts", `ScriptsBackend.cpp` and `ScriptLauncher.cpp`.

**Location and discovery:**
- Scripts live in `<dataRoot>/user_scripts/` (`~/.local/share/240-MP/user_scripts`).
- This can be overridden by `modules["com.240mp.scripts"].scripts_directory` in `config.json`.
- Every `*.sh` file is discovered by directory scan. There is no registration in `config.json`.
- The module is **disabled by default** (`modules/scripts/manifest.json`).

**Sidecar file:**
- An optional `<basename>.txt` sidecar holds `key = value` lines.
- Keys: `name`, `mode` (`console` | `takeover`), `favorite`, `confirm`, `args`, `wait` (`pgroup` | `child`), `tty`.
- A stub sidecar is auto-written if missing.

**Modes:**
- `console`: output is streamed into the UI.
- `takeover`: does a VT switch and DRM handoff via `DisplayHandoff`.

**Execution:**
- Runs **as the 240-MP user**, not root.
- Executed directly if the +x bit is set, otherwise via `/bin/sh`. Started with `setsid()`.
- Env vars set: `APP_ROOT`, `DATA_ROOT`, `MP240_MODE`, `MP240_VT`.

**Privileges:** there is no sudo handling. Wrappers calling our root helper would need `sudo -n`. That works with Pi OS's default passwordless sudo for the first user, but we can't rely on it. A narrow sudoers rule, or a systemd unit the user can start, is cleaner (TBD).

**Service unit facts** (`scripts/install.sh` lines 195–219):
- `User=${SERVICE_USER}` (default `pi`).
- `SupplementaryGroups=tty video input`.
- `AmbientCapabilities=CAP_SYS_TTY_CONFIG`.

**Minimal example:**

`user_scripts/apply-boot-splash.sh` plus `user_scripts/apply-boot-splash.txt`:
```
name = Apply Boot Splash
mode = console
```

## Visual continuity

- The window background is `surfaceColor` (`Main.qml` line 22). Splash art should use the theme's `surface` as its background.
- **Main screen** (`views/ModuleList.qml` lines 30–35; `views/Components/AppBar.qml` lines 8–44):
  - An AppBar sits at 12.5% of screen width from the left and 12.5% of screen height from the top.
  - It holds `assets/images/logo.svg` at 5% of screen height, **tinted `accentColor`**.
  - Next to it is the text "240-MP" in `primaryColor`, VCR OSD Mono font, also 5% of screen height.
  - Footer: `tertiaryColor`. Selected row: `accentColor` with `surfaceColor` text.
- A splash that draws the logo in `accent` on `surface` matches the app's own branding colours.

## License and assets (partly resolves U10)

**License:**
- 240-MP is **GPL-3.0**: the LICENSE text, GitHub's `spdx_id`, and the README.
- `-only` vs `-or-later` is not stated, and there are no per-file headers.

**Logo and art:**
- There is no separate license or trademark statement for logos or art.
- Separately licensed fonts: `assets/fonts/LICENSE-vcr-osd-mono.txt` and `LICENSE-unifont.txt` (OFL 1.1).
- **Logo:** `assets/images/logo.svg`, a 44x24 viewBox, single-path pixel glyph.
- Other copies: `packaging/linux/240-mp.png`, `packaging/macos/240-mp.icns` and `packaging/macos/240-mp.icon/Assets/logo.svg`. Each module also has its own `logo.svg`.

**Inferred:**
- The logo falls under the repo's GPL-3.0.
- Redistributing it (or TGAs derived from it) is simplest if this project is also GPL-3.0.
- Asking the maintainer is still courteous, given how discussion #131 and #210 went.
- If we render the "240-MP" text, the VCR OSD Mono font license applies (not yet read).

## Still open

- **Discussion #210:** the maintainer's reasoning for removing the splash. It may mention hardware issues.
- **Sudo:** whether `sudo -n` works from a script launched by the service user in practice.
- **`.path` timing:** actual trigger timing on device.
- **Font license:** the VCR OSD Mono license, if we render text.
