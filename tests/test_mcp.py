"""The MCP server's protocol and tools, spoken to over in-memory streams."""
import io
import json
import os

import pytest

from supercut import mcp, project
from conftest import needs_ffmpeg


def talk(*messages):
    """Each message's reply, by id, after the server has read them all."""
    lines = [json.dumps({"jsonrpc": "2.0", "id": i, **m}) for i, m in enumerate(messages, 1)]
    out = io.BytesIO()
    mcp.Server(io.StringIO("\n".join(lines) + "\n"), out).run()
    replies = {r["id"]: r for r in map(json.loads, out.getvalue().decode().splitlines())}
    return [replies[i] for i in range(1, len(messages) + 1)]


def call(tool, **arguments):
    reply = talk({"method": "tools/call", "params": {"name": tool, "arguments": arguments}})[0]["result"]
    text = reply["content"][0]["text"]
    try:
        return json.loads(text), reply["isError"]
    except ValueError:
        return text, reply["isError"]


def test_it_introduces_itself_and_lists_its_tools():
    init, tools, prompts = talk({"method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                                {"method": "tools/list"}, {"method": "prompts/list"})
    assert init["result"]["protocolVersion"] == "2025-06-18"
    assert init["result"]["serverInfo"]["name"] == "supercut"
    assert "which song a sound comes from" in init["result"]["instructions"]
    names = [t["name"] for t in tools["result"]["tools"]]
    assert {"check", "render", "review_packet", "record_review", "answer_flag", "approve", "export"} <= set(names)
    assert all("project" in t["inputSchema"]["required"] for t in tools["result"]["tools"])
    assert [p["name"] for p in prompts["result"]["prompts"]] == ["make_mashup"]


def test_an_unknown_method_or_argument_is_refused(doc, tmp_path):
    assert talk({"method": "resources/list"})[0]["error"]["code"] == -32601
    text, failed = call("check", project=str(tmp_path / "p.json"), verbose=True)
    assert failed and "check has no argument verbose" in text
    text, failed = call("render", project=str(tmp_path / "p.json"))
    assert failed and text == "render needs name"


def test_a_new_project_is_written_once(tmp_path):
    path = str(tmp_path / "mashup" / "project.json")
    made, failed = call("new_project", project=path, title="Alpha x Beta", songs={"a": {"title": "Alpha"}, "b": "Beta"},
                        bpm=120, setup="full")
    assert not failed and made["setup"] == "full"
    p = project.load(path)
    assert p.songs["b"].title == "Beta" and p.raw["setup"] == "full"
    text, failed = call("new_project", project=path, title="Alpha x Beta", songs={"a": "Alpha"}, bpm=120)
    assert failed and "is there already" in text


def test_problems_come_back_as_the_project_file_names_them(doc, tmp_path):
    path = tmp_path / "project.json"
    project.save(str(path), {**doc, "tone": "silly"})
    found, failed = call("check", project=str(path))
    assert failed and any(p.startswith("tone") for p in found["problems"])


def test_the_steps_follow_the_setup(doc, tmp_path):
    path = tmp_path / "project.json"
    project.save(str(path), {**doc, "setup": "full"})
    reply = talk({"method": "prompts/get", "params": {"name": "make_mashup", "arguments": {"project": str(path)}}})[0]
    text = reply["result"]["messages"][0]["content"]["text"]
    assert "setup full" in text and "structure packet for the plan" in text and "listen packet" in text
    project.save(str(path), {**doc, "setup": "none"})
    reply = talk({"method": "prompts/get", "params": {"name": "make_mashup", "arguments": {"project": str(path)}}})[0]
    text = reply["result"]["messages"][0]["content"]["text"]
    assert "listen packet" not in text and "export" in text
    assert talk({"method": "prompts/get", "params": {"name": "make_mashup"}})[0]["error"]["message"] == "make_mashup needs project"


def test_a_problem_elsewhere_in_the_file_does_not_change_the_setup(doc, tmp_path):
    path = tmp_path / "project.json"
    doc["placements"][0]["source"] = "typo"
    path.write_text(json.dumps({**doc, "setup": "full"}), encoding="utf-8")
    ask = {"method": "prompts/get", "params": {"name": "make_mashup", "arguments": {"project": str(path)}}}
    assert "setup full" in talk(ask)[0]["result"]["messages"][0]["content"]["text"]
    path.write_text("{", encoding="utf-8")
    assert "not JSON" in talk(ask)[0]["error"]["message"]


def test_a_plan_review_through_the_tools(doc, tmp_path):
    path = str(tmp_path / "project.json")
    project.save(path, {**doc, "setup": 5})
    blocked, failed = call("render", project=path, name="a1", start=1, end=2)
    assert failed and "reviews the plan's structure" in blocked
    packet, _ = call("review_packet", project=path, target="plan", kind="structure")
    assert packet["models"] == ["claude-opus-5-5", "gpt-6.2-astra"] and packet["ask"].startswith("Read ")
    assert "Change no files." in open(packet["prompt"], encoding="utf-8").read()
    reply = 'Fine.\n```json\n{"verdict": "ready", "flags": [{"bars": [9, 32], "priority": 2, "issue": "a long verse"}]}\n```'
    recorded, _ = call("record_review", project=path, target="plan", kind="structure", reply=reply, reviewer="astra")
    assert recorded["flags"][0]["id"] == "F1" and recorded["flags"][0]["bar"] == 9
    answered, _ = call("answer_flag", project=path, target="plan", kind="structure", flag="F1", decision="reject",
                       why="Beta's verse runs that long")
    assert answered == {"flag": "F1", "decision": "reject", "why": "Beta's verse runs that long"}
    status, _ = call("review_status", project=path)
    assert status == {"setup": "full", "needs": ["structure", "listen"], "plan_passed": True}


@needs_ffmpeg
def test_a_source_by_bar(rendered):
    path, doc = rendered
    project.save(str(path), doc)
    found, failed = call("source", project=str(path), source="b", start=2, end=4)
    assert not failed and found["song"] == "Beta"
    assert found["columns"][:2] == ["bar", "start"] and [r[0] for r in found["rows"]] == [2, 3]
    assert found["roles"]["Vocals"] == "vocal"
    # Noise on every beat: each stem sounds in every bar
    assert all(level > -50 for row in found["rows"] for level in row[2:])


@needs_ffmpeg
def test_one_shots_go_straight_into_an_instrument(rendered, tmp_path):
    path, doc = rendered
    project.save(str(path), doc)
    found, failed = call("one_shots", project=str(path), source="a", stem="Drums", start=2, end=4, count=3)
    assert not failed and 1 <= len(found["rows"]) <= 3 and found["role"] == "groove"
    cut = dict(zip(found["columns"], found["rows"][0]))
    assert 2 <= round(cut["bar"], 1) < 4 and cut["length_ms"] <= 500 and cut["pitch"] is None
    doc = {**doc, "instruments": {"hit": {"source": "a", "stem": "Drums", "at_s": cut["at_s"], "length_ms": cut["length_ms"]}},
           "patterns": [{"bus": "Drums", "instrument": "hit", "at": 1, "bars": 1, "hits": [0.5]}]}
    sampled = path.parent / "sampled.json"
    project.save(str(sampled), doc)
    report, failed = call("render", project=str(sampled), name="a1", start=1, end=2)
    assert not failed and report["partial"]
    text, failed = call("one_shots", project=str(path), source="a", stem="Cowbell")
    assert failed and "no stem Cowbell" in text


def test_the_maker_is_pointed_at_docs_that_are_there():
    init = talk({"method": "initialize", "params": {}})[0]["result"]
    for doc in (mcp.CRAFT, mcp.FIELDS):
        assert os.path.isabs(doc) and os.path.exists(doc)
        assert doc in init["instructions"] and doc in mcp.STEPS["plan"]


def test_the_maker_is_told_to_sample_in_the_project():
    init = talk({"method": "initialize", "params": {}})[0]["result"]
    assert "one_shots" in init["instructions"] and "patterns" in init["instructions"]
    assert "one_shots" in mcp.STEPS["place"]
    # Samples made outside are welcome, whole parts are not
    for text in (init["instructions"], mcp.STEPS["place"]):
        assert "script of your own" in text and "syllable" in text


def test_mcp_handles_bad_prompt_setup_and_invalid_new_project(tmp_path):
    reply = talk({"method": "prompts/get",
                  "params": {"name": "make_mashup", "arguments": {"project": str(tmp_path / "p.json"), "setup": "nope"}}})[0]
    assert reply["error"]["code"] == -32602
    bad_args = talk({"method": "prompts/get", "params": {"name": "make_mashup", "arguments": ["not-a-dict"]}})[0]
    assert bad_args["error"]["code"] == -32602
    path = str(tmp_path / "bad.json")
    _, failed = call("new_project", project=path, title="A x B", songs={"a": "A"}, bpm=120, setup=99)
    assert failed and not os.path.exists(path)


def test_review_status_on_plan_checks_structure_only(doc, tmp_path):
    path = str(tmp_path / "project.json")
    project.save(path, {**doc, "setup": 4})
    status, failed = call("review_status", project=path, target="plan")
    assert not failed and status["needs"] == ["structure"]
    assert [r["kind"] for r in status["reviews"]] == ["structure"]


@needs_ffmpeg
def test_render_respects_master_false_and_single_stream_source(rendered, tmp_path):
    path, doc = rendered
    project.save(str(path), doc)
    report, failed = call("render", project=str(path), name="unmastered", master=False)
    assert not failed and "loudness" not in report
    # Explicit null optional arguments work
    found, failed = call("source", project=str(path), source="a", start=None, end=None)
    assert not failed and found["rows"]
    # Single-stream WAV file given as source.file works in source and one_shots
    single = {**doc, "sources": {**doc["sources"],
                                 "wav": {"song": "a", "file": "stems/a/drums.wav",
                                         "grid": {"bpm": 120.0, "beat_zero": 0.0}}}}
    s_path = path.parent / "single.json"
    project.save(str(s_path), single)
    res, failed = call("source", project=str(s_path), source="wav", start=1, end=3)
    assert not failed and "Mix" in res["columns"]
    shots, failed = call("one_shots", project=str(s_path), source="wav", stem="Mix", start=None, end=None, count=2)
    assert not failed and shots["stem"] == "Mix"
