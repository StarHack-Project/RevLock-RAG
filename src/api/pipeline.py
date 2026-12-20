"""One question through the fixed order: revision_lock -> retrieval -> abstention -> loto_gate -> LLM.

Everything before the LLM is deterministic code, so the LLM cannot talk its way around a guardrail.
"""
import json
import math
import os
import re
import socket
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "guardrails"))
sys.path.insert(0, str(Path(__file__).parent))
import parts  # noqa: E402
import trans  # noqa: E402
import machine_profile as profile
import auditlog  # noqa: E402
from abstention import REFUSAL, abstain  # noqa: E402
from trans import check_line, render, stems, translate_units, translate_units_of, units_of  # noqa: E402,F401
from loto_gate import loto_gate  # noqa: E402
from revision_lock import revision_lock  # noqa: E402

AUDIT = Path(os.getenv("AUDIT_LOG", "logs/audit.jsonl"))
# shortcut: 0.55 sits between the off-topic questions (0.43-0.48) and the lowest valid code-free one (0.59) on the 17-row golden set; override with MIN_COSINE.
MIN_COSINE_ENV = os.getenv("MIN_COSINE")  # set: one threshold for every machine; unset: each machine's calibrated one (profile.py)
MIN_SCORE = {"cosine": float(MIN_COSINE_ENV or "0.55"), "bm25": float(os.getenv("MIN_BM25", "1.0")), "none": 0.0}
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


MIN_COVERAGE = float(os.getenv("MIN_COVERAGE", "0.2"))  # share of the question's content words (IDF-weighted) the chosen passage must contain: off-topic questions score 0.00-0.06, real ones 0.37-1.00 on the golden set
MIN_COVERAGE_BM25 = float(os.getenv("MIN_COVERAGE_BM25", "0.55"))  # without vectors (Ollama down) nothing else tells an off-topic question from a real one, so a passage must cover more of it; seen on the Haas manual: real questions 0.48-1.0, off-topic 0.0-0.49. A false refusal is the safe error
PASSAGE_MAX = int(os.getenv("PASSAGE_MAX", "24"))  # lines of a manual passage that are translated and shown


def normalize_codes(q):
    """f1018 / F-1018 / f01018 -> F01018 (the machine's own spelling): a technician's typing must reach the same row as the manual's."""
    return profile.now().normalize(q)


CODE_WORD = re.compile(r"hata|arıza|ariza|uyarı|uyari|alarm|fault|error|warning|fehler|störung|code|kod", re.I)


def add_letter(q, kept):
    """'30002 hatası' -> 'F30002 hatası': a technician often leaves the letter off. A number of 4 digits only next to a fault word, and only when the manual
    has exactly one code with those digits; if it has several (or none) the question is left as typed."""
    word = bool(CODE_WORD.search(q))
    texts = "\n".join(c["text"] for c in kept)

    def fix(m):
        d = m.group(1)
        if not word and len(d) < 5:  # a short number is a code only next to a fault word ("2000 rpm" is not)
            return d
        found = {L + d for c, n in P().shapes if n == len(d) for L in c if re.search(rf"\b{L}{d}\b", texts)}
        return next(iter(found)) if len(found) == 1 else d
    return re.sub(r"(?<![\w.,/-])(\d{4,6})(?![\w.,%/])", fix, q)


def _evidence(hits):
    return "\n".join(c["text"] for c in hits if c["source_type"] == "manual")


