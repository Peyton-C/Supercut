"""The project file: one mashup as data.

Every pre-Supercut build was a script of place() calls followed by the same mix code,
so a one-bar change meant regenerating 15 to 33 KB of Python, and constants such as
No Comma's T0 were retyped into 30 scripts. Here the arrangement is a JSON document the
maker edits a few entries of, and Supercut renders it.

Errors name the path of the field at fault, such as `placements[12].source`, so the
model can fix the entry without reading the whole file back.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field

from pcmusic import sampler

SCHEMA = "supercut.project"
VERSION = 1

ROLES = ("groove", "low-end", "hook", "pad", "vocal", "fx")
TONES = ("serious", "deadpan", "collision")
# The maker and reviewer setups; see docs/review.md
SETUPS = (1, 2, 3, 4, 5)

# pcmusic.mixchain's buses. A project may add its own, each folding into one of these.
BUSES = ("Drums", "Bass", "Other", "Vocals", "Backing", "Vocal Throws", "Other Throws", "Drum Throws")
THROW_BUSES = ("Vocal Throws", "Other Throws", "Drum Throws")

# NI's slots have an obvious role. Any other stem name must declare one, since a guess
# from a name like "Loop" or "Sample" would let a clash past lint.
DEFAULT_ROLES = {"Drums": "groove", "Bass": "low-end", "Other": "hook", "Vocals": "vocal", "Mix": "fx"}

FX = {
    "highpass": {"hz"},
    "lowpass": {"hz"},
    "bandpass": {"low", "high"},
    "bell": {"hz", "gain_db"},
    "shelf": {"hz", "gain_db"},
    "sweep": {"start_hz", "end_hz"},
    "saturate": {"drive_db"},
    "width": {"mid", "side"},
}
FX_OPTIONAL = {"highpass": {"order"}, "lowpass": {"order"}, "bandpass": {"order"}, "bell": {"q"},
               "shelf": {"high", "slope"}, "sweep": {"order"}}


class ProjectError(ValueError):
    """A project file that cannot be used, with every problem found."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


@dataclass
class Song:
    id: str
    title: str
    artist: str | None = None
    cameo: bool = False


@dataclass
class Source:
    """A song's stems on its own grid. `like` borrows another source's files, grid and
    roles, so a pitch-shifted copy is one line."""

    name: str
    song: str
    file: str | None = None
    folder: str | None = None
    stems: dict[str, list[str]] = field(default_factory=dict)
    grid: dict | None = None
    analysis: str | None = None
    semitones: float = 0.0
    roles: dict[str, str] = field(default_factory=dict)
    like: str | None = None

    def role(self, stem: str) -> str | None:
        return self.roles.get(stem, DEFAULT_ROLES.get(stem))


@dataclass
class Section:
    name: str
    start: float
    bars: float
    vocal: str | None = None
    instrumental: str | None = None
    purpose: str | None = None
    why: str | None = None

    @property
    def end(self) -> float:
        return self.start + self.bars


@dataclass
class Placement:
    index: int
    bus: str
    source: str
    stem: str
    at: float
    start: float
    bars: float
    gain_db: float = 0.0
    fade_in_ms: float | None = None
    fade_out_ms: float | None = None
    fx: list[dict] = field(default_factory=list)
    gain_curve: dict | None = None
    throw: dict | None = None
    repeat: int = 1
    after_windows: bool = False
    why: str | None = None

    @property
    def end(self) -> float:
        return self.at + self.bars * self.repeat

    @property
    def level_db(self) -> float:
        return self.gain_db


@dataclass
class Instrument:
    """A one-shot cut from a source's stem. With a `pitch` it plays notes as well as hits."""

    name: str
    source: str
    stem: str
    at_s: float             # seconds into the stem, as hits are found, not bars
    length_ms: float
    gain_db: float = 0.0
    pitch: float | None = None
    shift: str = "resample"
    fade_in_ms: float = sampler.FADE_IN_MS
    fade_out_ms: float = sampler.FADE_OUT_MS
    choke: bool = True
    fx: list[dict] = field(default_factory=list)


