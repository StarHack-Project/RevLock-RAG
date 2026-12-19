"""Mandatory lockout/tagout card: answer steps are shown only after the technician confirms it.

Machine-independent: the question is judged by action verbs, the evidence by its own warning text (judged again here, so a manual
ingested before these patterns existed, or a field note, is covered without a re-index).
"""
import re

# shortcut: action verbs only (nouns like 'gerilim' appear in plain fault names); tr / en / de, extend per site.
RISKY_QUERY = re.compile(
    r"sök|değiştir(?!ici)|dokun|temas|çıkar|onar|tamir|bakım|temizle|yağla|bağlantısını kes|fişini|aç(?:ıp|arak)?\s+(?:kapak|pano)"
    r"|replace|swap|disconnect|unplug|remove|touch|service|repair|clean|lubricat|maintenance|open the (?:cabinet|panel|cover|door|guard)|rewire|adjust the"
    r"|austausch|ersetz|ausbau|ausbauen|berühr|entfern|abklemm|trenn|wartung|reinig|schmier|reparier", re.I)
# the manual's own energy/hazard warnings
HAZARD_TEXT = re.compile(
    r"de-?energi|voltage-free|no-voltage|disconnect the line|residual charge|hazardous voltage|lock[- ]?out|tag[- ]?out|\bLOTO\b"
    r"|(?:disconnect|isolate|switch off|turn off|remove)\s+(?:the\s+)?(?:main\s+)?(?:power|supply|mains)|stored energy|high voltage"
    r"|(?:WARNING|DANGER)\s*:?\s*\n?[^\n]*(?:electric(?:al)? shock|electrocut|crush|amputat|entangle)", re.I)


def loto_gate(query, chunks):
    """chunks: the chunks the answer will be built from. Returns {"required", "reasons", "pages"}."""
    reasons = []
    pages = sorted({c["page"] for c in chunks if c["loto_required"] or HAZARD_TEXT.search(c.get("text", ""))})
    if RISKY_QUERY.search(query):
        reasons.append("query_risky")
    if pages:
        reasons.append("source_warning")
    return {"required": bool(reasons), "reasons": reasons, "pages": pages}
