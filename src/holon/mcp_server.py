"""MCP server: lets any MCP client (Claude Desktop, Claude Code) use a Holon brain on demand.

The calling model acts as each woken cell's sub-brain: holon_ask returns the woken cells,
their agent instructions and their cited units, and the model answers from those.
Nothing runs between calls.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from .ask import ask
from .brain import Brain
from .grade import consolidate, learn

INSTRUCTIONS = (
    "Holon is the user's second brain, organized as cells. Call holon_ask when the user asks about "
    "their own work, projects, rules or decisions. Answer only from the returned units, following each "
    "woken cell's agent instructions, and cite with the given links. Units with source 'user' are the "
    "user's own decisions; never present an inferred unit as one. Only call holon_consolidate when the "
    "user asks for it."
)


def _server_class():
    try:
        from mcp.server.mcpserver import MCPServer  # mcp 2.x

        return MCPServer
    except ImportError:
        from mcp.server.fastmcp import FastMCP  # mcp 1.x

        return FastMCP


def build_server(vault: Path):
    vault = Path(vault).resolve()
    server = _server_class()("holon", instructions=INSTRUCTIONS)

    @server.tool()
    def holon_ask(query: str, k: int = 8) -> str:
        """Wake the cells this query reaches and return their cited units and agent instructions."""
        return json.dumps(ask(Brain(vault), query, k=k), indent=1)

    @server.tool()
    def holon_accept(query: str, unit_ids: list[str]) -> str:
        """Record that these units correctly answer the query. It becomes a standing question used to grade changes."""
        b = Brain(vault)
        units = [b.units[u] for u in unit_ids if u in b.units]
        if not units:
            return "none of those unit ids exist"
        qs = b.standing()
        qs.append({"q": query, "expect": [u.id for u in units],
                   "hint": " ".join(u.text for u in units)[:200], "origin": "user"})
        (b.hdir / "standing.yaml").write_text(yaml.safe_dump(qs, sort_keys=False, allow_unicode=True, width=1000))
        return f"added: {query!r} -> {len(units)} unit(s)"

    @server.tool()
    def holon_miss(query: str, should_find: str) -> str:
        """The answer to query missed. should_find is a few words from the note it should have found.
        The best match becomes the expected answer of a new standing question."""
        from .text import tokenize

        b = Brain(vault)
        ranked = b.index.rank(tokenize(should_find), k=1)
        if not ranked:
            return "nothing in the vault matches those words"
        uid = ranked[0][1]
        qs = b.standing()
        qs.append({"q": query, "expect": [uid], "hint": b.units[uid].text[:200], "origin": "user-miss"})
        (b.hdir / "standing.yaml").write_text(yaml.safe_dump(qs, sort_keys=False, allow_unicode=True, width=1000))
        return f"added: {query!r} should find {b.units[uid].cite()}"

    @server.tool()
    def holon_learn(dry_run: bool = True) -> str:
        """Run learning rounds until nothing improves. Only when the user asks. dry_run=True writes nothing."""
        lines: list[str] = []
        rep = learn(vault, dry_run=dry_run, log=lines.append)
        return "\n".join(lines[-40:] + [json.dumps({k: rep[k] for k in ("rounds", "kept", "start", "end")}, indent=1)])

    @server.tool()
    def holon_status() -> str:
        """List the brain's cells, their size and links."""
        b = Brain(vault)
        rows = [{"cell": cid, "name": c.name, "units": len(c.units), "children": c.children,
                 "neighbours": c.neighbours, "threshold": c.threshold} for cid, c in b.cells.items()]
        return json.dumps({"cells": rows, "units": len(b.units), "standing_questions": len(b.standing())}, indent=1)

    @server.tool()
    def holon_consolidate(dry_run: bool = True) -> str:
        """Propose structural changes, test each against the standing questions, keep only improvements.
        Runs only when the user asks. dry_run=True reports without writing."""
        lines: list[str] = []
        rep = consolidate(vault, dry_run=dry_run, log=lines.append)
        return "\n".join(lines + [json.dumps({k: rep.get(k) for k in ("baseline", "final")}, indent=1)])

    return server


def serve(vault: Path) -> None:
    build_server(vault).run()
