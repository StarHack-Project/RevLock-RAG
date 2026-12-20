"""FastAPI service. Run from the repo root:  uvicorn main:app --app-dir src/api --host 127.0.0.1 --port 8000"""
import json
import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

for _sub in ("quarantine", "auth"):
    sys.path.insert(0, str(Path(__file__).parents[1] / _sub))
import ollama
import pipeline
import retrieval
import trans
import parts
import loto_ticket
import drafts
import store
import units
import users
import machine_profile
import warm

INDEX = Path(os.getenv("INDEX_DIR", "data/index"))
base = retrieval.load(INDEX, embed_fn=ollama.embed)
# data/index/equipment.json (written by build_index.py): {equipment_id: {"name", "lang", "examples"}}. A machine without an entry still works.
EQUIP = json.loads((INDEX / "equipment.json").read_text(encoding="utf-8")) if (INDEX / "equipment.json").exists() else {}


def manual_lang(equipment_id):
    """The language a machine's manual is written in: the answer translator's source language."""
    return EQUIP.get(equipment_id, {}).get("lang", "en")



PROFILES = {e: machine_profile.of_machine(e, base.chunks, EQUIP) for e in {c["equipment_id"] for c in base.chunks}}
_cache = {"mtime": None, "ret": base}
app = FastAPI(title="RevLock RAG")


def current():
    """Manual chunks + approved notes. Rebuilt only when the notes file changed."""
    m = store.PATH.stat().st_mtime if store.PATH.exists() else 0
    if m != _cache["mtime"]:
        _cache.update(mtime=m, ret=base.with_notes(store.approved_chunks()))
    return _cache["ret"]


