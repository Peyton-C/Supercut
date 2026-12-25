"""Review: packets for the reviewers, their flags, the maker's answers, and approval.

The maker writes the roadmap, a structure reviewer checks the plan and then the render
in setups that have one, and a listener hears the render. A mashup given full control
with no reviewer came out hyperactive, which is why No Comma x NIP and Vroom x Industry
Baby were rebuilt.

Reviewers are told what is playing and asked only how it sounds and flows. Never ask
one which song a sound comes from: in the Dec 10 test, Argon and Hydrogen credited the
beat to whichever song the lyrics came from, in four sections. The roadmap says.

A flag is answered by the maker, accepted or rejected, always with a reason. A render
with an accepted flag is not approved: the fix goes in a new render, whose packet
carries A/B clips of each fixed spot against the old one.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass

import numpy as np

from pcmusic import audio, levels, qa
from pcmusic.grid import Grid

from . import lint as lint_
from . import roadmap as roadmap_
from .project import THROW_BUSES, Placement, Project, ProjectError, clock, normalize_setup, safe_filename, save
from .project import load as load_project
from .render import RENDERED_FROM, RENDERS, arrangement, check_name, load_source, _Files

REVIEWS = "reviews"
PLAN = "plan"
KINDS = ("listen", "structure")

# Which reviews each setup needs before a render is approved, and whether the plan is
# reviewed before any audio. `none` skips review; `listen` checks each render by ear;
# `full` reviews the plan's structure first, then structure and listen on the render.
SETUPS = {"none": (), "listen": ("listen",), "full": ("structure", "listen")}
PLAN_FIRST = ("full",)

# A spot is heard from a bar before it to a bar after
SPOT_BARS = 1.0


class ReviewError(RuntimeError):
    pass


def setup(project: Project) -> str:
    try:
        return normalize_setup(project.raw.get("setup", "listen"))
    except ValueError as e:
        raise ReviewError(str(e)) from None


def kinds_for(project: Project, target: str) -> tuple[str, ...]:
    """Which review kinds apply to a target (a render name, or `plan`)."""
    s = setup(project)
    if target == PLAN:
        return ("structure",) if s in PLAN_FIRST else ()
    return SETUPS[s]


def folder(project: Project, target: str, kind: str) -> str:
    try:
        check_name(target, "review target")
    except ValueError as e:
        raise ReviewError(str(e)) from None
    if kind not in KINDS:
        raise ReviewError(f"a review is one of {', '.join(KINDS)}")
    if target == PLAN and kind != "structure":
        raise ReviewError("the plan is reviewed for structure alone; there is nothing to hear yet")
    return project.resolve(os.path.join(REVIEWS, target, kind))


def plan_digest(project: Project) -> str:
    """The plan as a hash: songs, sections and tone, which a structure review of the plan judged."""
    plan = {k: project.raw.get(k) for k in ("songs", "sections", "tone", "title", "bars")}
    return hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()


# ------------------------------------------------------------------- time

def _grid(project: Project) -> Grid:
    return Grid.from_dict(project.grid)


def seconds_at(project: Project, bar: float) -> float:
    grid = _grid(project)
    return float(grid.time_at((bar - 1) * grid.beats_per_bar))


def bar_at(project: Project, seconds: float) -> float:
    grid = _grid(project)
    return round(float(grid.beat_at(seconds)) / grid.beats_per_bar + 1, 2)


def parse_clock(text) -> float | None:
    """Parse a timestamp like `1:23.0` (or the start of a range like `1:23–1:28`) into seconds, or None.

    A bare number is seconds only when nothing but a unit is with it: `Chorus 1 (1:23)` is at
    1:23, not at 1 second, and `bar 40` is no time at all."""
    if text is None or isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        return float(text)
    raw = str(text).strip()
    match = re.search(r"\d+(?::\d+)+(?:\.\d+)?", raw)
    if match:
        total = 0.0
        for part in match.group(0).split(":"):
            total = total * 60 + float(part)
        return total
    match = (re.match(r"(\d+(?:\.\d+)?)\s*(?:[-–—]\s*\d+(?:\.\d+)?\s*)?$", raw)
             or re.search(r"(\d+(?:\.\d+)?)\s*(?:[-–—]\s*\d+(?:\.\d+)?\s*)?(?:s|secs?|seconds?)\b", raw))
    return float(match.group(1)) if match else None


def _named_bar(text: str) -> float | None:
    """The first bar a phrase names: 40 from `Chorus 1, bars 40-48`."""
    match = re.search(r"\bbars?\s*(\d+(?:\.\d+)?)", text, re.I)
    return float(match.group(1)) if match else None


def _parse_bar(flag: dict, project: Project) -> float | None:
    raw = flag.get("bars")
    if isinstance(raw, list) and raw:
        try:
            return float(raw[0])
        except (TypeError, ValueError):
            pass
    elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    elif isinstance(raw, str):
        named = _named_bar(raw)
        if named is not None:
            return named
        match = re.search(r"\d+(?:\.\d+)?", raw)
        if match:
            return float(match.group(0))
    seconds = parse_clock(flag.get("time"))
    if seconds is not None:
        return bar_at(project, seconds)
    return _named_bar(str(flag["time"])) if flag.get("time") is not None else None


# ---------------------------------------------------------------- measure

def _render_report(project: Project, render: str) -> tuple[str, dict]:
    try:
        check_name(render, "render name")
    except ValueError as e:
        raise ReviewError(str(e)) from None
    path = project.resolve(os.path.join(RENDERS, render))
    if not os.path.exists(os.path.join(path, "render.json")):
        raise ReviewError(f"no render {render!r}")
    with open(os.path.join(path, "render.json"), encoding="utf-8") as f:
        report = json.load(f)
    if report.get("partial") or report.get("mastered") is False or not os.path.exists(os.path.join(path, "master.wav")):
        raise ReviewError(f"{render!r} is an audition or was not mastered; review a full render")
    return path, report


def _render_folder(project: Project, render: str) -> str:
    return _render_report(project, render)[0]


def _as_rendered(project: Project, render: str) -> Project | None:
    """The project as it was when a render was made, or None for one from before Supercut kept it."""
    path = project.resolve(os.path.join(RENDERS, render, RENDERED_FROM))
    try:
        return load_project(path)
    except (OSError, ProjectError):
        return None


def _spans(project: Project) -> list[tuple]:
    """Every stretch that sounds, each repeat its own: what plays, from which mashup bar to
    which, and how far its source's bars are from the mashup's."""
    out = []
    for p in project.parts:
        if project.target_bus(p.bus) in THROW_BUSES:
            continue
        what = (p.source, p.stem) if isinstance(p, Placement) else ("pattern", p.instrument)
        start = p.start if isinstance(p, Placement) else 0.0
        for r in range(p.repeat):
            at = p.at + r * p.bars
            out.append((what, at, at + p.bars, start - at))
    return out


def moved_to(old: Project, new: Project, bar: float) -> float | None:
    """The bar of `new` that plays what `bar` of `old` played, or None when it was cut.

    v3 of Paris x No Comma (astra-neon-lth) lost a bar early on and gained three later, so clips cut at the same bar set five of six fixes against other music. The move is
    the one that lines up most of what sounded around the bar. A loop lines up at any of its
    repeats, so a tie goes to how far the bar's own section moved."""
    seen: dict[str, int] = {}
    sections: dict[tuple[str, int], tuple] = {}
    for s in sorted(new.sections, key=lambda s: s.start):
        seen[s.name] = seen.get(s.name, 0) + 1
        sections[(s.name, seen[s.name])] = (s.start, s.end)
    seen, from_start, from_end = {}, None, None
    for s in sorted(old.sections, key=lambda s: s.start):
        seen[s.name] = seen.get(s.name, 0) + 1
        if s.start <= bar < s.end and (now := sections.get((s.name, seen[s.name]))):
            # Past the middle of a section that changed length, its end is the nearer landmark
            from_start, from_end = now[0] - s.start, now[1] - s.end
            if bar - s.start > s.end - bar:
                from_start, from_end = from_end, from_start
    lo, hi = bar - SPOT_BARS, bar + SPOT_BARS
    before = [x for x in _spans(old) if x[1] < hi and x[2] > lo]
    after = _spans(new)
    moves = {round(was[3] - now[3], 6) for was in before for now in after if was[0] == now[0]}
    moves |= {m for m in (from_start, from_end) if m is not None}

    def lined_up(move: float) -> float:
        total = 0.0
        for what, a, b, offset in before:
            for other, c, d, now in after:
                if other == what and abs(offset - now - move) < 1e-3:
                    total += max(0.0, min(b, hi, d - move) - max(a, lo, c - move))
        return round(total, 3)

    expected = from_start if from_start is not None else 0.0
    best = max(moves, key=lambda m: (lined_up(m), m == from_start, m == from_end, -abs(m - expected)), default=None)
    if best is None or (from_start is None and not lined_up(best)):
        return None
    now = round(bar + best, 2)
    return now if 0 <= now < new.end_bar() else None


