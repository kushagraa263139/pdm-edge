"""
Maintenance knowledge retrieval (offline, CPU-only)
===================================================
Curated Markdown documents in knowledge/ are split into sections ("## " headings)
and ranked with Okapi BM25. No vector database, no network, no extra dependencies.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

KB_DIR = Path(__file__).resolve().parent.parent / "knowledge"
_TOKEN = re.compile(r"[a-z0-9]+(?:[-_][a-z0-9]+)*")
_STOP = set("a an and are as at be by for from has in is it its of on or that the this to with was were will "
            "can may not no into than then there these those also only such include including alternative cause "
            "causes consider please possible possibly should add check".split())


_SUFFIXES = ("ations", "ation", "ants", "ant", "ings", "ing", "ies", "ed", "es", "s")


def _stem(t: str) -> str:
    """Light suffix stemming so e.g. lubrication / lubricant / lubricated share a stem."""
    for suf in _SUFFIXES:
        if len(t) > len(suf) + 3 and t.endswith(suf):
            return t[: -len(suf)]
    return t


def tokenize(text: str) -> List[str]:
    out: List[str] = []
    for t in _TOKEN.findall(text.lower()):
        parts = [t] + (re.split(r"[-_]", t) if ("-" in t or "_" in t) else [])
        out.extend(_stem(p) for p in parts if p and p not in _STOP)
    return out


@dataclass
class Chunk:
    doc_id: str
    title: str
    heading: str
    text: str
    meta: Dict[str, str]


def _parse(path: Path) -> List[Chunk]:
    raw = path.read_text(encoding="utf-8")
    meta: Dict[str, str] = {}
    if raw.startswith("---"):
        _, front, raw = raw.split("---", 2)
        for line in front.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
    chunks, heading, buf = [], "Overview", []
    for line in raw.splitlines():
        if line.startswith("## "):
            if "".join(buf).strip():
                chunks.append(Chunk(path.stem, meta.get("title", path.stem), heading, "\n".join(buf).strip(), meta))
            heading, buf = line[3:].strip(), []
        else:
            buf.append(line)
    if "".join(buf).strip():
        chunks.append(Chunk(path.stem, meta.get("title", path.stem), heading, "\n".join(buf).strip(), meta))
    return chunks


class KnowledgeBase:
    def __init__(self, kb_dir: Path = KB_DIR, k1: float = 1.5, b: float = 0.75):
        self.chunks: List[Chunk] = []
        for p in sorted(Path(kb_dir).glob("*.md")):
            self.chunks.extend(_parse(p))
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenize(f"{c.title} {c.heading} {c.text}")) for c in self.chunks]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avgdl = sum(self.lengths) / max(len(self.lengths), 1)
        df = Counter(t for d in self.docs for t in d)
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def document(self, doc_id: str) -> List[Dict]:
        return [{"doc_id": c.doc_id, "title": c.title, "section": c.heading, "category": c.meta.get("category"),
                 "fault_order": c.meta.get("fault_order"), "text": c.text} for c in self.chunks if c.doc_id == doc_id]

    def search(self, query: str, k: int = 3, category: Optional[str] = None) -> List[Dict]:
        q = tokenize(query)
        scored = []
        for i, (c, d) in enumerate(zip(self.chunks, self.docs)):
            if category and c.meta.get("category") != category:
                continue
            s = 0.0
            for t in q:
                if t in d:
                    tf = d[t]
                    s += self.idf[t] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.avgdl))
            if s > 0:
                scored.append((s, c))
        scored.sort(key=lambda x: -x[0])
        return [{"doc_id": c.doc_id, "title": c.title, "section": c.heading, "score": round(s, 3),
                 "category": c.meta.get("category"), "fault_order": c.meta.get("fault_order"),
                 "text": c.text} for s, c in scored[:k]]
