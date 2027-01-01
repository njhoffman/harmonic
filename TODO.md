# Task checklist

Use this file for current progress, [README.md](README.md) for implemented behavior,
and [PLAN.md](PLAN.md) for architecture. Check off only verified work and update
this file with each approved change. Historical release details are in
[CHANGELOG.md](CHANGELOG.md).

Reviewed: 2026-12-29

- **P1 `(p1)`**: next quality gates and validation that unblock the SAM milestone.
- **P2 `(p2)`**: reliability, local improvements, and later integration work.
- **P3 `(p3)`**: deferred scenes, library scale, services, and comparisons.

Categories are `[feature]`, `[test]`, `[perf]`, `[bug]`, `[docs]`, and `[chore]`.
`☐` means incomplete; `☑` means completed. Global `todo-status`
shows incomplete tasks by default; use `--all` for completed tasks or `--help` for
options; `fzx -m todos` picks them. `just todo` retains the complete Markdown checklist.

**Current gate:** absent targets are never silent. The MUSDB18 benchmark
(2026-11-26) found that a missing vocal or drum part is filled mainly with
bass. Schema-3 bundles now carry a per-frame presence probability for each
prompt, so scenes can tell an absent vocal from bass fill-in; scene
thresholds remain open. Timing is verified, and instrument gains are
below one without a consistent correction. The benchmark scorer now removes each
stream's excerpt mean (report v2) and reproduces the archived diagnostic: the
first reference run put guitar in the vocal target (96.4% of input) and left
overtone singing in the residual, even on its own. Full-song processing and resume are
structurally validated. Billie Jean tuning is complete, 20s/2s remains the
experimental vocal setting, and full-song listening approval remains open.
Local evidence is ignored by Git. See the
[worker guide](workers/sam_audio/README.md) for paths and limits.

## Separation and playback

- [x] **Make vocal benchmark scoring account for DC offset** (p1) [bug] (done 2026-11-26 01:14)
  Use mean-centered waveforms for reference gains, RMS errors, active-window
  vocal scores, and the absence check. Retain raw levels and the removed
  means in the report. Preserve sample positions and the original WAVs.
  Define the outcome for silent and DC-only references so their ratios are
  handled explicitly. **Done (v0.16.0):** report kind
  `harmonic.sam-vocal-benchmark.v2` uses whole-excerpt means and keeps `raw`
  metrics and `means`. Silent, constant-only, and constant-input cases raise
  errors. Covered by `tests/test_sam_benchmark.py`.
- [x] **Re-score the three archived reference runs** (p1) [test] (done 2026-11-26 01:14)
  Reuse the validated mix, vocal-only, and accompaniment-only outputs under
  `data/aws-gpu/vocal-benchmark-run/output/results/`. Compare with the saved
  `scores/dc-offset-diagnostics.json`. Verify that the regular scorer shows
  the vocal mainly in the residual for the two positive cases and flags
  false extraction on the guitar-only case. Its centered target-to-input RMS
  ratio should be about 96.4%. This validation needs only local files.
  **Done (2026-11-26):** v2 scores in `data/aws-gpu/vocal-benchmark-run/scores-v2/`
  match the diagnostic to four decimals. Vocal residual gains are 0.958 (mix) and
  0.980 (vocal-only), and the residual exceeds the target in all 120 windows.
  Guitar-only gives 96.4% and fails. The earlier guitar controls in
  `data/aws-gpu/vocal-followup/scores-v2/` give 94.0% and 97.1% centered
  (52.2% and 60.6% raw) and also fail.
- [x] **Add a conventional unaccompanied singing reference** (p1) [test] (done 2026-11-26 02:13)
  Select a clearly licensed recording of conventional singing and pair it
  with an aligned accompaniment reference. Prepare the mixed, vocal-only,
  and accompaniment-only cases. After validating the scorer on archived
  results, use the same prompt and model settings to check whether the
  overtone fixture's failure also appears on this material.
  **Done (2026-11-26):** used MUSDB18 test songs with separate stems (see the
  worker guide). The failure reproduces on conventional singing: vocal-only
  target gain is 0.19 (Arise) and 0.43–0.47 (Al James), with Angels at 0.66–0.94.
  In mixes the vocal is extracted at 0.77–0.97.
- [x] **Establish a consistent context and prompt policy** (p1) [test] (done 2026-12-03 18:12)
  The 80–90 second repeat reproduced the dropout. The owner heard the phrase
  in the 75–95 second target with bass bleed and quieter vocals in its residual.
  The 78–88 second target mostly contained drums despite its higher RMS.
  In the controlled 75–95 second prompt comparison, the owner preferred
  `man singing`: the vocal phrase came through despite bass bleed and
  faded to a faint echo in its residual. The lead-singing variant isolated
  bass, and the melody/lyrics variant left a clearly audible vocal in the
  residual. In the subsequent 20s/2s seam comparison, the owner heard vocals
  remain audible through the left join and return through the main dropout.
  Vocal level still faded at the left join. Bass leaked into the target and
  the early residual retained some vocal. The owner’s focused full-song
  review favors 20s/2s as the experimental vocal setting. The final shifted
  windows confirmed a known dropout at 116–124 seconds. The earlier shift
  exposed a faint target vocal with a clear vocal in the residual, and the
  later shift extracted bass. Billie Jean tuning is complete.
  **MUSDB18 evidence (2026-11-26):** on a shared 20 s core, 30 s context is
  never better. 10 s and 20 s are within about ±0.03, except bass, where 10 s
  is best (0.94–0.99). The three vocal prompts agree within 0.003 in mixes,
  and `singing voice` was better on the Angels vocal-only case. Remaining
  decision: compare `singing voice` with `man singing` on Billie Jean by
  listening before changing the default prompt, and choose 10 s or 20 s chunks
  (10 s means more seams).
  **Wide MUSDB18 evidence (2026-11-26, 16 tracks, 138 jobs):** `singing voice`
  had the best vocal gain in every register group (median 0.85-0.91). `man
  singing` fell to 0.69 on high registers and 0.45 on sparse-drum tracks.
  `singing voice` also has the best presence AUC (0.979). 10 s context was best
  for `singing voice` on 13 of 16 tracks (0.880 against 0.862 for 20 s) and for
  drums on 12 of 16; bass ties. The evidence now favors `singing voice` with
  10 s chunks. Still needed before changing defaults: a Billie Jean full-song
  run with `singing voice` at 10s/2s (GPU) and owner listening against the
  current 20s/2s `man singing` candidate.
  **Billie Jean 2x2 ready for listening (2026-11-26):** `singing voice` at
  10s/2s and 20s/2s ran full-song on Blackwell (37 + 17 chunks, about 12
  instance-minutes). Both stitched and validated with presence. The packet in
  `data/aws-gpu/vocal-prompt-song/listening/` compares all four prompt and
  chunk versions: `focused-review.m3u` covers the five reviewed sections plus
  127-135 s (largest prompt difference); `full-track-review.m3u` has the full
  tracks. Play at 81% (`measurements.json`). Target level relative to the mix
  at 116-124 s, where `singing voice` presence is 0.93: current `man singing`
  20s 0.10 against `singing voice` 10s 0.52 and 20s 0.59; at 127-135 s, 0.14
  against 0.50 and 0.48. At 15-23 s, where presence is 0.08 (no vocal), all
  targets carry fill-in. **Owner listening decides** whether `singing voice`
  10s/2s becomes the default.
  **Done (owner, 2026-12-03, v0.24.0):** the policy is `singing voice` with 20 s
  chunks and 2 s overlap. It is now the default for `prepare`, `prepare-song`
  and `sam-vocal-benchmark-prepare`. By ear, 20 s beat 10 s on Billie Jean: 10 s
  switched bleed more often and left more vocal in the residual. This holds
  even though 10 s scored slightly better on MUSDB18 (0.880 against 0.862).
  Bass keeps the same 20 s chunks for now: MUSDB favoured 10 s for bass, and
  per-target chunk lengths would need separate plans.
- [x] **Build a reference-based vocal benchmark** (p1) [test] (done 2026-11-26 00:07)
  Prepare mixture, vocal-only, and accompaniment-only jobs from aligned
  stems. Validate job and result identity, score reference contributions,
  and localize missed vocals on the sample grid. Both saved guitar controls
  failed the absence check. All three prepared reference jobs completed on
  Blackwell and were scored locally.
