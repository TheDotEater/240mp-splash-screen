# Why the upstream 240-MP boot splash failed, and what that means for us

Researched 2026-12-11.

**Sources:**
- 240-MP discussion #210 (full thread, including nested replies).
- raspberrypi/rpi-splash-screen-support issues #4, #5, #6, #7, #10.
- raspberrypi/linux issues #7081 and #7087.

Comments from Raspberry Pi engineers (6by9, popcornmix, pelwell, lurch) are marked **[RPi]**.

## What happened in 240-MP (discussion #210)

| Reporter | Hardware / OS | Result |
|---|---|---|
| maintainer | Pi 3 Model B Rev 1.2 and a Pi 3B+, Trixie 13.5, Lite 64-bit, autostart + auto-login | **Works** (video posted) |
| ToTheXtreme64 | Pi 3 Model B **Plus** Rev 1.3, Trixie **13.6**, CRT config from INSTALL.md | First: no splash, verbose log. Later (fresh card, also on a **clean Pi OS with only the splash**): splash shows, then **boot freezes on it** |
| InputLAG | Pi **4B** Rev 1.4 (2 GB), Lite | Splash shows (or black screen), **boot never completes, device not pingable**. Only a re-flash, or blanking `cmdline.txt`, recovered it |

**Other details from the thread:**
- The maintainer's `cmdline.txt` before the splash was installed:
  ```
  console=serial0,115200 root=PARTUUID=… rootfstype=ext4 fsck.repair=yes rootwait cfg80211.ieee80211_regdom=US console=tty1 loglevel=3
  ```
- After `configure-splash`, `console=tty1` **and** `loglevel=3` were gone, and `fullscreen_logo=1 fullscreen_logo_name=logo.tga vt.global_cursor_default=0` had been appended.
- The hang reproduced **without 240-MP installed**, so it is a platform problem, not a 240-MP one.
- The maintainer removed the feature because it "does not work consistently across different set ups" and is "too much into OS level configuration". A separate in-app-update shutdown problem in the same thread turned out to be unrelated, and later went away by itself.

## What Raspberry Pi's own trackers say

### Hang on boot: rpi-splash-screen-support #5 (open)

- **Reports:** "Not working with Raspberry Pi 4 (Trixie lite)". The logo shows, with some corrupted colours, and then the Pi never boots.
- **Same on a Pi 3B Rev 1.2:** 2026-04-13 trixie arm64 lite. A single line is printed: `backtrace:… [stack] … ld-linux-aarch64.so…`.
- **Reported fix:** a user says that **re-adding `console=tty1`**, which `configure-splash` removes, made their Pi 4 boot again.
- **[RPi] lurch** links the kernel issues #7081 and #7087.

### Kernel behaviour: raspberrypi/linux #7081

The issue is closed as completed, but per the thread **the root causes it describes were not fixed**.

- **With no console device at all, boot hangs.**
  - With `console=null`, [RPi] lurch saw the same `backtrace:…` line and "the whole boot seems to hang", on 32- and 64-bit Trixie.
  - This matches the #5 symptom exactly.
- **`quiet`, or `loglevel=` 4 or lower, stops the splash being drawn at all.**
  - Analysed in the thread: `fbcon_init()` sets `logo_shown = FBCON_LOGO_DONTSHOW` when `console_loglevel <= CONSOLE_LOGLEVEL_QUIET`.
  - A two-line kernel patch was posted, and [RPi] popcornmix said "open a PR", but nobody has submitted one yet.
  - **The 240-MP default cmdline has `loglevel=3`.** That would explain "no splash, just the verbose log" whenever `loglevel=3` survives.
- **Kernel messages are drawn over the splash whenever a tty console exists.**
  - `vt_console_print()` writes to the foreground VT; `console=ttyN` doesn't redirect printk.
  - Another user reports:
    - With a **tty as the primary** console, no splash at all.
    - With a tty present but serial primary, the splash plus text over it.
    - The splash is only clean with serial as the only console. That is exactly the configuration `configure-splash` produces.
- **Splash height:** the fullscreen logo area is `yres - font_height`, leaving a text row at the bottom.
- **Plymouth:** installing it, even disabled, reportedly stops the fullscreen logo. The two are mutually exclusive.

### Display / output support: rpi-splash-screen-support #4 and linux #7087

