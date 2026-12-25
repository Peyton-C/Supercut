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


def test_only_what_is_placed_shifted_is_called_shifted(doc):
    def alpha():
        return next(line for line in review._what(project.parse(doc)).splitlines() if line.startswith("- Alpha"))

    # A shifted copy that plays nothing shifts nothing
    doc["sources"]["a_up"] = {"like": "a", "semitones": 2}
    assert alpha() == "- Alpha by A"
    # One bar of bass from it does not make the song's vocal shifted
    doc["placements"][1]["bars"] = 33
    doc["placements"].insert(2, {"bus": "Bass", "source": "a_up", "stem": "Bass", "at": 34, "from": 36, "bars": 1})
    assert alpha() == "- Alpha by A, shifted only in part: Bass +2 semitones at bar 34; the rest is not shifted"
    # Bars that touch run together, and a stem that is always shifted needs no bars
    doc["placements"].insert(3, {"bus": "Bass", "source": "a_up", "stem": "Bass", "at": 35, "from": 37, "bars": 2})
    doc["placements"][-1]["source"] = "a_up"
    assert alpha() == ("- Alpha by A, shifted only in part: Bass +2 semitones at bars 34–36; "
                       "Vocals +2 semitones; the rest is not shifted")
    # Everything at one shift is the whole song
    for p in doc["placements"]:
        p["source"] = p["source"].replace("a_up", "a").replace("a", "a_up")
    assert alpha() == "- Alpha by A, shifted +2 semitones"
    # Before anything is placed, the sources say it
    doc["placements"] = []
    assert alpha() == "- Alpha by A"
    doc["sources"]["a"]["semitones"] = 2
    assert alpha() == "- Alpha by A, shifted +2 semitones"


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


def test_parse_clock_handles_ranges_and_global_flags(doc, tmp_path):
    p = save(tmp_path / "project.json", doc)
    assert review.parse_clock("1:04.0-1:08.5") == 64.0
    assert review.parse_clock("0:10–0:14") == 10.0
    assert review.parse_clock("overall") is None
    assert review.parse_clock(None) is None
    review.packet(p, review.PLAN, "structure")
    reply = '```json\n{"verdict": "needs work", "flags": [{"time": "0:10–0:14", "issue": "range"}, {"time": "overall", "issue": "global"}]}\n```'
    rec = review.record(p, review.PLAN, "structure", reply, "opus")
    assert rec["flags"][0]["bar"] == 6.0 and rec["flags"][1]["bar"] is None


def test_spots_handles_silent_weak_join(doc):
    p = project.parse(doc)
    found = review.spots(p, {"weak_joins": [{"bar": 9, "difference": None, "weak": True}],
                             "grid_lock": {"jumps": []}, "empty_beds": [], "dead_air": []})
    assert found[0]["bar"] == 9 and "silent" in found[0]["why"]


def test_joins_expands_repeats_and_skips_throws(doc):
    doc["placements"] = [
        {"bus": "Drums", "source": "a", "stem": "Drums", "at": 1, "from": 1, "bars": 4, "repeat": 3},
        {"bus": "Drum Throws", "source": "a", "stem": "Drums", "at": 14, "from": 1, "bars": 1},
    ]
    found = set(review.joins(project.parse(doc)))
    assert {5, 9} <= found and 14 not in found


@needs_ffmpeg
def test_references_wrap_repeats_and_sanitize_slash_titles(rendered, tmp_path):
    path, doc = rendered
    loop_doc = {**doc, "songs": {"a": {"title": "911 / Lonely", "artist": "A"}, "b": {"title": "Beta", "artist": "B"}},
                "placements": [{"bus": "Drums", "source": "a", "stem": "Drums", "at": 1, "from": 2, "bars": 2, "repeat": 4}]}
    p_path = path.parent / "loop_ref.json"
    project.save(str(p_path), loop_doc)
    p = project.load(str(p_path))
    refs = [os.path.basename(r) for r in review.references(p, 6, str(tmp_path))]
    # At mashup bar 6 (spot 5..7), repeat #2 plays source bars 2..4 (not 6..8)
    assert any("911 _ Lonely Drums from its bar 2 to 4.m4a" in r for r in refs), refs
    # A 1-bar loop spotted at bar 2.5 produces distinct files for full-bar and half-bar repeats
    loop1 = {**doc, "placements": [{"bus": "Drums", "source": "a", "stem": "Drums", "at": 1, "from": 1, "bars": 1, "repeat": 4}]}
    p1_path = path.parent / "loop1_ref.json"
    project.save(str(p1_path), loop1)
    refs1 = [os.path.basename(r) for r in review.references(project.load(str(p1_path)), 2.5, str(tmp_path / "loop1"))]
    assert any("from its bar 1 to 2.m4a" in r for r in refs1) and any("from its bar 1 to 1.5.m4a" in r for r in refs1)


@needs_ffmpeg
def test_overwriting_render_invalidates_review_and_needs_work_without_flags_fails(rendered):
    path, doc = rendered
    p = save(path, doc)
    render.render(p, "v_stale")
    # Needs work with 0 flags cannot pass approval
    review.packet(p, "v_stale", "listen", fixes_only=True)
    review.record(p, "v_stale", "listen", '{"verdict": "needs work", "flags": []}', "carbon")
    with pytest.raises(review.ReviewError, match="needs work"):
        review.approve(p, "v_stale")
    # Passing review succeeds
    review.record(p, "v_stale", "listen", '{"verdict": "ready", "flags": []}', "carbon")
    assert review.approve(p, "v_stale")["approved"] == "v_stale"
    # Legacy review missing project_sha256 is treated as stale, not passed
    rev_path = os.path.join(p.folder, "reviews", "v_stale", "listen", "review.json")
    raw_rev = json.load(open(rev_path, encoding="utf-8"))
    del raw_rev["project_sha256"]
    open(rev_path, "w", encoding="utf-8").write(json.dumps(raw_rev))
    assert not review.status(p, "v_stale", "listen").passed
    # Restore valid review, then introduce a blocking lint error (empty sections with explicit bars)
    review.record(p, "v_stale", "listen", '{"verdict": "ready", "flags": []}', "carbon")
    broken = save(path, {**doc, "sections": [], "bars": 8})
    with pytest.raises(review.ReviewError, match="lint has errors"):
        review.verify(broken, "v_stale")
    # Re-rendering v_stale after an audio edit makes the review stale
    edited = save(path, {**doc, "curve": [[1, -1.0]]})
    render.render(edited, "v_stale")
    with pytest.raises(review.ReviewError, match="older render"):
        review.approve(edited, "v_stale")
    # Missing/unmastered render reports passed=False even if a review file exists
    assert not review.status(edited, "missing_render", "listen").passed
    render.render(edited, "v_unm2", do_master=False)
    with pytest.raises(review.ReviewError, match="not mastered"):
        review.verify(edited, "v_unm2")


@needs_ffmpeg
def test_against_with_global_flag_includes_chunks(rendered):
    path, doc = rendered
    p = save(path, doc)
    review.packet(p, "v1", "listen", fixes_only=True)
    review.record(p, "v1", "listen", '{"verdict": "needs work", "flags": [{"issue": "overall too bright"}]}', "carbon")
    review.answer(p, "v1", "listen", "F1", "accept", "will tame highs")
    render.render(p, "v2")
    info = review.packet(p, "v2", "listen", against="v1", fixes_only=True)
    assert info["ab"] == [{"flag": "F1", "issue": "overall too bright", "a": None, "b": None}]
    assert info["chunks"]
    assert "whole mashup" in open(info["prompt"], encoding="utf-8").read()