@dataclass
class Event:
    """One hit or note of a pattern, `beat` counted from the pattern's start."""

    beat: float
    gain_db: float = 0.0
    pan: float = 0.0
    beats: float | None = None      # a note's length and pitch, None on a hit
    pitch: float | None = None


@dataclass
class Pattern:
    """An instrument sequenced on the mashup's grid. It carries its instrument's source, stem
    and effects, so lint and review read it as they read a placement."""

    index: int
    bus: str
    instrument: str
    at: float
    bars: float
    events: list[Event]
    source: str = ""
    stem: str = ""
    fx: list[dict] = field(default_factory=list)
    level_db: float = 0.0   # its loudest hit against the level the sound has in its song
    repeat: int = 1
    gain_db: float = 0.0
    gain_curve: dict | None = None
    after_windows: bool = False
    why: str | None = None

    @property
    def end(self) -> float:
        return self.at + self.bars * self.repeat


@dataclass
class Window:
    buses: tuple[str, ...]
    start: float
    end: float
    gain_db: float
    ramp_ms: float | None = None


@dataclass
class Project:
    path: str | None
    title: str
    grid: dict
    songs: dict[str, Song]
    sources: dict[str, Source]
    sections: list[Section]
    placements: list[Placement]
    windows: list[Window]
    instruments: dict[str, Instrument] = field(default_factory=dict)
    patterns: list[Pattern] = field(default_factory=list)
    artist: str | None = None
    tone: str = "serious"
    rate: int = 44_100
    bars: float | None = None
    buses: dict[str, str] = field(default_factory=dict)
    curve: list[tuple[float, float]] = field(default_factory=list)
    vocal_curve: list[tuple[float, float]] = field(default_factory=list)
    mix: dict = field(default_factory=dict)
    master: dict = field(default_factory=dict)
    lint: dict = field(default_factory=dict)
    export: dict = field(default_factory=dict)
    approved: str | None = None
    raw: dict = field(default_factory=dict)

    def digest(self) -> str | None:
        """What the project renders, as a hash, so a render can be matched to the project that made it."""
        return self.raw.get("_sha256")

    @property
    def parts(self) -> list[Placement | Pattern]:
        """Everything that sounds: what is placed and what is played."""
        return [*self.placements, *self.patterns]

    @property
    def folder(self) -> str:
        return os.path.dirname(os.path.abspath(self.path)) if self.path else os.getcwd()

    def resolve(self, path: str) -> str:
        """A path from the file: `~` expanded, and relative to the project's folder."""
        path = os.path.expanduser(path)
        return path if os.path.isabs(path) else os.path.join(self.folder, path)

    def song_of(self, part: Placement | Pattern) -> str:
        return self.sources[part.source].song

    def role_of(self, part: Placement | Pattern) -> str | None:
        return self.sources[part.source].role(part.stem)

    def target_bus(self, bus: str) -> str:
        """The mixchain bus a project bus folds into."""
        return self.buses.get(bus, bus)

    def end_bar(self) -> float:
        """The bar the mashup ends on: `bars` after bar 1, or the last section, placement or pattern."""
        if self.bars is not None:
            return 1 + self.bars
        ends = [s.end for s in self.sections] + [p.end for p in self.parts]
        return max(ends, default=1.0)

    def section_at(self, bar: float) -> Section | None:
        for section in self.sections:
            if section.start <= bar < section.end:
                return section
        return None


