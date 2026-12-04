# Project basics

Harmonic has three parts that never share a process: an offline analyzer in Python, a native
player in C++, and an isolated separation worker that runs on a GPU host. They meet through
files with checksums, so every stage can be repeated and checked.

## The pipeline

1. **Decode.** The analyzer decodes the recording with FFmpeg to canonical stereo float32 PCM at
   48 kHz. Its SHA-256 (`pcm_sha256`) ties every later artifact to these exact samples.
2. **Analyze the mix.** Features are extracted every 960 samples (50 frames per second): RMS,
   peak, onset strength and a 64-band spectrum. They are written to a [feature bundle](glossary.md#feature-bundle).
3. **Separate (optional, GPU).** The recording is cut into overlapping [chunks](glossary.md#chunk)
   and each chunk is sent to [SAM Audio](glossary.md#sam-audio) once per [prompt](glossary.md#prompt)
   (`singing voice`, `drums playing`, `bass guitar playing` by default). Each prompt returns a
   [target](glossary.md#target) and a [residual](glossary.md#residual). The same run measures
   [presence](glossary.md#presence) for every prompt.
4. **Stitch.** Chunks are joined with a half-cosine crossfade in each overlap. Presence is
   joined with a midpoint switch so that no chunk's unreliable edge second counts.
5. **Adapt.** Separated stems become extra streams in a newer bundle (schema 4), including
   [presence-gated](glossary.md#presence-gate) target and residual streams.
6. **Play.** The native player decodes the same recording, checks it against the bundle's
   checksums, and renders graphs or projectM presets in sync with the audio.

## Bundles

A bundle is a directory with `manifest.json` and Arrow files. The manifest records the source
checksums, the analysis settings, and every stream's checksum, coverage and provenance. Both the
Python reader and the native reader reject a bundle whose files or provenance do not match.

| Schema | Adds |
| --- | --- |
| 1 | The mix stream |
| 2 | SAM target and residual streams, with the separation report |
| 3 | Per-target presence streams (40 ms probabilities) |
| 4 | Presence-gated target and residual streams for gated prompts, with the gate record |

## The SAM worker

The worker in `workers/sam_audio/` has its own Python 3.11 environment with CUDA and the model
weights. It runs only on the GPU host (an AWS Blackwell instance, created and removed per run).
The desktop prepares jobs and plans, which carry the input samples and their checksums; the GPU
host returns results that are validated against those checksums before anything uses them.

## Commands

| Command | Does |
| --- | --- |
| `just analyze AUDIO BUNDLE` | Analyze a recording into a mix bundle |
| `just play BUNDLE` | Play a bundle in the native player |
| `just sam-prepare-song AUDIO PLAN` | Cut a song into chunks for the GPU worker (20 s chunks, 2 s overlap) |
| `just sam-stitch PLAN CHUNKS OUT` | Validate and join chunk results into full-length stems |
| `harmonic-sam overlap-bleed PLAN RESULTS` | Measure chunk-to-chunk consistency of a target |
| `just sam-musdb-analyze ...` | Presence thresholds and separation quality over a MUSDB18 run |
| `just web` | Build and serve the web interface (explorer and this wiki) |
| `just test` | Build the native player and run every test |

## Data layout

Recordings, bundles and separation results live under `data/`, which Git ignores. Existing
results are never modified; new analysis goes into new directories, so earlier evidence keeps
its checksums. Evidence for each finding is listed in `TODO.md` with its directory.

## Versions

Every finished change bumps the version in `pyproject.toml`, `CMakeLists.txt`, the Python
package and `uv.lock` together (`just bump`), and gets a `CHANGELOG.md` entry and an annotated
Git tag (`just release`).
