import copy
import os
import shutil

import numpy as np
import pytest

from pcmusic import audio

from supercut import project, render

RATE = 44_100

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs FFmpeg")

# Two songs at 120 BPM, so a bar is 2 s and 80 bars run 2:40
BASE = {
    "schema": "supercut.project",
    "version": 1,
    "title": "Alpha x Beta",
    "tone": "serious",
    "grid": {"bpm": 120.0, "beat_zero": 0.0},
    "songs": {"a": {"title": "Alpha", "artist": "A"}, "b": {"title": "Beta", "artist": "B"}},
    "sources": {
        "a": {"folder": "stems/a", "stems": {"Drums": "drums.wav", "Bass": "bass.wav", "Vocals": "vocals.wav",
                                            "Lead": "lead.wav"},
              "roles": {"Lead": "hook"}, "grid": {"bpm": 120.0, "beat_zero": 0.0}},
        "b": {"folder": "stems/b", "stems": {"Drums": "drums.wav", "Bass": "bass.wav", "Vocals": "vocals.wav",
                                            "Bell": "bell.wav"},
              "roles": {"Bell": "hook"}, "grid": {"bpm": 120.0, "beat_zero": 0.0}},
    },
    "sections": [
        {"name": "Intro", "start": 1, "bars": 8, "vocal": None, "instrumental": "a"},
        {"name": "Verse 1", "start": 9, "bars": 24, "vocal": "b", "instrumental": "a"},
        {"name": "Chorus 1", "start": 33, "bars": 16, "vocal": "b", "instrumental": "a"},
        {"name": "Verse 2", "start": 49, "bars": 16, "vocal": "a", "instrumental": "b"},
        {"name": "Outro", "start": 65, "bars": 16, "vocal": "a", "instrumental": "b"},
    ],
    "placements": [
        {"bus": "Drums", "source": "a", "stem": "Drums", "at": 1, "from": 1, "bars": 48},
        {"bus": "Bass", "source": "a", "stem": "Bass", "at": 1, "from": 1, "bars": 48},
        {"bus": "Vocals", "source": "b", "stem": "Vocals", "at": 9, "from": 9, "bars": 40},
        {"bus": "Drums", "source": "b", "stem": "Drums", "at": 49, "from": 1, "bars": 32},
        {"bus": "Bass", "source": "b", "stem": "Bass", "at": 49, "from": 1, "bars": 32},
        {"bus": "Vocals", "source": "a", "stem": "Vocals", "at": 49, "from": 1, "bars": 32},
    ],
    "windows": [],
    "curve": [],
}


@pytest.fixture
def doc():
    return copy.deepcopy(BASE)


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    """A short two-song mashup, rendered and mastered once for every test here."""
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
