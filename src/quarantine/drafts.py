"""Manual-writing projects for machines that have no manual. An engineer opens one; the people named in it add sections as field notes
(revision TASLAK, see main.py /notes); another engineer approves each section (store.review: four eyes). Approved sections answer questions about that machine."""
import datetime
import json
import os
import re
import threading
import unicodedata
import uuid
from pathlib import Path

ROOT = Path(__file__).parents[2]
PATH = Path(os.getenv("DRAFTS_FILE", ROOT / "data" / "quarantine" / "projects.json"))
REVISION = "TASLAK"
MEMBER_RE = re.compile(r"[a-z0-9._-]{2,32}")
_lock = threading.RLock()


def _load():
    return json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else []


def _slug(name):
    ascii_name = "".join(ch for ch in unicodedata.normalize("NFKD", name.upper()) if not unicodedata.combining(ch))
    return re.sub(r"[^A-Z0-9]+", "-", ascii_name).strip("-")[:24] or "MAKINE"


def create(name, creator, members=()):
    """-> project dict. Raises ValueError("bad_name" | "bad_member")."""
    name = " ".join(name.split())
    if not 3 <= len(name) <= 60:
        raise ValueError("bad_name")
    people = []
    for m in members:
        m = m.strip().lower()
        if not MEMBER_RE.fullmatch(m):
            raise ValueError("bad_member")
        if m != creator and m not in people:
            people.append(m)
    project = {"equipment_id": f"{REVISION}-{_slug(name)}-{uuid.uuid4().hex[:4].upper()}", "name": name, "created_by": creator, "members": people,
               "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    with _lock:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_suffix(".tmp")  # write, then replace: a crash can not leave a half-written file
        tmp.write_text(json.dumps(_load() + [project], ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, PATH)
    return project


def list_projects():
    return _load()


def get(equipment_id):
    return next((p for p in _load() if p["equipment_id"] == equipment_id), None)


def may_add(project, username):
    """Only the engineer who opened the project and the people named in it add sections."""
    return username == project["created_by"] or username in project["members"]
