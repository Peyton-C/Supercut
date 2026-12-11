import json
import os

import numpy as np
import pytest
from pcmusic import audio

from supercut import project, render
from conftest import needs_ffmpeg

RATE = 44_100


def _write_stems(folder, names, seconds=170.0):
    os.makedirs(folder, exist_ok=True)
    n = int(seconds * RATE)
    for i, name in enumerate(names):
        tone = 0.1 * np.sin(2 * np.pi * (110 * (i + 1)) * np.arange(n) / RATE).astype(np.float32)
        audio.write(os.path.join(folder, name), np.stack([tone, tone], axis=1), RATE)


@pytest.fixture
def on_disk(doc, tmp_path):
    for song in ("a", "b"):
        _write_stems(str(tmp_path / "stems" / song), list(doc["sources"][song]["stems"].values()))
    path = tmp_path / "project.json"
    project.save(str(path), doc)
    return path


@needs_ffmpeg
def test_renders_buses_through_the_chain(on_disk):
    p = project.load(str(on_disk))
    result = render.render(p, "v1", do_master=False)
    assert set(result.stems) == {"Drums", "Bass", "Other", "Vocals"}
    # 80 bars at 2 s
    assert len(result.premaster) == 160 * RATE
    assert np.allclose(sum(result.stems.values()), result.premaster, atol=1e-5)
    assert os.path.exists(os.path.join(result.folder, "premaster.wav"))
    report = json.load(open(os.path.join(result.folder, "render.json")))
    assert report["findings"]["errors"] == []


@needs_ffmpeg
def test_an_audition_is_cropped_to_its_bars(on_disk):
    p = project.load(str(on_disk))
    result = render.render(p, "a1", start=9, end=13)
    assert len(result.premaster) == 8 * RATE
    assert result.mastered is None


@needs_ffmpeg
def test_lint_errors_block_the_render(doc, on_disk):
    doc["placements"].append({"bus": "Bass", "source": "b", "stem": "Bass", "at": 9, "from": 9, "bars": 8})
    project.save(str(on_disk), doc)
    with pytest.raises(render.Blocked):
        render.render(project.load(str(on_disk)), "v2")


@needs_ffmpeg
def test_a_project_bus_folds_into_its_chain_bus(doc, on_disk):
    doc["buses"] = {"SFX": "Other"}
    doc["placements"].append({"bus": "SFX", "source": "a", "stem": "Lead", "at": 1, "from": 1, "bars": 2,
                              "why": "intro riff before the beat"})
    project.save(str(on_disk), doc)
    result = render.render(project.load(str(on_disk)), "v3", do_master=False)
    assert np.abs(result.stems["Other"][:2 * RATE]).max() > 0.01


@needs_ffmpeg
def test_a_window_spares_hits_placed_after_it(doc, on_disk):
    doc["windows"] = [{"buses": "Bass", "start": 10, "end": 11, "gain_db": -60}]
    project.save(str(on_disk), doc)
    gated = render.render(project.load(str(on_disk)), "g1", start=9, end=12, do_master=False)
    mid = slice(int(2.5 * RATE), int(3.5 * RATE))
    assert np.abs(gated.stems["Bass"][mid]).max() < 0.01
    doc["placements"].append({"bus": "Bass", "source": "a", "stem": "Bass", "at": 10, "from": 10, "bars": 0.5,
                              "after_windows": True})
    project.save(str(on_disk), doc)
    hit = render.render(project.load(str(on_disk)), "g2", start=9, end=12, do_master=False)
    assert np.abs(hit.stems["Bass"][int(2.2 * RATE):int(2.8 * RATE)]).max() > 0.01


@needs_ffmpeg
def test_a_gain_curve_steps_in_mashup_bars(doc, on_disk):
    # Bass alone, stepping to -12 dB at bar 3
    doc["placements"] = [{"bus": "Bass", "source": "a", "stem": "Bass", "at": 2, "from": 2, "bars": 3,
                          "gain_curve": {"steps": [[3, -12]], "smooth_ms": 50}}]
    doc["mix"] = {"duck_db": 0.0}
    project.save(str(on_disk), doc)
    p = project.load(str(on_disk))
    buses = render.arrangement(p).render()
    bass = buses["Bass"]
    before = np.abs(bass[int(3.0 * RATE):int(3.9 * RATE)]).max()
    after = np.abs(bass[int(4.1 * RATE):int(5.0 * RATE)]).max()
    assert 20 * np.log10(after / before) == pytest.approx(-12, abs=0.2)


def test_a_gain_curve_holds_steps_or_points(doc):
    doc["placements"][0]["gain_curve"] = {"steps": [[3, -1]], "points": [[1, 0]]}
    with pytest.raises(project.ProjectError, match="gain_curve"):
        project.parse(doc)


@needs_ffmpeg
def test_a_drum_throw_rings_in_the_drums(doc, on_disk):
    doc["placements"] = [{"bus": "Drums", "source": "a", "stem": "Drums", "at": 2, "from": 2, "bars": 0.25,
                          "throw": {"gain_db": 0}}]
    project.save(str(on_disk), doc)
    buses = render.arrangement(project.load(str(on_disk))).render()
    assert "Drum Throws" in buses and "Other Throws" not in buses
