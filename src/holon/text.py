"""Tokenizing and BM25 ranking. No external dependencies."""
from __future__ import annotations

import math
import re
from collections import Counter

STOP = set(
    """a an and are as at be been but by can could did do does for from had has have how i if in into is it its
    of on or our so that the their them then there these they this to too was we were what when where which who
    why will with would you your not no about after before over under than also just only more most very any all
    each other such own same s t""".split()
)
_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens with stopwords removed and a light plural strip."""
    out = []
    for t in _TOKEN.findall(text.lower()):
        if t in STOP or len(t) < 2:
            continue
        if len(t) > 4 and t.endswith("ies"):
            t = t[:-3] + "y"
        elif len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
            t = t[:-1]
        if len(t) > 5 and t.endswith("ing"):
            t = t[:-3]
        elif len(t) > 4 and t.endswith("ed") and not t.endswith("eed"):
            t = t[:-2]
        elif len(t) > 5 and t.endswith("ery"):
            t = t[:-1]
        out.append(t)
    return out


class BM25:
    """Okapi BM25 over a fixed set of documents, each a list of tokens."""

    def __init__(self, docs: dict[str, list[str]], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = {d: Counter(toks) for d, toks in docs.items()}
        self.length = {d: len(toks) for d, toks in docs.items()}
        n = len(docs) or 1
        self.avg = (sum(self.length.values()) / n) or 1.0
        df: Counter = Counter()
        for counts in self.tf.values():
            df.update(counts.keys())
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def score(self, query: list[str], doc: str) -> float:
        tf = self.tf.get(doc)
        if not tf:
            return 0.0
        norm = 1 - self.b + self.b * self.length[doc] / self.avg
        s = 0.0
        for t in set(query):
            f = tf.get(t, 0)
            if f:
                s += self.idf.get(t, 0.0) * f * (self.k1 + 1) / (f + self.k1 * norm)
        return s

    def rank(self, query: list[str], docs=None, k: int | None = None) -> list[tuple[float, str]]:
        pool = self.tf.keys() if docs is None else docs
        scored = [(self.score(query, d), d) for d in pool]
        scored = [x for x in scored if x[0] > 0]
        scored.sort(key=lambda x: (-x[0], x[1]))
        return scored[:k] if k else scored


def jaccard(a, b) -> float:
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if (a or b) else 0.0


def top_terms(token_lists: list[list[str]], idf: dict[str, float], n: int = 15) -> list[str]:
    """Terms that best characterize a group of documents (summed tf times idf)."""
    weight: Counter = Counter()
    for toks in token_lists:
        for t, f in Counter(toks).items():
            weight[t] += f * idf.get(t, 0.0)
    return [t for t, _ in sorted(weight.items(), key=lambda x: (-x[1], x[0]))[:n]]
