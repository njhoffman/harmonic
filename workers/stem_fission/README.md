# Stem Fission worker

Separates prepared excerpt jobs (the SAM worker's `job.json` and `input.npy`)
into vocals, drums, bass and other with Meta's
[Stem Fission](https://github.com/facebookresearch/stem-fission), pinned to
commit `68b464ecb92f6d6b60747e52a46279b77e401db5` (MIT code and weights).

```sh
just stem-fission-sync        # uv sync --project workers/stem_fission --frozen
just stem-fission-weights     # data/models/stem-fission, resumable, hash-checked
just stem-fission-doctor
just stem-fission-run JOBS OUTPUT [--model=v1-Large] [--dtype=fp32] [--device=cpu]
```

`JOBS` is a job directory or a directory of them. A job whose
`OUTPUT/<job>/report.json` exists is skipped, so rerunning the same command
resumes; a job is written to `OUTPUT/.<job>.partial` and renamed when complete.
A finished result made with another model, other settings (dtype, quality,
passes, overlap) or a changed job stops the run: use another `OUTPUT`. The
device may differ. An interrupted weight download resumes where it stopped.

## On a 4 GB card

Measured on Minerva's GTX 960 (sm_52, driver 580) on 2026-12-30 with 30 s of
Billie Jean and v1-Small:

| Run | Result |
|---|---|
| GPU, one pass, fp32 or fp16 | Out of memory: the desktop holds about 0.93 GB |
| CPU (12 threads), fp32 | 480 s, 0.06x real time |
| GPU, two passes, fp16 | 120 s, 0.25x real time; peak 0.9 GB, then 2.1 GB |

Two passes run the encoder over every 8-second chunk, keep its features in
host memory, move the encoder off the GPU, then run the separator. The chunk
order, windows and cross-fades are the pipeline's own. The fp16 stems match
the CPU fp32 run within 58–66 dB SNR. PyTorch's CUDA 12.6 builds still include
Maxwell code; newer CUDA builds may not. v1-Large (about 7 GB at bf16) needs a
bigger GPU.

## Result contract

`report.json` (`harmonic.stem-fission-result.v1`): the job's SHA-256 and
source identity, its sample range, 48 kHz mono, the channel reduction
(arithmetic mean, no gain normalization), the model id, name, code revision
and weight SHA-256s, the settings (dtype, quality, refinement passes, chunk
overlap, two-pass, device), each stem's file and SHA-256, and the runtime
(device, package versions, seconds, real-time factor, peak VRAM).
`harmonic stem-fission score-musdb` validates every result before scoring it.
