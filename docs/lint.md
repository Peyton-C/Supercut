# Lint
Supercut lints a project before it renders. The rules hold the arrangement to one owner at a time and to blocks long enough to pay off, since a maker with no reviewer switches songs too often and stacks parts that fight. Errors block the render. A warning stays open until the placement, pattern or section it names carries a `why`, and the answered ones stay in the report and in the roadmap, so reviewers see every rule break.

Lint works from each stem's role, never its bus or its filters, so a high-passed copy of a hook is still a hook. A clash only counts past half a bar of overlap, which leaves room for pickups and tails. Sends to the throw buses and parts on Backing never clash.

A pattern is a part like a placement, with the song and role its instrument was cut from, so a sampled bass clashes with the other song's bass. It counts for all its bars, however few its hits, so split one that stops to make room. Its level is its loudest hit's.

## Rules
| Rule | Level | When |
| --- | --- | --- |
| `no-roadmap`, `gap`, `overlap` | Error | No sections, or sections that leave a gap or overlap |
| `low-end-clash` | Error | Two songs' low end at once |
| `vocal-clash` | Error | Two songs' lead vocals at once |
| `hook-clash` | Error | Two songs' hooks or lead instruments at once |
| `layer` | Warning | A groove, hook or pad from the song that does not own the section's instrumental, unless high-passed to 250 Hz and 4 dB under the owner |
| `owner` | Warning | A vocal or low end from a song other than the section's owner, or any drums, hook or pad in a section that names no instrumental |
| `absent` | Warning | A section names a song for its vocal or instrumental, and that song does not play it there. Checked once anything is placed |
| `unplanned` | Warning | A placement or pattern with more than half a bar outside every section |
| `short-block` | Warning | A song holds the vocal or the instrumental for under 16 bars, away from the first and last sections |
| `fakeout` | Warning | One song plays alone for over 16 bars before the other is heard |
| `third-song` | Warning | More than two songs not marked as cameos. Answer it with `lint.third_song_why` |
| `cameo` | Warning | A cameo over 3 s, or under `deadpan` any cameo outside the first and last 8 bars |
| `runtime` | Warning | Outside the allowed runtime window, scaled from the core sources' lengths (from their analysis JSON or audio files, or 2:30 to 3:30 when none are on disk). Answer it with `lint.runtime_why` |
| `busy` | Warning | More than 6 cuts under a bar long in an 8-bar stretch, repeats expanded, a hit cut from several stems at once counting as one |

## Tone
`serious` and `deadpan` hold the clashes as errors. `collision` is for mashups where the clash is the joke: clashes become warnings, each answered by its own `why`, and the listener is asked whether it lands.

## Thresholds
Each is a field of the project's `lint` object: `overlap_bars`, `block_bars`, `layer_highpass_hz`, `layer_under_db`, `cameo_seconds`, `fakeout_bars`, `runtime` as `[low, high]` seconds, `busy_per_8` and `bookend_bars`. The busy limit is a first guess and will move as more mashups are built with it.
