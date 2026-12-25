"""Supercut as a Model Context Protocol server, over stdin and stdout.

The protocol is spoken by hand, newline-delimited JSON-RPC over stdin and stdout, as
Crystalize and bejeweled do: the tools need a few dozen lines of it.

The maker edits the project file with its own edit tool, since the arrangement is data and
save() writes one placement a line for that. These tools do what an edit cannot: check,
render, measure, review and export. Reviewers are fresh read-only subagents run by the MCP
client; listeners hear a packet's clips through their file-reading tool, so no tool here
sends audio.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from importlib.metadata import version

from . import export as export_
from . import lint as lint_
from . import project as project_
from . import render as render_
from . import review as review_
from . import roadmap as roadmap_

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")

# The maker works in its own folder, so it is given the docs' full paths and reads them with its
# own read tool. --project runs Supercut from its checkout, where docs/ sits beside src/
DOCS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "docs")
CRAFT = os.path.join(DOCS, "craft.md")
FIELDS = os.path.join(DOCS, "project.md")

INSTRUCTIONS = (
    "Supercut makes mashups. A mashup is a project file, JSON, that you edit with your own edit "
    "tool: songs, sources (each song's stems and grid), sections (the roadmap) and placements (bars "
    "of a source's stem placed on the mashup's grid). When a part needs sounds rather than bars, a new "
    "beat from one song's kick or a bass line from one of its notes, sample it: instruments are "
    "one-shots cut from a stem, which one_shots finds, and patterns play them as hits or notes on the "
    "grid: \"instruments\": {\"kick\": {\"source\": \"a\", \"stem\": \"Drums\", \"at_s\": 1.509, "
    "\"length_ms\": 260}} and \"patterns\": [{\"bus\": \"Drums\", \"instrument\": \"kick\", \"at\": 5, "
    "\"bars\": 1, \"repeat\": 8, \"hits\": [0, {\"beat\": 2, \"gain_db\": -3, \"pan\": 0.2}]}], the beats from the "
    "pattern's start. An instrument with a pitch, a MIDI note, plays \"notes\": [[beat, beats, pitch]] in "
    "place of hits. A sound Supercut cannot make, such as a sung syllable stretched and re-pitched for a "
    "sentence mix, or speech, you may make with a script of your own: save each as a short file in the "
    "project's folder with the script beside it, add them as a source whose song is the one they were cut "
    "from, and play them with patterns. Make sounds that way, never whole parts: a part baked to one long "
    "file is one lint and the reviewers cannot see into, and no one can edit. Bars count from 1, beats from 0. Supercut "
    "checks the file against the craft rules, renders it, makes review packets for the reviewer "
    "subagents, and exports the approved render. Write the whole roadmap before rendering, and "
    "make check pass first: errors block a render, and a warning stays open until its placement "
    "or pattern carries a why. Never ask a reviewer which song a sound comes from; the roadmap says. The "
    "make_mashup prompt sets out the steps for the project's setup. "
    f"Before planning a mashup, read {CRAFT}, on choosing stems, tempo, key, structure and levels. "
    f"{FIELDS} has every field of the project file."
)

# Suggested reviewer models, usual defaults first. Any audio-capable or text model the MCP
# client provides works; the brief can name a specific one.
REVIEWERS = {
    "listen": ["gemini-4-carbon", "gemini-4-neon", "codex", "gemini-4-argon"],
    "structure": ["claude-opus-5-5", "gpt-6.2-astra"],
}
LISTENER = ("a fresh read-only subagent on an audio-capable model "
            "(such as Gemini 4 Carbon, Gemini 4 Neon or Codex, as the brief says)")
STRUCTURE = ("a fresh read-only subagent for structure "
             "(such as Opus 5.5 or GPT 6.2 Astra, as the brief says)")

PROJECT = {"type": "string", "description": "The project file's path, absolute or from the workspace"}
TARGET = {"type": "string", "description": "A render's name, such as v2, or plan for the structure review before any audio"}
KIND = {"type": "string", "enum": list(review_.KINDS)}


def _tool(name, description, properties=None, required=("project",)):
    props = {"project": PROJECT, **(properties or {})}
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": props, "required": list(required)}}


TOOLS = [
    _tool("new_project",
          "Start a project file. Fails if one is there. Add sources, sections, placements and patterns to it "
          "with your edit tool afterwards.",
          {"title": {"type": "string", "description": "<A> x <B>, a lowercase x"},
           "songs": {"type": "object", "description": "Song id to {title, artist}, such as {\"fnaf\": {\"title\": \"Five Nights at Freddy's\", \"artist\": \"The Living Tombstone\"}}"},
           "bpm": {"type": "number", "description": "The mashup's tempo"},
           "tone": {"type": "string", "enum": list(project_.TONES)},
           "setup": {"type": "string", "enum": list(project_.SETUPS),
                     "description": "Review mode: none, listen (default), or full"}},
          ("project", "title", "songs", "bpm")),
    _tool("source",
          "One source's stems per bar on its own grid: each bar's start in seconds and each stem's "
          "RMS in dB. A vocal over -35 dB is sung, a stem under -50 dB is silent. Use it to find "
          "where a song's sections, drops and vocal lines fall before placing them.",
          {"source": {"type": "string", "description": "The source's name in the project"},
           "start": {"type": "number", "description": "First bar, default the first"},
           "end": {"type": "number", "description": "Bar to stop before, default the end"}},
          ("project", "source")),
    _tool("one_shots",
          "Where to cut one-shots from a source's stem, best first, one of each sound: for a kick, snare, "
          "hat, bass note or stab to play as an instrument. Returns at_s and length_ms, which go straight "
          "into instruments; the bar; the peak level; clear_db, how far the stem is over the song's other "
          "stems there, higher being cleaner on separated stems; how many dB of its energy is low (under "
          "150 Hz), mid and high (over 2.5 kHz), a kick nearly all low and a hat nearly all high; and the "
          "MIDI pitch it holds, or null. Sparse bars such as an intro cut cleanest, so name a range to look "
          "in if the first cuts are not clear. Audition one in a short pattern before building on it.",
          {"source": {"type": "string", "description": "The source's name in the project"},
           "stem": {"type": "string", "description": "The stem to cut from"},
           "start": {"type": "number", "description": "First source bar to look in, default the first"},
           "end": {"type": "number", "description": "Bar to stop before, default the end"},
           "longest_ms": {"type": "number", "description": "The longest cut, 500 by default"},
           "count": {"type": "integer", "minimum": 1, "description": "How many to return, 12 by default"}},
          ("project", "source", "stem")),
    _tool("check", "Validate and lint the project. Errors block a render; a warning is answered by a why on its placement."),
    _tool("roadmap", "The sections as a table: bars, time, vocal and instrumental song, purpose and the rule breaks answered in each."),
    _tool("render",
          "Render the project, or bars [start, end) of it as an audition, under renders/<name>/. A full "
          "render is mastered and takes about as long as the mashup runs at 4x; an audition is not mastered. "
          "Returns the folder and the report, with loudness.",
          {"name": {"type": "string", "description": "v1, v2 for full renders; a1, a2 for auditions"},
           "start": {"type": "number"}, "end": {"type": "number"},
           "master": {"type": "boolean", "description": "Master an audition, or false to skip mastering a full render"}},
          ("project", "name")),
    _tool("review_packet",
          "Make a reviewer's packet: a prompt.md and the clips it lists. Hand the prompt's path to a "
          "fresh read-only subagent on a listener model for a listen review, or a structure model for a "
          "structure review, and pass its whole reply to record_review.",
          {"target": TARGET, "kind": KIND,
           "against": {"type": "string", "description": "An earlier render; adds A/B clips at each flag accepted in its listen review"},
           "spots": {"type": "array", "items": {"type": "number"}, "description": "Bars to clip, with the raw source stems under each"},
           "instrumental": {"type": "boolean", "description": "Add chunks of the instrumental alone"},
           "fixes_only": {"type": "boolean", "description": "Leave out the whole master, for a quick pass over the fixes and spots. It cannot approve a render: the one you ship needs a listen review of the whole"}},
          ("project", "target", "kind")),
    _tool("record_review",
          "Store a reviewer's reply. Its flags are numbered F1, F2 and so on, each placed in bars and time.",
          {"target": TARGET, "kind": KIND,
           "reply": {"type": "string", "description": "The reviewer's whole reply, ending in its JSON block"},
           "reviewer": {"type": "string", "description": "The model that reviewed, such as gemini-4-neon or claude-opus-5-5"}},
          ("project", "target", "kind", "reply", "reviewer")),
    _tool("answer_flag",
          "Accept a flag, to fix in the next render, or reject it, as wrong or deliberate. The why is required either way.",
          {"target": TARGET, "kind": KIND, "flag": {"type": "string", "description": "F1, F2..."},
           "decision": {"type": "string", "enum": ["accept", "reject"]}, "why": {"type": "string"}},
          ("project", "target", "kind", "flag", "decision", "why")),
    _tool("review_status",
          "The setup, whether the plan passed its review, and with a target, each review it needs and its flags.",
          {"target": TARGET}),
    _tool("approve",
          "Approve a render once every review its setup needs has passed: each recorded, every flag answered, none accepted.",
          {"render": {"type": "string"}}, ("project", "render")),
    _tool("export",
          "Write an approved render's deliverables to the music folder: WAV, MP3, the stems, and the NI stem "
          "file when bejeweled is installed. Needs the project's export.key set. Refuses to write over existing "
          "deliverables unless replace.",
          {"render": {"type": "string"}, "replace": {"type": "boolean"},
           "stem_file": {"type": "boolean", "description": "Build the NI .stem.mp4 via bejeweled when installed; true by default"}},
          ("project", "render")),
]

STEPS = {
    "plan": f"Read {CRAFT}, and {FIELDS} for the project file's fields. Then write the plan: songs, sources and sections, the roadmap, with a purpose for each section. "
            "Use source to see where each song's parts fall. Run check and roadmap until check has no errors.",
    "plan_review": "Make a structure packet for the plan, hand it to " + STRUCTURE + ", record its reply and "
                   "answer every flag. Change the plan for each accepted flag and review the plan again until it passes.",
    "place": "Place the stems: placements, windows, gains and fades. Where a section wants a part no song "
             "plays, or a stem too busy or too dirty to loop, sample it: find cuts with one_shots, name them in "
             "instruments and play them with patterns. A script of your own may make single sounds, such as "
             "syllables for a sentence mix, added as a source; the part they play stays in patterns. Run check until it has no errors and every "
             "warning carries a why. Audition the parts you are unsure of with a short render, start and end set.",
    "render": "Set master.target, then render the whole mashup, v1 first, then v2 and on.",
    "review": "Make a listen packet for the render, hand it to " + LISTENER + ", record its reply and answer every "
              "flag.{structure}",
    "fix": "If you accepted a flag, fix it in the project, render the next version, and make its listen packet "
           "with against set to the last render, so the listener hears each fix. Repeat until a render passes.",
    "finish": "Approve the render that passed. Set export.key in the project, then export it.",
}


def _make_mashup(args: dict) -> str:
    path = os.path.expanduser(args["project"])
    if os.path.exists(path):
        # Read past any problem in the rest of the file: a typo in a placement must not turn a
        # `full` project's steps into those of `listen`, which skip the plan's review
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except ValueError as e:
            raise ValueError(f"{path} is not JSON ({e}); fix it first, since it holds the setup") from None
        setup = project_.normalize_setup(doc.get("setup", "listen") if isinstance(doc, dict) else "listen")
    else:
        setup = project_.normalize_setup(args.get("setup", "listen"), parse_str=True)
    reviews = review_.SETUPS.get(setup, ())
    steps = [STEPS["plan"]]
    if setup in review_.PLAN_FIRST:
        steps.append(STEPS["plan_review"])
    steps += [STEPS["place"], STEPS["render"]]
    if reviews:
        structure = (" Make a structure packet for the render too, hand it to " + STRUCTURE + ", and record "
                     "and answer it the same way.") if "structure" in reviews else ""
        steps += [STEPS["review"].format(structure=structure), STEPS["fix"]]
    steps.append(STEPS["finish"])
    brief = f"\n\nThe brief: {args['brief']}" if args.get("brief") else ""
    return (f"Make the mashup in {path}, setup {setup}.{brief}\n\n"
            + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
            + "\n\nAnswer each flag on its merits: a reviewer is often right about how something sounds and "
              "often wrong about what to do. Never ask one which song a sound comes from.")


PROMPTS = [
    {"name": "make_mashup", "description": "The steps from plan to export, for the project's setup",
     "arguments": [("project", "The project file's path", True), ("brief", "What the mashup should be", False),
                   ("setup", "The setup, when the project file is not there yet", False)],
     "text": _make_mashup},
]


class Server:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self._writing = threading.Lock()
        # One project's tools run one at a time, so two renders never write one folder
        self._locks: dict[str, threading.Lock] = {}
        self._locks_lock = threading.Lock()
        self._calls: list[threading.Thread] = []

    # ------------------------------------------------------------------ protocol

    def run(self) -> int:
        for line in self.reader:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except ValueError:
                self._send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
                continue
            for one in message if isinstance(message, list) else [message]:
                if isinstance(one, dict):
                    self._handle(one)
        for call in self._calls:
            call.join()
        return 0

    def _send(self, message: dict) -> None:
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self._writing:
            self.writer.write(data)
            self.writer.flush()

    def _error(self, id_, code: int, message: str) -> None:
        self._send({"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}})

    def _handle(self, message: dict) -> None:
        method, id_ = message.get("method"), message.get("id")
        raw_params = message.get("params")
        if id_ is None or method is None:
            return
        if raw_params is not None and not isinstance(raw_params, dict):
            return self._error(id_, -32602, "params must be an object")
        params = raw_params or {}
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                      "capabilities": {"tools": {}, "prompts": {}},
                      "serverInfo": {"name": "supercut", "version": version("supercut")},
                      "instructions": INSTRUCTIONS}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "prompts/list":
            result = {"prompts": [{"name": p["name"], "description": p["description"],
                                   "arguments": [{"name": n, "description": d, "required": r}
                                                 for n, d, r in p["arguments"]]} for p in PROMPTS]}
        elif method == "prompts/get":
            prompt = next((p for p in PROMPTS if p["name"] == params.get("name")), None)
            raw_args = params.get("arguments")
            if raw_args is not None and not isinstance(raw_args, dict):
                return self._error(id_, -32602, "prompt arguments must be an object")
            given = {k: v for k, v in (raw_args or {}).items() if v is not None and v != ""}
            missing = next((n for n, _, r in prompt["arguments"] if r and n not in given), None) if prompt else None
            if prompt is None or missing:
                return self._error(id_, -32602, f"{prompt['name']} needs {missing}" if prompt else "unknown prompt")
            try:
                text = prompt["text"](given)
            except ValueError as e:
                return self._error(id_, -32602, str(e))
            result = {"description": prompt["description"],
                      "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
        elif method == "tools/call":
            # On its own thread, so a ping is answered during a render
            call = threading.Thread(target=self._call, args=(id_, params))
            self._calls = [c for c in self._calls if c.is_alive()] + [call]
            call.start()
            return
        else:
            return self._error(id_, -32601, f"unknown method {method}")
        self._send({"jsonrpc": "2.0", "id": id_, "result": result})

    def _call(self, id_, params: dict) -> None:
        name, started = params.get("name"), time.monotonic()
        tool = getattr(self, f"_tool_{name}", None) if isinstance(name, str) else None
        schema = next((t["inputSchema"] for t in TOOLS if t["name"] == name), None)
        if tool is None or schema is None:
            return self._error(id_, -32602, f"unknown tool {name}")
        args = params.get("arguments") if params.get("arguments") is not None else {}
        if not isinstance(args, dict):
            return self._error(id_, -32602, f"{name} arguments must be an object")
        try:
            # Refused rather than ignored: an argument the tool does not take is a misunderstanding
            unknown = sorted(set(args) - set(schema["properties"]))
            if unknown:
                raise ValueError(f"{name} has no argument {', '.join(unknown)}; it takes {', '.join(sorted(schema['properties']))}")
            missing = [k for k in schema["required"] if k not in args]
            if missing:
                raise ValueError(f"{name} needs {', '.join(missing)}")
            with self._lock(args["project"]):
                result = tool(args)
            text, failed = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False), False
        except project_.ProjectError as e:
            text, failed = json.dumps({"problems": e.problems}, ensure_ascii=False), True
        except render_.Blocked as e:
            text, failed = json.dumps({"blocked": [f.to_dict() for f in e.findings]}, ensure_ascii=False), True
        except (render_.Unreviewed, review_.ReviewError, export_.ExportError, ValueError, KeyError, OSError) as e:
            text, failed = (str(e.args[0]) if isinstance(e, KeyError) and e.args else str(e)), True
        except Exception as e:  # a bug in a render should reach the maker, not hang the call
            text, failed = f"{type(e).__name__}: {e}", True
        # A reply stays in the maker's context, so what a session costs is what the tools sent back
        print(f"call {name}: {len(text.encode())} bytes{', failed' if failed else ''}, "
              f"{int((time.monotonic() - started) * 1000)} ms", file=sys.stderr, flush=True)
        self._send({"jsonrpc": "2.0", "id": id_,
                    "result": {"content": [{"type": "text", "text": text}], "isError": failed}})

    def _lock(self, path) -> threading.Lock:
        key = os.path.realpath(os.path.expanduser(str(path)))
        with self._locks_lock:
            return self._locks.setdefault(key, threading.Lock())

    # --------------------------------------------------------------------- tools

    @staticmethod
    def _load(args: dict) -> project_.Project:
        return project_.load(os.path.expanduser(args["project"]))

    def _tool_new_project(self, args: dict) -> dict:
        path = os.path.expanduser(args["project"])
        if os.path.exists(path):
            raise ValueError(f"{path} is there already; edit it")
        songs = args["songs"]
        if not isinstance(songs, dict) or not songs:
            raise ValueError("songs maps each song's id to its title and artist")
        songs = {k: v if isinstance(v, dict) else {"title": str(v)} for k, v in songs.items()}
        if isinstance(args["bpm"], bool) or not isinstance(args["bpm"], (int, float)):
            raise ValueError("bpm must be a number")
        doc = project_.new(args["title"], songs, {"bpm": float(args["bpm"]), "beat_zero": 0.0},
                           tone=args.get("tone") if args.get("tone") is not None else "serious")
        if args.get("setup") is not None:
            doc["setup"] = project_.normalize_setup(args["setup"], parse_str=True)
        # Validate before writing so bad tone, setup or bpm never leaves an unloadable file on disk
        project_.parse(doc, path)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        project_.save(path, doc)
        return {"project": os.path.abspath(path), "setup": doc.get("setup", "listen")}

    @staticmethod
    def _stems(p: project_.Project, name: str, *, include_mix: bool = False):
        """A source with all its stems loaded, for a tool that measures them."""
        source = p.sources.get(name)
        if source is None:
            raise ValueError(f"no source {name}; the project has {', '.join(p.sources)}")
        files = render_._Files(p)
        if source.file:
            found = set(files.stem_file(p.resolve(source.file)))
            # Keep Mix for single-stream files (like a WAV/MP3) or when explicitly asked for
            names = found if (include_mix or len(found) == 1) else (found - {"Mix"})
        else:
            names = set(source.stems)
        loaded = render_.load_source(p, source, files, names)
        return source, loaded, {n: loaded.stems[n] for n in sorted(names)}

    def _tool_one_shots(self, args: dict) -> dict:
        from pcmusic import sampler
        p = self._load(args)
        source, loaded, stems = self._stems(p, args["source"], include_mix=args["stem"] == "Mix")
        if args["stem"] not in stems:
            raise ValueError(f"{source.name} has no stem {args['stem']}; it has {', '.join(stems)}")
        grid = loaded.grid
        start = (args["start"] - 1) * grid.beats_per_bar if args.get("start") is not None else None
        end = (args["end"] - 1) * grid.beats_per_bar if args.get("end") is not None else None
        others = [s for n, s in stems.items() if n != args["stem"] and n != "Mix"]
        longest_ms = args.get("longest_ms")
        count = args.get("count")
        found = sampler.find(stems[args["stem"]], p.rate, grid, start=start, end=end,
                             others=render_._sum(others) if others else None,
                             longest=(1000 * sampler.LONGEST if longest_ms is None else longest_ms) / 1000,
                             count=12 if count is None else count)
        # A shifted source plays its instruments shifted, so the pitch is given as it will sound
        rows = [[f.at, round(f.length * 1000), round(grid.beat_at(f.at) / grid.beats_per_bar + 1, 2), f.level,
                 f.clear, *f.bands, None if f.pitch is None else round(f.pitch + source.semitones, 2)] for f in found]
        return {"source": source.name, "stem": args["stem"], "role": source.role(args["stem"]),
                "columns": ["at_s", "length_ms", "bar", "level_db", "clear_db", "low_db", "mid_db", "high_db", "pitch"],
                "rows": rows}

    def _tool_source(self, args: dict) -> dict:
        from pcmusic import levels
        p = self._load(args)
        source, loaded, stems = self._stems(p, args["source"])
        duration = max(len(s) for s in stems.values()) / p.rate
        table = levels.energy_map(stems, p.rate, loaded.grid, duration)
        lo = -1e9 if args.get("start") is None else args["start"]
        hi = 1e9 if args.get("end") is None else args["end"]
        rows = [[bar, start, *(table["levels"][n][i] for n in stems)]
                for i, (bar, start) in enumerate(zip(table["bars"], table["start"])) if lo <= bar < hi]
        return {"source": source.name, "song": p.songs[source.song].title if source.song in p.songs else source.song,
                "grid": loaded.grid.to_dict(), "seconds": round(duration, 2),
                "roles": {n: source.role(n) for n in stems}, "columns": ["bar", "start", *stems], "rows": rows}

    def _tool_check(self, args: dict) -> dict:
        findings = lint_.lint(self._load(args))
        return {"blocking": len(lint_.blocking(findings)), "findings": lint_.report(findings)}

    def _tool_roadmap(self, args: dict) -> str:
        p = self._load(args)
        return roadmap_.markdown(p, lint_.lint(p))

    def _tool_render(self, args: dict) -> dict:
        master = args.get("master")
        result = render_.render(self._load(args), args["name"], start=args.get("start"), end=args.get("end"),
                                do_master=master)
        return {"folder": result.folder, **result.report}

    def _tool_review_packet(self, args: dict) -> dict:
        info = review_.packet(self._load(args), args["target"], args["kind"], against=args.get("against"),
                              spot_bars=args.get("spots") or [], instrumental=bool(args.get("instrumental")),
                              fixes_only=bool(args.get("fixes_only")))
        out = {"prompt": info["prompt"], "models": REVIEWERS[args["kind"]],
               "ask": f"Read {info['prompt']} and do what it says. Change no files."}
        if "chunks" in info:
            out["chunks"] = len(info["chunks"])
            out["spots"] = [f"{s['time']} bar {s['bar']:g}: {s['why']}" for s in info["spots"] if s.get("bar") is not None]
        if info.get("ab"):
            out["fixes"] = len(info["ab"])
        return out

    def _tool_record_review(self, args: dict) -> dict:
        r = review_.record(self._load(args), args["target"], args["kind"], args["reply"], args["reviewer"])
        return {"verdict": r["verdict"], "flags": [{k: f[k] for k in ("id", "bar", "time", "priority", "issue", "fix")}
                                                   for f in r["flags"]]}

    def _tool_answer_flag(self, args: dict) -> dict:
        f = review_.answer(self._load(args), args["target"], args["kind"], args["flag"], args["decision"], args["why"])
        return {"flag": f["id"], **f["answer"]}

    def _tool_review_status(self, args: dict) -> dict:
        p = self._load(args)
        s_num = review_.setup(p)
        target = args.get("target")
        out = {"setup": s_num, "needs": list(review_.kinds_for(p, target) if target else review_.SETUPS[s_num]),
               "plan_passed": review_.plan_passed(p)}
        if target:
            out["reviews"] = []
            for kind in out["needs"]:
                s = review_.status(p, target, kind)
                entry = s.to_dict()
                if s.recorded:
                    entry["flags"] = [{k: f[k] for k in ("id", "time", "issue", "answer")}
                                      for f in review_.load(p, target, kind)["flags"]]
                out["reviews"].append(entry)
        elif s_num in review_.PLAN_FIRST:
            plan_s = review_.status(p, review_.PLAN, "structure")
            if plan_s.recorded and not plan_s.passed:
                entry = plan_s.to_dict()
                entry["flags"] = [{k: f[k] for k in ("id", "time", "issue", "answer")}
                                  for f in review_.load(p, review_.PLAN, "structure")["flags"]]
                out["plan_review"] = entry
        return out

    def _tool_approve(self, args: dict) -> dict:
        return review_.approve(self._load(args), args["render"])

    def _tool_export(self, args: dict) -> dict:
        return export_.export(self._load(args), args["render"], replace=bool(args.get("replace")),
                              stem_file=args.get("stem_file", True))


def main() -> int:
    # The protocol owns stdout. Anything else that writes there, FFmpeg or a stray print in a
    # library, goes to stderr instead, where the MCP client keeps the server's log
    out = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    return Server(sys.stdin, out).run()
