# 240mp-splash-screen

A boot splash screen for Raspberry Pi devices running [240-MP](https://github.com/anthonycaccese/240-mp).
Instead of scrolling boot text, the Pi shows a static image that matches your current 240-MP color scheme.

> **Status: early development. Nothing works yet.** See [docs/PLAN.md](docs/PLAN.md) for the design and roadmap.

This is an independent add-on, not part of 240-MP. It only reads 240-MP's `config.json` and
never modifies 240-MP's files or services.

## Targets

- Raspberry Pi 3B+ and Raspberry Pi 4, composite (CRT) and HDMI output
- Raspberry Pi 5 and later: best effort

## Video standards: NTSC only for now

Only **NTSC composite** has been tested (on a Raspberry Pi 3B+ and a CRT). **PAL is untested and may not work:** the splash could be missing, misplaced or the wrong shape on a PAL setup.

**Are you in a PAL region? Testing help is welcome.** Please open an issue with:
- what you saw: did the splash appear, and was it centred and the right shape?
- your Pi model;
- your `config.txt` video settings (`sdtv_mode`, `sdtv_aspect`, overscan).

PAL support, including a PAL option in the installer, is planned future work (see [docs/PLAN.md](docs/PLAN.md), section 9a).

## Credits

The boot-image mechanism (kernel `fullscreen_logo` and initramfs firmware) follows the approach of
[raspberrypi/rpi-splash-screen-support](https://github.com/raspberrypi/rpi-splash-screen-support).

## License

This project is licensed under the GNU General Public License, version 3 or (at your option) any later version (`GPL-3.0-or-later`). See [LICENSE](LICENSE) for the full text.

Bundled fonts keep their own licenses (see [assets/fonts/README.md](assets/fonts/README.md)):
- **VCR OSD Mono** by Riciery Santos Leal: free font per its [dafont listing](https://www.dafont.com/vcr-osd-mono.font).
- **GNU Unifont**: SIL Open Font License 1.1.

`assets/logo.svg` is a placeholder. 240-MP's logo is not included.
