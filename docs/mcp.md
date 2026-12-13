# MCP server
`supercut mcp` runs Supercut as a Model Context Protocol server over stdin and stdout, for the maker in opencode-audio. The reviewers are opencode-audio subagents, and Supercut ships one for each kind of review.

## Setup
Add the server to opencode-audio's config, in the workspace's `opencode.json` or the global one, with the path of your Supercut checkout. `opencode/opencode.json` in this repo has the same block.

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

`--project` keeps the server in the workspace, so a project path the maker gives is read from there.

Then link the reviewers into opencode-audio's agents folder, the workspace's `.opencode/agents/` or `~/.config/opencode/agents/`.

```sh
ln -s /path/to/Supercut/opencode/agents/supercut-*.md ~/.config/opencode/agents/
```

| Agent | Model | Reviews |
| --- | --- | --- |
| `supercut-listener-carbon` | Gemini 4 Carbon | Listen packets. The best ears with Neon, and the default |
| `supercut-listener-neon` | Gemini 4 Neon | Listen packets |
| `supercut-listener-argon` | Gemini 4 Argon, on opencode Go | Listen packets. Cheaper, for a pass over a few fixes |
| `supercut-listener-hydrogen` | Gemini 4 Hydrogen | Listen packets. The weakest ears of the four |
| `supercut-structure-opus` | Opus 5.5 | Structure packets, from the roadmap, lint and energy. The default |
| `supercut-structure-astra` | GPT 6.2 Astra | Structure packets |

A listener hears each chunk through the read tool, which sends it to the model. Every agent can read files and nothing else. Name the reviewer in the brief, "listen with Argon", and the maker hands the packet to it; otherwise it uses the default.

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
| `review_packet` | Makes a reviewer's packet and says which agent to hand it to |
| `record_review` | Stores a reviewer's reply and numbers its flags |
| `answer_flag` | Accepts or rejects a flag, with the reason |
| `review_status` | What the setup needs and where each review stands |
| `approve` | Approves a render once its reviews pass |
| `export` | Writes an approved render's deliverables |

A call with an argument its tool does not take is refused, and the error lists the ones it does take. Calls on one project run one at a time, so two renders never write into one folder.

The server writes each call's size and time to stderr, which opencode-audio keeps in its log. A tool's reply stays in the maker's context, so the size is what a call costs.

## Prompt
`make_mashup` sets out the steps from plan to export for the project's setup, with the review steps the setup needs. It takes the project's path and an optional brief.

The first step has the maker read [craft.md](craft.md) and [project.md](project.md), by their full paths in your checkout. Allow opencode-audio to read that folder if it asks. Say where your stems are in the brief.
