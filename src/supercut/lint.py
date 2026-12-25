"""Lint: the craft rules from MASHUP_NOTES.md, checked against the data before any audio.

A mashup given full control with no reviewer came out hyperactive: the Dec 7 No Comma x
NIP build switched vocalist about every 8 bars between bars 40 and 111, and layered
NIP's bell over No Comma's bass in its choruses. Intros and outros came out focused and
the middles did not. These rules catch that from the roadmap and placements alone.

Rules go by each stem's role, not by its bus or name, so a filtered copy of a hook is
still a hook (Dec 7 "fixed" its clash by carving `nip_bell_carved` with EQ). A pattern
is a part like any other, with the song and role its instrument was cut from: Elf on the
Shelf's whole backing was sampled outside the project, so lint saw nothing. Errors block
the render. A warning stays open until the placement or section carries a `why`, and
an answered warning is kept, so the roadmap shows every deliberate rule break.
"""
from __future__ import annotations

from dataclasses import dataclass
import os

from pcmusic import analysis, audio
from pcmusic.grid import Grid

from .project import THROW_BUSES, Pattern, Placement, Project, Section, Source, clock

_DURATION_CACHE: dict[tuple[str, int, int], float | None] = {}

DEFAULTS = {
    # A clash shorter than this is a pickup or a tail meeting the next phrase. Pickups
    # ran 0.05 to 0.30 bars early in the old builds.
    "overlap_bars": 0.5,
    "block_bars": 16,
    "layer_highpass_hz": 250.0,
    "layer_under_db": 4.0,
    "cameo_seconds": 3.0,
    "fakeout_bars": 16,
    "runtime": [150.0, 210.0],
    # Placements under a bar long, per 8 bars, before the arrangement reads as busy.
    # A first guess, to tune against the next builds.
    "busy_per_8": 6,
    "bookend_bars": 8,
}

CLASH_ROLES = {"low-end": "two songs' low end at once", "vocal": "two lead vocals at once",
               "hook": "two songs' lead instruments/hooks at once"}
LAYER_ROLES = ("groove", "hook", "pad")
# What makes a song the one playing a section's vocal or its instrumental. `fx` counts for an
# instrumental, since it is the role a source's whole Mix has
OWNER_ROLES = {"vocal": ("vocal",), "instrumental": ("groove", "low-end", "hook", "pad", "fx")}


@dataclass
class Finding:
    rule: str
    level: str              # error or warning
    message: str
    start: float
    end: float
    parts: tuple[Placement | Pattern, ...] = ()
    section: str | None = None
    why: str | None = None  # set when a warning has been answered

    @property
    def open(self) -> bool:
        return self.level == "error" or self.why is None

    def to_dict(self) -> dict:
        out = {"rule": self.rule, "level": self.level, "message": self.message,
               "bars": [round(self.start, 3), round(self.end, 3)]}
        # Each by its index in its own list of the project file, where the maker edits it
        for key, kind in (("placements", Placement), ("patterns", Pattern)):
            indexes = [p.index for p in self.parts if isinstance(p, kind)]
            if indexes:
                out[key] = indexes
        if self.section:
            out["section"] = self.section
        if self.why:
            out["why"] = self.why
        return out


def _settings(project: Project) -> dict:
    return {**DEFAULTS, **{k: v for k, v in project.lint.items() if v is not None}}


Part = Placement | Pattern


def _name(p: Part) -> str:
    stem = f"{p.source}/{p.stem}"
    return f"{p.instrument} (sampled from {stem})" if isinstance(p, Pattern) else stem


def _sounding(project: Project) -> list[Part]:
    """Parts that count for clashes: not sends to a throw bus. A pattern counts for all its
    bars, however few its hits."""
    return [p for p in project.parts if project.target_bus(p.bus) not in THROW_BUSES]


def _overlap(a: Part, b: Part) -> tuple[float, float]:
    return max(a.at, b.at), min(a.end, b.end)


def _highpassed(p: Part, hz: float) -> bool:
    return any(fx["type"] in ("highpass", "bandpass") and fx.get("hz", fx.get("low", 0)) >= hz for fx in p.fx)