def joins(project: Project) -> list[int]:
    """Bars where a section starts or the beat is spliced: a groove or low end placed from
    somewhere other than straight on from what played before it, or a sampled one coming in."""
    out = {int(round(s.start)) for s in project.sections if s.start > 1}
    # Expand repeats so loop seams are caught and `last` reflects the last repeat's offset
    spans = []
    for p in project.placements:
        if (project.role_of(p) not in ("groove", "low-end") or p.bars < 1
                or project.target_bus(p.bus) in THROW_BUSES):
            continue
        for r in range(p.repeat):
            spans.append((p.at + r * p.bars, p.bus, p.source, p.start))
    last: dict[str, tuple[str, float]] = {}
    for at, bus, source, start in sorted(spans, key=lambda x: x[0]):
        straight = bus in last and last[bus] == (source, start - at)
        if not straight and at > 1 and abs(at - round(at)) < 1e-6:
            out.add(int(round(at)))
        last[bus] = (source, start - at)
    # A sampled beat joins where an instrument comes in, not at each pattern it goes on through
    ends: dict[str, float] = {}
    for p in sorted(project.patterns, key=lambda p: p.at):
        if (project.role_of(p) not in ("groove", "low-end") or p.bars < 1
                or project.target_bus(p.bus) in THROW_BUSES):
            continue
        if p.at > ends.get(p.instrument, 0.0) + 1e-6 and p.at > 1 and abs(p.at - round(p.at)) < 1e-6:
            out.add(int(round(p.at)))
        ends[p.instrument] = max(p.end, ends.get(p.instrument, 0.0))
    return sorted(out)


