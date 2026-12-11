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


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    """A short two-song mashup, rendered and mastered once for every test here."""
    from conftest import BASE
    import copy
    folder = tmp_path_factory.mktemp("mashup")
    doc = copy.deepcopy(BASE)
    doc["sections"] = [{"name": "Verse", "start": 1, "bars": 8, "vocal": "b", "instrumental": "a"}]
    doc["placements"] = [
        {"bus": "Drums", "source": "a", "stem": "Drums", "at": 1, "from": 1, "bars": 8},
        {"bus": "Bass", "source": "a", "stem": "Bass", "at": 1, "from": 1, "bars": 8},
        {"bus": "Vocals", "source": "b", "stem": "Vocals", "at": 1, "from": 1, "bars": 8},
    ]
    doc["lint"] = {"runtime": [10, 20]}
    # Noise bursts on the beat, not tones: a tone repeats every few hundred samples, so
    # the lag between the stems and the master could not be told from a whole period
    rng = np.random.default_rng(0)
    n = 20 * RATE
    beat = np.exp(-(np.arange(n) % (RATE // 2)) / (0.08 * RATE)).astype(np.float32)
    for song in ("a", "b"):
        os.makedirs(folder / "stems" / song)
        for name in doc["sources"][song]["stems"].values():
            hits = (0.2 * rng.standard_normal((n, 2)) * beat[:, None]).astype(np.float32)
            audio.write(str(folder / "stems" / song / name), hits, RATE)
    path = folder / "project.json"
    project.save(str(path), doc)
    render.render(project.load(str(path)), "v1")
    return path, doc


def approve(path, doc, **changes):
    project.save(str(path), {**doc, "approved": "v1", "export": {"key": "Am", "year": "2026"}, **changes})
    return project.load(str(path))


@needs_ffmpeg
def test_only_an_approved_render_exports(rendered, tmp_path):
    path, doc = rendered
    project.save(str(path), doc)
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
