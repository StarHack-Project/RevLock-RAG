import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import pipeline  # noqa: E402
import retrieval  # noqa: E402


def ch(text, page, rev="R2", status="active", date="2026-01-01", loto=False):
    return {"text": text, "doc_id": "D", "equipment_id": "EQ1", "revision": rev, "effective_date": date, "status": status,
            "source_type": "manual", "page": page, "error_codes": [], "loto_required": loto}


CHUNKS = [ch("F01018 Power-up aborted. Remedy: switch the converter off and on again", 5),
          ch("F01018 OLD edition: do something else entirely", 9, rev="R1", date="2020-01-01"),
          ch("Replacing the inverter WARNING disconnect the line voltage before removal", 7, loto=True),
          ch("p0294 factory setting 95 percent", 3)]


def run(q, monkeypatch, tmp_path, **kw):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    monkeypatch.setitem(pipeline.MIN_SCORE, "bm25", 0.1)  # BM25 scores are tiny on a 4-chunk corpus
    calls = []
    out = pipeline.run(q, "EQ1", retrieval.Retriever(CHUNKS), lambda q_, h: calls.append(h) or "cevap [s.5]", **kw)
    return out, calls


def test_answer_uses_only_the_locked_revision(monkeypatch, tmp_path):
    out, calls = run("F01018 nedir?", monkeypatch, tmp_path)
    assert out["behavior"] == "answer" and out["revision"] == "R2"
    assert {c["page"] for c in out["citations"]} <= {3, 5, 7} and all(c["revision"] == "R2" for c in calls[0])


def test_unknown_code_abstains_without_calling_llm(monkeypatch, tmp_path):
    out, calls = run("F99999 nedir?", monkeypatch, tmp_path)
    assert out["behavior"] == "abstain" and out["answer"] == "Kanıt yetersiz — Mühendise Devret" and not calls and not out["citations"]


def test_loto_gate_blocks_until_confirmed(monkeypatch, tmp_path):
    out, calls = run("inverter nasıl değiştirilir", monkeypatch, tmp_path)
    assert out["behavior"] == "loto_gate" and out["answer"] is None and out["loto_pages"] == [7] and not calls
    out, calls = run("inverter nasıl değiştirilir", monkeypatch, tmp_path, loto_confirmed=True)
    assert out["behavior"] == "answer" and calls


def test_audit_line_written(monkeypatch, tmp_path):
    run("F01018 nedir?", monkeypatch, tmp_path)
    rec = json.loads((tmp_path / "audit.jsonl").read_text().splitlines()[0])
    assert rec["behavior"] == "answer" and "network_isolated" in rec and rec["latency_ms"] >= 0 and "answer" not in rec


def test_llm_refusal_is_recorded_as_abstain(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    out = pipeline.run("F01018 nedir?", "EQ1", retrieval.Retriever(CHUNKS), lambda q, h: "Kanıt yetersiz — Mühendise Devret")
    assert out["behavior"] == "abstain" and out["abstained"] and out["reason"] == "llm_refused" and not out["citations"]


def test_translation_feeds_search_only_and_keeps_codes(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    monkeypatch.setitem(pipeline.MIN_SCORE, "bm25", 0.1)
    out = pipeline.run("fabrika ayarı p0294 nedir", "EQ1", retrieval.Retriever(CHUNKS), lambda q, h: "ok",
                       translate=lambda q: "what is the factory setting")
    assert out["search_query"] == "what is the factory setting p0294" and out["behavior"] == "answer"
    assert [c["page"] for c in out["citations"]] == [3]


def test_answer_with_refusal_appended_is_abstain(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    out = pipeline.run("F01018 nedir?", "EQ1", retrieval.Retriever(CHUNKS), lambda q, h: "Bazı adımlar var. Kanıt yetersiz — Mühendise Devret [not:1]")
    assert out["behavior"] == "abstain" and out["reason"] == "llm_refused" and out["answer"] == "Kanıt yetersiz — Mühendise Devret"


def test_citations_carry_the_sources_own_text(monkeypatch, tmp_path):
    out, _ = run("F01018 nedir?", monkeypatch, tmp_path)
    assert all(c["excerpt"] and c["excerpt"] in next(x["text"] for x in CHUNKS if x["page"] == c["page"]) for c in out["citations"])


def table_chunk(text, page=11):
    return {**ch(text, page), "error_codes": ["F30002"]}


TABLE = ("Number             Cause                                                   Remedy\n"
         "F30001             Overcurrent                                             Check the following:\n"
         "●     Motor data\n"
         "F30002             DC-link voltage overvoltage                             Increase the ramp-down time (p1121).\n"
         "F30003             Undervoltage                                            Check the line supply")


def test_fault_code_is_answered_from_the_table_row_without_the_llm(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    calls = []
    out = pipeline.run("F30002 ne demek?", "EQ1", retrieval.Retriever([table_chunk(TABLE)]), lambda q, h: calls.append(1) or "x")
    assert not calls and out["answer_mode"] == "table_row" and "Increase the ramp-down time (p1121)." in out["answer"]
    assert "F30001" not in out["answer"] and "F30003" not in out["answer"] and [c["page"] for c in out["citations"]] == [11]


def test_two_codes_need_both_rows_otherwise_the_llm_decides(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    both = pipeline.run("F30001 ve F30002", "EQ1", retrieval.Retriever([table_chunk(TABLE)]), lambda q, h: "x")
    assert both["answer_mode"] == "table_row" and "Overcurrent" in both["answer"] and "ramp-down" in both["answer"]
    # F30002 is the last row of the chunk: its remedy may continue on the next page
    assert "devamı sonraki sayfada" not in both["answer"]
    last = pipeline.run("F30003 nedir", "EQ1", retrieval.Retriever([table_chunk(TABLE)]), lambda q, h: "x")
    assert "devamı sonraki sayfada" in last["answer"]