def measure(project: Project, render: str) -> dict:
    """What QA measures on a render, as the spots a listener should check."""
    path = _render_folder(project, render)
    rate = project.rate
    mastered = audio.read(os.path.join(path, "master.wav"), rate=rate)
    stems = {s: audio.read(os.path.join(path, f"{s}.wav"), rate=rate) for s in ("Drums", "Bass", "Other", "Vocals")}
    premaster = sum(stems.values())
    grid = _grid(project)
    duration = len(premaster) / rate
    # Grid lock on the drums before mastering: the limiter delays the master by about 5 ms
    lock = qa.grid_lock(stems["Drums"], rate, grid, duration)
    table = levels.energy_map(stems, rate, grid, duration)
    weak = [j for j in qa.weak_joins(premaster, rate, grid, joins(project)) if j["weak"]]
    # A section's offset is steady, set by its kick's attack: FNAF holds 20 ms in its verses
    # and 52 ms in its choruses in a render within 5 ms of the shipped one. Only a jump counts.
    jumps = qa.grid_jumps(lock)
    return {
        "loudness": qa.loudness_report(mastered, rate, stems),
        "grid_lock": {"median_ms": lock["median_ms"], "spread_ms": lock["spread_ms"], "jumps": jumps,
                      "local_bpm": lock["local_bpm"]},
        "weak_joins": weak,
        "dead_air": qa.dead_air(mastered, rate),
        "empty_beds": qa.empty_beds(table),
        "energy": table,
    }


def section_energy(project: Project, table: dict) -> list[dict]:
    """Each section's level per stem, the power mean of its bars in dB."""
    bars = np.array(table["bars"], dtype=float)
    out = []
    for s in sorted(project.sections, key=lambda s: s.start):
        inside = (bars >= s.start) & (bars < s.end)
        row = {"section": s.name}
        for stem, values in table["levels"].items():
            v = np.array(values, dtype=float)[inside]
            row[stem] = round(float(10 * np.log10(np.mean(10 ** (v / 10)))), 1) if len(v) else None
        out.append(row)
    return out


def spots(project: Project, measured: dict) -> list[dict]:
    """The measured places worth a listen, each with its bar, time and reason."""
    out = []
    for j in measured["weak_joins"]:
        diff = j.get("difference")
        why = ("the downbeat after a join is silent" if diff is None
               else f"the downbeat after a join is {-diff:.1f} dB under the bars around it")
        out.append({"bar": j["bar"], "why": why})
    for b in measured["grid_lock"]["jumps"]:
        out.append({"bar": b["bar"], "why": f"the downbeat lands {b['offset_ms'] - b['around_ms']:+.0f} ms from where the bars around it land"})
    runs: list[list[int]] = []
    for bar in measured["empty_beds"]:
        if runs and bar == runs[-1][-1] + 1:
            runs[-1].append(bar)
        else:
            runs.append([bar])
    for run in runs:
        span = f"bars {run[0]}–{run[-1]}" if len(run) > 1 else f"bar {run[0]}"
        out.append({"bar": run[0], "why": f"a vocal with no drums under it, {span}"})
    for start, end in measured["dead_air"]:
        if 0.5 < start and end < seconds_at(project, project.end_bar()) - 0.5:
            out.append({"bar": bar_at(project, start), "why": f"{end - start:.1f} s of near silence"})
    for s in out:
        s["time"] = clock(seconds_at(project, s["bar"]))
    return sorted(out, key=lambda s: s["bar"])


# ------------------------------------------------------------------ clips

def _clip(project: Project, master: str, out: str, bar: float) -> str:
    start = seconds_at(project, max(1.0, bar - SPOT_BARS))
    end = seconds_at(project, bar + SPOT_BARS)
    return qa.clip(master, out, start, end)


