# What makes it hard

## Sources share frequencies

A bass guitar and a kick drum overlap below 150 Hz; a distorted guitar and a voice share the
mid range; cymbals and sibilants share the top. Where two sources occupy the same
time-frequency cells, any separator has to guess how to split the energy, and the guess changes
with context. This is the root of [leakage](glossary.md#leakage).

## A prompt is an interpretation

A text prompt is matched against what the model learned the words mean. `bass guitar playing`
fires on guitar: on the wide MUSDB18 run its presence rejected only 69% of absent-bass seconds,
and owner listening heard guitar in every high-presence absent-bass target. `man singing`
describes a voice type rather than "the lead vocal" and breaks on high registers. The same
sound can satisfy several prompts, and one prompt can match several sounds.

## Absent targets are filled in

A generative separator asked for something that is not there still returns audio. In the wide
run only 6 of 145 absent targets stayed quiet; the median absent target held 51-69% of the
input level. Missing vocals were replaced by drums or guitar, missing drums by bass, missing
bass by guitar. Without [presence](glossary.md#presence) this [fill-in](glossary.md#fill-in) is
indistinguishable from a real but quiet part.

## Presence is uncertain at edges and in quiet passages

Presence is computed per excerpt, and a job's first second is unreliable: `singing voice` missed
27% of present first seconds and 12% of last seconds, against 5-7% elsewhere. Quiet passages,
breaths and long reverb tails sit near the threshold. The best threshold also varies by song
(0.14-0.56 for vocals), and nothing in a song's own presence values predicts it reliably.

## Chunks disagree

Full songs are separated in independent chunks. Each chunk makes its own choices about
ambiguous energy, so bleed changes in steps at [seams](glossary.md#seam), and a whole chunk can
lose the target: with `man singing` at 20 s, Billie Jean's vocal vanished for 1:48-2:25, two
whole chunks. Shorter chunks mean more seams; longer ones mean more competing material per job.

## Labels and measurements have limits

The MUSDB18 presence label is a level rule (within 40 dB of the loudest stem second), so a
faint but audible part can be labelled absent. MUSDB18 tracks are 20-30 s excerpts of mostly
independent productions, not commercial masters; results can shift on a heavily produced song.
Separated outputs are mono (the stereo input is averaged), so stereo placement cannot help.

## Generative output varies

A generative model with a fixed seed is repeatable, but a different seed, chunk boundary or
context gives a different, equally plausible answer. The vocal target of the all-prompt 20 s run
matched the vocal-only run sample for sample because the seed and chunks were the same; moving
the chunk boundaries (20 s with 4 s overlap) changed where the steps fell.
