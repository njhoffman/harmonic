# License review

Reviewed 2026-12-31 against the pinned revisions in `workers/*/pyproject.toml`,
the license files at those revisions, the installed package metadata, and the
license tags of the model repositories. This is an engineering reading, not
legal advice.

## Summary

| Use | Status |
|---|---|
| Private, local use of everything here | No conflict found |
| Publishing this source repository | Nothing third-party is bundled, but the repository has no license of its own |
| Shipping the analyzer and player | Possible; needs an LGPL FFmpeg build, license notices, and a decision on presets |
| Shipping or hosting Stem Fission separation | MIT code and weights; the CUDA libraries have their own terms |
| Shipping or hosting SAM separation, noncommercial | Allowed; pass on the SAM License |
| Shipping or hosting SAM separation, commercial | Blocked until the Perception Models question below is answered |

## Decisions still open

1. **Harmonic's own license.** The GitHub repository is public and has no
   `LICENSE`, so others may read it but have no permission to use, change or
   redistribute it. Choose a license, or keep it this way on purpose.
2. **Perception Models, before any commercial use of SAM.** See below.
3. **Presets, before shipping any.** See below.

## Analyzer and player

| Component | License | If binaries are shipped |
|---|---|---|
| NumPy | BSD-3-Clause and other permissive terms | Include the notices |
| PyArrow / Arrow C++ | Apache-2.0 | Include the license and NOTICE |
| SDL3 | zlib | No notice required in binaries |
| JsonCpp | MIT or public domain | Include the notice |
| FreeType | FreeType License or GPL-2.0 | Choose the FreeType License and credit it |
| Fontconfig | MIT-style | Include the notice |
| FFmpeg libraries | LGPL-2.1+, or GPL by build options | See below |
| libprojectM (optional) | LGPL-2.1+ | Link dynamically, offer its source, allow replacing it |
| React, React DOM, marked (web) | MIT | Include the notices in the built page |

**FFmpeg.** The player links libavformat, libavcodec, libavutil and
libswresample. Ubuntu's build is configured with `--enable-gpl` (x264, x265 and
others), so a package that included those libraries would fall under the GPL.
Harmonic only decodes audio, so an FFmpeg built without `--enable-gpl` and
`--enable-nonfree` is enough and keeps it under the LGPL. Using the system's own
FFmpeg, as now, ships nothing.

**Presets and textures.** Harmonic ships none; it reads `~/.projectM`. The
preset packs' own `LICENSE.md` says almost no preset was released under a
specific license, that each author theoretically holds full copyright, and that
the packs only assume a public-domain status. The texture pack states no license.
Do not bundle either without accepting that risk; let users install them.

## Separation engines

### Stem Fission

Code and weights are MIT; the encoder weights derive from PupuM2D, also MIT.
Both notices must go with any copy.

### SAM Audio

| Component | License | Used by the worker |
|---|---|---|
| `sam-audio` code and `sam-audio-large-tv` weights | SAM License (2025-11-19) | Yes |
| `dacvae` | Apache-2.0 | Yes |
| `perception-models` package | Declares FAIR Noncommercial; ships two licenses | Yes, `core` only |
| `pe-a-frame-large` weights (presence) | Apache-2.0 | Yes |
| `t5-base` weights (text encoder) | Apache-2.0 | Yes |
| `ImageBind` | CC BY-NC-SA 4.0 | Imported when installed, never run |
| `laion-clap` fork | CC0-1.0 | Imported when installed, never run |

**SAM License.** It permits use, modification and redistribution and has no
noncommercial clause. Redistributed SAM materials must stay under it with a copy
of the agreement, publications must acknowledge SAM, and military, weapons,
nuclear, espionage and sanctioned uses are excluded. It sets no separate terms
for outputs beyond disclaiming warranty. The user indemnifies Meta, and Meta may
change the agreement. The checkpoint is gated: each user must request access.

**Perception Models.** The package metadata declares the FAIR Noncommercial
Research License, which also forbids commercial use of *outputs*. The repository
itself carries two licenses: `LICENSE.PE` (Apache-2.0) for the Perception
Encoder and `LICENSE.PLM` (FAIR Noncommercial) for the Perception Language
Model, and its README labels the code Apache-2.0. Harmonic uses only the encoder
side (`core.audio_visual_encoder`; `sam-audio` also imports
`core.vision_encoder`), which suggests Apache-2.0, but no file says which license
covers the shared `core` package. Ask Meta, or get legal advice, before
commercial use.

**ImageBind.** The worker sets both rankers to `None`, so no ImageBind model is
built and its weights are never downloaded. `sam-audio` imports it inside a
`try`, so a distributed worker can leave the package out. Do that rather than
ship it.

### Both workers

PyTorch is BSD-style. The `nvidia-*` CUDA packages are mostly proprietary: an
image or installer that contains them must follow NVIDIA's redistribution terms.
Installing them from PyPI on the user's machine avoids this. The SAM environment
also holds LGPL packages (`soxr`, `chardet`, `dominate`) and MPL-2.0 ones
(`certifi`, and parts of `tqdm` and `orjson`); these only need their notices and
source offers if an environment is shipped.

## Data

- **Recordings and stems.** A model's license gives no rights in the song.
  Separated stems, and bundles that contain audio, are as restricted as the
  recording they came from.
- **MUSDB18** is for noncommercial use. Keep its audio and anything derived from
  it local; publish only measurements.
- **LRCLIB** states no license for its lyrics. Fetched lyrics are for personal
  use and must not be shipped or hosted.

## When to repeat this

When a pinned revision changes, when a dependency or model is added, and before
the first binary, image or hosted service.
