"""Graded consolidation and the learning loop.

What can change, and what cannot:

    level 0  notes             never changed by Holon
    level 1  structure          cells, edges, merges, moves, child cells    (operators)
    level 2  learning rules     thresholds, damping, index weight, budget   (tune operator)
    fixed    the test           Brian's standing questions, and the rule that a change
                                may never make one of them fail

Every proposed change, at either level, is sealed in a hash-chained log before it is tried,
applied to a copy, and scored on two things: Brian's standing questions, and probe questions
the brain writes for itself from its own notes (a self-quiz). A change is kept only if
no standing question that passed now fails, no user-stated unit is touched, and the overall
score rises. Otherwise the copy is thrown away. `learn` repeats this, round after round,
until a round keeps nothing.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path

from . import ledger
from .ask import ask, usage
from .brain import LEDGER, SKIP_IN_STATE, Brain
from .operators import Proposal, apply, cell_dir, propose
from .text import tokenize

_URL = re.compile(r"https?://\S+")


def complexity(brain: Brain) -> float:
    """Structure size: mean edge weight per cell, share of units still visible, and cell count.
    A small penalty on it means a change that simplifies without losing recall counts as better."""
    n = max(1, len(brain.cells))
    edges = sum(w for c in brain.cells.values() for w in c.neighbours.values()) / 2
    visible = sum(len(c.units) for c in brain.cells.values()) / max(1, len(brain.units))
    return edges / n + visible + 0.05 * n


def make_probes(brain: Brain, n: int = 120, terms: int = 4) -> list[dict]:
    """The brain's self-quiz: for a fixed sample of units, a query made of the unit's most
    distinctive words. A structure that keeps its own notes findable answers these."""
    owned = {u for c in brain.cells.values() for u in c.units}
    out = []
    for uid in sorted(owned, key=lambda u: hashlib.sha1(u.encode()).hexdigest()):
        u = brain.units[uid]
        body = [t for t in tokenize(_URL.sub(" ", u.text)) if not t.isdigit()]
        if len(set(body)) < 6:
            continue
        words = sorted(set(body), key=lambda t: (-brain.index.idf.get(t, 0.0), t))[:terms]
        out.append({"q": " ".join(words), "expect": [uid], "origin": "probe"})
        if len(out) >= n:
            break
    return out


def _run(brain: Brain, qs: list[dict], k: int | None) -> tuple[list[str], list[str], float]:
    passed, missed_units, cost = [], [], 0.0
    # Cost is measured against a fixed yardstick, never against a setting the learner can tune:
    # dividing by the wake budget let raising the budget look cheaper.
    norm = float(brain.settings.get("grading", {}).get("cost_norm", 4))
    for q in qs:
        res = ask(brain, q["q"], k=k, log=False)
        got = {r["unit"] for r in res["results"]}
        want = {brain.alias(r) for r in (brain.resolve(u, q.get("hint", "")) for u in q.get("expect", [])) if r}
        if want & got:
            passed.append(q["q"])
        else:
            missed_units += sorted(want)
        cost += len(res["woken"]) / norm
    return passed, missed_units, cost


def evaluate(vault: Path, hdir: Path, probes: list[dict] | None = None) -> dict:
    brain = Brain(vault, hdir)
    g = brain.settings.get("grading", {})
    k = g.get("k")
    qs = brain.standing()
    probes = probes or []
    passed, missed_u, cost_u = _run(brain, qs, k)
    p_passed, missed_p, cost_p = _run(brain, probes, k)
    n, np_ = len(qs), len(probes)
    recall = len(passed) / n if n else 0.0
    precall = len(p_passed) / np_ if np_ else 0.0
    cost = (cost_u + cost_p) / max(1, n + np_)
    cx = complexity(brain)
    score = (recall + float(g.get("probe_weight", 0.5)) * precall
             - float(g.get("cost_weight", 0.05)) * cost - float(g.get("structure_weight", 0.002)) * cx)
    return {"n": n, "recall": round(recall, 4), "probes": np_, "probe_recall": round(precall, 4),
            "cost": round(cost, 4), "complexity": round(cx, 4), "score": round(score, 6),
            "passed": passed, "missed": [q["q"] for q in qs if q["q"] not in set(passed)],
            "missed_units": sorted(set(missed_u + missed_p))}


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def _copy(hdir: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="holon-")) / ".holon"
    shutil.copytree(hdir, tmp, ignore=shutil.ignore_patterns(*SKIP_IN_STATE))
    return tmp


def _sync(src: Path, dst: Path) -> None:
    """Make dst match src for cells and settings, leaving the score logs in dst alone."""
    shutil.copy2(src / "holon.yaml", dst / "holon.yaml")
    s, d = src / "cells", dst / "cells"
    for f in s.rglob("*"):
        if f.is_file() and f.name not in SKIP_IN_STATE:
            target = d / f.relative_to(s)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
    for f in d.rglob("*"):
        if f.is_file() and f.name not in SKIP_IN_STATE and not (s / f.relative_to(d)).exists():
            f.unlink()


def _ledger_for(hdir: Path, cid: str) -> Path:
    return hdir / LEDGER if cid == "*" else cell_dir(hdir, cid) / LEDGER


KEYS = ("n", "recall", "probes", "probe_recall", "cost", "complexity", "score")


def consolidate(vault: str | Path, dry_run: bool = False, commit: bool = False,
                only: list[str] | None = None, log=print) -> dict:
    vault = Path(vault).resolve()
    hdir = vault / ".holon"
    brain = Brain(vault)
    probes = make_probes(brain)
    base = evaluate(vault, hdir, probes)
    proposals = [p for p in propose(brain, missed=base["missed_units"]) if not only or p.op in only]
    log(f"baseline: {base['n']} standing questions (recall {base['recall']:.3f}), "
        f"{base['probes']} probes (recall {base['probe_recall']:.3f}), score {base['score']:.4f}")
    report = {"baseline": {k: base[k] for k in KEYS}, "kept": [], "rolled_back": [], "dry_run": dry_run}
    if base["n"] == 0 and base["probes"] == 0:
        log("nothing to grade against yet, so nothing changes")
        report["final"] = report["baseline"]
        return report

    for p in proposals:
        if p.cell != "*" and p.cell not in brain.cells:
            continue
        mech = brain.cells[p.cell].mechanics if p.cell != "*" else {"grading": {"margin": 0.0}}
        margin = float(mech["grading"]["margin"])
        lp = _ledger_for(hdir, p.cell)
        if not dry_run:
            ledger.append(lp, {
                "kind": "seal", "op": p.op, "params": p.params, "why": p.why,
                "state": ledger.tree_hash(hdir, SKIP_IN_STATE),
                "standing": _hash(brain.standing()), "probes": _hash(probes),
                "baseline": {k: base[k] for k in KEYS},
                "rule": f"keep only if no passing standing question fails, no user-stated unit is touched, "
                        f"and score > baseline + {margin}",
            })
        tmp = _copy(hdir)
        try:
            apply(p, tmp)
            after = evaluate(vault, tmp, probes)
            lost = sorted(set(base["passed"]) - set(after["passed"]))
            protected_hit = [u for u in p.touches if brain.is_protected(u)]
            keep = not lost and not protected_hit and after["score"] > base["score"] + margin
            reason = ("protected unit" if protected_hit else
                      f"would break {len(lost)} standing question(s)" if lost else
                      f"score {base['score']:.5f} -> {after['score']:.5f}")
            entry = {**asdict(p), "after": {k: after[k] for k in KEYS}, "reason": reason}
            if keep:
                if not dry_run:
                    _sync(tmp, hdir)
                base = after
                report["kept"].append(entry)
                log(f"kept        {p.op:<10} {p.cell}: {p.why} ({reason})")
            else:
                report["rolled_back"].append(entry)
                log(f"rolled back {p.op:<10} {p.cell}: {p.why} ({reason})")
            if not dry_run:
                ledger.append(lp, {"kind": "grade", "op": p.op, "kept": keep, "reason": reason,
                                   "after": entry["after"]})
        finally:
            shutil.rmtree(tmp.parent, ignore_errors=True)

    if not dry_run:
        (hdir / "state.json").write_text(json.dumps({"usage_seen": len(usage(Brain(vault)))}))
        if commit:
            _commit(vault, f"Holon: consolidate ({len(report['kept'])} kept, {len(report['rolled_back'])} rolled back)")
    report["final"] = {k: base[k] for k in KEYS}
    return report


def learn(vault: str | Path, rounds: int = 3, dry_run: bool = False, commit: bool = False, log=print) -> dict:
    """Consolidate round after round, until a round keeps nothing. Each round starts from the
    structure the last one left, so cells can divide, then their children can divide again."""
    from .importer import ensure_catch_all

    vault = Path(vault).resolve()
    if not dry_run:
        ensure_catch_all(vault / ".holon")
    history = []
    for r in range(1, rounds + 1):
        log(f"-- round {r}")
        rep = consolidate(vault, dry_run=dry_run, log=log)
        history.append(rep)
        if not rep["kept"] or dry_run:
            break
    first, last = history[0]["baseline"], history[-1]["final"]
    kept = sum(len(h["kept"]) for h in history)
    if commit and not dry_run and kept:
        _commit(vault, f"Holon: learn ({kept} changes kept over {len(history)} rounds)")
    return {"rounds": len(history), "kept": kept, "start": first, "end": last, "history": history}


def _commit(vault: Path, msg: str) -> None:
    if not (vault / ".git").exists():
        return
    subprocess.run(["git", "-C", str(vault), "add", ".holon"], check=True)
    subprocess.run(["git", "-C", str(vault), "commit", "-q", "-m", msg], check=False)
