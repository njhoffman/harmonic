# What makes a target accurate

An accurate target holds all of the prompted sound, nothing else, and nothing at all where the
sound is absent. No single number captures that, so Harmonic measures several properties and
confirms them by listening.

## With reference stems (MUSDB18)

[MUSDB18](glossary.md#musdb18) tracks ship with their isolated stems, so Harmonic can build
[cases](glossary.md#case) (the full mix, the vocals alone, the mix without drums, ...) and know
exactly what each input contains.

| Measure | Question | Good |
| --- | --- | --- |
| [Target gain](glossary.md#target-gain) (expected-stem gain) | How much of the prompted stem reached the target? | above 0.85 |
| [Leakage](glossary.md#leakage) | How much of the other stems reached the target? | below 0.10 summed |
| [Fill-in](glossary.md#fill-in) | With the prompted stem removed, how loud is the target relative to the input? | silent (below 5%) |
| [Presence](glossary.md#presence) [balanced accuracy](glossary.md#balanced-accuracy) | Are present seconds accepted and absent seconds rejected? | above 0.9 |
| [AUC](glossary.md#auc) | Does presence rank present seconds above absent ones, at any threshold? | above 0.95 |

Gains are measured after mean-centring and with the best time lag, so a DC offset or a small
delay does not count as an error. The [reference label](glossary.md#reference-stem) for presence
is a rule (the stem is in the input and within 40 dB of the track's loudest stem second), which
is occasionally wrong for very quiet but audible parts.

The common benchmark measure, SDR (signal-to-distortion ratio), folds all errors into one
number. Harmonic reports the parts separately because they fail differently: a prompt can keep
the whole vocal (high gain) and still fill in an absent vocal with guitar (high fill-in).

## Without reference stems (real songs)

A released song has no stems, so nothing can be scored automatically. Harmonic uses:

- **Presence decisions**, shown but not scored.
- **[Overlap disagreement](glossary.md#overlap-disagreement).** In each chunk overlap two
  independent estimates of the same audio exist; how far they disagree on the share of each band
  in the target measures instability without any reference.
- **Level relations.** Target, residual and input [RMS](glossary.md#rms) per second; a target near
  the input level where the prompt is absent is fill-in.
- **Owner listening.** Short clips of the mix, target and residual, played in a fixed order, with
  notes written into a table per clip. Listening is the ground truth for real songs; it decided
  the vocal prompt (`singing voice`), the chunk length (20 s), and which presence thresholds hold.

## Consistency over a song

A target can be accurate in each chunk and still sound wrong across a song if chunks disagree:
bass appears in one chunk's vocal target and not the next, or the vocal level steps at a
[seam](glossary.md#seam). On Billie Jean, 20 s chunks with 2 s overlap disagree on the vocal
target's bass share by a median of 0.10; 30 s chunks with 4 s overlap by 0.04.

## Timing

Features are only useful if they line up with the audio. Separated stems keep the source sample
coordinates (no shifting or gain correction), the stitcher checks that crossfade weights sum to
one, and the player checks the decoded PCM against the analyzer's checksum before playing.
