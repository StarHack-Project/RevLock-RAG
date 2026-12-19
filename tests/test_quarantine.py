import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
for sub in ("quarantine", "api", "guardrails"):
    sys.path.insert(0, str(ROOT / "src" / sub))
import pipeline  # noqa: E402
import retrieval  # noqa: E402
import store  # noqa: E402
from revision_lock import revision_lock  # noqa: E402


@pytest.fixture(autouse=True)
def notes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PATH", tmp_path / "notes.json")
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    monkeypatch.setitem(pipeline.MIN_SCORE, "bm25", 0.1)


def manual(text, rev="R1", page=5):
    return {"text": text, "doc_id": "D", "equipment_id": "EQ1", "revision": rev, "effective_date": "2017-09-01", "status": "active",
            "source_type": "manual", "page": page, "error_codes": [], "loto_required": False}


def note(summary="F30001 kontrol edildi: motor kablosu gevşekti, sıkıldı", steps=(), rev="R1", author="tech1"):
    return store.submit("EQ1", rev, author, "technician", summary, steps)


def ask(q, notes=True, **kw):
    filler = [manual(f"unrelated page {i} about fans and filters", page=10 + i) for i in range(4)]  # BM25 idf is 0 on a 2-chunk corpus
    ret = retrieval.Retriever([manual("F30001 Overcurrent. Check the motor cable")] + filler)
    ret = ret.with_notes(store.approved_chunks()) if notes else ret
    return pipeline.run(q, "EQ1", ret, **kw)


def test_pending_and_rejected_notes_never_reach_the_index():
    a, b = note(), note(summary="yanlış bilgi F30001")
    store.review(b["note_id"], "eng1", "rejected")
    assert a["status"] == "pending_review" and store.approved_chunks() == []
    out = ask("F30001 motor kablosu")
    assert all(c["source_type"] == "manual" for c in out["citations"])


def test_approved_note_is_retrievable_and_cited_as_field_note():
    n = note()
    store.review(n["note_id"], "eng1", "approved")
    out = ask("F30001 motor kablosu gevşek sıkıldı", translate=lambda q: q + " cable")  # the manual is English: the real search question is translated
    assert {c["source_type"] for c in out["citations"]} == {"manual", "approved_field_note"}


def test_four_eyes_and_one_review_only():
    n = note()
    with pytest.raises(ValueError, match="self_review"):
        store.review(n["note_id"], "tech1", "approved")
    store.review(n["note_id"], "eng1", "approved")
    with pytest.raises(ValueError, match="already_reviewed"):
        store.review(n["note_id"], "eng2", "rejected")


def test_note_about_live_equipment_needs_loto_steps_to_be_approved():
    n = note(summary="Terminalleri sökmeden önce kontrol ettim")
    with pytest.raises(ValueError, match="loto_steps_required"):
        store.review(n["note_id"], "eng1", "approved")
    ok = note(summary="Terminalleri sökmeden önce kontrol ettim", steps=["Şebeke gerilimini kes", "Etiketle ve kilitle"])
    store.review(ok["note_id"], "eng1", "approved")
    chunk = store.approved_chunks()[0]
    assert chunk["loto_required"] and "Etiketle ve kilitle" in chunk["text"]
    assert ask("terminalleri sök", loto_confirmed=False)["behavior"] == "loto_gate"


def test_a_note_can_not_hijack_the_revision_lock():
    n = note(rev="TYPO-REV")
    store.review(n["note_id"], "eng1", "approved")
    ret = retrieval.Retriever([manual("F30001 Overcurrent")]).with_notes(store.approved_chunks())
    kept, _ = revision_lock(ret.chunks, "EQ1")
    assert [c["source_type"] for c in kept] == ["manual"]
