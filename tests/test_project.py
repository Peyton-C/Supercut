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
