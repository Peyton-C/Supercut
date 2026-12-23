import json

import pytest

from supercut import project


def test_parses_the_base_project(doc):
    p = project.parse(doc)
    assert p.title == "Alpha x Beta"
    assert p.sources["a"].song == "a"
    assert p.sources["a"].role("Lead") == "hook"
    assert p.sources["a"].role("Drums") == "groove"
    assert p.end_bar() == 81
    assert p.section_at(10).name == "Verse 1"


def test_problems_name_their_path(doc):
    doc["placements"][2]["source"] = "bb"
    doc["placements"][0]["stem"] = "Snare"
    doc["placements"][1]["gain"] = 1.2
    with pytest.raises(project.ProjectError) as e:
        project.parse(doc)
    problems = "\n".join(e.value.problems)
    assert "placements[2].source: no source 'bb'" in problems
    assert "placements[0].stem" in problems
    assert "placements[1].gain: is not a field" in problems


def test_a_stem_outside_the_slots_needs_a_role(doc):
    del doc["sources"]["a"]["roles"]["Lead"]
    with pytest.raises(project.ProjectError, match=r"sources.a.roles.Lead"):
        project.parse(doc)


def test_like_borrows_files_grid_and_roles(doc):
    doc["sources"]["a_down"] = {"like": "a", "semitones": -3}
    p = project.parse(doc)
    shifted = p.sources["a_down"]
    assert shifted.song == "a"
    assert shifted.folder == "stems/a"
    assert shifted.role("Lead") == "hook"
    assert shifted.semitones == -3


def test_project_buses_must_fold_into_the_chain(doc):
    doc["buses"] = {"Rap": "Vocals", "Bad": "Lead"}
    with pytest.raises(project.ProjectError, match=r"buses.Bad"):
        project.parse(doc)


def test_effects_are_checked(doc):
    doc["placements"][0]["fx"] = [{"type": "highpass"}, {"type": "phaser"}]
    with pytest.raises(project.ProjectError) as e:
        project.parse(doc)
    assert any("highpass needs hz" in m for m in e.value.problems)
    assert any("fx[1]" in m for m in e.value.problems)


def test_save_writes_a_placement_a_line_and_reads_back(doc, tmp_path):
    path = tmp_path / "project.json"
    project.save(str(path), doc)
    text = path.read_text()
    assert '    {"bus": "Drums", "source": "a"' in text
    assert json.loads(text) == doc


def _sampled(doc):
    doc["instruments"] = {"kick": {"source": "a", "stem": "Drums", "at_s": 1.5, "length_ms": 200},
                          "bass": {"source": "a", "stem": "Bass", "at_s": 0.5, "length_ms": 300, "pitch": 37.6}}
    doc["patterns"] = [
        {"bus": "Drums", "instrument": "kick", "at": 81, "bars": 1, "repeat": 4,
         "hits": [0, 1.5, {"beat": 2, "gain_db": -6, "pan": 0.5}]},
        {"bus": "Bass", "instrument": "bass", "at": 81, "bars": 2,
         "notes": [[0, 0.5, 38], {"beat": 4, "beats": 1, "pitch": 50, "gain_db": -2}]},
    ]
    return doc


def test_instruments_and_patterns(doc):
    p = project.parse(_sampled(doc))
    assert p.instruments["bass"].pitch == 37.6 and p.instruments["bass"].shift == "resample"
    kick, bass = p.patterns
    assert [(e.beat, e.gain_db, e.pan) for e in kick.events] == [(0, 0, 0), (1.5, 0, 0), (2, -6, 0.5)]
    assert [(e.beat, e.beats, e.pitch) for e in bass.events] == [(0, 0.5, 38), (4, 1, 50)]
    # The mashup runs on to the end of its last pattern
    assert p.end_bar() == 85


@pytest.mark.parametrize("change, at", [
    (lambda d: d["instruments"]["kick"].update(stem="Cowbell"), "instruments.kick.stem"),
    (lambda d: d["instruments"]["kick"].update(source="c"), "instruments.kick.source"),
    (lambda d: d["instruments"]["kick"].update(at=3), "instruments.kick.at:"),
    (lambda d: d["instruments"]["kick"].update(fx=[{"type": "sweep", "start_hz": 100, "end_hz": 900}]),
     "instruments.kick.fx"),
    (lambda d: d["instruments"]["bass"].pop("pitch"), "instruments.bass.pitch"),
    (lambda d: d["instruments"]["bass"].update(shift="stretch"), "patterns[1].notes: note 50"),
    (lambda d: d["patterns"][0].update(instrument="snare"), "patterns[0].instrument"),
    (lambda d: d["patterns"][0].update(hits=[4]), "patterns[0].hits: beat 4"),
    (lambda d: d["patterns"][0].update(hits=[True]), "patterns[0].hits[0]"),
    (lambda d: d["patterns"][0].update(hits=[{"beat": 0, "pan": 2}]), "patterns[0].hits[0].pan"),
    (lambda d: d["patterns"][0].update(notes=[[0, 1, 38]]), "patterns[0]: must hold either"),
    (lambda d: d["patterns"][1].update(notes=[[0, 1]]), "patterns[1].notes[0]"),
    (lambda d: d["patterns"][1].update(bus="Sub"), "patterns[1].bus"),
])
def test_sampler_problems_name_their_path(doc, change, at):
    change(_sampled(doc))
    with pytest.raises(project.ProjectError) as e:
        project.parse(doc)
    assert any(problem.startswith(at) for problem in e.value.problems), e.value.problems


