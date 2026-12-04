# Using the explorer

The explorer shows presence, decisions and levels for every separation result on this computer,
and plays any segment of the input, target or residual.

## Running it

```sh
just web-install   # once: installs the front-end packages into web/node_modules
just web           # builds the app and the explorer data, then serves http://127.0.0.1:8888/
```

`just web` reads the runs listed in `web/sources.json`; runs that are missing on this computer
are skipped. The data and a cache of input audio go to `build/web/`. Nothing under `data/` is
changed, and the server only answers on 127.0.0.1. To view it from another computer, forward the
port over SSH: `ssh -L 8888:127.0.0.1:8888 HOST`, then open `http://127.0.0.1:8888/` there.

## Overview

- **Warnings, hints and suggestions** are computed from the data at the current thresholds.
- **Prompt and context ranking** orders each prompt at 10, 20 and 30 s of context by a
  [composite score](glossary.md#composite-score) or any of its parts.
- **Song versions** ranks full-song runs by [overlap disagreement](glossary.md#overlap-disagreement).
- **Separation cases by prompt** shows per-second decisions per [case](glossary.md#case).

## Timeline

Choose a song, then cases and [context windows](glossary.md#context-window) (MUSDB18) or versions
(full songs), prompts and layers. Every lane has up to three panels on one time axis:
[presence](glossary.md#presence) with its [clip mean](glossary.md#clip-mean) and
[threshold](glossary.md#threshold); levels in dBFS ([RMS](glossary.md#rms) of target, residual and
input); and [target gain](glossary.md#target-gain) where reference stems exist. Below them, the
[decision strip](glossary.md#decision), the reference strip and the gate strip. Shaded bands mark
chunk overlaps ([seams](glossary.md#seam)).

- **Click** a second to play the target from there (6 s).
- **Drag** to select a segment: a panel lists statistics for every visible lane, with buttons to
  play the input, target or residual and to pin the segment.
- **Highlight** shades misses, false alarms or accepted seconds.
- **Tuning** changes the clip-mean window and each prompt's threshold; every table follows.

## Compare

Pinned segments side by side, and the three context windows over the same 20 s core of a MUSDB18
track.

## Help

Every legend item has a "?" with what it is, why it matters and how to read its values, linked
to its [glossary](glossary.md) entry.
