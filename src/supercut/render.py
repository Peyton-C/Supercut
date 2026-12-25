"""Rendering a project: its sources loaded, placed through pcmusic.arrange, mixed and mastered.

The same project renders the same audio every time. Reverb seeds come from the mix
settings, and every stretched or shifted cut is cached under the project's folder, so
an audition of a few bars after a small change takes seconds.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields

import numpy as np

from pcmusic import analysis, arrange, audio, dsp, master, mixchain, sampler, stemfile, stretch
from pcmusic.drums import Hit
from pcmusic.grid import Grid
from pcmusic.midi import Note

from . import lint as lint_
from .project import Instrument, Pattern, Placement, Project, Source, save

CACHE = os.path.join("cache", "stretch")
RENDERS = "renders"
# The project as it was when a render was made, kept beside the audio so a later review can
# find where a bar of it has moved to
RENDERED_FROM = "rendered_from.json"
# A shot is shifted and filtered with this many seconds of its stem either side, so
# neither rings against the cut
SHOT_MARGIN = 0.25
# Auditions include this many bars before start so reverbs, throws and envelopes settle across the join
PRE_ROLL_BARS = 4.0
# The arrangement's name for what patterns play, which no source in a project can share
PATTERNS = "\0patterns"


def check_name(name: str, label: str = "render name") -> str:
    """Refuse empty names or paths that would escape renders/ or reviews/."""
    if not isinstance(name, str) or not name or name in (".", "..") or "/" in name or "\\" in name or "\0" in name:
        raise ValueError(f"invalid {label} {name!r}: use a simple folder name such as v1")
    return name


class Blocked(RuntimeError):
    """Lint found errors, so nothing was rendered."""

    def __init__(self, findings):
        self.findings = findings
        super().__init__("\n".join(f"{f.rule} at bar {f.start:g}: {f.message}" for f in findings))


class Unreviewed(RuntimeError):
    """A render asked for before the plan passed the structure review its setup needs."""


class _Files:
    """Audio read once per render, however many sources share a file."""

    def __init__(self, project: Project):
        self.project = project
        self.cache: dict[str, dict[str, np.ndarray]] = {}

    def stem_file(self, path: str) -> dict[str, np.ndarray]:
        if path not in self.cache:
            self.cache[path] = stemfile.read_stems(path, rate=self.project.rate)
        return self.cache[path]

    def file(self, path: str) -> np.ndarray:
        if path not in self.cache:
            self.cache[path] = {"": audio.read(path, rate=self.project.rate)}
        return self.cache[path][""]


def _sum(parts: list[np.ndarray]) -> np.ndarray:
    out = np.zeros((max(len(p) for p in parts), 2), np.float32)
    for part in parts:
        out[:len(part)] += part
    return out


def source_grid(project: Project, source: Source) -> Grid:
    if source.grid is not None:
        return Grid.from_dict(source.grid)
    return analysis.grid(analysis.read(project.resolve(source.analysis)))


def load_source(project: Project, source: Source, files: _Files, wanted: set[str]) -> arrange.Source:
    """The stems a render needs from one source, as pcmusic.arrange takes them."""
    if source.file:
        found = files.stem_file(project.resolve(source.file))
        missing = wanted - set(found)
        if missing:
            raise KeyError(f"{source.name}: {source.file} has no {', '.join(sorted(missing))} "
                           f"(has: {', '.join(found)})")
        stems = {name: found[name] for name in wanted}
    else:
        folder = project.resolve(source.folder)
        stems = {name: _sum([files.file(os.path.join(folder, f)) for f in source.stems[name]]) for name in wanted}
    vocal = tuple(name for name in stems if source.role(name) == "vocal")
    return arrange.Source(stems, source_grid(project, source), semitones=source.semitones, formant=vocal)


def effect(fx: list[dict]):
    """A placement's effects as one function of the cut audio and the rate, for pcmusic.arrange."""
    if not fx:
        return None

    def run(samples, rate):
        for f in fx:
            kind = f["type"]
            if kind == "highpass":
                samples = dsp.highpass(samples, rate, f["hz"], f.get("order", 4))
            elif kind == "lowpass":
                samples = dsp.lowpass(samples, rate, f["hz"], f.get("order", 4))
            elif kind == "bandpass":
                samples = dsp.bandpass(samples, rate, f["low"], f["high"], f.get("order", 3))
            elif kind == "bell":
                samples = dsp.bell(samples, rate, f["hz"], f["gain_db"], f.get("q", 1.0))
            elif kind == "shelf":
                samples = dsp.shelf(samples, rate, f["hz"], f["gain_db"], f.get("high", True), f.get("slope", 1.0))
            elif kind == "sweep":
                samples = dsp.sweep(samples, rate, f["start_hz"], f["end_hz"], f.get("order", 2))
            elif kind == "saturate":
                samples = dsp.saturate(samples, f["drive_db"])
            elif kind == "width":
                samples = dsp.width(samples, f["mid"], f["side"])
        return samples

    return run


