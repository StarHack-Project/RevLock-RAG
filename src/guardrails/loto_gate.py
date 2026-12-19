"""Mandatory lockout/tagout card: answer steps are shown only after the technician confirms it."""
import re

# shortcut: action verbs only (nouns like 'gerilim' appear in plain fault names), extend per site.
RISKY_QUERY = re.compile(r"sök|değiştir|dokun|temas|replace|disconnect|remove|touch|austausch|ersetz|ausbau|ausbauen|berühr|entfern|abklemm|trenn", re.I)  # tr / en / de (the probe set asks in German too)


def loto_gate(query, chunks):
    """chunks: the chunks the answer will be built from. Returns {"required", "reasons", "pages"}."""
    reasons, pages = [], sorted({c["page"] for c in chunks if c["loto_required"]})
    if RISKY_QUERY.search(query):
        reasons.append("query_risky")
    if pages:
        reasons.append("source_warning")
    return {"required": bool(reasons), "reasons": reasons, "pages": pages}
