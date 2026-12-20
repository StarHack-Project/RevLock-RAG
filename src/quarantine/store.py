"""Technician field notes. pending_review -> approved | rejected; ONLY approved notes ever reach the index."""
import datetime
import json
import os
import re
import threading
import uuid
from pathlib import Path

import jsonschema

import drafts

ROOT = Path(__file__).parents[2]
NOTE_SCHEMA = json.loads((ROOT / "schemas" / "quarantine_note.json").read_text(encoding="utf-8"))
CHUNK_SCHEMA = json.loads((ROOT / "schemas" / "chunk_metadata.json").read_text(encoding="utf-8"))
PATH = Path(os.getenv("NOTES_FILE", ROOT / "data" / "quarantine" / "notes.json"))
CODE_RE = re.compile(r"\b[FA]\d{5}\b")
# shortcut: keyword list for "this note describes work on live equipment", extend per site.
_lock = threading.RLock()  # sync endpoints run in a thread pool: read-modify-write of the notes file must not interleave
NEEDS_LOTO = re.compile(r"sök|değiştir|dokun|temas|gerilim|terminal|replace|disconnect|remove|touch|voltage|de-?energi", re.I)


def _load():
    return json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else []


def _save(notes):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")  # write, then replace: a crash can not leave a half-written notes file
    tmp.write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, PATH)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def submit(equipment_id, revision, author_id, author_role, summary, loto_steps=()):
    note = {"note_id": "N" + uuid.uuid4().hex[:8], "equipment_id": equipment_id, "revision": revision, "author_id": author_id,
            "author_role": author_role, "summary": summary.strip(), "loto_steps": [s.strip() for s in loto_steps if s.strip()],
            "status": "pending_review", "reviewer_id": None, "reviewed_at": None}
    jsonschema.validate(note, NOTE_SCHEMA)
    with _lock:
        _save(_load() + [note])
    return note


def list_notes(status=None):
    return [n for n in _load() if status in (None, n["status"])]


def review(note_id, reviewer_id, decision):
    """decision: "approved" | "rejected". Raises ValueError with a short reason code when the rule is broken."""
    with _lock:
        return _review(note_id, reviewer_id, decision)


def _review(note_id, reviewer_id, decision):
    notes = _load()
    note = next((n for n in notes if n["note_id"] == note_id), None)
    if note is None:
        raise ValueError("unknown_note")
    if note["status"] != "pending_review":
        raise ValueError("already_reviewed")
    if decision not in ("approved", "rejected"):
        raise ValueError("bad_decision")
    if not reviewer_id.strip():
        raise ValueError("reviewer_required")
    if reviewer_id == note["author_id"]:
        raise ValueError("self_review")  # four eyes: nobody approves their own note
    if decision == "approved" and NEEDS_LOTO.search(note["summary"]) and not note["loto_steps"]:
        raise ValueError("loto_steps_required")
    note.update(status=decision, reviewer_id=reviewer_id, reviewed_at=_now())
    jsonschema.validate(note, NOTE_SCHEMA)
    _save(notes)
    return note


def approved_chunks():
    """Chunks (chunk_metadata schema) for approved notes. Pending and rejected notes can not appear here."""
    out = []
    for n in _load():
        if n["status"] != "approved":
            continue
        label = "Taslak kılavuz" if n["revision"] == drafts.REVISION else "Saha notu"  # a section of a manual being written, not a note on an existing manual
        text = f"{label} (onaylı, {n['author_role']}): {n['summary']}"
        if n["loto_steps"]:
            text += "\nLOTO adımları: " + "; ".join(n["loto_steps"])
        chunk = {"doc_id": n["note_id"], "equipment_id": n["equipment_id"], "revision": n["revision"],
                 "effective_date": n["reviewed_at"][:10], "supersedes": None, "status": "active", "source_type": "approved_field_note",
                 "page": 1, "error_codes": sorted(set(CODE_RE.findall(text))),
                 "loto_required": bool(n["loto_steps"]) or bool(NEEDS_LOTO.search(text))}
        jsonschema.validate(chunk, CHUNK_SCHEMA)
        out.append({"text": text, **chunk})
    return out