def older_edition(retriever, equipment_id, kept, hits, search_q, query, unit_parts):
    """The machine's registered part model is not named by the newest manual's pages but is by another edition's (a 2021 machine, a 2024 manual):
    -> (kept, hits, top, kind, {"from", "to"}) for that edition, else None. Only when the question is about a part the machine has a model for."""
    registered = lambda hs: [c["status"] for c in parts.check(query, _evidence(hs), unit_parts) if c["registered"]]
    now = registered(hits)
    if not now or "match" in now:
        return None
    pool = [c for c in retriever.chunks if c["equipment_id"] == equipment_id and c["status"] == "active" and c["source_type"] == "manual"]
    cur = kept[0]["revision"] if kept else None
    date = {}
    for c in pool:
        date[c["revision"]] = max(date.get(c["revision"], ""), c["effective_date"])
    for rev in sorted(set(date) - {cur}, key=lambda r: date[r], reverse=True):  # the newest of the other editions first
        k2, _ = revision_lock(retriever.chunks, equipment_id, rev)
        h2, top2, kind2 = retriever.search(search_q, k2, id_re=P().ids)
        if "match" in registered(h2):
            return k2, h2, top2, kind2, {"from": cur, "to": rev}
    return None


def following(pool, c):
    """The chunk after c in the same document and revision, or None."""
    k = next((k for k, x in enumerate(pool) if x is c), None)  # identity, not ==: two equal-looking chunks must not be confused
    if k is None or k + 1 >= len(pool):
        return None
    n = pool[k + 1]
    return n if n["source_type"] == "manual" and (n["doc_id"], n["revision"]) == (c["doc_id"], c["revision"]) else None


def after_header(lines):
    """A page that continues a table starts with the chapter breadcrumb and the 'Number Cause Remedy' header: skip them."""
    return next((lines[k + 1:] for k, l in enumerate(lines[:6]) if re.match(r"Number\s+Cause", l)), lines)


def take_row(lines, start=0):
    """Lines of one table row from `start` up to the next row or the page footer -> (lines, reached_end_of_chunk)."""
    crumb = lambda j: bool(trans.HEAD.match(lines[j])) or (j + 1 < len(lines) and bool(trans.HEAD.match(lines[j + 1])))  # a new section starts
    j = start
    while j < len(lines) and not (P().row.match(lines[j]) or P().footer.match(lines[j]) or crumb(j)):
        j += 1
    return lines[start:j], j == len(lines) or bool(P().footer.match(lines[j]))


CAUSE_REMEDY = re.compile(r"\bCause\b[\s\S]*\bRemedy\b")


def fault_table(c, pool):
    """A row on a page with a 'Cause ... Remedy' header is a fault/alarm (cause + remedy steps); any other row describes something
    (a parameter, a Haas Q command). Judged by the page, not the code letter: the header often sits in another chunk of the page."""
    return any(x["page"] == c["page"] and x["doc_id"] == c["doc_id"] and CAUSE_REMEDY.search(x["text"]) for x in (pool or [c]))


def table_rows(query, hits, pool=()):
    """For alarm/fault/parameter codes in the question: the manual's own table row, verbatim, continued into the next chunk or page when
    the row runs past the chunk end. None unless EVERY asked code has a row. Row = (code, pages, lines, may_continue, is_fault)."""
    codes = list(dict.fromkeys(P().canon(m) for m in P().ids.findall(query)))
    rows = []
    for code in codes:
        for c in (c for c in hits if c["source_type"] == "manual"):
            lines = c["text"].split("\n")
            i = next((i for i, l in enumerate(lines) if re.match(re.escape(code) + r"\s{2,}\S", l)), None)
            if i is None:
                continue
            if not fault_table(c, pool):  # a description row is its own line plus its wrapped lines; what follows it explains something else
                k = i + 1
                while k < len(lines) and lines[k].lstrip()[:1].islower() and not P().footer.match(lines[k]) and not re.match(P().code, lines[k].lstrip()):
                    k += 1
                rows.append((code, [c["page"]], lines[i:k], False, False))
                break
            (block, more), pages, cur, hops = take_row(lines, i + 1), {c["page"]}, c, 0
            block = [lines[i]] + block
            while more and hops < 3:
                nxt = following(pool, cur)
                if not nxt:
                    break
                nl = after_header(nxt["text"].split("\n"))
                more_lines, more = take_row(nl)
                if more_lines:
                    block += more_lines
                    pages.add(nxt["page"])
                cur, hops = nxt, hops + 1
            rows.append((code, sorted(pages), block, more, True))
            break
        else:
            return None
    return rows or None