The image is the firmware-created framebuffer extended by the kernel. **[RPi] 6by9:**
- **Pi 0–3:** HDMI; v1 DSI touchscreen; DPI if configured; **composite (VEC) only if nothing is connected to HDMI**.
- **Pi 4:** the same, but **composite only with `enable_tvout=1`**. 240-MP's composite config sets this.
- **Pi 5:** **HDMI only**. DSI, DPI and composite are driven by RP1 kernel drivers, too late for this splash.

Also from #7087: `vt.global_cursor_default=0` leaves no cursor on a text console afterwards. This doesn't matter under 240-MP, but it does after uninstall, or if the user drops to a console.

### Other issues

- **#7, boot time:** a 1080p TGA added about 4 s of kernel time (1.3 → 4.7 s), because the image sits inside the initramfs. Smaller images load faster.
- **#10:** `configure-splash` assumes initramfs-tools (no dracut). It also doesn't actually enforce the 224-colour limit.

## Our working hypothesis (to test, not established)

The working and hanging setups differ in **which console devices remain** once `console=tty1` is stripped.
- On Pi 3/4, `console=serial0` only resolves to a real UART when `enable_uart=1` (or equivalent) is set. 240-MP's recommended `config.txt` doesn't set it.
- If serial0 doesn't resolve, the system ends up with **no console**. That is the `console=null` case, which hangs with the same `backtrace` line.
- Imager settings, firmware or OS-point-release differences (13.5 vs 13.6) could explain why the maintainer's devices behaved differently.

The hypothesis is consistent with every report above. It is **not** proven.

## Consequences for this project

1. **U1 is now "supported in principle, fragile in practice".**
   - RPi engineers confirm Pi 3B+/4 composite and HDMI are supported, with the HDMI-unplugged and `enable_tvout` conditions above.
   - Real users hit hangs, so the first deliverable is a cmdline configuration proven safe on the 3B+ and Pi 4.
   - We must **not** copy `configure-splash`'s edits blindly.
2. **Brick-safety becomes a hard requirement.** A hang that needs an SD card reader to undo breaks constraint 4 (graceful degradation). Options, in order of preference:
   - **First boot via `tryboot`:**
     - Put the splash cmdline in a separate file (`cmdline=` in `tryboot.txt`) and reboot with `reboot '0 tryboot'`.
     - If the boot hangs, a power cycle returns to the untouched `config.txt` and `cmdline.txt`.
     - A boot-success unit promotes the new cmdline only after the system is fully up.
     - *Unverified:* tryboot support on Pi 3B+ firmware, and whether `cmdline=` is honoured in `tryboot.txt`.
   - **Otherwise:** clear recovery instructions (edit `cmdline.txt` on another computer), plus an installer self-test that refuses configurations known to hang (no usable console).
3. **A cmdline test matrix replaces the single "U9" item.** Each combination below to be run on the 3B+ and the Pi 4, on composite and on HDMI:
   - `console=serial0,115200` only: with `enable_uart=0` (expect a hang), and with `enable_uart=1` (expect a clean splash). Note that `enable_uart=1` fixes the core clock on Pi 3, with side effects.
   - `console=tty1` kept: expect the splash plus overlaid text, or no splash if tty is primary.
   - `console=serial0,115200 console=tty3` and other non-foreground tty variants.
   - `loglevel` 3, 4 and 5+, and `quiet`: expect no splash at 4 and below.
   - `systemd.show_status=false` / `rd.systemd.show_status=false`, `udev.log_level=3`: quieter userspace without kernel `quiet`.
   - Composite on Pi 3B+ **with HDMI also connected**: expect no splash on composite.
4. **Image size matters for boot time.** Prefer the smallest canvas that positions correctly (U4). The upstream 1920x1080 canvas is probably the slowest option.
5. **The splash must never coexist with Plymouth.** The installer must detect an installed `plymouth` and stop or warn. This affects the Phase 2 design.
6. **Pi 5 composite cannot be supported** by this mechanism. Pi 5 is HDMI only.
7. **Maintainer relations:** 240-MP has publicly decided this is out of scope. Our README should say this is an independent, unsupported add-on and point users to *our* tracker, not 240-MP's.

## Possible upstream contributions (optional, later)

- Submit the two-line `fbcon.c` `quiet` patch (popcornmix invited a PR). This would let `quiet loglevel=1` work with the splash.
- Report findings from our console matrix on rpi-splash-screen-support #5.
