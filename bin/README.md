# `bin/`

Three programs, all Python 3 standard library only, installed to `/opt/240mp-splash/`:
- `240mp-splash-sync` picks the splash for the next boot.
- `240mp-splash-redraw` keeps it on screen during this boot.
- `240mp-splash-install` installs, checks and removes everything; `install.sh` in the repo root runs it.

## `240mp-splash-sync`

Makes the next boot show the splash that matches 240-MP's current colour scheme. To do that, it changes the `fullscreen_logo_name=` setting in `/boot/firmware/cmdline.txt`, and nothing else. The design is in `docs/PLAN.md` sections 6.4 and 7. The program's own help is at the top of `240mp-splash-sync`.

| Command | What it does |
|---|---|
| `sudo 240mp-splash-sync` | Sync now. Writes only if the image changes |
| `240mp-splash-sync --dry-run` | Shows what a sync would do, and changes nothing |
| `240mp-splash-sync --status` | Shows the last decision and why, what a sync would pick now, and whether the image in `cmdline.txt` is in each initramfs. The fallback splash tells users to run this |
| `sudo 240mp-splash-sync --refresh-manifest` | Re-checks which images each initramfs holds. Run it after `update-initramfs` |

### How it picks the image

| Situation | Splash |
|---|---|
| A built-in theme name, matched exactly (case-sensitive) | That theme's image |
| No `config.json`, no `color_scheme`, `Custom`, or a valid scheme from `custom_color_schemes.json` (custom schemes can reuse built-in names) | Video 1 |
| `config.json` still unreadable or invalid after 5 tries, an unknown name, 240-MP not installed, or an internal error | The fallback (`240mp-default.tga`) |
| The chosen image isn't in every initramfs | The fallback. If the fallback isn't there either, nothing changes and the run fails |