- [x] **Check contrasting recordings and absent instruments** (p1) [test] (done 2026-12-03 15:23)
  The owner heard only singing in the target and only piano in the residual
  at both window lengths in Leon Lishner and Roger Nelson's 26–32 second
  voice-and-piano excerpt. The acoustic-guitar control has substantial
  vocal-target output at both window lengths, which the owner identified
  as guitar in both targets. Its aligned clips are in
  `data/aws-gpu/vocal-followup/listening/instrumental-review.m3u`.
  The three-case benchmark reproduced guitar leakage and found that the
  overtone vocal stayed mainly in the residual, even on its own. Mean-centered
  diagnostics are recorded under `data/aws-gpu/vocal-benchmark-run/scores/`.
  **MUSDB18 absent-target coverage (2026-11-26):** 30 of 31 absent targets
  (vocals, drums, or bass removed, plus instrumental sections) carried 38–77%
  of input RMS. Missing vocals or drums were replaced mainly by bass, and
  missing bass by "other". Quiet passages remain open.
  **Wide run (2026-11-26):** across 16 more tracks only 6 of 145 absent
  targets passed the 5% check (median fill-in 51-69% of input), confirming
  that absent targets are filled in on contrasting material too. The quiet-
  passage tracks (Carlos Gonzalez, Sunshine Garcia Band) behave the same.
  Scenes must gate on presence. Owner listening on contrasting recordings
  remains open.
  **Done (owner listening, 2026-12-03, v0.23.1):** 28 sets from the wide run
  (`data/aws-gpu/musdb-wide-run/listening-notes.md`, clips in `listening/`).
  Absent targets (16 sets) are always filled with one clean, whole instrument,
  never silence: missing vocals by drums or guitar (or guitar/keys), missing drums
  by bass (once a faint rumble), missing bass by guitar (once drums, once
  vocals/keys). By ear, missing vocals are filled by drums and guitar rather
  than the bass the gain metrics reported. Presence rejected every absent
  vocal and drum target (0.00-0.15). Bass presence read 0.66-0.90 on all three
  guitar fill-ins and 0.96-0.99 on the two guitar-only false alarms (sets 25,
  26): `bass guitar playing` presence fires on guitar. Disagreements: set 21
  (drums labelled below -40 dB, presence 0.53) is audible drums, so the label
  rule is too strict there; sets 18 (guitar/keys, 0.49) and 22 (keyboards,
  0.27) are real false alarms; set 27 is a real bass miss (bass audible, clip
  mean 0.05). The vocal misses at a job's first second (19, 20) match a
  measured edge effect: `singing voice` misses 27% of present first-second
  windows against 7% inside a job (drums and bass are flat). Follow-up answers:
  in sets 19 and 20 the voice is audible for the whole clip, so their
  first-second misses are model errors at the job start; in set 17 a faint voice
  appears about 2 s after the flagged second, so that window is a false alarm
  next to a brief real vocal.
- [x] **Keep chunk-edge presence out of stitched songs** (p2) [feature] (done 2026-12-03 18:33)
  `singing voice` presence misses 27% of first-second vocal windows of a job
  against 7% inside (wide run, 2026-12-03). `stitch_presence` in `sam_chunks.py`
  blends the 2 s overlap with the waveform crossfade, so each chunk's weak
  first second still contributes. Weight presence toward the chunk interior
  (or take the earlier chunk across the first second of the overlap), and
  measure the first-second gap on full-song runs.
  **Done (v0.26.0):** a job's last second is weak too (12% `singing voice`
  misses against 5-7% in the second and second-to-last seconds and inside;
  drums flat; bass false alarms rise to 42-44% in the last two seconds). New
  stitches record `presence_blend: midpoint_switch_v1`: earlier chunk for the
  overlap's first half, later chunk for the second, 0.2 s linear crossfade.
  Earlier songs (no field) keep validating with the audio crossfade. Effect
  on Billie Jean, recomputed from retained chunk reports: 20s/2s changes at
  most 0.12 and flips 5 frames across 0.36 (54 s, 199 s), and the gate opens one
  frame fewer. 10s/2s changes at most 0.25 and flips 32 frames. Ground truth
  needs stems, so the MUSDB first/last-second rates are the evidence.
- [x] **Validate instrument-level timing and relative gain** (p1) [test] (done 2026-11-26 02:13)
  Adapter preservation is verified, but model timing/gain against recognizable
  transients still needs review. Excerpt target-plus-residual lag measured zero
  within ±100 ms; reconstruction RMS error was 0.091–0.093 against source RMS
  0.209 and fitted gain 0.807–0.863. Independently generated residuals need not
  reconstruct exactly. These mix-level diagnostics do not prove source timing
  or justify applying gain corrections. Preserve float peaks above 1.0.
  **Done (2026-11-26):** across 97 MUSDB18 target/stem pairs, 81 have zero lag
  and the maximum is 4 samples (0.08 ms), so no latency correction is needed.
  Mix gains are vocals 0.77–0.97, drums 0.74–0.91, and bass 0.93–0.97. The
  under-extraction varies by song, so no gain correction is applied.
- [x] **Add a source-presence signal for absent targets** (p1) [feature] (done 2026-11-26 04:47)
  SAM always returns content for a prompt; the absent-target MUSDB18 cases
  measured 38–77% of input RMS, mostly bass. Target RMS cannot show whether a
  source is present. Evaluate cues such as similarity between the vocal and
  bass targets, or agreement across prompts (only the mismatched-gender prompt
  produced silence). Then expose a per-window presence flag in source features
  so scenes do not animate "vocals" from bass.
  **Offline cue study (2026-11-26, `data/aws-gpu/musdb-run/presence*.py`):**
  per 1 s window, target RMS cannot separate present from absent vocals
  (AUC 0.47). The target's energy fraction below 150 Hz scores AUC 0.92, and
  correlation with other targets scores 0.89 for vocals and 0.83 for drums.
  A leave-one-song-out logistic model reaches held-out AUC 0.96–0.98 on the
  sung tracks, but classified the electronic instrumental (vocal target
  filled by a synth line) as vocal in 100% of windows, and drums on reggae
  reached only 0.65. Hand-built cues catch the bass fill-in, not melodic
  fill-ins.
  **Span predictor (2026-11-26, `data/aws-gpu/musdb-spans-run/`):** zero-shot
  per-window AUC is 0.95 for vocals, 0.93 for drums, and 0.91 for bass. It
  rejected all 30 electronic-instrumental vocal windows. Vocals at threshold 0.2
  keep 88% of present windows and reject 92% of absent ones. Bass absence stays
  weak (at most 64% rejected). Anchored separation (`predict_spans=True`) does
  not reduce fill-in, so keep separation unanchored.
  **Done (2026-11-26, v0.18.0):** the worker measures per-frame presence for
  every prompt with the pinned predictor; reports, song stitching, and schema-3
  bundles carry raw probabilities with provenance; older results read as
  presence unknown; bass is flagged `low_confidence`; the source inspector
  shows the probability. Verified end to end on a Blackwell GPU.
- [x] **Test adaptive per-song presence thresholds** (p2) [test] (done 2026-12-03 21:03)
  Each method picks one track's cutoff from that track's own presence values,
  with no labels (`data/aws-gpu/musdb-wide-run/adaptive/study.py`,
  `results.json`). Mean balanced accuracy over 16 tracks, all cases:
  - Vocals: fixed 0.936; Otsu 0.930; Otsu halfway to fixed 0.938 (4 tracks
    better, 5 worse); logit Gaussian mixture 0.882.
  - Drums: fixed 0.960; mixture 0.974, but it collapses on mix-only windows
    (0.86 against 0.94).
  - Bass: fixed 0.812; Otsu 0.840, but only from the removed-bass cases; on
    mix-only windows 0.88 against 0.97.

  The per-track best (needs labels) is 0.968 / 0.985 / 0.903, so a gap of
  about 0.03 remains that no label-free method closed. **Decision:** keep the
  fixed cutoffs. Revisit with a model of material type, or with listening
  labels, rather than with a song's presence distribution.
- [x] **Measure 1080p frame times and output latency on the desktop** (p1) [perf] (done 2026-11-26 11:21)
  Measure target-GPU frame times, stutters, and physical-output timing after
  seeks. Investigate the known GLX search-path warning involving `~/.local/lib`.
  Existing software-renderer and dummy-audio checks are separate evidence.
  **Done (v0.19.0):** `just perf-desktop` on the GTX 960 (580.178.04, i3 +
  picom, 2560x1440 at 59.95 Hz, other GPU clients running), evidence in
  `data/perf/v0.18.0-20261126-110817/`. Graphs and the light and median presets
  hold 59.1-59.7 fps in a floated 1920x1080 window and at 1440p fullscreen (GPU
  p99 6-11 ms); the heaviest preset runs at 14.9 fps (1080p) and 9.9 fps
  (1440p). Output latency is a software-chain estimate only (see the loopback
  item). The GLX runtime-path warning no longer appears: `~/.local/lib` holds no
  GL libraries.
- [x] **Calibrate the audio/picture offset per output device** (p1) [bug] (done 2026-11-26 11:50)
  The clock subtracts only SDL's 16 ms device buffer. The ALSA hardware queue
  behind PipeWire holds a median 28-29 ms, and the picture needs at least one
  16.7 ms refresh plus a picom frame when windowed. The real offset is unknown in
  size and sign (v0.19.0 wrongly reported a 12 ms lower bound), and SDL exposes
  no output latency, so a fixed correction would be a guess.
  **Done (v0.20.0):** **S** saves the current offset for the active
  `<driver>/<device>` in `$XDG_CONFIG_HOME/harmonic/calibration.json`. The
  saved offset is applied at startup, `--offset-ms` overrides it, and
  `--offset-ms N --save-offset` saves one without playing. Frame reports
  record the applied offset and its source. The owner still needs to save a
  value for the Xonar output.
