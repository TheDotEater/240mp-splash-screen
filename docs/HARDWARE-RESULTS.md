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

## Still to test

- Optional: diagnose finding 13 (persistent journal, watch for a double boot).
- What text `serial-tty3` showed, and where it came from.
- The Pi 4.
