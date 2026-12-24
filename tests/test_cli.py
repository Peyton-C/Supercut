"""CLI subcommands."""
import json

from supercut import cli, project


def test_new_creates_parent_dir_and_refuses_overwrite(tmp_path, capsys):
    target = tmp_path / "mashup" / "project.json"
    rc = cli.main(["new", str(target), "--title", "Alpha x Beta", "--song", "a=Alpha", "--song", "b=Beta",
                   "--bpm", "120", "--setup", "full"])
    assert rc == 0 and target.exists()
    p = project.load(str(target))
    assert p.raw["setup"] == "full" and p.title == "Alpha x Beta"
    # Second call refuses to overwrite
    rc2 = cli.main(["new", str(target), "--title", "Alpha x Beta", "--song", "a=Alpha", "--bpm", "120"])
    assert rc2 == 1
    out = capsys.readouterr().out
    assert "already" in out
    # Legacy numeric setup still maps to canonical mode
    legacy = tmp_path / "legacy" / "project.json"
    assert cli.main(["new", str(legacy), "--title", "Alpha x Beta", "--song", "a=Alpha", "--bpm", "120", "--setup", "4"]) == 0
    assert project.load(str(legacy)).raw["setup"] == "full"


def test_check_roadmap_and_review_status_plan(doc, tmp_path, capsys):
    path = tmp_path / "project.json"
    project.save(str(path), {**doc, "setup": 4})
    assert cli.main(["check", str(path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["errors"] == []
    assert cli.main(["roadmap", str(path)]) == 0
    assert "| Intro |" in capsys.readouterr().out
    assert cli.main(["review", "status", str(path), "plan"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert [r["kind"] for r in status["reviews"]] == ["structure"]


def test_render_invalid_name_returns_json_error(doc, tmp_path, capsys):
    path = tmp_path / "project.json"
    project.save(str(path), doc)
    rc = cli.main(["render", str(path), "../bad", "--start", "1", "--end", "2"])
    assert rc == 1
    err = json.loads(capsys.readouterr().out)
    assert "error" in err