def automation(project: Project, curve: dict | None, at: float):
    """A placement's gain curve as an effect on its cut, which starts at mashup bar `at`."""
    if curve is None:
        return None
    grid = Grid.from_dict(project.grid)
    rate = project.rate

    def sample(bar):
        return float(grid.time_at((bar - 1) * grid.beats_per_bar)) * rate

    origin = sample(at)

    def run(samples, _rate):
        n = len(samples)
        if "points" in curve:
            xs = [sample(bar) - origin for bar, _ in curve["points"]]
            db = np.interp(np.arange(n, dtype=np.float64), xs, [d for _, d in curve["points"]])
        else:
            db = np.zeros(n)
            for bar, value in curve["steps"]:
                db[max(0, int(round(sample(bar) - origin))):] = value
            gain = 10 ** (db / 20)
            size = int(curve["smooth_ms"] * 0.001 * rate)
            if size > 1:
                # Centred, with the ends held, so a step lands on its bar line
                padded = np.pad(gain, size, mode="edge")
                gain = np.convolve(padded, np.ones(size) / size, "same")[size:-size]
            return (samples * gain[:, None]).astype(np.float32)
        return (samples * (10 ** (db / 20))[:, None]).astype(np.float32)

    return run


def _chain(*steps):
    steps = [s for s in steps if s is not None]
    if not steps:
        return None

    def run(samples, rate):
        for step in steps:
            samples = step(samples, rate)
        return samples

    return run


def _options(p: Placement) -> dict:
    options = {"gain_db": p.gain_db, "effect": effect(p.fx)}
    if p.fade_in_ms is not None:
        options["fade_in_ms"] = p.fade_in_ms
    if p.fade_out_ms is not None:
        options["fade_out_ms"] = p.fade_out_ms
    return options


# A throw's hall stays in the stem its part came from
THROW_BY_ROLE = {"vocal": "Vocal Throws", "groove": "Drum Throws", "low-end": "Drum Throws"}


def _throw_bus(project: Project, p: Placement) -> str:
    return p.throw.get("bus") or THROW_BY_ROLE.get(project.role_of(p), "Other Throws")


def _throw_fx(fx: list[dict], frac: float) -> list[dict]:
    """Continue any sweep FX from `frac` of the way through the placement instead of restarting it."""
    if not fx or frac <= 0:
        return fx
    out = []
    for f in fx:
        if f["type"] == "sweep":
            start = f["start_hz"] * (f["end_hz"] / f["start_hz"]) ** frac
            out.append({**f, "start_hz": start})
        else:
            out.append(f)
    return out


