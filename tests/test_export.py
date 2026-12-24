import json
import os
import shutil
import subprocess

import numpy as np
import pytest
from pcmusic import audio, ffmpeg

from supercut import export, project, render
from conftest import needs_ffmpeg
from test_render import RATE

has_bejeweled = pytest.mark.skipif(
    shutil.which("uv") is None or not os.path.exists(os.path.join(os.path.dirname(__file__), "..", "..", "bejeweled")),
    reason="needs a bejeweled checkout beside Supercut")


def approve(path, doc, **changes):
    project.save(str(path), {**doc, "setup": 1, "approved": "v1", "export": {"key": "Am", "year": "2026"}, **changes})
    return project.load(str(path))


@needs_ffmpeg
def test_only_an_approved_render_exports(rendered, tmp_path):
    path, doc = rendered
    project.save(str(path), doc)
    with pytest.raises(export.ExportError, match="has not been approved"):
        export.check(project.load(str(path)), "v1", str(tmp_path))
    # Hand-editing approved in setup 2 without passing the listen review is refused too
    project.save(str(path), {**doc, "setup": 2, "approved": "v1", "export": {"key": "Am"}})
    with pytest.raises(export.ExportError, match="has not passed review"):
        export.check(project.load(str(path)), "v1", str(tmp_path))


@needs_ffmpeg
def test_approving_and_tagging_leave_the_render_current(rendered, tmp_path):
    path, doc = rendered
    folder, _ = export.check(approve(path, doc), "v1", str(tmp_path))
    assert folder.endswith(os.path.join("renders", "v1"))


@needs_ffmpeg
def test_a_changed_project_needs_a_new_render(rendered, tmp_path):
    path, doc = rendered
    with pytest.raises(export.ExportError, match="changed since"):
        export.check(approve(path, doc, curve=[[1, -1.0]]), "v1", str(tmp_path))


@needs_ffmpeg
def test_the_key_is_given_not_guessed(rendered, tmp_path):
    path, doc = rendered
    p = approve(path, doc)
    p.export = {}
    with pytest.raises(export.ExportError, match="export.key"):
        export.check(p, "v1", str(tmp_path))


def test_unsafe_title_sanitizes_filename_but_keeps_display_tag(doc, tmp_path):
    doc["title"] = "Ni**as in Paris x No Comma"
    doc["songs"]["a"]["artist"] = "Same Artist"
    doc["songs"]["b"]["artist"] = "Same Artist"
    doc["export"] = {"key": "Am"}
    p = project.parse(doc)
    assert export.tags(p)["title"] == "Ni**as in Paris x No Comma (Mashup)"
    assert export.tags(p)["artist"] == "Same Artist"
    where = export.paths(p, str(tmp_path))
    assert os.path.basename(where.mp3) == "Ni__as in Paris x No Comma (Mashup).mp3"
    assert os.path.basename(where.stem_file) == "Ni__as in Paris x No Comma (Mashup).stem.mp4"


@needs_ffmpeg
@has_bejeweled
def test_exports_the_four_deliverables(rendered, tmp_path):
    path, doc = rendered
    report = export.export(approve(path, doc), "v1", music=str(tmp_path))
    where = report["written"]
    assert os.path.basename(where["wav"]) == "Alpha x Beta (Mashup).wav"
    assert where["stem_file"].endswith(os.path.join("Stereo Stems", "Mashups", "Alpha x Beta (Mashup).stem.mp4"))
    assert sorted(os.listdir(where["stems"])) == ["Bass.wav", "Drums.wav", "Mix.wav", "Other.wav", "Vocals.wav"]
    mix = audio.read(os.path.join(where["stems"], "Mix.wav"))
    total = sum(audio.read(os.path.join(where["stems"], f"{s}.wav")) for s in ("Drums", "Bass", "Other", "Vocals"))
    assert abs(report["lock"]["difference"]) <= 0.1 and report["lock"]["remaining_lag"] == 0
    # The locked stems carry the limiter's gain but not its peak control
    assert np.corrcoef(total.ravel(), mix.ravel())[0, 1] > 0.85
    tags = ffmpeg.probe(where["mp3"])["format"]["tags"]
    assert tags["TBPM"] == "120" and tags["TKEY"] == "Am" and tags["album"] == "Mashups"
    assert "supercut" in report["bejeweled"]["comment"]
    # A second export will not write over the first without being told to
    with pytest.raises(export.ExportError, match="already in the music folder"):
        export.export(approve(path, doc), "v1", music=str(tmp_path))
    # Exporting with no artist omits the MP3 artist tag instead of writing "None"
    no_artist = {**doc, "songs": {"a": {"title": "Alpha"}, "b": {"title": "Beta"}},
                 "title": "Ni**as in Paris x Beta"}
    out2 = tmp_path / "no_artist"
    report2 = export.export(approve(path, no_artist), "v1", music=str(out2))
    tags2 = ffmpeg.probe(report2["written"]["mp3"])["format"]["tags"]
    assert tags2["title"] == "Ni**as in Paris x Beta (Mashup)"
    assert "artist" not in tags2
    assert os.path.basename(report2["written"]["mp3"]) == "Ni__as in Paris x Beta (Mashup).mp3"


@needs_ffmpeg
def test_exports_without_bejeweled(rendered, tmp_path, monkeypatch):
    path, doc = rendered
    out = tmp_path / "no_stem_file"
    report = export.export(approve(path, doc), "v1", music=str(out), stem_file=False)
    where = report["written"]
    assert set(where) == {"wav", "mp3", "stems"}
    assert os.path.exists(where["wav"]) and os.path.exists(where["mp3"])
    assert sorted(os.listdir(where["stems"])) == ["Bass.wav", "Drums.wav", "Mix.wav", "Other.wav", "Vocals.wav"]
    assert "bejeweled" not in report and "stem_file_info" not in report
    # Explicit bad bejeweled path still fails loudly
    with pytest.raises(export.ExportError, match="no bejeweled checkout"):
        export.bejeweled_folder(str(tmp_path / "missing"))
    # Absent auto-detected bejeweled returns None instead of blocking export
    monkeypatch.delenv("SUPERCUT_BEJEWELED", raising=False)
    monkeypatch.setattr(os.path, "exists", lambda p: False if "bejeweled" in str(p) else os.path.lexists(p))
    assert export.bejeweled_folder() is None