@pytest.mark.parametrize("change, at", [
    (lambda d: d.update(grid={}), "grid:"),
    (lambda d: d["grid"].update(bpm=-120), "grid:"),
    (lambda d: d["sources"]["a"]["grid"].update(bpm=0), "sources.a.grid:"),
    (lambda d: d["sources"]["a"].update(grid={}), "sources.a.grid:"),
    (lambda d: d["placements"][0].update(fx=[{"type": "highpass", "hz": None}]), "placements[0].fx[0].hz"),
    (lambda d: d["placements"][0].update(fx=[{"type": "highpass", "hz": 30000}]), "placements[0].fx[0].hz"),
    (lambda d: d["placements"][0].update(fx=[{"type": "bandpass", "low": 1000, "high": 500}]), "placements[0].fx[0]:"),
    (lambda d: d["placements"][0].update(fx=[{"type": "shelf", "hz": 1000, "gain_db": 2, "high": "yes"}]),
     "placements[0].fx[0].high"),
    (lambda d: d["placements"][0].update(fx=[{"type": "sweep", "start_hz": 0, "end_hz": 1000}]),
     "placements[0].fx[0].start_hz"),
    (lambda d: d["placements"][0].update(throw={"bars": 0}), "placements[0].throw.bars"),
    (lambda d: d["placements"][0].update(throw={"bars": None}), "placements[0].throw.bars"),
    (lambda d: d["placements"][0].update(throw={"bus": "Other"}), "placements[0].throw.bus"),
    (lambda d: d.update(lint={"min_block_bars": 8}), "lint.min_block_bars"),
    (lambda d: d.update(lint={"overlap_bars": None}), "lint.overlap_bars"),
    (lambda d: d.update(lint={"runtime": 180}), "lint.runtime"),
    (lambda d: d.update(mix={"bad_knob": 1}), "mix.bad_knob"),
    (lambda d: d.update(mix={"presence": [3000, 1]}), "mix.presence"),
    (lambda d: d.update(mix={"vocal_detection": "peak_ish"}), "mix.vocal_detection"),
    (lambda d: d.update(master={"target_lufs": -10}), "master.target_lufs"),
    (lambda d: d.update(master={"oversample": 0}), "master.oversample"),
    (lambda d: d.update(export={"key": "H#m"}), "export.key"),
    (lambda d: d.update(rate=0), "rate:"),
    (lambda d: d.update(bars=0), "bars:"),
])
def test_deep_validation_catches_bad_values_at_parse_time(doc, change, at):
    change(doc)
    with pytest.raises(project.ProjectError) as e:
        project.parse(doc)
    assert any(problem.startswith(at) for problem in e.value.problems), e.value.problems


def test_bandpass_and_shelf_fx_validate_cleanly(doc):
    doc["placements"][0]["fx"] = [
        {"type": "bandpass", "low": 200, "high": 2000, "order": 2},
        {"type": "shelf", "hz": 8000, "gain_db": 1.5, "high": True, "slope": 0.7},
    ]
    p = project.parse(doc)
    assert len(p.placements[0].fx) == 2


def test_non_audio_edits_leave_sound_digest_unchanged(doc):
    base = project.sound_digest(doc)
    edited = dict(doc, title="Ni**as in Paris x No Comma", artist="A & B", tone="deadpan",
                  lint={"runtime_why": "longer sources"})
    edited["songs"] = {"a": {"title": "Alpha", "artist": "New Artist"}, "b": {"title": "Beta", "artist": "B"}}
    edited["placements"] = [dict(p, why="note") for p in doc["placements"]]
    edited["sections"] = [dict(s, purpose="updated purpose", why="deliberate") for s in doc["sections"]]
    assert project.sound_digest(edited) == base
    # Changing actual audio still invalidates the digest
    changed = dict(doc, curve=[[1, -2.0]])
    assert project.sound_digest(changed) != base


def test_safe_filename_replaces_unsafe_chars_with_underscores():
    assert project.safe_filename("Ni**as in Paris x No Comma (Mashup)") == "Ni__as in Paris x No Comma (Mashup)"
    assert project.safe_filename("911 / Mr. Lonely? x Track 10") == "911 _ Mr. Lonely_ x Track 10"