def _place(project: Project, arrangement: arrange.Arrangement, p: Placement) -> None:
    base = _options(p)
    for r in range(p.repeat):
        at = p.at + r * p.bars
        # The curve is in mashup bars, so each repeat reads its own stretch of it
        options = {**base, "effect": _chain(base["effect"], automation(project, p.gain_curve, at))}
        arrangement.place(p.bus, p.source, p.stem, at, p.start, p.bars, **options)
        if p.throw is not None:
            # A throw sends the placement's tail, or the bars it names, to a hall
            bars = min(p.throw.get("bars", p.bars), p.bars)
            offset = p.bars - bars
            throw_fx = effect(_throw_fx(p.fx, offset / p.bars)) if offset > 0 else base["effect"]
            throw = {**base, "gain_db": p.gain_db + p.throw.get("gain_db", 0.0),
                     "effect": _chain(throw_fx, automation(project, p.gain_curve, at + offset))}
            arrangement.place(_throw_bus(project, p), p.source, p.stem, at + offset, p.start + offset, bars,
                              **throw)


def load_instrument(project: Project, inst: Instrument, source: arrange.Source) -> sampler.Instrument:
    """An instrument's one-shot, cut from its source's stem."""
    rate = project.rate
    stem = source.stems[inst.stem]
    first = int(round((inst.at_s - SHOT_MARGIN) * rate))
    last = int(round((inst.at_s + inst.length_ms / 1000 + SHOT_MARGIN) * rate))
    around = np.zeros((last - first, stem.shape[1]), np.float32)
    lo, hi = max(0, first), min(len(stem), last)
    if hi > lo:
        around[lo - first:hi - first] = stem[lo:hi]
    if source.semitones:
        around = stretch.stretch(around, rate, semitones=source.semitones, formant=inst.stem in source.formant,
                                 cache=project.resolve(CACHE))
    if inst.fx:
        around = effect(inst.fx)(around, rate)
    shot = sampler.cut(dsp.db_gain(around, inst.gain_db), rate, SHOT_MARGIN, inst.length_ms / 1000,
                       pitch=inst.pitch, fade_in_ms=inst.fade_in_ms, fade_out_ms=inst.fade_out_ms)
    if not shot.audio.any():
        raise ValueError(f"instruments.{inst.name}: {inst.source}/{inst.stem} is silent at {inst.at_s:g} s")
    return sampler.Instrument([shot], resample=inst.shift == "resample")


def play_pattern(project: Project, p: Pattern, inst: sampler.Instrument) -> np.ndarray:
    """A pattern's audio from its first bar, every repeat played in one go so a hit chokes
    the one before it across the bar line, and the last left to ring past the end."""
    grid = Grid.from_dict(project.grid)
    first = (p.at - 1) * grid.beats_per_bar
    events, gains, pans = [], [], []
    for r in range(p.repeat):
        for e in p.events:
            beat = first + r * p.bars * grid.beats_per_bar + e.beat
            events.append(Hit(p.instrument, beat, 0.0, 127) if e.pitch is None
                          else Note(beat, e.beats, e.pitch, 127))
            gains.append(e.gain_db)
            pans.append(e.pan)
    return sampler.play(inst, events, grid, project.rate, start=first, gains=gains, pans=pans,
                        choke=project.instruments[p.instrument].choke, cache=project.resolve(CACHE))


def _place_pattern(project: Project, arrangement: arrange.Arrangement, p: Pattern, inst: sampler.Instrument) -> None:
    """A pattern as a placement of silence its effect fills, so windows, gain curves and the
    mashup's length treat it as they treat any other placement."""
    played = play_pattern(project, p, inst)
    grid = arrangement.grid
    start = grid.time_at((p.at - 1) * grid.beats_per_bar)
    end = 1 + grid.beat_at(start + len(played) / project.rate) / grid.beats_per_bar

    def fill(silence, _rate):
        out = np.zeros((len(silence), max(silence.shape[1], played.shape[1])), np.float32)
        n = min(len(out), len(played))
        out[:n] = played[:n]
        return out

    # No fades: the shots carry their own, and one here would blunt a hit on the first beat
    arrangement.place(p.bus, PATTERNS, "", p.at, p.at, end - p.at, gain_db=p.gain_db, fade_in_ms=0.0,
                      fade_out_ms=0.0, effect=_chain(fill, automation(project, p.gain_curve, p.at)))


