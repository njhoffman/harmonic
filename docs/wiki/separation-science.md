# How stem separation works

## A recording is a sum

A mixed recording is, to a good approximation, the sum of its parts: the vocal, drums, bass and
everything else add sample by sample. Separation tries to undo that sum from the result alone.
It is underdetermined: infinitely many sets of signals add up to the same mix. Every method
therefore relies on knowledge of what voices and instruments usually sound like.

## Time and frequency

Most methods look at a [spectrogram](glossary.md#spectrogram): the short-time Fourier transform
splits the audio into overlapping frames (tens of milliseconds) and each frame into frequency
bins. Different sources often occupy different regions of this time-frequency plane: a kick drum
is short and low, a sung vowel is a stack of harmonics that glides in pitch, a hi-hat is
broadband noise at the top. Where sources occupy different cells, separation is easy; where they
share cells, it is ambiguous.

## Masks

The classic approach estimates a **mask**: for each time-frequency cell, the fraction that
belongs to the target. Multiplying the mixture spectrogram by the mask and inverting the
transform gives the target; the rest is the residual. An ideal ratio mask, computed with access
to the true stems, is a common upper bound. Mask-based systems cannot create energy that is not
in the mix, but they cannot split a cell that two sources share either.

## Learned separators

Neural networks learn masks or waveforms directly from large sets of multitrack recordings.
Open-Unmix and Demucs are well-known examples trained for four fixed stems (vocals, drums,
bass, other) on data such as [MUSDB18](glossary.md#musdb18). They are fast and well measured, but
the stems are fixed in advance.

## Prompted, generative separation

[SAM Audio](glossary.md#sam-audio), which Harmonic uses, is prompted: a text description
(`singing voice`, `drums playing`) selects what to extract, so any describable sound can be a
target. It is generative: instead of masking the mix, it produces the target audio with a
learned model conditioned on the mix and the prompt (Harmonic runs it with a fixed seed and a
midpoint ODE solver, step 0.0625). Two consequences matter for accuracy:

- **It always returns something.** Asked for drums in a song without drums, a generative model
  still produces a plausible "drums" track, usually by taking another instrument. This is
  [fill-in](glossary.md#fill-in), and it is why Harmonic needs presence.
- **Target and residual are separate estimates.** The residual is predicted alongside the target,
  so the two only approximately add up to the input.

The prompt's wording matters. `man singing` and `singing voice` both extract vocals, but the
gendered prompt describes a voice type: it fell to a median gain of 0.45 on sparse-drum tracks
and 0.69 on high-register leads, where `singing voice` held 0.85-0.91.

## Presence detection

Whether the prompted sound is playing at all is a separate question from what it sounds like.
Harmonic answers it with PE-A-Frame (`facebook/pe-a-frame-large`), a span predictor that gives,
for every 40 ms frame of the input, a probability that the prompt's sound is present. It sees
the input audio, not SAM's output, so fill-in does not fool it. Anchoring SAM's separation on
these spans did not reduce fill-in in the MUSDB18 study, so Harmonic keeps presence as a
separate signal and applies it afterwards as a [gate](glossary.md#presence-gate).

## Context and chunks

The model separates a bounded excerpt at a time (at most 30 s). A full song is cut into
[chunks](glossary.md#chunk) that overlap, each separated independently and then joined. How much
audio a chunk holds is its [context window](glossary.md#context-window). Context can help (the
model hears more of the instrument) or hurt (more competing material), and every join is a
[seam](glossary.md#seam) where two independent estimates must agree. See
[What makes it hard](difficulties.md) for what goes wrong there.
