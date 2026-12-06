"""Add Holon to Claude Desktop's MCP servers, keeping a backup of the old config.

Usage: python setup_claude_desktop.py <vault folder>
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path


def config_paths() -> list[Path]:
    found = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        found.append(Path(appdata) / "Claude" / "claude_desktop_config.json")
    local = os.environ.get("LOCALAPPDATA")
    if local:  # the Microsoft Store build keeps its config inside its package folder
        for pkg in (Path(local) / "Packages").glob("Claude_*"):
            found.append(pkg / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json")
    if sys.platform == "darwin":
        found.append(Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json")
    return [p for p in found if p.parent.exists()]


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    vault = Path(sys.argv[1]).expanduser().resolve()
    if not (vault / ".holon").exists():
        print(f"No .holon folder in {vault}. Clone the vault there, or build one with: holon --vault <folder> init")
        return 1

    from holon import Brain

    b = Brain(vault)
    print(f"Holon works: {len(b.cells)} cells, {len(b.units)} units in {vault}")

    entry = {"command": sys.executable, "args": ["-m", "holon.cli", "--vault", str(vault), "mcp"]}
    paths = config_paths()
    if not paths:
        print("Claude Desktop's config folder was not found. Is Claude Desktop installed for this user?")
        return 1
    for p in paths:
        cfg = json.loads(p.read_text(encoding="utf-8")) if p.exists() and p.read_text(encoding="utf-8").strip() else {}
        if p.exists():
            backup = p.with_name(f"claude_desktop_config.{time.strftime('%Y%m%d-%H%M%S')}.bak.json")
            shutil.copy2(p, backup)
            print(f"Backed up {p.name} to {backup.name}")
        cfg.setdefault("mcpServers", {})["holon"] = entry
        p.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
        print(f"Added Holon to {p}")
    print("Quit Claude Desktop fully (right-click its icon in the system tray, Quit), then open it again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
