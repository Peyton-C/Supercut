"""The roadmap: one row per section, made from the project file and put in every review prompt.

It says which song owns the vocal and the instrumental in each section, so a reviewer
is never asked which song a sound comes from. In the Dec 10 test, Argon and Hydrogen
credited the beat to whichever song the lyrics came from in four sections.
"""
from __future__ import annotations

from pcmusic.grid import Grid

from .lint import Finding
from .project import Project, Section

# Findings about the whole mashup, which belong to no one section
WHOLE = ("runtime", "third-song")


def _clock(seconds: float) -> str:
    seconds = max(0.0, seconds)
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def _sampled(project: Project, section: Section) -> str | None:
    """What patterns play in a section, by song: `kick, bass from Last Christmas`."""
    by_song: dict[str, list[str]] = {}
    for p in project.patterns:
        names = by_song.setdefault(project.songs[project.song_of(p)].title, [])
        if p.at < section.end and p.end > section.start and p.instrument not in names:
            names.append(p.instrument)
    return "; ".join(f"{', '.join(names)} from {song}" for song, names in by_song.items() if names) or None


def rows(project: Project, findings: list[Finding] | None = None) -> list[dict]:
    """Each section with its bars, times and owners, and the answered rule breaks inside it."""
    grid = Grid.from_dict(project.grid)

    def at(bar):
        return float(grid.time_at((bar - 1) * grid.beats_per_bar))

    def name(song):
        return project.songs[song].title if song else None

    out = []
    for section in sorted(project.sections, key=lambda s: s.start):
        breaks = [f"{f.rule}: {f.why}" for f in findings or ()
                  if f.why and f.rule not in WHOLE and section.start <= f.start < section.end]
        if section.why:
            breaks.insert(0, section.why)
        row = {"section": section.name, "bars": [section.start, section.end - section.start],
                    "time": [round(at(section.start), 2), round(at(section.end), 2)],
                    "vocal": name(section.vocal), "instrumental": name(section.instrumental),
                    "purpose": section.purpose, "breaks": breaks}
        if project.patterns:
            row["sampled"] = _sampled(project, section)
        out.append(row)
    return out


def markdown(project: Project, findings: list[Finding] | None = None) -> str:
    """The roadmap as a table, for prompts and for reading."""
    # A column only for a mashup with patterns, so the rest read as they did
    sampled = "Sampled | " if project.patterns else ""
    lines = [f"# {project.title}", "",
             "| Section | Bars | Time | Vocal | Instrumental | " + sampled + "Purpose | Rule breaks |",
             "| --- | --- | --- | --- | --- | --- | --- |" + (" --- |" if sampled else "")]
    for row in rows(project, findings):
        start, length = row["bars"]
        end = start + length - 1
        bars = f"{start:g}–{end:g}" if length != 1 else f"{start:g}"
        time = f"{_clock(row['time'][0])}–{_clock(row['time'][1])}"
        cells = [row["section"], bars, time, row["vocal"] or "none", row["instrumental"] or "none",
                 *([row["sampled"] or "none"] if sampled else []), row["purpose"] or "", "; ".join(row["breaks"])]
        lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
    whole = [f"{f.rule}: {f.why}" for f in findings or () if f.why and f.rule in WHOLE]
    if whole:
        lines += ["", "Whole mashup: " + "; ".join(whole)]
    return "\n".join(lines) + "\n"
