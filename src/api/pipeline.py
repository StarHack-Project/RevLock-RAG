"""One question through the fixed order: revision_lock -> retrieval -> abstention -> loto_gate -> LLM.

Everything before the LLM is deterministic code, so the LLM cannot talk its way around a guardrail.
"""
import json
import os
import socket
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "guardrails"))
from abstention import ID_RE, REFUSAL, abstain  # noqa: E402
from loto_gate import loto_gate  # noqa: E402
from revision_lock import revision_lock  # noqa: E402

AUDIT = Path(os.getenv("AUDIT_LOG", "logs/audit.jsonl"))
# shortcut: 0.55 sits between the off-topic questions (0.43-0.48) and the lowest valid code-free one (0.59) on the 17-row golden set; override with MIN_COSINE.
MIN_SCORE = {"cosine": float(os.getenv("MIN_COSINE", "0.55")), "bm25": float(os.getenv("MIN_BM25", "1.0")), "none": 0.0}
_net = [0.0, True]


def network_isolated():
    """True when a TCP connect to a public address fails. Re-checked at most every 60 s."""
    if time.time() - _net[0] > 60:
        try:
            socket.create_connection(("1.1.1.1", 53), timeout=0.5).close()
            _net[1] = False
        except OSError:
            _net[1] = True
        _net[0] = time.time()
    return _net[1]


def audit(record):
    AUDIT.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **record}, ensure_ascii=False) + "\n")


def run(query, equipment_id, retriever, llm, revision=None, loto_confirmed=False, translate=None, user=None):
    """translate: optional callable. Only the SEARCH uses the English text; guardrails keep judging the original question."""
    t0 = time.perf_counter()
    search_q = translate(query) if translate else query
    search_q += "".join(" " + i for i in ID_RE.findall(query) if i.lower() not in search_q.lower())  # a translator must not lose codes
    kept, _ = revision_lock(retriever.chunks, equipment_id, revision)
    hits, top, kind = retriever.search(search_q, kept)
    ab, why = abstain(query, hits, top, MIN_SCORE[kind])
    gate = {"required": False, "reasons": [], "pages": []} if ab else loto_gate(query, hits)
    answer = None
    if ab:
        behavior, answer = "abstain", REFUSAL
    elif gate["required"] and not loto_confirmed:
        behavior = "loto_gate"
    else:
        behavior, answer = "answer", llm(query, hits)
        if REFUSAL in answer:  # second line of defence: the model says the evidence does not cover the question (also when it appends the sentence to an answer: a half-answer is not an answer)
            ab, why, behavior, answer = True, "llm_refused", "abstain", REFUSAL
    cites = [] if ab else sorted({(c["doc_id"], c["revision"], c["page"], c["source_type"]) for c in hits}, key=lambda x: (x[3] != "manual", x[2]))
    excerpt = {}  # the manual's own words under the answer: the technician checks the source, not the model's paraphrase
    for c in hits:
        excerpt.setdefault((c["doc_id"], c["revision"], c["page"], c["source_type"]), c["text"][:600])
    out = {"audit_id": uuid.uuid4().hex[:12], "behavior": behavior, "answer": answer, "reason": why,
           "abstained": ab, "loto_required": gate["required"], "loto_pages": gate["pages"],
           "citations": [{"doc_id": d, "revision": r, "page": p, "source_type": t, "excerpt": excerpt[(d, r, p, t)]} for d, r, p, t in cites],
           "search_query": search_q, "revision": kept[0]["revision"] if kept else None, "top_score": round(top, 3), "score_kind": kind,
           "network_isolated": network_isolated(), "latency_ms": round((time.perf_counter() - t0) * 1000)}
    audit({"event": "ask", "user": user, "query": query, "equipment_id": equipment_id, "loto_confirmed": loto_confirmed,
           **{k: v for k, v in out.items() if k != "answer"}})
    return out
