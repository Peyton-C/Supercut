# Working in this repo

## Naming
The project is written `Supercut`, capitalised, in prose, headings, code comments and commit messages. `supercut` is the form for identifiers where convention is lowercase: the Python package, the command and the MCP server name.

The Lorde song of the same name is where the project gets its name. Where both could be meant, say "the song", so it never reads as the project.

A mashup is named `<A> x <B>`, with a lowercase x, the way its deliverables are titled.

Other software is written as its makers write it: `T3 Code`, `Antigravity`, `Codex`, `opencode`, `opencode-audio`, `FFmpeg`, `rubberband`, `Gemini 4`. The sibling projects are `pcmusic`, `bejeweled`, `Blank Space`, `Crystalize`, `pink diamond`, `Rhinestone Heart`, `Red Wine Supernova`, `Track 10` and `QEngine`, each written as its own AGENTS.md says.

## What goes where
`README.md` is what someone needs to install Supercut, wire up its MCP server and make a first mashup, nothing more. It does not carry the depth.

`docs/`, when it exists, holds one file per subject, and those files own it: the project file, the roadmap and lint, the review loop, deliverables. A doc should stand on its own rather than assume the reader came through another one.

Technical detail is welcome in `docs/`, more so than in the README. The project file's fields, the lint rules and how a review prompt is built belong there.

That is mechanism, not evidence, and the distinction matters. That reviewers are never asked which song a sound comes from is mechanism and can be documented. The review where two models credited the beat to the song the lyrics came from is evidence, and stays out under the rule below.

`notes/` holds `MASHUP_NOTES.md`, the guide written for the agents before Supercut existed, and the pre-Supercut scripts, and is not tracked. Together they are the record of what Supercut must do, not code to import. Once something in them is decided and built, it moves into `docs/` or this file.

## Documentation voice
The house style is pink diamond's, the same as bejeweled's, pcmusic's and Red Wine Supernova's. The docs follow it, and a new one should too.

**Be short.** Roughly half the length of a first draft. State what Supercut does and, if it is not obvious, why. Then stop.

**Cut the evidence, keep the consequence.** The test is whether it changes what the reader does. Measurements, worked examples and the reasoning that justifies a decision come out. A caveat that would change someone's choice stays in, even when it is unflattering.

**Name the tool as the subject.** "Supercut renders...", "the linter blocks...", "the listener hears...". Prefer that to passive voice or an abstract subject.

**Address the reader directly** for anything they do: "pick the pair", "set the tone". A reference section is mostly descriptive and will barely use it, which is fine, do not manufacture instructions to satisfy the rule.

**Use a table for any fixed set a reader might look up**: placement fields, lint rules, roles, setups, deliverables. Prose gets trimmed; tables do not.

### Mechanics
- No hard wrapping. One long line per paragraph, however wide it runs.
- No blank line between a heading and the text under it.
- Commas where a dash would be tempting. No em-dashes.
- No bold or italics in prose. Emphasis comes from sentence structure.
- Headings are short noun phrases: "Roadmap", "Lint", "Deliverables".

### Common corrections
Drafts written without this file in mind tend to need the same fixes: they run about twice the necessary length, wrap lines, lean on em-dashes for asides, and explain the reasoning behind a decision where stating the decision would do.

Once a doc has been rewritten to this style, it is right where it contradicts this file, and this file should be updated.

## Code
Supercut is an agent-driven mashup tool. The model works through Supercut's tools, and Supercut works through pcmusic.

```
MCP client              Supercut MCP server          pcmusic
maker, reviewers  ->    project file, roadmap,  ->   grid, analysis, arrange,
(subagents)             lint, review, export         mix chain, master, QA, stems
```

Supercut keeps only what is specific to mashups. Generic audio work lives in pcmusic, so a fix there improves every sibling. Before writing analysis or DSP here, check pcmusic's README; a gap another project could use is added to pcmusic, not Supercut.

| Supercut | pcmusic |
| --- | --- |
| The project file and its arrangement data | Grids, analysis, key, the energy map |
| The roadmap, lint by role, and tone | Stretch, DSP, rendering an arrangement, the mix chain |
| Reviewer prompts and the review loop | The master chain, loudness and grid QA, listening chunks |
| Deliverable paths and bejeweled packaging | The stem catalog, pairs, source markers, stem files |
| The MCP server | MIDI, transcription, drums and the sampler |

| Path | Owns |
| --- | --- |
| `src/supercut/project.py` | The project file: parsing, validation with each problem's path, and saving a placement a line |
| `src/supercut/lint.py` | The craft rules, by role |
| `src/supercut/roadmap.py` | The roadmap table for reviewers |
| `src/supercut/render.py` | Sources loaded, placed through `pcmusic.arrange`, mixed and mastered into `renders/` |
| `src/supercut/review.py` | Reviewer packets, their flags, the maker's answers, and approval by setup |
| `src/supercut/export.py` | An approved render's deliverables, its stem file made by bejeweled in its own environment |
| `src/supercut/cli.py` | The `supercut` command |
| `src/supercut/mcp.py` | The MCP server the maker uses, spoken by hand over stdio as Crystalize does |
| `opencode/` | Optional reviewer subagents and config block for opencode and opencode-audio |

Supercut adds pcmusic as an editable path dependency, `uv add --editable ../pcmusic_libs`, with the `grid` extra when it tracks beats. bejeweled writes the `.stem.mp4`, and the two share pcmusic's `StemSet`.

The arrangement is data, not code. The maker edits entries in the project file and Supercut renders them, so a change never means regenerating a build script. Units are explicit in the data: dB, ms, bars or beats. Analysis results are cached in the project file and never retyped as constants. Each mashup gets its own project folder, with paths relative to it.

Bars count from 1 and beats from 0, the same as pcmusic. Beat 0 is the first downbeat and starts bar 1, the pickup before it is bar 0, and both may be fractional.

The maker writes the whole roadmap before any audio is rendered, and it must pass lint first. Lint errors block the render. A warning stays open until its placement carries a `why`.

Reviewers are always told what is playing and asked only how it sounds and flows. Never ask one which song a sound comes from: the arrangement data knows, and the models guess wrong.

Deliverables are written only by export, after the review loop has passed. A render never writes into the music library.

Supercut is an MCP server and CLI, not a harness. The maker reaches Supercut through its MCP server and the MCP client runs the reviewers as fresh subagents, with an audio-capable file reader for listen reviews (such as Antigravity or Codex in T3 Code, Codex directly, opencode or opencode-audio). Do not add a wrapper, a custom agent loop or ACP support without asking.

Python, managed with uv. Tests run with `uv run pytest`. The first acceptance test is rebuilding a finished mashup from data and comparing it with the shipped render. Nothing replaces listening, so say which mashup and section a change was tried on, and which it was not.

Code comments are the place for the reasoning the docs leave out. Explain why something is done a particular way, especially where the obvious approach fails, and cite the mashup, bar or render that proves it.

## Commits
The user commits their own work. Leave changes in the working tree and suggest the `git add` and `git commit` commands.

Commit messages, when suggested, are short and plain: a subject line in the imperative, then a sentence or two on why, only when the why is not obvious from the diff. No essays, and no restating the diff as a list of touched files.
