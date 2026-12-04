# Measures that increase accuracy

Each measure below is in use or was tested. Evidence for each is in `TODO.md` and
`CHANGELOG.md` under the version given.

## Choose the prompt by measurement

`singing voice` replaced `man singing` as the vocal prompt (v0.24.0): it had the best vocal gain
in every register group on MUSDB18 (median 0.85-0.91), the best presence AUC (0.979), and kept
Billie Jean's vocal where `man singing` lost whole chunks. Alternatives were compared on the same
audio and settings, then by listening.

## Gate targets on presence

The [presence gate](glossary.md#presence-gate) (v0.25.0) silences a target where presence stays
below the threshold and moves that audio into the residual, so the pair still adds up to the
mix. It opens 0.52 s early and holds 0.52 s after presence drops, so short misses do not cut a
word, and it ramps over 50 ms to avoid clicks. Only prompts whose threshold rejected every
absent target by ear are gated: `singing voice` (0.36) and `drums playing` (0.16).

## Use validated, fixed thresholds

Thresholds are the cutoffs with the best [balanced accuracy](glossary.md#balanced-accuracy) on the
wide MUSDB18 run. Per-song cutoffs would do better (the per-track best averages 0.968 for vocals
against 0.936 fixed), but they need labels. Label-free choices from a song's own presence (Otsu,
a halfway Otsu, a two-component mixture) did not beat the fixed cutoffs on average, so the fixed
values stay.

## Keep presence away from chunk edges

Full-song presence switches chunks at each overlap's midpoint (v0.26.0) instead of crossfading,
so neither chunk's unreliable first or last second contributes.

## Choose chunk length and overlap with both measures and ears

On MUSDB18, 10 s context gave slightly better vocal gain than 20 s (0.880 against 0.862), but
on a full song shorter chunks mean more seams and more switching. By ear, 20 s with 2 s overlap
beat 10 s on Billie Jean and is the default. Measured consistency favours 30 s with 4 s overlap
(bass disagreement median 0.04 against 0.10); it becomes the default only if it also wins by ear.
`harmonic-sam overlap-bleed` measures any run.

## Measure with references, confirm by listening

- **Reference cases** (vocal only, accompaniment only, no drums, no bass, instrumental) separate
  "kept the stem" from "invented a stem".
- **Listening packets** play the mix, target and residual of the same seconds in a fixed order,
  and notes are written per clip. Several decisions changed after listening: the label rule was
  wrong for set 21, bass presence was shown to fire on guitar, and the vocal prompt changed.

## Ideas not yet adopted

- A bass presence prompt that does not fire on guitar.
- Per-material thresholds, if material type can be detected without labels.
- Multiple candidates per chunk with re-ranking (the worker supports it; it costs GPU time).
- Anchoring separation on predicted spans: tested, it did not reduce fill-in (0.606 against 0.607).
