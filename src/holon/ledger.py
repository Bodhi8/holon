"""Hash-chained, append-only score log. Any edit to a past record breaks the chain."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

GENESIS = "0" * 64


def _digest(record: dict) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def append(path: Path, record: dict) -> dict:
    records = read(path)
    rec = dict(record)
    rec["seq"] = len(records)
    rec["ts"] = rec.get("ts") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    rec["prev"] = records[-1]["hash"] if records else GENESIS
    rec["hash"] = _digest(rec)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec


def verify(path: Path) -> tuple[bool, str]:
    prev = GENESIS
    for i, rec in enumerate(read(path)):
        if rec.get("seq") != i:
            return False, f"record {i}: sequence number is {rec.get('seq')}"
        if rec.get("prev") != prev:
            return False, f"record {i}: does not point at the record before it"
        if _digest(rec) != rec.get("hash"):
            return False, f"record {i}: contents changed after it was written"
        prev = rec["hash"]
    return True, "ok"


def tree_hash(root: Path, skip: set[str]) -> str:
    """One hash for every file under root, except names in skip."""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name not in skip:
            h.update(str(p.relative_to(root)).encode())
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()