def references(project: Project, bar: float, out_dir: str) -> list[str]:
    """The source stems sounding around a bar, cut as they are before any processing, so a
    listener can tell an artifact already in a separated stem from one the mix made."""
    os.makedirs(out_dir, exist_ok=True)
    lo, hi = bar - SPOT_BARS, bar + SPOT_BARS
    sounding = [p for p in project.placements
                if p.at < hi and p.end > lo and project.target_bus(p.bus) not in THROW_BUSES]
    files = _Files(project)
    made, seen = [], set()
    for p in sounding:
        for r in range(p.repeat):
            r_at = p.at + r * p.bars
            r_end = r_at + p.bars
            if not (r_at < hi and r_end > lo):
                continue
            frm = p.start + (max(lo, r_at) - r_at)
            to = p.start + (min(hi, r_end) - r_at)
            key = (p.source, p.stem, round(frm, 3), round(to, 3))
            if key in seen:
                continue
            seen.add(key)
            source = project.sources[p.source]
            loaded = load_source(project, source, files, {p.stem})
            grid = loaded.grid
            t0, t1 = (float(grid.time_at((b - 1) * grid.beats_per_bar)) for b in (frm, to))
            cut = loaded.stems[p.stem][max(0, int(t0 * project.rate)):max(0, int(t1 * project.rate))]
            if not len(cut):
                continue
            song = project.songs[source.song].title
            tag = f"{song} ({p.source})" if p.source != source.song else song
            fname = safe_filename(f"bar {bar:g} - {tag} {p.stem} from its bar {frm:g} to {to:g}") + ".m4a"
            out = os.path.join(out_dir, fname)
            audio.write(out, cut, project.rate, args=["-b:a", "192k"])
            made.append(out)
    # A pattern's raw material is its one-shot, heard with half a second of its stem either side
    playing = {p.instrument for p in project.patterns
               if p.at < hi and p.end > lo and project.target_bus(p.bus) not in THROW_BUSES}
    for name in sorted(playing):
        inst = project.instruments[name]
        source = project.sources[inst.source]
        stem = load_source(project, source, files, {inst.stem}).stems[inst.stem]
        cut = stem[max(0, int((inst.at_s - 0.5) * project.rate)):
                   int((inst.at_s + inst.length_ms / 1000 + 0.5) * project.rate)]
        if not len(cut):
            continue
        fname = safe_filename(
            f"bar {bar:g} - {project.songs[source.song].title} {inst.stem} "
            f"around the {name} sample at {inst.at_s:g} s") + ".m4a"
        out = os.path.join(out_dir, fname)
        audio.write(out, cut, project.rate, args=["-b:a", "192k"])
        made.append(out)
    return made


# ---------------------------------------------------------------- prompts

LISTEN_PROMPT = """You are an honest, expert audio engineer and mashup critic. {task} Change no files.

# What is playing
{what}

The roadmap below says which song every part comes from. Take it as given: do not judge or name which song a sound belongs to. Judge only how it sounds.

{roadmap}
# What to listen to
{listen}
{extras}
# Measured spots
These were measured, not heard. Listen to each and say whether it is a problem.

{spots}

Loudness: {loud}.

# What to cover
{cover}
Do not invent flaws, and do not hold back on real ones.

# How to answer
Write your critique, then end with one JSON block, the problems worth fixing, most important first:

```json
{{"verdict": "ready" or "needs work",
  "flags": [{{"time": "1:23.0", "priority": 1, "issue": "what is wrong", "fix": "what would fix it"}}]}}
```
"""

WHOLE_TASK = "Listen to the whole of this mashup and say how it sounds and flows."
WHOLE_LISTEN = """The master, in consecutive chunks. Read every audio file listed below with your file-reading tool, in order, and listen to each one before you judge it. Give times as full-song times.

{chunks}"""
WHOLE_COVER = """1. Timing and transitions: grid lock, groove pocket, every join between sections. Dead gaps, clipped syllables, stray pickups.
2. Pitch and vocal quality: pitch or formant artifacts, separation bleed, harmonic clashes between the vocal and the instrumental.
3. Mix: vocal against instrumental, midrange congestion in the choruses, low-end collisions, sibilance, the dynamics across sections.
4. Pacing and focus: whether ideas get room to pay off, switching too often, competing leads, sections that drag.
{tone}"""

# A pass over the fixes hears a few bars at a time. Asked to judge pacing or a bookend joke
# from those, a listener would have to make it up
CLIPS_TASK = "You have clips of this mashup, not the whole of it: what was changed, and spots worth a check. Say how each sounds."
CLIPS_LISTEN = ("Read every audio file listed below with your file-reading tool, and listen to each one before you judge it. "
                "Give times as full-song times, from the time given with each clip.")
CLIPS_COVER = """1. Timing and transitions: grid lock, groove pocket, any join in the clip. Dead gaps, clipped syllables, stray pickups.
2. Pitch and vocal quality: pitch or formant artifacts, separation bleed, harmonic clashes between the vocal and the instrumental.
3. Mix: vocal against instrumental, midrange congestion, low-end collisions, sibilance.

Judge only what the clips hold. Pacing and the shape of the whole are for a review of the whole master.
"""

STRUCTURE_PROMPT = """You review the structure of a mashup{when}. You cannot hear it, and you do not need to: judge it from the data below. Change no files.

# What is playing
{what}

{roadmap}
{energy}
# Lint
Supercut's craft rules found this. Answered warnings are deliberate rule breaks, each with its reason. A finding's bars are the one it starts on and the one it stops before.

```json
{lint}
```

# What to look for
Obvious structural flaws, the kind that make a mashup feel like a DJ loop instead of a record:
- Switching songs too often, so no section pays off. Blocks of 16 bars or whole song sections hold.
- A fake-out that runs long, or a mashup that never commits.
- Sections that drag, or a runtime padded past the material.
- An energy arc that never builds, a middle that wanders, an ending that deflates after the climax.
- A rule break whose reason does not hold up.
{tone}
Do not ask which song a sound comes from; the roadmap says.

# How to answer
Write your view, then end with one JSON block, the problems worth fixing, most important first:

```json
{{"verdict": "ready" or "needs work",
  "flags": [{{"bars": [33, 48], "priority": 1, "issue": "what is wrong", "fix": "what would fix it"}}]}}
```
"""