def _peak_level_db(p: Part, lo: float, hi: float) -> float:
    """Loudest gain of a part over mashup bars [lo, hi], including its gain_curve."""
    curve = p.gain_curve
    if not curve:
        return p.level_db
    if "points" in curve:
        pts = curve["points"]
        xs = [bar for bar, _ in pts]
        ys = [db for _, db in pts]
        # Linear interpolation in dB (matching render.automation), clamped flat at ends
        def at(bar: float) -> float:
            if bar <= xs[0]:
                return ys[0]
            if bar >= xs[-1]:
                return ys[-1]
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                if x0 <= bar <= x1:
                    return y0 if x1 == x0 else y0 + (y1 - y0) * (bar - x0) / (x1 - x0)
            return ys[-1]
        values = [at(lo), at(hi), *(db for bar, db in pts if lo < bar < hi)]
        return p.level_db + max(values)
    steps = curve["steps"]
    # Before the first step, render.automation leaves the level at 0 dB
    active = 0.0
    for bar, db in steps:
        if bar <= lo:
            active = db
        else:
            break
    values = [active, *(db for bar, db in steps if lo < bar < hi)]
    return p.level_db + max(values)


def _seconds(grid: Grid, bar: float) -> float:
    return float(grid.time_at((bar - 1) * grid.beats_per_bar))


def _why(*items) -> str | None:
    for item in items:
        if item is not None and item.why:
            return item.why
    return None


def _file_duration(path: str) -> float | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (path, st.st_mtime_ns, st.st_size)
    if key not in _DURATION_CACHE:
        try:
            streams = audio.streams(path)
            dur = streams[0]["duration"] if streams else None
            _DURATION_CACHE[key] = float(dur) if dur and dur > 0 else None
        except Exception:
            _DURATION_CACHE[key] = None
    return _DURATION_CACHE[key]


def _source_duration(project: Project, source: Source, mashup_bpm: float) -> float | None:
    """Duration of a source at the mashup's tempo, from its analysis JSON or audio files on disk."""
    raw = None
    src_bpm = source.grid.get("bpm") if source.grid else None
    if source.analysis:
        path = project.resolve(source.analysis)
        if os.path.exists(path):
            try:
                doc = analysis.read(path)
                dur = (doc.get("recording") or {}).get("duration")
                if dur and dur > 0:
                    raw = float(dur)
                if src_bpm is None:
                    src_bpm = (doc.get("grid") or {}).get("bpm")
            except Exception:
                pass
    if raw is None and source.file:
        raw = _file_duration(project.resolve(source.file))
    elif raw is None and source.folder and source.stems:
        folder = project.resolve(source.folder)
        found = [d for files in source.stems.values() for f in files
                 if (d := _file_duration(os.path.join(folder, f))) is not None]
        if found:
            raw = max(found)
    if raw is None:
        return None
    if src_bpm and mashup_bpm and src_bpm > 0 and mashup_bpm > 0:
        return raw * (float(src_bpm) / float(mashup_bpm))
    return raw


def runtime_window(project: Project, s: dict) -> tuple[float, float, bool]:
    """Allowed runtime [lo, hi] in seconds, scaled from core sources' lengths unless lint.runtime overrides it."""
    if project.lint.get("runtime") is not None:
        lo, hi = s["runtime"]
        return float(lo), float(hi), False
    mashup_bpm = float(project.grid["bpm"])
    core_ids = [sid for sid, song in project.songs.items() if not song.cameo]
    by_song: list[float] = []
    for sid in core_ids:
        durs = [d for src in project.sources.values() if src.song == sid
                if (d := _source_duration(project, src, mashup_bpm)) is not None]
        if durs:
            by_song.append(max(durs))
    if not by_song:
        lo, hi = DEFAULTS["runtime"]
        return float(lo), float(hi), False
    shortest, longest = min(by_song), max(by_song)
    lo = min(float(DEFAULTS["runtime"][0]), max(30.0, round(shortest * 0.75)))
    hi = max(float(DEFAULTS["runtime"][1]), float(round(longest)))
    return lo, hi, True


def _sections_overlapping(project: Project, p: Part, min_overlap: float) -> list[tuple[Section, float, float]]:
    out = []
    for section in sorted(project.sections, key=lambda x: x.start):
        lo, hi = max(p.at, section.start), min(p.end, section.end)
        if hi - lo > min_overlap:
            out.append((section, lo, hi))
    return out


