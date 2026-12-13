import json
import os

import pytest

from supercut import project, render, review
from conftest import needs_ffmpeg

REPLY = """The chorus lands well, but two things.

```json
{"verdict": "needs work",
 "flags": [{"time": "0:04.0", "priority": 1, "issue": "the vocal clips on the downbeat", "fix": "fade in 10 ms"},
           {"time": "0:10.0", "priority": 2, "issue": "the bass is thin"}]}
```
"""


def save(path, doc, **changes):
    project.save(str(path), {**doc, **changes})
    return project.load(str(path))


def test_the_reply_is_its_last_json_block():
    found = review.parse_reply("first ```json\n{\"flags\": []}\n``` then " + REPLY)
    assert found["verdict"] == "needs work" and len(found["flags"]) == 2
    assert review.parse_reply('{"flags": []}') == {"flags": []}
    with pytest.raises(review.ReviewError, match="no JSON block"):
        review.parse_reply("sounds great")


def test_clock_and_bars_agree(doc, tmp_path):
    p = save(tmp_path / "project.json", doc)
    assert review.parse_clock("1:04.0") == 64.0
    # 120 BPM: a bar is 2 s, so 0:10 is bar 6
    assert review.bar_at(p, 10.0) == 6.0
    assert review.clock(review.seconds_at(p, 6)) == "0:10.0"


def test_the_plan_is_reviewed_for_structure_only(doc, tmp_path):
    p = save(tmp_path / "project.json", doc)
    with pytest.raises(review.ReviewError, match="structure alone"):
        review.packet(p, review.PLAN, "listen")


def test_a_structure_packet_says_what_is_playing_and_never_asks_whose_it_is(doc, tmp_path):
    p = save(tmp_path / "project.json", doc)
    info = review.packet(p, review.PLAN, "structure")
    text = open(info["prompt"], encoding="utf-8").read()
    assert "- Alpha by A" in text and "| Verse 1 |" in text and "before any of it is rendered" in text
    assert "Do not ask which song a sound comes from" in text


def test_setup_4_renders_only_a_plan_that_passed(doc, tmp_path):
    path = tmp_path / "project.json"
    p = save(path, doc, setup=4)
    assert not review.plan_passed(p)
    with pytest.raises(render.Unreviewed):
        render.render(p, "v1", start=1, end=2)
    review.packet(p, review.PLAN, "structure")
    review.record(p, review.PLAN, "structure", '{"verdict": "ready", "flags": [{"bars": [9, 32], "issue": "long verse"}]}', "astra")
    assert not review.plan_passed(p)
    review.answer(p, review.PLAN, "structure", "F1", "reject", "the verse is Beta's whole verse")
    assert review.plan_passed(p)
    # Moving a section is a new plan, and needs its own review
    sections = [dict(s) for s in doc["sections"]]
    sections[1]["bars"], sections[2]["start"], sections[2]["bars"] = 16, 25, 24
    assert not review.plan_passed(save(path, doc, setup=4, sections=sections))


def test_setup_2_does_not_review_the_plan(doc, tmp_path):
    assert review.plan_passed(save(tmp_path / "project.json", doc))


def test_an_unknown_setup_is_a_project_error(doc, tmp_path):
    with pytest.raises(project.ProjectError, match="setup"):
        save(tmp_path / "project.json", doc, setup=6)


def test_every_answer_carries_its_reason(doc, tmp_path):
    p = save(tmp_path / "project.json", doc, setup=4)
    review.packet(p, review.PLAN, "structure")
    review.record(p, review.PLAN, "structure", REPLY, "astra")
    with pytest.raises(review.ReviewError, match="reason"):
        review.answer(p, review.PLAN, "structure", "F1", "reject", " ")
    with pytest.raises(review.ReviewError, match="no flag F9"):
        review.answer(p, review.PLAN, "structure", "F9", "reject", "no")


