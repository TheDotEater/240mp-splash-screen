# Contributing

Thanks for your interest! This is a small, independent add-on for [240-MP](https://github.com/anthonycaccese/240-MP), maintained in spare time.

## Where things go

- **Bugs:** open an issue with the **Bug report** form.
- **Testing on new hardware or video setups** (PAL especially, HDMI, other Pi models): open an issue with the **Hardware or PAL test report** form. Reports that it works are just as useful.
- **Questions:** [Q&A Discussions](https://github.com/TheDotEater/240mp-splash-screen/discussions/categories/q-a).
- **Ideas and feature requests:** [Ideas Discussions](https://github.com/TheDotEater/240mp-splash-screen/discussions/categories/ideas).
- **Problems in 240-MP itself:** [240-MP's tracker](https://github.com/anthonycaccese/240-MP/issues).
- **Security problems:** privately, see [SECURITY.md](SECURITY.md).

## Changing the code

The design and the reasons behind it are in [docs/PLAN.md](docs/PLAN.md); hardware findings are in [docs/HARDWARE-RESULTS.md](docs/HARDWARE-RESULTS.md). Each folder has a README explaining its part.

- **Python 3 standard library only** for everything that runs on the Pi. Raspberry Pi OS Lite ships Python 3, and nothing else should need installing.
- **Licence:** GPL-3.0-or-later. New source files start with `SPDX-License-Identifier: GPL-3.0-or-later`.
- **Run the tests** before opening a pull request (no Pi needed):
  ```
  python3 -m unittest discover -s bin/tests
  python3 -m unittest discover -s hwtest/tests
  python3 -m unittest discover -s tools/tests
  ```
- **Images:** after changing `themes/themes.json` or `assets/`, rebuild with `python3 tools/build_assets.py` (needs ImageMagick) and look at `dist/preview/`. See [tools/README.md](tools/README.md).
- **On a Pi:** anything touching boot settings, the redraw service or the installer should be tried on real hardware. [tools/README.md](tools/README.md) explains how to test a release build on a Pi, and [hwtest/README.md](hwtest/README.md) covers the hardware test kit.

Pull requests are squash-merged.
