"""Load a brain: a vault of Markdown notes plus a .holon folder that holds the cells.

Layout (the vault's notes are never rewritten by Holon):

    vault/
      ...your notes...
      .holon/
        holon.yaml            brain settings
        standing.yaml         standing questions used to grade changes
        usage.jsonl           one line per query
        cells/<id>/
          cell.md             membrane: name, purpose, accepts, threshold, neighbours, notes globs
          agent.md            sub-brain: what this cell's agent does when woken
          mechanics.yaml      this cell's own reorganization settings
          graph.json          inner graph: hidden (merged) units, moved units, unit edges
          score.jsonl         hash-chained sealed predictions and grades
          cells/<child>/...   child cells, same layout, any depth
"""
from __future__ import annotations

import copy
import fnmatch
import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .text import BM25, tokenize
from .units import Unit, chunk_note, split_front_matter

LEDGER = "score.jsonl"
SKIP_IN_STATE = {LEDGER, "usage.jsonl", "last.json", "state.json"}

DEFAULT_SETTINGS = {
    "damping": 0.3,  # share of a neighbour's activation that flows along an edge
    "steps": 2,  # spreading steps
    "budget": 4,  # most top-level cells that may wake for one query
    "child_budget": 2,  # most child cells that may wake inside one woken cell
    "per_cell": 4,  # results each woken cell returns
    "k": 8,  # results in the merged answer
    "index_weight": 0.7,
    "grading": {"k": 8, "cost_weight": 0.05, "structure_weight": 0.002, "probe_weight": 0.5, "cost_norm": 4},  # share of a cell's seed that comes from its unit index rather than its membrane words
    "ignore": [".holon/**", ".obsidian/**", ".git/**", "Templates/**", ".trash/**"],
}

DEFAULT_MECHANICS = {
    "strengthen": 0.1,  # added to an edge used together
    "decay": 0.1,  # share an unused edge loses per consolidation
    "floor": 0.05,  # edges below this are dropped
    "min_queries": 5,  # queries needed in the window before decay or divide
    "merge_jaccard": 0.85,  # near-duplicate threshold for inferred units
    "migrate_ratio": 1.6,  # another cell must fit a unit this many times better
    "divide_min_units": 5,  # smallest cluster that may become a child cell
    "grading": {"k": 8, "cost_weight": 0.05, "margin": 0.0},
}


def _globs_match(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, p) for p in patterns)


@dataclass
class Cell:
    id: str
    dir: Path
    name: str
    purpose: str
    accepts: list[str]
    keywords: list[str]
    threshold: float
    neighbours: dict[str, float]
    notes: list[str]
    protected: list[str]
    claim: list[str]  # explicit unit ids (used by divided child cells)
    catch_all: bool  # holds notes no other cell claims, so nothing is unreachable
    description: str
    mechanics: dict
    graph: dict
    parent: str | None = None
    children: list[str] = field(default_factory=list)
    units: list[str] = field(default_factory=list)  # resolved membership, set by Brain

    def membrane_text(self) -> str:
        return " ".join([self.name, self.purpose, " ".join(self.accepts), " ".join(self.keywords)])

    def membrane_tokens(self) -> list[str]:
        # name and accepts count double: they are the cell's declared scope
        return tokenize(self.membrane_text()) + tokenize(self.name + " " + " ".join(self.accepts))

    @property
    def agent(self) -> str:
        p = self.dir / "agent.md"
        return p.read_text() if p.exists() else ""


def load_cell(d: Path, cid: str, parent: str | None) -> Cell:
    meta, body, _ = split_front_matter((d / "cell.md").read_text())
    mech = copy.deepcopy(DEFAULT_MECHANICS)
    mp = d / "mechanics.yaml"
    if mp.exists():
        loaded = yaml.safe_load(mp.read_text()) or {}
        grading = {**mech["grading"], **(loaded.pop("grading", {}) or {})}
        mech.update(loaded)
        mech["grading"] = grading
    gp = d / "graph.json"
    graph = json.loads(gp.read_text()) if gp.exists() else {}
    for key, empty in (("hidden", {}), ("moved_in", []), ("moved_out", []), ("edges", {})):
        graph.setdefault(key, copy.deepcopy(empty))
    return Cell(
        id=cid,
        dir=d,
        name=str(meta.get("name", d.name)),
        purpose=str(meta.get("purpose", "")),
        accepts=list(meta.get("accepts", []) or []),
        keywords=list(meta.get("keywords", []) or []),
        threshold=float(meta.get("threshold", 0.35)),
        neighbours={str(k): float(v) for k, v in (meta.get("neighbours", {}) or {}).items()},
        notes=list(meta.get("notes", []) or []),
        protected=list(meta.get("protected", []) or []),
        claim=list(meta.get("units", []) or []),
        catch_all=bool(meta.get("catch_all", False)),
        description=body.strip(),
        mechanics=mech,
        graph=graph,
        parent=parent,
    )