class Ask(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    equipment_id: str
    revision: str | None = None
    loto_ticket: str | None = Field(default=None, max_length=100)  # from POST /loto/confirm; a bare "confirmed" flag from the client is not accepted
    unit: str | None = Field(default=None, max_length=40)  # the machine number: its registered part models are checked against the answer
    defer: bool = False  # True: answer at once with the manual's own text, Turkish follows via GET /ask/{job}


class Login(BaseModel):
    username: str
    password: str


class NewNote(BaseModel):  # the author comes from the session, never from the request body
    equipment_id: str
    revision: str
    summary: str = Field(min_length=3, max_length=2000)
    loto_steps: list[str] = Field(default=[], max_length=20)


class NewDraft(BaseModel):  # the creator comes from the session
    name: str = Field(min_length=3, max_length=60)
    members: list[str] = Field(default=[], max_length=20)


class NewUnitPart(BaseModel):  # the author comes from the session
    equipment_id: str
    unit_no: str = Field(min_length=2, max_length=40)
    part: str
    model: str = Field(min_length=2, max_length=60)
    label: str = Field(default="", max_length=60)  # which one: "sol alt vida"
    note: str = Field(default="", max_length=300)


class Review(BaseModel):  # the reviewer comes from the session, never from the request body
    decision: str


def user(authorization: str | None = Header(None)):
    u = users.whoami((authorization or "").removeprefix("Bearer ").strip())
    if not u:
        raise HTTPException(401, "login required")
    return u


def engineer(u=Depends(user)):
    if u["role"] != "engineer":
        raise HTTPException(403, "engineer role required")
    return u


@app.post("/login")
def login(l: Login):
    try:
        token = users.login(l.username, l.password)
    except PermissionError as e:
        pipeline.audit({"event": "login_failed", "username": l.username, "reason": str(e)})
        raise HTTPException(429 if str(e) == "locked" else 401, "too many attempts, wait 5 minutes" if str(e) == "locked" else "invalid username or password")
    u = users.whoami(token)
    pipeline.audit({"event": "login", "username": u["username"], "role": u["role"]})
    return {"token": token, **u}


@app.post("/logout")
def logout(authorization: str | None = Header(None), u=Depends(user)):
    users.logout((authorization or "").removeprefix("Bearer ").strip())
    return {"ok": True}


@app.get("/me")
def me(u=Depends(user)):
    return u


@app.get("/health")
def health():
    return {"chunks": len(current().chunks), "vectors": base.vecs is not None, "network_isolated": pipeline.network_isolated(), "warm": warm.progress}


@app.get("/meta")
def meta(u=Depends(user)):
    """Machines and manual revisions the index holds, newest first: the UI offers these instead of free text."""
    seen = {}
    for c in base.chunks:
        if c["source_type"] == "manual" and c["status"] == "active":
            seen[(c["equipment_id"], c["revision"])] = c["effective_date"]
    rows = [{"equipment_id": e, "name": EQUIP.get(e, {}).get("name", e), "examples": EQUIP.get(e, {}).get("examples", []),
             "revision": r, "effective_date": d} for (e, r), d in seen.items()]
    rows = sorted(rows, key=lambda x: x["effective_date"], reverse=True)
    # machines whose manual is still being written: they answer only from approved sections
    return rows + [{"equipment_id": p["equipment_id"], "name": p["name"] + " (kılavuz çalışması)", "examples": [], "revision": drafts.REVISION,
                    "effective_date": p["created_at"][:10]} for p in drafts.list_projects()]


_last_ask = [0.0]


def busy():
    """A question came in lately, or a deferred translation is still running: the cache warm-up waits."""
    return time.time() - _last_ask[0] < warm.IDLE or any(not j["done"] for j in list(_jobs.values()))  # list(): /ask adds and drops jobs from another thread


@app.on_event("startup")
def start_warmup():
    """Fill the translation cache in the background (WARM_CACHE=0 turns it off). Answers are unchanged; repeated codes just come back faster."""
    if os.getenv("WARM_CACHE", "1") != "0" and base.vecs is not None:
        eqs = sorted({c["equipment_id"] for c in base.chunks if c["source_type"] == "manual"})
        warm.start(lambda: base, eqs, ollama.translate_row, busy, lang_of=manual_lang, prof_of=PROFILES.get, translate_of=lambda eq: ollama.translate,
                   questions_of=lambda eq: EQUIP.get(eq, {}).get("examples", []))


_jobs = {}  # job id -> {"user", "ts", "done", "result" | "error"}; in memory only, a job older than 30 min is dropped
_JOB_TTL = 1800


def _run(a, u, **kw):
    return pipeline.run(a.query, a.equipment_id, current(), a.revision, loto_ticket.valid(a.loto_ticket, u["username"], a.equipment_id, a.query), ollama.translate, user=u["username"],
                        tr_row=ollama.translate_row, lang=manual_lang(a.equipment_id), prof=PROFILES.get(a.equipment_id),
                        unit_parts=units.lookup(a.equipment_id, a.unit) if a.unit else None, **kw)


def _finish(job, a, u):
    token = trans.LIVE.set(_jobs[job]["live"])  # the verified lines are readable through GET /ask/{job} while the rest is still being translated
    try:
        _jobs[job].update(result=_run(a, u), done=True)
    except Exception as e:  # the answer the user already sees stays valid; only its Turkish is missing
        _jobs[job].update(error=type(e).__name__, done=True)
    finally:
        trans.LIVE.reset(token)


@app.post("/ask")
def ask(a: Ask, u=Depends(user)):
    _last_ask[0] = time.time()
    if not a.defer:
        return _run(a, u)
    out = _run(a, u, quick=True)
    if out["translation"] == "pending":
        now = time.time()
        for k in [k for k, j in _jobs.items() if now - j["ts"] > _JOB_TTL]:
            del _jobs[k]
        out["job"] = job = uuid.uuid4().hex
        _jobs[job] = {"user": u["username"], "ts": now, "done": False, "live": trans.Live()}
        threading.Thread(target=_finish, args=(job, a, u), daemon=True).start()
    return out


@app.get("/ask/{job}")
def ask_result(job: str, u=Depends(user)):
    j = _jobs.get(job)
    if not j or j["user"] != u["username"]:
        raise HTTPException(404, "unknown job")
    return {**{k: v for k, v in j.items() if k not in ("user", "ts", "live")}, "lines": j["live"].ordered(), "items": j["live"].items()}


class LotoConfirm(BaseModel):
    equipment_id: str
    query: str = Field(min_length=1, max_length=1000)


@app.post("/loto/confirm")
def loto_confirm(c: LotoConfirm, u=Depends(user)):
    """The technician states that the energy is isolated (LOTO applied). Audited; the returned ticket opens the gate for this question for 10 minutes."""
    if not any(x["equipment_id"] == c.equipment_id for x in base.chunks):
        raise HTTPException(400, "unknown equipment")
    pipeline.audit({"event": "loto_confirm", "user": u["username"], "equipment_id": c.equipment_id, "query": c.query})
    return {"ticket": loto_ticket.issue(u["username"], c.equipment_id, c.query), "ttl": loto_ticket.TTL}


class Text(BaseModel):
    text: str


@app.post("/translate")
def translate(t: Text, u=Depends(user)):
    """Any language -> Turkish. Every line is checked against its source; a line that fails stays in the source language, marked."""
    if not t.text.strip() or len(t.text) > 6000:
        raise HTTPException(400, "text must be 1-6000 characters")
    out = trans.translate_text(t.text, ollama.translate_row)
    pipeline.audit({"event": "translate", "user": u["username"], "lang": out["lang"], "chars": len(t.text), "failed_lines": len(out["failed"])})
    return out


@app.post("/notes")
def new_note(n: NewNote, u=Depends(user)):
    project = drafts.get(n.equipment_id)
    if project:
        if n.revision != drafts.REVISION:
            raise HTTPException(400, "unknown equipment/revision")
        if not drafts.may_add(project, u["username"]):
            raise HTTPException(403, "not_assigned")  # only the project's creator and named people add sections
    elif not any(c["equipment_id"] == n.equipment_id and c["revision"] == n.revision and c["source_type"] == "manual" for c in base.chunks):
        raise HTTPException(400, "unknown equipment/revision")  # a typo'd revision would make the note unreachable
    note = store.submit(n.equipment_id, n.revision, u["username"], u["role"], n.summary, n.loto_steps)
    pipeline.audit({"event": "note_submitted", "note_id": note["note_id"], "author_id": u["username"]})
    return note


@app.get("/notes")
def notes(status: str | None = None, u=Depends(user)):
    return [n for n in store.list_notes(status) if u["role"] == "engineer" or n["author_id"] == u["username"]]


@app.post("/drafts")
def new_draft(d: NewDraft, u=Depends(engineer)):
    try:
        p = drafts.create(d.name, u["username"], d.members)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pipeline.audit({"event": "draft_created", "equipment_id": p["equipment_id"], "created_by": u["username"], "members": p["members"]})
    return p


@app.get("/drafts")
def draft_list(u=Depends(user)):
    return [p for p in drafts.list_projects() if u["role"] == "engineer" or drafts.may_add(p, u["username"])]


@app.post("/notes/{note_id}/review")
def review(note_id: str, r: Review, u=Depends(engineer)):
    try:
        note = store.review(note_id, u["username"], r.decision)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pipeline.audit({"event": "note_" + note["status"], "note_id": note_id, "reviewer_id": u["username"]})
    return note


@app.get("/parts")
def part_kinds(u=Depends(user)):
    return {k: label for k, (label, _) in parts.PARTS.items()}


@app.get("/units")
def unit_list(equipment_id: str | None = None, status: str | None = None, u=Depends(user)):
    """Machine numbers and their registered part models (no equipment_id: every machine). A technician sees approved entries and his own."""
    return [r for r in units.list_records(equipment_id, status) if u["role"] == "engineer" or r["status"] == "approved" or r["author_id"] == u["username"]]


@app.get("/units/numbers")
def unit_numbers(equipment_id: str, u=Depends(user)):
    return units.unit_numbers(equipment_id)


@app.post("/units")
def unit_register(n: NewUnitPart, u=Depends(user)):
    if n.part not in parts.PARTS:
        raise HTTPException(400, "unknown part kind")
    if n.equipment_id not in EQUIP and not any(c["equipment_id"] == n.equipment_id for c in base.chunks):
        raise HTTPException(400, "unknown equipment")
    try:
        rec = units.submit(n.equipment_id, n.unit_no, n.part, n.model, u["username"], u["role"], n.label, n.note)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pipeline.audit({"event": "unit_part_" + rec["status"], "rec_id": rec["rec_id"], "equipment_id": rec["equipment_id"], "unit_no": rec["unit_no"],
                    "part": rec["part"], "label": rec["label"], "model": rec["model"], "note": rec["note"], "author_id": u["username"]})
    return rec


@app.post("/units/{rec_id}/review")
def unit_review(rec_id: str, r: Review, u=Depends(engineer)):
    try:
        rec = units.review(rec_id, u["username"], r.decision)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pipeline.audit({"event": "unit_part_" + rec["status"], "rec_id": rec_id, "reviewer_id": u["username"]})
    return rec


@app.get("/page/{doc_id}/{page}")
def page(doc_id: str, page: int, u=Depends(user)):
    if not re.fullmatch(r"[\w.-]+", doc_id):
        raise HTTPException(400, "bad doc_id")
    f = INDEX / "pages" / f"{doc_id}_p{page}.png"
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f)
