import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "guardrails"))
from abstention import abstain  # noqa: E402
from loto_gate import loto_gate  # noqa: E402
from revision_lock import revision_lock  # noqa: E402


def ch(text="x", eq="EQ1", rev="R2", status="active", date="2026-01-01", page=1, loto=False):
    return {"text": text, "equipment_id": eq, "revision": rev, "status": status,
            "effective_date": date, "page": page, "loto_required": loto}


def test_revision_lock_drops_superseded_other_equipment_and_older_active():
    old, new, sup, other = ch(rev="R1", date="2020-01-01"), ch(rev="R2"), ch(status="superseded"), ch(eq="EQ2")
    kept, dropped = revision_lock([old, new, sup, other], "EQ1")
    assert kept == [new] and len(dropped) == 3


def test_revision_lock_explicit_revision():
    old, new = ch(rev="R1", date="2020-01-01"), ch(rev="R2")
    assert revision_lock([old, new], "EQ1", "R1")[0] == [old]


def test_revision_lock_unknown_equipment_keeps_nothing():
    assert revision_lock([ch()], "NOPE")[0] == []


def test_loto_by_query_and_by_source():
    assert loto_gate("terminallere dokunmak güvenli mi?", [ch()])["reasons"] == ["query_risky"]
    r = loto_gate("F30001 nedir?", [ch(loto=True, page=16)])
    assert r["required"] and r["pages"] == [16] and r["reasons"] == ["source_warning"]
    assert not loto_gate("F30001 nedir?", [ch()])["required"]
    assert not loto_gate("Takım değiştiriciye takımı elle nasıl yüklerim?", [ch()])["required"]  # "değiştirici" is a noun (tool changer), not the verb
    assert loto_gate("Takım değiştirmek için ne yapmalıyım?", [ch()])["required"]


def test_abstain_when_no_evidence_or_low_score_or_code_missing():
    assert abstain("F99999 nedir?", [], 0, 1.0) == (True, "low_score")
    assert abstain("fiyat?", [ch("price")], 0.2, 1.0) == (True, "low_score")
    a, why = abstain("F99999 nedir?", [ch("F01018 power-up aborted")], 5.0, 1.0)
    assert a and why == "id_not_in_evidence:F99999"


def test_answer_when_code_present():
    assert abstain("F01018 nedir?", [ch("F01018 power-up aborted")], 5.0, 1.0) == (False, "ok")
    assert abstain("p0294 nedir?", [ch("p0294 Power unit warning")], 5.0, 1.0) == (False, "ok")


def test_code_in_evidence_beats_low_score():
    assert abstain("F01018 nedir?", [ch("F01018 power-up aborted")], 0.1, 0.5) == (False, "ok")


def test_loto_gate_also_catches_german_risky_verbs():
    from loto_gate import loto_gate
    chunk = {"page": 1, "loto_required": False}
    for q in ("Wie kann ich den Umrichter austauschen?", "Klemmen berühren nach dem Abschalten?", "Motor abklemmen"):
        assert loto_gate(q, [chunk])["required"], q
    assert not loto_gate("Was bedeutet der Fehler F30001?", [chunk])["required"]
