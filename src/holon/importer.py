"""Build the .holon folder for an existing Markdown vault (Obsidian or any folder of notes).

Without a plan, each top-level folder becomes a cell and loose notes at the root share one.
With a plan (a YAML file), you name the cells:

    cells:
      - id: standing-rules
        name: Standing rules
        purpose: Rules that apply to every task
        accepts: [rule, privacy, commits]
        notes: ["Standing Rules.md"]
        protected: ["Standing Rules.md"]    # user-stated: never hidden or altered
        threshold: 0.25
      - each: "Projects/*.md"               # one cell per matching note
        threshold: 0.35
    standing:
      bold_leads: ["Standing Rules.md", "Decisions/*.md"]   # each bold lead becomes a question
      first_unit_of: ["Projects/*.md"]                       # "What is <title>?" -> its first unit
"""
from __future__ import annotations

import fnmatch
import json
import re
from collections import Counter
from pathlib import Path

import yaml

from .brain import DEFAULT_MECHANICS, DEFAULT_SETTINGS, Brain
from .operators import write_meta
from .text import BM25, top_terms, tokenize
from .units import chunk_note

AGENT_TEMPLATE = """# Sub-brain: {name}

{purpose}

When this cell wakes:
- Answer only from this cell's notes and the units returned for it. Cite each claim with its link.
- Say plainly when the notes do not cover the question, rather than guessing.
- Treat notes marked as user-stated as Brian's decisions. Never restate an inferred note as one of them.

Tasks this cell can run when asked:
- Summarize the current state and open items.
- List the decisions and rules that apply to the question.
"""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48] or "cell"


def _match(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, p) for p in patterns)


def default_plan(vault: Path) -> dict:
    tmp = Brain(vault, vault / ".holon-empty-probe")
    folders = Counter(p.split("/")[0] if "/" in p else "" for p in tmp.note_paths())
    cells = []
    for folder in sorted(folders):
        if folder:
            cells.append({"id": _slug(folder), "name": folder, "notes": [f"{folder}/**"]})
        else:
            cells.append({"id": "root-notes", "name": "Root notes", "notes": ["*.md"]})
    return {"cells": cells, "standing": {}}


def build(vault: str | Path, plan: dict | None = None, force: bool = False) -> Path:
    vault = Path(vault).resolve()
    hdir = vault / ".holon"
    if hdir.exists() and any(hdir.iterdir()) and not force:
        raise FileExistsError(f"{hdir} already exists; pass force to rebuild it")
    plan = plan or default_plan(vault)
    hdir.mkdir(exist_ok=True)
    settings = {k: v for k, v in DEFAULT_SETTINGS.items()}
    settings.update(plan.get("settings", {}) or {})
    (hdir / "holon.yaml").write_text(yaml.safe_dump(settings, sort_keys=False))

    probe = Brain(vault, hdir)  # no cells yet: used for note paths
    paths = probe.note_paths()
    protected = [g for spec in plan["cells"] for g in spec.get("protected", [])]
    units = {}
    for rel in paths:
        default = "user" if _match(rel, protected) else "inferred"
        for u in chunk_note(rel, (vault / rel).read_text(errors="replace"), default):
            units.setdefault(u.id, u)
    idf = BM25({uid: u.tokens for uid, u in units.items()}).idf

    specs = []
    for spec in plan["cells"]:
        if "each" in spec:
            for rel in paths:
                if _match(rel, [spec["each"]]):
                    s = {k: v for k, v in spec.items() if k != "each"}
                    s.update({"id": _slug(Path(rel).stem), "name": Path(rel).stem, "notes": [rel]})
                    specs.append(s)
        else:
            specs.append(spec)

    owner: dict[str, str] = {}
    for s in specs:
        for rel in paths:
            if _match(rel, s["notes"]):
                owner.setdefault(rel, s["id"])

    # edges from wikilinks between notes held by different cells
    by_title = {Path(p).stem.lower(): p for p in paths}
    links: Counter = Counter()
    for u in units.values():
        src = owner.get(u.path)
        for target in u.links:
            dst = owner.get(by_title.get(target.lower(), ""))
            if src and dst and src != dst:
                links[tuple(sorted((src, dst)))] += 1

    for s in specs:
        d = hdir / "cells" / s["id"]
        d.mkdir(parents=True, exist_ok=True)
        mine = [u for u in units.values() if owner.get(u.path) == s["id"]]
        keywords = top_terms([u.tokens for u in mine], idf, 15)
        purpose = s.get("purpose") or _purpose(mine, s["name"])
        neighbours = {}
        for (a, b), n in links.items():
            if s["id"] in (a, b):
                neighbours[b if a == s["id"] else a] = round(min(1.0, 0.2 + 0.1 * n), 2)
        write_meta(d, {
            "name": s["name"],
            "purpose": purpose,
            "accepts": s.get("accepts", []),
            "keywords": keywords,
            "threshold": float(s.get("threshold", 0.35)),
            "neighbours": dict(sorted(neighbours.items())),
            "notes": s["notes"],
            "protected": s.get("protected", []),
        }, s.get("description", ""))
        (d / "agent.md").write_text(AGENT_TEMPLATE.format(name=s["name"], purpose=purpose))
        (d / "mechanics.yaml").write_text(yaml.safe_dump(DEFAULT_MECHANICS, sort_keys=False))
        (d / "graph.json").write_text(json.dumps({"hidden": {}, "moved_in": [], "moved_out": [], "edges": {}},
                                                 indent=1) + "\n")

    ensure_catch_all(hdir)
    questions = seed_standing(units.values(), plan.get("standing", {}) or {})
    (hdir / "standing.yaml").write_text(yaml.safe_dump(questions, sort_keys=False, allow_unicode=True, width=1000))
    (hdir / ".gitignore").write_text("last.json\n")
    return hdir


