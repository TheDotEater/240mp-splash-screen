# Hardware test results

Results from the `hwtest/` kit. Raw logs stay out of git (in `scratch/`); this file keeps the findings.

## Pi 3B+, 2026-12-12

**Setup:**
- **Hardware and software:** Raspberry Pi 3 Model B Plus Rev 1.3, Debian 13 (Trixie), kernel `6.18.60+rpt-rpi-v8`, firmware 2026-09-14 (`a869839`).
- **Display:** composite NTSC on a CRT, HDMI unplugged. `vc4-fkms-v3d`, `disable_overscan=1`.
- **Config:** the existing `config.txt` already had `enable_uart=1`. `auto_initramfs=1` was missing and was added before testing.
- **Boot command line:** the original `cmdline.txt` had `console=serial0,115200 console=tty1` and no `loglevel=` or `quiet`.

**Kit:** every test booted via tryboot, with test image A (720x480, Video 1 colours).

| Run | Consoles in effect | What was on screen | Boot |
|---|---|---|---|
| baseline | `ttyS0`, `tty1` | Normal boot text | 5.7 s kernel + 24.1 s userspace |
| tryboot-check | same | Normal (by design) | Test cmdline used: **U12 pass** |
| after-tryboot (plain reboot) | same | Normal | Normal cmdline used: **tryboot is one-shot** |
| splash-tty1 | `ttyS0`, `tty1` (primary) | ~8–10 s black, **splash A** with ~5 lines of text at the bottom for ~15 s, then normal boot text ~12 s, then 240-MP | OK |
| serial-uart | `ttyS0` only | ~5 s black, **clean splash A** for ~12–15 s, then **black ~15 s**, then 240-MP | OK (5.7 + 24.9 s) |
| serial-tty3 | `tty3` only (UART forced off) | ~8 s black, splash A, then text on black until 240-MP (content not recorded) | OK, **kernel 4.3 s** |
| serial-only | **none** (UART forced off, no tty) | Splash A, then **hung indefinitely**; power cycle recovered it | **Hang** |
| serial-uart-redraw | `ttyS0` only, plus the redraw service | Splash A from ~5 s, **black ~1–2 s** at the handover, then splash A again until 240-MP; no text | OK (5.7 + 25.9 s) |
| serial-uart-redraw (fixed) | same, redraw prepared for 16 bpp in advance | Splash A from ~5 s, a **subtle flicker with a rolling effect** at the handover, then splash A until 240-MP. No colour difference visible. The splash also reappeared briefly at shutdown, in place of shutdown text | OK (5.6 + 25.8 s) |
| serial-uart-b | `ttyS0` only | **Splash B** (amber), no text, black after the handover | OK (5.7 + 25.2 s) |
| serial-uart-c | `ttyS0` only | **Splash C** (360x240) centred, the rest of the screen **filled green** (the image's border colour), no text | OK (5.8 + 25.4 s) |
| serial-uart-loglevel4 | — | Not tested: the boot used the normal files even though `try ... --reboot` was used. It failed safe: a normal boot | Missed |
| serial-uart-loglevel4 (re-run) | — | Same again: normal boot with text, normal files | **Missed again (2 of 2)** |
| serial-uart, **HDMI also plugged in** | `ttyS0` only | **Everything went to HDMI**: splash A on the HDMI screen, no text, 240-MP on HDMI. Composite got nothing. Framebuffer was 1920x1080 | OK (5.8 + 25.7 s) |
| candidate + `240mp-video-1.tga` (real image) | `ttyS0` only, `quiet`, quieter systemd/udev, redraw | Real Video 1 splash from ~5 s through to 240-MP, no text; "very seamless" | OK (4.4 + 25.2 s); redraw 30 ms after the handover |
| candidate + `240mp-default.tga` | same | The fallback splash, no text | OK (4.3 + 23.8 s); redraw 36 ms |
| candidate + `240mp-terminal.tga` | same | Terminal splash; "looks beautiful, very natural even with the handover". Shutdown showed the splash | OK (4.2 + 24.0 s); redraw 42 ms |
| serial-uart-quiet | `ttyS0` only, `quiet` | **Splash A** until the handover, then black; no text (scrolling text seen first was the previous boot's shutdown, which had `console=tty1`) | OK, **kernel 4.3 s** |
| serial-uart-quiet-userspace | `ttyS0` only, quieter systemd/udev | Splash A until the handover, then black; no text | OK (5.7 + 24.6 s) |

## Findings

1. **U1, the splash draws on Pi 3B+ composite:** yes, in every profile, including with `console=tty1` as the primary console (that contradicts one upstream report). At 720x480 the image was centred with the edge border visible all round, so nothing was cropped on this CRT.
2. **U11, the hang hypothesis: confirmed.**
   - With `enable_uart=0` the firmware passes `8250.nr_uarts=0`, so `console=serial0` (`ttyS0`) doesn't exist.
   - With `console=tty1` also removed, no console is left, and the boot hangs at the splash.
   - The same profile with the UART on (`serial-uart`) boots cleanly.
   - **So: never remove the last working console.** The installer must check that the remaining consoles actually exist.
3. **U12, tryboot works on the 3B+** for every profile except `serial-uart-loglevel4` (finding 13): it honours `cmdline=` in `tryboot.txt`, and a plain reboot afterwards returns to the normal files. Power-cycling out of the hung `serial-only` boot also returned to the normal files. Brick-safe first boot (Q10) is viable on the 3B+.
4. **New problem: the splash disappears when the DRM driver takes over.**
   - The fullscreen logo is drawn on the firmware framebuffer (`simple-framebuffer`, registered about 1.3 s after the kernel starts).
   - About 13.7–14.3 s after the kernel starts, systemd loads `vc4` (fkms), and the framebuffer switches to `vc4drmfb`. The logo isn't redrawn.
   - From then until 240-MP starts (~15 s), the screen shows black (`serial-uart`) or boot text (`splash-tty1`).
   - **The splash currently covers only about half the boot.**
5. **The serial console costs boot time:** the kernel took 4.3 s with only `tty3` against 5.7 s whenever `ttyS0` was a console. The likely cause is kernel messages written synchronously at 115200 baud. Not yet confirmed.
6. **Time to first image:** about 5–10 s of black after power-on (firmware, plus loading the 16 MB initramfs) before the splash appears.
7. **U13 (image size vs boot time) not measured yet:** the baseline was recorded after `setup`, so the test images were already in the initramfs for every run.
8. **U14, redrawing after the handover works.**
   - The service saw `fb0` become `vc4drmfb` 30 ms after the handover (uptime 14.95 → 14.98 s). The redrawn image then stayed, with no text, until 240-MP took over.
   - The 1.3 s black gap had a known cause: **`vc4drmfb` is 16 bpp (RGB565, stride 1440)**, while the firmware framebuffer is 32 bpp. The frame had been prepared for 32 bpp, and converting in Python on the 3B+ took 1.3 s.
   - Fixed in the kit: both depths are prepared in advance, the 16 bpp path is cached (~40x faster), and redraws repeat at +0.05/0.15/0.3 s.
   - **Re-test: first redraw 80 ms after the handover** (`vc4` takeover at 14.60 s, image drawn at 14.68 s). Only a subtle flicker remains.
   - The flicker has a **rolling effect**. The likely cause is the CRT losing vertical hold while `vc4` resets the composite signal; repeated draws write identical pixels and shouldn't show. If so, userspace can't avoid it. Unconfirmed.
   - RGB565 colours: no visible difference from the kernel's 32 bpp image on the CRT.
   - **Side effect:** the redrawn image stays in framebuffer memory, so it shows again at shutdown when 240-MP exits (no shutdown text with a serial-only console).

9. **U2, switching images by cmdline only: confirmed.** B and C showed when named by `fullscreen_logo_name=`, with no initramfs rebuild between runs.
10. **U4, smaller images:**
    - A 360x240 image is drawn centred at 1:1 (not scaled).
    - The kernel filled the rest of the 720x480 screen with green, the colour of C's edge border. That suggests it extends the image's edge colour; not yet confirmed.
    - For real splashes whose edges are the theme's `surface` colour, a smaller canvas should blend seamlessly. The redraw service fills with the image's corner pixel, which matches when the edges are uniform.
11. **U9, `quiet` does NOT suppress the splash on this kernel** (6.18.60): it contradicts raspberrypi/linux #7081, which predates it. `quiet` also cut kernel time from 5.7 s to 4.3 s, which supports finding 5. `loglevel=4` is still untested.
12. **Shutdown:** the splash showing at shutdown happens only on boots where the redraw ran. Otherwise shutdown is black, or text when `console=tty1` is a console.

13. **Open anomaly: `serial-uart-loglevel4` never booted (2 of 2), while all 11 other tryboot boots did.**
    - `quiet` sets the same console loglevel (4) as `loglevel=4`, and `serial-uart-quiet` booted with the splash. So a loglevel4 tryboot boot should also have shown the splash, but none appeared.
    - Either the tryboot boot never started, or it died very early and the Pi reset into the normal files (tryboot is one-shot).
    - Not explained by cmdline length (312 bytes, against 379 for the working quiet-userspace).
    - The journal isn't persistent on this Pi, so the hidden boot left no logs.
    - It failed safe. For the product: use `quiet`, not `loglevel=4`. Any tryboot-based install must check the marker before promoting settings.
14. **Composite with HDMI connected (step 7):** the firmware picks HDMI at power-on and composite gets nothing, for the splash and for 240-MP alike. That's how the Pi 3B+ selects its output, not something this project controls. On HDMI the framebuffer is 1920x1080, so the 720x480 test image is drawn small in the centre.

15. **Real images (built by `tools/build_assets.py`) work end to end** with the `candidate` profile: theme splashes and the fallback, aspect-corrected, legible on the CRT, with no text at any point. The redraw lands 30–42 ms after the handover.
16. **U13, image size vs boot time: negligible for our images.**
    - Adding all 9 real 720x480 TGAs (about 9 MB uncompressed) grew the compressed initramfs by 20 KB (`Freeing initrd memory` 16,092K → 16,112K).
    - Flat colours compress to almost nothing. The upstream +3.4 s was a detailed 1080p image.
    - Shipping every theme image in the initramfs (D2) is fine.
17. **The `candidate` settings are faster than stock:** kernel 4.2–4.4 s against 5.7 s (thanks to `quiet`), and a total of about 28–29.5 s against 29.8 s for the baseline. The splash costs no boot time.

## Pi 3B+, 2026-12-13/14: sync helper, first hand test

**Setup:** same Pi. The kit's `candidate` profile applied to the normal boot files, and `bin/240mp-splash-sync` installed by hand as in `bin/README.md`.

The splash followed each theme change. All three issues found are about the **wrong image showing briefly**.

**I1. Previous theme flashes at the vc4 handover.**
- **Seen 2026-12-13:** after switching Video 1 → Terminal, the next boot flashed Video 1 for about a frame at the handover, then showed Terminal. Switching Terminal → Amber flashed Terminal the same way.
- **Not seen 2026-12-14:** in further testing.
- **Hypothesis (unconfirmed):** a warm reboot keeps RAM, and the previous boot's `vc4drmfb` buffer still held the previous splash (see I3). The new boot's DRM framebuffer may show that stale memory until the redraw arrives about 30–80 ms later. A power cycle would clear it. That would explain why it came and went, if the two days used different restart methods.
- **Test:** after a theme change, compare `sudo reboot` (warm) with a full power cycle (cold), a few times each. Also check rebooting with an unchanged theme.
- **Likely fix:** the same as I3. Clearing the buffer once 240-MP owns the screen means a warm reboot has nothing stale to show.
- **Status: closed 2026-12-15.** Not seen again since 2026-12-13. The handover was consistently acceptable across many boots on several days (warm reboots, theme changes, the redraw and installer testing), and the 2026-12-14 video review found no visible gaps. Clearing the buffer once 240-MP owns the screen (the I3 fix) likely removed the cause. Reopen if it comes back.

**I2. Video 1 flashes while 240-MP starts (any other theme).**
- This is a 240-MP bug, outside this project. The user is preparing a PR for 240-MP.
- It blocks a seamless release: the fix needs to land in 240-MP before our first release.
- **Fixed in the user's 240-MP fork (2026-12-14):** commit `4451c03`, "fix(settings): apply the saved color scheme before the first frame", on branch `fix/settings-theme-startup-flash`.
  - The user dropped the patched `Main.qml` into the Pi's 240-MP install, keeping a backup of the original. The flash no longer appears.
  - **Still needed:** the fix merged upstream and in a 240-MP release newer than v2026.09.14, which is what the Pi runs. Our release notes should name that 240-MP version as the minimum for a seamless start.
  - **The Pi is not stock 240-MP v2026.09.14 any more:** its `Main.qml` is patched. Put the backup back to test stock behaviour.

**I3. This boot's splash comes back when 240-MP exits (Exit to Terminal, or reboot/shutdown).**
- **Steps:** boot in Terminal, switch to Amber in 240-MP, then either reboot over SSH or use Quit → Exit to Terminal. The Terminal splash appears, with the terminal drawn over it. Logging in and running `clear` removes it.
- **Cause:** the redraw service writes the splash into the `vc4drmfb` fbdev buffer. 240-MP (EGLFS) then takes over the display with its own buffers, but the fbdev buffer keeps the splash. When 240-MP exits and releases the display, the kernel shows the fbdev buffer again, splash and all. It's the image *this* boot started with, which is the old theme after a theme change.
- **Wanted:** no splash on exit or shutdown.
- **Proposed fix:** the product redraw service stays running after its redraws. Once 240-MP has taken over the display, it fills the fbdev buffer with black. That write isn't visible, since the buffer isn't on screen at that point.
- **Manual check, 2026-12-14 (fix confirmed):**
  - **The write is invisible:** with 240-MP running, `dd if=/dev/zero of=/dev/fb0` made no visible change.
  - **No splash on exit:** Exit to Terminal then showed the terminal on black, with no splash.
  - **No splash on shutdown:** after the same `dd`, a reboot's shutdown stayed black.
- **What debugfs shows:** `/sys/kernel/debug/dri/{0,128,soc:gpu}/clients` lists `240mp` (uid 1000) with `master` = `y`. All three entries are the same device.
  - Master alone isn't a safe trigger: 240-MP gets master when it opens the device, which is probably before its first frame. Blanking at that point could flash black.
  - The product redraw service (`bin/240mp-splash-redraw`) therefore blanks only when a userspace master exists **and** a plane in `dri/N/state` shows a framebuffer other than the one that held the splash.
  - **First hardware run, 2026-12-14:**
    - **Exit and shutdown fixed:** Exit to Terminal and a reboot both stayed black, and the journal showed the blank at uptime 27.70.
    - **But a black gap appeared before 240-MP's first frame, on every boot.** The service had recorded the splash as a single plane (fb 98), then blanked when *any* plane showed a new framebuffer.
    - **Changed so** the service blanks only when the plane that showed the splash shows something else, with every change in what each plane shows now logged to the journal.
  - **Second run, with the trace:**

    | Uptime (s) | Event |
    |---|---|
    | 16.40 | Splash on `plane[34]` fb 98 |
    | 24.24 | 240-MP takes master; the screen doesn't change |
    | 27.85 | 240-MP's frames start on overlay `plane[83]`: fb 101, then 102 (it flips, so not a cursor) |
    | 29.41 | `plane[34]` switches to fb 103, and the service blanks |

    - **What this means:** the first run blanked when `plane[83]` appeared, while `plane[34]` still held the splash underneath it. The likely explanation is that 240-MP's first overlay frames are partly transparent, so the plane below shows through. That would explain both the earlier "seamless" look and the black gap.
    - **Visual result:** the first reboot still had a black gap, much shorter than before. A second reboot had none.
    - **Likely cause (unconfirmed):** a race. debugfs shows a change as soon as it's committed, but the screen switches at a later vblank, and the firmware applies it too with fkms. So blanking at once can still catch the splash on screen.
    - **Changed so** the service waits for the takeover to hold for 1 s (`--blank-delay`), re-checks, then blanks.
  - **With the 1 s delay, 2 boots: no visible gap on either.** The timeline matched run 2 each time:

    | Event | Boot 1 (s) | Boot 2 (s) |
    |---|---|---|
    | Master taken | 24.65 | 25.74 |
    | Overlay `plane[83]` appears | 28.27 | 29.36 |
    | `plane[34]` replaced | 29.82 | 30.92 |
    | Blanked | 30.86 | 31.96 |

    So 240-MP replaces the splash's plane 0.8–1.5 s after its first overlay frame, and the blank lands about 1 s after that.
  - **Control runs (`--no-blank`), 2 boots:** the service exited after its redraws, as intended. The visual result wasn't noted.
  - **Video footage of these boots:** no gap could be seen.
  - **Still to do:** more boots (a video capture would help), and checking Exit to Terminal and reboot again with the delay.
    - **Kit service not disabled:** `systemctl mask splashkit-redraw.service` fails because the kit's unit file is in `/etc/systemd/system`, so the kit's redraw also ran. That's harmless: it draws the same image and exits about 4 s after the handover. Use `disable` instead.

## Pi 3B+, 2026-12-14: trigger units, first hand test

**Path trigger (U6): works.** A theme change in 240-MP started the sync within the same second, and `cmdline.txt` changed to the new image. Changing another setting also started a sync, which reported "already set".

**Stepping quickly through themes failed:** `240mp-splash-sync.service: Start request repeated too quickly`, then `Failed with result 'start-limit-hit'`.
- **Cause:** systemd's default start limit is 5 starts in 10 s.
- **Confirmed:** the `.path` unit failed with it and stopped watching (`Active: failed (Result: unit-start-limit-hit)` from 17:28:02). Without the fix, theme changes after a fast run of changes would only be caught at shutdown.
- **A second gap, from reading systemd's behaviour:** a save made while a sync is running is folded into that run, so the last change could be missed.
- **Fixed:**
  - `StartLimitIntervalSec=0` on the service.
  - The helper re-syncs (up to 5 passes) if `config.json` or `custom_color_schemes.json` changed during its run.
- **Re-tested, works:** fast stepping ended with "changed … -> splashkit-240mp-late-night.tga", with no start-limit errors, and the path unit stayed `active (waiting)`.

**Shutdown sync (step 3), with the path unit stopped:**
- **Quit → power off: works.** After powering on, `--status` showed "changed" to Synthwave at 17:49:27, the shutdown time.
- **`sudo reboot` over SSH: unclear.** (240-MP v2026.09.14 has no Reboot in its Quit menu; it was added on `main` 2026-10-16.) `--status` showed a single "unchanged" (Terminal) at 17:54:11. It kept only the last sync, so this could have been the timer's run after boot overwriting the shutdown sync's record.
  - The journal isn't kept across boots on this Pi (`journalctl --list-boots` lists one boot).
  - **Changed so** `status.json` keeps the last 10 syncs, each tagged with what started it: `SPLASH_TRIGGER=shutdown` from the shutdown unit, and systemd's `TRIGGER_UNIT` for path and timer runs.
  - **Re-tested:**
    - **Power off:** "changed → T-120 [shutdown]" at 18:02:27. Works.
    - **`sudo reboot`:** the timer caught the change first ("changed → Amber [timer]" at 18:04:19, 90 s after boot). The shutdown sync then ran during the reboot (18:04:29, "unchanged"). So the shutdown unit does run on reboot and the timer works. A reboot where the shutdown sync itself writes still needs a theme change made after the timer has run.
- **New: the handover failed on that `sudo reboot` boot.** The screen stayed blank from the vc4 handover until 240-MP. Cause, from the journal: a race at the handover.
  - At uptime 12.88 sysfs already named fb0 `vc4drmfb`.
  - At 12.89 opening `/dev/fb0` failed with "No such file or directory". The kernel creates the new device node a moment after publishing the name.
  - The service crashed, so it never drew. The kit's redraw has the same race; it had always been lucky.
  - **Fixed:** the handover now also waits for `/dev/fb0` to exist, and every framebuffer write retries for up to 2 s if the device is missing.
  - **Re-tested:** several reboots, no failed handover.

**Trigger tests completed:**
- **Shutdown sync on `sudo reboot`:** the theme was changed after the timer had run, with the path unit stopped. Result: "changed → Synthwave [shutdown]" (18:21:15).
- **Path unit:** a fast run of changes was followed once per second (18:14:59–18:15:02).
- **Catch-up timer:** runs about 90 s after boot, only on boots that last that long.
- **240-MP isn't delayed (step 5):** `systemd-analyze critical-chain 240mp.service` lists none of our units. 240-MP waits only on `multi-user.target` (19.2 s, behind NetworkManager and cloud-init).

## Pi 3B+, 2026-12-15: initramfs hook (`hooks/240mp-splash-hook.sh`)

The real `240mp-*.tga` images were installed in `/lib/firmware`, with the generated hook as `/etc/initramfs-tools/hooks/240mp-splash`. The kit's hook stayed installed alongside it.

- **`update-initramfs -u -k all`:** no warnings, and it took **about 75 s** (1:11–1:17 over three runs). It builds 4 initrds, because the old 6.12 kernel is still installed next to 6.18. Only the 6.18 ones (`-v8`, `-2712`) are copied to `/boot/firmware` as `initramfs8` and `initramfs_2712`.
- **`lsinitramfs`:** all 9 images are under `usr/lib/firmware/`, next to the kit's `splashkit-` copies.
- **Helper:** after removing `image_prefix`, `--refresh-manifest` reported 9 of 9 in both initramfs files. A sync then changed `splashkit-240mp-synthwave.tga` → `240mp-synthwave.tga`.
- **Reboots:** the splash and redraw look normal with the real names. `/proc/cmdline` has `fullscreen_logo_name=240mp-synthwave.tga`.
- **Missing image:** with `240mp-amber.tga` moved away, each of the 4 builds printed `W: 240mp-splash: /lib/firmware/240mp-amber.tga is missing`, and `update-initramfs` still succeeded. The helper then reported 8 of 9. After putting the file back and rebuilding, it was 9 of 9 again.
- **For the installer:**
  - Warn that the initramfs rebuild takes a minute or two on a 3B+.
  - Run `--refresh-manifest` after the rebuild.

## Pi 3B+, 2026-12-15: installer (`install.sh`), steps 1–5

**Clean slate.** Kit `teardown`, then `install.sh --uninstall --yes` over the hand-installed files. Both worked. The Pi's 240-MP `Main.qml` is still the patched one (I2).

**Install.**
- The installer found the 240-MP user (`thedoteater`) and data folder from `240mp.service`.
- It **didn't ask about `config.txt`**, which is correct: this config has `auto_initramfs=1` before any section, and `enable_uart=1` under `[all]`.
- Files and units installed, the initramfs was rebuilt, and the manifest reported 9 of 9.
- The trial cmdline was staged (`fullscreen_logo_name=240mp-synthwave.tga`, `240mp_splash.trial=…`).
- `reboot 0 tryboot` started the trial.

**The trial boot was promoted.**
- `--status` showed `installed` (15:10:11).
- `cmdline.txt` has the splash settings and no trial marker, and `tryboot.txt` is gone.
- `240mp-splash-sync --status` works from `/`, which confirms the PATH links.

**Normal reboots:** fine.

**Step 6, re-run over an install:**
- It ended with "Updated. The boot settings were already in place; no reboot needed".
- The newest sync was labelled `[install]`.
- No stray `error` entry, so the timer fix works.
- The history also showed fast path-unit syncs, shutdown syncs and the timer working as before.

**Step 7, a trial that doesn't happen:**
- **Uninstall:** no "triggering units" warning, so that fix works. `cmdline.txt` went back to stock, with `console=tty1` at the end.
- **`install.sh --no-reboot`, then a plain `sudo reboot`:** `--status` said `trial didn't take` and "Nothing was changed", and `cmdline.txt` was unchanged. Trial files were still present.
- **Re-running `install.sh`:** it staged a fresh trial over the leftovers, and the trial boot was promoted. The promotion's sync is labelled `[install (trial boot)]`.
- **The syncs in between** reported `splash not enabled`, as expected while the splash isn't in `cmdline.txt`.

**Step 8, uninstall:** covered by step 7's uninstall and the reboot after it, which showed normal boot text.

**User feedback:** the install and uninstall messages about the initramfs rebuild differed and named a device. Both now say "Rebuilding the initramfs (this can take a few minutes)".

**Small issues, now fixed:**
- **Sync history showed an `error` from 15:08:33, mid-install.** Restarting the catch-up timer fired it at once, because its `OnBootSec` had already passed. That was before the initramfs held the images. The installer no longer starts the timer.
- **The promotion's sync was labelled `[manual]`.** The installer's syncs are now labelled `install` / `install (trial boot)`.
- **Uninstall warned "Disabling '240mp-splash-sync.service', but its triggering units are still active".** It now disables only the units it enabled, and just stops the others.

## Pi 3B+, 2026-12-15: release download path

- **Setup:** a test build (`make_release.py --allow-dirty`) was copied to `~/release` on the Pi, and the installer uninstalled first.
- **Run:** `SPLASH_RELEASE_URL=file://$HOME/release bash <(cat ~/release/install.sh)`. That's the same path as `bash <(curl …)`, reading a local folder.
- **Result:**
  - It printed "Verified 240mp-splash-screen.tar.gz" and "Version 0.1.0".
  - It asked for the `sudo` password (expected: `bash <(…)` runs as the user).
  - The installer then ran from the unpacked copy: files, initramfs (9 of 9), trial staged, `reboot 0 tryboot`.
- **Confirmed:** `--status` said `installed` after the trial boot, so the downloaded release promoted itself the same way as a repo-copy install.

## Pi 4, 2026-12-15: full pass (kit, release install, everyday use, uninstall)

**Setup:**
- **Hardware and software:** Raspberry Pi 4 Model B Rev 1.4, kernel `6.18.65+rpt-rpi-v8`, firmware 2026-09-14 (`a869839`), bootloader EEPROM 2026-11-17.
- **Display:** composite NTSC on the same CRT, HDMI unplugged.
- **Config: 240-MP's recommended composite `config.txt`** (its `INSTALL.md`): `vc4-fkms-v3d,cma-256`, `rpivid-v4l2`, `enable_tvout=1`, `sdtv_mode=0`, `sdtv_aspect=1`, `disable_overscan=1`, plus its Pi 4 overclock. No `enable_uart=1` at first.
  - **Earlier, the same config had given no composite picture** on this Pi, so it had been switched to full KMS (`vc4-kms-v3d,cma-512,composite=1`, 240-MP's Pi 5 line) plus `video=Composite-1:720x480@60ie` in `cmdline.txt`. Re-applied exactly, 240-MP's config worked, and all testing used it. Full KMS on the Pi 4 is future work (see `docs/PLAN.md` §13).
  - The firmware adds `video=Composite-1:720x480@60i` and `8250.nr_uarts=0` itself.

**Kit (`hwtest/`), all via tryboot:**

| Run | What was on screen | Boot |
|---|---|---|
| baseline | Normal boot text | 2.3 s kernel + 16.1 s userspace = 18.4 s |
| tryboot-check | Normal (by design) | Test cmdline used: **U12 pass** |
| after-tryboot (plain reboot) | Normal | Normal files: **one-shot** |
| candidate + `240mp-video-1.tga` | Splash from ~2–3 s, a brief flicker with a rolling effect at the handover (perhaps a little longer than on the 3B+), splash again until 240-MP; no text | OK (2.27 + 16.07 s); redraw 45 ms after the handover |
| candidate + `240mp-amber.tga` | Amber splash, no text: **U2 pass** | OK (2.28 + 16.07 s); redraw ~90 ms |
| serial-only (UART off, no tty console) | Splash A, then **hung**; a power cycle came back on the normal files: **U11 confirmed** | Hang |

**Findings:**
1. **Everything that worked on the 3B+ works on the Pi 4**, with no code changes: tryboot, the splash (U1), cmdline-only switching (U2), the redraw after the handover (U14), and the console hang (U11) with the same cause and the same recovery.
2. **Same framebuffers as the 3B+:** firmware `simple-framebuffer` 720x480x32 at 0.86 s, then `vc4drmfb` 720x480 16 bpp.
3. **Faster boot:** the handover comes at about 6.3 s (3B+: about 14 s), and 240-MP starts at about 12.3 s. The splash shows from about 2–3 s after power-on (3B+: about 5 s). The splash adds no boot time.
4. **The handover flicker** is like the 3B+'s and "nothing too jarring", maybe slightly longer by eye. The redraw lands 40–90 ms after the handover, so the difference likely comes from how the Pi 4 resets the composite signal. Not a blocker.
5. **Initramfs rebuild: 19.3 s** (3B+: about 75 s).
6. **Composite with HDMI connected** (installed product, cold boot, HDMI0, run twice): **everything stayed on composite.** The splash and 240-MP showed on the CRT as normal, and the HDMI screen got nothing. The framebuffer stayed 720x480 16 bpp, and the redraw and blanking were as usual (boot 2.27 + 15.98 s). That's the opposite of the 3B+ (finding 14), where HDMI took over. On the Pi 4, `enable_tvout=1` selects composite; on the Pi 0–3 composite only works with HDMI unplugged (U1). Either way the splash follows whichever output 240-MP uses.

**Installer, from a release build** (`SPLASH_RELEASE_URL=file://…`):
- Verified the checksum and printed "Version 0.1.0", plus the untested-model note (the Pi 4 is now on the tested list).
- **Asked only about `enable_uart=1`** (`auto_initramfs=1` was present); answered yes.
- Files, units, initramfs (9 of 9), trial staged. The trial cmdline kept every other token and removed `console=tty1`.
- **`--status`: `installed`.** `cmdline.txt` had the splash settings and no trial marker, `tryboot.txt` was gone.

**Everyday use:**
- Theme changes (Late Night, Synthwave, Terminal) synced at once, and the next boot showed the right splash through the handover into 240-MP. Same through 240-MP's Quit (power off) and on power-on. Exit to Terminal: black.
- **Redraw and blanking:** first redraw 40 ms after the handover. 240-MP took DRM master at 13.7 s and replaced the splash's framebuffer at 16.8 s; the console framebuffer was blanked 1 s later.
- I2 showed in 240-MP's settings, as expected: this Pi has stock 240-MP v2026.09.14.

**Bug found and fixed: path-started syncs were labelled `timer`** in `--status`.
- The catch-up timer runs once per boot, yet "changed … [timer]" entries appeared 15 minutes and 23 seconds after that boot's timer run. They were the path unit.
- **Cause:** the path unit and the timer started the same `240mp-splash-sync.service`, and systemd kept the timer's `TRIGGER_UNIT` for later path-started runs.
- **Fix:** the timer now starts its own `240mp-splash-sync-catchup.service`; both services set `SPLASH_TRIGGER`, and the helper ignores `TRIGGER_UNIT`.
- **Verified on the Pi 4:** after re-running the installer (the update path, "Updated … no reboot needed"), the timer's run was labelled `timer` and a theme change after it `path`.

**Uninstall:** disabled the enabled units and stopped the two sync services with no warnings, removed our `config.txt` line (`enable_uart=1`), and rebuilt the initramfs. `cmdline.txt` was back to stock with `console=tty1`, no `240mp-splash*` units were left, and the next boot showed normal boot text.

## Pi 4, 2026-12-16: the published beta (`v1.0.0-beta.1`)

- **Run:** the README's beta command, straight from GitHub: `bash <(curl -fsSL https://github.com/TheDotEater/240mp-splash-screen/releases/download/v1.0.0-beta.1/install.sh)`. The test build installed earlier was uninstalled first.
- **Result:** `--status` said `installed (version 1.0.0-beta.1, since 2026-12-16T20:18:28+00:00)`, with the splash in `cmdline.txt`, our `config.txt` lines present, and no trial files left.
- **Confirms the release path end to end:** the published `install.sh` fetched its own release by tag (`RELEASE_TAG`, D25), the checksum check passed, and the trial boot was promoted.

## Pi 4, 2026-12-16: the real 240-MP logo

- **Run:** a test build with 240-MP's logo (`make_release.py --allow-dirty`), installed over the published `v1.0.0-beta.1` by re-running the installer (the update path), then rebooted.
- **Result:** looked good on the CRT. The logo is drawn on a half-unit grid (88x48 cells at the same size) so its cut-out stays centred.

## Pi 3B+ and Pi 4, 2026-12-18: Reboot from 240-MP's menu

- **240-MP v2026.12.18** added Reboot to its quit menu. It only works after **re-running 240-MP's install script**, as its release notes say; without that, the Pi froze, with or without the splash installed.
- After the re-run, on both Pis (splash installed before or after the re-run), **menu Reboot worked as intended:** no console text on the way down or up, and the splash after the reboot.

## Pi 3B+, 2026-12-22: HDMI with the kit (`hwtest/`, HDMI profiles)

**Setup:**
- Same Pi 3B+ (kernel `6.18.60+rpt-rpi-v8`), the splash uninstalled.
- **TV:** Samsung UN48H6350 on HDMI, 1920x1080 at 60 Hz, picture settings at their defaults.
- **Config:** the composite `config.txt` as the baseline. The `hdmi-*` profiles added `enable_uart=1`, `enable_tvout=0`, `hdmi_force_hotplug=1` and `display_auto_detect=1` (240-MP's Option 2 lines) to `tryboot.txt` for one boot.
- **Images:** D (1920x1080) and E (1280x720), both with a square box to check the pixel shape, then the 9 real images built at 1920x1080 with square pixels.

| Run | What was on screen | Boot (kernel + userspace) |
|---|---|---|
| hdmi-baseline (normal boot) | Boot text, no splash | 5.89 + 24.69 s |
| hdmi-noredraw, D | D filled the screen, the box was square and the edge border was visible all round; **black after the handover** until 240-MP | 4.44 + 23.84 s |
| hdmi-candidate, D | D, but **black after the handover** (see finding 3) | 4.43 + 24.25 s |
| hdmi-candidate, E | E centered; came back after the handover, about 1–2 s of black | 4.37 + 24.06 s |
| hdmi-candidate, real Video 1 (all 9 real images in the initramfs) | Splash, back after the handover; logo and text small (layout not yet scaled) | 4.67 + 24.27 s |
| hdmi-candidate, real fallback (all 9 real images) | Same | 4.65 + 24.35 s |
| retest: hdmi-candidate D ×3, E ×1 (framebuffer snapshots) | Back after the handover every time, until 240-MP | as above |

**Findings:**
1. **The splash draws on HDMI.** The firmware framebuffer and `vc4drmfb` are both 1920x1080 (`vc4drmfb` at 16 bpp, as on composite). The kernel draws the image unscaled and centered (U4). With `disable_overscan=1` and the TV's default settings, the whole image showed, with square pixels.
2. **The handover is as on composite:** `vc4` starts with a black screen (the framebuffer read back as all zeros), and the redraw puts the image back about 0.25 s later. The TV re-syncs at that point, so by eye the gap is about 1–2 s, slightly longer than on composite.
3. **One unexplained black screen:** in the first `hdmi-candidate` run with D, the image didn't seem to come back, although that run's redraw log matched the good runs exactly. Four retests, which read the framebuffer back at four points (after the handover, after the first and last redraws, and just before 240-MP), all came back, and the framebuffer held the splash from the first redraw until 240-MP. Not reproduced: 7 of 8 HDMI redraw runs were good, and the HDMI product test below was good on every boot. Possibly the TV re-sync, or an observation mix-up right after the no-redraw run.
4. **E's surround** after the handover was its border color. The kit's redraw fills the area outside a smaller image with the image's corner pixel, which on E is the border. Real images have `surface` in the corners.
5. **Boot time (U13):** all 9 1920x1080 images added 25 KB to the compressed initramfs (16,488,003 → 16,513,157 bytes) and about **0.25 s** of kernel time (2 runs each). That's why only the chosen output's images are installed (D26). Even with them, the kernel stage was about 1.2 s shorter than a normal boot (thanks to `quiet`).
6. **Layout:** at the composite sizes, the logo was about 14% of the screen width. Scaling the layout by 2.25 keeps the CRT proportions (logo about 31% of the width); chosen for the HDMI set.

## Pi 3B+, 2026-12-22: HDMI product test (240-MP's real Option 2 config)

- **Config:** `config.txt` switched to Option 2: the composite lines (`enable_tvout`, `sdtv_mode`, `sdtv_aspect`) commented out, and `display_auto_detect=1` plus `hdmi_force_hotplug=1` added. The normal boot on the TV was checked first. Same TV as above.
- **Install** (test build, `SPLASH_RELEASE_URL=file://…`): the output question suggested **HDMI** "(config.txt has hdmi_force_hotplug=1)"; Enter took it, and only the 9 HDMI images were installed. Trial boot promoted. `--status`: `installed`, `video output: HDMI`.
- **Everyday use:**
  - A theme change (Late Night) synced at once through the path unit.
  - A normal reboot, Reboot from 240-MP's menu, and power off from 240-MP then on all showed the right splash, back after the handover, no text, and the logo at a good size.
- **Back to composite:**
  - Uninstalled, then restored the composite `config.txt`: composite worked, with the normal boot text, and the Late Night setting was kept.
  - Reinstalling suggested **composite** "(config.txt has enable_tvout=1, sdtv_mode=0)" and installed the composite images. The composite boot was as before.

## Pi 3B+, 2026-12-23: custom color schemes (composite)

240-MP reads its custom scheme files only when it starts, so each step used a reboot. Note that `systemctl restart 240mp` powers the Pi off: 240-MP's `ExecStopPost` helper powers off for any exit other than its own menu choices.

| Step | 240-MP | Splash |
|---|---|---|
| A: named scheme "Test Theme" in `custom_color_schemes.json`, selected | Test Theme colors | `240mp-video-1.tga`, "a custom scheme from custom_color_schemes.json" (path sync); Video 1 on reboot |
| B: the file edited while selected | (read at the next start) | Path sync, still `video-1` |
| C: a custom scheme named "Amber" (blue) | Replaces the built-in Amber in the list; blue | `240mp-video-1.tga`, **not** `240mp-amber.tga`; Video 1 on reboot |
| D: the single `custom_color_scheme.json` ("Custom") | Custom colors | `240mp-video-1.tga` |
| E: the named scheme's file removed while selected | Video 1 colors (unknown name) | **The branded fallback**, "unknown theme"; kept by decision D27 |
| F: the `Custom` file removed while selected | Resets the setting to Video 1 on its next start | Path sync, `video-1`, `theme "Video 1"` |
| G: back to Late Night, files removed | Late Night | Late Night splash |

All as designed (D8, D27).

## Pi 4, 2026-12-23: HDMI product test (240-MP's real Option 2 config)

- **Setup:** the same Pi 4 (kernel `6.18.65+rpt-rpi-v8`), the TV on HDMI0. `config.txt` switched to Option 2: `enable_tvout=1`, `sdtv_mode` and `sdtv_aspect` commented out (on the Pi 4, `enable_tvout=1` selects composite), and `display_auto_detect=1` plus `hdmi_force_hotplug=1` added. Test build from `557f115`.
- **The output question** ("1) Composite / 2) HDMI"), first test on hardware: it suggested **2** "(config.txt has hdmi_force_hotplug=1)". An invalid answer got "Please answer 1 or 2."; `2` and Enter both gave "Using HDMI."; three invalid answers stopped the install with nothing changed.
- **Install:** asked to add `enable_uart=1` (answered yes; it went through the trial). Only the 9 HDMI images were installed, and the trial boot was promoted. `--status`: `installed`, `video output: HDMI`, our `config.txt` lines present.
- **Everyday use** (theme change, reboots, Reboot from 240-MP's menu, power off and on), then back to composite: all as on the 3B+.

## Still to test

- **4K TVs on HDMI** (the Pi 4 may pick a 3840x2160 mode, where the 1080p image would be centered with a border).
- **Full KMS on the Pi 4** (`vc4-kms-v3d,composite=1`): future work, not needed for the first release.
- Optional: diagnose finding 13 (persistent journal, watch for a double boot).
- What text `serial-tty3` showed, and where it came from.
