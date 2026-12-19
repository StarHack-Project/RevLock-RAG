"""Machine numbers and the part models registered for them. A technician's entry waits for an engineer (pending_review -> approved | rejected);
an engineer's own entry is approved at once. Only approved entries are used by the part-model check. The newest approved entry per part wins."""
import datetime
import json
import os
import re
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).parents[2]
PATH = Path(os.getenv("UNITS_FILE", ROOT / "data" / "quarantine" / "units.json"))
_lock = threading.RLock()


def _load():
    return json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else []


def _save(recs):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, PATH)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def unit_no(s):
    s = re.sub(r"\s+", "", s or "").upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{1,39}", s):
        raise ValueError("bad_unit_no")
    return s


def submit(equipment_id, unit, part, model, author_id, author_role, label="", note=""):
    model = re.sub(r"\s+", " ", model or "").strip()
    if not 2 <= len(model) <= 60:
        raise ValueError("bad_model")
    label, note = re.sub(r"\s+", " ", label or "").strip(), re.sub(r"\s+", " ", note or "").strip()
    if len(label) > 60 or len(note) > 300:
        raise ValueError("too_long")
    engineer = author_role == "engineer"
    rec = {"rec_id": "U" + uuid.uuid4().hex[:8], "equipment_id": equipment_id, "unit_no": unit_no(unit), "part": part, "label": label, "note": note, "model": model,
           "author_id": author_id, "author_role": author_role, "ts": _now(),
           "status": "approved" if engineer else "pending_review",
           "reviewer_id": author_id if engineer else None, "reviewed_at": _now() if engineer else None}
    with _lock:
        _save(_load() + [rec])
    return rec


def review(rec_id, reviewer_id, decision):
    if decision not in ("approved", "rejected"):
        raise ValueError("bad_decision")
    with _lock:
        recs = _load()
        rec = next((r for r in recs if r["rec_id"] == rec_id), None)
        if rec is None:
            raise ValueError("unknown_record")
        if rec["status"] != "pending_review":
            raise ValueError("already_reviewed")
        if reviewer_id == rec["author_id"]:
            raise ValueError("self_review")  # four eyes: a technician's entry is approved by someone else
        rec.update(status=decision, reviewer_id=reviewer_id, reviewed_at=_now())
        _save(recs)
        return rec


def list_records(equipment_id=None, status=None):
    return [r for r in _load() if equipment_id in (None, r["equipment_id"]) and status in (None, r["status"])]


def lookup(equipment_id, unit):
    """{part key: [models]} approved for this machine number: the newest entry per part and place (two different screws are two entries)."""
    try:
        unit = unit_no(unit)
    except ValueError:
        return {}
    newest = {}
    for r in _load():
        if r["equipment_id"] == equipment_id and r["unit_no"] == unit and r["status"] == "approved":
            newest[(r["part"], r.get("label", "").lower())] = r["model"]
    out = {}
    for (part, _), model in newest.items():
        out.setdefault(part, []).append(model)
    return out


def unit_numbers(equipment_id):
    return sorted({r["unit_no"] for r in _load() if r["equipment_id"] == equipment_id and r["status"] == "approved"})
