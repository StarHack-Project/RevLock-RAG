"""Hybrid retrieval: exact code lookup + BM25 + (optional) bge-m3 vectors, fused with RRF.

Revision lock runs BEFORE this: search() only ever sees the chunks it is allowed to.
"""
import json
import re
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

ID_RE = re.compile(r"\b(?:[FA]\d{5}|[pr]\d{4})\b", re.I)
_words = re.compile(r"\w+").findall  # \w+ keeps F01018 / p0294 as single tokens (the default split would break them)
_SUFFIX = re.compile(r"(?<=\w{4})(?:ing|ed|s)$")


def tok(text):
    """Words with a light suffix cut, so 'powering' finds 'Power-On' and 'alarms' finds 'alarm'. Codes (with a digit) stay whole."""
    return [w if any(ch.isdigit() for ch in w) else _SUFFIX.sub("", w) for w in _words(text)]


def _rrf(*rankings, k=60):
    score = {}
    for r in rankings:
        for pos, i in enumerate(r):
            score[i] = score.get(i, 0) + 1 / (k + pos + 1)
    return sorted(score, key=score.get, reverse=True)


class Retriever:
    def __init__(self, chunks, vecs=None, embed_fn=None):
        self.chunks, self.embed_fn, self._subs = chunks, embed_fn, {}
        self.pos = {id(c): i for i, c in enumerate(chunks)}
        self.vecs = None if vecs is None else vecs / np.linalg.norm(vecs, axis=1, keepdims=True)

    def with_notes(self, note_chunks):
        """New Retriever over manual chunks + approved field notes. Note vectors are embedded locally."""
        if not note_chunks:
            return self
        vecs = None if self.vecs is None else np.vstack([self.vecs, np.array([self.embed_fn(c["text"]) for c in note_chunks], dtype="float32")])
        return Retriever(self.chunks + note_chunks, vecs, self.embed_fn)

    def _sub(self, eq):
        """BM25 over one machine's chunks only: IDF and speed are not shaped by the other manuals."""
        if eq not in self._subs:
            pos = [i for i, c in enumerate(self.chunks) if c["equipment_id"] == eq]
            self._subs[eq] = (np.array(pos), BM25Okapi([tok(self.chunks[i]["text"].lower()) for i in pos]))
        return self._subs[eq]

    def search(self, query, allowed, k=3, id_re=ID_RE):
        """Return (hits, top_score, kind). kind is "cosine" with vectors, else "bm25"; "none" if nothing is allowed."""
        idx = [self.pos[id(c)] for c in allowed]
        if not idx:
            return [], 0.0, "none"
        eqs = {self.chunks[i]["equipment_id"] for i in idx}
        bm = np.zeros(len(self.chunks))
        if len(eqs) == 1:  # the normal case: one machine
            pos, sub = self._sub(next(iter(eqs)))
            bm[pos] = sub.get_scores(tok(query.lower()))
        else:
            bm[:] = BM25Okapi([tok(c["text"].lower()) for c in self.chunks]).get_scores(tok(query.lower()))
        bm_rank = sorted((i for i in idx if bm[i] > 0), key=lambda i: -bm[i])  # zero-score chunks are filler, not evidence
        ids = [x.lower() for x in id_re.findall(query)]
        exact = [i for i in sorted(idx, key=lambda i: -bm[i]) if any(x in self.chunks[i]["text"].lower() for x in ids)]
        lists, top, kind = [exact, bm_rank[:50]], float(bm[bm_rank[0]]) if bm_rank else 0.0, "bm25"
        if self.vecs is not None:
            try:
                q = np.asarray(self.embed_fn(query), dtype="float32")
            except Exception:  # embedding service down: keyword search only (kind stays "bm25", whose threshold abstains more readily)
                q = None
            if q is not None:
                cos = self.vecs @ (q / np.linalg.norm(q))
                dense = sorted(idx, key=lambda i: -cos[i])
                lists.append(dense[:50])
                top, kind = float(cos[dense[0]]), "cosine"
        return [self.chunks[i] for i in _rrf(*lists)[:k]], top, kind


def load(index_dir, embed_fn=None):
    d = Path(index_dir)
    chunks = [json.loads(line) for line in (d / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    npy = d / "embeddings.npy"
    vecs = np.load(npy) if npy.exists() and embed_fn else None
    if vecs is not None and len(vecs) != len(chunks):
        raise ValueError(f"embeddings.npy has {len(vecs)} rows but chunks.jsonl has {len(chunks)}: re-run ingest with --embed")
    return Retriever(chunks, vecs, embed_fn)
