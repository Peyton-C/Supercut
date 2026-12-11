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
