# Hardware test kit (Pi 3B+ and Pi 4)

Before we write the real installer, this kit answers the open hardware questions in `docs/PLAN.md` (U1, U2, U4, U9, U11, U12, U13). It applies **one** boot configuration ("profile") at a time and saves logs after each boot. When it asks, you note what you saw on screen.

**How it stays safe:** risky profiles are tested through Raspberry Pi **tryboot**. The test settings go into `tryboot.txt` and `splashkit-cmdline.txt`, and the normal `cmdline.txt` and `config.txt` are never touched. A `reboot '0 tryboot'` uses the test files for that **one** boot only. If the Pi hangs, unplugging and replugging the power brings the normal boot back. The first test checks that tryboot actually works on the 3B+. Until it passes, the kit refuses risky profiles.

## Before you start

- An **SD card reader** for another computer, in case something goes wrong anyway.
- **SSH access** to the Pi. 240-MP occupies the screen, so you run the kit over SSH.
- **`auto_initramfs=1` in `config.txt`.** The splash images live in the initramfs, so without it they never load, and `preflight`/`setup` refuse to continue. If you have to add it:
  1. Add `auto_initramfs=1` to `/boot/firmware/config.txt`.
  2. Run `sudo update-initramfs -u -k all`, so the initramfs matches the running kernel.
  3. Reboot once and check the Pi still boots normally.
  4. Only then run `setup`, so the backup and the baseline both include the change.
- For composite tests, **unplug HDMI**. A Pi 3B+ only drives composite when nothing is on HDMI.

## Commands

All commands run on the Pi, from the kit directory, as root.

| Command | What it does |
|---|---|
| `sudo ./splashkit.py preflight` | Checks the Pi and changes nothing |
| `sudo ./splashkit.py setup` | Backs up `cmdline.txt` and `config.txt` to `/boot/firmware/splashkit-backup/` (with `RECOVERY.txt`), installs the test images A, B and C, adds an initramfs hook, rebuilds the initramfs, and installs the redraw service. Safe to run again; it keeps the first backup |
| `./splashkit.py profiles` | Lists the test profiles |
| `sudo ./splashkit.py try PROFILE [--image NAME] [--reboot]` | Stages a profile for one tryboot boot. `--image` swaps in an image installed with `setup --extra-images` |
| `sudo ./splashkit.py collect` | After a boot: records which profile booted, saves logs and asks what you saw |
| `sudo ./splashkit.py status` | Shows what's staged, applied and booted |
| `sudo ./splashkit.py restore` | Puts the original boot files back and removes the tryboot files |
| `sudo ./splashkit.py apply PROFILE` | Writes a profile into the **normal** boot files. Persistent; only needed if tryboot doesn't work |
| `sudo ./splashkit.py teardown` | `restore`, then removes the images, hook and backups and rebuilds the initramfs |

Every profile is built from the original files saved by `setup`, so profiles never stack on each other.

## Procedure

### 1. Copy the kit to the Pi

From this repo on your computer (replace the user and host):

```
scp -r hwtest pi@240mp.local:~/
ssh pi@240mp.local
cd ~/hwtest
```

### 2. Check, set up and record a baseline

```
sudo ./splashkit.py preflight
sudo ./splashkit.py setup
sudo reboot
```

After the Pi is back up, log in again over SSH and run:

```
cd ~/hwtest && sudo ./splashkit.py collect --label baseline
```

`setup` doesn't change how the Pi boots, so the baseline boot should look exactly as before.

### 3. U12: does tryboot work?

```
sudo ./splashkit.py try tryboot-check --reboot
# ...after it's back up:
sudo ./splashkit.py collect
```

**Nothing on screen changes** for this profile: it boots exactly like normal. The proof is a marker in `/proc/cmdline` that only the tryboot cmdline contains. `collect` should print **"U12 PASS"**. Then confirm that tryboot only lasts one boot:

```
sudo reboot
# ...after it's back up:
sudo ./splashkit.py collect --label after-tryboot     # expect: normal configuration
```

