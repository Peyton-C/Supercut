# Project file
A Supercut project is one JSON file per mashup, in a folder of its own. The maker edits its entries and Supercut lints and renders them, so a change is a few lines, never a new build script. Paths in it are relative to its folder unless they start with `/` or `~`.

Supercut writes the file with one placement or section a line, so a diff shows what changed. Start one with `supercut new`.

## Top level
| Field | What |
| --- | --- |
| `schema`, `version` | `supercut.project`, 1. Supercut refuses a version it does not know |
| `title` | `<A> x <B>` |
| `artist` | Optional mashup artist for export tags, before falling back to the core songs' artists |
| `tone` | `serious`, `deadpan` or `collision`, which sets how strict lint is |
| `setup` | `none`, `listen` (default) or `full`. See [review.md](review.md) |
| `grid` | The mashup's own grid, as pcmusic writes one: `bpm`, `beat_zero`, and optionally `tempo_changes` and `markers` |
| `bars` | The mashup's length in bars from bar 1. By default it ends with the last section, placement or pattern |
| `rate` | 44100 by default |
| `songs` | Each song by a short id: `title`, `artist`, and `cameo: true` for anything beyond the core pair |
| `sources` | Stems to place from, below |
| `sections` | The roadmap, below |
| `buses` | The project's own buses, each folding into one of the mix chain's: `{"Rap": "Vocals"}` |
| `placements`, `instruments`, `patterns`, `windows` | The arrangement, below |
| `curve`, `vocal_curve` | Section volume as `[bar, dB]` keyframes, joined in straight lines. The vocal follows `curve` at an exponent of 0.6 and `vocal_curve` on top |
| `mix` | Overrides for `pcmusic.mixchain.Settings` |
| `master` | `target` in LUFS, `ceiling` in dBTP, and overrides for `pcmusic.master.Settings` |
| `lint` | Overrides for lint's thresholds. See [lint.md](lint.md) |
| `export`, `approved` | The deliverables' tags, and the render the review passed. See [export.md](export.md) |

Bars count from 1 and beats from 0, as in pcmusic. Bar 2.75 is the last beat of bar 2, and the pickup before bar 1 is bar 0.

## Sources
A source is a song's stems on its own grid. It is either a stem file or a multitrack folder.

| Field | What |
| --- | --- |
| `song` | The song's id. A source named after its song may leave it out |
| `file` | A `.stem.mp4`. Its streams are its stems, Drums, Bass, Other and Vocals, with Mix |
| `folder`, `stems` | A folder, and each stem as a file name or a list of names summed: `"Main Drums": ["Kick 1.wav", "Snare.wav"]` |
| `grid` or `analysis` | The source's grid inline, or the path of pcmusic's analysis JSON for it |
| `semitones` | A shift for every stem. Vocals keep their formants |
| `roles` | Each stem's role. Drums, Bass, Other and Vocals default to groove, low-end, hook and vocal, and every other stem must say |
| `like` | Another source whose files, grid and roles this one borrows, so a shifted copy is `{"like": "nip", "semitones": -3}` |

A role is `groove`, `low-end`, `hook`, `pad`, `vocal` or `fx`. Lint works from roles, so set them by what a part does. Use `hook` for any lead or melodic instrument, including a 4-stem `Other` slot that carries the song's synths, guitars, keys or chords. Only mark a stem `pad` when it is genuinely a sparse, sustained background texture with no lead melody.

### Samples made elsewhere
A source can be any audio, so a sound Supercut cannot make, such as a syllable stretched and re-pitched for a sentence mix, or text to speech, comes in as a short file of its own:

```json
"syllables": {
  "song": "gecs",
  "folder": "samples",
  "stems": {"eh": "eh.wav", "lf": "lf.wav"},
  "roles": {"eh": "vocal", "lf": "vocal"},
  "grid": {"bpm": 112, "beat_zero": 0}
}
```

Give it the `song` it was cut from, so lint does not count it as a clash with that song's own vocal. Audio from anywhere else gets a song of its own, marked `cameo`. Cut an instrument from each stem, play it with patterns, and gate the line it replaces with a window, the pattern marked `after_windows`.

Bake sounds, not parts. Lint and the reviewers cannot see into a part rendered to one long file, and a change to it means making it again. Keep the script that makes the samples in the project's folder.

## Sections
Write every section before placing anything. Lint blocks a render without them.

| Field | What |
| --- | --- |
| `name` | Intro, Verse 1, Chorus 1 |
| `start`, `bars` | Where it starts and how long it runs. Sections run end to end from bar 1 with no gaps |
| `vocal`, `instrumental` | The song that owns each, or null |
| `purpose` | One line on what the section does, for reviewers |
| `why` | The reason for a rule break the section makes |