- [ ] **Measure physical audio/picture offset with a loopback** (p1) [test] (added 2026-11-26)
  Saved offsets are tuned by ear. The frame report adds up reported queues
  only; DAC, sound-server buffering beyond ALSA, and panel latency are
  unmeasured. Add a flash-and-click calibration view, record it with a camera
  or microphone at the desk, and save the result with `--save-offset`.
  **Tooling (v0.37.0):** `harmonic-player --calibrate` flashes the window and
  clicks every 8/7 s through the playback clock and swap path, with no saved
  offset applied; `harmonic calibrate VIDEO [--applied-ms N]` reads a phone
  film of it and prints the median lag, its spread, and the offset to save
  (tested on synthetic arrays and ffmpeg-encoded films; no real film yet).
  **Owner action pending:** film the Xonar output twice (30 s or more,
  window filling the view), compare the two results, save with
  `harmonic player --calibrate --offset-ms N --save-offset`, then film once
  more with `--offset-ms N` and check the lag is near 0 (`--applied-ms N`).
- [ ] **Accept preset seek latency; revisit with drag-to-scrub** (p3) [perf] (added 2026-11-26)
  Every seek with a preset leaves a 93-110 ms gap before the next presented
  frame (preset reset and first draw while the clock is held; graphs-only seeks
  settle in about 33 ms). Keep showing the last frame or the graphs while the
  preset resets, or reset without recompiling shaders.
  **Profiled 2026-11-26 (GTX 960, warm driver shader cache):** every seek runs
  `restart()`, which destroys and recreates the projectM engine.
  `projectm_create()` alone takes 70-80 ms. Loading the preset adds 3-11 ms
  (light/median presets) or 54-61 ms (heaviest), and the first frame 4-7 ms
  or about 55 ms. Reloading into the same engine plus one frame costs only
  6-17 ms for light and median presets, but it is not a fresh history: the old
  feedback image carries over (a reloaded engine differs from a fresh one
  10-60 times more than two fresh engines do). **Owner decision needed:**
  (a) reuse the engine and accept carried-over feedback (about 10-17 ms
  freeze); (b) keep fresh history and show the last frame or graphs during the
  ~80 ms reset (the frame is still blocked, so playback hitches either way);
  (c) keep a pre-created spare engine (moves the 75 ms creation to an idle
  frame, which hitches later instead). A cold shader cache made the heaviest
  preset's first load take 4.2 s.
  **Decision (2026-11-26, owner agreed):** keep the fresh-history restart. The
  audio clock is held during the reset, so picture and sound resume together:
  the cost is seek latency (117-133 ms with a preset, 33 ms without), not a
  playback hitch, and only discrete seeks (arrows, Home, click) trigger it.
  Fresh history keeps a position's image independent of how it was reached.
  The alternatives either give that up or move the stall into playback.
  Revisit if drag-to-scrub is added: reuse the engine while dragging and do one
  fresh restart on release. In-playback preset switching (scene controller)
  uses projectM's own transitions and is unaffected.
- [ ] **Set a preset GPU budget for the GTX 960** (p2) [perf] (added 2026-11-26)
  The heaviest library preset needs GPU p99 59 ms at 1080p and 94 ms at 1440p.
  Use per-preset GPU time from frame reports to filter or rank presets before
  the scene controller picks them.
  **Budget (owner, 2026-12-30):** cost = max(GPU p95, CPU p95) at 1920x1080;
  fits <= 8 ms, heavy <= 14 ms (preset-only view), over beyond.
  **Tooling (v0.40.0):** `harmonic presets budget` / `just presets-budget`
  measures headless on the GTX 960 (`harmonic-projectm-check --batch`), appends
  to `~/.cache/harmonic/preset-gpu.jsonl`, resumes after Ctrl-C or a kill, and
  records crashes and hangs; `harmonic presets list`; the player warns on a
  heavy/over/failed `--preset`. **Sample (500, seed 1, 7.3 min):** 429 fits,
  25 heavy, 41 over, 0 failed; cost p50 2.9 ms, p90 12.2 ms, max 44.8 ms;
  a third are CPU-bound. 11 drew a dark frame at 2 s, 5 of which draw by 10 s
  (now a `blank` flag, not a failure).
  **Owner action pending:** the full run, about 3.5 h of GPU time
  (`just presets-budget`; Ctrl-C pauses). Then the scene controller can pick
  from `fits`.
- [ ] **Re-measure frame pacing on a quiet desktop** (p3) [test] (added 2026-11-26)
  Steady playback still shows 1-4 stalls a minute (47-121 ms) with the swap
  call blocked while CPU and GPU time stay small. picom, Chrome, glava, and four
  mpv clients shared the GPU. Repeat `just perf-desktop` with them closed, and
  once without picom, to separate desktop load from the player.
  **Partial (2026-11-26, `data/perf/v0.22.2-20261126-164659/`):** glava was
  paused for the run. The animated backdrop (xwinwrap + mpv) was also paused,
  but its node supervisor restarted it within 5 s, before the first scenario,
  so the backdrop video kept playing. With only glava paused, the 1080p window
  went from 10-20 to 2 missed vsyncs a minute (interval p99 about 20.5 to
  18.7 ms), but one swap-blocked stall a minute (45-56 ms) remains.
  Fullscreen 1440p still has 14-15 missed vsyncs and 3 stalls a minute.
  Remaining: stop the backdrop through its supervisor (pausing mpv makes it
  restart the backdrop) and measure once without picom.

## Processing

- [x] **Benchmark Stem Fission against SAM Audio** (p2) [test] (added 2026-12-30) (done 2026-12-30 11:33)
  SAM Audio's weights are unchanged since 2025-12-30 and its repository's
  last commit was in May 2026. Meta's Stem Fission (`facebook/stem-fission`,
  arXiv 2612.27694, MIT code and weights, uploaded 2026-12-24) separates
  vocals, drums, bass and other with no prompts; its card claims
  state-of-the-art quality, v1-Small (444M) in about 4 GB VRAM at bf16 and
  v1-Large (1034M) in about 7 GB. A fixed-stem separator should output near
  silence for an absent stem, SAM's main failure here. First check v1-Small
  on the GTX 960, then score both on the MUSDB18
  wide-run cases with the existing scorer (absent fill-in, gain, lag, seams,
  run time).
  **Local trial (2026-12-30, 30 s of Billie Jean, v1-Small):** torch 2.14.1+cu126
  supports the GTX 960 (sm_50 build). One pass OOMs in fp32 and fp16: the
  desktop holds about 0.93 GB, leaving about 3 GB. CPU fp32 works at 0.06x
  real time. Two passes (encoder over every chunk, then the separator alone,
  fp16) fit: peak 0.9 GB then 2.1 GB, 0.25x real time (34 s encode + 86 s
  separate), stems within 58-66 dB SNR of the CPU fp32 run.
  **Tooling (v0.41.0):** `workers/stem_fission` (pinned env, two-pass worker,
  resumable; weights in data/models/stem-fission), `harmonic stem-fission
  score-musdb` and `compare-musdb`; both scorers now report lag-aligned SDR.
  **Result (138 jobs, 16 MUSDB18 test tracks, v1-Small fp16 on the GTX 960,
  about 79 s per 20 s job, 3 h 0 min):** Stem Fission beats every SAM prompt.
  Median lag-aligned SDR vocals 16.6 dB (SAM best 5.2), drums 16.4 (7.9),
  bass 12.9 (1.7), other 12.3 (SAM has no prompt); median gain 0.95-0.98
  (SAM 0.83-0.92). Absent stems stay silent: 105 of 109 absent cases pass
  the 0.05 RMS limit (SAM 6 of 145 across its prompts). The paper
  (section 4) says no MUSDB18-HQ tracks were used in training, so the test
  split is a fair test. Not checked: seams across full songs, and listening.
  Evidence:
  data/stem-fission/musdb-wide-run/ (results, scores, sam-scores, compare.json).
- [ ] **Use Stem Fission results as a feature source** (p2) [feature] (added 2026-12-30)
  It scored far above SAM on vocals, drums and bass, but its results stop at the
  scorer: the source-feature adapter in `src/harmonic_analysis/bundle.py`
  accepts only `harmonic.sam-audio-result.v1` and the SAM song result. Accept
  `harmonic.stem-fission-result.v1` too, add full-song jobs, and keep SAM for
  prompted sources. Decide after the Stem Fission listening review.
- [ ] **Define shared SAM cache and cross-version compatibility** (p2) [feature] (added 2026-11-19)
  Job-local resume validates code and recorded runtime identity. Evaluate
  content-level dependency fingerprints and compatibility across versions before
  registering SAM artifacts in the mix-only catalog. Full source hashes also
  invalidate reuse after docstring edits.
- [ ] **Evaluate finer checkpoints and OOM recovery** (p2) [feature] (added 2026-11-19)
  Per-prompt checkpoints now atomically preserve completed target/residual pairs,
  validate their run binding and audio on resume, and skip completed prompts.
  Synthetic interruption/OOM recovery is tested. Real CUDA OOM recovery passed
  on Blackwell (2026-12-04, memory-fraction cap mid-chunk: chunk and prompt
  checkpoints reused, 16/18 WAVs bitwise equal, the interrupted prompt within
  -126 dBFS; workers/sam_audio/README.md). Remaining: account for
  startup/model scratch outside the bound output.
- [x] **Keep Python and native provenance validation in agreement** (p2) [test] (done 2026-11-20 17:20)
  Shared full-song bundle fixtures verify that both readers reject missing chunk
  indices, invalid job/model/worker hashes, mismatched run bindings, malformed
  auxiliary revisions, invalid codec hops, inconsistent chunk prompts, missing
  trim metadata, and negative levels.
