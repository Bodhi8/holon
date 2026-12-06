# Changelog

## 0.2.0 (2026-12-06)

- `holon learn`: rounds of graded change until a round keeps nothing.
- Self-quiz: probe questions written from the brain's own notes, so it can learn before much feedback.
- Guard: a change that makes any passing standing question fail is refused.
- `tune` operator: the learning rules (thresholds, damping, index weight, budget, results per cell) change only through the same graded test.
- `holon miss`: teach the brain what an answer should have found.
- `unfiled` catch-all cell for notes no other cell claims.
- Cost is measured on a fixed yardstick the learner cannot tune.
- `holon setup-claude` prints the Claude Desktop config entry instead of guessing where the app keeps its config.
- Example vault in `examples/harbor-bakery`; tests on Linux, Windows and macOS.

## 0.1.0 (2026-12-06)

- Cells with membranes, notes, inner graphs, agents, mechanics and hash-chained score logs.
- Query-gated waking with spreading activation.
- Graded consolidation: strengthen, decay, merge, migrate, divide, refresh.
- Command line and MCP server.
