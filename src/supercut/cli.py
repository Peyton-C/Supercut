"""The supercut command. Each subcommand prints JSON or markdown compact enough for a model to read in one pass."""
from __future__ import annotations

import argparse
import json
import sys

from . import export as export_
from . import lint as lint_
from . import project as project_
from . import render as render_
from . import review as review_
from . import roadmap as roadmap_


def _load(path: str) -> project_.Project:
    try:
        return project_.load(path)
    except project_.ProjectError as e:
        print(json.dumps({"problems": e.problems}, indent=2))
        sys.exit(2)


def cmd_check(args) -> int:
    findings = lint_.lint(_load(args.project))
    print(json.dumps(lint_.report(findings), indent=2, ensure_ascii=False))
    return 1 if lint_.blocking(findings) else 0


def cmd_roadmap(args) -> int:
    project = _load(args.project)
    findings = lint_.lint(project)
    if args.json:
        print(json.dumps(roadmap_.rows(project, findings), indent=2, ensure_ascii=False))
    else:
        print(roadmap_.markdown(project, findings), end="")
    return 0


def cmd_render(args) -> int:
    project = _load(args.project)
    try:
        result = render_.render(project, args.name, start=args.start, end=args.end,
                                do_master=False if args.no_master else None)
    except render_.Blocked as e:
        print(json.dumps({"blocked": [f.to_dict() for f in e.findings]}, indent=2, ensure_ascii=False))
        return 1
    except render_.Unreviewed as e:
        print(json.dumps({"blocked": str(e)}, indent=2, ensure_ascii=False))
        return 1
    print(json.dumps({"folder": result.folder, **result.report}, indent=2, ensure_ascii=False))
    return 0


def cmd_export(args) -> int:
    project = _load(args.project)
    try:
        report = export_.export(project, args.render, music=args.music, replace=args.replace)
    except export_.ExportError as e:
        print(json.dumps({"not_exported": str(e)}, indent=2, ensure_ascii=False))
        return 1
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def _review(run):
    def wrapped(args) -> int:
        try:
            result = run(_load(args.project), args)
        except review_.ReviewError as e:
            print(json.dumps({"error": str(e)}, indent=2, ensure_ascii=False))
            return 1
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    return wrapped


def _packet(project, args):
    bars = [float(b) for b in args.spot]
    return review_.packet(project, args.target, args.kind, against=args.against, spot_bars=bars,
                          instrumental=args.instrumental, fixes_only=args.fixes_only)


def _record(project, args):
    reply = sys.stdin.read() if args.reply == "-" else open(args.reply, encoding="utf-8").read()
    review = review_.record(project, args.target, args.kind, reply, args.reviewer)
    return {k: v for k, v in review.items() if k != "reply"}


def _answer(project, args):
    return review_.answer(project, args.target, args.kind, args.flag, args.decision, args.why)


def _status(project, args):
    kinds = review_.SETUPS[review_.setup(project)]
    out = {"setup": review_.setup(project), "plan_passed": review_.plan_passed(project)}
    if args.target:
        out["reviews"] = []
        for kind in kinds:
            s = review_.status(project, args.target, kind)
            entry = s.to_dict()
            if s.recorded:
                entry["flags"] = review_.load(project, args.target, kind)["flags"]
            out["reviews"].append(entry)
    return out


def _approve(project, args):
    return review_.approve(project, args.render)


def cmd_mcp(args) -> int:
    from . import mcp
    return mcp.main()


def cmd_new(args) -> int:
    songs = {}
    for spec in args.song:
        sid, _, title = spec.partition("=")
        songs[sid] = {"title": title or sid}
    doc = project_.new(args.title, songs, {"bpm": args.bpm, "beat_zero": 0.0}, tone=args.tone)
    project_.save(args.project, doc)
    print(args.project)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="supercut", description="Agent-driven mashups")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("new", help="start a project file")
    p.add_argument("project")
    p.add_argument("--title", required=True, help="<A> x <B>")
    p.add_argument("--song", action="append", required=True, help="id=Title, once per song")
    p.add_argument("--bpm", type=float, required=True, help="the mashup's tempo")
    p.add_argument("--tone", choices=project_.TONES, default="serious")
    p.set_defaults(run=cmd_new)

    p = sub.add_parser("check", help="validate and lint a project")
    p.add_argument("project")
    p.set_defaults(run=cmd_check)

    p = sub.add_parser("roadmap", help="the roadmap, one row per section")
    p.add_argument("project")
    p.add_argument("--json", action="store_true")
    p.set_defaults(run=cmd_roadmap)

    p = sub.add_parser("render", help="render the project, or a bar range of it, under renders/")
    p.add_argument("project")
    p.add_argument("name", help="the render's folder name, such as v1")
    p.add_argument("--start", type=float, help="first bar, for an audition")
    p.add_argument("--end", type=float, help="bar to stop before")
    p.add_argument("--no-master", action="store_true")
    p.set_defaults(run=cmd_render)

    p = sub.add_parser("export", help="write an approved render's deliverables to the music folder")
    p.add_argument("project")
    p.add_argument("render", help="the render's name, which the project's approved must name")
    p.add_argument("--music", help="the music folder (default: $SUPERCUT_MUSIC or ~/Music)")
    p.add_argument("--replace", action="store_true", help="write over deliverables already there")
    p.set_defaults(run=cmd_export)

    p = sub.add_parser("review", help="review packets, reviewers' flags and the maker's answers")
    rsub = p.add_subparsers(dest="action", required=True)

    q = rsub.add_parser("packet", help="make the prompt and clips for a reviewer")
    q.add_argument("project")
    q.add_argument("target", help="a render's name, or plan for a structure review before any audio")
    q.add_argument("kind", choices=review_.KINDS)
    q.add_argument("--against", help="an earlier render whose accepted flags get A/B clips")
    q.add_argument("--spot", action="append", default=[], help="a bar to clip, with the source stems under it")
    q.add_argument("--instrumental", action="store_true", help="add chunks of the instrumental alone")
    q.add_argument("--fixes-only", action="store_true", help="only the fixes and spots, not the whole master")
    q.set_defaults(run=_review(_packet))

    q = rsub.add_parser("record", help="store a reviewer's reply and number its flags")
    q.add_argument("project")
    q.add_argument("target")
    q.add_argument("kind", choices=review_.KINDS)
    q.add_argument("reply", help="a file holding the reply, or - for stdin")
    q.add_argument("--reviewer", required=True, help="who reviewed, such as the model")
    q.set_defaults(run=_review(_record))

    q = rsub.add_parser("answer", help="accept or reject a flag, with the reason")
    q.add_argument("project")
    q.add_argument("target")
    q.add_argument("kind", choices=review_.KINDS)
    q.add_argument("flag", help="the flag's id, such as F2")
    q.add_argument("decision", choices=("accept", "reject"))
    q.add_argument("--why", required=True)
    q.set_defaults(run=_review(_answer))

    q = rsub.add_parser("status", help="which reviews the setup needs and where they stand")
    q.add_argument("project")
    q.add_argument("target", nargs="?")
    q.set_defaults(run=_review(_status))

    p = sub.add_parser("approve", help="approve a render once its setup's reviews have passed")
    p.add_argument("project")
    p.add_argument("render")
    p.set_defaults(run=_review(_approve))

    p = sub.add_parser("mcp", help="run the MCP server for opencode-audio, over stdin and stdout")
    p.set_defaults(run=cmd_mcp)

    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