- [x] **Set up Claude Code project files and GitHub release publishing** (p2) [chore] (done 2026-11-26 00:46)
  `CLAUDE.md` imports `AGENTS.md` and adds Claude-specific notes, and
  `.claude/settings.json` holds the command allowlist. `just release` now
  fetches tags, accepts a summary and trailer, and runs `just publish-release`,
  which builds notes from `scripts/version.py notes` (covered by
  `tests/test_version.py`).
- [ ] **Bound memory for long recordings** (p3) [perf] (added 2026-11-19)
  Worker plan validation and inspection now stream PCM checks by chunk.
  Stitching now bounds float64 scratch to a chunk/overlap and measures levels
  blockwise; its mono source and float32 outputs still grow with track length.
  Feature extraction and playback still load whole tracks. Continue reducing
  those allocations; the broader bounded-memory task remains incomplete.
  **Owner (2026-12-30):** no long mixes are planned, only regular song
  lengths (a 5-minute song decodes to about 115 MB), so this waits until
  longer recordings are wanted.
- [ ] **Add validated artifact retention and cleanup policies** (p2) [feature] (added 2026-11-19)
  Keep current benchmark WAVs/jobs for quality review. Delete separated audio
  only after validating durable features/provenance and confirming retention
  needs; distinguish raw inference cache from reusable feature artifacts.
- [x] **Review licenses before distribution or service use** (p2) [docs] (added 2026-10-22) (done 2026-12-31 19:26)
  Done in `docs/licenses.md`: no conflict for local use; what shipping binaries,
  Stem Fission or SAM would need. The open decisions are the next item.
- [x] **Choose Harmonic's license** (p2) [docs] (added 2026-12-31) (done 2027-01-01 00:24)
  MIT, like the owner's other projects: the owner left the choice to Claude on
  2027-01-01. It covers Harmonic's own code and docs, not the engines, model
  weights, presets or music (`docs/licenses.md`).
- [ ] **Decide the open license questions** (p2) [docs] (added 2026-12-31)
  From `docs/licenses.md`. (1) Before any commercial SAM use, ask Meta which
  license covers the `core` package of Perception Models (its metadata says FAIR
  Noncommercial, which also covers outputs; its encoder license and README say
  Apache-2.0). (2) Before shipping presets, decide on their unstated licenses.
- [x] **Clean prompt scratch directories whose suffix contains `_`** (p2) [bug] (done 2026-11-26 00:55)
  `workers/sam_audio/worker.py:293` matches `-[a-z0-9]{8}`, but `tempfile.mkdtemp`
  suffixes also use `_`, so about 20% of abandoned prompt checkpoints survive
  resume. Use `[a-z0-9_]{8}` like the chunk regex at line 280 and add an
  underscore case to `tests/test_sam_chunks.py` (around line 352).
- [x] **Pin the auxiliary T5 revision for excerpt runs** (p2) [bug] (done 2026-11-26 00:55)
  `worker.py run()` defaults `text_revision` to None and `just sam-run` passes
  none, so excerpt runs resolve the current T5 head. Song plans already pin
  `sam_chunks.TEXT_REVISION`. Store the revision in excerpt jobs or default it,
  and expose it in the recipe so excerpt results stay comparable.
- [x] **Fail releases when integration tests are skipped** (p2) [test] (done 2026-11-26 02:31)
  Native, FFmpeg, and projectM tests use `skipUnless`, so `just release` can
  publish on a host without ffmpeg or a player build. Add an opt-in flag (for
  example `HARMONIC_REQUIRE_INTEGRATION=1`, set by `release`) that turns those
  skips into failures, or at least report the skip count.
- [x] **Cover the remaining `harmonic-sam` subcommands and benchmark edges** (p2) [test] (done 2026-11-26 02:31)
  No argparse-level tests for `prepare-vocal-benchmark`, `benchmark-vocals`,
  `stitch`, `validate-song`, `inspect-song`, or `--target` parsing
  (`sam_cli.py`). `tests/test_sam_benchmark.py` lacks unequal stems, excerpts
  past the stem end, rank-deficient gain fits, silent references, and argument
  checks (`sam_benchmark.py:21-90`).

- [x] **Make the MUSDB multi-target benchmark a project command** (p2) [feature] (done 2026-11-26 16:30)
  `data/aws-gpu/musdb-run/{prepare,score,context}.py` are local evidence
  scripts. Move stem extraction, case generation, lag-aligned multi-stem
  scoring, and the common-core context comparison into `harmonic_analysis`
  with tests and `just` recipes, so future model or prompt changes can be
  re-run the same way.
  **Done (v0.22.0):** `harmonic_analysis.sam_musdb` with `prepare-musdb`,
  `score-musdb`, and `musdb-context` (`just sam-musdb-*`). From the md5-verified
  zip it reproduces the archived run's references, job inputs, scores, and
  context comparison exactly. Silent present targets now score as dropouts.

## Local experience

- [x] **Version 0.22.8 was bumped in only two of four files** (p1) [bug] (done 2026-12-02 21:24)
  Commit 07c47b0 (already pushed with tag v0.22.8) set `pyproject.toml` and `uv.lock`
  to 0.22.8 but left `CMakeLists.txt` and `src/harmonic_analysis/__init__.py` at 0.22.7,
  so `just check-version` fails and the next `just release` stops at its first step;
  the player also reports 0.22.7. Fix in the next patch release: let `just bump patch`
  sync all four files to 0.22.9 (verify `scripts/version.py` reads pyproject as the
  source), and do not move the published v0.22.8 tag.
  **Done (v0.22.9):** the two files were set back to 0.22.8 so `check_versions` passes,
  then `just bump patch` moved all four to 0.22.9; v0.22.8 is untouched.
- [x] **Native build and tests fail on charon after the 26.04 upgrade** (p2) [bug] (done 2026-12-02 21:24)
  Found 2026-11-27 while routing `just test` through test-progress (0.22.8). `just build` stops in
  SDL3's Wayland backend: `libdecor.h: No such file or directory` (the libdecor dev package is
  missing). The binaries already in `build/` link against `libavformat.so.61`, which the release
  upgrade replaced, so the 26 native integration tests (`test_player`, `test_cli` player and
  projectm checks, `test_catalog` import) fail with "error while loading shared libraries". Fix:
  install libdecor's dev headers (or turn off SDL's libdecor support), rebuild against the
  current FFmpeg, rerun `just test`.
  **Done (v0.22.9):** CMake now builds SDL without libdecor when its dev files are
  missing. Both hosts needed a fresh `build/`; minerva also needed its venv recreated
  (it pointed at the removed Python 3.12). On charon, 40 stale library copies in
  `~/.local/lib` (2026-03-06: libGL*, libglib, libglycin, ...) shadowed the system ones
  through the projectM rpath and broke linking; they are in `~/.local/lib/stale-2026-03-06/`.
  Full suite with integration required: minerva 94 passed, 18 optional skips (no
  projectM); charon 102 passed, 9 optional skips.

- [x] **Release status and push recipes fail under uutils coreutils** (p1) [bug] (done 2026-12-02 21:28)
  Found while releasing 0.22.9: `just release-status` exits 1 with "comm: file 1 is not
  in sorted order" because Ubuntu 26.04's uutils `comm` rejects en_US-sorted input;
  `push-releases` uses the same comparison. **Done (v0.22.10):** both recipes set
  `LC_ALL=C`.

- [x] **Import line-timed lyrics with manual timing correction** (p2) [feature] (done 2026-12-29 20:50)
  Preserve recording identity, lyric provenance, and user adjustments.
  **Plan (owner, 2026-12-29):** local LRC files first (LRCLIB later), stored
  outside the immutable bundles as `harmonic.lyrics.v1` JSON named by the
  source SHA-256 under `$XDG_DATA_HOME/harmonic/lyrics/`
  (`HARMONIC_LYRICS_DIR` overrides). `harmonic lyrics import|show|offset`;
  `harmonic catalog import` picks up a `Track.lrc` beside `Track.mp3`. The
  player shows the current and next line with the existing ASCII font
  (Unicode is the next item); L hides them, `[`/`]` move them 100 ms, Shift+L
  saves the correction.
  **Done (v0.32.0):** as planned. Python and native readers refuse the same
  malformed files (shared cases in `tests/test_player.py`); the keys and
  Shift+L save were checked on a private Xvfb.
- [x] **Import lyrics from LRCLIB** (p3) [feature] (added 2026-12-29) (done 2026-12-30 04:30)
  Look up synced lyrics by artist, title, album and duration
  (lrclib.net/docs), write the same `harmonic.lyrics.v1` file with the
  provider in `source`, and keep it opt-in (network). Check that its terms
  allow local caching before using it.
  **Done (v0.39.0):** `harmonic lyrics fetch RECORDING` (names from tags or
  an "Artist - Title" file name; `--artist`/`--title`/`--album`, `-n`).
  LRCLIB's docs state no license or caching terms; the owner chose to build
  it for personal use (2026-12-30) with a generic `harmonic/VERSION`
  User-Agent that does not identify the owner. Live check: Billie Jean, 57
  lines, the first at 0:29.22.
- [ ] **Fetch lyrics from sleeve, with word times** (p3) [feature] (added 2027-01-01)
  `harmonic lyrics fetch RECORDING --from sleeve`, beside LRCLIB: several
  sources, the owner's picks and offsets, and `words` in each line of
  `harmonic.lyrics.v1`. The contract is agreed: `docs/sleeve.md` (the command,
  the mapping, what both readers check), and sleeve's `docs/harmonic.md` for
  what it prints. Add the word checks to the shared Python/native cases.
  Showing words in the player is separate work.