class _Reader:
    """Pulls typed fields out of the JSON, collecting problems instead of stopping at the first."""

    def __init__(self):
        self.problems: list[str] = []

    def fail(self, path: str, message: str) -> None:
        self.problems.append(f"{path}: {message}")

    def get(self, obj: dict, key: str, path: str, kinds, *, required=False, default=None):
        if key not in obj or obj[key] is None:
            if required:
                self.fail(f"{path}.{key}" if path else key, "is required")
            return default
        value = obj[key]
        kinds = kinds if isinstance(kinds, tuple) else (kinds,)
        # JSON has no int/float split worth enforcing, but a bool is not a number
        if float in kinds and isinstance(value, int) and not isinstance(value, bool):
            return float(value)
        if not isinstance(value, kinds) or (isinstance(value, bool) and bool not in kinds):
            names = " or ".join("number" if k is float else k.__name__ for k in kinds)
            self.fail(f"{path}.{key}" if path else key, f"must be {names}")
            return default
        return value

    def unknown(self, obj: dict, known: set[str], path: str) -> None:
        for key in obj:
            if key not in known:
                self.fail(f"{path}.{key}" if path else key, "is not a field Supercut knows")


def _keyframes(r: _Reader, value, path: str) -> list[tuple[float, float]]:
    out = []
    if value is None:
        return out
    if not isinstance(value, list):
        r.fail(path, "must be a list of [bar, dB] pairs")
        return out
    for i, pair in enumerate(value):
        if (not isinstance(pair, list) or len(pair) != 2
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in pair)):
            r.fail(f"{path}[{i}]", "must be [bar, dB]")
        else:
            out.append((float(pair[0]), float(pair[1])))
    return out


def _fx(r: _Reader, value, path: str) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        r.fail(path, "must be a list of effects")
        return []
    out = []
    for i, fx in enumerate(value):
        p = f"{path}[{i}]"
        if not isinstance(fx, dict) or fx.get("type") not in FX:
            r.fail(p, f"needs a type, one of {', '.join(FX)}")
            continue
        kind = fx["type"]
        missing = FX[kind] - set(fx)
        extra = set(fx) - FX[kind] - FX_OPTIONAL.get(kind, set()) - {"type"}
        if missing:
            r.fail(p, f"{kind} needs {', '.join(sorted(missing))}")
        if extra:
            r.fail(p, f"{kind} takes no {', '.join(sorted(extra))}")
        out.append(fx)
    return out


def _gain_curve(r: _Reader, value, path: str) -> dict | None:
    """Automation on one placement, in mashup bars: `steps` held from each bar to the
    next and smoothed over `smooth_ms`, as the builds set a section's vocal level, or
    `points` joined in straight lines of dB, for a ramp."""
    if value is None:
        return None
    if not isinstance(value, dict) or len({"steps", "points"} & set(value)) != 1:
        r.fail(path, "must hold either steps or points, as [bar, dB] pairs")
        return None
    r.unknown(value, {"steps", "points", "smooth_ms"}, path)
    kind = "steps" if "steps" in value else "points"
    pairs = _keyframes(r, value[kind], f"{path}.{kind}")
    if not pairs:
        r.fail(f"{path}.{kind}", "needs at least one [bar, dB]")
    smooth = r.get(value, "smooth_ms", path, float, default=0.0)
    if kind == "points" and smooth:
        r.fail(f"{path}.smooth_ms", "only smooths steps")
    return {kind: sorted(pairs), "smooth_ms": smooth}


SHIFTS = {"resample": sampler.MAX_RESAMPLE, "stretch": sampler.MAX_SHIFT}


def _stem(r: _Reader, sources: dict[str, Source], name: str, stem: str, path: str) -> None:
    """Checks that a placement's or an instrument's source and stem are there, and that the stem has a role."""
    source = sources.get(name)
    if name and source is None:
        r.fail(f"{path}.source", f"no source {name!r}")
    elif source and source.folder and stem not in source.stems:
        r.fail(f"{path}.stem", f"{name!r} has no stem {stem!r} (has: {', '.join(source.stems)})")
    elif source and source.file and source.role(stem) is None:
        r.fail(f"sources.{name}.roles.{stem}", f"is needed, one of {', '.join(ROLES)}")


