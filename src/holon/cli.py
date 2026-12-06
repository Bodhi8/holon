"""holon command line. Nothing runs unless you call it."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from . import ledger
from .activation import wake
from .ask import ask
from .brain import LEDGER, Brain
from .grade import consolidate, evaluate, learn, make_probes
from .importer import build
from .text import tokenize


def _vault(args) -> Path:
    return Path(args.vault).resolve()


def cmd_init(args):
    plan = yaml.safe_load(Path(args.plan).read_text()) if args.plan else None
    hdir = build(_vault(args), plan, force=args.force)
    b = Brain(_vault(args))
    print(f"built {hdir}: {len(b.cells)} cells, {len(b.units)} units, {len(b.standing())} standing questions")


def cmd_ask(args):
    b = Brain(_vault(args))
    res = ask(b, " ".join(args.query), k=args.k)
    if args.json:
        print(json.dumps(res, indent=1))
        return
    print("woke: " + ", ".join(f"{c} ({res['activation'][c]:.2f})" for c in res["woken"]))
    for i, r in enumerate(res["results"], 1):
        first = " ".join(r["text"].split())[:160]
        tag = " [user]" if r["source"] == "user" else ""
        print(f"{i:>2}. {r['cite']}{tag}  ({r['cell']})\n    {first}")


def cmd_wake(args):
    b = Brain(_vault(args))
    level = wake(b, " ".join(args.query))

    def show(lv, depth=0):
        for cid in sorted(lv.activation, key=lambda c: -lv.activation[c]):
            mark = "*" if cid in lv.woken else " "
            print(f"{'  ' * depth}{mark} {lv.activation[cid]:.3f}  seed {lv.seed[cid]:.3f}  "
                  f"threshold {b.cells[cid].threshold:.2f}  {cid}")
        for sub in lv.below:
            show(sub, depth + 1)

    show(level)


def cmd_accept(args):
    """Record that the last answer (or chosen results from it) was right: it becomes a standing question."""
    b = Brain(_vault(args))
    last = json.loads((b.hdir / "last.json").read_text())
    picks = args.results or [1]
    units = [last["results"][i - 1] for i in picks]
    entry = {"q": last["query"], "expect": [u["unit"] for u in units],
             "hint": " ".join(u["text"] for u in units)[:200], "origin": "user"}
    path = b.hdir / "standing.yaml"
    qs = b.standing()
    qs.append(entry)
    path.write_text(yaml.safe_dump(qs, sort_keys=False, allow_unicode=True, width=1000))
    print(f"standing question added: {entry['q']!r} -> {len(entry['expect'])} unit(s)")


def cmd_miss(args):
    """The last answer missed. Name what it should have found; that becomes a standing question."""
    b = Brain(_vault(args))
    last = json.loads((b.hdir / "last.json").read_text())
    q = " ".join(args.should)
    ranked = b.index.rank(tokenize(q), k=args.top)
    if not ranked:
        print("nothing in the vault matches that; try other words")
        return
    for i, (_, uid) in enumerate(ranked, 1):
        u = b.units[uid]
        print(f"{i}. {u.cite()}  {' '.join(u.text.split())[:120]}")
    pick = ranked[args.pick - 1][1]
    entry = {"q": last["query"], "expect": [pick], "hint": b.units[pick].text[:200], "origin": "user-miss"}
    qs = b.standing()
    qs.append(entry)
    (b.hdir / "standing.yaml").write_text(yaml.safe_dump(qs, sort_keys=False, allow_unicode=True, width=1000))
    print(f"standing question added: {entry['q']!r} should find {b.units[pick].cite()} (result {args.pick} above)")


def cmd_learn(args):
    rep = learn(_vault(args), rounds=args.rounds, dry_run=args.dry_run, commit=args.commit)
    s, e = rep["start"], rep["end"]
    print(f"learned: {rep['kept']} changes kept over {rep['rounds']} round(s); "
          f"standing recall {s['recall']:.3f} -> {e['recall']:.3f}, "
          f"self-quiz recall {s['probe_recall']:.3f} -> {e['probe_recall']:.3f}, "
          f"score {s['score']:.4f} -> {e['score']:.4f}" + (" (dry run)" if args.dry_run else ""))


def cmd_consolidate(args):
    rep = consolidate(_vault(args), dry_run=args.dry_run, commit=args.commit, only=args.only)
    f = rep.get("final", rep["baseline"])
    print(f"done: {len(rep['kept'])} kept, {len(rep['rolled_back'])} rolled back; "
          f"recall {rep['baseline']['recall']:.3f} -> {f['recall']:.3f}, score {rep['baseline']['score']:.4f} -> {f['score']:.4f}"
          + (" (dry run, nothing written)" if args.dry_run else ""))


def cmd_grade(args):
    b = Brain(_vault(args))
    r = evaluate(_vault(args), b.hdir, make_probes(b))
    print(f"{r['n']} standing questions: recall {r['recall']:.3f}; {r['probes']} self-quiz probes: "
          f"recall {r['probe_recall']:.3f}; cost {r['cost']:.3f}, score {r['score']:.4f}")
    for q in r["missed"]:
        print(f"  missed: {q}")


def cmd_verify(args):
    b = Brain(_vault(args))
    bad = 0
    logs = [("*", b.hdir / LEDGER)] + [(cid, c.dir / LEDGER) for cid, c in b.cells.items()]
    for cid, p in logs:
        if p.exists():
            ok, msg = ledger.verify(p)
            print(f"{'ok ' if ok else 'BAD'} {cid}: {len(ledger.read(p))} records{'' if ok else ' - ' + msg}")
            bad += not ok
    sys.exit(1 if bad else 0)


def cmd_status(args):
    b = Brain(_vault(args))

    def show(cid, depth=0):
        c = b.cells[cid]
        print(f"{'  ' * depth}{cid}: {len(c.units)} units, threshold {c.threshold:.2f}, "
              f"{len(c.neighbours)} neighbours, {len(c.graph['hidden'])} merged")
        for ch in c.children:
            show(ch, depth + 1)

    for cid in b.top:
        show(cid)
    print(f"{len(b.cells)} cells, {len(b.units)} units, {len(b.standing())} standing questions")


def cmd_setup_claude(args):
    from .setup_claude import main as setup

    setup(_vault(args))


def cmd_mcp(args):
    from .mcp_server import serve

    serve(_vault(args))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="holon", description="Holon: A Multidimensional Cognitive System")
    ap.add_argument("--vault", default=".", help="vault folder (default: current folder)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("init", help="build .holon for a vault")
    s.add_argument("--plan", help="YAML plan naming the cells")
    s.add_argument("--force", action="store_true", help="rebuild an existing .holon")
    s.set_defaults(fn=cmd_init)

    s = sub.add_parser("ask", help="wake cells and answer")
    s.add_argument("query", nargs="+")
    s.add_argument("-k", type=int)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_ask)

    s = sub.add_parser("wake", help="show which cells a query wakes, without searching")
    s.add_argument("query", nargs="+")
    s.set_defaults(fn=cmd_wake)

    s = sub.add_parser("accept", help="mark the last answer right; it becomes a standing question")
    s.add_argument("results", nargs="*", type=int, help="result numbers to accept (default 1)")
    s.set_defaults(fn=cmd_accept)

    s = sub.add_parser("miss", help="the last answer missed; name what it should have found")
    s.add_argument("should", nargs="+", help="words from the note it should have found")
    s.add_argument("--pick", type=int, default=1, help="which match is the right one (default 1)")
    s.add_argument("--top", type=int, default=3)
    s.set_defaults(fn=cmd_miss)

    s = sub.add_parser("learn", help="consolidate round after round until nothing improves")
    s.add_argument("--rounds", type=int, default=3)
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--commit", action="store_true", help="git commit .holon afterwards")
    s.set_defaults(fn=cmd_learn)

    s = sub.add_parser("consolidate", help="propose, test and keep or roll back changes")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--commit", action="store_true", help="git commit .holon afterwards")
    s.add_argument("--only", nargs="*", help="operators to try, e.g. merge migrate")
    s.set_defaults(fn=cmd_consolidate)

    s = sub.add_parser("grade", help="score the brain on its standing questions")
    s.set_defaults(fn=cmd_grade)
    s = sub.add_parser("verify", help="check every score log's hash chain")
    s.set_defaults(fn=cmd_verify)
    s = sub.add_parser("status", help="list cells")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("setup-claude", help="print the Claude Desktop config entry for this vault")
    s.set_defaults(fn=cmd_setup_claude)
    s = sub.add_parser("mcp", help="run the MCP server over stdio")
    s.set_defaults(fn=cmd_mcp)

    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