- [x] **Support Unicode text rendering** (p2) [feature] (added 2026-10-22) (done 2026-12-29 21:20)
  Replace the ASCII bitmap font before translated lyrics/non-ASCII metadata.
  **Plan (owner, 2026-12-29):** FreeType + fontconfig (system libraries; a
  font per character, nothing bundled), for lyrics and titles only; the HUD
  keeps the pixel font. No shaping yet.
  **Done (v0.33.0):** as planned, with the pixel font as the fallback when no
  font loads. Render-check frames show accents, Cyrillic, Greek and Japanese.
- [ ] **Shape complex scripts in player text** (p3) [feature] (added 2026-12-29)
  Lyrics and titles in Arabic, Hebrew or Indic scripts draw letters unjoined
  and in logical order. Add HarfBuzz shaping (and bidi for right-to-left)
  to `Renderer::unicode_text` when such lyrics are actually used.
- [ ] **Evaluate one mood/genre tagger** (p2) [feature] (added 2026-10-22)
  Recheck provider availability/terms, retain scored labels and provenance, and
  keep inferred context distinct from measured activity and user overrides.
- [x] **Add a small scene controller and palette mappings** (p2) [feature] (added 2026-10-22) (done 2026-12-29 22:04)
  Start with restrained transitions using existing mix/source features.
  **Done (v0.36.0, owner choices 2026-12-29):** six controls (energy, pulse,
  bass, voice, brightness, intensity) with lookahead smoothing in
  `native/src/scene.cpp`; a controls view and a palette backdrop; five
  palettes picked from tonal brightness and loudness, `--palette`/P override.
- [x] **Connect catalog selection to playback** (p2) [feature] (added 2026-10-22) (done 2026-12-29 21:25)
  Select a registered bundle/location and add playlist navigation while retaining
  checksum validation. SAM catalog support depends on complete provenance keys.
  **Plan (owner, 2026-12-29):** step 1 is `harmonic play [QUERY...]`: match
  catalog recordings by tags and file names (fzf when several match on a
  terminal), pick the newest existing bundle and an existing audio path, and
  start the player, which still checks the checksums. Playlist navigation in
  the player is step 2.
  **Done (v0.34.0):** step 1 as planned (`harmonic play`); step 2 is its own
  item below.
- [x] **Playlist navigation in the player** (p2) [feature] (added 2026-12-29) (done 2026-12-29 21:39)
  `harmonic play QUERY` plays one recording. Let a query that matches several
  (or a saved list) play them in turn: the player loads the next bundle at the
  end of a recording, with keys for next and previous, verifying each bundle
  and its audio as it loads, and its lyrics found by hash as now.
  **Plan (owner, 2026-12-29):** fzf multi-select (Tab marks; marked ones
  play in list order), `--all` off a terminal. The player takes several
  `BUNDLE --audio PATH` pairs, advances at the end of each recording, and
  Page Down / Page Up go to the next / previous. A recording that fails to
  load is skipped with a warning.
  **Done (v0.35.0):** as planned; the next recording is loaded and verified
  in the background while one plays.
- [x] **Serve the web interface on the LAN** (p2) [feature] (done 2026-12-03 22:53)
  `just web` binds 0.0.0.0 and prints the LAN URL; `host=127.0.0.1` keeps it
  local. `harmonic web serve` itself still defaults to 127.0.0.1.
- [x] **Optional access token for LAN web serving** (p3) [feature] (added 2026-12-03) (done 2026-12-30 04:23)
  `harmonic web serve` has no authentication, so on the LAN anyone on the
  network can read the explorer data and the indexed recordings. Add an
  optional `--token` (query parameter once, then a cookie) in
  `src/harmonic_analysis/web.py` if the server is used on shared networks.
  **Done (v0.38.0):** `--token=auto|TOKEN` (`just web token=auto`): printed
  URLs carry `?token=`, which sets an HttpOnly, SameSite=Lax cookie per port
  and redirects without it; anything else gets 401. Plain HTTP still: it
  keeps out others on a trusted network, not an eavesdropper.

## Later milestones

- [ ] **Build spatial, radial, and vocal/lyric scenes** (p3) [feature] (added 2026-10-22)
  Use validated source features and measure transitions on the target GPU.
- [ ] **Add resumable library processing and resource accounting** (p3) [perf] (added 2026-11-19)
  Establish single-recording quality first, then concurrency/memory limits,
  runtime/storage/cost reporting, cancellation, and queue recovery.
- [ ] **Build the authenticated metadata/artifact service** (p3) [feature] (added 2026-10-22)
  Resolve recording matching and redistribution permissions first; do not
  distribute original recordings. Other-platform packaging is still unverified.
- [ ] **Compare alternate checkpoints or separators when useful** (p3) [test] (added 2026-11-19)
  Smaller SAM checkpoints, Demucs, or paid services can provide controlled
  references if access, licensing, capacity, and the quality question warrant it.

- [x] **Return clean errors for malformed stitch completion records** (p3) [bug] (done 2026-11-26 02:31)
  `sam_chunks.py:357-358` indexes `run["plan_sha256"]` directly; a missing key
  or a non-object JSON raises KeyError/TypeError past the CLI's OSError and
  ValueError handler (`sam_cli.py:278`). Wrap the read in ValueError.
- [x] **Re-check WAV digests when scoring the benchmark** (p3) [bug] (done 2026-11-26 02:31)
  `sam_benchmark.py:92-93` reads the target/residual again after validation
  without comparing them to the report sha256 (stitching does), and a
  `struct.error` from `read_wave` reaches the user as a traceback.
- [x] **Record stem provenance in benchmark jobs and scores** (p3) [feature] (done 2026-11-26 11:59)
  `sam_benchmark.py:43-44` stores a placeholder source path and only the PCM
  hash. Store each stem's path, sha256, and PCM sha256 so archived scores trace
  back to their source assets.
  **Done (v0.21.0):** cases record `source.stems` (path, sha256, PCM sha256);
  mixed scoring refuses unrecorded stems and reports `reference_stems`.
- [x] **Add just recipes for the vocal benchmark** (p3) [docs] (done 2026-11-26 02:31)
  Only `sam-vocal-control` exists. `workers/sam_audio/README.md:524-527` calls
  `harmonic-sam prepare-vocal-benchmark` and `benchmark-vocals --case mix`
  directly. Add recipes for preparing and scoring each case and update the README.
- [x] **Honor `HARMONIC_PLAYER` in the chunk tests** (p3) [test] (done 2026-11-26 02:31)
  `tests/test_sam_chunks.py:28` hard-codes `build/harmonic-player`, while the
  other test files accept the override.
- [x] **Make the presence-threshold evaluation a project command** (p3) [feature] (done 2026-12-02 21:50)
  `data/aws-gpu/musdb-wide-run/analyze.py` (presence AUC, threshold sweep,
  prompt-by-register, and context summaries over a scored MUSDB run) is a
  local evidence script. Move it into `sam_musdb` with tests and a recipe, as
  was done for scoring.
  **Done (v0.23.0):** `sam_musdb.analyze` with `analyze-musdb` and
  `just sam-musdb-analyze`. On the wide run it reproduces `analysis.json` exactly
  (archive sha256 unchanged); presence records are validated against provenance and checksums.
- [x] **Shorten the MUSDB scoring tests** (p3) [test] (done 2026-12-03 21:41)
  `tests/test_sam_musdb.py` takes about 75-90 s of the 134 s suite: scoring a
  fixed 20 s case costs about 3.5 s (window lstsq and 2M-point FFTs). Allow a
  shorter core for synthetic tests (a module-level length the tests override)
  or score fewer targets per job, keeping one full-length case.
  **Done (v0.28.2):** 19 of ScoreTests' 43 s were one refusal test: `score()`
  scored every job before refusing an existing output. It now refuses first
  (as do `stitch_song` and `prepare_cases`), and ScoreTests takes about 20 s.
  A shorter synthetic core was not needed.
- [x] **Halve the cross-correlation FFT in MUSDB scoring** (p3) [perf] (added 2026-12-03) (done 2026-12-30 04:12)
  `sam_musdb.best_lag` pads to the next power of two above `2 * len`
  (2^21 points for 20 s), but lags are limited to `MAX_LAG`, so
  `len + MAX_LAG` (2^20) gives the same correlation. About 1 s of a 2.9 s
  job score. Scores change only at rounding level; re-check the archived
  wide-run scores still reproduce before switching.
  **Done (v0.36.1):** the transform is `max(len) + MAX_LAG` long, rounded up
  to a power of two. A 20 s correlation takes 165 ms instead of 298 ms. The
  old code reproduced all 139 archived wide-run score files bit for bit; the
  new one differs by at most 8.6e-16 relative (24 files identical, no lag or
  flag changed). `BestLagTests` compare against a direct correlation at
  +/-MAX_LAG on the tightest transform size, and fail one sample short of it.
- [x] **Install the web packages in CI** (p2) [bug] (done 2026-12-03 21:41)
  v0.28.0 made `tests/test_web_frontend.py` a required integration, and CI
  sets `HARMONIC_REQUIRE_INTEGRATION=1` without `npm ci`, so its next run
  would fail. **Done (v0.28.2):** CI sets up Node 24 and runs `npm ci` in
  `web/`; README notes that release and CI require the web packages.
