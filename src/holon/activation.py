"""Query-gated waking: a query seeds activation on membranes, activation spreads along
weighted edges, and only cells that reach their own threshold wake. Inside a woken cell
the same rule runs on its child cells, level by level.

    a_j(t+1) = seed_j + damping * sum_i a_i(t) * w_ij / W_i     cell j wakes if a_j >= threshold_j

W_i is the total weight on cell i's edges (at least 1), so a hub with many links spreads
thinly to each neighbour instead of flooding them (the fan effect of spreading activation).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .brain import Brain
from .text import BM25, tokenize


@dataclass
class Level:
    parent: str | None
    seed: dict[str, float]
    activation: dict[str, float]
    woken: list[str]
    below: list["Level"] = field(default_factory=list)


def wake_level(brain: Brain, query: str, parent: str | None, budget: int) -> Level:
    ids = brain.siblings(parent)
    if not ids:
        return Level(parent, {}, {}, [])
    q = tokenize(query)
    bm = BM25({cid: brain.cells[cid].membrane_tokens() for cid in ids})
    raw = {cid: bm.score(q, cid) for cid in ids}
    # The membrane also carries an index of what the cell holds: its best unit match.
    # Reading the index is cheap; running a cell's agent is what waking pays for.
    held = {cid: _best_unit(brain, q, cid) for cid in ids}
    top = max(raw.values(), default=0.0)
    top_held = max(held.values(), default=0.0)
    mix = float(brain.settings.get("index_weight", 0.5))
    seed = {
        cid: (1 - mix) * (raw[cid] / top if top > 0 else 0.0) + mix * (held[cid] / top_held if top_held > 0 else 0.0)
        for cid in ids
    }
    top = max(seed.values(), default=0.0)

    a = dict(seed)
    damping = float(brain.settings["damping"])
    w = {(i, j): brain.edge(i, j) for i in ids for j in ids if i != j}
    fan = {i: max(1.0, sum(w[(i, j)] for j in ids if j != i)) for i in ids}
    for _ in range(int(brain.settings["steps"])):
        a = {j: seed[j] + damping * sum(a[i] * w[(i, j)] / fan[i] for i in ids if i != j) for j in ids}
    peak = max(a.values(), default=0.0)
    if peak > 0:
        a = {cid: v / peak for cid, v in a.items()}

    order = sorted(ids, key=lambda c: (-a[c], c))
    woken = [c for c in order if a[c] > 0 and a[c] >= brain.cells[c].threshold][:budget]
    if not woken and top > 0:
        woken = [order[0]]
    return Level(parent, seed, a, woken)


def _units_below(brain: Brain, cid: str) -> list[str]:
    cell = brain.cells[cid]
    out = list(cell.units)
    for ch in cell.children:
        out += _units_below(brain, ch)
    return out


def _best_unit(brain: Brain, q: list[str], cid: str) -> float:
    ranked = brain.index.rank(q, docs=_units_below(brain, cid), k=1)
    return ranked[0][0] if ranked else 0.0


def wake(brain: Brain, query: str, parent: str | None = None) -> Level:
    budget = brain.settings["budget"] if parent is None else brain.settings["child_budget"]
    level = wake_level(brain, query, parent, int(budget))
    for cid in level.woken:
        if brain.cells[cid].children:
            level.below.append(wake(brain, query, cid))
    return level


def all_woken(level: Level) -> list[str]:
    out = list(level.woken)
    for sub in level.below:
        out += all_woken(sub)
    return out
