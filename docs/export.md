# Export
`supercut export project.json v3` writes a render's deliverables to the music folder, `~/Music` unless `--music` or `SUPERCUT_MUSIC` says otherwise. Only export writes there, so a render never overwrites a finished mashup.

| File | What |
| --- | --- |
| `<title> (Mashup).wav` | The master, 24-bit |
| `<title> (Mashup).mp3` | The master at 320 kbps, tagged in ID3v2.3 with title, artist, album, year, genre, `TBPM` and `TKEY` |
| `Mashup Stems/<title> (Mashup)/` | `Mix.wav`, the master at 24 bits, and `Drums.wav`, `Bass.wav`, `Other.wav` and `Vocals.wav` in 32-bit float |
| `Stereo Stems/Mashups/<title> (Mashup).stem.mp4` | Optional NI stem file, made by [bejeweled](https://github.com/Peyton-C/bejeweled) from those five when installed |

## Checks
Export refuses, and writes nothing, unless all of these hold.

| Check | Why |
| --- | --- |
| The project's `approved` names the render | Deliverables wait for the review to pass, and `supercut approve` sets it |
| The render is full and mastered, and the project still renders the same | A render of an older project, or an audition, never ships. Approving, tagging and the setup change no audio, so they do not count as changes |
| `export.key` is set | pcmusic finds under 80% of keys right, and a wrong `TKEY` misleads every DJ program that reads it |
| No deliverable is there yet | Pass `--replace` to write over them |
| The stems sum to the master within 0.1 LU, with no lag | The stems are locked to the master by `pcmusic.master.lock_stems`, so muting one on a deck never jumps the level |

Everything is made and checked in the render's folder first, including `bejeweled info` on the stem file when built, and copied into the music folder last. The report goes in `export.json` beside the render.

## Tags
The project's `export` object sets them.

| Field | Default |
| --- | --- |
| `key` | None, it must be given: `Dbm`, `C#`, `8A` |
| `artist` | The project's `artist`, or the core songs' artists deduplicated and joined with `&` |
| `album` | Mashups |
| `year` | This year |
| `genre` | Mashup |
| `filename` | Optional file name override on disk |

The title tag is the project's `title` with ` (Mashup)` after it, untouched so characters such as `*`, `?` and `/` stay in the tags. File names on disk replace `/ \ : * ? " < > |` with `_` so deliverables copy cleanly to FAT32 and exFAT DJ drives. The BPM is the mashup grid's.

## bejeweled
[bejeweled](https://github.com/Peyton-C/bejeweled) is optional and runs in its own environment, so Supercut needs none of its dependencies. Supercut finds its checkout beside its own or at `SUPERCUT_BEJEWELED`; without it, or with `--no-stem-file`, export writes the WAV, MP3 and locked stems alone. bejeweled's config sets the stem file's codec and colours, and its comment reads `bejeweled <version> | source: supercut`.
