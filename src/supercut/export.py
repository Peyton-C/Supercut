"""Export: an approved render written out as the four deliverables.

| Deliverable | Where, under the music folder |
| --- | --- |
| The master, 24-bit | `<title> (Mashup).wav` |
| The master as MP3, 320 kbps, ID3v2.3 | `<title> (Mashup).mp3` |
| Mix.wav (24-bit) and the four stems (32-bit float), locked to the master | `Mashup Stems/<title> (Mashup)/` |
| The NI stem file, built by bejeweled | `Stereo Stems/Mashups/<title> (Mashup).stem.mp4` |

Every pre-Supercut build wrote these into ~/Music on every run (vroom_industry/build_v4.py),
and export_rawm_prb.py exec()'d another script's source to rebuild its stems. Here only
export writes the music folder, only from a render the review has approved and that the
current project file made, and everything is written and checked in the render's folder
first, so a failure leaves the library as it was.
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import subprocess
from dataclasses import dataclass

from pcmusic import audio, ffmpeg, master, mixchain
from pcmusic import key as keys

from . import review as review_
from .project import Project, safe_filename
from .render import RENDERS, check_name

STEMS = mixchain.STEMS

# bejeweled runs in its own environment, so Supercut carries none of its dependencies.
# This is MASHUP_NOTES.md section 4.E's call, with the comment bejeweled's own sources write.
BEJEWELED_JOB = r"""
import json, sys
from bejeweled import __version__, config, jobs
from bejeweled.stems import Stem, StemSet
job = json.loads(sys.argv[1])
cfg = config.load()
s = StemSet(title=job["title"], artist=job["artist"], album=job["album"], year=job["year"], bpm=job["bpm"],
            key=job["key"], genre=job["genre"], master=job["master"], source="supercut",
            stems=[Stem(name, path) for name, path in job["stems"]])
if cfg.get("metadata", {}).get("write_comment", True):
    s.comment = s.describe_source(__version__)
jobs.write_ni(s, job["out"], cfg, find_cover=False)
print(json.dumps({"bejeweled": __version__, "comment": s.comment}))
"""


class ExportError(RuntimeError):
    pass


@dataclass
class Paths:
    wav: str
    mp3: str
    stems: str
    stem_file: str

    def existing(self, *, include_stem_file: bool = True) -> list[str]:
        targets = (self.wav, self.mp3, self.stems, self.stem_file) if include_stem_file else (self.wav, self.mp3, self.stems)
        return [p for p in targets if os.path.exists(p)]


def music_folder(explicit: str | None = None) -> str:
    return os.path.expanduser(explicit or os.environ.get("SUPERCUT_MUSIC") or "~/Music")


def bejeweled_folder(explicit: str | None = None) -> str | None:
    """bejeweled's checkout: explicit or SUPERCUT_BEJEWELED (required if set), or beside Supercut if present."""
    configured = explicit or os.environ.get("SUPERCUT_BEJEWELED")
    if configured:
        found = os.path.abspath(os.path.expanduser(configured))
        if not os.path.exists(os.path.join(found, "pyproject.toml")):
            raise ExportError(f"no bejeweled checkout at {found}; set SUPERCUT_BEJEWELED")
        return found
    sibling = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "bejeweled"))
    return sibling if os.path.exists(os.path.join(sibling, "pyproject.toml")) else None


def name(project: Project) -> str:
    """The display title for tags: `<title> (Mashup)`, keeping characters such as `*` and `?`."""
    if not project.title or not project.title.strip():
        raise ExportError("project title is empty")
    return f"{project.title} (Mashup)"


def filename(project: Project) -> str:
    """The portable filename on disk, replacing FAT32/exFAT-unsafe chars with `_`."""
    raw = project.export.get("filename") or name(project)
    try:
        return safe_filename(raw)
    except ValueError as e:
        raise ExportError(str(e)) from None


def paths(project: Project, music: str) -> Paths:
    stem = filename(project)
    return Paths(os.path.join(music, f"{stem}.wav"), os.path.join(music, f"{stem}.mp3"),
                 os.path.join(music, "Mashup Stems", stem),
                 os.path.join(music, "Stereo Stems", "Mashups", f"{stem}.stem.mp4"))


def tags(project: Project) -> dict:
    """The deliverables' tags. The key must be given: pcmusic finds under 80% of keys
    right, and a wrong one misleads every DJ program that reads it."""
    settings = project.export
    if not settings.get("key"):
        raise ExportError("export.key is needed, as Abm or C#; check it by ear or against the sources' keys")
    try:
        key = keys.parse_key(settings["key"]).name
    except (ValueError, TypeError) as e:
        raise ExportError(f"export.key: {e}") from None
    artists = list(dict.fromkeys(s.artist for s in project.songs.values() if s.artist and not s.cameo))
    return {"title": name(project), "artist": settings.get("artist") or project.artist or " & ".join(artists) or None,
            "album": settings.get("album") or "Mashups",
            "year": str(settings.get("year") or datetime.date.today().year),
            "genre": settings.get("genre") or "Mashup", "bpm": float(project.grid["bpm"]), "key": key}


