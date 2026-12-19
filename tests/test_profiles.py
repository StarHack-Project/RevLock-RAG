"""The algorithm is the same for every machine: what differs (code shapes, page footer, threshold) is learned from the manual."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "guardrails"))
import machine_profile as mp  # noqa: E402
import pipeline  # noqa: E402
import retrieval  # noqa: E402
import warm  # noqa: E402
from loto_gate import loto_gate  # noqa: E402

META = {"doc_id": "D", "revision": "R", "effective_date": "2020-01-01", "status": "active", "source_type": "manual", "error_codes": [], "loto_required": False}


def ch(eq, page, text, **kw):
    return {**META, "doc_id": eq, "equipment_id": eq, "page": page, "text": text, **kw}


# a CNC-style manual (Q100 style macro variables, prose sections) and a drive-style one (F30001 style faults)
CNC = [ch("CNC", p, f"Q{100 + p}  Value number {p}\nFooter Mill Manual {p}") for p in range(1, 7)] + [
    ch("CNC", 7, "4.2 Spindle Warm-Up\nRun the warm-up program for twenty minutes before cutting.\nFooter Mill Manual 7")]
DRIVE = [ch("DRV", p, f"F3000{p}  Fault {p}\n● Check the motor cable.\nDrive Manual {p}") for p in range(1, 6)] + [
    ch("DRV", 6, "4.2 Spindle Warm-Up\nNot a thing for a drive, but the same words.\nDrive Manual 6")]


def test_shapes_and_footer_are_learned_from_the_manual_itself():
    cnc, drv = mp.derive(CNC), mp.derive(DRIVE)
    assert cnc.shapes == [["Q", 3]] and drv.shapes == [["F", 5]]
    assert cnc.footer.match("Footer Mill Manual 99") and not cnc.footer.match("Run the warm-up program")
    assert cnc.normalize("what is q-100") == "what is Q100" and drv.normalize("f3001") == "F03001"
    assert mp.derive([ch("X", 1, "just prose about a lathe")]).dump()["shapes"] == []  # a manual without code tables still works


def test_a_machine_never_answers_from_another_machines_manual():
    ret = retrieval.Retriever(CNC + DRIVE)
    for eq, other in (("CNC", "DRV"), ("DRV", "CNC")):
        o = pipeline.run("How do I do the spindle warm-up?", eq, ret, quick=True, audit_it=False, prof=mp.derive([c for c in ret.chunks if c["equipment_id"] == eq]))
        assert o["behavior"] == "answer" and {c["doc_id"] for c in o["citations"]} == {eq}
    # a code that exists only in the other machine's manual: refused, not guessed from this one
    o = pipeline.run("What does F30001 mean?", "CNC", ret, quick=True, audit_it=False, prof=mp.derive(CNC))
    assert o["abstained"] and o["citations"] == []
    o = pipeline.run("What does Q101 mean?", "DRV", ret, quick=True, audit_it=False, prof=mp.derive(DRIVE))
    assert o["abstained"]


def test_per_machine_search_ranks_like_a_search_over_that_machine_alone():
    both, alone = retrieval.Retriever(CNC + DRIVE), retrieval.Retriever(CNC)
    q = "spindle warm-up program"
    a = both.search(q, [c for c in both.chunks if c["equipment_id"] == "CNC"])[0]
    b = alone.search(q, alone.chunks)[0]
    assert [c["page"] for c in a] == [c["page"] for c in b]


def test_the_safety_gate_does_not_depend_on_the_vendor_or_on_how_the_manual_was_ingested():
    warning = {"page": 9, "loto_required": False, "text": "DANGER: Lock out and tag out the machine before you open the guard."}
    assert loto_gate("how do I change the filter", [warning])["pages"] == [9]  # the warning is recognised in the text itself
    plain = {"page": 1, "loto_required": False, "text": "The display shows the spindle load."}
    assert loto_gate("How do I replace the tool changer motor?", [plain])["required"]
    assert loto_gate("Wie kann ich die Spindel reinigen?", [plain])["required"]
    assert not loto_gate("What does the display show?", [plain])["required"]


def test_threshold_is_calibrated_against_off_topic_questions():
    v = np.array([[1, 0, 0, 0]], dtype="float32")
    assert mp.calibrate(v, lambda t: np.array([0.6, 0.8, 0, 0], dtype="float32")) == 0.67  # best off-topic similarity 0.6 + margin
    assert mp.calibrate(v, lambda t: np.array([0, 1, 0, 0], dtype="float32")) == 0.5  # floor
    assert mp.calibrate(v, lambda t: np.array([1, 0, 0, 0], dtype="float32")) == 0.7  # cap


def test_warm_up_covers_questions_codes_and_sections_of_any_machine(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    ret, prof, seen = retrieval.Retriever(CNC + DRIVE), mp.derive(CNC), []
    tr = lambda text, hint=None, lang="en": seen.append(text) or text
    assert warm.codes_of(ret, "CNC", prof=prof)[:2] == ["Q101", "Q102"]
    assert [c["page"] for c in warm.passage_starts(ret, "CNC", prof)] == [7]
    warm.warm_all(ret, "CNC", tr, lambda t: t, idle=0.0, log=lambda *_: None, prof=prof, questions=["spindle warm-up?"])
    assert warm.progress["done"] == warm.progress["total"] == 1 + 6 + 1
    assert any("warm-up program" in t for t in seen)