- [x] **Add CI for the Python tests and native build** (p3) [chore] (done 2026-11-26 12:30)
  No `.github/` workflows exist; only a local `just release` runs the suite.
  A minimal workflow with ffmpeg installed and projectM optional would catch
  regressions between releases.
  **Done (v0.21.1):** `.github/workflows/ci.yml` builds SDL3 and the player on
  `ubuntu-24.04` and runs `just test` with `HARMONIC_REQUIRE_INTEGRATION=1`
  (offscreen video, dummy audio). Verified on a temporary branch before release.
- [x] **Update stale schema references in README** (p3) [docs] (done 2026-11-26 11:56)
  The heading at `README.md:560` still reads "schema versions 1 and 2" though
  the section documents schema 3, and `README.md:655` says validated SAM
  outputs adapt into schema-2 bundles; the adapter writes schema 3 since
  v0.18.0. Retitle the section and update the sentence.
  **Done (v0.20.1).**

## Listening

Items waiting on owner listening or watching, set aside until those reviews.

- [ ] **Listen to Stem Fission on the SAM wide-run windows** (p2) [test] (added 2026-12-30)
  The same 28 windows as the SAM wide-run listening set, from Stem Fission
  v1-Small: input, stem, residual (input minus stem), 6 s each. Playlist
  `data/stem-fission/musdb-wide-run/listening/review.m3u`; `notes.md` beside it
  puts the SAM verdict for each set next to an empty cell for this one.
  Sets 1-16 (absent stems) measure 0.00-0.04 stem/input RMS, so check that
  they sound silent and that the residual is the whole input. Set 21 is
  labeled "drum stem below -40 dB", yet both SAM and Stem Fission (0.52 RMS)
  output audible drums: decide whether the label or both separators are wrong.
  Built by `data/stem-fission/musdb-wide-run/listen.py`.
- [ ] **Review full-song vocal consistency and seams** (p1) [test] (added 2026-11-19)
  Compare the aligned 72–98 second source, vocal target, and residual clips
  in `data/source-check-v0.12.0/vocal-review/`. Check whether a vocal phrase
  fades out of the target or stays in the residual at 80–90 seconds. Then
  review the full tracks and the unnormalized seam clips at 24, 72, 80, 88,
  and 264 seconds in `data/source-check-v0.12.0/seam-review/`. Listening
  review and approval remain incomplete. **Owner finding (2026-11-20):** vocals
  drop out of the reviewed target and remain in the residual. This confirms the
  audible dropout; other seams and the full track still need review.
  On 2026-11-20, the original artifacts were
  recovered from Charon and revalidated on Minerva. A six-clip playlist with
  72–98 and 82–88 second mix/target/residual comparisons is available on both
  computers at `data/recovery-minerva-20261120/listening/review-order.m3u`.
  The full-song vocal-only 20s/2s candidate completed on Blackwell across
  17 chunks. The checksum-verified focused and full-track playlists are under
  `data/aws-gpu/vocal-full-song/listening/` on Minerva and Charon. The owner
  reviewed five focused sections. The 20s candidate had clearer vocal entry
  at 24–36 seconds, improved the main dropout at 78–96 seconds, and stayed
  mostly vocal at 258–270 seconds. Both window lengths left singing in the
  residual at 116–124 seconds. Full-song listening approval remains open.
  **Four-way Billie Jean review (owner, 2026-12-03):** notes in
  `data/aws-gpu/vocal-prompt-song/listening-notes.md`. The owner chose
  `singing voice` 20s/2s and approved its vocal and seams: no audible
  crossfade artifacts, a consistent vocal through the song, and a residual with
  "hardly any voice bleeding, consistent and seamless" instruments.
  Consistency is not approved, for two reasons. First, before the vocal enters
  (0-30 s; presence 0.08 at 15-23 s) the target carries the mix. Second, the
  bass, keyboard and drum bleed in the target changes in steps (bass leaves at
  about 2:10 and returns 2:30-3:10; drums thin in the residual from 3:20). The
  step at 2:06 falls on a chunk seam (126-128 s), which suggests each chunk
  settles its bleed on its own. `man singing` 20s lost the vocal for whole
  chunks (target nearly silent 1:48-2:25 and at 116-124 s, both
  chunk-aligned). Both 10 s versions switched instruments every few chunks
  and left vocal in the residual (1:45, 2:35). Follow-ups: "Gate vocal targets
  where presence is low" and "Even out chunk-to-chunk bleed in vocal targets".
- [ ] **Gate vocal targets where presence is low** (p1) [feature] (added 2026-12-03)
  On Billie Jean the `singing voice` target carries the mix before the vocal
  enters (presence 0.08 at 15-23 s), and MUSDB absent targets are always filled
  with a whole instrument. Decide whether the gate belongs in the feature
  bundle or in the scene layer, which already receives the raw presence. In
  the bundle it would attenuate target features where presence is below 0.36
  (with a short ramp). In the scene layer it would read presence as it does
  now. Then check the Billie Jean intro by ear.
  **Implemented (v0.25.0, bundle):** schema 4 adds `gated_target` /
  `gated_residual` streams for `singing voice` (0.36) and `drums playing`
  (0.16): 0.52 s pre-open and hold, 50 ms ramp, removed audio moved into the
  residual. On Billie Jean the gate is closed 0-12.8 s and 15.0-28.8 s (vocal
  enters about 30 s) and for six short gaps (52.3-54.1, 68.5-70.1, 207.8-208.4,
  213.8-214.0, 216.0-216.6, 294.7-295.9 s). **Owner listening pending:**
  `data/aws-gpu/vocal-prompt-song/gate-review/` (`listening/gate-review.m3u`,
  `listening-notes.md`) on Minerva and Charon.
  Over 134 MUSDB18 tracks (2026-12-04) the best `singing voice` threshold is
  0.40 (90% 0.38-0.44; 0.36 now) and `drums playing` 0.18 (0.14-0.24; 0.16
  now). Consider 0.40 for vocals with the gate review.