def row_text(lines):
    return "\n".join([re.sub(r"\s{2,}", "  |  ", lines[0].strip())] + [l.strip() for l in lines[1:] if l.strip()])


def row_units(lines):
    """(cause, [(number or None, step text)]) of a table row. A short lowercase line after the code row is a wrapped cause ('... more than' / 'once')."""
    first = re.split(r"\s{2,}", lines[0].strip(), maxsplit=2)
    cause, raw = (first[1] if len(first) > 1 else ""), ([first[2]] if len(first) > 2 else [])
    for l in (x.strip() for x in lines[1:]):
        l = re.sub(r"^[●•]\s*", "", l)
        if not l:
            continue
        if l[0].islower() and len(l) <= 25:
            cause = (cause + " " + l).strip()
        else:
            raw.append(l)
    steps = []
    for l in raw:
        n = re.match(r"(\d+)\.\s+", l)
        steps.append((n.group(1) if n else None, l[n.end():] if n else l))
    return cause, steps


VERIFIED = "**Türkçe:**"
PENDING = object()  # tr_row sentinel: show the manual's own text now, the Turkish follows in a second, complete run (see run(quick=True))
PENDING_TEXT = "⏳ Türkçe çeviri hazırlanıyor…"


def format_rows(rows, tr_row=None, lang="en"):
    out, debug = [], []
    for code, pages, lines, at_end, is_fault in rows:
        body = row_text(lines)
        out.append(f"**{code}** (kılavuz s.{'–'.join(map(str, pages))})")
        if tr_row is PENDING:
            out.append(PENDING_TEXT)
            out.append(f"**Kılavuzdaki orijinal satır (İngilizce):**\n\n```\n{body}\n```")
            if at_end:
                out.append("➡️ Satırın devamı sonraki sayfada olabilir: kanıt sayfasına bak.")
            continue
        if not is_fault:  # a parameter or command: description lines, not cause/remedy
            first = re.split(r"\s{2,}", lines[0].strip(), maxsplit=1)
            units = units_of("\n".join([first[1] if len(first) > 1 else ""] + lines[1:]), pdf=True)
            tr, fails = translate_units_of(units, tr_row, lang, True)
            debug += fails
            text = render(units, tr) if any(tr) else ""
        else:
            cause, steps = row_units(lines)
            src = ([cause] if cause else []) + [t for _, t in steps]
            tr, fails = translate_units(src, tr_row, lang, True) if src else ([], [])
            debug += fails
            text = ""
            if any(tr):
                it = iter(tr)
                show = lambda en, t: t or f"_(çevrilemedi)_ {en}"
                lines_tr = [f"**Neden:** {show(cause, next(it))}", ""] if cause else []
                lines_tr += ["**Çözüm:**", ""]  # blank lines: Markdown joins single newlines into one paragraph
                lines_tr += [f"{n + '.' if n else '-'} {show(t, next(it))}" for n, t in steps]
                text = "\n".join(lines_tr)
        out.append(f"{VERIFIED}\n\n{text}" if text else "Türkçe çeviri hazırlanamadı; kılavuzun kendi satırı gösteriliyor.")
        out.append(f"**Kılavuzdaki orijinal satır (İngilizce):**\n\n```\n{body}\n```")
        if at_end:
            out.append("➡️ Satırın devamı sonraki sayfada olabilir: kanıt sayfasına bak.")
    return "\n\n".join(out), debug


# ---- questions without a code: the passage of the manual that covers the question ---------------------------------------
_df = {}


def idf_of(pool):
    """stem -> IDF over the manual chunks of this revision. shortcut: cached by (length, first chunk), recomputed when the manual changes."""
    key = (len(pool), id(pool[0])) if pool else None
    if key not in _df:
        docs = [stems(c["text"]) for c in pool if c["source_type"] == "manual"]
        df = {}
        for d in docs:
            for w in d:
                df[w] = df.get(w, 0) + 1
        if len(_df) >= 16:  # one entry per machine/revision pool; a few machines never reach this
            _df.clear()
        _df[key] = (len(docs), df)
    return _df[key]


