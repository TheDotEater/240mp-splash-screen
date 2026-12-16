# Fonts

Used at **build time only** by `tools/build-assets.sh` to draw text into the fallback splash (PLAN D7). They are not installed on the Pi.

These are the same fonts 240-MP uses, so the splash text matches the app:

| File | Font | Role | License |
|---|---|---|---|
| `VCR_OSD_MONO_1.001.ttf` | VCR OSD Mono 1.001, by Riciery Santos Leal (mrmanet) | Primary | "100% Free" per its [dafont listing](https://www.dafont.com/vcr-osd-mono.font) (no other licence text exists); see `LICENSE-vcr-osd-mono.txt` |
| `unifont.otf` | GNU Unifont 15.1.01 | Fallback for glyphs VCR OSD Mono lacks | SIL OFL 1.1 (or GPL-2.0+ with font embedding exception); see `LICENSE-unifont.txt` |

Both are redistributed unmodified. They and their license files were copied from 240-MP's `assets/fonts/` (commit `6370c4a3dfd4f60d1d9d9ecce2b55222d79814be`). The license files' wording was adapted to name this project; the license terms are unchanged.

SHA-256:

```
01918d86cb163a715dcb97165b997256734dfcc9f550beeb7c142fa4a064cf1c  VCR_OSD_MONO_1.001.ttf
2498b80f9664fef91e6988d7e082146a2082a7e7bb4a2deb2fbf9a365aa2970c  unifont.otf
```