def _covered(lo: float, hi: float, spans) -> float:
    """How many of the bars [lo, hi) the spans cover between them, each counted once."""
    total, reached = 0.0, lo
    for a, b in sorted(spans):
        a, b = max(a, reached), min(b, hi)
        if b > a:
            total += b - a
            reached = b
    return total


def _uncovered_bars(project: Project, p: Part) -> float:
    """Total bars of `p` that fall outside every declared section."""
    return (p.end - p.at) - _covered(p.at, p.end, [(s.start, s.end) for s in project.sections])


def silent_owner(project: Project, section: Section, key: str) -> bool:
    """Whether a section names a song for its `vocal` or `instrumental` that does not play it.

    Backing vocals count as playing. Always false before anything is placed, when the
    sections are the plan and there is nothing yet to hold them to."""
    owner = getattr(section, key)
    if owner is None or not project.parts:
        return False
    spans = [(p.at, p.end) for p in _sounding(project)
             if project.song_of(p) == owner and project.role_of(p) in OWNER_ROLES[key]]
    return _covered(section.start, section.end, spans) <= min(_settings(project)["overlap_bars"], section.bars / 2)


def _clashes(project: Project, s: dict, out: list[Finding]) -> None:
    sounding = _sounding(project)
    collision = project.tone == "collision"
    for role, what in CLASH_ROLES.items():
        group = [p for p in sounding if project.role_of(p) == role
                 and not (role == "vocal" and project.target_bus(p.bus) == "Backing")]
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if project.song_of(a) == project.song_of(b):
                    continue
                lo, hi = _overlap(a, b)
                if hi - lo <= s["overlap_bars"]:
                    continue
                # Collision allows layering where the clash is the joke, each with its why
                level = "warning" if collision else "error"
                out.append(Finding(f"{role}-clash", level, f"{what}: {_name(a)} and {_name(b)}",
                                   lo, hi, (a, b), why=_why(a, b) if collision else None))


def _layers(project: Project, s: dict, out: list[Finding]) -> None:
    """A drum or melodic layer from a song that does not own the section's instrumental."""
    sounding = _sounding(project)
    min_overlap = s["overlap_bars"]
    for p in sounding:
        role = project.role_of(p)
        if role not in LAYER_ROLES:
            continue
        for section, lo, hi in _sections_overlapping(project, p, min_overlap):
            if section.instrumental is None or project.song_of(p) == section.instrumental:
                continue
            owners = [(o, max(lo, o.at), min(hi, o.end)) for o in sounding
                      if project.song_of(o) == section.instrumental
                      and project.role_of(o) in LAYER_ROLES
                      and min(hi, o.end) - max(lo, o.at) > min_overlap]
            if not owners:
                continue
            loudest = max(_peak_level_db(o, ov_lo, ov_hi) for o, ov_lo, ov_hi in owners)
            guest_peak = max(_peak_level_db(p, ov_lo, ov_hi) for _, ov_lo, ov_hi in owners)
            if _highpassed(p, s["layer_highpass_hz"]) and guest_peak <= loudest - s["layer_under_db"]:
                continue
            out.append(Finding("layer", "warning",
                               f"{_name(p)} layers a {role} over {section.instrumental}'s instrumental; "
                               f"high-pass it to {s['layer_highpass_hz']:g} Hz and sit it {s['layer_under_db']:g} dB "
                               f"under to prevent hyperactive over-layering and mix clutter, or give a why",
                               lo, hi, (p,), section.name, _why(p)))