def coverage(q_stems, text, pool):
    """Share (IDF-weighted) of the question's content words that the text contains. A word the manual never uses counts against it."""
    n, df = idf_of(pool)
    w = lambda s: math.log((n + 1) / (df.get(s, 0) + 0.5))
    return sum(w(s) for s in q_stems & stems(text)) / sum(w(s) for s in q_stems) if q_stems else 1.0


def is_table(c):
    return len([l for l in c["text"].split("\n") if P().row.match(l)]) >= 2


def table_row_cov(q, chunk, pool):
    """(coverage, code) of the row of an alarm/fault table that best matches the question."""
    rows, cur = [], None
    for l in chunk["text"].split("\n"):
        if P().row.match(l):
            cur = [l]
            rows.append(cur)
        elif cur is not None and not P().footer.match(l):
            cur.append(l)
    return max(((coverage(q, " ".join(r), pool), re.match(P().code, r[0]).group(0)) for r in rows), default=(0.0, None))


def phrase_hits(query, text):
    """How many adjacent word pairs of the question ('safe run') the text holds as a pair: breaks a coverage tie in favour of the section about it."""
    w = [x.lower() for x in trans.tok(query) if len(x) > 2]
    t = " ".join(trans.tok(text.lower()))
    return sum(f"{a} {b}" in t for a, b in zip(w, w[1:]))


def best_chunk(search_q, hits, pool):
    """The manual hit that covers the question best -> (chunk, coverage, code). For an alarm table the unit is one row, and code names it."""
    q = stems(search_q)
    scored = []
    for i, c in enumerate(hits):
        if c["source_type"] == "manual":
            cov, code = table_row_cov(q, c, pool) if is_table(c) else (coverage(q, c["text"], pool), None)
            scored.append((cov, phrase_hits(search_q, c["text"]), -i, c, code))
    if not scored:
        return None, 0.0, None
    cov, _, _, c, code = max(scored, key=lambda x: x[:3])
    return c, cov, code


def level(heading_pre):
    return heading_pre.strip().count(".") + 1


def manual_passage(start, pool):
    """Units of the chunk plus the following chunks of the same section, cut at a unit boundary. -> (units, chunks used, cut)"""
    units = units_of(start["text"], pdf=True, crumbs=True)
    head = next((u for u in units[:1] if u["kind"] == "h"), None)
    top = level(head["pre"]) if head else 99  # no heading at the top of the chunk: the next heading of any level ends the passage
    used, cur = [start], start
    n = lambda us: sum(u["kind"] != "blank" for u in us)
    while n(units) < PASSAGE_MAX:
        nxt = following(pool, cur)
        if not nxt:
            return units, used, False
        more = units_of(nxt["text"], pdf=True, crumbs=True)
        stop = None
        for k, u in enumerate(more):
            if u["kind"] == "h" and (not head or u["pre"] != head["pre"]) and level(u["pre"]) <= top:
                stop = k
                break
        if more and more[0]["kind"] == "h" and head and more[0]["pre"] == head["pre"]:
            more = more[1:]  # the same section on the next page: its heading repeats
            stop = None if stop is None else stop - 1
        more = more if stop is None else more[:stop]
        if more and more[0]["kind"] == "p" and not more[0]["pre"] and more[0]["text"][:1].islower() and units[-1]["kind"] == "p" \
                and not units[-1]["text"].endswith((".", ":", "!", "?")):
            units[-1]["text"] += " " + more[0]["text"]  # a sentence that the chunk boundary cut in two
            more = more[1:]
        units += more
        used.append(nxt)
        if stop is not None:
            return units, used, False
        cur = nxt
    cut = [u for u in units if u["kind"] != "blank"][PASSAGE_MAX:]
    if cut:
        kept, count = [], 0
        for u in units:
            count += u["kind"] != "blank"
            if count > PASSAGE_MAX:
                break
            kept.append(u)
        units = kept
    return units, used, bool(cut)


