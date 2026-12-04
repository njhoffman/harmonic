# Glossary

Terms are grouped by topic; each heading is a link target (for example `glossary.md#presence`).

## Audio and features

### Mix
The finished recording: all sources summed. In MUSDB18 cases, the input SAM receives (which may
be a mix with some stems removed).

### Stem
One source of a mix as a separate recording (vocals, drums, bass, other).

### Reference stem
A true stem from the multitrack session, as supplied with [MUSDB18](#musdb18). It is the ground
truth for scoring. Harmonic labels a stem present in a second when it is in the input and its
level is within 40 dB of the track's loudest stem second (`ACTIVE_DB`). Billie Jean and other
released songs have none.

### RMS
Root-mean-square level of a signal over a window, here one second; shown in dBFS (decibels
relative to full scale, 0 dBFS = the loudest a sample can be). -20 dBFS is a typical mix level;
below -60 dBFS is effectively silent.

### Spectrogram
The short-time Fourier transform of a signal: energy per frequency bin per short frame. Harmonic
features use 4096-sample Hann windows every 960 samples and 64 log-spaced bands from 20 Hz to
24 kHz.

### Onset
Positive change of the band amplitudes from one frame to the next; a measure of "something
started", not a beat prediction.

## Separation

### SAM Audio
The prompted, generative separation model Harmonic uses (`facebook/sam-audio-large-tv`, pinned
revision). It takes an excerpt of at most 30 s and a text [prompt](#prompt) and returns a
[target](#target) and a [residual](#residual).

### Prompt
The text that says what to extract: `singing voice`, `drums playing`, `bass guitar playing` by
default. Also used for presence.

### Target
SAM's estimate of the prompted sound alone.

### Residual
SAM's estimate of everything except the prompted sound. Target and residual are predicted
separately, so they only approximately sum to the input.

### Fill-in
Audio in a target where the prompted sound is absent. A generative model always returns
something, typically another whole instrument; the median absent target holds 51-69% of the
input level.

### Leakage
Other stems' signal in a target (also called bleed). Measured on MUSDB18 as the positive gain of
each non-prompted stem into the target, summed.

### Target gain
How much of the expected reference stem reached the target: the projection of the target onto
the stem, relative to the stem (after mean-centring and lag alignment). 1.0 is all of it.

### Context window
How much audio SAM sees in one job. On MUSDB18: 10 s (two jobs, ctx10a and ctx10b), 20 s (one
job) and 30 s (one job with 5 s more on each side) over the same 20 s core.

### Chunk
One overlapping excerpt of a full song, separated on its own. Full songs default to 20 s chunks
with 2 s overlap.

### Seam
The overlap between two chunks, where their estimates are crossfaded. Bleed and level can step
at a seam because each chunk decides on its own.

### Stitching
Joining chunk results into full-length stems: a half-cosine crossfade for audio, a midpoint
switch with a 0.2 s crossfade for presence (`midpoint_switch_v1`). Validation recomputes both from
the retained chunk reports.

### Overlap disagreement
Chunk-to-chunk inconsistency measured without references. In each overlap, both chunks
separated the same audio; the value is the difference in the share of a band's energy each put
in its target (bass 30-150 Hz, low-mid 150-500 Hz, vocal 500-4000 Hz, high 5-12 kHz), over the
centred 2 s. Below 0.10 is consistent; above 0.25 is a clear step. `harmonic-sam overlap-bleed`.

## Presence and decisions

### Presence
The probability, every 40 ms (1920 samples), that the prompt's sound is present in the input,
from the PE-A-Frame span predictor (`facebook/pe-a-frame-large`). The explorer averages it per
second. It is measured on the input, so fill-in cannot raise it.

### Clip mean
The rolling mean of per-second presence over a short window (6 s by default, the length of the
listening clips), kept inside one job. It shows whether a passage as a whole reads as present.

### Threshold
The presence cutoff above which a second is accepted. Defaults are the wide-run best cutoffs:
0.36 `singing voice`, 0.16 `drums playing`, 0.36 `bass guitar playing`, 0.10 `man singing`, 0.06
`woman singing`. The best cutoff varies by song, but no label-free choice beat the fixed ones.

### Decision
The outcome for one second at the threshold. With a reference: accepted while present (correct),
rejected while absent (correct), a miss (present, rejected) or a false alarm (absent, accepted).
Without a reference, only accepted or rejected.

### Balanced accuracy
The mean of the share of present seconds accepted and the share of absent seconds rejected.
Unlike plain accuracy, it is not inflated when one class dominates.

### AUC
Area under the ROC curve: the probability that a random present second gets higher presence
than a random absent one. It measures ranking at every threshold at once; 0.5 is chance.

### Presence gate
The bundle-level gate (schema 4, `presence_hold_ramp_v1`): a presence frame is open when any
frame within 13 frames (0.52 s) on either side reaches the threshold; the open state is smoothed
to a 50 ms ramp. The gated target is the target times the gain; the gated residual takes back what
was removed. Applied to `singing voice` and `drums playing` only.

### Composite score
The explorer's single ranking number for a prompt and context: the mean of stem gain,
1 - leakage, presence balanced accuracy and 1 - absent fill-in.

## Evaluation

### MUSDB18
A research dataset of multitrack songs with vocals, drums, bass and other stems. Harmonic's wide
run used 16 tracks chosen to cover high and low registers, quiet passages, instrumental
sections and sparse drums.

### Case
One input built from reference stems: `mix`, `vocal-only`, `accompaniment-only`, `no-drums`,
`no-bass`, `instrumental` (a section without vocals), and the context variants of the mix.

### Listening packet
Short WAV clips of the same seconds of mix, target and residual with a playlist and a notes
table; the owner's notes decide what the measurements cannot.

### Feature bundle
A directory with `manifest.json` and Arrow streams of features for a recording, with checksums
and provenance for everything. Schema 4 adds presence-gated streams.