def _instruments(r: _Reader, value: dict, sources: dict[str, Source]) -> dict[str, Instrument]:
    out = {}
    for name, s in value.items():
        p = f"instruments.{name}"
        if not isinstance(s, dict):
            r.fail(p, "must be an object")
            continue
        r.unknown(s, {"source", "stem", "at_s", "length_ms", "gain_db", "pitch", "shift", "fade_in_ms",
                      "fade_out_ms", "choke", "fx"}, p)
        inst = Instrument(
            name=name, source=r.get(s, "source", p, str, required=True, default=""),
            stem=r.get(s, "stem", p, str, required=True, default=""),
            at_s=r.get(s, "at_s", p, float, required=True, default=0.0),
            length_ms=r.get(s, "length_ms", p, float, required=True, default=1.0),
            gain_db=r.get(s, "gain_db", p, float, default=0.0), pitch=r.get(s, "pitch", p, float),
            shift=r.get(s, "shift", p, str, default="resample"),
            fade_in_ms=r.get(s, "fade_in_ms", p, float, default=sampler.FADE_IN_MS),
            fade_out_ms=r.get(s, "fade_out_ms", p, float, default=sampler.FADE_OUT_MS),
            choke=r.get(s, "choke", p, bool, default=True), fx=_fx(r, s.get("fx"), f"{p}.fx"))
        _stem(r, sources, inst.source, inst.stem, p)
        if inst.at_s < 0:
            r.fail(f"{p}.at_s", "must be 0 or more")
        if inst.length_ms <= 0:
            r.fail(f"{p}.length_ms", "must be more than 0")
        if inst.shift not in SHIFTS:
            r.fail(f"{p}.shift", f"must be one of {', '.join(SHIFTS)}")
        # The shot is filtered with some of the stem either side, which a glide would cross too
        if any(fx["type"] == "sweep" for fx in inst.fx):
            r.fail(f"{p}.fx", "a one-shot takes no sweep")
        out[name] = inst
    return out


def _number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _events(r: _Reader, s: dict, path: str) -> list[Event]:
    """A pattern's `hits`, each a beat or an object, or `notes`, each [beat, beats, pitch] or an object."""
    if len({"hits", "notes"} & set(s)) != 1:
        r.fail(path, "must hold either hits or notes")
        return []
    kind = "hits" if "hits" in s else "notes"
    if not isinstance(s[kind], list) or not s[kind]:
        r.fail(f"{path}.{kind}", "must be a list with at least one in it")
        return []
    needed = ("beat",) if kind == "hits" else ("beat", "beats", "pitch")
    out = []
    for i, e in enumerate(s[kind]):
        p = f"{path}.{kind}[{i}]"
        if kind == "hits" and _number(e):
            e = {"beat": e}
        elif kind == "notes" and isinstance(e, list) and len(e) == 3:
            e = dict(zip(needed, e))
        if not isinstance(e, dict):
            r.fail(p, "must be a beat, or an object with one" if kind == "hits"
                   else "must be [beat, beats, pitch], or an object with them")
            continue
        r.unknown(e, {*needed, "gain_db", "pan"}, p)
        values = {k: r.get(e, k, p, float, required=True) for k in needed}
        if None in values.values():
            continue
        event = Event(**values, gain_db=r.get(e, "gain_db", p, float, default=0.0),
                      pan=r.get(e, "pan", p, float, default=0.0))
        if not -1 <= event.pan <= 1:
            r.fail(f"{p}.pan", "runs from -1, left, to 1, right")
        if event.beats is not None and event.beats <= 0:
            r.fail(f"{p}.beats", "must be more than 0")
        out.append(event)
    return out