def format_passage(start, pool, tr_row, lang="en"):
    units, used, cut = manual_passage(start, pool)
    pending = tr_row is PENDING
    tr, fails = ([None] * len(units), []) if pending else translate_units_of(units, tr_row, lang, True)
    pages = sorted({c["page"] for c in used})
    title = next((u for u in units if u["kind"] == "h"), None)
    out = [f"**Kılavuz s.{'–'.join(map(str, pages))}**" + (f" · bölüm {title['pre'].strip()}" if title else "")]
    out.append(PENDING_TEXT if pending else f"{VERIFIED}\n\n{render(units, tr)}" if any(tr) or any(u["kind"] == "sig" for u in units) else "Türkçe çeviri hazırlanamadı; kılavuzun kendi metni gösteriliyor.")
    original = "\n".join(u["pre"] + u["text"] if u["kind"] != "blank" else "" for u in units)
    out.append(f"**Kılavuzdaki orijinal metin (İngilizce):**\n\n```\n{original}\n```")
    if cut:
        out.append(f"➡️ Bölümün devamı için kılavuz s.{pages[-1]} ve sonrasına bak.")
    return "\n\n".join(out), fails, used


TR_STOP = set("nasıl nedir için olan gibi hangi yapmalı yapılır ne ve ile bir bu şu mı mi mu mü kadar sonra önce çok daha".split())


def note_ok(query, c):
    """An approved field note is shown when it shares a code or at least two content words with the question."""
    if {x.lower() for x in P().ids.findall(query)} & {x.lower() for x in P().ids.findall(c["text"])}:
        return True
    words = lambda t: {w[:5] for w in trans.tok(t.lower()) if len(w) > 3 and w not in TR_STOP}
    return len(words(query) & words(c["text"])) >= 2


def format_notes(notes):
    body = lambda c: re.sub(r"^(?:Saha notu|Taslak kılavuz) \(onaylı, [^)]*\): ", "", c["text"])  # the store's own prefix: the heading says it already
    head = lambda c: (f"**📘 Taslak kılavuz bölümü** `{c['doc_id']}` (onaylı; üretici kılavuzu değildir, resmî kılavuz eklenince onun yerine geçer)" if c["revision"] == "TASLAK"
                      else f"**🛠️ Onaylı saha notu** `{c['doc_id']}` (kılavuz değildir; kılavuzla çelişirse kılavuz geçerlidir)")
    return "\n\n".join(f"{head(c)}\n\n{body(c)}" for c in notes)


def audit(record):
    auditlog.append(AUDIT, record)  # hash-chained: see auditlog.py


P = profile.now


def run(query, equipment_id, retriever, revision=None, loto_confirmed=False, translate=None, user=None, tr_row=None, quick=False, audit_it=True, lang="en", prof=None, unit_parts=None):
    """prof: the machine's profile (code shapes, page footer, calibrated threshold); None = the first manual's."""
    token = profile.CURRENT.set(prof or profile.DEFAULT)
    try:
        return _run(query, equipment_id, retriever, revision, loto_confirmed, translate, user, tr_row, quick, audit_it, lang, unit_parts)
    finally:
        profile.CURRENT.reset(token)


