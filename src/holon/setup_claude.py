"""Print what to add to Claude Desktop's config, rather than guessing where the app keeps it."""
from __future__ import annotations

import json
import sys
from pathlib import Path


def snippet(vault: Path) -> dict:
    return {"mcpServers": {"holon": {"command": sys.executable,
                                     "args": ["-m", "holon.cli", "--vault", str(vault), "mcp"]}}}


def main(vault: Path) -> None:
    print("In Claude Desktop, open Settings, then Desktop app, then Extensions, and click Edit config.")
    print("If the file is empty or only {}, replace it with the text below. If it already has")
    print('"mcpServers", add the "holon" entry inside it. Save, then restart Claude Desktop.\n')
    print(json.dumps(snippet(vault), indent=2))
