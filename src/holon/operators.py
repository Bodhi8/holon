"""Reorganization operators. Each proposal changes only files under .holon, never the notes.

strengthen  two sibling cells used together in answers: raise the edge between them
decay       an edge unused across the window: lower it, drop it below the floor
merge       two near-identical inferred units in one cell: hide the shorter
migrate     a unit that fits another cell's membrane much better: move it there
divide      a cluster inside a large cell: promote it to a child cell with its own membrane
refresh     a membrane's keywords no longer describe the units it holds: recompute them
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

import yaml

from .ask import usage
from .brain import Brain
from .text import BM25, jaccard, top_terms
from .units import split_front_matter


@dataclass
class Proposal:
    op: str
    cell: str
    params: dict
    why: str
    touches: list[str] = field(default_factory=list)  # unit ids the change would hide or alter


def cell_dir(hdir: Path, cid: str) -> Path:
    parts = cid.split("/")
    d = hdir / "cells" / parts[0]
    for p in parts[1:]:
        d = d / "cells" / p
    return d


def read_meta(d: Path) -> tuple[dict, str]:
    meta, body, _ = split_front_matter((d / "cell.md").read_text())
    return meta, body


def write_meta(d: Path, meta: dict, body: str) -> None:
    fm = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()
    (d / "cell.md").write_text(f"---\n{fm}\n---\n{body.lstrip()}" if body.strip() else f"---\n{fm}\n---\n")


def read_graph(d: Path) -> dict:
    p = d / "graph.json"
    g = json.loads(p.read_text()) if p.exists() else {}
    for key, empty in (("hidden", {}), ("moved_in", []), ("moved_out", []), ("edges", {})):
        g.setdefault(key, empty)
    return g


def write_graph(d: Path, g: dict) -> None:
    (d / "graph.json").write_text(json.dumps(g, indent=1, sort_keys=True) + "\n")


def window(brain: Brain) -> list[dict]:
    sp = brain.hdir / "state.json"
    seen = json.loads(sp.read_text()).get("usage_seen", 0) if sp.exists() else 0
    return usage(brain, since=seen)


# ---------------------------------------------------------------------- proposing
def propose(brain: Brain, limit_per_op: int = 8, missed: list[str] | None = None) -> list[Proposal]:
    rows = window(brain)
    out: list[Proposal] = []
    out += _tune(brain, rows, missed or [])
    out += _strengthen(brain, rows)
    out += _decay(brain, rows)
    out += _merge(brain)[:limit_per_op]
    out += _migrate(brain)[:limit_per_op]
    out += _divide(brain, rows)
    out += _refresh(brain)
    return out


# The learning rules themselves are open to graded change: the system tunes how it learns.
TUNABLE = {  # setting: (step, low, high)
    "damping": (0.1, 0.0, 0.8),
    "index_weight": (0.1, 0.0, 1.0),
    "budget": (1, 2, 8),
    "per_cell": (1, 2, 8),
}


def _tune(brain: Brain, rows: list[dict], missed: list[str]) -> list[Proposal]:
    out = []
    for key, (step, lo, hi) in TUNABLE.items():
        cur = brain.settings[key]
        for new in (cur - step, cur + step):
            new = round(new, 3) if isinstance(step, float) else int(new)
            if lo <= new <= hi:
                out.append(Proposal("tune", "*", {"scope": "brain", "key": key, "value": new, "was": cur},
                                    f"try {key} {cur} -> {new}"))
    # a cell holding units the brain failed to find may be waking too rarely
    owners = Counter(brain.owner(u) for u in missed)
    for cid, n in owners.most_common(6):
        if cid and brain.cells[cid].threshold > 0.1:
            t = round(brain.cells[cid].threshold - 0.05, 3)
            out.append(Proposal("tune", cid, {"scope": "cell", "key": "threshold", "value": t,
                                              "was": brain.cells[cid].threshold},
                                f"{n} missed unit(s) live here: wake more easily"))
    # a cell woken often that rarely contributes may be waking too easily
    if len(rows) >= 5:
        woke = Counter(c for r in rows for c in r.get("woken", []))
        helped = Counter(c for r in rows for c in _contributors(r))
        for cid, n in woke.items():
            if cid in brain.cells and n >= 0.6 * len(rows) and helped[cid] <= 0.2 * n:
                t = round(min(0.95, brain.cells[cid].threshold + 0.05), 3)
                out.append(Proposal("tune", cid, {"scope": "cell", "key": "threshold", "value": t,
                                                  "was": brain.cells[cid].threshold},
                                    f"woke in {n} of {len(rows)} queries but helped in {helped[cid]}"))
    return out


def _contributors(row: dict) -> set[str]:
    return {cell for cell, _ in row.get("returned", [])}


def _strengthen(brain: Brain, rows: list[dict]) -> list[Proposal]:
    pairs: Counter = Counter()
    for row in rows:
        used = sorted(c for c in _contributors(row) if c in brain.cells)
        for a, b in combinations(used, 2):
            if brain.cells[a].parent == brain.cells[b].parent:
                pairs[(a, b)] += 1
    out = []
    for (a, b), n in pairs.items():
        if n >= 2 and brain.edge(a, b) < 1.0:
            delta = float(brain.cells[a].mechanics["strengthen"])
            out.append(Proposal("strengthen", a, {"other": b, "delta": delta}, f"used together in {n} answers"))
    return out


def _decay(brain: Brain, rows: list[dict]) -> list[Proposal]:
    out = []
    for cid, cell in brain.cells.items():
        m = cell.mechanics
        if len(rows) < int(m["min_queries"]):
            continue
        for other, w in cell.neighbours.items():
            if other not in brain.cells:
                continue
            together = sum(1 for r in rows if {cid, other} <= set(r.get("woken", [])))
            if together == 0:
                out.append(Proposal("decay", cid, {"other": other, "factor": 1 - float(m["decay"]),
                                                   "floor": float(m["floor"])},
                                    f"never woken together in the last {len(rows)} queries"))
    return out


def _merge(brain: Brain) -> list[Proposal]:
    out = []
    for cid, cell in brain.cells.items():
        th = float(cell.mechanics["merge_jaccard"])
        ids = [u for u in cell.units if not brain.is_protected(u)]
        for a, b in combinations(ids, 2):
            ua, ub = brain.units[a], brain.units[b]
            if _refs(ua) != _refs(ub):
                continue  # different links: each unit carries a reference the other lacks
            ba, bb = _body(ua), _body(ub)
            if len(set(ba)) < 6 or len(set(bb)) < 6:
                continue  # one-line template text is not worth merging
            j = jaccard(ba, bb)
            if j >= th:
                keep, hide = (a, b) if len(ua.text) >= len(ub.text) else (b, a)
                out.append(Proposal("merge", cid, {"keep": keep, "hide": hide},
                                    f"{j:.2f} word overlap", touches=[hide]))
    out.sort(key=lambda p: p.why, reverse=True)
    return out


def _body(u) -> list[str]:
    """Tokens of the unit's own words: no note title, heading or URLs."""
    from .text import tokenize

    return tokenize(_URLS.sub(" ", u.text))