def _run(query, equipment_id, retriever, revision, loto_confirmed, translate, user, tr_row, quick, audit_it, lang, unit_parts=None):
    """translate: optional callable. Only the SEARCH uses the English text; guardrails keep judging the original question.
    No model writes an answer: the answer is the manual's own table row or passage, rendered in Turkish by tr_row and checked line by line."""
    t0 = time.perf_counter()
    if quick:  # the same run without the slow part: no model translates the answer; the caller starts the complete run afterwards
        tr_row = PENDING
    kept, _ = revision_lock(retriever.chunks, equipment_id, revision)
    query = add_letter(normalize_codes(query), kept)
    degraded = False
    try:
        search_q = translate(query) if translate else query
    except Exception:  # local model down or timed out: search with the question as typed (codes still match), the guardrails are unaffected
        search_q, degraded = query, True
    search_q += "".join(" " + i for i in P().ids.findall(query) if i.lower() not in search_q.lower())  # a translator must not lose codes
    hits, top, kind = retriever.search(search_q, kept, id_re=P().ids)
    switch = older_edition(retriever, equipment_id, kept, hits, search_q, query, unit_parts) if revision is None and unit_parts else None
    if switch:  # the answer comes from the edition the machine's own part belongs to
        kept, hits, top, kind, switch = switch
    degraded = degraded or (retriever.vecs is not None and kind == "bm25" and bool(kept))  # the vector side failed inside search()
    ab, why = abstain(query, hits, top, (float(MIN_COSINE_ENV) if MIN_COSINE_ENV else P().min_cosine) if kind == "cosine" else MIN_SCORE[kind], id_re=P().ids)
    gate = {"required": False, "reasons": [], "pages": []} if ab else loto_gate(query, hits)
    answer, mode, tr_debug = None, None, []
    if ab:
        behavior, answer = "abstain", REFUSAL
    elif gate["required"] and not loto_confirmed:
        behavior = "loto_gate"
    else:
        behavior, notes = "answer", [c for c in hits if c["source_type"] != "manual" and note_ok(query, c)]
        rows = table_rows(query, hits, kept)
        start, cov, code = best_chunk(search_q, hits, kept) if not rows else (None, 1.0, None)
        if start and cov >= MIN_COVERAGE and code:  # the best chunk is an alarm table: answer with the row that matches the question
            rows = table_rows(code, [start], kept)
        if rows:
            answer, tr_debug = format_rows(rows, tr_row, lang)
            mode = "table_row"
            pages = {p for r in rows for p in r[1]}  # the row's pages, including the page it continues on
            hits = [c for c in hits if c["source_type"] == "manual" and c["page"] in pages] + [c for c in kept if c["page"] in pages and c not in hits]
        elif start and cov >= (MIN_COVERAGE_BM25 if kind == "bm25" else MIN_COVERAGE):
            answer, tr_debug, hits = format_passage(start, kept, tr_row, lang)
            mode = "passage"
        elif notes:
            mode = "note"
        else:
            ab, why, behavior, answer, hits = True, f"no_matching_passage:{cov:.2f}", "abstain", REFUSAL, []
        if notes and not ab:
            answer = (answer + "\n\n" if answer else "") + format_notes(notes)
            hits = hits + notes
    cites = [] if ab else sorted({(c["doc_id"], c["revision"], c["page"], c["source_type"]) for c in hits}, key=lambda x: (x[3] != "manual", x[2]))
    excerpt = {}  # the manual's own words under the answer: the technician checks the source, not the model's paraphrase
    for c in hits:
        excerpt.setdefault((c["doc_id"], c["revision"], c["page"], c["source_type"]), c["text"][:600])
    out = {"audit_id": uuid.uuid4().hex[:12], "behavior": behavior, "answer": answer, "reason": why,
           "answer_mode": mode, "tr_debug": tr_debug, "abstained": ab, "loto_required": gate["required"], "loto_pages": gate["pages"],
           "citations": [{"doc_id": d, "revision": r, "page": p, "source_type": t, "excerpt": excerpt[(d, r, p, t)]} for d, r, p, t in cites],
           "search_query": search_q, "degraded": degraded, "revision": kept[0]["revision"] if kept else None, "top_score": round(top, 3), "score_kind": kind,
           "network_isolated": network_isolated(), "latency_ms": round((time.perf_counter() - t0) * 1000)}
    out["revision_switch"] = switch
    out["part_check"] = [] if ab else parts.check(query, "\n".join(c["text"] for c in hits if c["source_type"] == "manual"), unit_parts)  # a notice beside the answer, never a change to it
    out["translation"] = "pending" if quick and mode in ("table_row", "passage") else "done"
    if out["translation"] == "done" and audit_it:  # a pending answer is audited by the complete run that follows it
        audit({"event": "ask", "user": user, "query": query, "equipment_id": equipment_id, "loto_confirmed": loto_confirmed,
               **{k: v for k, v in out.items() if k != "answer"}})
    return out
