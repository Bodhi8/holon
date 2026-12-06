<p align="center">
  <img src="https://raw.githubusercontent.com/Bodhi8/holon/main/assets/holon-banner.jpg" alt="A graph whose nodes are cells joined by edges; the central cell is opened to show a graph of cells inside it" width="100%">
</p>

<h1 align="center">
  <img src="https://raw.githubusercontent.com/Bodhi8/holon/main/assets/holon-logo.png" alt="" width="72"><br>
  Holon
</h1>

<p align="center"><strong>A Multidimensional Cognitive System</strong></p>

<p align="center">
  <a href="https://github.com/Bodhi8/holon/actions/workflows/tests.yml"><img src="https://github.com/Bodhi8/holon/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/version-0.2.0-blue.svg" alt="Version 0.2.0">
  <img src="https://img.shields.io/badge/python-3.10+-green.svg" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/license-Apache%202.0-lightgrey.svg" alt="Apache 2.0 license">
  <img src="https://img.shields.io/badge/MCP-server-8a63d2.svg" alt="MCP server">
</p>

<p align="center"><em>A holon, in Arthur Koestler's term, is something that is at once a whole and a part.</em></p>

Holon turns a folder of Markdown notes (an Obsidian vault works as is) into a second brain made of cells. Each cell holds its own notes, its own graph of memory units, its own agent instructions and its own rules for reorganizing, and a cell can hold cells of its own. A question wakes only the cells it reaches. The brain then learns: it reorganizes its structure and tunes its own learning rules, and it keeps a change only when a test, sealed in a hash-chained log before the change, shows the change helped.

Holon never rewrites your notes. Everything it learns lives in a `.holon` folder next to them, the way Obsidian keeps its settings in `.obsidian`.

## Install

```bash
pip install holon-brain            # core
pip install "holon-brain[mcp]"     # with the MCP server for Claude and other AI assistants
```

The package is [`holon-brain` on PyPI](https://pypi.org/project/holon-brain/); the command and the Python module are both `holon`.

## What 0.2 covers

| Area | Capability |
|---|---|
| Cells | membrane, notes, inner graph of memory units, agent instructions, mechanics and a score log per cell; child cells to any depth; a catch-all cell for unclaimed notes |
| Waking | membrane and index seeding, spreading activation thinned by each cell's edge weight, per-cell thresholds, a wake budget |
| Answers | per-cell search, merged results with a citation for every unit, your own notes flagged as yours |
| Learning | strengthen, decay, merge, migrate, divide and refresh the structure; tune the learning rules; `learn` runs rounds until nothing improves |
| The test | your standing questions (`accept`, `miss`), a self-quiz written from the notes, and a guard that refuses any change that makes a passing question fail |
| Audit | every change sealed before it is tried, in a hash-chained log per cell; `verify` checks every chain |
| Use | command line, MCP server, any folder of Markdown or an Obsidian vault, local or in a cloud session |
| Quality | tests on Linux, Windows and macOS; a made-up example vault with known answers |

## Try it in a minute

```bash
git clone https://github.com/Bodhi8/holon && cd holon
pip install -e ".[mcp]"     # or: pip install "holon-brain[mcp]"
holon --vault examples/harbor-bakery init --plan examples/harbor-bakery/holon-plan.yaml
holon --vault examples/harbor-bakery ask how long does sourdough proof
holon --vault examples/harbor-bakery learn --dry-run
```

## How it works

1. **Cells.** A cell has a membrane (`cell.md`: name, purpose, what it accepts, its wake threshold, its neighbours), a nucleus (the notes it holds), an inner graph (`graph.json`), a sub-brain (`agent.md`), mechanics (`mechanics.yaml`) and a score log (`score.jsonl`). Cells hold child cells, to any depth. Notes no cell claims land in an `unfiled` cell until learning moves them.
2. **Waking.** A query seeds each cell from its membrane and from an index of what it holds. Activation spreads along weighted edges, thinned by each cell's total edge weight, and a cell wakes only if it reaches its own threshold. A budget caps how many wake.
3. **Answering.** Each woken cell searches its own units. Results are merged with a citation for every unit. Units from notes marked as yours (`source: user` in front matter, or a cell's `protected` list) are flagged as your own decisions.
4. **Learning.** `holon learn` runs rounds of graded change until a round keeps nothing.

## How it learns

Holon learns at two levels, and one thing never changes.

| Level | What changes | Operators |
| --- | --- | --- |
| Structure | cells, edges, merges, moves, child cells | strengthen, decay, merge, migrate, divide, refresh |
| Learning rules | wake thresholds, damping, index weight, budget, results per cell | tune |
| Fixed | the test | your standing questions, and the rule that no change may make one of them fail |

Every proposed change is sealed in a hash-chained log before it is tried, applied to a copy and scored on two sets of questions:

- **Your standing questions.** Each `holon accept` (an answer was right) and `holon miss` (an answer missed, and here is what it should have found) adds one. A change that makes any passing standing question fail is refused, whatever else it improves.
- **A self-quiz.** The brain writes probe questions from its own notes, using each note's most distinctive words, and checks it can still find them. This lets it learn before you have given it much feedback.

The score also charges a little for waking cells and for structure size, measured on a fixed yardstick the learner cannot tune, so the brain prefers the simplest structure that answers well. A change that would hide or alter one of your own notes is refused.

Because each round starts from the structure the last one left, a cell can divide and its child can divide again later: the structure grows to fit how you use it.

## Commands

```bash
holon --vault <vault> init --plan <plan.yaml>          # build .holon (without --plan: one cell per top-level folder)
holon --vault <vault> ask <question>                   # wake cells and answer, with citations
holon --vault <vault> accept 1 2                       # results 1 and 2 were right: keep as a standing question
holon --vault <vault> miss <words from the right note> # the last answer missed: teach it what to find
holon --vault <vault> learn [--dry-run] [--commit]     # learn until nothing improves
holon --vault <vault> grade                            # standing and self-quiz recall
holon --vault <vault> verify                           # check every score log's hash chain
holon --vault <vault> wake <question>                  # show activations without searching
holon --vault <vault> status                           # list cells
```

Nothing runs unless you call it.

## Use it from Claude

**Claude Desktop or Claude Code:** run `holon --vault <vault> setup-claude` and add the entry it prints to the config (Claude Desktop: Settings, Desktop app, Extensions, Edit config). On Windows, `scripts\install-windows.bat <vault>` installs Holon and prints the entry for you.

Tools: `holon_ask`, `holon_accept`, `holon_miss`, `holon_learn`, `holon_consolidate`, `holon_status`. The model in the chat acts as each woken cell's sub-brain, following that cell's `agent.md`.

**Cloud sessions:** keep the vault in a private Git repository. Any session with a shell can clone it, install Holon and run the same commands, so nothing needs to run on your own computer.

## Open and Pro

This repository is the open engine, licensed Apache-2.0. Holon Pro (the simulator, hosted sync, team brains) is separate.

## See it learn

A [live demo on vector1.ai](https://vector1.ai/demos/holon/) replays 90 days of a made-up bicycle maker's notes through two copies of the same brain, one that learns every seven days and one that never does.

## Contributing and citing

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). To report a security problem, see [SECURITY.md](SECURITY.md). If you use Holon in research, cite it with [CITATION.cff](CITATION.cff).

## Tests

```bash
pip install -e ".[mcp,dev]" && pytest
```

The tests and `examples/harbor-bakery` use a small made-up vault with known answers.