If `collect` says the Pi "used the normal files", **stop here** and send me the results. Without tryboot, the risky tests need a different plan.

### 4. U11 and U1: which console setup hangs, and does the splash draw?

For each profile below, in this order: run `try` with `--reboot`, watch the screen, then `collect` once the Pi is back up.

1. `splash-tty1`: keeps `console=tty1`, so it can't hang.
2. `serial-uart`: expected to show a clean splash A.
3. `serial-tty3`.
4. `serial-only`: **expected to hang.** Wait about 2 minutes. If it's stuck, unplug and replug the power. Then run `collect` anyway: it records that the profile didn't boot, and your answers about what was on screen.

### 4b. U14: redraw the splash after the handover

The kernel's splash disappears when the `vc4` driver takes over the screen, about 19 s after power-on. The `serial-uart-redraw` profile turns on a small service (installed by `setup`) that waits for that handover and draws the same image again.

If you copied an updated kit to the Pi, **run `sudo ./splashkit.py setup` again first**. It installs the service and keeps your original backup. Then:

```
sudo ./splashkit.py try serial-uart-redraw --reboot
# ...after it's back up:
sudo ./splashkit.py collect
```

Watch for: splash A, a flicker at the handover (how long?), then splash A again until 240-MP starts. Is anything drawn over it in between? The service only runs when the cmdline has `splashkit.redraw=1`, so normal boots never run it. Its log, with uptime stamps, ends up in `redraw.txt` in the results.

### 5. U2, U4 and U13: switching images, placement and size

Run `serial-uart-b` (should show B in amber) and `serial-uart-c` (should show the smaller C in green). In the questions, note centering, cropping (is the border visible all round?) and orientation ("TOP" should be top-left).

If `serial-uart` didn't give a clean splash in step 4, skip this step. Tell me which profile worked best and I'll make B and C variants of it.

### 6. U9: how much text can be hidden?

Run `serial-uart-loglevel4` and `serial-uart-quiet` (both expected to show no splash), then `serial-uart-quiet-userspace`.

### 7. Composite with HDMI plugged in

Plug HDMI in and repeat `serial-uart` once. Note which screen shows what.