class Brain:
    def __init__(self, vault: str | Path, holon_dir: str | Path | None = None):
        self.vault = Path(vault).resolve()
        self.hdir = Path(holon_dir).resolve() if holon_dir else self.vault / ".holon"
        sp = self.hdir / "holon.yaml"
        loaded = (yaml.safe_load(sp.read_text()) or {}) if sp.exists() else {}
        self.settings = {**DEFAULT_SETTINGS, **loaded}
        self.cells: dict[str, Cell] = {}
        self.top: list[str] = []
        root = self.hdir / "cells"
        if root.exists():
            for d in sorted(p for p in root.iterdir() if (p / "cell.md").exists()):
                self.top.append(self._load_tree(d, d.name, None))
        self.units: dict[str, Unit] = {}
        self._load_units()
        self._assign()
        self.index = BM25({uid: u.tokens for uid, u in self.units.items()})

    # ---------------------------------------------------------------- loading
    def _load_tree(self, d: Path, cid: str, parent: str | None) -> str:
        cell = load_cell(d, cid, parent)
        self.cells[cid] = cell
        sub = d / "cells"
        if sub.exists():
            for c in sorted(p for p in sub.iterdir() if (p / "cell.md").exists()):
                cell.children.append(self._load_tree(c, f"{cid}/{c.name}", cid))
        return cid

    def note_paths(self) -> list[str]:
        out = []
        for p in sorted(self.vault.rglob("*.md")):
            rel = p.relative_to(self.vault).as_posix()
            if not _globs_match(rel, self.settings["ignore"]):
                out.append(rel)
        return out

    def _load_units(self) -> None:
        protected = [g for c in self.cells.values() for g in c.protected]
        for rel in self.note_paths():
            default = "user" if _globs_match(rel, protected) else "inferred"
            for u in chunk_note(rel, (self.vault / rel).read_text(errors="replace"), default):
                self.units.setdefault(u.id, u)

    def _assign(self) -> None:
        """Work out which units each cell holds. A child's claim removes those units from its parent."""
        by_path: dict[str, list[str]] = {}
        for uid, u in self.units.items():
            by_path.setdefault(u.path, []).append(uid)

        def own(cell: Cell) -> set[str]:
            got = {uid for path, ids in by_path.items() if _globs_match(path, cell.notes) for uid in ids}
            got |= {uid for uid in cell.claim if uid in self.units}
            got |= {uid for uid in cell.graph["moved_in"] if uid in self.units}
            got -= set(cell.graph["moved_out"])
            got -= set(cell.graph["hidden"])
            return got

        def walk(cid: str) -> set[str]:
            cell = self.cells[cid]
            mine = own(cell)
            below: set[str] = set()
            for ch in cell.children:
                below |= walk(ch)
            cell.units = sorted(mine - below)
            return mine | below

        for cid in self.top:
            walk(cid)
        # notes no cell claims go to the catch-all cell, where migrate can move them on
        catch = [c for c in self.cells.values() if c.catch_all]
        if catch:
            held = {u for c in self.cells.values() for u in c.units}
            hidden = {u for c in self.cells.values() for u in c.graph["hidden"]}
            moved = {u for c in self.cells.values() for u in c.graph["moved_out"]}
            orphans = set(self.units) - held - hidden - moved
            catch[0].units = sorted(set(catch[0].units) | orphans)

    # ---------------------------------------------------------------- helpers
    def siblings(self, parent: str | None) -> list[str]:
        return list(self.top) if parent is None else list(self.cells[parent].children)

    def edge(self, a: str, b: str) -> float:
        """Edges are stored on either end; the stronger record wins."""
        return max(self.cells[a].neighbours.get(b, 0.0), self.cells[b].neighbours.get(a, 0.0))

    def owner(self, uid: str) -> str | None:
        for cid, c in self.cells.items():
            if uid in c.units:
                return cid
        return None

    def is_protected(self, uid: str) -> bool:
        u = self.units.get(uid)
        return bool(u and u.source == "user")

    def resolve(self, uid: str, hint: str = "") -> str | None:
        """Find a unit by id. If its note was edited since, take the closest unit in the same note."""
        if uid in self.units:
            return uid
        if not hint:
            return None
        from .text import jaccard

        path, want = uid.split("#")[0], tokenize(hint)
        best = max(
            ((jaccard(want, u.tokens), u.id) for u in self.units.values() if u.path == path),
            default=(0.0, None),
        )
        return best[1] if best[0] >= 0.5 else None

    def state_hash(self) -> str:
        from .ledger import tree_hash

        return tree_hash(self.hdir, SKIP_IN_STATE)

    def alias(self, uid: str) -> str:
        """Follow merges: a hidden unit is answered by the unit it was merged into."""
        seen = set()
        while uid not in seen:
            seen.add(uid)
            nxt = next((c.graph["hidden"][uid] for c in self.cells.values() if uid in c.graph["hidden"]), None)
            if not nxt:
                return uid
            uid = nxt
        return uid

    def standing(self) -> list[dict]:
        p = self.hdir / "standing.yaml"
        return (yaml.safe_load(p.read_text()) or []) if p.exists() else []
