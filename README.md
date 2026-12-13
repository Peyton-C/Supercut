# Supercut
The Supercut of us

Supercut makes mashups with a model at the wheel. The model writes the mashup as data, a roadmap of sections and the bars of each song's stems placed on one grid, and Supercut checks it against the craft rules, renders it and masters it. The audio work itself is [pcmusic](https://github.com/Peyton-C/pcmusic_libs)'s.

## Install
Supercut needs Python 3.11 or newer, uv, and pcmusic checked out beside it as `../pcmusic_libs`. Rendering needs FFmpeg, and a source at another tempo or key needs rubberband, both from Homebrew. Exporting needs bejeweled checked out beside Supercut, or `SUPERCUT_BEJEWELED` set to it.

```
uv sync
uv run pytest
```

## opencode-audio
Supercut runs in opencode-audio. Add its MCP server to `opencode.json`, with the path of this checkout:

```json
{"mcp": {"servers": {"supercut": {"type": "local", "command": ["uv", "run", "--project", "/path/to/Supercut", "--quiet", "supercut", "mcp"]}}}}
```

Link the reviewer subagents, one per model, into opencode-audio's agents folder:

```sh
ln -s /path/to/Supercut/opencode/agents/supercut-*.md ~/.config/opencode/agents/
```

For a first mashup, start a session with Gemini 4 Neon as the maker, run the `make_mashup` prompt with the path of a new project file and a brief naming the two songs, and follow it. [docs/mcp.md](docs/mcp.md) has the tools and the reviewers' models.

## Command line
The same steps by hand:

```
uv run supercut new mashup/project.json --title "Alpha x Beta" --song a=Alpha --song b=Beta --bpm 120
uv run supercut check mashup/project.json
uv run supercut roadmap mashup/project.json
uv run supercut render mashup/project.json v1
uv run supercut render mashup/project.json a1 --start 17 --end 25
uv run supercut review packet mashup/project.json v1 listen
uv run supercut review record mashup/project.json v1 listen reply.md --reviewer gemini-4-neon
uv run supercut review answer mashup/project.json v1 listen F1 reject --why "the stutter is the source's"
uv run supercut approve mashup/project.json v1
uv run supercut export mashup/project.json v1
```

`check` prints lint's findings and fails on an error, `roadmap` prints the sections as a table, `render` writes the premaster, the four stems, the master and a report under `renders/`, `review` writes a reviewer's packet and keeps their flags and your answers, `approve` approves a render once its reviews pass, and `export` writes an approved render's deliverables to the music folder.

| Doc | What |
| --- | --- |
| [docs/mcp.md](docs/mcp.md) | The MCP server, its tools and the reviewer subagents |
| [docs/craft.md](docs/craft.md) | What makes a mashup work: stems, pairing, tempo, key, structure and levels |
| [docs/project.md](docs/project.md) | The project file: songs, sources, sections, placements, sampled patterns, windows |
| [docs/lint.md](docs/lint.md) | The rules a project is checked against |
| [docs/review.md](docs/review.md) | The setups, the reviewers' packets, flags and approval |
| [docs/export.md](docs/export.md) | The deliverables, and what an export checks first |