For a real HDMI setup (240-MP's Option 2 config), see [HDMI tests](#hdmi-tests-240-mps-option-2-config) below.

### 8. Finish

```
sudo ./splashkit.py restore       # back to the normal boot files
sudo ./splashkit.py teardown      # optional: also remove images, hook and backups
```

Copy the results to your computer, into this repo's `scratch/` directory (git ignores it):

```
scp 'pi@240mp.local:splashkit-results/*.tar.gz' scratch/
```

## Testing real splash images

To see the images from `tools/build_assets.py` on the CRT instead of the test images A, B and C:

1. On your computer, build the images and copy them and the kit to the Pi:

   ```
   python3 tools/build_assets.py
   scp -r dist/splash pi@240mp.local:~/splash-images
   scp -r hwtest pi@240mp.local:~/
   ```

2. On the Pi, install them. This also refreshes the redraw service, and it keeps your original backup:

   ```
   cd ~/hwtest
   sudo ./splashkit.py setup --extra-images ~/splash-images
   ```

   They're installed as `splashkit-<name>`, e.g. `splashkit-240mp-video-1.tga`, and `teardown` removes them with the rest.

3. Boot any profile with a real image using `--image`. The `candidate` profile is the likeliest product configuration: serial console only, `quiet`, quieter systemd and udev, and the redraw after the handover.

   ```
   sudo ./splashkit.py try candidate --image 240mp-video-1.tga --reboot
   # ...after it's back up:
   sudo ./splashkit.py collect
   ```

   Other images to try: `240mp-default.tga` (the fallback), `240mp-amber.tga`, `240mp-t-120.tga` and so on. The name of the image you used is in `proc-cmdline.txt` in the results.

The splash doesn't have to match 240-MP's current theme for this test. Choosing the matching image automatically is the sync helper's job, which isn't built yet.

All the images together add about 9 MB (uncompressed) to the initramfs. Compare the kernel boot time with earlier runs: it's a first data point for U13.

## HDMI tests (240-MP's Option 2 config)

These answer U1, U4, U13 and U14 for HDMI: does the splash fill a modern TV, what happens at the `vc4` handover, and does a full set of 1080p images slow the boot? The `hdmi-*` profiles add the HDMI lines from 240-MP's "Option 2: HDMI" config (`hdmi_force_hotplug=1`, `display_auto_detect=1`, plus `enable_tvout=0`) to the end of `tryboot.txt`, for one boot only. Your normal composite `config.txt` isn't touched.

The kit has two HDMI test images: **D** (1920x1080, blue) fills a 1080p screen, and **E** (1280x720, amber) is smaller, to see where the kernel puts an image that doesn't fill the screen. Both have a box in the bottom-right corner that is exactly square in pixels. On a correctly set up TV it looks square.

### Before you start

- **Uninstall the splash screen** first, then reboot. Its services and cmdline settings would mix with the tests, so `preflight` and `setup` refuse to run while it's installed. You'll reinstall it at the end.

  ```
  sudo 240mp-splash-install --uninstall
  sudo reboot
  ```

- **Connect the HDMI TV.** A Pi 3B+ uses HDMI whenever a screen is connected there, so composite will stay dark. The CRT can stay plugged in.
- **Note your TV's picture-size setting** ("Just Scan", "Screen Fit", "Full Pixel", "16:9", ...), but leave it as it is for now. Most people won't change theirs, so the defaults are what we need to see.
- Leave 240-MP's theme alone during the tests. The splash doesn't follow the theme while the product is uninstalled.

### H1. On your computer: build real HDMI images and copy everything over

The images are 1920x1080 with square pixels. They're renamed `hdmi-…` so they don't overwrite the composite images if those are still installed from earlier tests. They're the same images the HDMI install uses.

```
python3 tools/build_assets.py --output hdmi --out scratch/hdmi-build --no-preview
mkdir -p scratch/hdmi-images
for f in scratch/hdmi-build/splash-hdmi/*.tga; do cp "$f" "scratch/hdmi-images/hdmi-$(basename "$f")"; done
scp -r hwtest pi@240mp.local:~/
scp -r scratch/hdmi-images pi@240mp.local:~/splash-images-hdmi
```

### H2. On the Pi: set up and record an HDMI baseline

`--new-baseline` adopts the boot files as they are now, after the uninstall. If an old backup from earlier tests is there, it's moved aside, so the tests never bring back old settings. **Don't run `restore` before this step**: that would write the old backup back.

```
cd ~/hwtest
sudo ./splashkit.py setup --new-baseline
sudo ./splashkit.py status
sudo reboot
# ...after it's back up:
cd ~/hwtest && sudo ./splashkit.py collect --label hdmi-baseline
```

The baseline boot is a normal boot on the TV, with boot text and no splash. It records the TV's modes and the normal boot time. If `status` shows `tryboot confirmed: False` (for example because the kit was torn down earlier), first confirm tryboot as in [step 3 of the main procedure](#3-u12-does-tryboot-work): `try tryboot-check --reboot`, then `collect`, which should print "U12 PASS".

### H3. The HDMI runs

One run at a time: `try` with `--reboot`, watch the TV from power-on until 240-MP is running, then `collect` once the Pi is back up. Give runs of the same profile their own `--label`:

```
sudo ./splashkit.py try hdmi-noredraw --reboot
# ...after it's back up:
cd ~/hwtest && sudo ./splashkit.py collect

sudo ./splashkit.py try hdmi-candidate --reboot
# ...after it's back up:
cd ~/hwtest && sudo ./splashkit.py collect

sudo ./splashkit.py try hdmi-candidate --image splashkit-e.tga --reboot
# ...after it's back up:
cd ~/hwtest && sudo ./splashkit.py collect --label hdmi-candidate-e
```

The redraw saves read-backs of the framebuffer (after the handover, after the first and last redraws, and about 8 s later) to `/run/splashkit-redraw/`, and `collect` copies them to `fb-snapshots/` in the results. They show whether the image was really in the framebuffer when the screen looked black.

What to watch for:
- **When the splash appears** (seconds after power-on), and whether it fills the screen or has a border around it, and what color the border is.
- **The edge:** is the thin border round the image visible on all four sides, or does the TV cut it off (overscan)?
- **The square box:** does it look square?
- **The handover**, about 15 s in. Does the TV go black, show "No signal" or a resolution banner, or re-sync? For how long? With `hdmi-noredraw`, what's left on screen afterwards? With `hdmi-candidate`, does the splash come back?
- **Any text** at any point.

Optional: `--image splashkit-a.tga` shows the 720x480 composite test image on HDMI, for a direct comparison with the earlier "HDMI plugged in" result.

### H4. Real images and boot time

Adding all 9 HDMI images grows the initramfs by about 56 MB before compression. This run shows whether that slows the boot (U13).

```
sudo ./splashkit.py setup --extra-images ~/splash-images-hdmi
sudo ./splashkit.py try hdmi-candidate --image hdmi-240mp-video-1.tga --reboot
# ...after it's back up:
sudo ./splashkit.py collect
```

Try one or two other themes if you like, for example `hdmi-240mp-amber.tga` or `hdmi-240mp-default.tga`. `collect` saves the boot times (`systemd-analyze.txt`) and the initramfs size, so they can be compared with the runs in step H3.

### H5. Finish and reinstall the splash

```
sudo ./splashkit.py teardown
```

This puts back the boot files adopted in step H2 and removes the test images, hook and redraw service. Copy the results to your computer:

```
scp 'pi@240mp.local:splashkit-results/*.tar.gz' scratch/
```

Then reinstall the splash screen with the install command from the main README, and reboot. Unplug HDMI again before going back to composite.

## Changing config.txt or cmdline.txt yourself

Every profile is built from the backup `setup` made, and `restore` writes that backup back. A hand edit is therefore **ignored by `try` and undone by `restore`**, unless you adopt it as the new baseline:

```
sudo ./splashkit.py restore              # make sure no profile is applied
sudo nano /boot/firmware/config.txt      # your change
sudo reboot                              # check it boots normally with the change
sudo ./splashkit.py setup --new-baseline
sudo ./splashkit.py collect --label baseline-<what-changed>
```

The old backup is kept in `splashkit-backup/previous-<date>/`.

## If something goes wrong

- **Hang during a `try` boot:** unplug and replug the power. The normal files are untouched.
- **Hang after `apply`, or tryboot didn't take over:** put the SD card in another computer and open the boot partition. Follow `splashkit-backup/RECOVERY.txt`: copy the two backed-up files over `cmdline.txt` and `config.txt`, and delete `tryboot.txt` and `splashkit-cmdline.txt`.
- **Booted, but the screen is blank or wrong:** SSH in and run `sudo ./splashkit.py restore`, then `sudo reboot`.

## Notes

- Every generated cmdline gets `splashkit.profile=<id>` and `splashkit.via=<tryboot|direct>`. These do nothing in the kernel; `collect` reads them from `/proc/cmdline` to learn what actually booted.
- `enable_uart=1` (used by the `serial-uart*` profiles) also fixes the 3B+'s core clock and moves Bluetooth to the mini UART. That's harmless for these tests, but worth knowing.
- The images are 24-bit TGAs drawn by `make_test_tgas.py`, with no ImageMagick needed. Rows are stored top to bottom, which should match what the kernel expects. If "TOP" appears at the bottom, the kernel reads them the other way, and we'll know to flip the real images.
- Developer tests (no Pi needed): `python3 -m unittest discover -s hwtest/tests -v`.
