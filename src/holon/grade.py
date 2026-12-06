"""Graded consolidation. Every proposed change is sealed in a hash-chained log before it is
tried, applied to a copy, scored on the standing questions, and kept only if the score rises
by the cell's margin and no user-stated unit was touched. Otherwise the copy is thrown away.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path

from . import ledger
from .ask import ask, usage
from .brain import LEDGER, SKIP_IN_STATE, Brain
from .operators import Proposal, apply, cell_dir, propose


def complexity(brain: Brain) -> float:
    """Structure size: mean edge weight per cell, share of units still visible, and cell count.
    A small penalty on it means a change that simplifies without losing recall counts as better."""
    n = max(1, len(brain.cells))
    edges = sum(w for c in brain.cells.values() for w in c.neighbours.values()) / 2
    visible = sum(len(c.units) for c in brain.cells.values()) / max(1, len(brain.units))
    return edges / n + visible + 0.05 * n


def evaluate(vault: Path, hdir: Path, k: int | None = None, cost_weight: float = 0.05,
             structure_weight: float = 0.002) -> dict:
    brain = Brain(vault, hdir)
    qs = brain.standing()
    if not qs:
        return {"n": 0, "recall": 0.0, "cost": 0.0, "complexity": 0.0, "score": 0.0, "missed": []}
    hits, cost, missed = 0, 0.0, []
    budget = max(1, int(brain.settings["budget"]))
    for q in qs:
        res = ask(brain, q["q"], k=k, log=False)
        got = {r["unit"] for r in res["results"]}
        want = {brain.resolve(u, q.get("hint", "")) for u in q.get("expect", [])} - {None}
        if want & got:
            hits += 1
        else:
            missed.append(q["q"])
        cost += len(res["woken"]) / budget
    n = len(qs)
    recall, cost, cx = hits / n, cost / n, complexity(brain)
    return {"n": n, "recall": round(recall, 4), "cost": round(cost, 4), "complexity": round(cx, 4),
            "score": round(recall - cost_weight * cost - structure_weight * cx, 6), "missed": missed}


def _standing_hash(hdir: Path) -> str:
    p = hdir / "standing.yaml"
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""


def _copy(hdir: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="holon-")) / ".holon"
    shutil.copytree(hdir, tmp, ignore=shutil.ignore_patterns(*SKIP_IN_STATE))
    return tmp


def _sync(src: Path, dst: Path) -> None:
    """Make dst/cells match src/cells, leaving the score logs in dst alone."""
    s, d = src / "cells", dst / "cells"
    for f in s.rglob("*"):
        if f.is_file() and f.name not in SKIP_IN_STATE:
            target = d / f.relative_to(s)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, target)
    for f in d.rglob("*"):
        if f.is_file() and f.name not in SKIP_IN_STATE and not (s / f.relative_to(d)).exists():
            f.unlink()


def consolidate(vault: str | Path, dry_run: bool = False, commit: bool = False,
                only: list[str] | None = None, log=print) -> dict:
    vault = Path(vault).resolve()
    hdir = vault / ".holon"
    brain = Brain(vault)
    proposals = [p for p in propose(brain) if not only or p.op in only]
    g0 = brain.settings.get("grading", {})
    k, cw = g0.get("k"), float(g0.get("cost_weight", 0.05))
    sw = float(g0.get("structure_weight", 0.002))
    base = evaluate(vault, hdir, k, cw, sw)
    log(f"baseline: {base['n']} standing questions, recall {base['recall']:.3f}, "
        f"cost {base['cost']:.3f}, score {base['score']:.4f}")
    report = {"baseline": base, "kept": [], "rolled_back": [], "dry_run": dry_run}
    if base["n"] == 0:
        log("no standing questions yet: nothing can be graded, so nothing changes")
        return report

    for p in proposals:
        if p.cell not in brain.cells:
            continue
        margin = float(brain.cells[p.cell].mechanics["grading"]["margin"])
        ledger_path = cell_dir(hdir, p.cell) / LEDGER
        if not dry_run:
            ledger.append(ledger_path, {
                "kind": "seal", "op": p.op, "params": p.params, "why": p.why,
                "state": ledger.tree_hash(hdir, SKIP_IN_STATE), "standing": _standing_hash(hdir),
                "baseline": {k_: base[k_] for k_ in ("n", "recall", "cost", "complexity", "score")},
                "rule": f"keep only if score > baseline + {margin} and no user-stated unit is touched",
            })
        tmp = _copy(hdir)
        try:
            apply(p, tmp)
            after = evaluate(vault, tmp, k, cw, sw)
            protected_hit = [u for u in p.touches if brain.is_protected(u)]
            keep = after["score"] > base["score"] + margin and not protected_hit
            reason = ("protected unit" if protected_hit else
                      f"score {base['score']:.5f} -> {after['score']:.5f}")
            entry = {**asdict(p), "after": {k_: after[k_] for k_ in ("recall", "cost", "complexity", "score")}, "reason": reason}
            if keep:
                if not dry_run:
                    _sync(tmp, hdir)
                base = after
                report["kept"].append(entry)
                log(f"kept      {p.op:<10} {p.cell}: {p.why} ({reason})")
            else:
                report["rolled_back"].append(entry)
                log(f"rolled back {p.op:<8} {p.cell}: {p.why} ({reason})")
            if not dry_run:
                ledger.append(ledger_path, {"kind": "grade", "op": p.op, "kept": keep, "reason": reason,
                                            "after": entry["after"]})
        finally:
            shutil.rmtree(tmp.parent, ignore_errors=True)

    if not dry_run:
        (hdir / "state.json").write_text(json.dumps({"usage_seen": len(usage(Brain(vault)))}))
        if commit:
            _commit(vault, len(report["kept"]), len(report["rolled_back"]))
    report["final"] = base
    return report


def _commit(vault: Path, kept: int, rolled: int) -> None:
    if not (vault / ".git").exists():
        return
    subprocess.run(["git", "-C", str(vault), "add", ".holon"], check=True)
    msg = f"Holon: consolidate ({kept} kept, {rolled} rolled back)"
    subprocess.run(["git", "-C", str(vault), "commit", "-q", "-m", msg], check=False)
