# 240mp-splash-screen

A boot splash screen for Raspberry Pi devices running [240-MP](https://github.com/anthonycaccese/240-mp).
Instead of scrolling boot text, the Pi shows a static image that matches your current 240-MP color scheme.

> **Status: early development. Nothing works yet.** See [docs/PLAN.md](docs/PLAN.md) for the design and roadmap.

This is an independent add-on, not part of 240-MP. It only reads 240-MP's `config.json` and
never modifies 240-MP's files or services.

## Targets

- Raspberry Pi 3B+ and Raspberry Pi 4, composite (CRT) and HDMI output
- Raspberry Pi 5 and later: best effort

## Credits

The boot-image mechanism (kernel `fullscreen_logo` and initramfs firmware) follows the approach of
[raspberrypi/rpi-splash-screen-support](https://github.com/raspberrypi/rpi-splash-screen-support).

## License

To be decided (see `LICENSE`).