def _owners(project: Project, s: dict, out: list[Finding]) -> None:
    """Vocals and low end that are not the section's declared owner."""
    min_overlap = s["overlap_bars"]
    for p in _sounding(project):
        if _uncovered_bars(project, p) > min_overlap:
            out.append(Finding("unplanned", "warning",
                               f"{_name(p)} plays outside every section; cover it in the roadmap so reviewers know "
                               f"what is playing, or give a why",
                               p.at, p.end, (p,), why=_why(p)))
        role, song = project.role_of(p), project.song_of(p)
        if project.songs[song].cameo:
            continue
        if role == "vocal" and project.target_bus(p.bus) == "Backing":
            continue
        if role not in ("vocal", "low-end", *LAYER_ROLES):
            continue
        for section, lo, hi in _sections_overlapping(project, p, min_overlap):
            owner = section.vocal if role == "vocal" else section.instrumental
            # Over a named instrumental, a groove, hook or pad from the other song is a layer
            if owner == song or (role in LAYER_ROLES and owner is not None):
                continue
            owner_desc = f"{owner} owns" if owner is not None else f"declares no {'vocal' if role == 'vocal' else 'instrumental'}"
            out.append(Finding("owner", "warning",
                               f"{role} from {song} in {section.name}, which {owner_desc}; one song owns a section "
                               f"at a time to prevent hyperactive switching and keep the roadmap accurate, or give a why",
                               lo, hi, (p,), section.name, _why(p, section)))


    # The roadmap is what reviewers are told is playing. Paris x No Comma named an instrumental
    # over four bars of dead silence, and a structure reviewer has nothing else to go by
    for section in project.sections:
        for key in OWNER_ROLES:
            if silent_owner(project, section, key):
                owner = getattr(section, key)
                out.append(Finding("absent", "warning",
                                   f"{section.name} names {owner} as its {key}, and {owner} does not play it there; "
                                   f"correct the roadmap so reviewers know what is playing, or give a why",
                                   section.start, section.end, section=section.name, why=section.why))


def _roadmap(project: Project, s: dict, out: list[Finding]) -> None:
    sections = sorted(project.sections, key=lambda x: x.start)
    if not sections:
        out.append(Finding("no-roadmap", "error", "no sections: write the roadmap before placing anything", 1, 1))
        return
    if sections[0].start > 1:
        out.append(Finding("gap", "error", f"nothing planned before bar {sections[0].start:g}", 1, sections[0].start))
    for a, b in zip(sections, sections[1:]):
        if b.start > a.end + 1e-6:
            out.append(Finding("gap", "error", f"no section between {a.name} and {b.name}", a.end, b.start))
        elif b.start < a.end - 1e-6:
            out.append(Finding("overlap", "error", f"{a.name} and {b.name} overlap", b.start, a.end))

    # Ownership blocks: sections in a row with the same owner count as one
    for key in ("vocal", "instrumental"):
        block: list[Section] = []
        for section in sections + [None]:
            owner = getattr(section, key) if section else object()
            if block and owner == getattr(block[0], key):
                block.append(section)
                continue
            if block and getattr(block[0], key) is not None:
                bars = block[-1].end - block[0].start
                first, last = block[0] is sections[0], block[-1] is sections[-1]
                if bars < s["block_bars"] and not first and not last:
                    # Filed under the section whose why answers it, so no row shows another's reason
                    held = next((x for x in block if x.why), block[0])
                    out.append(Finding("short-block", "warning",
                                       f"{getattr(block[0], key)} holds the {key} for {bars:g} bars "
                                       f"({', '.join(x.name for x in block)}); commit to {s['block_bars']:g} bars to "
                                       f"prevent hyperactive switching that resets momentum before a section pays off, "
                                       f"or give a why",
                                       block[0].start, block[-1].end, section=held.name, why=held.why))
            block = [section] if section else []

    # A fake-out: one song played straight from the top before the mashup shows itself
    straight, song = [], None
    for section in sections:
        inst = section.instrumental
        if inst is None or (song is not None and inst != song) or section.vocal not in (None, inst):
            break
        song = inst
        straight.append(section)
    if straight and straight[-1] is not sections[-1]:
        # The other song may show itself under the intro before a section names it
        shown = [max(p.at, straight[0].start) for p in _sounding(project)
                 if project.song_of(p) != song and not project.songs[project.song_of(p)].cameo
                 and min(p.end, straight[-1].end) - max(p.at, straight[0].start) > s["overlap_bars"]]
        alone = min([straight[-1].end, *shown])
        bars = alone - straight[0].start
        if bars > s["fakeout_bars"]:
            held = next((x for x in straight if x.why and x.start < alone), straight[0])
            out.append(Finding("fakeout", "warning",
                               f"{song} plays alone for {bars:g} bars before the mashup starts (over "
                               f"{s['fakeout_bars']:g}); reveal the mashup earlier so the intro does not stall, "
                               f"or give a why",
                               straight[0].start, alone, section=held.name, why=held.why))


