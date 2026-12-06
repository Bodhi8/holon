"""Answer a query: wake cells, let each woken cell search its own units, merge with citations."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass

from .activation import Level, all_woken, wake
from .brain import Brain
from .text import tokenize


@dataclass
class Hit:
    cell: str
    unit: str
    path: str
    heading: str
    text: str
    cite: str
    source: str
    score: float


def ask(brain: Brain, query: str, k: int | None = None, log: bool = True) -> dict:
    k = int(k or brain.settings["k"])
    level = wake(brain, query)
    woken = all_woken(level)
    act = _flatten(level)
    q = tokenize(query)
    hits: list[Hit] = []
    for cid in woken:
        cell = brain.cells[cid]
        for s, uid in brain.index.rank(q, docs=cell.units, k=int(brain.settings["per_cell"])):
            u = brain.units[uid]
            weight = s * (0.5 + 0.5 * act.get(cid, 0.0))
            hits.append(Hit(cid, uid, u.path, u.heading, u.text, u.cite(), u.source, round(weight, 4)))
    hits.sort(key=lambda h: (-h.score, h.unit))
    seen, merged = set(), []
    for h in hits:
        if h.unit not in seen:
            seen.add(h.unit)
            merged.append(h)
    merged = merged[:k]
    result = {
        "query": query,
        "woken": woken,
        "activation": {c: round(v, 3) for c, v in sorted(act.items(), key=lambda x: -x[1])},
        "results": [asdict(h) for h in merged],
        "agents": {cid: brain.cells[cid].agent for cid in woken if brain.cells[cid].agent},
    }
    if log:
        _log(brain, result)
    return result


def _flatten(level: Level) -> dict[str, float]:
    out = dict(level.activation)
    for sub in level.below:
        out.update(_flatten(sub))
    return out


def _log(brain: Brain, result: dict) -> None:
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "query": result["query"],
        "woken": result["woken"],
        "returned": [[r["cell"], r["unit"]] for r in result["results"]],
    }
    brain.hdir.mkdir(parents=True, exist_ok=True)
    with (brain.hdir / "usage.jsonl").open("a") as f:
        f.write(json.dumps(entry) + "\n")
    (brain.hdir / "last.json").write_text(json.dumps(result, indent=1))


def usage(brain: Brain, since: int = 0) -> list[dict]:
    p = brain.hdir / "usage.jsonl"
    if not p.exists():
        return []
    rows = [json.loads(line) for line in p.read_text().splitlines() if line.strip()]
    return rows[since:]
