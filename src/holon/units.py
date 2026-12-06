"""Split Markdown notes into memory units: one per bullet, or per paragraph under a heading."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .text import tokenize

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
_URL = re.compile(r"https?://\S+|\(\s*\)")
_WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")


@dataclass
class Unit:
    id: str
    path: str  # relative to the vault root, forward slashes
    heading: str
    text: str
    line: int
    source: str  # "user" or "inferred"
    tokens: list[str] = field(default_factory=list, repr=False)
    links: list[str] = field(default_factory=list, repr=False)

    @property
    def title(self) -> str:
        return Path(self.path).stem

    def cite(self) -> str:
        anchor = f"#{self.heading}" if self.heading and self.heading != self.title else ""
        return f"[[{self.title}{anchor}]]"


def split_front_matter(raw: str) -> tuple[dict, str, int]:
    """Return (front matter, body, number of lines the front matter used)."""
    if raw.startswith("---\n"):
        end = raw.find("\n---", 4)
        if end != -1:
            meta = yaml.safe_load(raw[4:end]) or {}
            body_start = raw.find("\n", end + 4)
            body_start = len(raw) if body_start == -1 else body_start + 1
            return (meta if isinstance(meta, dict) else {}), raw[body_start:], raw[:body_start].count("\n")
    return {}, raw, 0


def unit_id(path: str, text: str) -> str:
    digest = hashlib.sha1(" ".join(text.split()).encode()).hexdigest()[:10]
    return f"{path}#{digest}"


def chunk_note(path: str, raw: str, default_source: str = "inferred") -> list[Unit]:
    meta, body, offset = split_front_matter(raw)
    source = str(meta.get("source", default_source))
    title = Path(path).stem
    units: list[Unit] = []
    heading = ""
    buf: list[str] = []
    start = 0

    def flush():
        nonlocal buf
        text = "\n".join(buf).strip()
        if text:
            u = Unit(unit_id(path, heading + "\n" + text), path, heading, text, start, source)
            u.tokens = tokenize(f"{title} {heading} {_URL.sub(' ', text)}")
            u.links = [m.strip() for m in _WIKILINK.findall(text)]
            units.append(u)
        buf = []

    for i, line in enumerate(body.split("\n"), start=offset + 1):
        h = _HEADING.match(line)
        if h:
            flush()
            heading = h.group(2).strip()
            continue
        if not line.strip():
            flush()
            continue
        if _BULLET.match(line):
            flush()
        if not buf:
            start = i
        buf.append(line)
    flush()
    return units