def arrangement(project: Project, start: float | None = None, end: float | None = None) -> arrange.Arrangement:
    """The project as a pcmusic Arrangement, with only the placements and patterns sounding in [start, end) when given."""
    def sounds(p):
        return (start is None or p.end > start) and (end is None or p.at < end)

    chosen = [p for p in project.placements if sounds(p)]
    wanted: dict[str, set[str]] = {}
    for p in chosen:
        wanted.setdefault(p.source, set()).add(p.stem)
    # A pattern's last hit rings past its end, so one that has just stopped still counts
    patterns = [p for p in project.patterns
                if (start is None or p.end + 1 > start) and (end is None or p.at < end)]
    played = {p.instrument: project.instruments[p.instrument] for p in patterns}
    for inst in played.values():
        wanted.setdefault(inst.source, set()).add(inst.stem)
    files = _Files(project)
    sources = {name: load_source(project, project.sources[name], files, stems) for name, stems in wanted.items()}
    instruments = {name: load_instrument(project, inst, sources[inst.source]) for name, inst in played.items()}
    if patterns:
        sources[PATTERNS] = arrange.Source({"": np.zeros((0, 2), np.float32)}, Grid.from_dict(project.grid))
    result = arrange.Arrangement(Grid.from_dict(project.grid), project.rate, sources,
                                 bars=project.end_bar() - 1, cache=project.resolve(CACHE))
    # Windows change only what is already on their buses, so a hit flagged after_windows
    # plays through a gate, as build_v5's pre-chorus stomps did over the gated 808
    for p in chosen:
        if not p.after_windows:
            _place(project, result, p)
    for p in patterns:
        if not p.after_windows:
            _place_pattern(project, result, p, instruments[p.instrument])
    for w in project.windows:
        options = {} if w.ramp_ms is None else {"ramp_ms": w.ramp_ms}
        result.window(w.buses, w.start, w.end, w.gain_db, **options)
    for p in chosen:
        if p.after_windows:
            _place(project, result, p)
    for p in patterns:
        if p.after_windows:
            _place_pattern(project, result, p, instruments[p.instrument])
    return result


def mix_settings(project: Project) -> mixchain.Settings:
    known = {f.name for f in fields(mixchain.Settings)}
    unknown = set(project.mix) - known
    if unknown:
        raise ValueError(f"mix: no setting {', '.join(sorted(unknown))} in pcmusic.mixchain")
    values = {k: tuple(v) if isinstance(v, list) else v for k, v in project.mix.items()}
    return mixchain.Settings(**values)


def master_settings(project: Project) -> tuple[master.Settings, float | None, float]:
    options = dict(project.master)
    target = options.pop("target", None)
    ceiling = options.pop("ceiling", -1.0)
    known = {f.name for f in fields(master.Settings)}
    unknown = set(options) - known
    if unknown:
        raise ValueError(f"master: no setting {', '.join(sorted(unknown))} in pcmusic.master")
    return master.Settings(**options), target, ceiling


@dataclass
class Render:
    folder: str
    stems: dict[str, np.ndarray]
    premaster: np.ndarray
    mastered: np.ndarray | None
    report: dict


def _bar_sample(project: Project, bar: float) -> int:
    grid = Grid.from_dict(project.grid)
    return max(0, int(round(float(grid.time_at((bar - 1) * grid.beats_per_bar)) * project.rate)))