- [ ] **Even out chunk-to-chunk bleed in vocal targets** (p2) [test] (added 2026-12-03)
  The Billie Jean `singing voice` 20s target keeps differing amounts of bass,
  keyboard and drums from one chunk to the next (owner, 2026-12-03). A
  bass-band share step at 126 s falls on a seam. Measure each chunk's band
  shares on the stitched song, and test whether a longer overlap or longer
  chunks reduce the steps.
  **Measured (2026-12-03, local, no stems needed):** in each 2 s overlap, two
  neighbouring chunks separated the same audio, so their disagreement there
  measures chunk-to-chunk inconsistency directly. Disagreement is the
  difference in target share of the mix's band energy. For 20s/2s, bass
  30-150 Hz has median 0.10, p90 0.18, max 0.57 (at 18 s, inside the gated
  intro; next are 0.19 at 126 s, the owner's 2:10 bass step, and 0.17 at 90 s).
  Low-mid has median 0.10, p90 0.29. 10s/2s is clearly worse on bass (median
  0.14, p90 0.45), which matches the owner hearing more switching. Outside the
  gated intro, 20s/2s steps are modest but audible.
  **GPU run (2026-12-03, v0.26.1, about 16 instance-minutes):** in
  `data/aws-gpu/song-policy-v0.26.1/` (`measurements.json`, `stitched/`).
  Overlap disagreement, vocal target (median / p90):
  - 20s/2s: bass 0.10 / 0.18, vocal band 0.17 / 0.31.
  - 20s/4s: bass 0.10 / 0.22, vocal 0.19 / 0.43. No better than 2 s.
  - 30s/4s: bass 0.04 / 0.16, vocal 0.07 / 0.19. The most consistent
    everywhere, over 11 overlaps.

  Seams fall at different song times in each version, so content and
  setting are mixed. On MUSDB18, 30 s context never improved gain.
  **Next:** owner listening of 30s/4s against 20s/2s (seams and bleed), then
  decide the chunk default.
  **Command and packet (v0.27.0):** the measurement is
  `harmonic-sam overlap-bleed PLAN RESULTS [--target NAME] [--output FILE]`
  (`sam_chunks.overlap_disagreement`; chunk WAVs are checked against their
  reports). The packet in `data/aws-gpu/song-policy-v0.26.1/bleed-review/`
  (`listening/bleed-review.m3u`, `listening-notes.md`, on Minerva and Charon)
  plays the mix, then 20s/2s and 30s/4s target and residual, for the seams
  where either steps most: 80, 145, 236 and 271 s. **Owner listening
  pending;** the default stays 20s/2s until then. The first attempt (`song-policy-v0.26/`)
  stopped on the justfile `HOME` bug fixed in v0.26.1.
- [ ] **Find a bass presence prompt that does not fire on guitar** (p2) [test] (added 2026-12-03)
  Owner listening (2026-12-03) heard guitar in every absent-bass target that
  `bass guitar playing` presence scored 0.66-0.99 (sets 6, 9, 12, 25, 26). Score
  alternative presence prompts ("bass", "bass line", "electric bass", "low bass
  notes") on the wide run's no-bass and mix jobs (presence only, no separation)
  and compare AUC and absent recall with `just sam-musdb-analyze`. Needs the GPU host.
  **Prepared (v0.29.0):** `just sam-musdb-retarget` copied the wide run's 90
  non-context jobs with `bass guitar playing` (baseline), `bass`, `bass line`,
  `electric bass` and `low bass notes` into `data/aws-gpu/bass-prompts/prepared/`.
  Presence is measured inside separation, so the run separates too (about 17
  GPU-minutes; the clips also allow listening for guitar fill-in).
  **GPU run (2026-12-03, v0.29.0, about 35 instance-minutes):** in
  `data/aws-gpu/bass-prompts/` (`analysis.json`). AUC / best threshold /
  present / absent recall: `bass guitar playing` 0.902 / 0.34 / 0.95 / 0.67
  (reproduces the wide run), `bass` 0.952, `bass line` 0.948, `electric bass`
  0.950, `low bass notes` 0.966 / 0.46 / 0.94 / 0.91. `low bass notes` clears
  the owner's guitar sets 9, 12 and 26, is at threshold on 6 and still fires on
  25; set 27's bass is missed by all. **Owner listening pending:**
  `listening/review.m3u` (10 sets). Then decide whether `low bass notes`
  replaces `bass guitar playing` in `DEFAULT_TARGETS` (new jobs, new
  thresholds) and whether bass can leave `low_confidence`.
  **All MUSDB18 tracks (2026-12-04):** over 134 tracks (standard cases) the
  `low bass notes` threshold is 0.60 (90% 0.48-0.68; AUC 0.947) and `bass
  guitar playing` 0.56 (0.42-0.72; AUC 0.898). On natural 10 s windows with
  drums and guitars/keys but no bass, `bass guitar playing` fires in 42-48% at
  0.34 and `low bass notes` in 16-19% at 0.46, 7-15% at 0.60
  (workers/sam_audio/README.md). Before deciding, check by ear: Black Bloc 178 s
  and Triviul - Dorothy 6 s (bass missed), North To Alaska 86 s (fires, no bass
  stem). **Owner listening pending:** `data/aws-gpu/train-bass/listening/`
  (`review.m3u`, 12 sets of 10 s: 4 misses, 4 false alarms, 4 where only
  `bass guitar playing` fires; each plays input, the bass or other stem, both
  targets and the `low bass notes` residual).
- [ ] **Choose per-source presence thresholds for scenes** (p2) [feature] (added 2026-11-26)
  The bundle stores raw probabilities. Pick scene thresholds (vocals about 0.2
  on MUSDB18) and decide how scenes treat `low_confidence` bass and
  `unbenchmarked` prompts. Validate on Billie Jean by listening.
  **Decision (2026-12-03):** scenes use the bundle's gated streams for
  `singing voice` (0.36) and `drums playing` (0.16), the same thresholds as the
  gate, and read bass and `unbenchmarked` prompts as raw levels only, never as
  presence. Remaining: the by-ear check of the gate (gate-review packet), then
  the scene controller (local experience section) implements it.
  **Wide-run thresholds (2026-11-26, 1 s mean probability, best balanced
  accuracy):** `singing voice` 0.36 (present/absent recall 0.92/0.95; the
  upstream 0.3 is nearly as good), `drums playing` 0.16 (0.94/0.98),
  `bass guitar playing` 0.36 (0.94/0.69: keep `low_confidence`), `man singing`
  0.10 and `woman singing` 0.06. The gendered prompts detect a voice type, not
  vocal presence; gate scenes on `singing voice`. Implement once the prompt
  default is decided.
  **Listening (2026-12-03):** `singing voice` 0.36 and `drums playing` 0.16
  rejected every absent target by ear, so keep them. Bass presence cannot gate
  scenes on its own: it fires on guitar (0.66-0.99). Keep bass `low_confidence`
  until a presence prompt that separates bass from guitar is found.
  **Per-track spread (2026-12-03):** each track's own best cutoff ranges over
  0.14-0.56 for `singing voice`, 0.04-0.46 for drums and 0.16-0.94 for bass.
  At the global cutoffs, 11 of 16 tracks lose 0.03 balanced accuracy or less on
  vocals; 5 lose 0.07-0.11 (AM Contra, Motor Tapes, Nerve 9, PR - Happy Daze,
  Secretariat). Selection groups do not predict the best cutoff.
- [ ] **Tune the scene controls by watching real songs** (p2) [test] (added 2026-12-29)
  The smoothing times, lookahead and normalization percentiles are first
  guesses, checked only on Billie Jean's render. Watch the controls view on
  contrasting recordings (quiet, dense, no drums, a cappella) and adjust;
  check the palette heuristic's thresholds the same way.

## Completed

### Verified foundation (completed 2026-11-26)

- [x] **Resume SAM song chunks at prompt boundaries** (p2) [feature] (done 2026-11-20 17:36)
  Each completed target/residual pair is checkpointed atomically under its
  unfinished chunk. Restart verifies job/run identity, prompt, WAV checksums,
  lengths, levels, and reconstruction statistics, then reruns only unfinished
  prompts. Synthetic interruption/OOM and checkpoint-corruption cases pass.
  Real GPU OOM recovery passed on 2026-12-04 (see the open item above).

- [x] **Reduce full-song stitching scratch memory without changing audio** (p2) [perf] (done 2026-11-20 17:15)
  Chunk-sized float64 overlap-add, direct mono plan loading, blockwise statistics,
  and direct WAV writes lower peak RSS from 1,087.5 to 280.4 MiB in one local
  full-song restitch including validation. All six WAV hashes match the original
  benchmark and all 216 overlap diagnostics match. Checks cover short/single
  chunks, one-sample final tails, bad fade weights, padding, and exact WAV bytes.
  Measured evidence is in `data/stitch-memory-20261120/`; full-song float32 arrays
  remain and the broader memory task stays open above.

- [x] **Recover and validate Minerva's SAM benchmark artifacts** (p2) [chore] (done 2026-11-20 16:41)
  Copied 422 files (1,001,872,094 bytes) from Charon without overwriting files;
  every SHA-256 matched. Revalidated 37 raw chunk results, the three full-song
  target/residual pairs, the original excerpt, four context jobs, and native
  source features. Recomputed both vocal fades exactly and verified the
  unblended 82–88 second center matches the raw chunk sample for sample.
  Transfer/validation reports and the listening packet are under
  `data/recovery-minerva-20261120/`. The 12-file listening packet and reports
  were copied back to Charon and independently checked by SHA-256.
  Full-song listening approval and context inference remain open above.

- [x] **Install and verify Minerva's projectM playback setup** (p2) [chore] (done 2026-11-20 15:58)
  Local projectM 4.2.0 revision `9e26f5b5bf89b015f197a16a61bcb21f4946d985`
  enables the preset player/checker. All 63 tests pass (9 optional global-tool
  skips); a 180-frame 1080p diagnostic preset passed on the GTX 960, with
  1.64 ms mean and 2.33 ms p95 completed-render time after 30 warmup frames.
  This single-preset offscreen check does not establish general preset performance
  or physical-output latency. Evidence: `data/minerva-projectm-check-20261120/`.
- [x] **Install Minerva's isolated SAM dependencies** (p2) [chore] (done 2026-11-20 15:58)
  `just sam-sync` installs the locked Python 3.11/CUDA 12.8 environment.
  SAM Audio/processor, TorchCodec, and xformers imports pass.
  GPU inference remains blocked: the GTX 960's `sm_52` is excluded from the
  wheel's compiled architectures; a tiny CUDA operation fails with no kernel
  image. Hugging Face authentication is absent. No model weights were downloaded.

- [x] **Validate song plans without allocating a full PCM track in the worker** (p2) [perf] (done 2026-11-19 20:34)
  Keep an overlap tail and hash each new sample exactly once. Tests cover the
  bounded validator, conflicting overlap bytes, and the full PCM hash.

- [x] **Bind SAM resume to imported code and runtime identity** (p2) [bug] (done 2026-11-19 20:28)
  Reject changed local worker modules, runtime fingerprints, and mismatched chunk
  binding hashes before reuse. Both readers retain support for legacy reports.

- [x] **Report full-song run stages and end-to-end timing** (p2) [perf] (done 2026-11-19 20:23)
  The CLI reports elapsed time through publication and lock release, and the
  completion report keeps per-invocation stage timings. Cached runs explicitly
  record zero model-setup and inference-stage time. The guide explains the
  historical timer, uncentered correlation, and bounded seam lag search.

- [x] **Clean up abandoned files inside a bound full-song output** (p2) [bug] (done 2026-11-19 20:18)
  Restart removes incomplete worker scratch under the lock after provenance
  checks. Tests verify chunk reuse and preserve unrecognized files and symlinks.

- [x] **Prevent concurrent writers to a full-song SAM output** (p2) [bug] (done 2026-11-19 20:11)
  Competing workers fail before preflight, including when they use a symlink to
  the same output. A process-kill check verifies the next worker can acquire
  the lock and publish results. A subsequent invocation reuses those chunks.

- [x] **Recognize song plans by payload kind in the feature adapter** (p2) [bug] (done 2026-11-19 20:07)
  `sam-features` accepts a valid renamed plan and produces the same feature
  data as the conventional filename.

- [x] **Build the analyzer and native original-mix player** (p2) [feature] (done 2026-11-19 19:05)
  JSON/Arrow features preserve a 48 kHz sample timeline, source/artifact/PCM
  checksums, RMS/peak/onsets, 64 frequency bands, and embedded tags.
- [x] **Verify transport and visible playback controls** (p1) [test] (done 2026-11-19 19:05)
  Owner confirmed physical Billie Jean playback and desktop controls/EOF.
  Automated dummy-audio seeking, pause/resume, offsets, and EOF also pass.
- [x] **Integrate projectM and graph compositing** (p2) [feature] (done 2026-11-19 19:05)
  Verify preset views, cached pause frames, seek/reset behavior, resize, EOF,
  offscreen previews, and base-player operation without optional projectM.
- [x] **Implement the local recording catalog and verified mix reuse** (p2) [feature] (done 2026-11-19 19:05)
  Exact-file identity, relocated sources, corrupt-cache rejection, configuration
  checks, and interrupted registration recovery are covered.
- [x] **Establish task, progress, and release tooling** (p2) [chore] (done 2026-11-19 19:05)
  just commands, colored progress/logs/exit codes, synchronized SemVer, dated
  changelog, annotated tags, atomic pushes, and published-commit builds.
- [x] **Provide global checklist viewing and fzf completion** (p2) [feature] (done 2026-11-19 19:05)
  Safe installation, priorities/categories, incomplete filtering, --all,
  previews/reload, and stale-safe Ctrl-D completion were verified. Optional
  external viewer integrations are separate from application tests.
- [x] **Isolate and pin the SAM GPU runtime** (p1) [feature] (done 2026-11-19 19:05)
  Python 3.11/CUDA 12.8 worker with pinned model/source/lock and auxiliary text
  revision; no model weights installed locally. Minerva's isolated environment
  is installed, with its GPU limitations recorded above.
- [x] **Verify authentication and real GPU inference** (p1) [test] (done 2026-11-19 19:05)
  AWS Blackwell g7e.4xlarge passed CUDA/import/auth checks and actual inference.
  L40S capacity was unavailable; no L40S or longer-context profile is claimed.
- [x] **Benchmark and validate the original excerpt** (p1) [test] (done 2026-11-19 19:05)
  Three prompts, 5.319 seconds total separation; exact 480,000-sample mono WAVs,
  hash/provenance/padding checks, and owner-approved clear targets/clean residuals.
- [x] **Preserve source-feature sample positions and mono levels** (p2) [test] (done 2026-11-19 19:05)
  All six real excerpt streams passed 3,000 RMS/peak window checks (maximum RMS
  error below 1.5e-8, exact peaks). Anti-phase cancellation and float peaks are
  explicit; no automatic gain or model-latency correction is applied.
- [x] **Version and display multi-source feature bundles** (p2) [feature] (done 2026-11-19 19:05)
  Schema 2 adds retained reports and target/residual Arrow streams. Python/native
  validation and R-toggle cards support partial/full coverage; schema 1 stays
  readable. Original stereo mix remains playback/projectM audio.
- [x] **Implement and exercise full-song chunks, stitching, and resume** (p2) [feature] (done 2026-11-19 19:05)
  37 chunks/111 calls, 165.206 seconds separation, 19.074 GiB peak reserved GPU
  memory, 29.878 GiB peak host RSS. All 37 chunks reused on restart; full-length
  WAVs/features/native compositor validated. Listening quality is pending above.
- [x] **Trace the weak vocal interval to the raw chunk estimate** (p1) [test] (done 2026-11-19 19:11)
  Compared all 37 raw chunks. The 80–90 second target RMS is 2.1% of mix RMS,
  versus 32.9% for the next lowest chunk. Recomputed both fades exactly and
  confirmed that the stitched 82–88 second center copies the raw estimate.
  Saved aligned 72–98 second clips at original levels for listening review.
- [x] **Retrieve results and remove temporary AWS resources** (p1) [chore] (done 2026-11-19 19:05)
  Both runs retrieved/validated; full-song transfer checked all 275 output files.
  Instances/disks, buckets, token parameters, roles/profiles, templates, and
  security groups removed; final queries found no active test hosts/tagged disks.
- [x] **Verify the v0.12.0 automated release suite** (p2) [test] (done 2026-11-19 19:05)
  59 tests ran successfully with 9 optional external-tool integrations skipped.
  Real GPU evidence and owner listening approval are recorded separately above.
- [x] **Reassess documentation and the running backlog** (p2) [docs] (done 2026-11-19 19:05)
  Review implementation/evidence after v0.12.0, remove stale future-work/access
  claims, prioritize vocal consistency, and record reliability/scale follow-ups.

### Web interface and documentation (completed 2026-12-03)

- [x] **Build the Harmonic web interface** (p2) [feature] (done 2026-12-03 21:05)
  A local web app for exploring analysis and separation results, beside the
  native player.
  - **Front end:** React + Vite in `web/` (plain JSX). Hash routes for
    Overview, Timeline, Compare and Wiki.
  - **Data:** `harmonic-web build` writes `build/web/` from local `data/`
    through a sources list (MUSDB runs, song versions), skipping missing runs.
  - **Server:** `harmonic-web serve` (`just web`) serves the app, the data and
    WAV audio on 127.0.0.1 with HTTP Range (seekable). Only files listed by the
    build are served; nothing leaves the machine. From charon, use an SSH
    tunnel.
  - **Tests:** vitest for metrics and components; Python for the data
    builder and server (Range, path whitelist).
  **Done (v0.28.0):** `web/`, `harmonic-web build|serve`, and `just web`,
  `web-build`, `web-install` and `web-test`. `just test` runs vitest and a
  production build through `tests/test_web_frontend.py` (required at release).
- [x] **Port the presence explorer** (p2) [feature] (done 2026-12-03 21:05)
  From the 2026-12-03 artifact (scratchpad prototype).
  - **Overview:** computed warnings, hints and suggestions; prompt x context
    ranking (composite of stem gain, leakage, presence balanced accuracy and
    absent fill-in); Billie Jean versions ranked by overlap disagreement; a
    case x prompt table.
  - **Timeline:** song; cases or versions; 10/20/30 s context; prompts; layers
    (presence, clip mean, threshold, target/residual/input RMS, target gain);
    highlight of misses and false alarms; clip-window and per-prompt threshold
    sliders; seams; zoom.
  - **Segments:** select by drag, stats per lane, play input/target/residual,
    pin.
  - **Compare:** pinned segments, and context windows on the shared core.
  - **Help:** every legend item and metric links to the glossary.
  - **Billie Jean:** the version set is listed in a sources file, not
    hard-coded.
  **Done (v0.28.0):** all of the above, plus a narrow-screen layout. Data comes
  from `harmonic-web build`; audio plays from the original WAVs (inputs from a
  16-bit cache) instead of the prototype's AAC stacks. Checked in Chromium:
  every view renders, the four sample audio types load, and byte ranges and
  path traversal behave.
- [x] **Write the project wiki** (p2) [docs] (done 2026-12-03 21:05)
  Markdown in `docs/wiki/`, rendered in the web app and readable on GitHub:
  - glossary;
  - project basics (pipeline, bundles, player, SAM worker);
  - the science of stem separation (masking and generative separation,
    prompting, presence detection);
  - criteria for an accurate target (gain, leakage, fill-in, presence
    accuracy, consistency, listening);
  - what makes it hard (spectral overlap, absent targets, context, chunk
    edges, quiet passages, label rules);
  - measures that increase accuracy (gating, thresholds, prompts, context,
    stitching, listening checks).
  **Done (v0.28.0):** eight pages: index, basics, separation science, accuracy,
  difficulties, improving accuracy, explorer guide, glossary. Tests check that
  every cross-link and every glossary anchor used by the explorer's help
  exists.

### Help format (completed 2026-12-12)

- [x] **Help and completion in help-format v1, with its completion data.** (p2) [feature] (added 2026-12-12) (done 2026-12-12 06:05)
  `harmonic`: the "--help format" and its "Completion data" rule in `~/.claude/CLAUDE.md` (settled with
  the musicman and fzf-tab sessions, 2026-12-11/12; fzf-tab's list and previews read it):
  - `--help`, `SUB --help`, `-h` and `help SUB` the same text: line 1 `NAME [SUB] - summary` (at most
    70 characters, no final period), then Usage, Description, Commands, Arguments, Switches,
    Environment, Files, Examples, See also; colored when it can be (CLICOLOR_FORCE, NO_COLOR),
    width from FZF_PREVIEW_COLUMNS/COLUMNS, under 300 ms (timed in the tests), no side effects.
  - A man page and zsh and bash completions from the same spec as the help; a test fails when one
    is missing or out of date.
  - Every completion item has a description and something to preview: subcommands their line-1
    summary and help, switches their Switches entry, literal values (modes, names, fields) a
    one-line summary and a `harmonic help TOPIC` page (help-format v1: Usage, Description, Examples;
    an unknown topic exits non-zero). Subcommands and switches in separate completion groups.
  - Fields, where there are any: `FIELD:VALUE` filters (`~FIELD:VALUE` excludes), `FIELD=VALUE`,
    `FIELD=+VALUE`, `FIELD=-VALUE` assign.
  - Examples: 2 to 5 whole commands starting with the tool's name, copyable as typed, each with
    its explanation at indent 6; fzf-tab's examples group offers them as completions.
  When it lands, `~/.shell`'s `ftb_help_preview_commands` (zsh/plugin-configs/fzf-tab.zsh) gets
  `harmonic`, so fzf-tab previews their help.
