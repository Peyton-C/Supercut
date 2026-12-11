import copy
import shutil

import pytest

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