@needs_ffmpeg
def test_a_listen_packet_has_chunks_spots_and_the_sources_under_a_spot(rendered):
    path, doc = rendered
    p = save(path, doc)
    info = review.packet(p, "v1", "listen", spot_bars=[5])
    assert info["chunks"] and all(os.path.exists(c) for c in info["chunks"])
    text = open(info["prompt"], encoding="utf-8").read()
    assert "bar 5): asked for by the maker" in text
    assert "Beta Vocals from its bar 4" in text and "Alpha Drums from its bar 4" in text
    assert "which song a sound belongs to" in text and "Loudness: " in text


@needs_ffmpeg
def test_approval_needs_every_flag_answered_and_none_accepted(rendered):
    path, doc = rendered
    p = save(path, doc)
    with pytest.raises(review.ReviewError, match="no listen review"):
        review.approve(p, "v1")
    review.packet(p, "v1", "listen", fixes_only=True)
    flags = review.record(p, "v1", "listen", REPLY, "gemini-4-neon")["flags"]
    assert [(f["id"], f["bar"], f["time"]) for f in flags] == [("F1", 3.0, "0:04.0"), ("F2", 6.0, "0:10.0")]
    with pytest.raises(review.ReviewError, match="F1, F2 not answered"):
        review.approve(p, "v1")
    review.answer(p, "v1", "listen", "F1", "accept", "the fade is too short")
    review.answer(p, "v1", "listen", "F2", "reject", "the bass is the source's")
    with pytest.raises(review.ReviewError, match="F1 accepted"):
        review.approve(p, "v1")
    review.answer(p, "v1", "listen", "F1", "reject", "on a second listen it is the attack")
    assert review.approve(p, "v1")["approved"] == "v1"
    approved = project.load(str(path))
    assert approved.approved == "v1"
    # Approval changes no sound, so the render stays current for export
    with open(os.path.join(approved.folder, "renders", "v1", "render.json"), encoding="utf-8") as f:
        assert json.load(f)["project_sha256"] == approved.digest()


@needs_ffmpeg
def test_a_new_render_hears_each_accepted_fix_against_the_old(rendered):
    path, doc = rendered
    p = save(path, doc)
    review.packet(p, "v1", "listen", fixes_only=True)
    review.record(p, "v1", "listen", REPLY, "gemini-4-neon")
    review.answer(p, "v1", "listen", "F1", "accept", "the fade is too short")
    render.render(p, "v2")
    info = review.packet(p, "v2", "listen", against="v1", fixes_only=True)
    assert [pair["flag"] for pair in info["ab"]] == ["F1"]
    assert all(os.path.exists(pair[k]) for pair in info["ab"] for k in ("a", "b"))
    assert "A is v1, B is this render" in open(info["prompt"], encoding="utf-8").read()


def test_a_sampled_beat_joins_where_it_comes_in(doc):
    doc["placements"] = []
    doc["instruments"] = {"kick": {"source": "a", "stem": "Drums", "at_s": 0.5, "length_ms": 200}}
    doc["patterns"] = [{"bus": "Drums", "instrument": "kick", "at": at, "bars": 2, "hits": [0]} for at in (1, 3, 5, 21, 23)]
    sections = {9, 33, 49, 65}
    assert set(review.joins(project.parse(doc))) == sections | {21}


@needs_ffmpeg
def test_a_spot_on_a_pattern_carries_its_one_shot(rendered, tmp_path):
    path, doc = rendered
    doc = {**doc, "instruments": {"hit": {"source": "a", "stem": "Drums", "at_s": 2.0, "length_ms": 200}},
           "patterns": [{"bus": "Drums", "instrument": "hit", "at": 4, "bars": 1, "hits": [0.5]},
                        {"bus": "Drum Throws", "instrument": "hit", "at": 7, "bars": 1, "hits": [0.5]}]}
    sampled = path.parent / "references.json"
    project.save(str(sampled), doc)
    p = project.load(str(sampled))
    named = [os.path.basename(r) for r in review.references(p, 4, str(tmp_path))]
    assert "bar 4 - Alpha Drums around the hit sample at 2 s.m4a" in named
    # The source stems say nothing new about a send
    assert not any("sample" in r for r in review.references(p, 7.5, str(tmp_path)))
    assert "Sampled column" in review._what(p) and "Sampled column" not in review._what(project.parse({**doc, "patterns": []}))