TONE_NOTES = {
    "serious": "",
    "deadpan": "5. The tone is deadpan: jokes belong only at the bookends. Say whether the opening and ending jokes land.\n",
    "collision": "5. The tone is collision: some clashes are the joke. For each deliberate clash listed, say whether it lands.\n",
}


def _bars(parts) -> str:
    """The bars some parts cover, those that touch or overlap run together: `bars 9–16, 34`."""
    spans: list[list[float]] = []
    for p in sorted(parts, key=lambda p: p.at):
        if spans and p.at <= spans[-1][1] + 1e-6:
            spans[-1][1] = max(spans[-1][1], p.end)
        else:
            spans.append([p.at, p.end])
    one = len(spans) == 1 and abs(spans[0][1] - spans[0][0] - 1) < 1e-6 and float(spans[0][0]).is_integer()
    return ("bar " if one else "bars ") + ", ".join(roadmap_._bar_span(a, b - a) for a, b in spans)


def _shifted(project: Project, song: str) -> str:
    """What of a song plays pitch-shifted, and where, read from what is placed.

    A shifted copy made with `like` may play one stem for one bar. Supercut x Apple shifts
    Apple's bass at bar 34 alone, and when the prompt called the whole song shifted, the
    listeners of v1 and v2 both judged a vocal shift that was not there."""
    parts = [p for p in project.parts if project.song_of(p) == song]
    # A plan may be reviewed before anything is placed, when the sources are all there is to go on
    shifts = ({project.sources[p.source].semitones for p in parts}
              or {s.semitones for s in project.sources.values() if s.song == song})
    if len(shifts) == 1:
        shift = shifts.pop()
        return f"shifted {shift:+g} semitones" if shift else ""
    by_stem: dict[str, dict[float, list]] = {}
    for p in parts:
        by_stem.setdefault(p.stem, {}).setdefault(project.sources[p.source].semitones, []).append(p)
    notes = [f"{stem} {shift:+g} semitones" + (f" at {_bars(played)}" if len(by_shift) > 1 else "")
             for stem, by_shift in by_stem.items() for shift, played in sorted(by_shift.items()) if shift]
    if not notes:
        return ""
    return "shifted only in part: " + "; ".join(notes) + ("; the rest is not shifted" if 0 in shifts else "")


def _tempo(project: Project) -> str:
    """The mashup's tempo, with every change of it: a grid's `bpm` is only the first."""
    grid, end = _grid(project), seconds_at(project, project.end_bar())
    if grid.varies:
        inside = [t for t, at in zip(grid.tempos, grid.times) if at < end]
        lo, hi = min(inside), max(inside)
        # Markers that follow a steady song still differ in the hundredths
        return f"{grid.bpm:g} BPM" if hi - lo < 0.5 else f"{lo:.1f} to {hi:.1f} BPM, following the music"
    changes = [f"{c['bpm']:g} from bar {bar_at(project, c['time']):g} ({clock(c['time'])})"
               for c in grid.changes if c["time"] < end]
    return f"{grid.bpm:g} BPM" + (f", then {', '.join(changes)}" if changes else "")


def _what(project: Project, *, plan: bool = False) -> str:
    lines = []
    placed = {project.song_of(p) for p in project.parts}
    for song in project.songs.values():
        # A song left in the file but not used is not playing. In a plan none has been placed yet
        if placed and song.id not in placed and not plan:
            continue
        shifted = _shifted(project, song.id)
        note = f", {shifted}" if shifted else ""
        cameo = " (a cameo)" if song.cameo else ""
        lines.append(f"- {song.title}{f' by {song.artist}' if song.artist else ''}{cameo}{note}")
    if project.patterns:
        lines.append("\nSome parts are sampled: single sounds cut from a song and played as a new part. "
                     "The roadmap's Sampled column says which, and which song each was cut from.")
    lines.append(f"\nThe mashup runs at {_tempo(project)}, {clock(seconds_at(project, project.end_bar()))} long.")
    return "\n".join(lines)


