# MCP server
`supercut mcp` runs Supercut as a Model Context Protocol server over stdin and stdout. Any MCP client that edits files, spawns fresh read-only reviewer subagents and sends audio files to a listening model can drive it, including T3 Code (with Antigravity or Codex), Codex and opencode.

## Setup
Register the server with your MCP client using the path of your Supercut checkout:

```sh
uv run --project /path/to/Supercut --quiet supercut mcp
```

`--project` keeps the server in the workspace, so a project path the maker gives is read from there.

### T3 Code
Add the command above as a stdio MCP server in T3 Code. Reviewers need no extra agent files: each packet's `prompt.md` carries its own instructions, so the maker delegates a fresh read-only subagent on the chosen model (Antigravity or Codex for listening, or any provider for structure) and points it at `prompt.md`.

### opencode
Add the server to `opencode.json`, in the workspace or globally, with the path of your Supercut checkout. `opencode/opencode.json` in this repo has the same block:

```json
{
  "mcp": {
    "servers": {
      "supercut": {
        "type": "local",
        "command": ["uv", "run", "--project", "/path/to/Supercut", "--quiet", "supercut", "mcp"]
      }
    }
  }
}
```

Optionally link the pre-configured reviewer subagents into `.opencode/agents/` or `~/.config/opencode/agents/`:

```sh
ln -s /path/to/Supercut/opencode/agents/supercut-*.md ~/.config/opencode/agents/
```

Upstream opencode carries audio on Gemini, OpenAI Responses and Muse. Use `opencode-audio` if you need Chat Completions, Mistral or stricter format checks.

## Reviewers
Supercut works with any audio-capable model for listen reviews and any text model for structure reviews. These are the models tested with it:

| Model | Reviews | opencode agent |
| --- | --- | --- |
| Gemini 4 Carbon | Listen packets. Strong ears with Neon | `supercut-listener-carbon` |
| Gemini 4 Neon | Listen packets | `supercut-listener-neon` |
| Codex | Listen packets, in T3 Code or Codex directly | |
| Gemini 4 Argon | Listen packets. Cheaper, for a pass over a few fixes | `supercut-listener-argon` |
| Gemini 4 Hydrogen | Listen packets. The weakest ears of the four | `supercut-listener-hydrogen` |
| Opus 5.5 | Structure packets, from the roadmap, lint and energy | `supercut-structure-opus` |
| GPT 6.2 Astra | Structure packets | `supercut-structure-astra` |

A listener hears each chunk through its file-reading tool, which sends the audio to the model. Reviewers change no files. Name a model in the brief, "listen with Argon", and the maker hands the packet to it; otherwise it picks a default your client provides.

## Tools
Every tool takes `project`, the project file's path. The maker edits the project file with its own edit tool. The tools do the rest.

| Tool | What |
| --- | --- |
| `new_project` | Starts a project file with its songs, tempo, tone and setup |
| `source` | A source's stems bar by bar on its own grid, each stem's level in dB, to find where its parts fall |
| `one_shots` | Where to cut one-shots from a source's stem, best first, with each one's length, level, pitch and how clear it is of the other stems |
| `check` | Validates and lints the project |
| `roadmap` | The sections as a table |
| `render` | Renders the project, or an audition of some bars, under `renders/` |
| `review_packet` | Makes a reviewer's packet and lists the models to hand it to |
| `record_review` | Stores a reviewer's reply and numbers its flags |
| `answer_flag` | Accepts or rejects a flag, with the reason |
| `review_status` | What the setup needs and where each review stands |
| `approve` | Approves a render once its reviews pass |
| `export` | Writes an approved render's deliverables |

A call with an argument its tool does not take is refused, and the error lists the ones it does take. Calls on one project run one at a time, so two renders never write into one folder.

The server writes each call's size and time to stderr, which the MCP client keeps in its log. A tool's reply stays in the maker's context, so the size is what a call costs.

## Prompt
`make_mashup` sets out the steps from plan to export for the project's setup, with the review steps the setup needs. It takes the project's path and an optional brief.

The first step has the maker read [craft.md](craft.md) and [project.md](project.md), by their full paths in your checkout. Allow the client to read that folder if it asks. Say where your stems are in the brief.