def _songs(project: Project, s: dict, out: list[Finding]) -> None:
    core = [sid for sid, song in project.songs.items() if not song.cameo]
    if len(core) > 2:
        out.append(Finding("third-song", "warning",
                           f"{len(core)} core songs ({', '.join(core)}); mark extras as cameos to prevent "
                           f"hyperactive juggling of more than two songs, or answer with lint.third_song_why",
                           1, 1, why=project.lint.get("third_song_why")))
    grid = Grid.from_dict(project.grid)
    end = project.end_bar()
    bookend = s["bookend_bars"]
    for p in _sounding(project):
        song = project.songs[project.song_of(p)]
        if not song.cameo:
            continue
        seconds = _seconds(grid, p.end) - _seconds(grid, p.at)
        in_bookend = p.at < 1 + bookend or p.end > end - bookend
        if project.tone == "deadpan" and not in_bookend:
            out.append(Finding("cameo", "warning",
                               f"{song.id} in the middle; deadpan keeps jokes to the bookends so the middle stays "
                               f"focused rather than hyperactive, or give a why",
                               p.at, p.end, (p,), why=_why(p)))
        elif seconds > s["cameo_seconds"]:
            out.append(Finding("cameo", "warning",
                               f"{song.id} plays {seconds:.1f} s; keep cameos under {s['cameo_seconds']:g} s to "
                               f"prevent hyperactive novelty clutter beyond the core pair, or give a why",
                               p.at, p.end, (p,), why=_why(p)))


def _shape(project: Project, s: dict, out: list[Finding]) -> None:
    grid = Grid.from_dict(project.grid)
    end = project.end_bar()
    seconds = _seconds(grid, end) - min(0.0, _seconds(grid, 1))
    lo, hi, scaled = runtime_window(project, s)
    if not lo <= seconds <= hi:
        basis = " (scaled from the sources' lengths)" if scaled else ""
        reason = ("compressing too short crowds ideas together" if seconds < lo
                  else "running long can drag past the material")
        out.append(Finding("runtime", "warning",
                           f"runs {clock(seconds)}, outside "
                           f"{int(lo // 60)}:{int(lo % 60):02d}–{int(hi // 60)}:{int(hi % 60):02d}{basis}; "
                           f"{reason}, or answer with lint.runtime_why", 1, end,
                           why=project.lint.get("runtime_why")))
    # Expand repeats so a repeated sub-bar chop counts every cut, not just its first bar
    cuts = [(p.at + r * p.bars, p) for p in _sounding(project) if p.bars < 1 for r in range(p.repeat)]
    bar = 1.0
    while bar < end:
        inside = [(pos, p) for pos, p in cuts if bar <= pos < bar + 8]
        # One hit cut from several stems at once is one event, not several
        events = {round(pos, 3) for pos, _ in inside}
        if len(events) > s["busy_per_8"]:
            parts = tuple({id(p): p for _, p in inside}.values())
            out.append(Finding("busy", "warning",
                               f"{len(events)} cuts under a bar in bars {bar:g}–{bar + 7:g} (over "
                               f"{s['busy_per_8']:g}); this prevents hyperactive, cluttered chopping that never lets "
                               f"the groove settle, or give a why",
                               bar, bar + 8, parts, why=_why(*parts)))
        bar += 8


def lint(project: Project) -> list[Finding]:
    """Every finding, errors first, in bar order."""
    s = _settings(project)
    out: list[Finding] = []
    for check in (_roadmap, _clashes, _layers, _owners, _songs, _shape):
        check(project, s, out)
    return sorted(out, key=lambda f: (f.level != "error", f.start, f.rule))


def blocking(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if f.level == "error"]


def report(findings: list[Finding]) -> dict:
    """Findings as the maker reads them: what blocks, what is open, what was answered."""
    return {
        "errors": [f.to_dict() for f in findings if f.level == "error"],
        "warnings": [f.to_dict() for f in findings if f.level == "warning" and f.open],
        "answered": [f.to_dict() for f in findings if f.level == "warning" and not f.open],
    }
