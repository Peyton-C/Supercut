from supercut import lint, project, roadmap


def test_rows_carry_owners_and_times(doc):
    p = project.parse(doc)
    rows = roadmap.rows(p)
    assert rows[1] == {"section": "Verse 1", "bars": [9.0, 24.0], "time": [16.0, 64.0], "vocal": "Beta",
                       "instrumental": "Alpha", "purpose": None, "breaks": []}


def test_markdown_shows_answered_breaks(doc):
    doc["sections"][1]["vocal"] = "a"
    doc["sections"][0]["why"] = "the reveal lands on the first drop"
    p = project.parse(doc)
    text = roadmap.markdown(p, lint.lint(p))
    assert "| Intro | 1–8 | 0:00.0–0:16.0 | none | Alpha |" in text
    assert "fakeout: the reveal lands on the first drop" in text
    # section.why already answered fakeout, so it must not be duplicated in the cell
    assert text.count("the reveal lands on the first drop") == 1


def test_sub_bar_section_formats_forward(doc):
    doc["sections"] = [
        {"name": "Pickup", "start": 1, "bars": 0.5, "vocal": None, "instrumental": "a"},
        {"name": "Body", "start": 1.5, "bars": 7.5, "vocal": "b", "instrumental": "a"},
    ]
    text = roadmap.markdown(project.parse(doc))
    assert "| Pickup | 1–1.5 |" in text
    assert "| Body | 1.5–9 |" in text


def test_a_sampled_column_only_with_patterns(doc):
    assert "Sampled" not in roadmap.markdown(project.parse(doc))
    doc["instruments"] = {n: {"source": "a", "stem": "Drums", "at_s": t, "length_ms": 100} for n, t in (("kick", 1), ("hat", 2))}
    doc["patterns"] = [{"bus": "Drums", "instrument": n, "at": 1, "bars": 8, "hits": [0]} for n in ("kick", "hat", "kick")]
    lines = roadmap.markdown(project.parse(doc)).splitlines()
    assert "| Intro | 1–8 | 0:00.0–0:16.0 | none | Alpha | kick, hat from Alpha |  |  |" in lines
    assert "| Alpha | none |" in next(l for l in lines if l.startswith("| Verse 1"))
    assert len({l.count("|") for l in lines if l.startswith("|")}) == 1
