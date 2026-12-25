# Review
Supercut writes a packet for each reviewer, records what the reviewer flags, and keeps the maker's answer to every flag. A render is approved, and can be exported, once every review its setup asks for has passed.

Reviewers are fresh read-only subagents run by the MCP client. The maker hands one the packet's `prompt.md` and records the reply. Each prompt says what is playing, with the roadmap, and asks only how it sounds and flows. A mashup with patterns has a Sampled column in its roadmap, naming what is sampled and from which song. Past the plan, the roadmap is held to what is placed: a song a section names that does not play there is marked, and an Also playing column lists parts from any other song, backing vocals included. It never asks which song a sound comes from, since the roadmap already says and the models guess wrong.

## Setups
The project's `setup` picks which reviews are required before approval. It defaults to `listen`.

| Setup | Reviews |
| --- | --- |
| `none` | None |
| `listen` | Listen on each full render |
| `full` | Structure on the plan, then structure and listen on each full render |

In `full`, the plan is reviewed before any audio, and render refuses, auditions included, until that review has passed for the plan as it stands. Changing the songs, sections, tone, title or length is a new plan. Changing placements is not. Existing projects with numeric setups 1 to 5 still load (1 maps to `none`, 2 and 3 to `listen`, 4 and 5 to `full`).

## Packets
`supercut review packet project.json <render> listen|structure` writes the packet to `reviews/<render>/<kind>/`. Use `plan` in place of a render for the structure review before any audio. Supercut refuses a packet for a render the project has changed since, so render again first.

| Kind | Holds |
| --- | --- |
| Listen | The master in chunks of about 55 seconds, the measured spots each as a clip, and loudness |
| Structure | The roadmap, lint's findings with their reasons and, once there is a render, each section's level per stem |

The measured spots are where QA found something worth hearing.

| Spot | Found by |
| --- | --- |
| A downbeat away from the bars around it | `pcmusic.qa.grid_jumps`. Each section holds its own steady offset, so only a jump counts |
| A weak join | A section start or a beat splice whose downbeat is over 4 dB under the downbeats around it |
| An empty bed | A vocal with no drums under it |
| Dead air | Half a second or more of near silence inside the mashup |

| Option | What |
| --- | --- |
| `--spot <bar>` | Clips a bar for the listener, with each source stem under it as it is before processing, or the one-shot a pattern plays, to tell a separation artifact from a mix problem |
| `--against <render>` | Adds an A/B pair at each flag accepted in that render's listen review, so the listener says whether it is fixed. When bars were added or cut in between, each clip is cut where that part now plays |
| `--instrumental` | Adds chunks of Drums, Bass and Other alone, before mastering |
| `--fixes-only` | Leaves out the master's chunks, for a quick pass over the fixes. It asks nothing about pacing, and does not count towards approval |

A tone of `deadpan` asks whether the bookend jokes land, and `collision` asks of each answered clash whether it does.

## Flags
`supercut review record project.json <render> <kind> reply.md --reviewer <model>` stores the reply in `review.json`. The reply ends with a JSON block, `{"verdict", "flags": [{"time" or "bars", "priority", "issue", "fix"}]}`, as the prompt asks. Each flag is numbered `F1`, `F2` and so on, and placed in both bars and time.

Answer every flag with `supercut review answer project.json <render> <kind> F2 accept|reject --why "..."`. Accept a flag to fix it in the next render, and reject it when it is wrong or deliberate. The reason is required either way.

`supercut review status project.json [render]` lists what the setup needs and where each review stands.

## Approval
`supercut approve project.json <render>` sets the project's `approved` once every review the setup asks for is recorded, every flag answered and none accepted. The listen review must be of the whole master. A render with an accepted flag is never approved: render the fix, and review the new render `--against` the old one. Approving changes no audio, so the render stays current for export.