def _clashes(findings) -> str:
    rows = [f"- bars {roadmap_._bar_span(f.start, f.end - f.start)}: {f.message} (why: {f.why})" for f in findings
            if f.rule.endswith("-clash") and f.why]
    return "\nThe deliberate clashes:\n" + "\n".join(rows) + "\n" if rows else ""


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def packet(project: Project, target: str, kind: str, *, against: str | None = None,
           spot_bars: list[float] = (), instrumental: bool = False, fixes_only: bool = False) -> dict:
    """Make a review packet: the prompt and everything it points to, in reviews/<target>/<kind>/."""
    out = folder(project, target, kind)
    findings = lint_.lint(project)
    if lint_.blocking(findings):
        raise ReviewError("lint has errors; fix them before a review")
    if target != PLAN and _render_report(project, target)[1].get("project_sha256") != project.digest():
        # The prompt is written from the project and the clips are cut from the render, so a reviewer
        # would be told of an arrangement other than the one it hears
        raise ReviewError(f"the project file has changed since {target!r} was rendered; render it again, then review that")
    if kind == "listen" and fixes_only:
        done = status(project, target, kind)
        if done.recorded and not done.stale and not done.partial:
            raise ReviewError(f"{target!r} has a listen review of the whole master, which a review of clips would replace")
    os.makedirs(out, exist_ok=True)
    roadmap = roadmap_.markdown(project, findings, plan=target == PLAN)
    tone = TONE_NOTES[project.tone]
    if project.tone == "collision":
        tone += _clashes(findings)
    info: dict = {"target": target, "kind": kind, "plan_sha256": plan_digest(project)}

    if kind == "structure":
        energy = ""
        if target != PLAN:
            _, render_report = _render_report(project, target)
            info["project_sha256"] = render_report.get("project_sha256")
            measured = measure(project, target)
            rows = section_energy(project, measured["energy"])
            stems = [k for k in rows[0] if k != "section"] if rows else []
            energy = ("# Energy per section\nRMS in dB, the power mean of each section's bars.\n\n| Section | "
                      + " | ".join(stems) + " |\n| --- |" + " --- |" * len(stems) + "\n"
                      + "\n".join("| " + r["section"] + " | " + " | ".join(f"{r[s]:g}" if r[s] is not None else ""
                                                                           for s in stems) + " |" for r in rows) + "\n")
        text = STRUCTURE_PROMPT.format(
            when=" before any of it is rendered" if target == PLAN else "", what=_what(project, plan=target == PLAN),
            roadmap=roadmap, energy=energy,
            lint=json.dumps(lint_.report(findings), indent=1, ensure_ascii=False), tone=tone)
        _write(os.path.join(out, "prompt.md"), text)
        info["prompt"] = os.path.join(out, "prompt.md")
        _write(os.path.join(out, "packet.json"), json.dumps(info, indent=2, ensure_ascii=False))
        return info

    render_path, render_report = _render_report(project, target)
    info["project_sha256"] = render_report.get("project_sha256")
    # Clear stale clips from any earlier packet of the same render
    for sub in ("chunks", "spots", "ab", "instrumental"):
        shutil.rmtree(os.path.join(out, sub), ignore_errors=True)
    master = os.path.join(render_path, "master.wav")
    measured = measure(project, target)
    found = spots(project, measured)
    for bar in spot_bars:
        found.append({"bar": float(bar), "time": clock(seconds_at(project, bar)), "why": "asked for by the maker"})

    # Inspect accepted flags from `against` first: a global fix (no bar) still needs master chunks
    old = load(project, against, "listen") if against else None
    has_global_fix = bool(old and any(
        (flag.get("answer") or {}).get("decision") == "accept" and flag.get("bar") is None
        for flag in old["flags"]))
    need_chunks = (not fixes_only) or has_global_fix

    chunks = qa.listening_chunks(master, os.path.join(out, "chunks")) if need_chunks else []
    chunk_lines = []
    start = 0.0
    total = len(audio.read(master, rate=project.rate)) / project.rate if chunks else 0.0
    for path in chunks:
        length = total / len(chunks)
        chunk_lines.append(f"{len(chunk_lines) + 1}. `{path}` ({clock(start)}–{clock(start + length)})")
        start += length
    extras = []
    if instrumental and not fixes_only:
        mix = sum(audio.read(os.path.join(render_path, f"{s}.wav"), rate=project.rate) for s in ("Drums", "Bass", "Other"))
        tmp = os.path.join(out, "instrumental.wav")
        audio.write(tmp, mix, project.rate)
        inst = qa.listening_chunks(tmp, os.path.join(out, "instrumental"))
        os.remove(tmp)
        extras.append("The instrumental alone, before mastering, for questions about the beat:\n\n"
                      + "\n".join(f"- `{p}`" for p in inst) + "\n")
        info["instrumental"] = inst

    # A/B pairs at each spot the last review flagged and the maker accepted
    accepted_bars: set[float] = set()
    if against and old is not None:
        old_path, old_report = _render_report(project, against)
        if old.get("project_sha256") not in (None, old_report.get("project_sha256")):
            raise ReviewError(f"{against!r} was rendered again after its listen review, so its flags are not of the audio there now")
        old_master = os.path.join(old_path, "master.wav")
        before = _as_rendered(project, against)
        # Without its project, a render of the same length is taken to have the same bars
        unsure = before is None and old_report.get("seconds") != render_report.get("seconds")
        os.makedirs(os.path.join(out, "ab"), exist_ok=True)
        pairs, fix_lines = [], []
        for flag in old["flags"]:
            if (flag.get("answer") or {}).get("decision") != "accept":
                continue
            if flag.get("bar") is None:
                pairs.append({"flag": flag["id"], "issue": flag["issue"], "a": None, "b": None})
                fix_lines.append(f"- {flag['id']} (whole mashup): {flag['issue']}")
                continue
            was = float(flag["bar"])
            bar = was if before is None else moved_to(before, project, was)
            a = _clip(before or project, old_master, os.path.join(out, "ab", f"{flag['id']} bar {was:g} A ({against}).m4a"), was)
            if bar is None:
                pairs.append({"flag": flag["id"], "issue": flag["issue"], "a": a, "b": None})
                fix_lines.append(f"- {flag['id']}, {flag['issue']}: A `{a}`. This part was cut, so there is no B")
                continue
            accepted_bars.add(bar)
            b = _clip(project, master, os.path.join(out, "ab", f"{flag['id']} bar {bar:g} B ({target}).m4a"), bar)
            pairs.append({"flag": flag["id"], "issue": flag["issue"], "a": a, "b": b})
            time = clock(seconds_at(project, bar))
            fix_lines.append(f"- {flag['id']} at {time}, {flag['issue']}: A `{a}`, B `{b}`")
            found.append({"bar": bar, "time": time, "why": f"changed since {against} to fix this: {flag['issue']}"})
        if fix_lines:
            note = (f" {against} is a different length and its bars may have moved, so where A and B are not the same "
                    "part of the mashup, judge B alone." if unsure else "")
            extras.append(f"Fixes since {against}. A is {against}, B is this render. Any time in a flag's own words is {against}'s. "
                          f"Say whether each is fixed and nothing new broke.{note}\n\n" + "\n".join(fix_lines) + "\n")
        info["ab"] = pairs

    # Each spot as a clip of the master, and the raw source stems under it where asked.
    # Deduplicate clips/references when multiple findings land on the same bar.
    os.makedirs(os.path.join(out, "spots"), exist_ok=True)
    spot_lines = []
    asked = {float(b) for b in spot_bars} | accepted_bars
    clips_by_bar: dict[float, str] = {}
    refs_done: set[float] = set()
    for s in sorted(found, key=lambda s: s["bar"]):
        bar = float(s["bar"])
        if bar not in clips_by_bar:
            clips_by_bar[bar] = _clip(project, master, os.path.join(out, "spots", f"bar {bar:g}.m4a"), bar)
        clip = clips_by_bar[bar]
        line = f"- {s['time']} (bar {bar:g}): {s['why']}. Clip: `{clip}`"
        if bar in asked and bar not in refs_done:
            refs_done.add(bar)
            refs = references(project, bar, os.path.join(out, "spots"))
            if refs:
                line += "\n  The source stems as they are, before processing: " + ", ".join(f"`{r}`" for r in refs)
        spot_lines.append(line)
    whole = bool(chunks)
    if not whole and not spot_lines and not info.get("ab"):
        raise ReviewError("nothing to hear: no fixes, spots or measured problems; review the whole master instead")
    if not spot_lines:
        spot_lines = ["- None. Listen to the whole anyway." if whole else "- None."]

    loud = measured["loudness"]
    m = loud.get("master", loud)
    loud_text = (f"{m.get('integrated')} LUFS integrated, {m.get('range')} LU range, {m.get('true_peak')} dBTP true peak"
                 if isinstance(m, dict) else json.dumps(loud))
    text = LISTEN_PROMPT.format(task=WHOLE_TASK if whole else CLIPS_TASK, what=_what(project), roadmap=roadmap,
                                listen=WHOLE_LISTEN.format(chunks="\n".join(chunk_lines)) if whole else CLIPS_LISTEN,
                                extras="\n".join(extras), spots="\n".join(spot_lines), loud=loud_text,
                                cover=WHOLE_COVER.format(tone=tone) if whole else CLIPS_COVER)
    _write(os.path.join(out, "prompt.md"), text)
    info.update({"prompt": os.path.join(out, "prompt.md"), "chunks": chunks, "spots": found, "partial": not whole,
                 "measured": {k: v for k, v in measured.items() if k != "energy"}})
    _write(os.path.join(out, "packet.json"), json.dumps(info, indent=2, ensure_ascii=False))
    return info


