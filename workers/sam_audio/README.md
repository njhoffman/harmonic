# SAM Audio excerpt and full-song worker

The owner has access to [`facebook/sam-audio-large-tv`](https://huggingface.co/facebook/sam-audio-large-tv).
This directory prepares a **Linux x86_64 GPU worker** separate from Harmonic's
analyzer/player environment. The locked runtime, package imports, CUDA operation,
checkpoint authentication, and three prompted separations passed on an AWS
NVIDIA Blackwell worker on 2026-11-19. Returned artifacts passed validation;
the owner approved the three excerpt target/residual pairs by listening. The
v0.12.0 full-song run also passed artifact/feature checks and chunk resume; vocal
consistency, seam listening, and detailed alignment/gain review remain open. No model weights were downloaded locally.

Minerva has a GeForce GTX 960 with 4 GiB VRAM, NVIDIA driver 580.178.04, and
16 GB host RAM. Its desktop supports NVIDIA OpenGL 4.6. The isolated Python
environment can be installed with `just sam-sync`, but installation does not
establish inference readiness: this Maxwell GPU is outside the pinned PyTorch
CUDA 12.8 wheel's supported architectures and lacks the memory used in the
validated benchmark. Keep inference on a suitable GPU host. The selected
`checkpoint.pt` alone is 14,861,356,211 bytes (14.86 GB), before
auxiliary models and initialization/activation memory. There is no verified VRAM
or host-RAM minimum for this checkpoint here. Use a GPU host with suitable capacity
and a driver supporting the pinned CUDA 12.8 wheels. TorchCodec also requires
compatible shared FFmpeg libraries; see its [installation guide](https://github.com/meta-pytorch/torchcodec#installing-torchcodec).

## Prepare locally

```sh
just sam-prepare 'data/tracks/Michael Jackson - Billie Jean.mp3' \
  data/sam-jobs/billie-jean-v0.7.0 30 10
```

The supplied recording already has a prepared 10-second job at
`data/sam-jobs/billie-jean-v0.7.0/`. Preparing requires a new output directory.
The job contains `job.json` and `input.npy`: a stereo float32 excerpt from the
canonical 48 kHz decode, original file/PCM checksums, integer source sample offset,
model/code revisions, prompts, and seed. Default prompts are `singing voice`
(before v0.24.0: `man singing`), `drums playing`, and `bass guitar playing`. To replace them:

```sh
.venv/bin/harmonic-sam prepare '/path/track.flac' --output data/sam-jobs/custom \
  --start 20 --duration 8 --target piano='piano playing' --target vocals='woman singing'
.venv/bin/harmonic-sam inspect data/sam-jobs/custom
```

Excerpts are capped at 30 seconds for the initial experiment. Only the job
directory needs transferring to the GPU host; the full original recording is not
required there. Transfer is manual; these commands do not upload audio or start
paid infrastructure. Keep both files unchanged when copying a job.

## Set up and run on the GPU host

### AWS preparation status (2026-11-19)

AWS credentials and the applied On-Demand G/VT quota in `us-east-2` are verified.
The quota is now **16 vCPUs**. Request
`ed60a5c9da934e36bad6a3d48ebdd8953QpyhnV2` is `CASE_CLOSED`; the applied quota,
rather than the request status alone, confirms the increase:

```sh
aws service-quotas get-requested-service-quota-change --region us-east-2 \
  --request-id ed60a5c9da934e36bad6a3d48ebdd8953QpyhnV2
aws service-quotas get-service-quota --region us-east-2 \
  --service-code ec2 --quota-code L-DB2E81BA
aws freetier get-account-plan-state --region us-east-1
```

The selected candidate is one `g6e.4xlarge`: NVIDIA L40S (45,776 MiB reported
GPU memory), 128 GiB host RAM, and 16 vCPUs. The Price List API quoted
$3.00424 per Linux On-Demand instance hour in Ohio on 2026-11-19, before storage
and networking. Regional support does not reserve capacity or prove model fit.

The first launch was rejected with `InvalidParameterCombination` because the
account was on the **Free plan**, which excludes this GPU instance. A quota
increase does not remove account-plan restrictions. The owner approved and
completed a console upgrade to the Paid plan after the upgrade API returned
`ResourceNotFoundException`. The account plan is now `PAID` / `ACTIVE`.
Remaining credits carry over; usage beyond applicable credits becomes billable.
See [AWS account-plan documentation](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html).

Both `g6e.4xlarge` and `g6e.2xlarge` returned `InsufficientInstanceCapacity` in
all three Ohio availability zones. Omitting the zone for `g6e.4xlarge` also
failed. A `g7e.4xlarge` launched in `us-east-2c`: NVIDIA RTX PRO 6000 Blackwell
Server Edition (97,887 MiB reported GPU memory), driver 595.112.07, 128 GiB
nominal host RAM, and 142 GiB initially available root disk space. The Price
List API quoted $3.99816 per Linux On-Demand hour before storage/networking.
The locked runtime and CUDA tensor operation passed, and the model completed
the prepared excerpt. The subsequent full-song profile is recorded below;
L40S compatibility and longer chunk settings remain unverified.

The worker uses Amazon-owned Deep Learning Base OSS NVIDIA Driver Ubuntu 24.04
x86_64 AMI `ami-0d869b870d11ff1da` (2026-11-17), an encrypted 200 GiB gp3 root
volume with deletion on termination, IMDSv2, and Session Manager access with no
inbound ports. A two-hour shutdown timer was verified active. Resolve the
current AMI and pricing again on future launches. Retrieve logs and results
before terminating the worker; stopping alone leaves billable storage.

A private temporary transfer bucket, scoped EC2/SSM role and instance profile,
security group, and launch template supported the run. The instance, root
volume, transfer bucket, SecureString, role, instance profile, launch template,
and security group were removed after retrieval. Final queries found no active
test instances, tagged test volumes, or authentication parameter. The normal
shutdown was delayed; force termination with OS shutdown bypass completed.
Identifiers, command scripts, archives, and hardware records remain in the
ignored local directory `data/aws-gpu/2026-11-19/`.
The unchanged 10-second job passed local contract/checksum inspection. The source
archive is published release `v0.10.1`; the job retains its `v0.7.0` identity.

Local Hugging Face login and authenticated access to the pinned checkpoint's
`config.json` passed on 2026-11-19; no model weights were downloaded locally.
The token was transferred through a restricted SecureString parameter using an
in-memory file; it was omitted from process arguments, user data, and logs.
The temporary role limited secret reads to this experiment's parameter. The
parameter was deleted after successful authentication/inference and retrieval
of the results.

### Worker commands

Use the matching published Harmonic source release on the GPU host. The initial
excerpt benchmark used `v0.10.1`; full-song commands require `v0.12.0` or later.
For resumes, preserve the original source and environment. The worker binds the
plan, auxiliary text revision, worker/lock, imported local modules, and recorded
runtime identity. Copy the prepared job there, then run from the repository root:

```sh
just sam-sync
just sam-auth
just sam-doctor
just sam-run data/sam-jobs/billie-jean-v0.7.0 data/sam-results/billie-jean-v0.7.0
```

`sam-sync` explicitly installs the large inference dependency set into
`workers/sam_audio/.venv/`. It does not modify the main `.venv/`. The baseline is
Python 3.11, torch/torchaudio 2.8.0, torchvision 0.23.0, TorchCodec 0.7.0,
xFormers 0.0.32.post2, CUDA 12.8 wheels, and NumPy 1.26.4. The pairings follow the
[PyTorch release installation instructions](https://pytorch.org/get-started/previous-versions/#v2-8-0)
and [TorchCodec compatibility matrix](https://github.com/meta-pytorch/torchcodec#installing-torchcodec).
The full transitive lock and exact Git commits live alongside this guide.
This combination passed imports, a CUDA tensor operation, and real inference on
the tested Blackwell host. Dependency resolution alone is not equivalent to
these runtime checks; other host/driver combinations remain unverified.

Authenticate interactively with the account granted checkpoint access. Do not
put tokens in jobs, tracked files, command arguments, or chat. The worker honors
the Hugging Face token cache and `HF_TOKEN`; diagnostics disclose presence only.
`just sam-doctor` works before installation and returns nonzero until prerequisites
are present. It downloads no weights and does not establish gated-repository
permission or prove inference works. `sam-run` fails before downloads if preflight
is incomplete. There is no automatic CPU fallback.

The worker's direct interface also supports help/version without dependencies:

```sh
python3 workers/sam_audio/worker.py -h
python3 workers/sam_audio/worker.py -v
./workers/sam_audio/.venv/bin/python workers/sam_audio/worker.py run JOB \
  --output NEW_RESULT_DIRECTORY
```

The main checkpoint revision is `b9fc94687ec044c570cbe30b8c28100cd056f1cb`;
SAM Audio source is `bb4c6999d2677c7402360e426afc01ddfad6dce0`. The worker downloads
that exact checkpoint snapshot and loads it through a local path: the pinned
upstream loader otherwise ignores its public revision argument. The auxiliary
text model is resolved to a commit and downloaded as an immutable snapshot; its
ID/revision is saved in the report. Excerpt runs default to the same pinned
commit as song plans (`sam_chunks.TEXT_REVISION`); `--text-revision` overrides it.

## Results and validation

Each prompt produces **an independent target/residual pair**. Targets can overlap;
vocals + drums + bass do not constitute an exclusive four-stem decomposition.
The processor averages the canonical stereo channels to mono. This loses stereo
width and can cancel anti-phase material; it is explicitly recorded in the job.
Outputs keep relative gain without loudness normalization or clipping.

The first baseline uses float32, one candidate, no automatic span prediction,
no temporal anchors, and a midpoint ODE step of 0.0625. Unused ranking/span models
are disabled in a temporary configuration; the Hugging Face cache stays unchanged.
The owner approved the initial excerpt by listening. Full-song prompt consistency
and controlled comparisons of these settings remain to be evaluated.

Successful runs atomically publish a new result directory containing float32 mono
48 kHz WAVs and `report.json`. The report records source/job/model hashes,
auxiliary revision, dependency versions, code/lock hashes, seed/settings, source
sample offset, per-target timings and CUDA memory, host peak RSS, and audio hashes,
RMS, peaks, and target-plus-residual error. The latter is a reconstruction
diagnostic, not a ground-truth separation-quality score. A seed does not guarantee
bitwise reproducibility across devices or dependency builds.

### Presence measurement

Before separating each prompt, the worker runs SAM Audio's frame-level span
predictor (`facebook/pe-a-frame-large`, pinned commit
`40187271298f84e2966d4518c88dde698540c9ad`) and stores its raw per-frame
probabilities as `pairs.NAME.presence`. Frames are 1920 samples (40 ms) and
frame `i` covers `[start + i*1920, start + (i+1)*1920)`. At most one trailing
padding frame is trimmed, and a SHA-256 of the float32 values is recorded. The
report's `presence_model` carries the ID, revision, frame size, and file
hashes. The probabilities only measure presence: separation stays unanchored
(`predict_spans` is false), because anchoring did not reduce fill-in (see the
span-predictor study below). No threshold is applied. Full-song stitching
blends chunk probabilities onto the song's 40 ms grid. Since v0.26.0 it uses
`midpoint_switch_v1` (recorded as `chunking.presence_blend`). Each overlap
takes the earlier chunk for its first half and the later chunk for its second
half, with a 0.2 s linear crossfade at the midpoint. Presence is unreliable in
a job's outer seconds: on the wide MUSDB18 run, `singing voice` missed 27% of
present first-second windows and 12% of last-second ones, against 5-7%
elsewhere. With the switch, neither chunk's edge second contributes. Songs
stitched earlier have no `presence_blend` and keep the audio crossfade, which
validation still accepts for them. Validation recomputes the recorded blend
from the retained chunk reports. Results from older workers carry no presence
data. They stay valid, with presence unknown rather than absent. A song whose
chunks mix measured and unmeasured reports is rejected.

Only trailing codec padding within one hop is trimmed; short/nonfinite output is
rejected. Preserving the start and exact frame count does not prove perceptual
alignment. Copy results back, then validate them against the unchanged job:

```sh
just sam-validate data/sam-jobs/billie-jean-v0.7.0 data/sam-results/billie-jean-v0.7.0
```

The owner approved listening to the experiment's target/residual files. They can
now be adapted into a schema-3 bundle with `just sam-features MIX JOB RESULT NEW`;
see [source features and graphs](../../README.md#sam-source-features-and-graphs).
The adapter validates WAVs, preserves mono levels and sample positions, and
retains the report and features without embedding separated audio. The original
stereo mix remains the playback source. Full-song chunking/overlap and completed
chunk resume are implemented below. Per-prompt checkpoints are temporary worker
state, not reusable catalog artifacts. Preserve the separated outputs for review.

## Full-song chunk workflow

The worker also accepts `run-song PLAN --output DIRECTORY` (or
`just sam-run-song PLAN DIRECTORY`). Prepare the complete recording locally with
`just sam-prepare-song AUDIO PLAN 20 2` (the default); each child remains a bounded excerpt
using the existing pinned model/settings. The song plan pins the auxiliary text
revision and binds source identity, all input/job hashes, sample coordinates,
prompts, seed, chunk duration, and overlap.

The worker validates plan PCM one chunk at a time. It compares the saved overlap
tail with the next chunk and incrementally hashes the unique samples. Stitching
uses chunk-sized float64 accumulators and a pending overlap tail, with blockwise
waveform statistics and direct WAV payload writes. It materializes mono source
PCM and whole-track float32 outputs locally; those allocations still scale with
recording length. The original canonical stereo PCM hash remains authoritative.

One model load serves all pending chunks. A matching existing output is resumed
only after validating completed WAVs and job/model/code/lock provenance. A
completion marker is published after every chunk validates, with per-invocation
new/reused counts. Each finished prompt pair is now atomically checkpointed in
`chunks/.NNNNNN-prompts/` with the job/run binding and waveform checksums. On
restart, validated prompts are reused and only unfinished prompts run again; the
checkpoint directory is removed after the complete chunk is published. Synthetic
interruption tests cover this recovery and reject changed bindings or damaged
WAVs. A real GPU out-of-memory recovery has not been exercised. Current workers
take an exclusive Linux file lock before opening or creating an output. A competing invocation
reports the busy output and exits before model setup. Keep the hidden
`.<output-name>.lock` file beside the output even after the process exits. The
operating system releases the lock on process exit, including a forced kill.
Run on a filesystem that supports file locking and use one worker release per
output. Resume older partial runs with the original worker release. Once a
restart verifies the binding and published chunks, it removes recognized chunk
scratch directories and `.completed.json.tmp` under the lock. Cleanup stays
inside the bound output and leaves symlinks and unrecognized chunk files in place.
The run binding includes Python and installed package versions, platform, CUDA,
GPU properties, and the NVIDIA driver version when exposed. New chunk reports
carry the binding hash. Stitching and both bundle readers verify that retained
chunks agree on that hash when present. Completed legacy reports can still be
read. The binding supports job-local resume and records version identity.

The CLI prints elapsed time from command dispatch through completion publication
and lock release. `completed.json` records each invocation's `timing_seconds`
and `elapsed_seconds_through_validation`. The JSON total ends before reading
and updating the completion history. Model setup includes downloads and loading.
Pending-chunk time includes writing chunk results and closing the model session.
Both stages are zero when every chunk is reused. The older elapsed fields keep
their original start after readiness, initial plan validation, and the reuse scan.

After retrieving results, `just sam-stitch PLAN CHUNKS NEW` applies complementary
half-cosine overlap-add to new full-length float WAVs and retains every original
chunk report and checksum. The local `sam-validate-song` and `sam-features`
commands verify/consume these results without model packages. See the
[full-song guide](../../README.md#full-song-sam-processing) for commands, overlap
metrics, retention rules, and the remaining listening check.

## First AWS GPU benchmark (2026-11-19)

The unchanged 10-second Billie Jean excerpt at source samples
1,440,000–1,919,999 completed on the `g7e.4xlarge` described above. Source release
`v0.10.1`, Python 3.11.18, torch 2.8.0+cu128, and the frozen worker lock were used.
The worker's source and lock hashes match the local files. Pinned checkpoint
SHA-256: `90e047269238c498c5abe0da6e6ba40859d152111d4a09f582a209027a33b72f`.
The auxiliary text model resolved to `google-t5/t5-base` at
`a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1`, which is now the default for
excerpt runs as well as song plans. The initial checkpoint/auxiliary download took 182.1 seconds.

| Target | Prompt | Separation time | Real-time factor | Peak allocated GPU | Peak reserved GPU |
| --- | --- | ---: | ---: | ---: | ---: |
| Vocals | `man singing` | 2.197 s | 0.220 | 17.255 GiB | 17.871 GiB |
| Drums | `drums playing` | 1.560 s | 0.156 | 17.256 GiB | 19.074 GiB |
| Bass | `bass guitar playing` | 1.562 s | 0.156 | 17.256 GiB | 19.074 GiB |

The three separation calls totaled 5.319 seconds; total worker elapsed time,
including initial downloads and loading, was 221.583 seconds. Peak host RSS was
29.855 GiB. These are single-run measurements for this excerpt and settings,
not full-song throughput or hardware minimums.

`just sam-validate` passed all three target/residual pairs: each WAV has 480,000
mono float32 samples at 48 kHz, no padding trim, and matching hashes, statistics,
source offset, and provenance. The source input/config and worker code/lock
hashes were checked independently after retrieval. All 20 output objects were
retrieved and their local sizes verified before AWS cleanup. Logs, original
float WAVs, `report.json`, `measurements.json`, and processor diagnostics are in
`data/aws-gpu/2026-11-19/` (ignored by Git).

A waveform correlation search of each target-plus-residual sum against the mono
input found zero global lag within ±4,800 samples (±100 ms). This does not
establish instrument-level or perceptual latency. Reconstruction RMS error was
0.091–0.093 against input RMS 0.209; best-fit reconstruction gain was
0.807–0.863. These are substantial waveform differences, not an exact mixture
partition. Inspection of the pinned model confirms that target and residual
are generated/decoded independently; residual is not computed as input minus
target. Do not apply the best-fit gain as a blanket correction or interpret
reconstruction error as a ground-truth separation-quality score.

Direct checks of the pinned processor matched arithmetic-mean mono conversion
exactly, retained a doubled input amplitude, and cancelled an anti-phase stereo
input to zero. Output peaks above 1.0 remain in float WAVs, without clipping or
normalization. On 2026-11-19, the owner listened to all three target/residual
pairs and confirmed clear instrument extraction, no audible unwanted bleed,
and no unwanted target instrument remaining in residuals. This is listening
approval for the tested excerpt; it does not establish exclusive targets,
full-song quality, or instrument-level latency. Instrument-transient and
comparative gain review remain open. The local feature adapter introduces no
additional gain or latency correction; its RMS/peak and sample-offset checks
passed for all six streams.

System-package setup initially stalled on the regional Ubuntu HTTP mirror.
Retrying with the Ubuntu HTTPS mirror and `apt-get install --no-install-recommends`
completed; both attempts' logs and exit codes were preserved. This preparation
retry did not change the worker lock, model, job, or inference settings.

## First full-song run (2026-11-19, v0.12.0)

The full 14,202,811-sample recording completed as 37 chunks (10-second maximum,
2-second overlaps) on the same tested `g7e.4xlarge` hardware type. All 111 prompt
calls completed; their separation times totaled 165.206 seconds. The initial
worker invocation measured 386.690 seconds including download/model loading,
excluding preflight. Peak reserved CUDA memory was 19.074 GiB; peak host RSS was
29.878 GiB. A second invocation reused all 37 validated chunks and performed no
new inference; per-invocation completion history was retained. The elapsed
fields exclude readiness, initial plan validation, and the reuse scan; the
all-reused field is not a measurement of total restart wall time.

All 275 remote output files were retrieved and checked locally. All chunk WAVs,
retained reports, full-length merged WAVs, features, and native compositor checks
passed. The reviewed excerpt's listening approval does not extend to this run:
neighboring vocal estimates disagree strongly at some seams, especially 80–82
and 88–90 seconds. This baseline needs full-song/seam listening and prompt
consistency review before batch use. Unnormalized left/right/blended/source
comparison clips are in `data/source-check-v0.12.0/seam-review/`.

The follow-up measured all 37 raw chunks. The 80–90 second vocal target has
RMS 0.0050 against mono mix RMS 0.243 (2.1% of mix RMS). The next lowest
chunk ratio is 32.9%. Recomputing both fades reproduced the stitched samples
exactly. The 82–88 second interval falls outside the fades and matches the raw
estimate sample for sample. The weak estimate originates during separation.
Aligned clips at their original levels and the measurements for all chunks are
in `data/source-check-v0.12.0/vocal-review/`. On 2026-11-20, the owner confirmed
that vocals drop out of the reviewed target and remain in the residual.
The baseline therefore fails this audible vocal-consistency check. No specific
seam observations or full-track listening approval were supplied; those remain open.

The GPU ran a recorded working-tree source snapshot before release, with
matching worker/lock hashes retained in every chunk report. Raw results, logs,
archive hashes, timing/memory/overlap summaries, and resource identifiers are
under `data/aws-gpu/song-v0.12.0/`. Full-length WAVs are in
`data/sam-results/billie-jean-song-v0.12.0/`; the ready native feature bundle is
`data/analysis/billie-jean-song-v0.12.0/`. All temporary AWS resources and the
authentication parameter were removed after verified retrieval. Final checks
found no active test instance or tagged test volume.

### Minerva recovery and vocal context comparison

The retained jobs, raw excerpt/chunk outputs, merged WAVs, and review evidence
were copied from Charon to Minerva. All 422 selected files (1,001,872,094 bytes)
matched a SHA-256 inventory computed on Charon; no existing files were
overwritten. Current validators passed all 37 raw chunks, three merged
target/residual pairs, the original excerpt, four context jobs, and the native
full-song feature bundle. Both vocal fades reproduced exactly; the stitched
82–88 second center remains sample-identical to the raw 80–90 second estimate.

The four prepared jobs in `data/sam-jobs/billie-jean-vocal-context/` retain the
original checkpoint, seed, solver settings, and vocal prompt. The repeat job
is identical to the original three-prompt 80–90 second job; the three shifted
or longer jobs request vocals only. All share exactly the same 82–88 second
input samples. The original auxiliary text revision is
`a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1`.

The original launch attempt was denied by AWS Organizations policy
`p-kkr52ast`; account-support case `179521358600649` tracked the request for
scoped launch access. Four GPU result reports and their validated comparison
clips are now retained under `data/aws-gpu/vocal-context/`. The 80–90 second
repeat reproduced the weak target. At 82–88 seconds, target RMS relative to mix
RMS was 2.3% for the repeat, 34.5% for 78–88 seconds, 6.9% for 82–92 seconds,
and 49.4% for 75–95 seconds. The owner heard drums in the 78–88 second target
and no vocal phrase. The 75–95 second target contained the phrase and bass;
the phrase receded but remained audible in the residual. Listening therefore
favors the 20-second context as the input for the controlled prompt comparison.

Recovery and revalidation reports, a diagnostic plot, and a six-clip listening
packet are in `data/recovery-minerva-20261120/`. The packet and reports were
also copied to Charon and checked there by SHA-256, so listening can use that
laptop's audio while development runs on Minerva. See the README playback
command. Recovery and numerical checks do not establish listening approval.

### Controlled lead-vocal prompt comparison (2026-11-25)

One Blackwell model session ran the same 75–95 second stereo PCM, seed,
solver settings, checkpoint, and auxiliary text revision as the longer
context run. The original prompt, `man singing`, reproduced the previous
target and residual within 0.0000021 and 0.0000025 RMS sample difference,
respectively, over 82–88 seconds. Over the same six seconds, target RMS
relative to mix RMS was 49.4% for `man singing`, 71.6% for
`male lead singing voice`, and 61.6% for
`a man singing the lead melody and lyrics`. Listen for vocal clarity,
instrument bleed, and the phrase's prominence in each residual.

The validated report, aligned clips, measurements, and logs are retained in
`data/aws-gpu/vocal-prompts/`. The review playlist is available on Minerva
and Charon. Play it from a terminal on the machine whose audio output you use.

```sh
mpv --no-config --replaygain=no --volume=95 \
  --playlist=data/aws-gpu/vocal-prompts/listening/prompt-review.m3u
```

The playlist starts with the mono mix, then each prompt's target followed
immediately by its residual. All seven clips preserve their source sample
positions and original relative levels. The shared playback volume leaves
headroom for float peaks above 1.0. In the prompt review, the owner
preferred `man singing`: the vocal was audible despite competing bass, and
the residual had only a faint vocal echo. The lead-singing prompt extracted
bass with no audible vocal. The melody/lyrics prompt left clearer vocals
in the residual than in the target. A full-song prompt policy still depends
on seam and contrasting-recording review.

### 20-second seam and voice-and-piano comparison (2026-11-25)

Five jobs ran in one pinned Blackwell model session with the original
`man singing` prompt. For Billie Jean, the 54–74, 72–92, and 90–110 second
windows use the full-song 20-second grid. The same two-second complementary
half-cosine weights join 72–74 and 90–92 seconds. Over 82–88 seconds, target RMS
was 0.1248 for the candidate and 0.0061 for the 10s/2s baseline. At the new
90–92 second overlap, the raw target levels were 0.0703 and 0.1289 RMS.
Review the phrase recovery and the continuity through both new joins by ear.

The contrasting comparison uses Charles Dibdin's “Oh, What a Charming
Thing's a Battle,” performed by Leon Lishner (voice) and Roger Nelson (piano).
The 24–34 and 18–38 second jobs share the same 26–32 second review samples.
[Recording and CC BY-SA 2.0 attribution](https://commons.wikimedia.org/wiki/File%3ADibdin_-_Oh%2C_What_A_Charming_Thing%27s_A_Battle.ogg)

The 15 clips and attribution are in the checksum-verified
`data/aws-gpu/vocal-seams/listening/` directory on Minerva and Charon.
Each section plays the mix, then each window's target and residual
consecutively. The common playback volume leaves headroom.

```sh
mpv --no-config --replaygain=no --volume=87 \
  --playlist=data/aws-gpu/vocal-seams/listening/seam-review.m3u
```

In listening, the 20-second windows kept singing audible through the left
join and restored it through the main dropout. Some bass remained in the
target, the vocal faded at the left join, and the earlier residual retained
some singing. Both window lengths separated voice and piano cleanly in the
reviewed Dibdin excerpt. The full-song default remains 10-second windows with
two-second overlaps pending a full-song vocal comparison.

### Full-song vocal comparison (2026-11-25)

The original `man singing` prompt ran over all 295.892 seconds on Blackwell
with the same checkpoint, auxiliary text revision, seed, and solver settings.
The 17 candidate chunks used 20-second windows and two-second overlaps.
All outputs validated, including the 14,202,811-sample stitched target and
residual. Separation calls totaled 41.028 seconds with 21.06 GiB peak CUDA
reserved memory. Two of the three repeated seam windows matched sample for
sample. The third differed by less than 0.000002 RMS in both streams.

At 82–88 seconds, the stitched target matched the prior 20-second seam test
and measured 0.1248 RMS, compared with 0.0061 for the 10-second baseline.
At 116–124 seconds, target RMS was 0.0211 in the candidate and 0.1256 in the
baseline. The new 18–20 second overlap had the largest unreviewed disagreement
between adjacent target estimates. Use the aligned clips to identify any
audible movement of the vocal between target and residual.

Both computers have the verified packet in
`data/aws-gpu/vocal-full-song/listening/`. The focused playlist covers
15–23, 24–36, 78–96, 116–124, and 258–270 seconds. Each section plays the mix
followed by the baseline target/residual and the candidate target/residual.

```sh
mpv --no-config --replaygain=no --volume=81 \
  --playlist=data/aws-gpu/vocal-full-song/listening/focused-review.m3u
```

Use `full-track-review.m3u` in the same directory for the complete tracks.
The owner heard a cleaner vocal entry at 24–36 seconds, better recovery at
78–96 seconds, and a mostly vocal target at 258–270 seconds with the longer
windows. At 116–124 seconds the 10-second target contained bass and drums,
the 20-second target was nearly quiet, and both residuals contained singing.
This leaves 20s/2s as the preferred experimental vocal setting and leaves
the focused 116–124 second dropout unresolved. Full-track listening approval
remains open.

### Focused shifted-window and no-vocal control (2026-11-25)

The same Blackwell session ran Billie Jean at 106–126 and 114–134 seconds
using the original `man singing` prompt and pinned inference settings. The
three target/residual pairs use identical 116–124 second source samples.
Target RMS relative to mix was 10.4% with the original 108–128 second window,
51.5% at 106–126 seconds, and 52.9% at 114–134 seconds. Listen for the phrase
in both the target and residual to determine whether either shift recovered it.

RyGuy's public-domain acoustic guitar recording provided the no-vocal
control. The shared 12–18 second excerpt produced vocal targets at 64.8%
and 63.8% of mix RMS in the 10- and 20-second windows. Both settings produced
substantial target output on the instrumental input.
[Recording and attribution](https://commons.wikimedia.org/wiki/File%3AAcousticGuitarSample.ogg)

Both playlists are under `data/aws-gpu/vocal-followup/listening/` on Minerva
and Charon. Each plays the mix followed by a target and residual for each
window. The Billie Jean review is 56 seconds. The instrumental review is
30 seconds.

```sh
mpv --no-config --replaygain=no --volume=93 \
  --playlist=data/aws-gpu/vocal-followup/listening/billie-review.m3u
mpv --no-config --replaygain=no --volume=95 \
  --playlist=data/aws-gpu/vocal-followup/listening/instrumental-review.m3u
```

### Vocal prompt and context policy (2026-12-03)

Since v0.24.0, the default vocal prompt is `singing voice` and full songs
are prepared as 20 s chunks with 2 s overlap. The owner compared four
full-song Billie Jean versions by ear: `man singing` and `singing voice`,
each at 10s/2s and 20s/2s. The packet and notes are in
`data/aws-gpu/vocal-prompt-song/` (`listening/focused-review.m3u`,
`listening/full-track-review.m3u`, `listening-notes.md`).

| Version | Owner finding |
| --- | --- |
| `singing voice` 20s/2s (chosen) | Consistent vocal through the song. Residual has hardly any vocal and seamless instruments. Bleed of bass, keyboard or drums in the target varies by section |
| `singing voice` 10s/2s | Clear vocal, but instruments switch in and out more often. Vocal bleeds into the residual at about 1:45 and 2:35 |
| `man singing` 20s/2s (old default) | Target nearly silent at 1:48-2:25 and at 116-124 s, with the vocal left in the residual |
| `man singing` 10s/2s (v0.12.0) | Least stable: instruments and vocal drop in and out throughout |

Seams and the vocal were approved for `singing voice` 20s/2s. Full-song
consistency was not, because of two problems:

- Before the vocal enters (0-30 s, presence 0.08), the target carries the
  mix.
- The accompaniment bleed in the target changes in steps. The bass-band
  step at 126 s falls on a chunk seam.

Both are open in TODO.md. MUSDB18 favoured 10 s chunks slightly (0.880
against 0.862 for `singing voice`), but listening to the full song outweighed
that difference.

### Chunk-to-chunk consistency (2026-12-03)

`harmonic-sam overlap-bleed PLAN RESULTS [--target vocals] [--output FILE]` measures how much
neighbouring chunks disagree about a target, without reference stems. In each overlap, both
chunks separated the same samples. For each band (bass 30-150 Hz, low-mid 150-500 Hz, vocal
500-4000 Hz, high 5-12 kHz), the value is the difference between the two chunks in the share of
the band's energy they put in the target, over the centred 2 s of the overlap. The command
prints the median, p90 and max per band and the largest bass steps.

Billie Jean `singing voice` results (`data/aws-gpu/song-policy-v0.26.1/`, about 16
Blackwell instance-minutes):

| Chunks | Bass median / p90 | Vocal band median / p90 |
| --- | --- | --- |
| 20s/2s | 0.10 / 0.18 | 0.17 / 0.31 |
| 20s/4s | 0.10 / 0.22 | 0.19 / 0.43 |
| 30s/4s | 0.04 / 0.16 | 0.07 / 0.19 |

The longer overlap alone did not help; 30 s chunks were the most consistent. A listening packet
for 30s/4s against 20s/2s is in `bleed-review/`. The full-song default stays 20s/2s until it
is approved by ear. The same session separated all three default prompts at 20s/2s. Its vocal
target is byte-identical to the vocal-only run, so the extra prompts do not change the vocal.

### Bass presence prompts (2026-12-03, v0.29.0)

`bass guitar playing` presence fires on guitar. `just sam-musdb-retarget` copied the wide run's
90 non-context jobs (16 tracks: mix, vocal-only, accompaniment-only, no-drums, no-bass and 10
instrumental sections) with five bass prompts. One Blackwell session separated them in 1409 s
(about 35 instance-minutes with setup and transfer; `data/aws-gpu/bass-prompts/`). Presence
over 1700 one-second windows, 1017 with audible bass (best balanced-accuracy threshold):

| Prompt | AUC | Threshold | Present recall | Absent recall |
| --- | --- | --- | --- | --- |
| bass guitar playing (default) | 0.902 | 0.34 | 0.95 | 0.67 |
| bass | 0.952 | 0.78 | 0.95 | 0.87 |
| bass line | 0.948 | 0.62 | 0.93 | 0.87 |
| electric bass | 0.950 | 0.48 | 0.93 | 0.86 |
| low bass notes | 0.966 | 0.46 | 0.94 | 0.91 |

The default prompt reproduces the wide run (0.94/0.69 there). On the owner's earlier guitar
sets, `low bass notes` drops below its threshold on wide sets 9, 12 and 26, sits at it on set 6
(0.47) and still fires on set 25 (0.76); set 27's audible bass is missed by every prompt.
Separation barely differs: absent bass targets are still filled in (0/35 to 5/35 pass the 5%
check, median 54-58% of input) and present gains are 0.92-0.93. The listening packet
`listening/review.m3u` plays input, both prompts' targets and the `low bass notes` residual for
those six sets and for `low bass notes`' two worst false alarms and misses (`sets.py`,
`listen.py`). The default stays `bass guitar playing` until the packet is heard.

### Real CUDA OOM recovery (2026-12-04)

A 3-chunk plan (56 s of Raft Monk - Tiring from 60 s, default prompts) ran three times on one
Blackwell host (`data/aws-gpu/thresholds-oom/`, `oom_check.py`): once uninterrupted, once under
`oom_wrapper.py`, and once resumed with plain `worker.py run-song` into the interrupted output.
The wrapper leaves `worker.py` unchanged (same code hash and run binding). After the fifth
presence measurement (chunk 2, prompt 2) it empties the CUDA cache and calls
`torch.cuda.set_per_process_memory_fraction` with the allocated memory plus 512 MiB (20.9 of
95 GiB). The next separation failed with a real `torch.OutOfMemoryError` ("CUDA out of memory.
Tried to allocate 236.00 MiB ... 20.89 GiB allowed") and the worker exited 1.

The failed output held chunk 000000 complete, chunk 2's `vocals` prompt checkpoint and no scratch
directory. The resume reused chunk 000000 and the `vocals` checkpoint and measured and separated
only the 5 remaining prompts (9 uninterrupted). 16 of the 18 chunk WAVs are bitwise equal to the
uninterrupted run. Chunk 000001 `drums`, the prompt the OOM interrupted, differs by at most
4.8e-7 (about -126 dBFS), within the recorded `bitwise_determinism_guaranteed: false`.
Model setup took 51 s of the 66 s resume.

### Presence thresholds over all MUSDB18 tracks (2026-12-04)

Two more Blackwell runs used the production prompts plus `low bass notes` on the standard
non-context cases (mix, vocal-only, accompaniment-only, no-drums, no-bass, instrumental):
- the 30 unused test tracks (`data/aws-gpu/thresholds-oom/`, 132 jobs from 28 tracks, 1318 s);
- the 100 train tracks (`data/aws-gpu/train-bass/`, 499 standard jobs plus 141 natural-window
  jobs, 6127 s, about 2 h 10 min on the instance).
Tracks with no fully active core or instrumental window give no standard jobs. Three train tracks
share one slug and were prepared as separate runs. Pooled with the wide and bass runs, the
standard cases cover 134 tracks (`train-bass/pool.py`, `pool.json`; best balanced-accuracy
threshold, 90% range from a 1000-draw bootstrap that resamples whole tracks):

| Prompt | AUC test / train | Pooled threshold (90%) | Current | Current on natural windows (present / absent recall) |
| --- | --- | --- | --- | --- |
| singing voice | 0.981 / 0.976 | 0.40 (0.38-0.44) | 0.36 | 0.93 / 0.96 |
| drums playing | 0.992 / 0.993 | 0.18 (0.14-0.24) | 0.16 | 0.92 / 0.93 |
| bass guitar playing | 0.878 / 0.907 | 0.56 (0.42-0.72) | 0.34 | 0.93 / 0.73 |
| low bass notes | 0.940 / 0.951 | 0.60 (0.48-0.68) | 0.46 | 0.92 / 0.92 |

Natural windows (`train-bass/select.py`) are 10 s cut from the real mix of 97 train tracks, picked
by which stems play: bass, drums, other, vocals (b, d, o, v). A stem plays in at least 8 of the 10
seconds above -40 dB and is silent below -50 dB in every second. MUSDB18 has no guitar stem, so
"other" (guitars, keys, synths, strings) only approximates guitar. Bass without "other" barely
occurs in real mixes (bv none, bd one track, b one, bdv four), so `con-` windows sum only those
stems where each plays. Share of windows above the threshold (`bass guitar playing` 0.34 / 0.56,
`low bass notes` 0.46 / 0.60):

| Configuration | Bass | Windows | bass guitar playing | low bass notes |
| --- | --- | --- | --- | --- |
| drums + other (`nat-do`) | absent | 100 | 0.48 / 0.32 | 0.19 / 0.15 |
| drums + other + vocals (`nat-dov`) | absent | 120 | 0.42 / 0.29 | 0.16 / 0.07 |
| other + vocals (`nat-ov`) | absent | 120 | 0.23 / 0.02 | 0.00 / 0.00 |
| other only (`nat-o`) | absent | 120 | 0.11 / 0.02 | 0.03 / 0.03 |
| drums only / drums + vocals | absent | 50 | 0.08 / 0.00 | 0.00 / 0.00 |
| full mix (`nat-bdov`) | present | 120 | 0.99 / 0.94 | 0.98 / 0.90 |
| bass + drums + other (`nat-bdo`) | present | 120 | 0.95 / 0.95 | 0.88 / 0.86 |
| bass + other + vocals (`nat-bov`) | present | 120 | 0.78 / 0.57 | 0.82 / 0.76 |
| bass + other (`nat-bo`) | present | 60 | 0.85 / 0.72 | 0.90 / 0.80 |
| bass + drums + vocals (`nat-bdv`) | present | 40 | 0.80 / 0.70 | 0.72 / 0.70 |
| bass + vocals (`con-bv`) | present | 120 | 1.00 / 0.97 | 0.98 / 0.93 |
| bass + drums (`con-bd`) | present | 110 | 0.91 / 0.86 | 0.89 / 0.87 |
| bass alone (`con-b`) | present | 110 | 0.91 / 0.83 | 0.92 / 0.88 |

- **Vocals and drums:** thresholds are stable across test, train and natural windows. 0.40 for
  `singing voice` trades 0.01 present recall for 0.01 absent recall; 0.16 for drums is inside its
  range.
- **`bass guitar playing`:** its threshold is unstable. It fires on drums with guitars or keys and
  no bass in 42-48% of windows at 0.34.
- **`low bass notes`:** cuts those false alarms to 16-19% at 0.46 and to 7-15% at 0.60, never fires
  on other + vocals, and keeps bass-present recall within a few points.
- **Misses:** on Black Bloc - If You Want Success (`nat-bd`, 178 s) and Triviul - Dorothy
  (`nat-bdv`, 6 s) both prompts read the labelled bass as absent (0.13 and 0.39).
- **False alarms:** North To Alaska - All The Same (`nat-do`, 86 s) fires 0.70 with no bass stem.
  "Other" may hold a bass-register synth or keys there; listen before treating it as a false alarm.

### Automated vocal benchmark

Prepare three 48 kHz jobs from equally long reference stems with a common
start. The mixed input is their sample-by-sample sum. Use one prompt for
all three cases. Run each generated job through the regular SAM worker.

```sh
just sam-vocal-benchmark-prepare vocal.wav backing.wav data/vocal-benchmark/jobs 0 12
just sam-vocal-score-mix data/vocal-benchmark/jobs/mix \
  data/vocal-benchmark/results/mix vocal.wav backing.wav
just sam-vocal-score-isolated data/vocal-benchmark/jobs/vocal-only \
  data/vocal-benchmark/results/vocal-only
just sam-vocal-control data/aws-gpu/vocal-followup/jobs/guitar-005-025 \
  data/aws-gpu/vocal-followup/output/results/guitar-005-025
```

For accompaniment-only cases use `just sam-vocal-control`; both isolated
recipes use the job PCM as the reference.
Each prepared case records its stems under `source.stems`: resolved path,
file sha256, and decoded-PCM sha256 for `vocal` and `accompaniment`. Results
and scores carry the job source unchanged, so an archived score traces back to
its assets. Scoring a mixed case first refuses stems whose file hash differs
from the recorded one, then verifies that the supplied stems reproduce the
prepared job on its original sample grid. The report's `reference_stems`
records the stems actually supplied. Jobs prepared before v0.21.0 have no
`stems` and still score. Scoring removes each stream's mean over the whole
excerpt (input, references, target, residual) so constant sample offsets
cannot decide the outcome. Positions are unchanged. The report
(`harmonic.sam-vocal-benchmark.v2`) keeps the removed values under `means`
and the uncentered metrics under `raw`. A declared reference that is silent or
only a constant offset, or an input with no signal beyond its offset, is an
error. The JSON report includes signed least-squares
reference gains, RMS errors against the ideal target and residual, and
vocal gains in active 100 ms windows. A gain near one indicates a strong
match on the original sample grid. The report uses null for gains when
the active references cannot be separated reliably by the fit.

The absence check compares centered target RMS with centered input RMS. The default reporting
limit is 5%, adjustable with `--absent-limit`. The JSON
`absence_check.pass` field records the check outcome. The command exits
successfully when it produces a valid report, including failing checks.
The two saved full guitar windows measured 60.6% and 52.2% for 10 and 20
seconds respectively. Both failed. The report uses the full prepared
windows, while the earlier listening clips use the common six-second span.

The local reference jobs and saved guitar reports are under
`data/aws-gpu/vocal-benchmark/`. The reference set combines isolated
singing by kku with RyGuy's guitar recording. Attribution and source
licenses are retained with the local assets. [Isolated singing source](https://commons.wikimedia.org/wiki/File%3AOvertone_singing_sample.oga) · [Guitar source](https://commons.wikimedia.org/wiki/File%3AAcousticGuitarSample.ogg)

#### First three-case Blackwell run

One pinned session ran all three 12-second cases with `man singing`. The
validated JSON reports and a supplementary mean-centered diagnostic are in
`data/aws-gpu/vocal-benchmark-run/scores/`. Both stems have a constant sample
offset, approximately −0.036 for voice and −0.099 for guitar. The diagnostic
subtracts each stream's mean for scoring and retains the original sample grid.
Raw scores and returned WAVs are preserved.

| Case | Reference gain in target | Reference gain in residual |
| --- | --- | --- |
| Mixed | Vocal 0.006, guitar 0.949 | Vocal 0.958, guitar 0.038 |
| Vocal only | Vocal 0.001 | Vocal 0.980 |
| Accompaniment only | Guitar 0.935 | Guitar 0.051 |

These are signed waveform gains after mean removal. In the accompaniment-only
case the raw target measured 59.0% of input RMS and failed the 5% absence limit.
After mean removal the ratio was 96.4%. The isolated vocal's raw target was
73.1% of input RMS, versus 5.0% after mean removal. Future configuration
comparisons should account for the offset and include broader vocal material.

The v2 scorer reproduces these values exactly from the saved results (scores in
`data/aws-gpu/vocal-benchmark-run/scores-v2/`). In the mixed and vocal-only cases,
the residual exceeds the target in all 120 active vocal windows. The earlier
guitar-only controls also fail when centered: 94.0% and 97.1% of input RMS, versus
52.2% and 60.6% raw (`data/aws-gpu/vocal-followup/scores-v2/`).

#### MUSDB18 multi-target benchmark (2026-11-26)

One pinned Blackwell session (g7e.4xlarge, v0.16.0 worker, default T5
revision) ran 27 jobs in 544.6 seconds, about 20 instance-minutes in total.
The jobs come from three MUSDB18 test songs with separate stems: Al James,
"Schoolboy Facination" (male lead); Angels In Amplifiers, "I'm Alright"
(female lead); and Arise, "Run Run Run" (reggae, male lead). A fourth song,
Skelpolu, "Resurrection", supplies an instrumental excerpt. Every job has five
independent prompts: `man singing`, `woman singing`, `singing voice`,
`drums playing`, and `bass guitar playing`. Each song has these cases: the
full mix; vocal-only; accompaniment-only; no-drums; no-bass; one 20 s, two
10 s, and one 30 s window over the same core; and an instrumental section
where available. Inputs are sums of decoded stems, so the references
reproduce every job exactly on its sample grid. Scoring removes the excerpt
means, as in the v2 benchmark. Jobs, scripts, and scores are in
`data/aws-gpu/musdb-run/` (`prepare.py`, `run_jobs.py`, `score.py`,
`context.py`, and `scores/`). The source and license are recorded in
`data/references/musdb18/ATTRIBUTION.md`; MUSDB18 is non-commercial, so the
files are never redistributed.

Since v0.22.0, project commands replace the preparation, scoring, and context
scripts:

```sh
just sam-musdb-prepare data/references/musdb18/musdb18.zip data/musdb/run \
  "Al James - Schoolboy Facination" "Angels In Amplifiers - I'm Alright"
# Run each data/musdb/run/jobs/* job through the worker into data/musdb/results/<job>/
just sam-musdb-score data/musdb/run data/musdb/results data/musdb/scores
just sam-musdb-context data/musdb/run data/musdb/results data/musdb/context.json
just sam-musdb-analyze data/musdb/run data/musdb/results data/musdb/scores data/musdb/analysis.json \
  --context data/musdb/context.json --selection data/musdb/selection.json
```

`prepare-musdb` decodes each named `*.stem.mp4` member and picks the core and
instrumental windows. It writes full-length references, the cases above, and a
`harmonic.musdb-run.v1` manifest. Each job's `source.stems` records the zip
member, its sha256, the stream index, and each stem's decoded-PCM sha256.
`score-musdb` writes `harmonic.musdb-benchmark.v1` scores per job plus
`summary.json`. A present target that comes back silent is scored as a dropout
(lag 0, null correlations) instead of failing. `analyze-musdb` (since v0.23.0)
needs results with presence. It writes `harmonic.musdb-wide-analysis.v1`:
presence AUC and the best balanced-accuracy threshold per prompt over 1 s windows
(by group and by track), absent-target fill-in and present gains from the scores,
vocal-prompt gains on the 20 s mixes by group, and, with `--context`, the
context-length medians. `--selection` takes a file whose `reasons` map track
names to groups; without it every track is in `all`. Presence records are
checked against their provenance and checksums. Every output must be new.

To try other prompts on the same material without the zip, copy a prepared run
with another target set (since v0.29.0):

```sh
just sam-musdb-retarget data/musdb/run data/musdb/bass-run \
  --target 'bass_guitar=bass:bass guitar playing' --target 'bass_line=bass:bass line' \
  --case mix --case no-bass
```

Each `--target NAME=STEM:PROMPT` names the stem the prompt should extract; the
manifest stores these as `expected`, and score, context and analyze read them
from there (runs without `expected` use the default five prompts). Jobs keep
their PCM, source, start and seed; references are hard-linked. `--case` keeps
only those cases. The new jobs have new hashes, so they need a new GPU run.

From the re-downloaded zip (md5 verified), the commands reproduce the archived
run exactly:

- the manifest's windows and jobs;
- all 16 reference stems, byte for byte;
- all 27 job inputs, byte for byte. Job metadata differs only in
  `app_version` and the added `source.stems`;
- all 27 per-job scores, `summary.json`, and the context comparison.

| Finding | Evidence |
| --- | --- |
| Present sources are extracted in the mix | Vocal target gain 0.77 / 0.90 / 0.97, drums 0.74 / 0.86 / 0.91, bass 0.93 / 0.95 / 0.97; other-stem bleed ≤ 0.08 |
| No timing offset | 97 target/stem pairs: 81 at lag 0, maximum 4 samples (0.08 ms) |
| Gains are below one and vary by song | Under-extraction of 3–26%; no per-instrument gain correction is justified |
| Absent targets are not silent | 30 of 31 absent-target outputs carry 38–77% of input RMS. Missing vocals or drums are replaced mainly by bass (gain 0.6–0.98); missing bass is replaced by "other" |
| Isolated vocals are mostly missed | Vocal-only target gain 0.19 (Arise) and 0.43–0.47 (Al James); Angels 0.66–0.94. This matches the earlier overtone result on conventional singing |
| The vocal prompt hardly matters in a mix | The three vocal prompts agree within 0.003 in every mix. `singing voice` is better on Angels vocal-only (0.94 against 0.66–0.71). `woman singing` on the male Arise accompaniment was the only absent target close to silent (0.001) |
| Context of 30 s never helps | On the shared 20 s core, 30 s is equal or worse for every target. 10 s and 20 s are within about ±0.03, except bass, where 10 s is best (0.94–0.99) |

Target RMS therefore cannot indicate whether a source is present. Downstream
features need a separate presence signal before a "vocals" stream can be
trusted on instrumental passages. An offline study of runtime-only cues
(`presence.py`, `presence_cv.py`, and `scores/presence-*.json`) found two that
detect the bass fill-in: the target's energy fraction below 150 Hz (vocal AUC
0.92) and correlation with other targets (0.89). Neither is reliable when a
melodic instrument fills the vocal target. The electronic instrumental was
called vocal in every window under leave-one-song-out testing.

#### Wide MUSDB18 benchmark: 16 more tracks (2026-11-26)

One Blackwell session (v0.22.4 worker) ran 138 jobs in 1942 s, about 46
instance-minutes, from 16 MUSDB18 test tracks not used before. Tracks were
picked by measured stem features (`data/aws-gpu/musdb-wide-run/selection.json`).
The groups were: the 5 lowest and 5 highest sung registers (median YIN pitch
150-190 Hz and 333-444 Hz; register, not singer gender), 2 with sparse drums,
2 with instrumental sections, and 2 with quiet passages, one track per artist.
Scores come from `just sam-musdb-score` and `just sam-musdb-context`.
`analyze.py` there computes presence AUCs and thresholds on 2,500 1 s windows
per prompt, using the ground truth of the earlier study; `just sam-musdb-analyze`
(v0.23.0) reproduces its `analysis.json` exactly.

| Prompt | Presence AUC | Best threshold (present/absent recall) | At 0.3 | Absent targets silent | Present gain median (p10) |
| --- | --- | --- | --- | --- | --- |
| `singing voice` | 0.979 | 0.36 (0.92 / 0.95) | 0.94 / 0.90 | 0 of 26 (median 66% of input) | 0.87 (0.62) |
| `man singing` | 0.950 | 0.10 (0.84 / 0.94) | 0.62 / 1.00 | 2 of 26 (69%) | 0.83 (0.32) |
| `woman singing` | 0.960 | 0.06 (0.92 / 0.91) | 0.53 / 1.00 | 3 of 26 (66%) | 0.84 (0.41) |
| `drums playing` | 0.991 | 0.16 (0.94 / 0.98) | 0.89 / 1.00 | 1 of 32 (51%) | 0.91 (0.77) |
| `bass guitar playing` | 0.906 | 0.36 (0.94 / 0.69) | 0.96 / 0.66 | 0 of 35 (56%) | 0.92 (0.34) |

- `singing voice` is the best vocal prompt for separation and for presence.
  - Its median 20 s mix gain is 0.85-0.91 in every register group.
    `man singing` falls to 0.69 on the highest registers and 0.45 on the
    sparse-drum tracks; `woman singing` holds up better.
  - The gendered prompts act as voice-type detectors for presence. On Motor
    Tapes' high-register vocal-only case, `man singing` scores a mean 0.03
    against 0.66 for `singing voice`.
- Absent targets are still never silent: 6 of 145 pass the 5% absence check.
  Scenes must gate on presence, not on target level.
- Bass presence is weak at rejecting absence (absent recall 0.69 at best), so
  the `low_confidence` label stands.
- On each track's common 20 s core, 10 s context was best for `singing voice`
  (13 of 16 tracks, median 0.880 against 0.862 for 20 s) and for drums (12 of
  16, 0.921 against 0.896). Bass ties at 10 s and 20 s. 30 s is rarely best.
- Worst presence tracks: PR "Happy Daze" (sparse vocals) and Nerve 9 for the
  vocal prompts, and Hollow Ground (metal) for `woman singing` and bass.

#### SAM span predictor as a presence signal (2026-11-26)

A second Blackwell session re-ran the same 27 jobs with SAM Audio's span
predictor (`facebook/pe-a-frame-large`, pinned commit
`40187271298f84e2966d4518c88dde698540c9ad`, 40 ms frames). Everything else
matched the earlier run: checkpoint, settings, seed, and T5 revision. For each
prompt the run recorded per-frame presence probabilities and also repeated
the separation with `predict_spans=True`. It took 620.6 seconds of inference
and about 20 instance-minutes. Files are in `data/aws-gpu/musdb-spans-run/`
(`run_jobs.py`, `score_spans.py`, and `scores/`).

| Source | Window AUC | Upstream threshold 0.3 (present / absent recall) | Best observed threshold |
| --- | --- | --- | --- |
| Vocals | 0.952 | 0.80 / 0.93 | 0.2: 0.88 / 0.92 |
| Drums | 0.925 | 0.96 / 0.84 | 0.2–0.3: about 0.96 / 0.84 |
| Bass | 0.907 | 0.99 / 0.60 | none better than about 0.79 balanced |

Without training on this data, the predictor rejected all 30 vocal windows of
the electronic instrumental, which the hand-built cues all misclassified.
Weak spots: present vocals on Al James (AUC 0.82), reggae drums (0.73), and
bass absence. The thresholds above were chosen on the evaluation data
itself. Anchoring separation on the predicted spans did not reduce fill-in:
the median absent-target ratio went from 0.606 to 0.607, and still 1 of 31
passed. Present-source gain fell slightly, from 0.906 to 0.893. The span
probabilities are useful as a separate presence signal; anchoring is not a
fix for fill-in.


#### Presence end-to-end check (2026-11-26, v0.18.0)

A Blackwell session (about 23 instance-minutes) ran the updated worker CLI on
two jobs. The first was a 12.345 s Billie Jean excerpt through `run`. The
second was a 27.77 s clip through `run-song`, as 10 s chunks with 2 s overlap
and a 3.77 s final chunk. Neither length is a multiple of 40 ms. The predictor
returned exactly `ceil(samples / 1920)` frames (309, and 95 for the final
chunk), with no padding frame. All results passed `validate_result`. The song
stitched and validated, including the recomputed presence blend. Both results
built schema-3 bundles, which the native player loads and inspects. Files are
in `data/aws-gpu/presence-e2e/` (jobs, `output/`, and `local/` bundles).

## License observations

The [SAM License](https://github.com/facebookresearch/sam-audio/blob/bb4c6999d2677c7402360e426afc01ddfad6dce0/LICENSE)
has been inspected for this local prototype; model access is not distribution
approval for the entire dependency tree. In particular, the selected
[Perception Models package](https://github.com/facebookresearch/perception_models/blob/e72b6810b1133e1c879f2cc965d276eb73803f1f/setup.py)
declares a FAIR Noncommercial Research License, and
[ImageBind](https://github.com/facebookresearch/ImageBind/blob/53680b02d7e37b19b124fa37bae4b6c98c38f5be/setup.py)
declares a noncommercial Creative Commons license. Review the actual licenses and
which components are used before distributing binaries, bundling model code or
weights, or offering a commercial service. That review remains open in TODO.md.
