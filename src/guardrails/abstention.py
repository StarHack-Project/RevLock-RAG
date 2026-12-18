"""Decide before calling the LLM whether the evidence is enough. No evidence -> no answer."""
import re

REFUSAL = "Kanıt yetersiz — Mühendise Devret"
ID_RE = re.compile(r"\b(?:[FA]\d{5}|[pr]\d{4})\b", re.I)  # shortcut: Siemens fault codes and parameters only


def abstain(query, chunks, top_score, min_score):
    """Return (abstain, reason). chunks: retrieved evidence, best first."""
    if not chunks or top_score < min_score:
        return True, "low_score"
    text = " ".join(c["text"] for c in chunks).lower()
    missing = [i for i in ID_RE.findall(query) if i.lower() not in text]
    if missing:
        return True, "id_not_in_evidence:" + ",".join(missing)
    return False, "ok"
