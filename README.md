# Harmonic

A local music visualizer with offline, sample-aligned analysis. Play an original
recording with spectrum, RMS, peak, and onset graphs alongside optional SAM Audio
target and residual graphs. Optional projectM support adds MilkDrop presets with
graph overlays and playback controls.
See [PLAN.md](PLAN.md) for the longer roadmap.
The running task checklist is [TODO.md](TODO.md).

## Common commands

Run `just` to list available recipes. With the [just command runner](https://just.systems/)
installed, the usual workflow is:

```sh
just build
just analyze  # Creates the default Billie Jean bundle; run once per output directory.
just play
just test
just inspect
just audio-check
just render-check
just catalog-add  # Register the existing Billie Jean bundle once.
just catalog
just todo
just web      # Explorer and wiki on port 8888, open to the LAN (after `just web-install`)
```

Long terminal commands show gradient activity bars and elapsed time. Feature
extraction and preset rendering show measured progress; builds and other commands
with no known total show activity rather than a percentage. Logs remain visible,
and a failed command keeps its original exit code. Colors are automatic in an
interactive terminal; `FORCE_COLOR=1 just build` enables ANSI explicitly, while
`NO_COLOR=1 just build` disables it and takes precedence over `FORCE_COLOR`.
Captured output keeps colored status markers
and concise start/completion/failure lines without animation.

Parameters can select another recording or bundle:

```sh
just analyze '/path/to/another track.flac' data/analysis/another-track
just play data/analysis/another-track
just render-check data/analysis/another-track 30 data/another-preview.ppm
```

The equivalent direct commands and prerequisites follow below.

## The harmonic command

`harmonic` is the one command for the analyzer, catalog, SAM tools, web interface and
player: `harmonic analyze`, `harmonic catalog`, `harmonic sam`, `harmonic web` and
`harmonic player` (the native player, `build/harmonic-player`). The older
`harmonic-analyze`, `harmonic-catalog`, `harmonic-sam` and `harmonic-web` commands still
work as aliases. `harmonic COMMAND --help`, `-h` and `harmonic help COMMAND` print the same
page; `harmonic help TOPIC` explains a value a switch takes (`harmonic help residuals`).
`just install-cli` links `harmonic` into `~/.local/bin` and installs its man page and zsh
and bash completions under `~/.local/share`. The help, man page, completions and the block
below come from `src/harmonic_analysis/cli_spec.py`; `just help-files` regenerates them and
the tests fail when one is out of date.

<!-- harmonic-usage: start (just help-files) -->

```text
harmonic - Offline music analysis, source separation and visual playback

Usage:
  harmonic COMMAND [switches] [ARGUMENTS]

Description:
  Analyze a local recording into a sample-aligned feature bundle, separate it
  with SAM Audio on a GPU host, and play it back with graphs and projectM
  presets.

Commands:
  analyze         Extract a recording's original-mix features into a new bundle
  catalog         Keep local recording identities and their verified bundles
  play            Find a recording in the catalog and play it
  lyrics          Import timed lyrics from LRC files or LRCLIB and correct their
                  timing
  sam             Prepare, validate, stitch and score SAM Audio separation jobs
  stem-fission    Score Stem Fission separations of MUSDB18 jobs and compare
                  with SAM
  web             Build and serve the local web interface
  player          Play a bundle with feature graphs and optional projectM
                  visuals
  presets         Measure projectM presets' GPU cost and list them by budget
  calibrate       Measure the audio/picture offset from a film of the player
                  pattern
  help            Show the help of a command or a topic
  completion      Print the zsh or bash completion script
  manpage         Print the harmonic(1) man page

Switches:
  -h, --help      Show help (also harmonic help COMMAND)
  -v, --version   Print the version

Environment:
  NO_COLOR        Turn colors off
  CLICOLOR_FORCE  Color help even when it is piped (1)

Examples:
  harmonic analyze 'data/tracks/Michael Jackson - Billie Jean.mp3' --output=data/analysis/billie-jean-new
      Analyze a recording
  harmonic play billie jean
      Play a catalog recording with its feature graphs
  harmonic catalog list
      Show the recordings in the local catalog
  harmonic web serve
      Serve the web interface on http://127.0.0.1:8888/

Run harmonic COMMAND --help for details.
```

<!-- harmonic-usage: end -->

## Global Codex checklist command

Install once to make the checklist command available across projects:

```sh
just install-codex-todo
```

The installer adds the `todo` skill under `~/.codex/skills/todo` and the custom
prompt at `~/.codex/prompts/todo.md`, honoring `CODEX_HOME` when set. It preserves
existing customized files. Restart Codex, then invoke `/prompts:todo` or `$todo`
from any project's session. The documented CLI custom-prompt name is
[`/prompts:todo`](https://learn.chatgpt.com/docs/custom-prompts); a bare `/todo`
alias is not registered by this installer.

The command displays the nearest `TODO.md` between the active directory and its
Git root, or the current directory outside Git. It preserves the complete
checklist and adds a completion count. Terminal output uses green completed tasks,
amber pending tasks, and cyan headings; chat uses green/yellow status markers.
It only reads the checklist. `just todo` provides the same terminal view in this
repository without requiring a build or virtual environment.

## Global task viewers

Use the global `todo-status` and `todo-fzf` commands on your PATH. On this
workstation they live in `~/.shell/scripts/`, with both scripts kept together.
These personal tools are no longer shipped in this repository:

```sh
todo-status --pretty          # Incomplete tasks, grouped by section
todo-status --all --pretty    # Include completed tasks
todo-fzf                      # Search/select incomplete tasks
todo-fzf --all                # Search/select both states
todo-status --help
todo-fzf --help
```

Unchecked boxes (`☐`) are dim white, checked boxes (`☑`) are green, and two
spaces separate each checkbox from its priority marker. Pending priorities use
red P1, yellow P2, and dim P3 styling. `NO_COLOR` disables ANSI while preserving
the checkbox icons. The full Markdown checklist remains available through `just todo`.

TODO.md assigns explicit `(p1)`/`(p2)`/`(p3)` priorities and categories to every
task. P1 covers GPU/SAM and real-device playback validation; P2 covers integration
and local improvements; P3 covers later scenes, scaling, and services.
`todo-status --all --check` audits this metadata. Both scripts support
`--version`/`-v`, another file through `-f FILE`, and help without reading a checklist.

The picker keeps incomplete work before completed work in its urgency sort;
Ctrl-S switches to source-file order. **Ctrl-D** checks off the highlighted
task in TODO.md and reloads without closing fzf; it disappears from the default
view and stays checked with `--all`. Already completed tasks stay complete.
Checking requires Python 3. If the file changes externally, completion refuses
the stale selection; press Ctrl-S to refresh first. The prompt is the Nerd Font
list-check icon (`U+F0AE`) followed by one space. Previews and printed selections retain task
line references and completion state. Its optional clipboard helper is tracked
as a portability/verification follow-up in TODO.md. For integrations, `todo-status -l` preserves the original
eight TSV columns and appends `done` (0/1) and the checkbox icon as columns 9/10;
`--all -l` includes completed records.

In this workstation’s tmux session, **Alt-I** opens the picker in a popup from
the current pane’s directory. Press Tab to mark multiple tasks and Enter to paste
the selection into the Codex prompt. Review or edit it, then press Enter again
to submit. Escape cancels. The binding is in `~/.config/tmux/tmux.conf` and uses
`todo-fzf --paste PANE` with bracketed paste; it sends no submission key.

Nine optional integration checks discover these commands on PATH and exercise the
installed global tools. They are skipped when either command is unavailable;
the remaining application checks run normally. Viewer versions are independent
of the Harmonic application version.

## Build

The initial target is Linux with a C++20 compiler, CMake 3.24+, Ninja, pkg-config,
OpenGL development files, FFmpeg development libraries (`libavformat`, `libavcodec`,
`libavutil`, `libswresample`), JsonCpp, FreeType and fontconfig development files,
at least one installed sans-serif font, FFmpeg/ffprobe, and uv.

```sh
uv sync --cache-dir .cache/uv
cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=RelWithDebInfo \
  -DPython3_EXECUTABLE="$PWD/.venv/bin/python"
cmake --build build --parallel 4
```

CMake uses an installed SDL3 3.2+ when available. Otherwise it downloads the pinned
SDL 3.4.18 release into `build/_deps`; it does not install system packages. The first
configure therefore needs network access. When the Wayland development files are
installed but libdecor's are not, SDL is built without Wayland client-side window
decorations (CMake prints a notice); install `libdecor-0-dev` and reconfigure to get
them back. After an OS upgrade that replaces FFmpeg or Python, remove `build/` and
run `uv sync --cache-dir .cache/uv` before building: the old cache and venv point at
libraries that no longer exist. If Arrow C++ is not installed, CMake uses
the C++ headers and library included in the project's PyArrow wheel. Keep `.venv`
in place while using that development build. Dependency versions are recorded in
`uv.lock`.

## Analyze and play a recording

```sh
.venv/bin/harmonic-analyze 'data/tracks/Michael Jackson - Billie Jean.mp3' \
  --output data/analysis/billie-jean
./build/harmonic-player data/analysis/billie-jean
```

The output directory must be new: completed bundles are immutable. To reanalyze,
choose another output directory. Analysis and playback stay local. The audio,
analysis bundles, virtual environment, and build outputs are ignored by Git.

Controls:

| Action | Control |
| --- | --- |
| Play/pause | Space or the Play/Pause button |
| Seek | Click the track envelope; Left/Right for 5 seconds; Shift+Left/Right for 30 seconds |
| Restart | Home or Restart |
| Switch absolute/track-normalized display | N or the scale button |
| Cycle graphs, scene controls, and (with a preset) combined and preset views | V |
| Next backdrop palette | P |
| Adjust visual synchronization | Comma/period: -/+10 ms; Backspace: reset to 0 |
| Save the offset for this output device | S |
| Show/hide lyrics | L |
| Move lyrics earlier/later by 100 ms | `[` / `]` |
| Save the lyric offset for this recording | Shift+L |
| Next/previous recording in a list | Page Down / Page Up |
| Quit | Escape or close the window |

Positive synchronization offset reads features and preset PCM ahead of the displayed audio time.
An amber envelope marker shows the adjusted feature position. Playback starts
automatically; it pauses at the end and Play restarts it.

Output paths differ in latency, and SDL reports only its own buffer, so the
offset is calibrated per output device. Tune it by ear with comma and period,
then press **S** to save it. Saved offsets are stored in
`$XDG_CONFIG_HOME/harmonic/calibration.json` (default `~/.config`), keyed by
`<SDL audio driver>/<device name>`, such as
`pulseaudio/Xonar SoundCard Analog Stereo`. The player applies the saved offset
for the active device at startup. An explicit `--offset-ms` overrides it, and
`--offset-ms N --save-offset` saves one without playing. Offsets are limited
to +/-2000 ms.

The readout after the offset shows where it came from:

- `DEVICE`: the saved value.
- `ARG`: the `--offset-ms` value.
- `UNSAVED`: changed since loading.

To measure the offset instead of tuning it by ear, film the loopback pattern:

```sh
./build/harmonic-player --calibrate --fullscreen   # Escape quits
.venv/bin/harmonic calibrate ~/Videos/calibration.mp4
.venv/bin/harmonic player --calibrate --offset-ms -42 --save-offset
```

`--calibrate` needs no bundle. The window turns white for 200 ms, and the speakers
click (4 ms at 2 kHz) on the same timeline sample, every 8/7 s, through the same
audio clock and swap path as playback. It applies no saved offset unless
`--offset-ms` is given, so a first film measures the raw output. Film it for 30 s
or more with a phone or camera that records sound, the window filling most of the
view. `harmonic calibrate` times each flash where the picture turns half white and
each click where it reaches half its loudness, and prints the median lag, its
spread, and the offset to save. That offset is the applied one minus the lag. To
check a saved offset, film `--calibrate --offset-ms N` again and pass
`--applied-ms N`: the lag should be near zero. A phone's own sound/picture
alignment (typically within 10-20 ms) is part of every measurement, so compare
two films before trusting a value.

A calibration file that cannot be parsed is reported, ignored, and never
overwritten. Check modes (`--render-check`, `--compositor-check`, `--inspect`)
never apply saved offsets.

Additional options:

```sh
./build/harmonic-player data/analysis/billie-jean --start 30 --offset-ms 20
./build/harmonic-player data/analysis/billie-jean --audio '/new/path/to/the/same.mp3'
./build/harmonic-player --help
```

Both programs support `--help`/`-h` and `--version`/`-v` without an input file:

```sh
.venv/bin/harmonic-analyze -h
.venv/bin/harmonic-analyze -v
./build/harmonic-player -h
./build/harmonic-player -v
```

## Local recording catalog

Register the existing analysis once, then import recordings as needed:

```sh
just catalog-add
just import '/path/to/another track.flac'
just catalog
```

`just catalog-add` defaults to the existing Billie Jean recording/bundle.
`just import` reuses registered analysis for identical source bytes; otherwise it
creates a new immutable bundle under `data/library/bundles/`. The SQLite catalog
defaults to `data/library/catalog.sqlite3`; its references and all media stay local
and are ignored by Git. Audio files remain in their original locations.

Direct commands offer another database, existing-bundle registration, and JSON:

```sh
.venv/bin/harmonic-catalog --database data/library/catalog.sqlite3 \
  import 'data/tracks/Michael Jackson - Billie Jean.mp3' --bundle data/analysis/billie-jean
.venv/bin/harmonic-catalog import '/new/location/the-same-recording.mp3'
.venv/bin/harmonic-catalog list --json
.venv/bin/harmonic-catalog -h
.venv/bin/harmonic-catalog -v
```

Play a catalog recording by name:

```sh
.venv/bin/harmonic play billie jean
.venv/bin/harmonic play billie -- --preset FILE --start 30
.venv/bin/harmonic play billie -n
.venv/bin/harmonic play --all
```

`harmonic play` matches every word, case ignored, against the artist, title and
album tags and the file names of the catalog's recordings. One match plays.
Several open fzf on a terminal, where Tab marks several to play in turn;
elsewhere they are listed and the command exits 2, unless `--all` plays them all.
It plays the newest registered bundle that still exists with the first known
audio path that still exists, and the player checks that the audio matches the
bundle before playing. Words after `--` go to the player; `-n` prints the
player command instead of running it. Only the catalog is read, so matching is
instant; SAM bundles are not in the catalog yet and are played with
`harmonic player` directly.

The player itself takes several bundles, each followed by its own `--audio`
when it was relocated (`harmonic-player A --audio a.mp3 B C`), and plays them
in turn. While one plays, the next is loaded and verified in the background;
at its end the next one starts, and Page Down / Page Up move through the list
(the header shows `TRACK 2 / 5`). A bundle that fails to load is skipped with
a warning; the list fails only when none loads. Device and feature offsets
carry over; each recording brings its own lyrics. Check modes, `--lyrics`,
`--frame-report` and `--save-offset` take one bundle.

The CLI is also available as `.venv/bin/python -m harmonic_analysis.catalog`.
Place `--database` before the subcommand. JSON results go to stdout and progress
goes to stderr. Imports print a ready-to-run player command with `--audio`, so a
relocated identical file works without editing the bundle's original path.

Identity uses source-file SHA-256. Identical copies share one recording and retain
separate location references. Tag edits, alternate encodings, remasters, and
different files get separate identities, even when canonical PCM hashes match.
This conservative first version does not infer song identity from names or merge
timelines using fingerprints. Replacing a file at a known path updates that path's
reference and preserves the previous recording/bundle history.

Every reuse verifies the saved manifest checksum, source bytes, feature checksum,
supported analysis configuration, Arrow types/values, and sample timeline.
Registering an external bundle also decodes the recording and checks its PCM hash;
unchanged, previously verified inputs skip decoding and feature extraction.
The player still checks the current decoder's PCM result before playback. A corrupt
or missing cached bundle produces an error; imports never overwrite completed
analysis. Register another valid bundle with `--bundle` to replace a broken cache
reference. A completed managed bundle left by an interruption before database
registration is validated and recovered on retry.

Catalog schema version 1 stores identities, local file references, and bundle
provenance; dense features remain in Arrow files. The mix cache key is the fixed
`harmonic.mix.v1` pipeline with its validated configuration, separate from the app's
SemVer version. Future configurable/model stages need parameter/revision keys.
Listing shows saved references and current path presence; it does not hash files
or validate bundles. Bulk queues, stage retries, pruning, and a hosted catalog
remain future work.

## Web interface: explorer and wiki

A local React app (`web/`, built with Vite) shows the separation evidence on this computer and
a wiki about the project and the science of stem separation (Markdown in `docs/wiki/`, also
readable on GitHub).

```sh
just web-install    # once: npm ci in web/ (Node.js 24+ and npm)
just web            # build the app and the data, then serve port 8888 on the LAN
just web host=127.0.0.1   # this computer only
just web token=auto # on the LAN, only through the printed URLs
just web-test       # vitest only; `just test` also runs it when web/node_modules exists
```

`just release` and CI set `HARMONIC_REQUIRE_INTEGRATION=1`, so there the web suite is required:
run `just web-install` first or the release stops.

`harmonic-web build` reads the runs listed in `web/sources.json` (MUSDB18 runs and full-song
versions; missing runs are skipped). It writes `build/web/data/explorer.json`, an index of
the WAVs it may serve, and a cache of 16-bit input audio. Nothing under `data/` changes.
`harmonic-web serve` answers only on 127.0.0.1 by default; `just web` passes `--host 0.0.0.0`
so other computers on the LAN can open it, and prints the LAN URL. It serves the app, the data
and the indexed WAVs, with byte ranges so playback can seek, read-only and by default without
authentication. `--token=auto` (or `--token=TOKEN`, 8 or more URL-safe characters) requires
an access token: the printed URLs carry it as `?token=`, opening one sets an HttpOnly cookie
for that port and redirects to the same page without it, and any request without the token
gets 401. The server speaks plain HTTP, so a token keeps out other people on a trusted
network, not someone who can watch its traffic. On an untrusted network use
`just web host=127.0.0.1` and forward the port (`ssh -L 8888:127.0.0.1:8888 HOST`).

The explorer has four views:

- **Overview:** computed warnings and hints; prompt and context ranking; full-song versions
  ranked by overlap disagreement; and decisions per separation case.
- **Timeline:** presence, clip mean, threshold, target, residual and input levels, target gain,
  and decision, reference and gate strips on one time axis. Drag to select a segment, play its
  input, target or residual, and pin it.
- **Compare:** pinned segments, and context windows over the same audio.
- **Wiki:** the pages in `docs/wiki/`.

Thresholds and the clip-mean window can be tuned live; every table follows them.

## Verify

```sh
.venv/bin/python -m unittest discover -s tests -v
./build/harmonic-player data/analysis/billie-jean --inspect
SDL_AUDIODRIVER=dummy ./build/harmonic-player data/analysis/billie-jean --audio-check
./build/harmonic-player data/analysis/billie-jean \
  --start 30 --render-check data/analysis/billie-jean/preview.ppm
```

The inspect mode opens no audio/video device. It checks the recording and feature
checksums, Arrow schema/timebase, and native decoded PCM against the analyzer.
The dummy-audio check exercises advancement, pause, seek, resume, and reaching the
final sample without sound.
The render check uses SDL's offscreen video driver and writes a PPM screenshot;
it requires a working offscreen OpenGL/EGL implementation. These checks do not
replace listening for physical output latency on the actual audio device.

The tests use synthetic tones, silence, impulses, anti-phase stereo, resampled
audio, and invalid bundles. When `build/harmonic-player` exists, the native
integration checks run too; otherwise they are reported as skipped.

## Optional projectM playback and checks

To install the projectM revision used on Minerva without changing system files:

```sh
git clone --no-checkout https://github.com/projectM-visualizer/projectm.git .cache/projectm-src
git -C .cache/projectm-src checkout 9e26f5b5bf89b015f197a16a61bcb21f4946d985
git -C .cache/projectm-src submodule update --init --recursive
cmake -S .cache/projectm-src -B .cache/projectm-build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$PWD/.cache/projectm-install" \
  -DBUILD_TESTING=OFF -DENABLE_PLAYLIST=OFF
cmake --build .cache/projectm-build --parallel 4
cmake --install .cache/projectm-build
cmake -S . -B build -DprojectM4_DIR="$PWD/.cache/projectm-install/lib/cmake/projectM4"
just build
```

Run the clone once; reuse the existing checkout for later builds. The source,
library, and build outputs remain ignored by Git. CMake also finds
`.cache/projectm-install` by itself, so a recreated build directory keeps
projectM without `-DprojectM4_DIR`.

When an installed libprojectM 4 CMake package is available, the build also creates
`harmonic-projectm-check`. Playback integration additionally requires the library's
explicit frame-time and user-framebuffer APIs; CMake probes the actual linked
symbols. `harmonic-player --help` reports whether preset playback is enabled.
Builds without those APIs retain the original graph player. Configure with both
`-DHARMONIC_PROJECTM=OFF -DHARMONIC_PROJECTM_CHECK=OFF` to build without projectM;
either option can also disable its respective feature separately.

Load a local preset for playback:

```sh
just play-preset '/path/to/preset.milk'
just play-preset '/path/to/preset.milk' data/analysis/billie-jean preset
./build/harmonic-player data/analysis/billie-jean --preset '/path/to/preset.milk' \
  --textures '/path/to/textures' --start 30 --view combined
```

The default preset view combines the background with translucent graph panels.
Press **V** to cycle combined → preset → graphs → combined. Preset view keeps the
transport, time, activity readouts, and clickable track envelope. Its animation
and PCM input follow the same corrected sample timeline as the graphs. The
preset image is cached separately from the UI, so pausing freezes feedback while
controls remain responsive. Seeking, changing the timing offset, resizing, and
returning from graph view reset preset feedback. Startup and explicit seek/reset
preparation hold the audio clock until the first preset frame is ready. Resetting
starts a fresh preset history; it does not reconstruct all preceding effects.

Verify the compositor or save a warmed-up playback preview without audio output:

```sh
just compositor-check '/path/to/preset.milk'
./build/harmonic-player data/analysis/billie-jean --preset '/path/to/preset.milk' \
  --compositor-check data/my-compositor-check --start 30
./build/harmonic-player data/analysis/billie-jean --preset '/path/to/preset.milk' \
  --render-check data/combined.ppm --render-frames 120 --start 30
```

The compositor check requires a new output directory. It verifies graph GL-state
restoration, exact paused-frame stability, sample-clock advancement, forward and
backward seek resets, EOF, and resize behavior. It saves combined/preset/graph
PPMs and a JSON report with source, preset, and preview hashes. This mode uses a
controlled timeline and opens no audio device. The test suite also exercises the
real playback path with SDL's dummy audio driver. The owner has confirmed
Billie Jean listening checks on the actual output and desktop controls, including
end-of-track behavior. Target-GPU frame times are measured with
`just perf-desktop` (see below); physical output latency is still estimated
from reported queues, not measured.
`--render-frames` renders at a 60 Hz timeline from `--start`; the screenshot shows
the last frame. Its default remains a single frame.

The independent preset checker remains available:

```sh
just projectm-check '/path/to/preset.milk'
# Or choose a bundle, new output directory, and frame count:
just projectm-check '/path/to/preset.milk' data/analysis/billie-jean data/my-preset-check 180
./build/harmonic-projectm-check data/analysis/billie-jean \
  --preset '/path/to/preset.milk' --output data/another-preset-check \
  --start 30 --frames 180 --textures '/path/to/textures'
```

Each run requires a new output directory and writes `preview.ppm` and `report.json`.
The checker validates the bundle and decoded PCM, feeds interleaved original-mix
audio in chunks within the library's capacity, and renders 1920×1080 offscreen
without audio output. It supports `--help`/`-h` and `--version`/`-v`. External
presets and textures remain local; they are not bundled with Harmonic.

The report records the library version/revision, OpenGL renderer, preset/audio
hashes, fed PCM frame count, and mean/p50/p95/p99/max completed-render times after
warmup. Timings include PCM submission, rendering, and `glFinish`; they exclude
display presentation and pacing. When supported, explicit projectM frame times
use a 60 Hz timeline independently of render speed. Older libraries use wall-clock
timing with pacing; the report identifies the mode actually used.

The checker rejects missing preset headers, explicit library
load failures, OpenGL errors, and empty/uniform final frames. libprojectM can
recover internally from shader failures without exposing them through its C API;
the report marks shader-fallback detection as unavailable. Visually review output
before claiming preset fidelity. See [PLAN.md](PLAN.md) for
the recorded results and software-rendering performance limits.

### Preset GPU budget

`harmonic presets budget` measures what each preset costs on this computer's GPU,
headless, so it needs no window or display (it works over ssh):

```sh
.venv/bin/harmonic presets budget --sample=500   # a fixed random sample first
.venv/bin/harmonic presets budget                # all of ~/.projectM/presets; Ctrl-C pauses
.venv/bin/harmonic presets list --tier=fits
```

`harmonic-projectm-check --batch` renders each preset in a fresh engine at 1920x1080:
30 warm-up frames, then 90 measured frames of Billie Jean from 60 s, timing the GPU
with timer queries and the CPU render call. A preset's cost is the larger of its
GPU and CPU p95, because the player overlaps the two. The tiers:

- `fits`: 8 ms or less, which leaves half of a 60 Hz frame for the graphs, the
  backdrop and the compositor.
- `heavy`: up to 14 ms, usable in the preset-only view.
- `over`: slower than that, and excluded.
- `failed`: did not load or render, or crashed or hung the checker. A preset whose last
  measured frame is dark is listed as `blank` but tiered by its cost: of 11 such presets
  in the sample, 5 drew normally by 10 s.

A preset whose median passes 28 ms stops after 50 frames. Each result is appended
to `~/.cache/harmonic/preset-gpu.jsonl` as it is measured. Results are keyed by the
preset's SHA-256, the GPU, the size and the projectM revision, so stopping a run
(Ctrl-C or a kill) loses at most one preset, and running it again resumes. A
crash or hang is recorded and the checker restarts. The GPU is busy while it runs,
so the desktop may stutter. `harmonic player` and `harmonic play` warn when
`--preset` is heavy, over or failed.

## Desktop frame times and output latency

Measure the player on a real display. This plays audio and takes over the
screen for about 10 minutes:

```sh
just perf-desktop                       # :0, 60 s per scenario
just perf-desktop data/analysis/billie-jean :0 30
.venv/bin/python -m harmonic_analysis.frame_perf run data/analysis/billie-jean \
  --display :0 --preset '/path/to/a.milk' --preset '/path/to/b.milk'
.venv/bin/python -m harmonic_analysis.frame_perf summarize data/perf/RUN/1080p-window-graphs.json
```

The runner plays graphs-only and each preset (by default three presets of
increasing shader cost under `~/.projectM/presets`), first in a 1920x1080
window, then fullscreen at the desktop resolution. Each scenario starts at 30 s
and seeks every 10 s. Under i3, the runner floats only the player's own window
(found by PID) at exactly 1920x1080. A scenario fails if the report's pixel
size differs from the requested size.

The player's `--frame-report FILE` (with `--exit-after`, optionally
`--seek-every`, `--size WxH`, `--fullscreen`) records, for every presented frame:

- CPU time from frame start to the swap call, and time spent in the swap call.
- GPU time from `GL_TIMESTAMP` query pairs.
- The audio clock and the SDL queue depth.

For each seek it records the call time, the time until the audio clock moves
5 ms past the target, and the time until the next presented frame.
The summary excludes the first second and 0.25 s after each settled seek from
steady statistics. It counts intervals over 1.5 refresh periods as missed
vsyncs and intervals over 2.5 periods as stalls.

The runner samples the ALSA hardware queue (`/proc/asound/.../status`) while
each scenario plays. It records the compositor, GPU clients and load, the
PipeWire quantum, and `xrandr`, and writes reports, logs, exit statuses, and
`summary.json` under `data/perf/`. Frame reports also record the applied offset,
its source, and the output device.

The latency fields report only the queues the system exposes. The player's
clock subtracts SDL's device buffer; the ALSA queue behind the sound server is
not compensated. The `alsa-refr` column subtracts one refresh from the ALSA
queue. Both terms are minimums: the sound server and DAC add to the audio side,
and a compositor adds frames to the picture. The column therefore bounds
neither the size nor the sign of the real audio/picture offset. Use a saved
device offset for that.

Results on 2026-11-26 (GTX 960, driver 580.178.04, i3 with picom, one
2560x1440 monitor at 59.95 Hz, with Chrome, glava, and four mpv clients also on
the GPU):

| Scenario | 1920x1080 window | 2560x1440 fullscreen |
| --- | --- | --- |
| Graphs only | 59.7 fps, GPU p99 6.0 ms | 59.5 fps, GPU p99 5.9 ms |
| Preset, no shaders | 59.3 fps, GPU p99 8.1 ms | 59.1 fps, GPU p99 9.1 ms |
| Preset, median shaders | 59.4 fps, GPU p99 7.9 ms | 59.1 fps, GPU p99 11.0 ms |
| Preset, heaviest shaders | 14.9 fps, GPU p99 59.5 ms | 9.9 fps, GPU p99 94.0 ms |

- Steady playback missed 10-28 vsyncs and had 1-4 stalls (47-121 ms) per
  minute. In those stalls the swap call blocks while CPU and GPU time stay
  small, which points at presentation and desktop load rather than drawing.
- Graphs-only seeks settle in about 33 ms. With a preset, each seek shows no
  new frame for about 100 ms while the preset resets, and settles in
  117-133 ms.
- The ALSA queue held a median 28-29 ms against a compensated 16 ms SDL
  buffer. The picture took at least one 16.7 ms refresh, and picom adds about
  one more frame in windowed mode. The real offset is therefore unknown in
  both size and sign. (v0.19.0 called this a lower bound of 12 ms; that was
  wrong.)

## SAM source features and graphs

Add the validated target/residual WAVs to a new feature bundle using the local
analyzer environment. This command installs no models and uses no GPU:

```sh
just sam-features data/analysis/billie-jean \
  data/sam-jobs/billie-jean-v0.7.0 \
  data/aws-gpu/2026-11-19/output/results/billie-jean-v0.7.0 \
  data/analysis/billie-jean-sam-v0.11.0
just play data/analysis/billie-jean-sam-v0.11.0
```

Playback uses the original stereo recording. The mix spectrum stays on the left;
source cards show RMS history over the last two seconds, spectrum, RMS level,
and onset activity. Press **R** to switch targets/residuals, or start with
`--sources residuals`. The **N** display toggle uses a shared mix reference for
all streams; it does not normalize source files or independently inflate quiet
sources. An underline on the track envelope marks source-feature coverage.
Outside that interval cards say **NO DATA**, rather than showing silence or
extrapolating the last frame. Seeking, pausing, offsets, and projectM composition
use the original sample clock.

For the reviewed experiment, source features cover only 30–40 seconds. To start
inside that interval:

```sh
./build/harmonic-player data/analysis/billie-jean-sam-v0.11.0 --start 30
./build/harmonic-player data/analysis/billie-jean-sam-v0.11.0 --inspect --start 35
```

The equivalent CLI is `harmonic-sam features MIX_BUNDLE JOB RESULT --output NEW`.
Pass a job or plan directory, or its JSON file under any filename. Keep the JSON
beside its relative inputs. Use `--audio PATH` for a recording at a new location. The adapter
validates the original job/result, source identity, and every WAV, preserves the
mix artifact, and writes a new immutable bundle. It preserves mono gain and
sample positions without applying an estimated latency or reconstruction-gain
correction. Copied provenance and derived features remain usable after the
separated WAVs/job are moved or removed. The experiment's WAVs remain available
for listening; the adapter never deletes inputs.

Schema-2 bundles are opened directly in the player. The mix catalog explicitly
rejects them until SAM-specific cache registration is implemented. Full-song
processing is available below; instrument-level perceptual latency remains open.

## Full-song SAM processing

Prepare the complete recording as overlapping canonical PCM chunks locally:

```sh
just sam-prepare-song 'data/tracks/Michael Jackson - Billie Jean.mp3' \
  data/sam-jobs/billie-jean-song 20 2
```

The default is 20-second chunks with 2-second overlaps and the prompts
`singing voice`, `drums playing` and `bass guitar playing` (vocal policy chosen
by owner listening on 2026-12-03; see the
[worker guide](workers/sam_audio/README.md#vocal-prompt-and-context-policy-2026-12-03)). Durations become integer
48 kHz sample counts; chunks are capped at 30 seconds and overlap must be
positive and less than half a chunk. The final chunk ends exactly at the last
source sample. `harmonic-sam inspect-song PLAN` and worker preflight validate
each child, compare overlap bytes, and hash the full canonical PCM incrementally.
They hold a chunk and its overlap tail in memory for PCM validation.
The auxiliary text-model revision is pinned in the plan.

Copy the plan directory and matching published Harmonic source to a GPU host.
Install/authenticate the isolated worker with `just sam-sync`, `just sam-auth`,
and `just sam-doctor` before running there:

```sh
just sam-run-song data/sam-jobs/billie-jean-song-v0.12.0 data/sam-results/song-chunks
```

One model session serves all chunks. Each completed chunk is published atomically.
Rerunning the same command validates and reuses matching completed chunks;
changing the plan, worker, dependency lock, imported worker modules, auxiliary
text revision, or recorded runtime identity blocks reuse. The runtime identity
covers Python, platform, installed package versions, CUDA, GPU properties, and
the NVIDIA driver when available. Each new chunk records the run binding hash.
Retain the exact source release and environment for restarts. Older completed
reports and feature bundles remain readable.
A corrupt existing chunk causes an error. Inputs and completed results are never
silently overwritten. Finished prompts in an unfinished chunk are also kept as
temporary, run-bound checkpoints; resume validates them and reruns only prompts
without a valid checkpoint. Synthetic interruption/OOM recovery is tested, but
real GPU OOM recovery has not been exercised. The worker locks the resolved
output path before preflight and exits immediately if another worker holds it.
Leave the hidden `.<output-name>.lock` file beside the output directory. The
operating system releases the lock when the worker exits or is killed.
On resume, a matching run clears abandoned chunk/prompt scratch directories and
an unfinished completion file before inference. Published chunks and unrelated
files stay in place.

The worker prints the elapsed time through completion publication and lock
release. Each invocation in `completed.json` records `timing_seconds` for
preflight, plan validation, reuse checks, model setup, pending chunks, and
final validation. `elapsed_seconds_through_validation` sums those stages.
The older `elapsed_seconds_this_invocation` field starts after the reuse scan.

Retrieve results, then validate, blend, and extract features locally:

```sh
just sam-stitch data/sam-jobs/billie-jean-song-v0.12.0 \
  data/sam-results/song-chunks data/sam-results/billie-jean-song-v0.12.0
just sam-validate-song data/sam-jobs/billie-jean-song-v0.12.0 \
  data/sam-results/billie-jean-song-v0.12.0
just sam-features data/analysis/billie-jean data/sam-jobs/billie-jean-song-v0.12.0 \
  data/sam-results/billie-jean-song-v0.12.0 data/analysis/billie-jean-song-v0.12.0
just play data/analysis/billie-jean-song-v0.12.0
```

Stitching uses complementary half-cosine fades on overlapping samples. The
weights sum to one; matching audio keeps its level, and no time shift, gain
matching, normalization, or clipping is applied. Independent estimates can
still disagree or cancel within an overlap. The report measures neighboring
waveforms' RMS ratio, uncentered normalized dot product (`zero_lag_correlation`),
difference RMS, cross-correlation peak lag, and hard-splice versus blended
midpoint steps. The lag search is limited to ±40 ms (less for short overlaps);
a peak at that limit does not establish an instrument's actual delay.
These diagnostics do not establish perceptual continuity; listen across seams.

Stitching now finishes float64 overlap-add one chunk at a time, retaining only
the pending overlap tail before casting finalized samples to float32. Weight
validation no longer allocates a full-song denominator. The stitcher reads mono
source PCM directly from the validated stereo jobs, writes WAV payloads without
whole-file byte copies, and measures levels/reconstruction error in 65,536-sample
blocks. Source hashing still uses the original canonical stereo PCM.

On Minerva, one fresh-process restitch of the 295.892-second benchmark, including
final result validation, reduced peak RSS from 1,087.5 to 280.4 MiB (74%). All six
WAV SHA-256 hashes match the recovered originals, and all 216 overlap diagnostics
are identical. Reports and outputs are retained in `data/stitch-memory-20261120/`.
This reduces scratch memory; the mono source and float32 output arrays still grow
with recording length. Feature extraction and playback also retain whole tracks.

The first real full-song run processed all 37 chunks of the 295.892-second
recording with 165.206 seconds of separation across the three prompts. The
initial worker invocation measured 386.690 seconds including download/model
loading (excluding preflight); peak reserved GPU memory was 19.074 GiB and peak
host RSS 29.878 GiB. A second invocation reused all 37 chunks with zero new
inference. The v0.12.0 benchmark recorded the older timer, starting after
readiness, initial plan validation, and the reuse scan. Full-song WAVs,
feature validation, and native compositor checks passed.

**Full-song audio quality is still under review.** Some neighboring vocal
estimates disagree strongly: at 80–82 seconds one estimate has RMS 0.102 while
the other is 0.000106; at 88–90 seconds the levels differ by about 26.6 times.
These measurements identify overlaps to audition, not a ground-truth quality
score. Compare left/right/blended/original-mono clips in
`data/source-check-v0.12.0/seam-review/`; the retained measurements are in
`data/aws-gpu/song-v0.12.0/measurements.json`. The 10s/2s policy was the experimental
baseline at the time; the default is now `singing voice` at 20s/2s.

The raw 80–90 second estimate has the lowest vocal-to-mix RMS ratio of all 37
chunks. The stitched target at 82–88 seconds matches that raw estimate sample
for sample, outside both fades. Compare the aligned 72–98 second mix, vocal
target, and residual clips in `data/source-check-v0.12.0/vocal-review/`.
On 2026-11-20, the owner confirmed that vocals drop out of the reviewed target
and remain in the residual. Together with the sample-exact raw/stitch checks,
this establishes an audible separation failure in the baseline. In the
follow-up comparison, the 20-second window partially recovered the vocal, with
bass still audible in its target and singing still present in the residual.
The original prompt won the owner's comparison of three vocal descriptions.
A sample-aligned listening packet compares the 20s/2s seam candidate against
the baseline and includes a voice-and-piano recording. The candidate also
completed a full-song vocal pass with focused and full-track comparison
playlists. Two shifted windows cover the remaining dropout, and a solo
guitar control checks false extraction with the same vocal prompt. See the
[worker guide](workers/sam_audio/README.md#full-song-vocal-comparison-2026-11-25)
for playback commands and measured evidence.

The benchmark artifacts were recovered from Charon to Minerva on 2026-11-20:
all 422 selected files matched their source SHA-256 hashes, and the raw chunks,
merged results, comparison jobs, and native feature bundle were revalidated.
The recovery reports and diagnostic plot are in `data/recovery-minerva-20261120/`.
A listening packet is present on both computers. Run this on the computer whose
audio output you use (Charon when working through SSH from that laptop):

```sh
mpv --no-config --replaygain=no --volume=100 \
  --playlist=data/recovery-minerva-20261120/listening/review-order.m3u
```

It plays the original-level mono mix, vocal target, and vocal residual over
72–98 seconds, then over the unblended 82–88 second center. All six WAVs are
48 kHz float32 with a checksum/sample-coordinate manifest. No normalization,
gain correction, or new model inference was applied. Listen for a vocal phrase
disappearing from the target and remaining in the residual, and for audible
changes through the 80–82 and 88–90 second fades. The dropout is owner-confirmed;
other seam observations and full-song listening approval remain pending.

The stitched report retains the original checksum-protected chunk reports,
coordinates, model/worker/auxiliary revisions, and fade policy. Full-song output
uses `harmonic.sam-audio-song-result.v1` and requires a v0.12.0+ reader; excerpt
outputs remain supported. Source features are extracted **after** audio stitching,
so internal chunk seams do not become new zero-padded analysis-window edges.
Playback remains the original stereo mix; its final source readouts hold at the
last source sample. Job inputs and benchmark WAVs are retained for review.

## Stem Fission comparison

[Stem Fission](https://huggingface.co/facebook/stem-fission) (Meta, MIT code and
weights) separates a song into vocals, drums, bass and other with no prompts. Its
worker, `workers/stem_fission/`, has its own pinned environment and reads the
same prepared job directories as the SAM worker, so both engines are scored on
identical inputs. On this desktop's GTX 960 (4 GB, of which the desktop keeps
about 0.9 GB) v1-Small does not fit in one pass; the worker runs the encoder
over every 8-second chunk first, then frees it for the separator (peaks of 0.9
and 2.1 GB). A 20-second job takes about 95 s; fp16 output matches a CPU fp32
run within 58–66 dB SNR.

```sh
just stem-fission-sync       # pinned CUDA 12.6 PyTorch, about 3 GB
just stem-fission-weights    # v1-Small, 1.8 GB, into data/models/stem-fission
just stem-fission-doctor     # versions, weights and the CUDA device
just stem-fission-run        # the MUSDB wide run; rerun to resume, Ctrl-C pauses
just stem-fission-score data/aws-gpu/musdb-wide-run/prepared \
  data/stem-fission/musdb-wide-run/results data/stem-fission/musdb-wide-run/scores
harmonic stem-fission compare-musdb data/stem-fission/musdb-wide-run/sam-scores \
  data/stem-fission/musdb-wide-run/scores
```

Each result holds a 48 kHz mono float32 WAV per stem and a
`harmonic.stem-fission-result.v1` report with the job checksum, the model's
code revision and weight hashes, the settings and the run time. Scoring reuses
the SAM benchmark's references, centering, lag alignment, absent limit and
windows, and both scorers now also report a lag-aligned SDR for present
targets, which counts leakage from other stems as well as loss.

## Scene controls and palettes

The scene controller turns a bundle into six smoothed 0..1 controls, computed
once when a recording loads, so visuals read stable values instead of raw
features:

| Control | From a SAM bundle | From a mix-only bundle |
| --- | --- | --- |
| `energy` | mix level against the track's own range, smoothed over about 2 s | the same |
| `pulse` | onsets of the presence-gated drum target: instant rise, 150 ms decay | mix onsets |
| `bass` | the bass target's raw level (never presence; bass is `low_confidence`) | mix bands up to 150 Hz |
| `voice` | level of the presence-gated vocal target; 0 while the gate is closed | unknown, held at 0 |
| `brightness` | where the mix's spectral power sits | the same |
| `intensity` | the mix level averaged over 8 s, centered: section-scale build | the same |

Each recording is normalized to its own range. Because the whole song is
known in advance, smoothing reads slightly ahead (0.05-0.25 s; `pulse` not at
all), so a control starts moving with the sound rather than after it. The
`controls` view (V while playing, or `--view controls`) shows each control's
value and its curve from 6 s before to 4 s after now; `--inspect` prints the
controls at `--start` with the chosen palette.

The first consumer is a restrained backdrop behind the graphs and the controls
view: a vertical wash in the recording's palette, brighter with intensity and
energy, with a low glow that follows the bass and a brief lift on drum hits.
There are five hand-made palettes, `ember`, `tide`, `dusk`, `moss` and
`slate`. Until a mood tagger exists, each recording gets one from its overall
tonal brightness and loudness; `--palette NAME` or P (which keeps its choice
for the rest of a list) overrides it. Scenes in phase 4 will read the same
controls.

## Lyrics from LRC files and LRCLIB

Line-timed lyrics come from local LRC files or from LRCLIB. They are kept outside the
immutable bundles, one `harmonic.lyrics.v1` JSON file per recording, named by
its source-file SHA-256 under `$XDG_DATA_HOME/harmonic/lyrics/` (default
`~/.local/share/harmonic/lyrics/`; `HARMONIC_LYRICS_DIR` overrides it). Every
bundle of that recording, mix or SAM, finds the same file.

```sh
.venv/bin/harmonic lyrics import data/analysis/billie-jean 'data/tracks/Michael Jackson - Billie Jean.lrc'
.venv/bin/harmonic lyrics show data/analysis/billie-jean
.venv/bin/harmonic lyrics offset data/analysis/billie-jean 250
```

`harmonic lyrics fetch RECORDING` asks [LRCLIB](https://lrclib.net) for synced
lyrics and imports them the same way. It is the only command that uses the
network, and only when run. It looks the recording up by artist, title, album
(when known) and duration; LRCLIB matches the duration within 2 s. The names
come from the recording's tags, else an `Artist - Title` file name;
`--artist`, `--title` and `--album` replace them, and `-n` prints the request
without sending it. A request carries only those names, the duration and the
client name `harmonic/VERSION`. LRCLIB states no license for its lyrics, so
keep fetched lyrics for personal use.

```sh
.venv/bin/harmonic lyrics fetch data/analysis/billie-jean -n   # the request only
.venv/bin/harmonic lyrics fetch data/analysis/billie-jean
```

`harmonic catalog import` also imports a `Track.lrc` found next to
`Track.mp3`, unless the recording already has lyrics. A problem with that
file is reported and never fails the catalog import.

The import reads `[mm:ss.xx]` line timing:

- Several timestamps on one line repeat it (choruses).
- A timestamp with no text ends the line before it.
- The `[offset:]` tag is applied the LRC way: `+N` shows the lyrics N ms sooner.
- Word timing (`<mm:ss.xx>`) is dropped; word highlighting is later work.
- The file must be UTF-8.
- A line past the end of the recording refuses the import, since the LRC is
  probably for another recording or edit. A `[length:]` more than 2 s off is a warning.

The file keeps what the LRC said (`source`: its path, SHA-256 and tags;
`lines`: start and end samples on the 48 kHz timebase) apart from your
correction (`correction.offset_ms`: positive shows every line later). An
existing file is replaced only with `--replace`, which drops the old
correction.

The player shows the current line and, dimmed, the next one, in place of the
footer. A line's time is the audio clock plus the device offset, less the
lyric correction. `[`/`]` adjust the correction while playing and Shift+L
saves it, rewriting only `correction`. A missing lyrics file is silent; a
broken one is reported and playback continues. `--lyrics FILE` shows another
file and `--no-lyrics` skips the lookup. Check modes (`--inspect`,
`--render-check`, `--compositor-check`) read only `--lyrics`, so saved lyrics
never change their output.

Lyrics and the track title use an installed font, so accents and other scripts
draw as written: fontconfig picks its sans-serif face, and for a character that
face lacks, a sans-serif face that has it (CJK, for example). FreeType renders
the glyphs at the window's pixel density into one texture. The rest of the
interface keeps the 5x7 pixel font. Render checks print the font file they
used, so frames are comparable only between machines with the same fonts.
Without a usable font the player says so once and draws titles and lyrics in
the pixel font (uppercase, `?` for other characters). Text is not shaped yet:
scripts whose letters join or reorder, such as Arabic or Devanagari, draw
unjoined.

## Bundle contract: schema versions 1-4

A schema-1 mix bundle contains `manifest.json` and `mix.arrow`. The manifest records the
original audio path, source-file and canonical-PCM SHA-256 checksums, embedded
format tags, decoded sample count, feature configuration, dependency versions,
artifact checksum, and measured min/max/percentile summaries. A relocated source
must still match its checksum. A different decoder result is rejected rather than
silently attaching the timeline to different PCM.

Canonical audio is stereo float32 at 48 kHz. Both paths select the first audio
stream and use FFmpeg's decoding/resampling, including MP3 skip/discard metadata.
The analyzer runs FFmpeg as a subprocess; the player links the FFmpeg libraries.

Arrow rows have the following non-null fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `sample_index` | int64 | Frame center on the original decoded timeline |
| `rms` | float32 | RMS amplitude across the window and available channels |
| `peak` | float32 | Maximum absolute sample amplitude in the window |
| `onset` | float32 | Positive change in band amplitudes; not a beat prediction |
| `spectrum` | fixed-size list of 64 float32 | Linear RMS band amplitudes; stereo power averaged for the mix |

The 4096-sample symmetric Hann spectral windows have zero padding at the edges,
centers at sample 0 and every 960 samples thereafter (50 frames/second), and 64
logarithmic bands spanning 20 Hz–24 kHz. The manifest contains the exact edges.
Frequency resolution is limited by the FFT window; narrow low bands can be empty.
RMS and peak use the unwindowed frame. Continuous features are interpolated during
rendering. Display normalization never changes stored measurements.

Schema 2 (`harmonic.sam.features.v1`) retains the schema-1 `mix.arrow` unchanged
and adds a checksum-protected `sam-report.json` and `sam-NAME-target.arrow` /
`sam-NAME-residual.arrow` artifacts. Old schema-1 bundles remain supported;
older players reject schema 2 and require upgrading. The added Arrow streams
use metadata version 2 and names `sam.NAME.target` / `sam.NAME.residual`. Their
`sample_index` values are `start_sample + row * 960`, even when the excerpt start
falls between mix frames. Each stream declares its half-open coverage interval,
mono channel layout, prompt, role, original WAV hash, feature hash, and statistics.
Windows use zeros beyond the stream edges. Full-song streams cover the entire
recording, with analysis windows spanning internal seams in the stitched audio.

Schema 3 (`harmonic.sam.features.v2`) adds
a top-level `presence` record. When the separation report measured presence,
there is also one `sam-NAME-presence.arrow` stream per target (role
`presence`, Arrow metadata version 3), with two non-null fields:
`sample_index` (int64, `start_sample + row * 1920`, the start of each 40 ms
frame) and `probability` (float32 in [0, 1], the raw span-predictor output for
the target's prompt, with no threshold). The stream entry records frame count,
frame size, prompt, the report's float32 checksum, and a `reliability` from
the MUSDB18 study: `benchmarked` for the vocal and `drums playing` prompts,
`low_confidence` for `bass guitar playing` (absence is often missed), and
`unbenchmarked` for any other prompt. `presence: null` with no presence
streams means the result predates presence measurement: presence is unknown,
not absent. Thresholds belong to the player or scene layer. The source
inspector draws the probability beside each target with a tick at the
upstream default of 0.3. Schema-2 bundles remain readable, with presence
unknown; older players reject schema 3.

Schema 4 (`harmonic.sam.features.v3`) is what the adapter now writes. It adds
a top-level `gates` object and presence-gated streams. SAM fills an absent
target with other instruments, so for each target whose prompt has a
validated threshold (`singing voice` 0.36, `drums playing` 0.16; never bass,
whose presence fires on guitar), the adapter writes
`sam-NAME-gated_target.arrow` and `sam-NAME-gated_residual.arrow` (roles
`gated_target` / `gated_residual`, Arrow metadata version 2, the same feature
layout as the raw streams). The gate (`presence_hold_ramp_v1` in
`presence_gate.py`) opens a 40 ms presence frame when any frame within 13
frames (0.52 s) on either side reaches the threshold, then smooths the state
to a 50 ms ramp. The gated target is `target * gain`; the gated residual takes
back what was removed (`residual + target * (1 - gain)`), so the pair still
sums to the raw pair. `gates.NAME` records the prompt, threshold, hold, ramp,
open-frame count, and a SHA-256 of the per-frame open states (uint8). Both
readers recompute those states from the verified presence values. The raw
target, residual, and presence streams are unchanged, and `gates` is `{}`
when presence was not measured. The source inspector shows gated streams
where they exist (`G` or `--raw-sources` shows raw ones); `--inspect` lists
every stream with its role. Older players reject schema 4.

The retained report preserves source/job/model/code/lock hashes, checkpoint and
auxiliary revisions, seed/settings, mono conversion, padding, and measurements.
`feature_extraction` records the adapter version/code hash, input mix manifest
hash, NumPy/PyArrow versions, and explicitly absent gain/latency corrections.
No WAV or input audio is embedded in the feature bundle. Independent targets
may overlap; residuals are model-generated and are not an exact subtraction.

The playback clock follows source frames consumed by SDL, interpolates between
device chunks, and subtracts one reported chunk of buffering. Backend/hardware
latency can exceed this estimate; use the offset control for listening checks.
Device removal pauses playback. Automatic recovery across hardware sample-rate
changes and physical-output timestamps remain future work.

## Current scope

This milestone analyzes the original mix, supports optional projectM compositing,
and catalogs local recordings with verified mix analysis reuse. Validated SAM
excerpt and full-song outputs drive separate source graphs. Full-song GPU
processing, chunk resume, and overlap stitching are implemented; vocal consistency
and seam listening remain the next quality gate. Lyric display, semantic/mood
services, and bulk processing are later steps.
The analyzer, player, stitcher, and feature extractor still allocate whole-track
arrays. Worker plan validation and inspection stream the PCM checks by chunk.
The small bitmap UI font
supports ASCII; richer typography and translated metadata need a proper text
renderer. The prototype uses native Linux OpenGL entry points; other platforms
will need a portable GL loader and packaging work.

The owner now has access to [SAM Audio large TV](https://huggingface.co/facebook/sam-audio-large-tv).
An isolated GPU worker is prepared with pinned dependencies, portable excerpt
jobs, target/residual WAVs and provenance reports, and returned-output validation.
Its locked runtime, CUDA operation, authentication, and three prompted
separations passed on an AWS NVIDIA Blackwell worker on 2026-11-19. Returned
artifacts passed checksum/sample-count validation. The owner confirmed clear
extraction and clean residuals for all three prompts in the 30–40 second excerpt.
The subsequent full-song run has not received listening approval. Instrument-level transient
alignment and observed reconstruction/gain differences remain validation work. No checkpoint
weights were downloaded on this laptop. Validated SAM outputs are adapted into schema-4 source-feature bundles (with presence-gated streams); results from workers that predate presence measurement get `presence: null`.
Demucs remains an optional comparison/fallback.

On 2026-11-19, the applied AWS GPU quota and local authenticated access to the
pinned model config were verified. The Paid account plan is now active. L40S
hosts lacked capacity; a 96 GB NVIDIA Blackwell worker completed both the excerpt
and 37-chunk full-song runs. All temporary AWS test resources were removed after
verified retrieval. See the worker
guide for timing/memory measurements and limits.

```sh
just sam-doctor  # Reports missing prerequisites; downloads no weights.
just sam-prepare '/path/track.flac' data/sam-jobs/my-track 30 10
# On the GPU host: just sam-sync; just sam-auth; just sam-doctor
just sam-run data/sam-jobs/my-track data/sam-results/my-track
just sam-validate data/sam-jobs/my-track data/sam-results/my-track
```

The existing Billie Jean excerpt is at `data/sam-jobs/billie-jean-v0.7.0/`.
See the [SAM worker guide](workers/sam_audio/README.md) for GPU requirements,
job transfer, inference settings, mono/overlap semantics, and dependency license
observations. Tasks remain tracked in [TODO.md](TODO.md).

Original-mix analysis/playback needs no provider credentials. The SAM worker
requires Hugging Face authentication on its GPU host. Review the
licenses of the chosen FFmpeg/SDL/Arrow builds before distributing binaries.

## Versions and approved releases

Use [Semantic Versioning](https://semver.org/) and annotated Git tags named `vX.Y.Z`.
The public interfaces are the analyzer/catalog/SAM/player/checker CLIs and the documented analysis
bundle contract. During 0.x development, new features and incompatible interface
changes increment the minor version; compatible fixes, documentation, and build
maintenance increment the patch version. After 1.0, incompatible changes require
a major version. The bundle's `schema_version` is separate from the application
version and must change when its data contract requires it.

For each approved update:

1. Implement the scoped changes and run `just bump patch` (or `minor`/`major`).
2. Complete the new dated entry in [CHANGELOG.md](CHANGELOG.md).
3. Review and stage the approved files, including new files.
4. Run `just release "<one line>"` (optionally a second argument, a `"Key: value"`
   commit trailer). The arguments are positional; `just` does not accept `name=value`
   for recipe parameters.

`just release` verifies version/changelog consistency, fetches remote tags,
requires staged changes with no remaining unstaged or untracked files, builds and
tests, commits as `chore(release): vX.Y.Z - <summary>`, creates an annotated tag,
and builds. It pushes nothing. It ends with `just release-status`, which reports
the commits ahead of `origin` and the version tags not yet pushed. Releases are
pushed in batches with `just push-releases`. It atomically pushes the current
branch and every unpushed version tag, then creates each missing GitHub release
from that version's changelog entry (`just publish-release X.Y.Z`;
`python3 scripts/version.py notes X.Y.Z` prints the notes). Published tags are
immutable. If a push fails, retry `just push-releases`; if only a GitHub release
fails, rerun `just publish-release X.Y.Z`. Do not bump again or move a tag.

`just version` prints the source version; `just check-version` validates all
version fields and the changelog. The built player and installed analyzer also
support `--version`/`-v`. Repository instructions in [AGENTS.md](AGENTS.md) preserve
this workflow for future approved updates.