def check(project: Project, render: str, music: str, replace: bool = False, *, stem_file: bool = True) -> tuple[str, dict]:
    """Why the render may not be exported yet, raised; else its folder and its report."""
    try:
        check_name(render, "render name")
    except ValueError as e:
        raise ExportError(str(e)) from None
    folder = project.resolve(os.path.join(RENDERS, render))
    report_path = os.path.join(folder, "render.json")
    if not os.path.exists(report_path):
        raise ExportError(f"no render {render!r}; render it first")
    with open(report_path, encoding="utf-8") as f:
        report = json.load(f)
    if report.get("partial") or report.get("mastered") is False or not os.path.exists(os.path.join(folder, "master.wav")):
        raise ExportError(f"{render!r} is an audition or was not mastered; export takes a full render")
    if project.approved != render:
        raise ExportError(f"{render!r} has not been approved; run approve once its reviews have passed")
    if report.get("project_sha256") != project.digest():
        raise ExportError(f"the project file has changed since {render!r} was rendered; render it again")
    try:
        review_.verify(project, render)
    except review_.ReviewError as e:
        raise ExportError(f"{render!r} has not passed review: {e}") from None
    tags(project)
    existing = paths(project, music).existing(include_stem_file=stem_file)
    if existing and not replace:
        raise ExportError("already in the music folder, pass replace to write over them: " + ", ".join(existing))
    return folder, report


def _bejeweled(folder: str, *args: str) -> str:
    done = subprocess.run(["uv", "run", "--project", folder, "--quiet", *args], capture_output=True, text=True)
    if done.returncode:
        raise ExportError(f"bejeweled failed: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout


def export(project: Project, render: str, *, music: str | None = None, bejeweled: str | None = None,
           replace: bool = False, stem_file: bool = True) -> dict:
    """Write the deliverables of an approved render, and return what was written and checked."""
    music = music_folder(music)
    bejeweled_path = bejeweled_folder(bejeweled) if stem_file else None
    folder, _ = check(project, render, music, replace, stem_file=bejeweled_path is not None)
    meta = tags(project)
    where = paths(project, music)
    rate = project.rate

    stage = os.path.join(folder, "export")
    shutil.rmtree(stage, ignore_errors=True)
    stems_dir = os.path.join(stage, "stems")
    os.makedirs(stems_dir)

    # Stems that sum to the master, not to the mix before it
    mastered = audio.read(os.path.join(folder, "master.wav"), rate=rate)
    stems = {s: audio.read(os.path.join(folder, f"{s}.wav"), rate=rate) for s in STEMS}
    locked, lock = master.lock_stems(stems, mastered, rate)
    if abs(lock["difference"]) > 0.1 or lock["remaining_lag"] != 0:
        raise ExportError(f"the stems do not sum to the master: {lock}")
    shutil.copyfile(os.path.join(folder, "master.wav"), os.path.join(stems_dir, "Mix.wav"))
    for s in STEMS:
        audio.write(os.path.join(stems_dir, f"{s}.wav"), locked[s], rate)

    mp3 = os.path.join(stage, "master.mp3")
    mp3_meta = [
        ("title", meta["title"]), ("artist", meta["artist"]), ("album", meta["album"]),
        ("date", meta["year"]), ("genre", meta["genre"]), ("TBPM", f"{meta['bpm']:g}"), ("TKEY", meta["key"]),
    ]
    meta_args = [arg for k, v in mp3_meta if v is not None for arg in ("-metadata", f"{k}={v}")]
    ffmpeg.run(["-y", "-i", os.path.join(folder, "master.wav"), "-c:a", "libmp3lame", "-b:a", "320k",
                "-id3v2_version", "3", *meta_args, mp3])

    staged_stem_file = None
    made = None
    info = None
    if bejeweled_path is not None:
        staged_stem_file = os.path.join(stage, "master.stem.mp4")
        job = {**meta, "master": os.path.join(stems_dir, "Mix.wav"), "out": staged_stem_file,
               "stems": [[s, os.path.join(stems_dir, f"{s}.wav")] for s in STEMS]}
        made = json.loads(_bejeweled(bejeweled_path, "python", "-I", "-c", BEJEWELED_JOB, json.dumps(job)).strip().splitlines()[-1])
        info = _bejeweled(bejeweled_path, "bejeweled", "info", staged_stem_file)

    # Everything is made and checked; now the music folder
    os.makedirs(music, exist_ok=True)
    os.makedirs(os.path.dirname(where.stems), exist_ok=True)
    if os.path.exists(where.stems):
        shutil.rmtree(where.stems)
    shutil.copytree(stems_dir, where.stems)
    shutil.copyfile(os.path.join(folder, "master.wav"), where.wav)
    shutil.copyfile(mp3, where.mp3)
    written = {"wav": where.wav, "mp3": where.mp3, "stems": where.stems}
    if staged_stem_file is not None:
        os.makedirs(os.path.dirname(where.stem_file), exist_ok=True)
        shutil.copyfile(staged_stem_file, where.stem_file)
        written["stem_file"] = where.stem_file
    shutil.rmtree(stage)

    report: dict = {"render": render, "tags": meta, "lock": lock, "written": written}
    if made is not None and info is not None:
        report["bejeweled"] = made
        report["stem_file_info"] = info.strip().replace(staged_stem_file, where.stem_file)
    with open(os.path.join(folder, "export.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return report