def ensure_catch_all(hdir: Path) -> None:
    """Make sure an 'unfiled' cell exists to hold notes no other cell claims."""
    cells = hdir / "cells"
    for d in cells.iterdir() if cells.exists() else []:
        if (d / "cell.md").exists() and "catch_all: true" in (d / "cell.md").read_text():
            return
    d = cells / "unfiled"
    d.mkdir(parents=True, exist_ok=True)
    write_meta(d, {"name": "Unfiled", "purpose": "Notes no other cell holds yet. Learning moves them on.",
                   "accepts": ["new", "unfiled"], "keywords": [], "threshold": 0.35, "neighbours": {},
                   "notes": [], "protected": [], "catch_all": True}, "")
    (d / "agent.md").write_text(AGENT_TEMPLATE.format(name="Unfiled", purpose="Notes no other cell holds yet."))
    (d / "mechanics.yaml").write_text(yaml.safe_dump(DEFAULT_MECHANICS, sort_keys=False))
    (d / "graph.json").write_text(json.dumps({"hidden": {}, "moved_in": [], "moved_out": [], "edges": {}},
                                             indent=1) + "\n")


def _purpose(units, name: str) -> str:
    for u in units:
        first = u.text.strip().splitlines()[0].lstrip("-*0123456789. ").strip()
        if len(first) > 30 and not first.startswith("|"):
            return re.sub(r"\[\[([^\]|]+)(\|[^\]]*)?\]\]", r"\1", first)[:220]
    return f"Notes about {name}."


_BOLD = re.compile(r"\*\*(.+?)\*\*")


def seed_standing(units, rules: dict) -> list[dict]:
    """Starter questions so changes can be graded from day one. Replace or add with `holon accept`."""
    out, seen = [], set()
    units = list(units)
    for u in units:
        if _match(u.path, rules.get("bold_leads", [])):
            m = _BOLD.search(u.text)
            if m:
                q = re.sub(r"^(?:[A-Z][a-z]{2} \d{1,2}(?: to \d{1,2})?\.\s*)", "", m.group(1)).strip(" .,:")
                if len(tokenize(q)) >= 2 and q not in seen:
                    seen.add(q)
                    out.append({"q": q, "expect": [u.id], "hint": u.text[:200], "origin": "seed"})
    firsts = {}
    for u in units:
        if _match(u.path, rules.get("first_unit_of", [])) and u.path not in firsts:
            firsts[u.path] = u
    for path, u in sorted(firsts.items()):
        q = f"What is the current state of {u.title}?"
        out.append({"q": q, "expect": [u.id], "hint": u.text[:200], "origin": "seed"})
    return out