# ---------------------------------------------------------------- records

def _review_path(project: Project, target: str, kind: str) -> str:
    return os.path.join(folder(project, target, kind), "review.json")


def load(project: Project, target: str, kind: str) -> dict:
    path = _review_path(project, target, kind)
    if not os.path.exists(path):
        raise ReviewError(f"no {kind} review of {target!r} recorded")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _store(project: Project, review: dict) -> None:
    _write(_review_path(project, review["target"], review["kind"]), json.dumps(review, indent=2, ensure_ascii=False))


def parse_reply(text: str) -> dict:
    """The JSON a reviewer ended with: the last ```json block, or the whole reply."""
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    candidates = blocks[::-1] + [text]
    for candidate in candidates:
        try:
            found = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(found, dict) and isinstance(found.get("flags"), list):
            return found
    raise ReviewError("the reply has no JSON block with a flags list")


def record(project: Project, target: str, kind: str, reply: str, reviewer: str) -> dict:
    """Store a reviewer's reply, each flag numbered and placed in bars and time."""
    packet_path = os.path.join(folder(project, target, kind), "packet.json")
    if not os.path.exists(packet_path):
        raise ReviewError(f"no {kind} packet for {target!r}; make one, then record what the reviewer said of it")
    with open(packet_path, encoding="utf-8") as f:
        pkt = json.load(f)
    found = parse_reply(reply)
    # Times are of the audio that was heard, whatever has been edited since
    heard = (_as_rendered(project, target) if target != PLAN else None) or project
    flags = []
    for i, f in enumerate(found["flags"], 1):
        if not isinstance(f, dict):
            raise ReviewError(f"flag #{i} must be an object")
        bar = _parse_bar(f, heard)
        flags.append({"id": f"F{i}", "bar": bar, "bars": f.get("bars"),
                      "time": clock(seconds_at(heard, bar)) if bar is not None else None,
                      "priority": f.get("priority"), "issue": f.get("issue", ""), "fix": f.get("fix"), "answer": None})
    # Stamp the digests from the packet that was actually reviewed, not whatever edits happened after
    review = {"target": target, "kind": kind, "reviewer": reviewer, "verdict": found.get("verdict"),
              "plan_sha256": pkt.get("plan_sha256", plan_digest(project)), "flags": flags, "reply": reply}
    if "project_sha256" in pkt:
        review["project_sha256"] = pkt["project_sha256"]
    if pkt.get("partial"):
        review["partial"] = True
    _store(project, review)
    return review


