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

from pcmusic.grid import Grid

from .project import THROW_BUSES, Pattern, Placement, Project, Section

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
               "hook": "two songs' hooks at once"}
LAYER_ROLES = ("groove", "hook", "pad")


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
    return {**DEFAULTS, **project.lint}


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


def _seconds(grid: Grid, bar: float) -> float:
    return float(grid.time_at((bar - 1) * grid.beats_per_bar))


def _why(*items) -> str | None:
    for item in items:
        if item is not None and item.why:
            return item.why
    return None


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
    for p in sounding:
        role = project.role_of(p)
        section = project.section_at(p.at)
        if role not in LAYER_ROLES or section is None or section.instrumental is None:
            continue
        if project.song_of(p) == section.instrumental:
            continue
        owners = [o for o in sounding if project.song_of(o) == section.instrumental
                  and project.role_of(o) in LAYER_ROLES and _overlap(p, o)[1] - _overlap(p, o)[0] > 0]
        if not owners:
            continue
        loudest = max(o.level_db for o in owners)
        if _highpassed(p, s["layer_highpass_hz"]) and p.level_db <= loudest - s["layer_under_db"]:
            continue
        out.append(Finding("layer", "warning",
                           f"{_name(p)} layers a {role} over {section.instrumental}'s instrumental; "
                           f"high-pass it to {s['layer_highpass_hz']:g} Hz and sit it {s['layer_under_db']:g} dB "
                           f"under, or give a why", p.at, p.end, (p,), section.name, _why(p)))


def _owners(project: Project, s: dict, out: list[Finding]) -> None:
    """Vocals and low end that are not the section's declared owner."""
    for p in _sounding(project):
        section = project.section_at(p.at)
        if section is None:
            out.append(Finding("unplanned", "warning", f"{_name(p)} starts outside every section",
                               p.at, p.end, (p,), why=_why(p)))
            continue
        role, song = project.role_of(p), project.song_of(p)
        if project.songs[song].cameo:
            continue
        owner = {"vocal": section.vocal, "low-end": section.instrumental}.get(role, song)
        if owner is not None and song != owner and project.target_bus(p.bus) != "Backing":
            out.append(Finding("owner", "warning", f"{role} from {song} in {section.name}, which {owner} owns",
                               p.at, p.end, (p,), section.name, _why(p, section)))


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
                    out.append(Finding("short-block", "warning",
                                       f"{getattr(block[0], key)} holds the {key} for {bars:g} bars "
                                       f"({', '.join(x.name for x in block)}); commit to {s['block_bars']}",
                                       block[0].start, block[-1].end, section=block[0].name, why=_why(*block)))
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
        bars = straight[-1].end - straight[0].start
        if bars > s["fakeout_bars"]:
            out.append(Finding("fakeout", "warning",
                               f"{song} plays alone for {bars:g} bars before the mashup starts",
                               straight[0].start, straight[-1].end, section=straight[0].name, why=_why(*straight)))


def _songs(project: Project, s: dict, out: list[Finding]) -> None:
    core = [sid for sid, song in project.songs.items() if not song.cameo]
    if len(core) > 2:
        out.append(Finding("third-song", "warning",
                           f"{len(core)} core songs ({', '.join(core)}); mark the extras as cameos", 1, 1))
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
            out.append(Finding("cameo", "warning", f"{song.id} in the middle; deadpan keeps jokes to the bookends",
                               p.at, p.end, (p,), why=_why(p)))
        elif seconds > s["cameo_seconds"]:
            out.append(Finding("cameo", "warning",
                               f"{song.id} plays {seconds:.1f} s; a cameo beyond the pair stays a cue under "
                               f"{s['cameo_seconds']:g} s", p.at, p.end, (p,), why=_why(p)))


def _shape(project: Project, s: dict, out: list[Finding]) -> None:
    grid = Grid.from_dict(project.grid)
    end = project.end_bar()
    seconds = _seconds(grid, end) - min(0.0, _seconds(grid, 1))
    lo, hi = s["runtime"]
    if not lo <= seconds <= hi:
        out.append(Finding("runtime", "warning",
                           f"runs {int(seconds // 60)}:{seconds % 60:04.1f}, outside "
                           f"{int(lo // 60)}:{int(lo % 60):02d}–{int(hi // 60)}:{int(hi % 60):02d}", 1, end,
                           why=project.lint.get("runtime_why")))
    short = [p for p in _sounding(project) if p.bars < 1]
    bar = 1.0
    while bar < end:
        inside = [p for p in short if bar <= p.at < bar + 8]
        # One hit cut from several stems at once is one event, not several
        events = {round(p.at, 3) for p in inside}
        if len(events) > s["busy_per_8"]:
            out.append(Finding("busy", "warning",
                               f"{len(events)} cuts under a bar in bars {bar:g}–{bar + 7:g}",
                               bar, bar + 8, tuple(inside), why=_why(*inside)))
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