def render(project: Project, name: str, *, start: float | None = None, end: float | None = None,
           do_master: bool | None = None, check: bool = True) -> Render:
    """Render the project, or the bars [start, end), into renders/<name>/.

    Lint errors block it. A full render is mastered by default and an audition is not,
    since mastering takes several passes of FFmpeg.
    """
    check_name(name)
    if start is not None and end is not None and end <= start:
        raise ValueError(f"end bar ({end:g}) must be after start bar ({start:g})")
    findings = lint_.lint(project)
    if check and lint_.blocking(findings):
        raise Blocked(lint_.blocking(findings))
    if check:
        # Imported here: review builds on render for its reference clips
        from . import review
        if not review.plan_passed(project):
            raise Unreviewed(f"setup {review.setup(project)} reviews the plan's structure before any audio; "
                             "make a structure packet for the plan and record its review")
    partial = start is not None or end is not None
    do_master = not partial if do_master is None else do_master

    # Include a pre-roll before start so throws, reverbs and dynamics settle across the bar line,
    # then slice buses to [roll, end) before mixchain so its percentile sidechains read active audio
    # instead of 95% silence from the rest of the song.
    roll_bar = min(start, max(1.0, start - PRE_ROLL_BARS)) if start is not None else None
    arr = arrangement(project, roll_bar, end)
    buses = arr.render()
    total = arr.length()
    roll_sample = min(total, _bar_sample(project, roll_bar)) if roll_bar is not None else 0
    first = min(total, _bar_sample(project, start)) if start is not None else 0
    last = min(total, _bar_sample(project, end)) if end is not None else total
    if last <= first:
        raise ValueError(f"bar range [{start if start is not None else 1:g}, {end if end is not None else project.end_bar():g}) "
                         "holds no audio in this project")

    # A project's own buses fold into the mix chain's, after their windows have run
    folded: dict[str, np.ndarray] = {}
    for bus, samples in buses.items():
        sliced = samples[roll_sample:last]
        target = project.target_bus(bus)
        folded[target] = sliced.copy() if target not in folded else folded[target] + sliced
    if not folded:
        folded["Drums"] = np.zeros((last - roll_sample, 2), np.float32)
    curve = arr.curve(project.curve)[roll_sample:last] if project.curve else None
    vocal_curve = arr.curve(project.vocal_curve)[roll_sample:last] if project.vocal_curve else None
    stems = mixchain.chain(folded, project.rate, mix_settings(project), curve=curve, vocal_curve=vocal_curve)
    premaster = mixchain.premaster(stems)

    # Crop the pre-roll off after the mix chain
    crop = first - roll_sample
    if crop > 0:
        stems = {k: v[crop:] for k, v in stems.items()}
        premaster = premaster[crop:]

    folder = project.resolve(os.path.join(RENDERS, name))
    os.makedirs(folder, exist_ok=True)
    audio.write(os.path.join(folder, "premaster.wav"), premaster, project.rate)
    for stem, samples in stems.items():
        audio.write(os.path.join(folder, f"{stem}.wav"), samples, project.rate)
    report = {"project_sha256": project.digest(), "partial": partial, "mastered": do_master,
              "bars": [start if start is not None else 1, end if end is not None else project.end_bar()],
              "seconds": round(len(premaster) / project.rate, 3),
              "findings": lint_.report(findings)}
    master_path = os.path.join(folder, "master.wav")
    mastered = None
    if do_master:
        settings, target, ceiling = master_settings(project)
        mastered, loud = master.master(premaster, project.rate, settings, target=target, ceiling=ceiling)
        audio.write(master_path, mastered, project.rate, codec="pcm_s24le")
        report["loudness"] = {"integrated": round(loud.integrated, 2), "range": round(loud.range, 2),
                             "true_peak": round(loud.true_peak, 2)}
    elif os.path.exists(master_path):
        # Never leave a stale master.wav from an earlier mastered render under the same name
        os.remove(master_path)
    save(os.path.join(folder, RENDERED_FROM), project.raw)
    with open(os.path.join(folder, "render.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return Render(folder, stems, premaster, mastered, report)

