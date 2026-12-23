
https://github.com/user-attachments/assets/03945c62-ab90-469f-a53d-1bd65a935117

# 240mp-splash-screen

A boot splash screen for Raspberry Pi devices running [240-MP](https://github.com/anthonycaccese/240-mp).
Instead of scrolling boot text, the Pi shows a static image that matches your current 240-MP color scheme.

> **Status: v1.0.0.** Tested on a Raspberry Pi 3B+ and a Raspberry Pi 4, on NTSC composite and on HDMI, each with 240-MP's recommended `config.txt`. PAL testers wanted (see [Video standards](#video-standards-ntsc-and-hdmi-pal-untested)). See [docs/PLAN.md](docs/PLAN.md) for the design and roadmap.

This is an independent add-on, not part of 240-MP. It only reads 240-MP's `config.json` and
never modifies 240-MP's files or services.

## Installing

**You need:** 240-MP already installed on the Pi (Raspberry Pi OS Lite), with its autostart service, and SSH or a keyboard to run one command.

On the Pi, run:

```
bash <(curl -fsSL https://github.com/TheDotEater/240mp-splash-screen/releases/latest/download/install.sh)
```

This downloads the latest release, checks it against its checksums, and runs the installer, which asks for your `sudo` password. Running the same command again updates an existing install, including a beta.

Tested with 240-MP v2026.12.18.

**Notes about 240-MP:**
- **Video 1 flash:** with any theme other than Video 1, 240-MP versions before v2026.12.18 show a Video 1 flash while they start. That's a 240-MP bug, not this add-on. The fix ([240-MP PR #327](https://github.com/anthonycaccese/240-MP/pull/327)) is in [240-MP v2026.12.18](https://github.com/anthonycaccese/240-MP/releases/tag/v2026.12.18), so update 240-MP to that version or later to get rid of the flash.
- **Reboot from 240-MP's menu:** 240-MP v2026.12.18 adds a Reboot option to its quit menu ([240-MP PR #305](https://github.com/anthonycaccese/240-MP/pull/305)). **After updating 240-MP, re-run 240-MP's install script** to hook the option up, as its [release notes](https://github.com/anthonycaccese/240-MP/releases/tag/v2026.12.18) say (your 240-MP settings are kept). Without that re-run, choosing Reboot freezes the Pi until it's unplugged and replugged. Once 240-MP's install script has been re-run, Reboot works with the splash screen installed, whichever of the two was installed first (tested on a Raspberry Pi 3B+ and a Pi 4).
- **Custom color schemes** show the Video 1 splash, because the splash images are built in advance. If a selected custom scheme is later removed from 240-MP's file, the splash shows a "couldn't match your theme" notice until you pick another theme. Splashes in custom colors are tracked in [issue #1](https://github.com/TheDotEater/240mp-splash-screen/issues/1).

### What the installer does

1. Checks that 240-MP is installed, and finds the user it runs as.
2. Asks which video output 240-MP uses, **1) Composite** (a CRT TV) or **2) HDMI** (a modern TV or monitor), and suggests one based on your `config.txt`. Press Enter to accept the suggestion.
3. If `config.txt` lacks `auto_initramfs=1` or `enable_uart=1`, asks before adding them.
4. Installs the programs, the splash images for your output, the initramfs hook and the systemd units.
5. Rebuilds the initramfs (about 20 s on a Pi 4, a minute or two on a Pi 3B+).
6. Reboots **once** into a trial boot with the new boot settings. Only if that boot works are the settings made permanent. If the Pi hangs instead, unplugging and replugging it brings back the previous settings.

**Afterwards:**
- `sudo 240mp-splash-install --status` shows how the install went.
- `240mp-splash-sync --status` explains which splash was chosen, and why.
- `sudo 240mp-splash-install --uninstall` removes everything.
- **Switched between composite and HDMI?** Run the install command again and choose the other output. To skip the question, add `--output composite` or `--output hdmi` at the end of the command.

### From the source code

Only needed to change the splash images or work on the add-on. A clone doesn't include the built images; see [tools/README.md](tools/README.md) for building them and a release.

## Targets

- Raspberry Pi 3B+ and Raspberry Pi 4
  - **Tested:** both, on NTSC composite and on HDMI (a 1080p TV), each with 240-MP's recommended `config.txt` from its install guide (composite, or "Option 2: HDMI"). On the Pi 4 that config uses the `vc4-fkms-v3d` driver.
  - **Not yet tested:** the Pi 4 with the full KMS driver (`vc4-kms-v3d`), and 4K TVs.
  - **An HDMI cable plugged into a composite setup:** a Pi 3B+ switches everything to HDMI (the composite splash is small in the center there; re-run the installer and choose HDMI if you keep it that way). A Pi 4 stays on composite.
- Raspberry Pi 5 and later: best effort

## Video standards: NTSC and HDMI; PAL untested

**NTSC composite** and **HDMI** are tested (on a Raspberry Pi 3B+ and a Raspberry Pi 4). **PAL composite is untested and may not work:** the splash could be missing, misplaced or the wrong shape on a PAL setup.

**Are you in a PAL region? Testing help is welcome.** Please open an issue with the **Hardware or PAL test report** form. It asks for:
- what you saw: did the splash appear, and was it centered and the right shape?
- your Pi model;
- your `config.txt` video settings (`sdtv_mode`, `sdtv_aspect`, overscan).

PAL support, including a PAL image set in the installer, is planned future work (see [docs/PLAN.md](docs/PLAN.md), section 9a).

## Help and contributing

- **Questions:** [Q&A Discussions](https://github.com/TheDotEater/240mp-splash-screen/discussions/categories/q-a). **Ideas:** [Ideas Discussions](https://github.com/TheDotEater/240mp-splash-screen/discussions/categories/ideas).
- **Bugs and hardware reports:** [Issues](https://github.com/TheDotEater/240mp-splash-screen/issues/new/choose). Problems in 240-MP itself go to [240-MP's tracker](https://github.com/anthonycaccese/240-MP/issues).
- **Contributing:** see [CONTRIBUTING.md](CONTRIBUTING.md). **Security problems:** see [SECURITY.md](SECURITY.md).

## Credits

[240-MP](https://github.com/anthonycaccese/240-mp), by anthonycaccese, is the retro media player this add-on is built for. Without it, this project wouldn't exist. The splash colors come from 240-MP's color schemes, and the fonts are the ones 240-MP uses.

The boot-image mechanism (kernel `fullscreen_logo` and initramfs firmware) follows the approach of
[raspberrypi/rpi-splash-screen-support](https://github.com/raspberrypi/rpi-splash-screen-support).

**Transparency note:** this project was developed with heavy use of Claude Code (an AI coding assistant). I've reviewed the work and tested it on my own 3B+ and Pi 4 (installing, everyday use, updating and uninstalling) to make sure it won't harm an existing 240-MP setup. It never modifies 240-MP itself, and uninstalling restores the original boot settings.

## License

This project is licensed under the GNU General Public License, version 3 or (at your option) any later version (`GPL-3.0-or-later`). See [LICENSE](LICENSE) for the full text.

The 240-MP logo (`assets/logo.svg`) belongs to the [240-MP](https://github.com/anthonycaccese/240-mp) project and is used with its maintainer's permission. It isn't covered by this project's license.

Bundled fonts keep their own licenses (see [assets/fonts/README.md](assets/fonts/README.md)):
- **VCR OSD Mono** by Riciery Santos Leal: "100% Free" per its [dafont listing](https://www.dafont.com/vcr-osd-mono.font).
- **GNU Unifont**: SIL Open Font License 1.1.