def answer(project: Project, target: str, kind: str, flag: str, decision: str, why: str) -> dict:
    """The maker's answer to a flag: accept it, to fix in the next render, or reject it, with the reason."""
    if decision not in ("accept", "reject"):
        raise ReviewError("a flag is accepted or rejected")
    if not why or not why.strip():
        raise ReviewError("every answer carries its reason")
    review = load(project, target, kind)
    for f in review["flags"]:
        if f["id"] == flag:
            f["answer"] = {"decision": decision, "why": why.strip()}
            _store(project, review)
            return f
    raise ReviewError(f"no flag {flag} in the {kind} review of {target!r}")


@dataclass
class Status:
    kind: str
    target: str
    recorded: bool
    open: list
    accepted: list
    verdict: str | None = None
    had_flags: bool = False
    stale: bool = False
    partial: bool = False   # a listen review of clips, which passes nothing: most of the render went unheard

    @property
    def passed(self) -> bool:
        unflagged_fail = self.verdict == "needs work" and not self.had_flags
        return self.recorded and not self.stale and not self.partial and not self.open and not self.accepted and not unflagged_fail

    def to_dict(self) -> dict:
        out = {"kind": self.kind, "target": self.target, "recorded": self.recorded, "passed": self.passed,
               "open": [f["id"] for f in self.open], "accepted": [f["id"] for f in self.accepted]}
        if self.stale:
            out["stale"] = True
        if self.partial:
            out["fixes_only"] = True
        if self.verdict == "needs work" and not self.had_flags:
            out["verdict"] = self.verdict
        return out


def status(project: Project, target: str, kind: str) -> Status:
    try:
        review = load(project, target, kind)
    except ReviewError:
        return Status(kind, target, False, [], [])
    stale = False
    if target == PLAN:
        stale = review.get("plan_sha256") != plan_digest(project)
    else:
        try:
            _, report = _render_report(project, target)
            # Any review without a matching project_sha256 cannot be verified against this render
            if not review.get("project_sha256") or review["project_sha256"] != report.get("project_sha256"):
                stale = True
            # A structure review also depends on sections, songs, tone and length
            if kind == "structure" and review.get("plan_sha256") != plan_digest(project):
                stale = True
        except ReviewError:
            stale = True
    flags = review["flags"]
    return Status(kind, target, True, [f for f in flags if not f.get("answer")],
                  [f for f in flags if (f.get("answer") or {}).get("decision") == "accept"],
                  verdict=review.get("verdict"), had_flags=bool(flags), stale=stale,
                  partial=bool(review.get("partial")))


def plan_passed(project: Project) -> bool:
    """Whether the plan as it stands passed its structure review, where the setup asks for one."""
    if setup(project) not in PLAN_FIRST:
        return True
    return status(project, PLAN, "structure").passed


def verify(project: Project, render: str) -> list[Status]:
    """Check that a render is current, lint-clean and every review its setup requires has passed."""
    _, report = _render_report(project, render)
    needed = SETUPS[setup(project)]
    problems = []
    if lint_.blocking(lint_.lint(project)):
        problems.append("lint has errors; fix them before approving or exporting")
    if report.get("project_sha256") != project.digest():
        problems.append(f"the project file has changed since {render!r} was rendered; render it again")
    if not plan_passed(project):
        problems.append("the plan has not passed its structure review as it stands")
    results = [status(project, render, kind) for kind in needed]
    for s in results:
        if not s.recorded:
            problems.append(f"no {s.kind} review of {render!r}")
        elif s.stale:
            problems.append(f"{s.kind}: recorded for an older render or plan of {render!r}; review it again")
        elif s.verdict == "needs work" and not s.had_flags:
            problems.append(f"{s.kind}: verdict is 'needs work' with no flags; record a passing review")
        elif s.open:
            problems.append(f"{s.kind}: {', '.join(f['id'] for f in s.open)} not answered")
        elif s.accepted:
            problems.append(f"{s.kind}: {', '.join(f['id'] for f in s.accepted)} accepted, so fixed in a new render")
        elif s.partial:
            problems.append(f"{s.kind}: heard only clips of {render!r}; review the whole master")
    if problems:
        raise ReviewError("; ".join(problems))
    return results


def approve(project: Project, render: str) -> dict:
    """Set the project's approved to a render once every review its setup asks for has passed."""
    results = verify(project, render)
    if not project.path:
        raise ReviewError("project has no file path to save approval to")
    with open(project.path, encoding="utf-8") as f:
        doc = json.load(f)
    doc["approved"] = render
    save(project.path, doc)
    return {"approved": render, "setup": setup(project), "reviews": [s.to_dict() for s in results]}