def _patterns(r: _Reader, value: list, instruments: dict[str, Instrument], buses: set[str],
              beats_per_bar) -> list[Pattern]:
    out = []
    for i, s in enumerate(value):
        p = f"patterns[{i}]"
        if not isinstance(s, dict):
            r.fail(p, "must be an object")
            continue
        r.unknown(s, {"bus", "instrument", "at", "bars", "repeat", "hits", "notes", "gain_db", "gain_curve",
                      "after_windows", "why"}, p)
        pattern = Pattern(
            index=i, bus=r.get(s, "bus", p, str, required=True, default=""),
            instrument=r.get(s, "instrument", p, str, required=True, default=""),
            at=r.get(s, "at", p, float, required=True, default=1.0),
            bars=r.get(s, "bars", p, float, required=True, default=1.0), events=_events(r, s, p),
            repeat=r.get(s, "repeat", p, int, default=1), gain_db=r.get(s, "gain_db", p, float, default=0.0),
            gain_curve=_gain_curve(r, s.get("gain_curve"), f"{p}.gain_curve"),
            after_windows=r.get(s, "after_windows", p, bool, default=False), why=r.get(s, "why", p, str))
        if pattern.bus and pattern.bus not in buses:
            r.fail(f"{p}.bus", f"no bus {pattern.bus!r}; declare it under buses or use one of {', '.join(BUSES)}")
        if pattern.bars <= 0:
            r.fail(f"{p}.bars", "must be more than 0")
        if pattern.repeat < 1:
            r.fail(f"{p}.repeat", "must be 1 or more")
        inst = instruments.get(pattern.instrument)
        if pattern.instrument and inst is None:
            r.fail(f"{p}.instrument", f"no instrument {pattern.instrument!r} in instruments")
        if inst:
            pattern.source, pattern.stem, pattern.fx = inst.source, inst.stem, inst.fx
            pattern.level_db = (pattern.gain_db + inst.gain_db
                                + max((e.gain_db for e in pattern.events), default=0.0))
        kind = "hits" if "hits" in s else "notes"
        if kind == "notes" and inst and inst.pitch is None:
            r.fail(f"instruments.{inst.name}.pitch", f"is needed, since {p} plays notes with it")
        for event in pattern.events:
            # A beat past the end would land inside the next repeat, where the maker did not write it
            if _number(beats_per_bar) and not 0 <= event.beat < pattern.bars * beats_per_bar:
                r.fail(f"{p}.{kind}", f"beat {event.beat:g} is outside the pattern, "
                                      f"0 up to {pattern.bars * beats_per_bar:g}")
            if event.pitch is not None and inst and inst.pitch is not None and inst.shift in SHIFTS \
                    and abs(event.pitch - inst.pitch) > SHIFTS[inst.shift]:
                r.fail(f"{p}.{kind}", f"note {event.pitch:g} is over {SHIFTS[inst.shift]:g} semitones from "
                                      f"{inst.name}'s {inst.pitch:g}, too far to {inst.shift}")
        out.append(pattern)
    return out