**What it never does:**
- write an image name that isn't in the initramfs;
- add or remove any other `cmdline.txt` token;
- write when nothing changed;
- write when `cmdline.txt` has more than one line, no `fullscreen_logo_name=` (the splash isn't enabled), or more than one.

Writes are atomic: the new file goes to a temp file and is then renamed into place. The helper then reads the file back, and puts the original back if it doesn't match.

### Files

| Path | What |
|---|---|
| `/opt/240mp-splash/240mp-splash-sync`, `themes.json` | The program |
| `/etc/240mp-splash/splash.conf` | Settings, written by the installer (see below) |
| `/var/lib/240mp-splash/status.json` | The last decision and the 10 before it, each with what started it (`shutdown`, `path`, `timer`, `manual`). `--status` reads it |
| `/var/lib/240mp-splash/initramfs.json` | Which images each initramfs holds. Rebuilt automatically when an initramfs file changes |

`splash.conf`:

```
# 240-MP's data folder (the 240-MP user's ~/.local/share/240-MP, or DATA_ROOT)
data_dir = /home/pi/.local/share/240-MP
# Testing with hwtest/ only: the kit installs images as splashkit-<name>
#image_prefix = splashkit-
```

### Tests

```
python3 -m unittest discover -s bin/tests
```

The sync tests run against a fake root (`SPLASH_ROOT`) with a fake `lsinitramfs`. The redraw tests use a fake framebuffer, sysfs and debugfs.

### Testing by hand on the Pi (before the installer exists)

This uses the hardware kit's real images, which are already installed as `splashkit-240mp-*.tga`. Step 1 changes the Pi's **normal** boot files, not just a tryboot. It's the `candidate` configuration already proven on the 3B+, and `sudo ./splashkit.py restore` undoes it.

1. Enable the splash in the normal boot files:
   ```
   cd ~/hwtest
   sudo ./splashkit.py apply candidate --image 240mp-video-1.tga --force
   ```
2. Copy `bin/240mp-splash-sync` and `themes/themes.json` from the dev machine to the Pi, then install them:
   ```
   sudo install -D -m 755 240mp-splash-sync /opt/240mp-splash/240mp-splash-sync
   sudo install -D -m 644 themes.json /opt/240mp-splash/themes.json
   systemctl show -p User -p Environment 240mp.service   # the 240-MP user, and any DATA_ROOT
   sudo mkdir -p /etc/240mp-splash
   printf 'data_dir = /home/thedoteater/.local/share/240-MP\nimage_prefix = splashkit-\n' \
     | sudo tee /etc/240mp-splash/splash.conf
   sudo /opt/240mp-splash/240mp-splash-sync --refresh-manifest
   ```
   (Use the real user name in `data_dir` if it isn't `pi`.)
3. Run `/opt/240mp-splash/240mp-splash-sync --status`, then `--dry-run`, then `sudo /opt/240mp-splash/240mp-splash-sync`.
4. Change the theme in 240-MP's settings and quit 240-MP. Then run the sync, check `cat /boot/firmware/cmdline.txt`, reboot, and check that the splash matches. Repeat for a few themes.
5. Edge cases:
   - **Missing config:** move `config.json` away. Expect Video 1.
   - **Unknown theme:** set `color_scheme` to an unknown name by hand. Expect the fallback, and `--status` should explain why.
   - **Custom scheme:** add one to `custom_color_schemes.json`. Expect Video 1.
6. U5 spot-check: `grep color_scheme ~/.local/share/240-MP/config.json` after picking each theme, to confirm 240-MP writes exactly the names in `themes.json`.
7. When finished: `cd ~/hwtest && sudo ./splashkit.py restore`. You can also remove the helper with `sudo rm -r /opt/240mp-splash /etc/240mp-splash /var/lib/240mp-splash`.


Are we going to have to run `240mp-splash-sync --refresh-manifest` manually with each theme change or can we automate this?

## `240mp-splash-redraw`

Run at boot by `systemd/240mp-splash-redraw.service`, only when the cmdline has `fullscreen_logo=1`. It's the product version of the kit's `splashkit_redraw.py`, with the same drawing code.

**What it does:**
1. Reads the image from `fullscreen_logo_name=` in `/proc/cmdline`, and converts it in advance.
2. Waits for the vc4 handover (`fb0` becomes `vc4drmfb`). Then it draws the image, and again at +0.05 … +4 s.
3. Watches debugfs `dri/*/state` and `dri/*/clients`. Once a userspace program holds the display (DRM master) **and** the plane that showed the splash shows something else, it waits a second (`--blank-delay`), checks the splash is still replaced, then fills `/dev/fb0` with black and exits.
   - A new framebuffer on another plane doesn't count. On the 3B+, 240-MP's first frames appear on an overlay plane above the splash, about 1.5 s before it replaces the splash's plane. Blanking in between caused a black gap (2026-12-14).
   - If 240-MP never replaces the splash's plane, the service doesn't blank, and the splash can return on exit as before.
   - The black write is invisible while 240-MP is on screen.
   - It stops the splash coming back when 240-MP exits, and leaves nothing stale for a warm reboot (I3 and I1 in `docs/HARDWARE-RESULTS.md`).
   - If debugfs can't be read, or nothing takes over within 10 minutes, it leaves the splash alone.

**Options for testing:** `--no-blank`, `--watch-timeout SECONDS`, and the path overrides (`--cmdline`, `--fb`, `--sysfs`, `--debugfs`).

### Testing by hand on the Pi

This assumes the sync helper hand test above is still in place (`candidate` applied, files in `/opt/240mp-splash/`). The kit's own redraw service is disabled so it doesn't run alongside ours. (`systemctl mask` doesn't work here: the kit's unit file is in `/etc/systemd/system`.)

1. Copy `bin/240mp-splash-redraw` and `systemd/240mp-splash-redraw.service` to the Pi, then:
   ```
   sudo install -D -m 755 240mp-splash-redraw /opt/240mp-splash/240mp-splash-redraw
   sudo install -m 644 240mp-splash-redraw.service /etc/systemd/system/
   sudo systemctl disable splashkit-redraw.service
   sudo systemctl daemon-reload
   sudo systemctl enable 240mp-splash-redraw.service
   ```
2. Reboot and watch. The splash should look exactly as before: back after the handover, and on screen until 240-MP's first frame, with **no black gap** before 240-MP appears.
3. Run `journalctl -b -u 240mp-splash-redraw --no-pager` and check for "splash is on: …" and then "240-MP is on screen; console framebuffer blanked". The "screen: …" lines trace every change in what each plane shows, up to 40 of them.
4. Use Quit → Exit to Terminal. Expect the terminal on black, with no splash.
5. Reboot over SSH. Expect a black shutdown with no splash, and a normal splash on the next boot.
6. **Control run** (to tell our gap from 240-MP's own start-up): turn blanking off, reboot several times, then turn it back on.
   ```
   sudo mkdir -p /etc/systemd/system/240mp-splash-redraw.service.d
   printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 -I /opt/240mp-splash/240mp-splash-redraw --no-blank\n' \
     | sudo tee /etc/systemd/system/240mp-splash-redraw.service.d/no-blank.conf
   sudo systemctl daemon-reload
   # ... reboots ...
   sudo rm -r /etc/systemd/system/240mp-splash-redraw.service.d && sudo systemctl daemon-reload
   ```
7. To undo:
   ```
   sudo systemctl disable --now 240mp-splash-redraw.service
   sudo rm /etc/systemd/system/240mp-splash-redraw.service
   sudo systemctl enable splashkit-redraw.service
   sudo systemctl daemon-reload
   ```

## `240mp-splash-install`

Run through `install.sh` in the repo root: `sudo ./install.sh [options]`. Once installed, it's also on the PATH, along with `240mp-splash-sync`. The design is in `docs/PLAN.md` section 6.6 and decisions D22–D23.

| Command | What it does |
|---|---|
| `sudo ./install.sh` | Install, or update an existing install |
| `sudo 240mp-splash-install --status` | `installed`, `trial pending`, `trial didn't take`, or `failed`, with details |
| `sudo 240mp-splash-install --uninstall` | Remove everything, and put back the boot settings |

**Options:**
- `--yes`: answer yes to the questions.
- `--no-reboot`: stage the trial boot, but don't offer to reboot.
- `--user NAME`: the user 240-MP runs as, if `240mp.service` doesn't say.
- `--force`: install even if 240-MP isn't found.
- `--images DIR`: where the built images are (default `dist/splash`).
- `--source DIR`: the folder to install from.

### What an install does

1. **Checks, before changing anything:**
   - running as root;
   - `cmdline.txt` and `config.txt` exist;
   - the kit's settings aren't applied;
   - no foreign `tryboot.txt`;
   - 240-MP is installed;
   - Plymouth isn't;
   - `update-initramfs`, `lsinitramfs` and `systemctl` exist;
   - the 240-MP user and data folder can be found, from `User=` and `DATA_ROOT` in `240mp.service`.

   It also checks that all 9 images are valid TGAs, and match `SHA256SUMS` if that file is present.
2. **`config.txt`:** if `auto_initramfs=1` or `enable_uart=1` isn't set for every Pi (before any section, or under `[all]`), it explains why each is needed and asks. A "no" stops the install with nothing changed.
3. **Files:**
   - programs and `themes.json` → `/opt/240mp-splash/`, with links in `/usr/local/bin`;
   - `splash.conf`;
   - images → `/lib/firmware`;
   - the hook → `/etc/initramfs-tools/hooks/240mp-splash`;
   - the units, with the path unit filled in.

   Then it enables the units.
4. **Initramfs:** `update-initramfs -u -k all`, then a check that an initramfs matches the running kernel, then `240mp-splash-sync --refresh-manifest`.
5. **Trial boot (D22):**
   - It backs up `cmdline.txt` and `config.txt` once, to `/boot/firmware/240mp-splash-backup/`, with a `RECOVERY.txt`.
   - It writes `240mp-splash-cmdline.txt` (the splash settings plus `240mp_splash.trial=<id>`) and `tryboot.txt` (a full copy of `config.txt`, our lines, and `cmdline=`).
   - It offers `reboot '0 tryboot'`.
6. **On the trial boot:** `240mp-splash-promote.service` (`--promote`) sees the marker. It writes the settings into the real `cmdline.txt` (and our block into `config.txt`), deletes the trial files, and runs a sync.

**The cmdline settings** are the hardware-tested `candidate` set:
- removes `console=tty*` and `loglevel=`;
- keeps (or adds) `console=serial0,115200`;
- adds `quiet systemd.show_status=false rd.systemd.show_status=false udev.log_level=3 fullscreen_logo=1 fullscreen_logo_name=… vt.global_cursor_default=0`.

**Re-running** on an installed Pi updates the files and the initramfs. It only stages another trial if the boot settings are missing.

**Uninstall:**
- removes the trial files, our `cmdline.txt` tokens and our `config.txt` block;
- puts back the tokens it removed, compared with the backup;
- keeps any other changes made to `cmdline.txt` since;
- removes the units, files, images and hook, then rebuilds the initramfs.

### Testing by hand on the Pi

**1. Clean slate.** This undoes the earlier hand tests. On the Pi, with a copy of this repository (see step 2):
```
cd ~/hwtest && sudo ./splashkit.py teardown        # kit: boot files back, kit files gone
cd ~/240mp-splash-screen && sudo ./install.sh --uninstall --yes   # our hand-installed files
```
- Both rebuild the initramfs, so allow a few minutes.
- `cat /boot/firmware/cmdline.txt` should now show `console=tty1` and no splash tokens.
- The kit's backup is from before your hand edits, so `auto_initramfs=1` may be gone again. If it is, step 3 tests the question about it.

**2. Copy the repository to the Pi**, including the built images (`dist/` isn't in git). For example, from the dev machine (with your Pi's user and address):
```
python3 tools/build_assets.py
rsync -a --delete --exclude .git --exclude scratch ./ <user>@<pi>:240mp-splash-screen/
```

**3. Install:** `cd ~/240mp-splash-screen && sudo ./install.sh`.
- Answer the question(s) if asked.
- Let it reboot into the trial.
- Expect the splash, then 240-MP.

**4. After the trial boot:**
- `sudo 240mp-splash-install --status` should say `installed`.
- `cat /boot/firmware/cmdline.txt` should have the splash settings and no `240mp_splash.trial`.
- `ls /boot/firmware/tryboot.txt` should be gone.
- `240mp-splash-sync --status` should work from any folder.
- If you were asked about `config.txt` lines, they should now be in `config.txt` under the `240mp-splash-screen` marker.

**5. Normal use:** reboot normally, change the theme, and reboot. The splash should follow the theme.

**6. Re-run:** `sudo ./install.sh` should end with "no reboot needed".

**7. A trial that doesn't happen:**
1. Uninstall: `sudo 240mp-splash-install --uninstall` (there's no separate uninstall script).
2. Run `sudo ./install.sh --no-reboot`.
3. Reboot with a plain `sudo reboot` instead of the tryboot one.
4. `sudo 240mp-splash-install --status` should say `trial didn't take`, and `cmdline.txt` should be unchanged.
5. Run `sudo ./install.sh` again to finish.

**8. Uninstall:**
1. Run `sudo 240mp-splash-install --uninstall`, then reboot.
2. Expect normal boot text, with `console=tty1` back and our `config.txt` lines gone.
3. Reinstall afterwards to keep using it.
