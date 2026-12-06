# Holon

**A Multidimensional Cognitive System.**

Holon turns a folder of Markdown notes (an Obsidian vault works as is) into a second brain made of cells. Each cell holds its own notes, its own graph of memory units, its own agent instructions and its own rules for reorganizing. A question wakes only the cells it reaches. The brain changes its own structure only when a test, sealed in a hash-chained log before the change, shows the change made it better.

Holon never rewrites your notes. Everything it learns lives in a `.holon` folder next to them, the way Obsidian keeps its settings in `.obsidian`.

## How it works

1. **Cells.** A cell has a membrane (`cell.md`: name, purpose, what it accepts, its wake threshold, its neighbours), a nucleus (the notes it holds), an inner graph (`graph.json`), a sub-brain (`agent.md`), mechanics (`mechanics.yaml`) and a score log (`score.jsonl`). Cells can hold child cells, to any depth.
2. **Waking.** A query seeds each cell from its membrane and from an index of what it holds. Activation spreads along weighted edges, thinned by each cell's number of links, and a cell wakes only if it reaches its own threshold. A budget caps how many wake.
3. **Answering.** Each woken cell searches its own units. The results are merged with a citation for every unit, and units from notes marked as yours (`source: user`, or a cell's `protected` list) are flagged as your own decisions.
4. **Graded consolidation.** When you ask for it, Holon proposes changes (strengthen, decay, merge, migrate, divide, refresh). For each one it seals the current state and score, tries the change on a copy, scores the copy on the standing questions, and keeps it only if the score rises. A change that would hide or alter one of your own notes is refused whatever its score.

Nothing runs unless you call it.

## Install

```bash
git clone https://github.com/Bodhi8/holon && cd holon
pip install -e ".[mcp]"
```

## Windows, in one step

Clone this repo and the vault into `Documents\GitHub` (GitHub Desktop does this by default), then double-click `scripts\install-windows.bat`. It installs Holon for your user and adds it to Claude Desktop's MCP servers, backing up the old config first.

## Use

```bash
holon --vault ~/second-brain init --plan ~/second-brain/holon-plan.yaml   # build .holon
holon --vault ~/second-brain ask what did we decide about boost targeting
holon --vault ~/second-brain accept 1 2        # results 1 and 2 were right: keep as a standing question
holon --vault ~/second-brain consolidate --dry-run
holon --vault ~/second-brain consolidate --commit
holon --vault ~/second-brain grade             # recall on the standing questions
holon --vault ~/second-brain verify            # check every score log's hash chain
holon --vault ~/second-brain wake boost targeting   # show activations without searching
```

Without `--plan`, `init` makes one cell per top-level folder. See `holon/importer.py` for the plan format.

## Use it from Claude

Add this to Claude Desktop's MCP settings (or `claude mcp add` in Claude Code):

```json
{
  "mcpServers": {
    "holon": { "command": "holon", "args": ["--vault", "/Users/you/second-brain", "mcp"] }
  }
}
```

Tools: `holon_ask`, `holon_accept`, `holon_status`, `holon_consolidate` (dry run unless told otherwise). The model in the chat acts as each woken cell's sub-brain, following that cell's `agent.md`.

## Open and Pro

This repository is the open engine, licensed Apache-2.0. Holon Pro (simulator, hosted sync, team brains) will live in a separate private repository.

## Tests

```bash
pytest
```

The tests run on a small made-up vault (Harbor Bakery) with known answers.
