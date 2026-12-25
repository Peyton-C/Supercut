"""The roadmap: one row per section, made from the project file and put in every review prompt.

It says which song owns the vocal and the instrumental in each section, and what else is
placed there, so a reviewer is never asked which song a sound comes from. In the Dec 10 test, Argon and Hydrogen
credited the beat to whichever song the lyrics came from in four sections.
"""
from __future__ import annotations

from pcmusic.grid import Grid

from .lint import OWNER_ROLES, Finding, _covered, _settings, _sounding, silent_owner
from .project import Pattern, Project, Section, clock

# Findings about the whole mashup, which belong to no one section
WHOLE = ("runtime", "third-song")


def _sampled(project: Project, section: Section) -> str | None:
    """What patterns play in a section, by song: `kick, bass from Last Christmas`."""
    by_song: dict[str, list[str]] = {}
    for p in project.patterns:
        names = by_song.setdefault(project.songs[project.song_of(p)].title, [])
        if p.at < section.end and p.end > section.start and p.instrument not in names:
            names.append(p.instrument)
    return "; ".join(f"{', '.join(names)} from {song}" for song, names in by_song.items() if names) or None


def _also(project: Project, section: Section) -> str | None:
    """What is placed in a section past the song it names for the vocal and the instrumental:
    `Vocals (backing) from Kylie`. Patterns have the Sampled column.

    Backing vocals never clash, so lint passes over them, and Supercut x Can't Get You Out
    of My Head told its reviewers its last section had no vocal while both songs sang there."""
    spans: dict[tuple[str, str], list] = {}
    for p in _sounding(project):
        song, role = project.song_of(p), project.role_of(p)
        if isinstance(p, Pattern) or song == (section.vocal if role == "vocal" else section.instrumental):
            continue
        if min(p.end, section.end) > max(p.at, section.start):
            backing = " (backing)" if project.target_bus(p.bus) == "Backing" else ""
            spans.setdefault((song, p.stem + backing), []).append((p.at, p.end))
    by_song: dict[str, list[str]] = {}
    for (song, stem), played in spans.items():
        # A pickup into the next section is not worth a reviewer's time, but a cameo is always short
        if (project.songs[song].cameo
                or _covered(section.start, section.end, played) > _settings(project)["overlap_bars"]):
            by_song.setdefault(project.songs[song].title, []).append(stem)
    return "; ".join(f"{', '.join(stems)} from {song}" for song, stems in by_song.items()) or None


def _in_section(f: Finding, section: Section) -> bool:
    if f.section:
        return f.section == section.name and f.start < section.end and f.end > section.start
    return section.start <= f.start < section.end


def rows(project: Project, findings: list[Finding] | None = None) -> list[dict]:
    """Each section with its bars, times and owners, and the answered rule breaks inside it."""
    grid = Grid.from_dict(project.grid)

    def at(bar):
        return float(grid.time_at((bar - 1) * grid.beats_per_bar))

    def name(song):
        return project.songs[song].title if song else None

    out = []
    for section in sorted(project.sections, key=lambda s: s.start):
        sec_findings = [f for f in findings or ()
                        if f.why and f.rule not in WHOLE and _in_section(f, section)]
        breaks = [f"{f.rule}: {f.why}" for f in sec_findings]
        if section.why and not any(f.why == section.why for f in sec_findings):
            breaks.insert(0, section.why)
        row = {"section": section.name, "bars": [section.start, section.end - section.start],
                    "time": [round(at(section.start), 2), round(at(section.end), 2)],
                    "vocal": name(section.vocal), "instrumental": name(section.instrumental),
                    "purpose": section.purpose, "breaks": breaks}
        silent = [key for key in OWNER_ROLES if silent_owner(project, section, key)]
        if silent:
            row["not_playing"] = silent
        if also := _also(project, section):
            row["also"] = also
        if project.patterns:
            row["sampled"] = _sampled(project, section)
        out.append(row)
    return out


def _bar_span(start: float, length: float) -> str:
    whole = abs(start - round(start)) < 1e-6 and abs(length - round(length)) < 1e-6
    if whole and length >= 1:
        end = start + length - 1
        return f"{start:g}–{end:g}" if length != 1 else f"{start:g}"
    return f"{start:g}–{start + length:g}"


def markdown(project: Project, findings: list[Finding] | None = None, *, plan: bool = False) -> str:
    """The roadmap as a table, for prompts and for reading. As a `plan` it is the sections as
    written, with nothing said of what has been placed so far."""
    table = rows(project, findings)
    # A column only for a mashup that has something to put in it, so the rest read as they did
    also = "Also playing | " if not plan and any(row.get("also") for row in table) else ""
    sampled = "Sampled | " if project.patterns else ""

    def owner(row, key):
        silent = not plan and key in row.get("not_playing", ())
        return (row[key] or "none") + (" (planned, not playing)" if silent else "")

    lines = [f"# {project.title}", "",
             "| Section | Bars | Time | Vocal | Instrumental | " + also + sampled + "Purpose | Rule breaks |",
             "| --- | --- | --- | --- | --- | --- | --- |" + " --- |" * (bool(also) + bool(sampled))]
    for row in table:
        start, length = row["bars"]
        bars = _bar_span(start, length)
        time = f"{clock(row['time'][0])}–{clock(row['time'][1])}"
        cells = [row["section"], bars, time, owner(row, "vocal"), owner(row, "instrumental"),
                 *([row.get("also") or "none"] if also else []), *([row["sampled"] or "none"] if sampled else []), row["purpose"] or "", "; ".join(row["breaks"])]
        lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
    sections = project.sections
    whole = [f"{f.rule}: {f.why}" for f in findings or ()
             if f.why and (f.rule in WHOLE or not any(s.start <= f.start < s.end for s in sections))]
    if whole:
        lines += ["", "Whole mashup: " + "; ".join(whole)]
    return "\n".join(lines) + "\n"