_URLS = re.compile(r"https?://\S+")


def _refs(u) -> set[str]:
    return set(_URLS.findall(u.text)) | set(u.links)


def _migrate(brain: Brain) -> list[Proposal]:
    out = []
    groups: dict[str | None, list[str]] = {}
    for cid, c in brain.cells.items():
        groups.setdefault(c.parent, []).append(cid)
    for parent, ids in groups.items():
        if len(ids) < 2:
            continue
        bm = BM25({cid: brain.cells[cid].membrane_tokens() for cid in ids})
        for cid in ids:
            ratio_needed = float(brain.cells[cid].mechanics["migrate_ratio"])
            for uid in brain.cells[cid].units:
                toks = brain.units[uid].tokens
                own = bm.score(toks, cid)
                best = max(((bm.score(toks, o), o) for o in ids if o != cid), default=(0.0, None))
                if best[1] and best[0] > 1.0 and best[0] >= ratio_needed * max(own, 1e-9):
                    ratio = best[0] / own if own > 0 else float("inf")
                    out.append(Proposal("migrate", cid, {"unit": uid, "to": best[1], "fit": round(best[0], 3),
                                                         "own_fit": round(own, 3)},
                                        f"fits {best[1]} {'far' if ratio > 99 else f'{ratio:.1f}x'} better than {cid}"))
    out.sort(key=lambda p: -(p.params["fit"] - p.params["own_fit"]))
    return out