def parse(doc: dict, path: str | None = None) -> Project:
    """A Project from the JSON document, or a ProjectError listing every problem."""
    r = _Reader()
    if not isinstance(doc, dict):
        raise ProjectError(["the project file must be a JSON object"])
    if doc.get("schema") != SCHEMA:
        r.fail("schema", f"must be {SCHEMA!r}")
    if doc.get("version") != VERSION:
        r.fail("version", f"must be {VERSION}; this Supercut reads version {VERSION} only")
    r.unknown(doc, {"schema", "version", "title", "artist", "tone", "rate", "grid", "bars", "songs",
                    "sources", "sections", "buses", "placements", "instruments", "patterns", "windows", "curve", "vocal_curve",
                    "mix", "master", "lint", "export", "approved", "setup", "_sha256"}, "")

    title = r.get(doc, "title", "", str, required=True, default="")
    tone = r.get(doc, "tone", "", str, default="serious")
    if tone not in TONES:
        r.fail("tone", f"must be one of {', '.join(TONES)}")
    setup = doc.get("setup", 2)
    if isinstance(setup, bool) or setup not in SETUPS:
        r.fail("setup", f"must be one of {', '.join(map(str, SETUPS))}")
    grid = r.get(doc, "grid", "", dict, required=True, default={})
    if grid and ("bpm" not in grid or "beat_zero" not in grid):
        r.fail("grid", "needs bpm and beat_zero, as pcmusic's grid does")

    songs: dict[str, Song] = {}
    for sid, s in (r.get(doc, "songs", "", dict, required=True, default={}) or {}).items():
        p = f"songs.{sid}"
        if not isinstance(s, dict):
            r.fail(p, "must be an object")
            continue
        r.unknown(s, {"title", "artist", "cameo"}, p)
        songs[sid] = Song(sid, r.get(s, "title", p, str, required=True, default=sid),
                          r.get(s, "artist", p, str), r.get(s, "cameo", p, bool, default=False))

    raw_sources = r.get(doc, "sources", "", dict, required=True, default={}) or {}
    sources: dict[str, Source] = {}
    for name, s in raw_sources.items():
        p = f"sources.{name}"
        if not isinstance(s, dict):
            r.fail(p, "must be an object")
            continue
        r.unknown(s, {"song", "file", "folder", "stems", "grid", "analysis", "semitones", "roles", "like"}, p)
        stems = {}
        for stem, files in (r.get(s, "stems", p, dict, default={}) or {}).items():
            files = [files] if isinstance(files, str) else files
            if not isinstance(files, list) or not files or not all(isinstance(f, str) for f in files):
                r.fail(f"{p}.stems.{stem}", "must be a file name or a list of them, summed")
                continue
            stems[stem] = files
        roles = r.get(s, "roles", p, dict, default={}) or {}
        for stem, role in roles.items():
            if role not in ROLES:
                r.fail(f"{p}.roles.{stem}", f"must be one of {', '.join(ROLES)}")
        sources[name] = Source(
            name=name, song=r.get(s, "song", p, str, default=None), file=r.get(s, "file", p, str),
            folder=r.get(s, "folder", p, str), stems=stems, grid=r.get(s, "grid", p, dict),
            analysis=r.get(s, "analysis", p, str), semitones=r.get(s, "semitones", p, float, default=0.0),
            roles=dict(roles), like=r.get(s, "like", p, str))

    # `like` copies what the source leaves out from the one it names
    for name, source in sources.items():
        seen, base = {name}, source
        while base.like:
            if base.like not in sources:
                r.fail(f"sources.{base.name}.like", f"no source {base.like!r}")
                break
            if base.like in seen:
                r.fail(f"sources.{name}.like", "goes round in a circle")
                break
            seen.add(base.like)
            base = sources[base.like]
            source.song = source.song or base.song
            if not (source.file or source.folder):
                source.file, source.folder = base.file, base.folder
                source.stems = source.stems or dict(base.stems)
            source.grid = source.grid or base.grid
            source.analysis = source.analysis or base.analysis
            source.roles = {**base.roles, **source.roles}
        if base is not source:
            # A source with no song of its own is its own song, so the copy shares it
            source.song = source.song or base.song or base.name

    for name, source in sources.items():
        p = f"sources.{name}"
        source.song = source.song or name
        if source.song not in songs:
            r.fail(f"{p}.song", f"no song {source.song!r} in songs")
        if bool(source.file) == bool(source.folder):
            r.fail(p, "needs a stem file as `file` or a multitrack `folder`, not both")
        if source.folder and not source.stems:
            r.fail(f"{p}.stems", "a folder needs its stems named, each a file or a list summed")
        if source.grid is None and source.analysis is None:
            r.fail(p, "needs a `grid` or a pcmusic `analysis` file")
        for stem in source.stems:
            if source.role(stem) is None:
                r.fail(f"{p}.roles.{stem}", f"is needed, one of {', '.join(ROLES)}")

    buses = r.get(doc, "buses", "", dict, default={}) or {}
    for bus, target in buses.items():
        if target not in BUSES:
            r.fail(f"buses.{bus}", f"must fold into one of {', '.join(BUSES)}")
        if bus in BUSES:
            r.fail(f"buses.{bus}", "is already one of the mix chain's buses")
    all_buses = set(BUSES) | set(buses)

    sections = []
    for i, s in enumerate(r.get(doc, "sections", "", list, default=[]) or []):
        p = f"sections[{i}]"
        if not isinstance(s, dict):
            r.fail(p, "must be an object")
            continue
        r.unknown(s, {"name", "start", "bars", "vocal", "instrumental", "purpose", "why"}, p)
        section = Section(r.get(s, "name", p, str, required=True, default=f"Section {i + 1}"),
                          r.get(s, "start", p, float, required=True, default=1.0),
                          r.get(s, "bars", p, float, required=True, default=1.0),
                          r.get(s, "vocal", p, str), r.get(s, "instrumental", p, str),
                          r.get(s, "purpose", p, str), r.get(s, "why", p, str))
        for key in ("vocal", "instrumental"):
            owner = getattr(section, key)
            if owner is not None and owner not in songs:
                r.fail(f"{p}.{key}", f"no song {owner!r} in songs")
        if section.bars <= 0:
            r.fail(f"{p}.bars", "must be more than 0")
        sections.append(section)

    placements = []
    for i, s in enumerate(r.get(doc, "placements", "", list, default=[]) or []):
        p = f"placements[{i}]"
        if not isinstance(s, dict):
            r.fail(p, "must be an object")
            continue
        r.unknown(s, {"bus", "source", "stem", "at", "from", "bars", "gain_db", "fade_in_ms", "fade_out_ms",
                      "fx", "gain_curve", "throw", "repeat", "after_windows", "why"}, p)
        placement = Placement(
            index=i, bus=r.get(s, "bus", p, str, required=True, default=""),
            source=r.get(s, "source", p, str, required=True, default=""),
            stem=r.get(s, "stem", p, str, required=True, default=""),
            at=r.get(s, "at", p, float, required=True, default=1.0),
            start=r.get(s, "from", p, float, required=True, default=1.0),
            bars=r.get(s, "bars", p, float, required=True, default=1.0),
            gain_db=r.get(s, "gain_db", p, float, default=0.0),
            fade_in_ms=r.get(s, "fade_in_ms", p, float), fade_out_ms=r.get(s, "fade_out_ms", p, float),
            fx=_fx(r, s.get("fx"), f"{p}.fx"), gain_curve=_gain_curve(r, s.get("gain_curve"), f"{p}.gain_curve"),
            throw=r.get(s, "throw", p, dict),
            repeat=r.get(s, "repeat", p, int, default=1),
            after_windows=r.get(s, "after_windows", p, bool, default=False), why=r.get(s, "why", p, str))
        if placement.bus and placement.bus not in all_buses:
            r.fail(f"{p}.bus", f"no bus {placement.bus!r}; declare it under buses or use one of {', '.join(BUSES)}")
        _stem(r, sources, placement.source, placement.stem, p)
        if placement.bars <= 0:
            r.fail(f"{p}.bars", "must be more than 0")
        if placement.repeat < 1:
            r.fail(f"{p}.repeat", "must be 1 or more")
        if placement.throw is not None:
            r.unknown(placement.throw, {"bus", "gain_db", "bars"}, f"{p}.throw")
            tb = placement.throw.get("bus")
            if tb is not None and tb not in all_buses:
                r.fail(f"{p}.throw.bus", f"no bus {tb!r}")
        placements.append(placement)

    instruments = _instruments(r, r.get(doc, "instruments", "", dict, default={}) or {}, sources)
    patterns = _patterns(r, r.get(doc, "patterns", "", list, default=[]) or [], instruments, all_buses,
                         (grid or {}).get("beats_per_bar", 4))

    windows = []
    for i, s in enumerate(r.get(doc, "windows", "", list, default=[]) or []):
        p = f"windows[{i}]"
        if not isinstance(s, dict):
            r.fail(p, "must be an object")
            continue
        r.unknown(s, {"buses", "start", "end", "gain_db", "ramp_ms"}, p)
        names = s.get("buses")
        names = [names] if isinstance(names, str) else names
        if not isinstance(names, list) or not names:
            r.fail(f"{p}.buses", "must be a bus or a list of them")
            names = []
        for bus in names:
            if bus not in all_buses:
                r.fail(f"{p}.buses", f"no bus {bus!r}")
        window = Window(tuple(names), r.get(s, "start", p, float, required=True, default=1.0),
                        r.get(s, "end", p, float, required=True, default=1.0),
                        r.get(s, "gain_db", p, float, required=True, default=0.0), r.get(s, "ramp_ms", p, float))
        if window.end <= window.start:
            r.fail(p, "ends before it starts")
        windows.append(window)

    project = Project(
        path=path, title=title, grid=grid or {}, songs=songs, sources=sources, sections=sections,
        placements=placements, windows=windows, instruments=instruments, patterns=patterns,
        artist=r.get(doc, "artist", "", str), tone=tone,
        rate=r.get(doc, "rate", "", int, default=44_100), bars=r.get(doc, "bars", "", float), buses=buses,
        curve=_keyframes(r, doc.get("curve"), "curve"), vocal_curve=_keyframes(r, doc.get("vocal_curve"), "vocal_curve"),
        mix=r.get(doc, "mix", "", dict, default={}) or {}, master=r.get(doc, "master", "", dict, default={}) or {},
        lint=r.get(doc, "lint", "", dict, default={}) or {},
        export=r.get(doc, "export", "", dict, default={}) or {}, approved=r.get(doc, "approved", "", str), raw=doc)
    if r.problems:
        raise ProjectError(r.problems)
    return project