## Placements
| Field | What |
| --- | --- |
| `bus` | One of the mix chain's buses, Drums, Bass, Other, Vocals, Backing, Vocal Throws, Other Throws and Drum Throws, or the project's own |
| `source`, `stem` | What to place |
| `at` | The mashup bar it starts on |
| `from`, `bars` | The source bar it is cut from, and how many bars |
| `gain_db` | 0 by default |
| `fade_in_ms`, `fade_out_ms` | Raised-cosine fades, 10 and 15 ms by default |
| `fx` | Effects in order, each with a `type`: `highpass` and `lowpass` (`hz`, optional `order`), `bandpass` (`low`, `high`, optional `order`), `bell` (`hz`, `gain_db`, optional `q`), `shelf` (`hz`, `gain_db`, optional `high` and `slope`), `sweep` (`start_hz`, `end_hz`, optional `order`), `saturate` (`drive_db`), `width` (`mid`, `side`) |
| `gain_curve` | Automation in mashup bars: `{"steps": [[5, 3.2], [13, 1.8]], "smooth_ms": 120}` holds each level from its bar to the next, as section levels are set, and `{"points": [[69, -60], [70, 0]]}` joins dB in straight lines, for a ramp |
| `throw` | A copy to a hall: `{"gain_db": -2, "bars": 0.5}` sends the last half bar. The bus is Vocal Throws for a vocal, Drum Throws for a groove or low end, and Other Throws otherwise, or name one |
| `repeat` | Place the same bars this many times back to back |
| `after_windows` | Place it after the windows, so it plays through a gate |
| `why` | The reason for a rule break, which answers lint's warning |

A source at another tempo or key is stretched to fill exactly the bars given, and the result is cached under `cache/`.

## Instruments
An instrument is a one-shot cut from a source's stem, named in `instruments` and played by patterns: `"kick": {"source": "wham", "stem": "Drums", "at_s": 1.509, "length_ms": 260}`. Cut it where nothing else plays.

| Field | What |
| --- | --- |
| `source`, `stem` | What to cut from. The source's `semitones` apply |
| `at_s`, `length_ms` | Where the sound starts, in seconds into the stem, and how long to keep |
| `gain_db` | 0 by default, the level it has in its song |
| `pitch` | The MIDI note it sounds at, 60 being middle C, needed to play notes, after any `semitones` of the source. A fraction tunes it: 37.62 is 38 cents under D2 |
| `shift` | How notes are reached. `resample`, the default, plays the shot faster or slower, up to 24 semitones, with higher notes shorter. `stretch` keeps its length, up to 2 semitones |
| `fade_in_ms`, `fade_out_ms` | 1 and 28 ms by default |
| `choke` | Whether a hit stops the one before it in its pattern, true by default |
| `fx` | A placement's effects, except `sweep` |

## Patterns
A pattern plays one instrument on the mashup's grid: `{"bus": "Drums", "instrument": "kick", "at": 5, "bars": 1, "repeat": 8, "hits": [0, 1, 2, 3]}`.

| Field | What |
| --- | --- |
| `bus`, `gain_db`, `gain_curve`, `after_windows`, `why` | As a placement's |
| `instrument` | What to play |
| `at`, `bars`, `repeat` | The mashup bar it starts on, its length, and how many times it plays back to back |
| `hits` | Beats from the pattern's start, counted from 0, each a number or `{"beat": 1.5, "gain_db": -6, "pan": 0.3}` |
| `notes` | In place of hits, each `[beat, beats, pitch]` or `{"beat": 0, "beats": 0.5, "pitch": 50, "gain_db": -2, "pan": 0}`. A note stops at its end |

`pan` runs from -1, left, to 1, right. The last hit rings past the pattern's end.

Lint reads a pattern as a part of the song and role its instrument was cut from. The maker finds cuts with the [MCP server](mcp.md)'s `one_shots`.

## Windows
A window is a gain on buses between two mashup bars, to duck or gate them: `{"buses": ["Bass"], "start": 22.22, "end": 22.98, "gain_db": -60, "ramp_ms": 12}`. A window changes what was placed before it, so mark a hit that must play through it `after_windows`.

## Renders
`supercut render project.json v1` writes `renders/v1/`: `premaster.wav`, the four stems that sum to it, `master.wav` at 24 bits, `render.json` with the length, lint's findings and the master's loudness, and `rendered_from.json`, the project as it was, which a later review uses to find where a part has moved. Edit `project.json`, never that copy. Pass `--start` and `--end` to audition a range of bars, which is not mastered unless asked.
