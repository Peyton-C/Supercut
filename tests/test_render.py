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


def _hits_only(doc, tmp_path, **pattern):
    """A project whose only sound is a pattern of a click cut from one song's drums, 1 s in."""
    os.makedirs(tmp_path / "stems" / "a", exist_ok=True)
    audio_ = np.zeros((3 * RATE, 2), np.float32)
    t = np.arange(int(0.3 * RATE)) / RATE
    audio_[RATE:RATE + len(t)] = (0.5 * np.sin(2 * np.pi * 220 * t))[:, None]
    audio.write(str(tmp_path / "stems" / "a" / "drums.wav"), audio_, RATE)
    doc["sections"] = [{"name": "Verse", "start": 1, "bars": 4, "vocal": None, "instrumental": "a"}]
    doc["placements"] = []
    doc["instruments"] = {"click": {"source": "a", "stem": "Drums", "at_s": 1.0, "length_ms": 100, "pitch": 57}}
    doc["patterns"] = [{"bus": "Drums", "instrument": "click", "at": 2, "bars": 1, **pattern}]
    path = tmp_path / "project.json"
    project.save(str(path), doc)
    return project.load(str(path))


def _starts(samples):
    loud = np.abs(samples).max(axis=1) > 1e-4
    edges = np.flatnonzero(loud)
    return [int(e) for i, e in enumerate(edges) if i == 0 or e - edges[i - 1] > 0.05 * RATE]


@needs_ffmpeg
def test_a_pattern_lands_on_the_grid_and_repeats(doc, tmp_path):
    p = _hits_only(doc, tmp_path, repeat=2, hits=[0, {"beat": 2.5, "gain_db": -6, "pan": -1}])
    out = render.arrangement(p).render()["Drums"]
    # 120 BPM, so bar 2 starts at 2 s and a beat is half a second
    assert np.allclose(_starts(out), [int(s * RATE) for s in (2.0, 3.25, 4.0, 5.25)], atol=RATE * 0.001)
    first, second = out[2 * RATE:][:4000], out[int(3.25 * RATE):][:4000]
    assert np.allclose(second[:, 0], first[:, 0] * 10 ** (-6 / 20), atol=1e-3)
    assert not second[:, 1].any()
    assert len(out) == 8 * RATE


@needs_ffmpeg
def test_notes_are_pitched_and_the_last_hit_rings_on(doc, tmp_path):
    p = _hits_only(doc, tmp_path, notes=[[0, 1, 69]])
    note = render.arrangement(p).render()["Drums"][2 * RATE:][:int(0.05 * RATE), 0]
    spectrum = np.abs(np.fft.rfft(note * np.hanning(len(note)), n=1 << 16))
    assert np.argmax(spectrum) * RATE / (1 << 16) == pytest.approx(440, rel=0.02)
    p = _hits_only(doc, tmp_path, hits=[3.9])
    out = render.arrangement(p).render()["Drums"]
    # Bar 2 ends at 4 s, 50 ms into the 100 ms shot
    assert np.abs(out[int(4.01 * RATE):int(4.04 * RATE)]).max() > 0.1


@needs_ffmpeg
def test_a_window_gates_a_pattern_unless_it_comes_after(doc, tmp_path):
    doc["windows"] = [{"buses": "Drums", "start": 1.5, "end": 3.5, "gain_db": -60}]
    gated = render.arrangement(_hits_only(doc, tmp_path, hits=[0])).render()["Drums"]
    through = render.arrangement(_hits_only(doc, tmp_path, hits=[0], after_windows=True)).render()["Drums"]
    assert np.abs(gated).max() < 0.01 < 0.3 < np.abs(through).max()


@needs_ffmpeg
def test_a_silent_one_shot_is_refused(doc, tmp_path):
    p = _hits_only(doc, tmp_path, hits=[0])
    p.instruments["click"].at_s = 2.5
    with pytest.raises(ValueError, match="instruments.click"):
        render.arrangement(p)


@needs_ffmpeg
def test_audition_keeps_preroll_reverb_and_handles_empty_range(doc, on_disk):
    # A drum throw right before bar 9 should ring into an audition starting at bar 9
    doc["placements"] = [
        {"bus": "Drums", "source": "a", "stem": "Drums", "at": 8, "from": 8, "bars": 1,
         "throw": {"gain_db": 0}},
    ]
    project.save(str(on_disk), doc)
    aud = render.render(project.load(str(on_disk)), "pre", start=9, end=11, do_master=False)
    assert len(aud.premaster) == 4 * RATE
    assert np.abs(aud.stems["Drums"][:RATE]).max() > 1e-4
    # A bar range with no placements at all renders silence instead of crashing
    silent = render.render(project.load(str(on_disk)), "empty", start=30, end=32, do_master=False)
    assert len(silent.premaster) == 4 * RATE and not silent.premaster.any()
    # Invalid render names or inverted bar ranges are refused
    with pytest.raises(ValueError):
        render.render(project.load(str(on_disk)), "../escape", start=1, end=2)
    with pytest.raises(ValueError):
        render.render(project.load(str(on_disk)), "bad", start=10, end=9)


@needs_ffmpeg
def test_unmastered_render_over_same_name_removes_stale_master(rendered):
    path, doc = rendered
    p = project.load(str(path))
    folder = os.path.join(p.folder, "renders", "v_unm")
    render.render(p, "v_unm", do_master=True)
    assert os.path.exists(os.path.join(folder, "master.wav"))
    render.render(p, "v_unm", do_master=False)
    assert not os.path.exists(os.path.join(folder, "master.wav"))
    report = json.load(open(os.path.join(folder, "render.json")))
    assert report["mastered"] is False
