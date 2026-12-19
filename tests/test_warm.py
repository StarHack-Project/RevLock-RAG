import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import pipeline  # noqa: E402
import retrieval  # noqa: E402
import warm  # noqa: E402

CH = {"doc_id": "D", "equipment_id": "EQ", "revision": "R", "effective_date": "2017-09-01", "status": "active", "source_type": "manual", "error_codes": [],
      "loto_required": True}
HEAD = "Number  Cause  Remedy\n"  # every fault page of a real manual has it: that is how a fault row is told from a parameter
CHUNKS = [{**CH, "page": 1, "text": HEAD + "F30001  Overcurrent\n● Check the motor cable."}, {**CH, "page": 2, "text": HEAD + "F30002  DC link overvoltage\n● Check the line voltage."},
          {**CH, "page": 3, "text": "p1121  Ramp-down time\nsets the time."}]


def test_every_row_is_translated_once_and_questions_come_first(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    ret = retrieval.Retriever(CHUNKS)
    seen = []
    tr = lambda text, lang="en": seen.append(text) or text
    assert warm.codes_of(ret, "EQ") == ["F30001", "F30002", "p1121"]
    assert warm.codes_of(ret, "EQ", ["f300"]) == ["F30001", "F30002"]
    wait = iter([True, True, False])  # a question is being answered at first: the warm-up must not start
    warm.warm_all(ret, "EQ", tr, busy=lambda: next(wait, False), idle=0.0, log=lambda *_: None)
    assert warm.progress["done"] == 3 and len(seen) >= 3
    assert not (tmp_path / "audit.jsonl").exists()  # warming must not clutter the audit log with fake "questions"


def test_a_dead_model_is_retried_not_skipped(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    monkeypatch.setattr(warm.time, "sleep", lambda s: None)
    ret = retrieval.Retriever(CHUNKS[:1])
    n = []

    def tr(text, lang="en"):
        n.append(1)
        if len(n) == 1:
            raise RuntimeError("down")
        return text
    warm.warm_all(ret, "EQ", tr, idle=0.0, log=lambda *_: None)
    assert warm.progress["done"] == 1 and len(n) >= 2


def test_several_items_are_translated_at_once(monkeypatch):
    import threading
    import time
    monkeypatch.setattr(warm, "WORKERS", 3)
    ret = retrieval.Retriever(CHUNKS)
    now, peak, lock = [0], [0], threading.Lock()

    def tr(text, lang="en"):
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(0.05)
        with lock:
            now[0] -= 1
        return text
    warm.warm_all(ret, "EQ", tr, idle=0.0, log=lambda *_: None, passages=False)
    assert warm.progress["done"] == 3 and peak[0] >= 3  # three rows of 1-2 lines each: one at a time would never reach 3 in flight