def _divide(brain: Brain, rows: list[dict]) -> list[Proposal]:
    out = []
    hits: Counter = Counter(u for r in rows for _, u in r.get("returned", []))
    for cid, cell in brain.cells.items():
        n_min = int(cell.mechanics["divide_min_units"])
        units = cell.units
        if len(units) < 2 * n_min:
            continue
        df: Counter = Counter(t for uid in units for t in set(brain.units[uid].tokens))
        name_words = set(cell.membrane_tokens())
        best = None
        for term, n in df.items():
            if term in name_words or not (n_min <= n <= 0.6 * len(units)) or term.isdigit():
                continue
            members = [u for u in units if term in brain.units[u].tokens]
            cohesion = sum(jaccard(brain.units[a].tokens, brain.units[b].tokens)
                           for a, b in combinations(members, 2)) / max(1, n * (n - 1) / 2)
            used = sum(hits[u] for u in members)
            score = cohesion * n * (1 + used)
            if best is None or score > best[0]:
                best = (score, term, members, cohesion)
        if best and best[3] >= 0.08:
            _, term, members, cohesion = best
            keywords = top_terms([brain.units[u].tokens for u in members], brain.index.idf, 12)
            out.append(Proposal("divide", cid, {"child": term, "units": members, "keywords": keywords,
                                                "name": f"{cell.name}: {term}"},
                                f"{len(members)} units about '{term}', cohesion {cohesion:.2f}"))
    return out


def _refresh(brain: Brain) -> list[Proposal]:
    out = []
    for cid, cell in brain.cells.items():
        if not cell.units:
            continue
        new = top_terms([brain.units[u].tokens for u in cell.units], brain.index.idf, 15)
        if jaccard(new, cell.keywords) < 0.6:
            out.append(Proposal("refresh", cid, {"keywords": new}, "membrane keywords drifted from its units"))
    return out


# ---------------------------------------------------------------------- applying
def apply(p: Proposal, hdir: Path) -> None:
    d = cell_dir(hdir, p.cell) if p.cell != "*" else hdir
    if p.op in ("strengthen", "decay"):
        meta, body = read_meta(d)
        nb = dict(meta.get("neighbours", {}) or {})
        other = p.params["other"]
        od = cell_dir(hdir, other)
        ometa, obody = read_meta(od)
        onb = dict(ometa.get("neighbours", {}) or {})
        w = max(float(nb.get(other, 0.0)), float(onb.get(p.cell, 0.0)))
        if p.op == "strengthen":
            w = min(1.0, w + p.params["delta"])
        else:
            w = w * p.params["factor"]
        for m, b_, n, key, dd in ((meta, body, nb, other, d), (ometa, obody, onb, p.cell, od)):
            if p.op == "decay" and w < p.params["floor"]:
                n.pop(key, None)
            else:
                n[key] = round(w, 4)
            m["neighbours"] = n
            write_meta(dd, m, b_)
    elif p.op == "merge":
        g = read_graph(d)
        g["hidden"][p.params["hide"]] = p.params["keep"]
        write_graph(d, g)
    elif p.op == "migrate":
        g = read_graph(d)
        if p.params["unit"] not in g["moved_out"]:
            g["moved_out"].append(p.params["unit"])
        write_graph(d, g)
        td = cell_dir(hdir, p.params["to"])
        tg = read_graph(td)
        if p.params["unit"] not in tg["moved_in"]:
            tg["moved_in"].append(p.params["unit"])
        write_graph(td, tg)
    elif p.op == "divide":
        meta, _ = read_meta(d)
        cd = d / "cells" / p.params["child"]
        cd.mkdir(parents=True, exist_ok=True)
        write_meta(cd, {
            "name": p.params["name"],
            "purpose": f"Part of {meta.get('name', p.cell)} about {p.params['child']}, split off by consolidation.",
            "accepts": [p.params["child"]],
            "keywords": p.params["keywords"],
            "threshold": float(meta.get("threshold", 0.35)),
            "neighbours": {},
            "notes": [],
            "units": p.params["units"],
        }, "Created by Holon when this cluster kept being used on its own.")
        agent = d / "agent.md"
        if agent.exists():
            (cd / "agent.md").write_text(agent.read_text())
        mech = d / "mechanics.yaml"
        if mech.exists():
            (cd / "mechanics.yaml").write_text(mech.read_text())
    elif p.op == "tune":
        if p.params["scope"] == "brain":
            sp = hdir / "holon.yaml"
            settings = yaml.safe_load(sp.read_text()) or {}
            settings[p.params["key"]] = p.params["value"]
            sp.write_text(yaml.safe_dump(settings, sort_keys=False))
        else:
            meta, body = read_meta(d)
            meta[p.params["key"]] = p.params["value"]
            write_meta(d, meta, body)
    elif p.op == "refresh":
        meta, body = read_meta(d)
        meta["keywords"] = p.params["keywords"]
        write_meta(d, meta, body)
    else:
        raise ValueError(f"unknown operator {p.op}")
