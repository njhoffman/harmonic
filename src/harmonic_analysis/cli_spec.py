"""The one description of the `harmonic` command line (help-format v1).

The help pages, the argparse parsers, the man page, the zsh and bash completions, the topic pages
(`harmonic help TOPIC`) and the README usage block are all generated from the data here. Keep this
module free of heavy imports (numpy, the analysis modules): `--help` loads only this file, the
renderer and the package version, so that it stays well under 300 ms. Tests check the defaults
copied here against the constants of the modules that use them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

NAME = "harmonic"


@dataclass(frozen=True)
class Switch:
    long: str
    help: str
    short: str = ""
    value: str = ""                 # placeholder; empty for an on/off switch
    default: object = None          # argparse default (None: no default)
    shown_default: str = ""         # the (default: X) text, when it differs from str(default)
    choices: tuple[str, ...] = ()   # enforced values; each has a topic page
    suggest: tuple[str, ...] = ()   # completion words that are not enforced; each has a topic page
    complete: str = ""              # file, dir, or "" (free text)
    type: str = "str"               # str, path, float, int
    required: bool = False
    repeat: bool = False

    @property
    def dest(self) -> str:
        return self.long.lstrip("-").replace("-", "_")

    @property
    def default_text(self) -> str:
        if self.shown_default:
            return self.shown_default
        if self.default is None or self.value == "":
            return ""
        return f"{self.default:g}" if isinstance(self.default, float) else str(self.default)


@dataclass(frozen=True)
class Arg:
    name: str                       # placeholder: AUDIO
    help: str
    dest: str = ""
    type: str = "str"
    complete: str = ""
    many: bool = False              # one or more
    optional: bool = False
    choices: tuple[str, ...] = ()

    @property
    def target(self) -> str:
        return self.dest or self.name.lower()


@dataclass
class Command:
    name: str
    summary: str
    usage: tuple[str, ...] = ()
    description: str = ""
    commands: tuple["Command", ...] = ()
    arguments: tuple[Arg, ...] = ()
    switches: tuple[Switch, ...] = ()
    environment: tuple[tuple[str, str], ...] = ()
    files: tuple[tuple[str, str], ...] = ()
    examples: tuple[tuple[str, str], ...] = ()
    see_also: tuple[str, ...] = ()
    path: tuple[str, ...] = field(default=(), compare=False)

    @property
    def full_name(self) -> str:
        return " ".join(self.path)

    def child(self, name: str) -> "Command | None":
        return next((command for command in self.commands if command.name == name), None)

    def walk(self):
        yield self
        for command in self.commands:
            yield from command.walk()


@dataclass(frozen=True)
class Topic:
    name: str
    summary: str
    usage: tuple[str, ...]
    description: str
    examples: tuple[tuple[str, str], ...]


# Values copied from the modules that enforce them (tests compare them).
DEFAULT_DATABASE = "data/library/catalog.sqlite3"
DEFAULT_TARGETS = {"vocals": "singing voice", "drums": "drums playing", "bass": "bass guitar playing"}
BENCHMARK_CASES = ("mix", "vocal-only", "accompaniment-only")
DEFAULT_CHUNK_SECONDS = 20.0
DEFAULT_OVERLAP_SECONDS = 2.0
TEXT_REVISION = "a9723ea7f1b39c1eae772870f3b547bf6ef7e6c1"

TRACK = "'data/tracks/Michael Jackson - Billie Jean.mp3'"
BUNDLE = "data/analysis/billie-jean"
PRESET = "~/ghq/github.com/projectM-visualizer/presets-cream-of-the-crop/Waveform/Spectrum/'Jc - Flow with the Go.milk'"
SONG_PLAN = "data/sam-jobs/billie-jean-song-v0.12.0/plan.json"
SONG_RESULT = "data/sam-results/billie-jean-song-v0.12.0"
LRC = "'data/tracks/Michael Jackson - Billie Jean.lrc'"
PALETTES = ("ember", "tide", "dusk", "moss", "slate")
LYRICS_FILES = (("~/.local/share/harmonic/lyrics/SHA256.json",
                 "One recording's lyrics, named by its source-file SHA-256"),)
LYRICS_ENVIRONMENT = (("HARMONIC_LYRICS_DIR", "Where lyrics files live (default: $XDG_DATA_HOME/harmonic/lyrics)"),
                      ("XDG_DATA_HOME", "Lyrics files live in harmonic/lyrics under it (default: ~/.local/share)"))

HELP = Switch("--help", "Show help (also harmonic help COMMAND)", short="-h")
VERSION = Switch("--version", "Print the version", short="-v")
GLOBAL_SWITCHES = (HELP, VERSION)


def _target(*, required: bool = False, help: str = "") -> Switch:
    return Switch("--target", help or "A target prompt; repeat to replace the default vocals, drums and bass prompts",
                  value="NAME=DESCRIPTION", repeat=True, required=required, suggest=tuple(DEFAULT_TARGETS))


def _output(help: str, kind: str = "dir") -> Switch:
    return Switch("--output", help, value="FILE" if kind == "file" else "DIR", type="path", complete=kind, required=True)


def _database() -> Switch:
    return Switch("--database", "SQLite catalog", value="FILE", default=DEFAULT_DATABASE, type="path", complete="file")


ANALYZE = Command(
    "analyze", "Extract a recording's original-mix features into a new bundle",
    description="Decodes the recording once and writes spectrum, RMS, peak and onset features on the "
                "sample-based timebase, with checksums of the recording and every artifact. An existing "
                "bundle is never modified: name a new output directory.",
    arguments=(Arg("AUDIO", "Local audio recording (MP3, FLAC, WAV, etc.)", type="path", complete="file"),),
    switches=(_output("New analysis bundle directory"),),
    examples=((f"harmonic analyze {TRACK} --output=data/analysis/billie-jean-new",
               "Analyze Billie Jean into a new bundle"),
              ("harmonic analyze ~/Music/track.flac --output=data/analysis/track",
               "Analyze another recording into its own bundle")),
    see_also=("harmonic catalog import", "harmonic player"),
)

CATALOG = Command(
    "catalog", "Keep local recording identities and their verified bundles",
    description="The catalog maps each recording's content hash to the paths it was seen at and to the "
                "bundles made from it, so an import reuses verified analysis instead of repeating it.",
    switches=(_database(),),
    commands=(
        Command("import", "Reuse verified analysis or analyze a local recording",
                arguments=(Arg("AUDIO", "Local audio recording", type="path", complete="file"),),
                switches=(Switch("--bundle", "Register an existing bundle instead of analyzing", value="DIR",
                                 type="path", complete="dir"),
                          Switch("--json", "Write machine-readable results to stdout"),
                          _database()),
                description="A Track.lrc beside the audio file is imported as its lyrics (harmonic "
                            "lyrics) unless the recording already has lyrics.",
                examples=((f"harmonic catalog import {TRACK} --bundle={BUNDLE}",
                           "Register the existing Billie Jean bundle without analyzing again"),
                          (f"harmonic catalog import {TRACK} --json", "Import, analyzing if needed, and print JSON"))),
        Command("list", "Show recorded identities and bundle/location references",
                switches=(Switch("--json", "Write machine-readable results to stdout"), _database()),
                examples=(("harmonic catalog list", "Show every recording, its paths and its bundles"),
                          ("harmonic catalog list --json", "The same as JSON"))),
    ),
    examples=(("harmonic catalog list", "Show every recording, its paths and its bundles"),
              (f"harmonic catalog import {TRACK} --bundle={BUNDLE}",
               "Register the existing Billie Jean bundle without analyzing again")),
    see_also=("harmonic analyze",),
)

SAM = Command(
    "sam", "Prepare, validate, stitch and score SAM Audio separation jobs",
    description="Jobs are self-contained: the GPU worker (workers/sam_audio) needs no original audio. "
                "Excerpt jobs are at most 30 seconds; full songs are planned as overlapping chunks and "
                "stitched back. Every command that writes refuses an existing output.",
    commands=(
        Command("prepare", "Write a new self-contained excerpt job of at most 30 seconds",
                arguments=(Arg("AUDIO", "Local audio recording", type="path", complete="file"),),
                switches=(_output("New job directory"),
                          Switch("--start", "Excerpt start in seconds", value="SECONDS", default=30.0, type="float"),
                          Switch("--duration", "Excerpt length in seconds, at most 30", value="SECONDS",
                                 default=10.0, type="float"),
                          Switch("--seed", "Seed for the separation model", value="N", default=2026, type="int"),
                          _target()),
                examples=((f"harmonic sam prepare {TRACK} --output=data/sam-jobs/billie-jean-new",
                           "A 10-second job from 30 s with the vocals, drums and bass prompts"),
                          (f"harmonic sam prepare {TRACK} --output=data/sam-jobs/billie-jean-intro --start=0 "
                           "--duration=20 --target='vocals=singing voice'", "Only the vocal prompt, over the intro"))),
        Command("inspect", "Verify a prepared job without torch, authentication or audio",
                arguments=(Arg("JOB", "Job directory or its job.json", type="path", complete="file"),),
                examples=(("harmonic sam inspect data/sam-jobs/billie-jean", "Check the job and print it as JSON"),)),
        Command("validate", "Verify a result's identity, float WAVs and exact sample counts",
                arguments=(Arg("JOB", "Job directory or its job.json", type="path", complete="file"),
                           Arg("RESULT", "Result directory from the GPU worker", type="path", complete="dir")),
                examples=(("harmonic sam validate data/sam-jobs/billie-jean data/sam-results/billie-jean",
                           "Check returned audio before using its timeline"),)),
        Command("features", "Add validated SAM target/residual features to a mix bundle",
                arguments=(Arg("MIX", "Original-mix bundle", type="path", complete="dir"),
                           Arg("JOB", "Job directory or its job.json", type="path", complete="file"),
                           Arg("RESULT", "Validated result directory", type="path", complete="dir")),
                switches=(_output("New source feature bundle"),
                          Switch("--audio", "Relocated original recording; its checksum must match", value="FILE",
                                 type="path", complete="file")),
                examples=((f"harmonic sam features {BUNDLE} data/sam-jobs/billie-jean data/sam-results/billie-jean "
                           "--output=data/analysis/billie-jean-sources-new", "Write a bundle with source graphs"),
                          (f"harmonic sam features {BUNDLE} data/sam-jobs/billie-jean data/sam-results/billie-jean "
                           f"--output=data/analysis/billie-jean-sources-moved --audio={TRACK}",
                           "The same, with the recording at another path"))),
        Command("prepare-song", "Prepare a portable overlapping full-song chunk plan",
                arguments=(Arg("AUDIO", "Local audio recording", type="path", complete="file"),),
                switches=(_output("New plan directory"),
                          Switch("--chunk-duration", "Chunk length in seconds", value="SECONDS",
                                 default=DEFAULT_CHUNK_SECONDS, type="float"),
                          Switch("--overlap", "Overlap between chunks in seconds", value="SECONDS",
                                 default=DEFAULT_OVERLAP_SECONDS, type="float"),
                          Switch("--seed", "Seed for the separation model", value="N", default=2026, type="int"),
                          _target(),
                          Switch("--text-revision", "Pinned auxiliary model commit", value="COMMIT",
                                 default=TEXT_REVISION, shown_default=TEXT_REVISION[:12] + "...")),
                examples=((f"harmonic sam prepare-song {TRACK} --output=data/sam-jobs/billie-jean-song-new",
                           "Plan 20-second chunks with 2-second overlaps"),
                          (f"harmonic sam prepare-song {TRACK} --output=data/sam-jobs/billie-jean-song-30 "
                           "--chunk-duration=30 --overlap=4", "Longer chunks and overlaps"))),
        Command("inspect-song", "Verify every input chunk and the full canonical PCM hash",
                arguments=(Arg("PLAN", "plan.json of a prepared song", type="path", complete="file"),),
                examples=((f"harmonic sam inspect-song {SONG_PLAN}", "Check the plan and print it as JSON"),)),
        Command("stitch", "Validate chunks and overlap-add new full-length WAV pairs",
                arguments=(Arg("PLAN", "plan.json of a prepared song", type="path", complete="file"),
                           Arg("RESULTS", "run-song output directory (with chunks/)", type="path", complete="dir")),
                switches=(_output("New full-song result directory"),),
                examples=((f"harmonic sam stitch {SONG_PLAN} data/sam-runs/billie-jean "
                           "--output=data/sam-results/billie-jean-song-new", "Stitch the chunk results of a GPU run"),
                          (f"harmonic sam stitch {SONG_PLAN} data/sam-runs/billie-jean-retry "
                           "--output=data/sam-results/billie-jean-song-retry", "Stitch a resumed run's chunks"))),
        Command("validate-song", "Validate stitched full-song WAVs and chunk provenance",
                arguments=(Arg("PLAN", "plan.json of a prepared song", type="path", complete="file"),
                           Arg("RESULT", "Stitched result directory", type="path", complete="dir")),
                examples=((f"harmonic sam validate-song {SONG_PLAN} {SONG_RESULT}",
                           "Check the stitched Billie Jean separation"),)),
        Command("prepare-vocal-benchmark", "Prepare mix, vocal-only and accompaniment-only jobs from stems",
                arguments=(Arg("VOCAL_STEM", "Aligned vocal stem", dest="vocal_stem", type="path", complete="file"),
                           Arg("ACCOMPANIMENT_STEM", "Aligned accompaniment stem", dest="accompaniment_stem",
                               type="path", complete="file")),
                switches=(_output("New benchmark directory"),
                          Switch("--start", "Excerpt start in seconds", value="SECONDS", default=0.0, type="float"),
                          Switch("--duration", "Excerpt length in seconds", value="SECONDS", type="float", required=True),
                          Switch("--prompt", "Vocal prompt", value="TEXT", default=DEFAULT_TARGETS["vocals"])),
                examples=(("harmonic sam prepare-vocal-benchmark vocals.wav accompaniment.wav "
                           "--output=data/sam-jobs/vocal-benchmark --duration=12",
                           "Three 12-second jobs that share one vocal prompt"),
                          ("harmonic sam prepare-vocal-benchmark vocals.wav accompaniment.wav "
                           "--output=data/sam-jobs/vocal-benchmark-voice --start=30 --duration=10 --prompt='voice'",
                           "Ten seconds from 30 s with another prompt"))),
        Command("benchmark-vocals", "Score a validated vocal result against known sources",
                arguments=(Arg("JOB", "Benchmark case job", type="path", complete="file"),
                           Arg("RESULT", "Validated result directory", type="path", complete="dir")),
                switches=(Switch("--case", "Which benchmark case the job is", value="CASE", choices=BENCHMARK_CASES,
                                 required=True),
                          Switch("--vocal-stem", "Vocal stem, to score against the stem itself", value="FILE",
                                 type="path", complete="file"),
                          Switch("--accompaniment-stem", "Accompaniment stem", value="FILE", type="path",
                                 complete="file"),
                          Switch("--absent-limit", "Largest target level counted as absent", value="LEVEL",
                                 default=0.05, type="float")),
                examples=(("harmonic sam benchmark-vocals data/sam-jobs/vocal-benchmark/mix "
                           "data/sam-results/vocal-benchmark/mix --case=mix", "Score the mixed case"),
                          ("harmonic sam benchmark-vocals data/sam-jobs/vocal-benchmark/accompaniment-only "
                           "data/sam-results/vocal-benchmark/accompaniment-only --case=accompaniment-only "
                           "--absent-limit=0.1", "Score where there is no voice, with a looser limit"))),
        Command("prepare-musdb", "Decode MUSDB18 tracks into references and multi-target jobs",
                arguments=(Arg("ARCHIVE", "musdb18.zip with *.stem.mp4 members", type="path", complete="file"),
                           Arg("TRACK", "Track names as stored in the zip, without .stem.mp4", dest="tracks",
                               many=True)),
                switches=(_output("New run directory"),),
                examples=(("harmonic sam prepare-musdb musdb18.zip 'Al James - Schoolboy Facination' "
                           "--output=data/musdb/run-new", "Prepare one MUSDB18 track"),
                          ("harmonic sam prepare-musdb musdb18.zip 'Al James - Schoolboy Facination' "
                           "'Actions - One Minute Smile' --output=data/musdb/run-two",
                           "Prepare two tracks in one run"))),
        Command("retarget-musdb", "Copy a prepared MUSDB run with another target set",
                description="The new run has new jobs over the same PCM, so its results compare with the "
                            "original run's.",
                arguments=(Arg("RUN", "Prepared MUSDB run", type="path", complete="dir"),),
                switches=(Switch("--target", "A target as NAME=STEM:PROMPT; repeat for each",
                                 value="NAME=STEM:PROMPT", repeat=True, required=True),
                          Switch("--case", "Keep only this case; repeatable (default: all)", value="CASE",
                                 repeat=True),
                          _output("New run directory")),
                examples=(("harmonic sam retarget-musdb data/musdb/run --target='bass_line=bass:bass line' "
                           "--output=data/musdb/run-bass-line", "Benchmark a bass prompt on the same tracks"),
                          ("harmonic sam retarget-musdb data/musdb/run --target='bass_line=bass:bass line' "
                           "--case=mix --case=no-bass --output=data/musdb/run-bass-line-two", "The same for two cases only"))),
        Command("score-musdb", "Score validated MUSDB results, lag-aligned and multi-target",
                arguments=(Arg("RUN", "Prepared MUSDB run", type="path", complete="dir"),
                           Arg("RESULTS", "Directory of per-job result directories", type="path", complete="dir")),
                switches=(_output("New scores directory"),),
                examples=(("harmonic sam score-musdb data/musdb/run data/musdb/results --output=data/musdb/scores",
                           "Score every job and write summary.json"),
                          ("harmonic sam score-musdb data/musdb/run-bass-line data/musdb/results-bass-line "
                           "--output=data/musdb/scores-bass-line", "Score a retargeted run"))),
        Command("musdb-context", "Compare 10 s, 20 s and 30 s context on the common core",
                arguments=(Arg("RUN", "Prepared MUSDB run", type="path", complete="dir"),
                           Arg("RESULTS", "Directory of per-job result directories", type="path", complete="dir")),
                switches=(_output("New JSON file", "file"),),
                examples=(("harmonic sam musdb-context data/musdb/run data/musdb/results "
                           "--output=data/musdb/context.json", "Compare the context lengths"),
                          ("harmonic sam musdb-context data/musdb/run-bass-line data/musdb/results-bass-line "
                           "--output=data/musdb/context-bass-line.json", "The same for a retargeted run"))),
        Command("analyze-musdb", "Presence thresholds, fill-in, prompts and context of a scored run",
                arguments=(Arg("RUN", "Prepared MUSDB run", type="path", complete="dir"),
                           Arg("RESULTS", "Directory of per-job result directories", type="path", complete="dir"),
                           Arg("SCORES", "score-musdb output directory", type="path", complete="dir")),
                switches=(Switch("--context", "musdb-context output file", value="FILE", type="path",
                                 complete="file"),
                          Switch("--selection", "Track selection whose reasons assign each track to a group",
                                 value="FILE", type="path", complete="file"),
                          _output("New JSON file", "file")),
                examples=(("harmonic sam analyze-musdb data/musdb/run data/musdb/results data/musdb/scores "
                           "--output=data/musdb/analysis.json", "Summarize a scored run"),
                          ("harmonic sam analyze-musdb data/musdb/run data/musdb/results data/musdb/scores "
                           "--context=data/musdb/context.json --selection=data/musdb/selection.json "
                           "--output=data/musdb/analysis-groups.json", "With context lengths and track groups"))),
        Command("overlap-bleed", "Chunk-to-chunk target consistency in each overlap",
                description="Needs no reference stems: it compares what neighboring chunks separated in the "
                            "audio they share.",
                arguments=(Arg("PLAN", "plan.json of a prepared song", type="path", complete="file"),
                           Arg("RESULTS", "run-song output directory (with chunks/)", type="path", complete="dir")),
                switches=(Switch("--target", "Target name in the plan", value="NAME", default="vocals",
                                 suggest=tuple(DEFAULT_TARGETS)),
                          Switch("--output", "New JSON file for the per-overlap values", value="FILE", type="path",
                                 complete="file")),
                examples=((f"harmonic sam overlap-bleed {SONG_PLAN} data/sam-runs/billie-jean --target=bass",
                           "Bass disagreement in each overlap"),
                          (f"harmonic sam overlap-bleed {SONG_PLAN} data/sam-runs/billie-jean "
                           "--output=data/sam-runs/billie-jean-vocal-bleed.json", "Vocals, saved as JSON"))),
    ),
    examples=((f"harmonic sam prepare {TRACK} --output=data/sam-jobs/billie-jean-new",
               "A 10-second job for the GPU worker"),
              ("harmonic sam validate data/sam-jobs/billie-jean data/sam-results/billie-jean",
               "Check returned audio before using its timeline"),
              (f"harmonic sam prepare-song {TRACK} --output=data/sam-jobs/billie-jean-song-new",
               "Plan a full song as overlapping chunks"),
              (f"harmonic sam validate-song {SONG_PLAN} {SONG_RESULT}", "Check a stitched full-song separation")),
    see_also=("harmonic player", "workers/sam_audio/README.md"),
)

_RECORDING = Arg("RECORDING", "An analysis bundle, its manifest.json, or the audio file", type="path",
                 complete="file")

LYRICS = Command(
    "lyrics", "Import timed lyrics from LRC files or LRCLIB and correct their timing",
    description="Lyrics are kept outside the immutable bundles, one file per recording named by its "
                "source-file SHA-256, so every bundle of that recording finds them. The file keeps what "
                "the LRC said apart from your timing correction. harmonic catalog import picks up a "
                "Track.lrc next to Track.mp3 by itself.",
    commands=(
        Command("import", "Import an LRC file as a recording's lyrics",
                description="Reads [mm:ss.xx] line timing; several timestamps on a line repeat it, and a "
                            "timestamp with no text ends the line before it. The [offset:] tag is applied "
                            "and word timing is dropped. The file must be UTF-8. A line past the end of the "
                            "recording refuses the import; a [length:] more than 2 s off is a warning.",
                arguments=(_RECORDING, Arg("LRC", "The LRC file", type="path", complete="file")),
                switches=(Switch("--replace", "Import over existing lyrics, dropping their timing correction"),
                          Switch("--json", "Write machine-readable results to stdout")),
                environment=LYRICS_ENVIRONMENT, files=LYRICS_FILES,
                examples=((f"harmonic lyrics import {BUNDLE} {LRC}", "Import Billie Jean's lyrics"),
                          (f"harmonic lyrics import {TRACK} ~/Downloads/billie-jean.lrc --replace",
                           "Replace them with another LRC, found by the audio file"))),
        Command("fetch", "Fetch a recording's synced lyrics from LRCLIB (network)",
                description="The only command that uses the network, and only when run: it asks lrclib.net "
                            "for lyrics matching the artist, title, album and duration (within 2 s), and "
                            "imports its synced LRC as harmonic lyrics import would. The names come from the "
                            "recording's tags, else an \"Artist - Title\" file name; the switches replace them. "
                            "Requests send only those names, the duration and the client name harmonic/VERSION. "
                            "LRCLIB states no license for its lyrics: keep fetched lyrics for personal use.",
                arguments=(_RECORDING,),
                switches=(Switch("--artist", "Artist to look up instead of the tags'", value="NAME"),
                          Switch("--title", "Title to look up instead of the tags'", value="NAME"),
                          Switch("--album", "Album to look up; narrows the match", value="NAME"),
                          Switch("--replace", "Fetch over existing lyrics, dropping their timing correction"),
                          Switch("--dry-run", "Print the request without sending it", short="-n"),
                          Switch("--json", "Write machine-readable results to stdout")),
                environment=(*LYRICS_ENVIRONMENT,
                             ("HARMONIC_LRCLIB_URL", "Another LRCLIB server (default: https://lrclib.net)")),
                files=LYRICS_FILES,
                examples=((f"harmonic lyrics fetch {BUNDLE} --artist='Michael Jackson' --title='Billie Jean'",
                           "Fetch Billie Jean's synced lyrics"),
                          (f"harmonic lyrics fetch {TRACK} -n", "Show the request the file's tags would make"))),
        Command("show", "Print a recording's timed lyrics and where they came from",
                arguments=(_RECORDING,),
                switches=(Switch("--json", "Write the whole lyrics file to stdout"),),
                environment=LYRICS_ENVIRONMENT, files=LYRICS_FILES,
                examples=((f"harmonic lyrics show {BUNDLE}", "Billie Jean's lines with their start times"),
                          (f"harmonic lyrics show {BUNDLE} --json", "The lyrics file as JSON"))),
        Command("offset", "Set a recording's lyric timing correction",
                usage=("harmonic lyrics offset RECORDING MS",),
                description="Positive MS shows every line later, negative earlier; 0 clears it. The player "
                            "sets the same value with [ and ] and saves it with Shift+L.",
                arguments=(_RECORDING, Arg("MS", "Milliseconds, within +/-30000", type="float")),
                environment=LYRICS_ENVIRONMENT, files=LYRICS_FILES,
                examples=((f"harmonic lyrics offset {BUNDLE} 250", "Show the lines 250 ms later"),
                          (f"harmonic lyrics offset {BUNDLE} 0", "Clear the correction"))),
    ),
    examples=((f"harmonic lyrics import {BUNDLE} {LRC}", "Import Billie Jean's lyrics"),
              (f"harmonic lyrics show {BUNDLE}", "Print them with their start times"),
              (f"harmonic lyrics offset {BUNDLE} 250", "Show every line 250 ms later")),
    see_also=("harmonic player", "harmonic catalog import"),
)

WEB = Command(
    "web", "Build and serve the local web interface",
    commands=(
        Command("build", "Build explorer data from local evidence",
                description="Reads the MUSDB18 runs and full-song versions listed in the sources file. Nothing "
                            "under data/ is modified; derived audio is cached under the output directory.",
                switches=(Switch("--sources", "Sources file", value="FILE", default="web/sources.json", type="path",
                                 complete="file"),
                          Switch("--output", "Output directory", value="DIR", default="build/web", type="path",
                                 complete="dir")),
                examples=(("harmonic web build", "Build the explorer data into build/web"),
                          ("harmonic web build --sources=web/sources.json --output=build/web-test",
                           "Build into another directory"))),
        Command("serve", "Serve the web interface (localhost unless --host is given)",
                description="Serves the built React app, the explorer data and the indexed WAVs with HTTP Range. "
                            "Without --token there is no authentication: --host=0.0.0.0 opens it to everyone on "
                            "the network. With it, the printed URLs carry the token; opening one sets a cookie "
                            "for the browser, and requests without the token get 401. Plain HTTP: the token "
                            "keeps out others on a trusted network, not someone watching its traffic.",
                switches=(Switch("--app", "Built React app (npm run build)", value="DIR", default="web/dist",
                                 type="path", complete="dir"),
                          Switch("--output", "harmonic web build output", value="DIR", default="build/web",
                                 type="path", complete="dir"),
                          Switch("--host", "Bind address; 0.0.0.0 serves the LAN", value="ADDRESS",
                                 default="127.0.0.1"),
                          Switch("--port", "Port on the host", value="PORT", default=8888, type="int"),
                          Switch("--token", "Require an access token; auto makes a random one", value="TOKEN",
                                 suggest=("auto",))),
                examples=(("harmonic web serve", "Serve on http://127.0.0.1:8888/"),
                          ("harmonic web serve --host=0.0.0.0", "Serve on the LAN too"),
                          ("harmonic web serve --host=0.0.0.0 --token=auto",
                           "Serve on the LAN, only to those given the printed URL"))),
    ),
    examples=(("harmonic web build", "Build the explorer data into build/web"),
              ("harmonic web serve", "Serve on http://127.0.0.1:8888/")),
)

PLAY = Command(
    "play", "Find a recording in the catalog and play it",
    usage=("harmonic play [QUERY ...] [switches] [-- PLAYER SWITCHES]",),
    description="Matches every QUERY word, case ignored, against the artist, title and album tags and "
                "the file names of the recordings in the catalog. One match plays. Several open fzf on a "
                "terminal, where Tab marks several to play in turn; elsewhere they are listed (exit 2) "
                "unless --all plays them all. The newest bundle that exists is played with the first known "
                "audio path that exists; the player checks that the audio still matches the bundle, and "
                "a recording that cannot be played is skipped in a list. Words after -- go to the player "
                "(harmonic player --help).",
    arguments=(Arg("QUERY", "Words to match; none matches every recording", many=True, optional=True),),
    switches=(Switch("--all", "Play every match in turn, in catalog order", short="-a"),
              Switch("--dry-run", "Print the player command instead of running it", short="-n"),
              _database()),
    examples=(("harmonic play billie jean", "Play Billie Jean from the catalog"),
              ("harmonic play", "Pick catalog recordings with fzf (Tab marks several)"),
              ("harmonic play --all", "Play the whole catalog in turn"),
              (f"harmonic play billie -- --preset {PRESET}", "Play it with a MilkDrop preset"),
),
    see_also=("harmonic catalog", "harmonic player", "harmonic lyrics"),
)

PLAYER = Command(
    "player", "Play a bundle with feature graphs and optional projectM visuals",
    description="Runs the native player, build/harmonic-player (just build). Controls: Space play/pause; "
                "arrows seek 5 s (Shift: 30 s); Home restart; N absolute/normalized scale; R targets/residuals; "
                "G gated/raw sources; V change view (graphs, scene controls, preset); P next palette; comma/period offset -/+10 ms; Backspace reset offset; "
                "S save the offset for this output device; L show/hide lyrics; [ and ] move lyrics -/+100 ms; "
                "Shift+L save the lyric offset; Page Down/Page Up next/previous recording; click the track "
                "envelope to seek; Escape quit. Several bundles play in turn, each followed by its own "
                "--audio when it was relocated; the next one loads while one plays. Lyrics are "
                "found by the recording's hash (harmonic lyrics import); check modes use only --lyrics.",
    usage=("harmonic player BUNDLE [--audio=PATH] [BUNDLE [--audio=PATH] ...] [switches]",
           "harmonic player --calibrate [--offset-ms=MS [--save-offset]] [--size=WxH] [--fullscreen]"),
    arguments=(Arg("BUNDLE", "Analysis bundle directory or its manifest.json; several play in turn",
                   type="path", complete="file", many=True),),
    switches=(
        Switch("--audio", "Relocated audio of the bundle before it; its checksum must match", value="PATH",
               type="path", complete="file"),
        Switch("--preset", "A local projectM preset behind the graphs", value="FILE", type="path", complete="file"),
        Switch("--textures", "Preset texture directory; repeatable", value="PATH", type="path", complete="dir",
               repeat=True),
        Switch("--view", "What the window shows", value="MODE", choices=("combined", "preset", "graphs", "controls"),
               shown_default="combined with a preset, else graphs"),
        Switch("--palette", "Backdrop colors; P cycles them while playing", value="NAME", choices=PALETTES,
               shown_default="from the recording"),
        Switch("--sources", "Source graphs show SAM targets or residuals", value="MODE",
               choices=("targets", "residuals"), shown_default="targets"),
        Switch("--raw-sources", "Show ungated SAM streams where presence-gated ones exist"),
        Switch("--lyrics", "A lyrics file to show instead of the recording's own", value="FILE", type="path",
               complete="file"),
        Switch("--no-lyrics", "Do not look for the recording's lyrics"),
        Switch("--start", "Start at a position in the recording", value="SECONDS", type="float"),
        Switch("--offset-ms", "Feature timing offset; positive reads ahead (overrides a saved one)", value="MS",
               type="float"),
        Switch("--save-offset", "Save --offset-ms for the current output device and exit"),
        Switch("--calibrate", "Flash and click, without a bundle, for harmonic calibrate"),
        Switch("--inspect", "Validate the bundle, checksums and native decoding; no devices"),
        Switch("--audio-check", "Check the playback clock, pause/resume and seek; no window"),
        Switch("--render-check", "Render one frame to PPM with SDL's offscreen driver", value="FILE", type="path",
               complete="file"),
        Switch("--render-frames", "Render N frames at 60 Hz from --start in render-check mode", value="N",
               type="int"),
        Switch("--compositor-check", "Check preset pause, seek and resize offscreen; save views", value="DIR",
               type="path", complete="dir"),
        Switch("--exit-after", "Exit an interactive session after this long", value="SECONDS", type="float"),
        Switch("--size", "Initial window size", value="WxH", shown_default="1280x720"),
        Switch("--fullscreen", "Open fullscreen at the desktop resolution"),
        Switch("--frame-report", "Record frame, GPU and seek timing to JSON (needs --exit-after)", value="FILE",
               type="path", complete="file"),
        Switch("--seek-every", "Scripted seeks during a frame report", value="SECONDS", type="float"),
    ),
    environment=(("HARMONIC_PLAYER", "The player binary (default: build/harmonic-player in the checkout)"),
                 ("XDG_CONFIG_HOME", "Saved offsets live in harmonic/calibration.json under it"),
                 *LYRICS_ENVIRONMENT),
    examples=((f"harmonic player {BUNDLE}", "Play Billie Jean with its feature graphs"),
              (f"harmonic player {BUNDLE} --preset {PRESET}", "Play with a MilkDrop preset behind the graphs"),
              ("harmonic player data/analysis/billie-jean-sources-v0.11.0 --sources=residuals",
               "Show what remained after each SAM prompt"),
              (f"harmonic player {BUNDLE} --inspect", "Validate the bundle without opening a window"),
              ("harmonic player --calibrate --fullscreen", "Show the loopback pattern to film for harmonic calibrate")),
    see_also=("harmonic analyze", "harmonic sam features", "harmonic lyrics", "harmonic calibrate"),
)

PRESETS = Command(
    "presets", "Measure projectM presets' GPU cost and list them by budget",
    description="Presets are measured headless on this computer's GPU at 1920x1080 (build/harmonic-projectm-check "
                "--batch: a fresh engine per preset, 30 warm-up and 90 measured frames of Billie Jean at 60 s). A "
                "preset's cost is the larger of its GPU and CPU p95, since the player overlaps the two. fits: 8 ms "
                "or less; heavy: up to 14 ms, for the preset-only view; over: slower; failed: did not load, render "
                "or finish. harmonic player and harmonic play warn when --preset is heavy, over or failed.",
    commands=(
        Command("budget", "Measure presets not yet in the cache; Ctrl-C pauses, a rerun resumes",
                usage=("harmonic presets budget [PRESET | DIR ...] [switches]",),
                description="Appends one record per preset to the cache as it goes, keyed by the preset's "
                            "SHA-256, the GPU, the size and the projectM revision, so stopping (Ctrl-C or a "
                            "kill) loses at most the preset being measured, and running the same command again "
                            "measures only what is missing. A preset that crashes or hangs the checker is "
                            "recorded as failed. The GPU is busy while it runs, so the desktop may stutter. "
                            "Heavy presets stop after 50 frames once their median passes 28 ms.",
                arguments=(Arg("PRESET", "A preset file or a directory searched for .milk files", dest="presets",
                               type="path", complete="file", many=True, optional=True),),
                switches=(Switch("--sample", "Measure a fixed random sample of N presets", value="N", type="int"),
                          Switch("--seed", "Seed of the sample; the same seed picks the same presets", value="N",
                                 default=0, type="int"),
                          Switch("--bundle", "The recording whose audio drives the presets", value="BUNDLE",
                                 default="data/analysis/billie-jean", type="path", complete="dir"),
                          Switch("--textures", "Texture directory; repeatable", value="DIR", type="path",
                                 complete="dir", repeat=True, shown_default="~/.projectM/textures")),
                environment=(("XDG_CACHE_HOME", "The cache is harmonic/preset-gpu.jsonl under it (default: ~/.cache)"),
                             ("HARMONIC_PROJECTM_CHECK", "The checker (default: build/harmonic-projectm-check)")),
                examples=(("harmonic presets budget --sample=500", "Measure 500 random presets of ~/.projectM/presets"),
                          ("harmonic presets budget", "Measure the whole library, resuming where it stopped"),
                          ("harmonic presets budget ~/.projectM/presets/en-d", "Measure one folder"))),
        Command("list", "List measured presets with their tier and cost",
                usage=("harmonic presets list [PRESET | DIR ...] [switches]",),
                description="Without PRESET, every measured preset; with it, the measured presets among those "
                            "files. Sorted by tier, then cost. The counts per tier go to stderr.",
                arguments=(Arg("PRESET", "A preset file or a directory searched for .milk files", dest="presets",
                               type="path", complete="file", many=True, optional=True),),
                switches=(Switch("--tier", "Only this tier; repeatable", value="TIER",
                                 choices=("fits", "heavy", "over", "failed"), repeat=True),
                          Switch("--json", "Write the records as JSON")),
                examples=(("harmonic presets list --tier=fits", "The presets within the budget"),
                          ("harmonic presets list ~/.projectM/presets/en-d", "One folder's measured presets"))),
    ),
    files=(("~/.cache/harmonic/preset-gpu.jsonl", "One measurement per line; the newest per preset counts"),),
    examples=(("harmonic presets budget --sample=500", "Measure a sample of the library"),
              ("harmonic presets list --tier=fits", "List the presets within the budget")),
    see_also=("harmonic player",),
)

CALIBRATE = Command(
    "calibrate", "Measure the audio/picture offset from a film of the player pattern",
    description="Film harmonic player --calibrate with a phone or camera that records sound, the window "
                "filling most of the view and the speakers audible, for 30 s or more. Each flash is timed "
                "where the picture turns half white and each click where it reaches half its loudness; the "
                "median lag of the clicks behind the flashes, taken off the offset the player applied, is "
                "the offset to save. The camera's own sound/picture alignment is part of the measurement: "
                "phones keep it within about 10-20 ms, so compare two recordings. Needs ffmpeg.",
    arguments=(Arg("VIDEO", "A recording of the pattern, with sound", type="path", complete="file"),),
    switches=(Switch("--applied-ms", "The --offset-ms the player ran with", value="MS", default=0.0,
                     type="float"),
              Switch("--json", "Write the measurement and every flash/click pair as JSON")),
    examples=(("harmonic calibrate ~/Videos/calibration.mp4", "Measure the offset and print the one to save"),
              ("harmonic calibrate ~/Videos/check.mp4 --applied-ms=40",
               "Check a saved 40 ms offset: the lag should be near 0"),
              ("harmonic calibrate ~/Videos/calibration.mp4 --json", "The measurement with every flash/click pair")),
    see_also=("harmonic player",),
)

HELP_COMMAND = Command(
    "help", "Show the help of a command or a topic",
    arguments=(Arg("COMMAND", "A command or subcommand: the same text as its --help", many=True, optional=True),
               Arg("TOPIC", "A value a switch or argument takes (the topics below)", optional=True)),
    examples=(("harmonic help sam prepare", "The same as harmonic sam prepare --help"),
              ("harmonic help residuals", "What the residuals source mode shows")),
)

COMPLETION = Command(
    "completion", "Print the zsh or bash completion script",
    arguments=(Arg("SHELL", "The shell", choices=("zsh", "bash")),),
    files=(("~/.local/share/zsh/site-functions/_harmonic", "Where just install-cli puts the zsh script"),
           ("~/.local/share/bash-completion/completions/harmonic", "Where it puts the bash script")),
    examples=(("harmonic completion zsh > ~/.local/share/zsh/site-functions/_harmonic",
               "Install the zsh completion"),
              ("harmonic completion bash > ~/.local/share/bash-completion/completions/harmonic",
               "Install the bash completion")),
)

MANPAGE = Command(
    "manpage", "Print the harmonic(1) man page",
    files=(("~/.local/share/man/man1/harmonic.1", "Where just install-cli puts it"),),
    examples=(("harmonic manpage > ~/.local/share/man/man1/harmonic.1", "Install the man page"),),
)

STEM_FISSION = Command(
    "stem-fission", "Score Stem Fission separations of MUSDB18 jobs and compare with SAM",
    description="Meta's Stem Fission separates vocals, drums, bass and other without prompts. Its worker "
                "(workers/stem_fission, just stem-fission-run) separates the same prepared job directories as "
                "SAM Audio, in two passes on a 4 GB GPU. The scores use the SAM benchmark's own references, lag "
                "alignment, absent limit, windows and SDR, so the two engines line up job for job.",
    commands=(
        Command("score-musdb", "Score Stem Fission results for a prepared MUSDB run",
                description="Every job of RUN needs a validated result in RESULTS. Each of the four stems is "
                            "scored against its own reference stem.",
                arguments=(Arg("RUN", "Prepared MUSDB run", type="path", complete="dir"),
                           Arg("RESULTS", "Directory of per-job Stem Fission results", type="path", complete="dir")),
                switches=(_output("New scores directory"),),
                examples=(("harmonic stem-fission score-musdb data/aws-gpu/musdb-wide-run/prepared "
                           "data/stem-fission/musdb-wide-run/results --output=data/stem-fission/musdb-wide-run/scores",
                           "Score the wide run"),
                          ("harmonic stem-fission score-musdb data/musdb/run data/musdb/fission-results "
                           "--output=data/musdb/fission-scores", "Score another prepared run")),),
        Command("compare-musdb", "Compare SAM and Stem Fission scores stem by stem",
                description="Over the jobs both summaries hold: per stem, the median gain and SDR of present "
                            "targets and how many absent targets stayed below the absent limit, for Stem Fission "
                            "and for each SAM prompt of that stem.",
                arguments=(Arg("SAM_SCORES", "harmonic sam score-musdb output", type="path", complete="dir"),
                           Arg("STEM_FISSION_SCORES", "harmonic stem-fission score-musdb output", type="path",
                               complete="dir")),
                switches=(Switch("--output", "Also write the comparison to a new JSON file", value="FILE",
                                 type="path", complete="file"),
                          Switch("--json", "Print the comparison as JSON")),
                examples=(("harmonic stem-fission compare-musdb data/stem-fission/musdb-wide-run/sam-scores "
                           "data/stem-fission/musdb-wide-run/scores", "Print the comparison table"),
                          ("harmonic stem-fission compare-musdb data/stem-fission/musdb-wide-run/sam-scores "
                           "data/stem-fission/musdb-wide-run/scores --output=data/stem-fission/musdb-wide-run/"
                           "compare.json", "Also keep it as JSON"))),
    ),
    examples=(("harmonic stem-fission score-musdb data/aws-gpu/musdb-wide-run/prepared "
               "data/stem-fission/musdb-wide-run/results --output=data/stem-fission/musdb-wide-run/scores",
               "Score the wide run"),
              ("harmonic stem-fission compare-musdb data/stem-fission/musdb-wide-run/sam-scores "
               "data/stem-fission/musdb-wide-run/scores", "Compare it with SAM")),
    see_also=("harmonic sam",),
)


ROOT = Command(
    NAME, "Offline music analysis, source separation and visual playback",
    usage=("harmonic COMMAND [switches] [ARGUMENTS]",),
    description="Analyze a local recording into a sample-aligned feature bundle, separate it with SAM Audio "
                "on a GPU host, and play it back with graphs and projectM presets.",
    commands=(ANALYZE, CATALOG, PLAY, LYRICS, SAM, STEM_FISSION, WEB, PLAYER, PRESETS, CALIBRATE, HELP_COMMAND, COMPLETION,
              MANPAGE),
    switches=GLOBAL_SWITCHES,
    environment=(("NO_COLOR", "Turn colors off"),
                 ("CLICOLOR_FORCE", "Color help even when it is piped (1)")),
    examples=((f"harmonic analyze {TRACK} --output=data/analysis/billie-jean-new", "Analyze a recording"),
              ("harmonic play billie jean", "Play a catalog recording with its feature graphs"),
              ("harmonic catalog list", "Show the recordings in the local catalog"),
              ("harmonic web serve", "Serve the web interface on http://127.0.0.1:8888/")),
)


def _assign_paths(command: Command, parent: tuple[str, ...] = ()) -> None:
    command.path = (*parent, command.name)
    for child in command.commands:
        _assign_paths(child, command.path)


_assign_paths(ROOT)

TOPICS = {topic.name: topic for topic in (
    Topic("combined", "Player view: the preset with the feature graphs over it",
          (f"harmonic player BUNDLE --preset=FILE --view=combined",),
          "The default view when a preset is given. V switches views while playing.",
          ((f"harmonic player {BUNDLE} --preset {PRESET} --view=combined", "Graphs over the preset"),)),
    Topic("preset", "Player view: the preset alone, without graphs",
          ("harmonic player BUNDLE --preset=FILE --view=preset",),
          "Shows only the projectM preset. It needs --preset; V switches views while playing.",
          ((f"harmonic player {BUNDLE} --preset {PRESET} --view=preset", "Only the preset"),)),
    Topic("graphs", "Player view: the feature graphs alone",
          ("harmonic player BUNDLE --view=graphs",),
          "The default without a preset: spectrum, RMS, peak and onset graphs, and source graphs when the "
          "bundle has SAM features.",
          ((f"harmonic player {BUNDLE} --view=graphs", "Only the graphs"),)),
    Topic("controls", "Player view: the scene controls with their curves",
          ("harmonic player BUNDLE --view=controls",),
          "Six smoothed 0..1 controls computed from the bundle: energy, pulse (drum hits), bass, voice, "
          "brightness and intensity, each with its curve from 6 s before to 4 s after now. Vocals and drums "
          "come from the presence-gated SAM streams, bass from its raw level; a mix-only bundle uses mix "
          "features and shows voice as unknown. V cycles to it while playing.",
          ((f"harmonic player {BUNDLE} --view=controls", "Watch the controls while playing"),)),
    *(Topic(name, f"Backdrop palette: {description}",
            (f"harmonic player BUNDLE --palette={name}",),
            "The palette colors the backdrop behind the graphs and the controls view. Without --palette "
            "each recording gets one from its overall tonal brightness and loudness (a stand-in for mood "
            "until a tagger exists); P cycles the palettes while playing.",
            ((f"harmonic player {BUNDLE} --palette={name}", f"Play with the {name} palette"),))
      for name, description in (("ember", "warm red and orange, for bright, loud recordings"),
                                ("tide", "deep blue, for dark, quiet recordings"),
                                ("dusk", "violet and rose, for dark, loud recordings"),
                                ("moss", "green, for bright, quiet recordings"),
                                ("slate", "neutral gray-blue, for everything in between"))),
    Topic("targets", "Source graphs show what SAM separated for each prompt",
          ("harmonic player BUNDLE --sources=targets",),
          "The default source mode: each graph is the separated target of one prompt (vocals, drums, bass). "
          "R switches between targets and residuals while playing.",
          (("harmonic player data/analysis/billie-jean-sources-v0.11.0 --sources=targets", "The separated sources"),)),
    Topic("residuals", "Source graphs show what remained after each prompt",
          ("harmonic player BUNDLE --sources=residuals",),
          "Each graph is the mix with one prompt's target taken out. R switches back to targets while playing.",
          (("harmonic player data/analysis/billie-jean-sources-v0.11.0 --sources=residuals",
            "What remained after each prompt"),)),
    Topic("mix", "Benchmark case: the vocal and accompaniment stems mixed",
          ("harmonic sam benchmark-vocals JOB RESULT --case=mix",),
          "The vocal prompt runs on the mixed stems; the score shows how much of each stem the target holds.",
          (("harmonic sam benchmark-vocals data/sam-jobs/vocal-benchmark/mix data/sam-results/vocal-benchmark/mix "
            "--case=mix", "Score the mixed case"),)),
    Topic("vocal-only", "Benchmark case: the vocal stem alone",
          ("harmonic sam benchmark-vocals JOB RESULT --case=vocal-only",),
          "The vocal prompt runs on the vocal stem alone: the target should keep all of it.",
          (("harmonic sam benchmark-vocals data/sam-jobs/vocal-benchmark/vocal-only "
            "data/sam-results/vocal-benchmark/vocal-only --case=vocal-only", "Score the vocal-only case"),)),
    Topic("accompaniment-only", "Benchmark case: the accompaniment stem alone",
          ("harmonic sam benchmark-vocals JOB RESULT --case=accompaniment-only",),
          "The vocal prompt runs where there is no voice: the target should stay below --absent-limit.",
          (("harmonic sam benchmark-vocals data/sam-jobs/vocal-benchmark/accompaniment-only "
            "data/sam-results/vocal-benchmark/accompaniment-only --case=accompaniment-only",
            "Score the accompaniment-only case"),)),
    Topic("vocals", f"Default SAM target: \"{DEFAULT_TARGETS['vocals']}\"",
          ("harmonic sam prepare AUDIO --output=DIR --target='vocals=DESCRIPTION'",),
          "One of the default prompts of prepare and prepare-song. A --target replaces all three defaults.",
          ((f"harmonic sam prepare {TRACK} --output=data/sam-jobs/vocals-only --target='vocals=singing voice'",
            "A job with only the vocal prompt"),)),
    Topic("drums", f"Default SAM target: \"{DEFAULT_TARGETS['drums']}\"",
          ("harmonic sam prepare AUDIO --output=DIR --target='drums=DESCRIPTION'",),
          "One of the default prompts of prepare and prepare-song. A --target replaces all three defaults.",
          ((f"harmonic sam prepare {TRACK} --output=data/sam-jobs/drums-only --target='drums=drums playing'",
            "A job with only the drum prompt"),)),
    Topic("bass", f"Default SAM target: \"{DEFAULT_TARGETS['bass']}\"",
          ("harmonic sam prepare AUDIO --output=DIR --target='bass=DESCRIPTION'",),
          "One of the default prompts of prepare and prepare-song. A --target replaces all three defaults.",
          ((f"harmonic sam overlap-bleed {SONG_PLAN} data/sam-runs/billie-jean --target=bass",
            "Bass disagreement in each chunk overlap"),)),
    *(Topic(name, f"Preset GPU tier: {summary}",
            (f"harmonic presets list --tier={name}",),
            f"{detail} A preset's cost is the larger of its GPU and CPU p95 at 1920x1080, measured by "
            "harmonic presets budget.",
            ((f"harmonic presets list --tier={name}", f"List the {name} presets"),))
      for name, summary, detail in (
          ("fits", "8 ms a frame or less", "Within the budget: room left in a 60 Hz frame for the graphs, "
                                           "the backdrop and the compositor."),
          ("heavy", "over 8 ms, up to 14 ms", "Usable in the preset-only view; with the graphs it may miss "
                                              "frames."),
          ("over", "more than 14 ms a frame", "Excluded: it cannot hold 60 Hz with the rest of the player."),
          ("failed", "did not load, render or finish", "Unreadable, failed to load or render, or it crashed "
                                                       "or hung the checker. A dark last frame is not a "
                                                       "failure: many presets fade in slowly."))),
    Topic("auto", "Web access token: a new random one each time the server starts",
          ("harmonic web serve --token=auto",),
          "harmonic web serve makes a random URL-safe token and prints the URLs that carry it. Opening one "
          "sets a cookie, so the browser needs the token only once per server start.",
          (("harmonic web serve --host=0.0.0.0 --token=auto", "Serve on the LAN behind a fresh token"),)),
    Topic("zsh", "Print the zsh completion script",
          ("harmonic completion zsh",),
          "A #compdef function for zsh, with subcommands and switches in separate groups.",
          (("harmonic completion zsh > ~/.local/share/zsh/site-functions/_harmonic", "Install it"),)),
    Topic("bash", "Print the bash completion script",
          ("harmonic completion bash",),
          "A complete -F function for bash 4 or later.",
          (("harmonic completion bash > ~/.local/share/bash-completion/completions/harmonic", "Install it"),)),
)}


def resolve(words: list[str]) -> tuple[Command, int]:
    """The deepest command named by the leading words, and how many words named it.

    Switch words, and the value after a switch that takes one, are passed over, so
    `harmonic catalog --database x import -h` finds `catalog import`.
    """
    command, used, index = ROOT, 0, 0
    while index < len(words):
        word = words[index]
        if word == "--":
            break
        if word.startswith("-"):
            name = word.split("=", 1)[0]
            switch = next((item for item in command.switches if name in (item.long, item.short)), None)
            index += 2 if switch and switch.value and "=" not in word else 1
            continue
        child = command.child(word)
        if child is None:
            if command.arguments or command is ROOT:
                break
            index += 1
            continue
        command, used = child, index + 1
        index += 1
    return command, used


def find(path: str) -> Command | None:
    words = path.split()
    command = ROOT
    for word in words[1:] if words and words[0] == NAME else words:
        command = command.child(word)
        if command is None:
            return None
    return command


def build_parser(command: Command, inherited: frozenset[str] = frozenset()):
    """An argparse parser for a command (help and version are handled before parsing)."""
    import argparse
    from pathlib import Path

    types = {"str": str, "path": Path, "float": float, "int": int}

    def add(parser, command: Command, inherited: frozenset[str]):
        for switch in command.switches:
            if switch in GLOBAL_SWITCHES:
                continue
            names = [name for name in (switch.short, switch.long) if name]
            options = {"dest": switch.dest}
            if not switch.value:
                options["action"] = "store_true"
            else:
                options.update(type=types[switch.type], metavar=switch.value, required=switch.required)
                if switch.repeat:
                    options["action"] = "append"
                if switch.choices:
                    options["choices"] = switch.choices
                if switch.default is not None:
                    options["default"] = types[switch.type](switch.default)
            if switch.dest in inherited:
                options["default"] = argparse.SUPPRESS
            parser.add_argument(*names, **options)
        for argument in command.arguments:
            options = {"type": types[argument.type], "metavar": argument.name}
            if argument.many:
                options["nargs"] = "*" if argument.optional else "+"
            elif argument.optional:
                options["nargs"] = "?"
            if argument.choices:
                options["choices"] = argument.choices
            parser.add_argument(argument.target, **options)
        if command.commands:
            own = inherited | {switch.dest for switch in command.switches}
            children = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
            for child in command.commands:
                add(children.add_parser(child.name, add_help=False, allow_abbrev=False,
                                        prog=child.full_name), child, own)

    parser = argparse.ArgumentParser(prog=command.full_name, add_help=False, allow_abbrev=False)
    add(parser, command, inherited)
    return parser
