import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import auditlog  # noqa: E402


def write(p, n):
    for i in range(n):
        auditlog.append(p, {"event": "ask", "user": "tech1", "query": f"q{i}"})


def test_an_untouched_log_verifies_and_every_line_points_at_the_one_before(tmp_path):
    p = tmp_path / "audit.jsonl"
    write(p, 5)
    assert auditlog.verify([p]) == (5, None)
    lines = p.read_text().splitlines()
    assert json.loads(lines[0])["prev"] == auditlog.GENESIS and json.loads(lines[3])["prev"] == auditlog.digest(lines[2])


def test_editing_deleting_or_inserting_a_line_is_found(tmp_path):
    p = tmp_path / "audit.jsonl"
    write(p, 6)
    good = p.read_text().splitlines()
    p.write_text("\n".join(good[:2] + [good[2].replace("q2", "q9")] + good[3:]) + "\n")
    assert "audit.jsonl:4" in auditlog.verify([p])[1]  # the line after the edited one no longer matches
    p.write_text("\n".join(good[:2] + good[3:]) + "\n")
    assert auditlog.verify([p])[1]
    p.write_text("\n".join(good[:3] + [json.dumps({"event": "forged"})] + good[3:]) + "\n")
    assert auditlog.verify([p])[1]


def test_the_chain_survives_a_rollover(tmp_path, monkeypatch):
    p = tmp_path / "audit.jsonl"
    monkeypatch.setattr(auditlog, "MAX_BYTES", 200)
    write(p, 12)
    old = sorted(tmp_path.glob("audit-*.jsonl"))
    assert old and p.exists()
    assert auditlog.verify(old + [p]) == (12, None)


def test_the_pipeline_writes_through_the_chain(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "guardrails"))
    import pipeline
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "a.jsonl")
    pipeline.audit({"event": "x"})
    pipeline.audit({"event": "y"})
    assert auditlog.verify([tmp_path / "a.jsonl"]) == (2, None)


def test_a_log_with_windows_line_endings_still_verifies_and_can_be_appended_to(tmp_path):
    p = tmp_path / "audit.jsonl"
    write(p, 3)
    p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n"))  # what Windows text mode produces
    write(p, 2)
    assert auditlog.verify([p]) == (5, None)
