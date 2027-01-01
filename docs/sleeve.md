# Lyrics from sleeve: harmonic's half of the contract

Status: **agreed** (owner, 2027-01-01), version 1. Not built yet; see
`TODO.md`, "Fetch lyrics from sleeve".

[sleeve](https://github.com/njhoffman/sleeve) finds synced lyrics for the same
library from several sources (sidecar LRC, embedded tags, LRCLIB, Musixmatch,
NetEase), with word times for most songs and the owner's own picks and
offsets. What its commands print, field by field, with exit codes, is in its
`docs/harmonic.md`. This file is what harmonic makes of it. Either side
changes its own file first, and tells the other.

## The command

`harmonic lyrics fetch RECORDING --from sleeve`, beside `--from lrclib`, which
stays the default and needs no sleeve. `--replace`, `--artist`, `--title`,
`--album` and `--json` mean what they do now; `-n` prints the sleeve command
without running it.

1. Find the audio file: RECORDING itself, or the bundle's `source.path`, else
   a catalog location with the same SHA-256. Its SHA-256 must be the
   recording's. Without the file, say so and stop.
2. Refuse when the lyrics file exists, unless `--replace`, before running sleeve.
3. Run `sleeve lyrics FILE --json`. Pass `-a` and `-t` when the user gave them
   or the file lacks those tags (`recording_names` reads them from an
   `Artist - Title` file name; sleeve does not).
4. With `best.lyrics.synced`, run it again with `--words --json`. The second
   run answers from what the first one stored.

Without sleeve on the PATH, with no lyrics, an instrumental or untimed lyrics,
it reports that and writes nothing. sleeve asks its sources over the network;
harmonic sends nothing itself.

## The mapping to `harmonic.lyrics.v1`

Let `S(ms)` be `ms * 48`, held within 0 and `sample_count`, and `offset` be
sleeve's `offsetMs`.

**`lines`**: each line with a `time` and a text that is not blank.

- `start_sample` is `S(time + offset)`. A line that starts at or past the end
  of the recording is left out, with a warning. An LRC import refuses the
  file for that; here the lyrics were matched by length already.
- `end_sample` is the start of the next line that starts later, blank ones
  included, else `sample_count`. "Later" compares `S(time + offset)`, after
  the offset and the clamp: two lines pushed before 0:00 both start at 0, and
  neither ends the other.
- Lines are in order of `start_sample`, which both readers require. sleeve's
  are in order already, in whole milliseconds; sort them all the same.
- With no line left after the blank and late ones, report that and write
  nothing. `validate` would accept the empty list.

**`words`**, new and optional in each line: the rows whose `line` is that
line's index in sleeve's list, in order.

```json
{"start_sample": 30240, "end_sample": 47184, "timing": "source", "text": "We"}
```

- sleeve has applied the offset to these already: do not add it again.
- A word of no length gets one sample: `start_sample` is at most
  `sample_count - 1`, and `end_sample` at least `start_sample + 1`.
- `timing` is `source` or `estimate`. A scene that needs exact words can leave
  the estimates out.
- Readers check `0 <= start_sample < end_sample <= sample_count` and that
  starts never go back within a line. They do not check words against their
  line's times: where singers overlap, a line's last words start after the
  next line has.
- Files without `words` stay valid, and a harmonic from before ignores them,
  so `kind` stays `harmonic.lyrics.v1`.

**`source`**:

| Field | Value |
| --- | --- |
| `format` | `"sleeve"` |
| `provider`, `id` | `best.provider`, `best.id` |
| `words_from` | `best.wordsFrom`, or null |
| `path` | `sleeve:PROVIDER:ID` |
| `sha256` | of what the first command printed |
| `tags` | `ar`, `ti`, `al` and `length` from `best.track` |
| `offset_ms` | `-offset`. This field is an LRC offset, where plus is sooner; sleeve's plus is later |
| `word_timing` | whether any word's `timing` is `source` |
| `untimed_lines` | lines with a text and no `time` |

`correction` starts at 0. sleeve's offset is in the times already, so it says
only what was corrected here. harmonic never writes back to sleeve.

## Checked

On 2027-01-01, over 21 songs with timed lyrics picked at random from the
library (19 of them with a source's word times): each made a document that
0.41.3's `lyrics.validate` accepts, with words that meet the rules above and
join up to their line's text.

## Later

Words aligned to the separated vocal stem could be timed better than any
source's, and could go back to sleeve as an LRC with word times beside the
audio file. Not part of this version.