def load(path: str) -> Project:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as e:
        raise ProjectError([f"{path}: not JSON ({e})"]) from None
    if isinstance(doc, dict):
        doc["_sha256"] = sound_digest(doc)
    return parse(doc, path)


# Fields that change no audio: approving a render or retagging it leaves the render current
NOT_SOUND = ("approved", "export", "setup", "_sha256")


def sound_digest(doc: dict) -> str:
    """The SHA-256 of what the project renders, ignoring layout and the fields that change no audio."""
    kept = {k: v for k, v in doc.items() if k not in NOT_SOUND}
    return hashlib.sha256(json.dumps(kept, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def new(title: str, songs: dict, grid: dict, *, tone: str = "serious") -> dict:
    """An empty project document, ready for sources and sections."""
    return {"schema": SCHEMA, "version": VERSION, "title": title, "tone": tone, "grid": grid,
            "songs": songs, "sources": {}, "sections": [], "placements": [], "instruments": {}, "patterns": [], "windows": [], "curve": []}


def save(path: str, doc: dict) -> None:
    """Write the document with one placement or section a line, so a diff shows what the maker changed."""
    lines = ["{"]
    items = [(k, v) for k, v in doc.items() if k != "_sha256"]
    for n, (key, value) in enumerate(items):
        comma = "," if n < len(items) - 1 else ""
        if isinstance(value, list) and value and all(isinstance(v, (dict, list)) for v in value):
            rows = [f"    {json.dumps(v, ensure_ascii=False)}" for v in value]
            lines.append(f"  {json.dumps(key)}: [\n" + ",\n".join(rows) + f"\n  ]{comma}")
        else:
            text = json.dumps(value, indent=2, ensure_ascii=False).replace("\n", "\n  ")
            lines.append(f"  {json.dumps(key)}: {text}{comma}")
    lines.append("}")
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, path)
