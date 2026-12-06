# Contributing to Holon

Thank you for helping. A few things keep Holon trustworthy:

- **Holon never rewrites a user's notes.** Every change lives under `.holon`.
- **Every structural or learning change goes through the graded test** in `holon/grade.py`: sealed first, tried on a copy, kept only if no standing question breaks and the score rises. New operators belong in `holon/operators.py` and must follow the same path.
- **The test stays out of the learner's reach.** Do not let an operator change the standing questions, the probe set or the yardstick the score is measured on.

## Development

```bash
pip install -e ".[mcp,dev]"
pytest
```

Add a test for every change, using the made-up vault in `tests/conftest.py`. Keep the core free of dependencies beyond PyYAML.

## Pull requests

Describe what changed and why, and include the test that shows it. By contributing you agree your work is licensed under Apache-2.0.
