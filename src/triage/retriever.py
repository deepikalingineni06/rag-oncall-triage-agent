"""Section-level retrieval over the runbook corpus.

The index is a TF-IDF vector space with cosine similarity. For six runbooks a
lexical index is deterministic, needs no model download and no API key, and is
easy to reason about when it is wrong. `Retriever` is a protocol so a dense
embedding index (FAISS, Chroma) can replace it without touching the graph.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from .runbooks import Runbook

# Sections that describe what an incident looks like. Action and "do not"
# sections are read after a runbook is chosen, not used to choose it.
INDEXED_SECTIONS = ("symptoms", "severity")


def normalise(text: str) -> str:
    """Split CamelCase and digits/letters so 'ThrottledRequests' matches 'throttled requests'."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text)
    text = re.sub(r"[_/\-.:]", " ", text)
    return text.lower()


@dataclass
class Hit:
    runbook_id: str
    section: str
    score: float


class Retriever(Protocol):
    def search(self, query: str, k: int = 4) -> list[Hit]: ...


class TfidfRetriever:
    def __init__(self, runbooks: dict[str, Runbook]):
        self._keys: list[tuple[str, str]] = []
        docs: list[str] = []
        for rb in runbooks.values():
            for section in INDEXED_SECTIONS:
                body = rb.sections.get(section)
                if not body:
                    continue
                self._keys.append((rb.id, section))
                # Prefix each chunk with its runbook title and service so a
                # section still carries its context when read on its own.
                docs.append(normalise(f"{rb.title}. {rb.service}. {body}"))
        self._vectorizer = TfidfVectorizer(
            ngram_range=(1, 2), sublinear_tf=True, stop_words="english"
        )
        self._matrix = self._vectorizer.fit_transform(docs)

    def search(self, query: str, k: int = 4) -> list[Hit]:
        vec = self._vectorizer.transform([normalise(query)])
        scores = cosine_similarity(vec, self._matrix)[0]
        ranked = sorted(zip(self._keys, scores), key=lambda x: -x[1])[:k]
        return [Hit(rid, sec, round(float(s), 4)) for (rid, sec), s in ranked]


def rank_runbooks(hits: list[Hit]) -> list[tuple[str, float]]:
    """Collapse section hits to runbooks, scored by their best section."""
    best: dict[str, float] = {}
    for h in hits:
        best[h.runbook_id] = max(best.get(h.runbook_id, 0.0), h.score)
    return sorted(best.items(), key=lambda x: -x[1])
