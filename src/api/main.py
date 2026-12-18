"""FastAPI service. Run from the repo root:  uvicorn main:app --app-dir src/api --host 127.0.0.1 --port 8000"""
import os
import re
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parents[1] / "quarantine"))
import ollama
import pipeline
import retrieval
import store

INDEX = Path(os.getenv("INDEX_DIR", "data/index"))
base = retrieval.load(INDEX, embed_fn=ollama.embed)
_cache = {"mtime": None, "ret": base}
app = FastAPI(title="RevLock RAG")


def current():
    """Manual chunks + approved notes. Rebuilt only when the notes file changed."""
    m = store.PATH.stat().st_mtime if store.PATH.exists() else 0
    if m != _cache["mtime"]:
        _cache.update(mtime=m, ret=base.with_notes(store.approved_chunks()))
    return _cache["ret"]


class Ask(BaseModel):
    query: str
    equipment_id: str
    revision: str | None = None
    loto_confirmed: bool = False


class NewNote(BaseModel):
    equipment_id: str
    revision: str
    author_id: str
    author_role: str
    summary: str
    loto_steps: list[str] = []


class Review(BaseModel):
    reviewer_id: str
    decision: str


@app.get("/health")
def health():
    return {"chunks": len(current().chunks), "vectors": base.vecs is not None, "network_isolated": pipeline.network_isolated()}


@app.post("/ask")
def ask(a: Ask):
    return pipeline.run(a.query, a.equipment_id, current(), ollama.llm, a.revision, a.loto_confirmed, ollama.translate)


@app.post("/notes")
def new_note(n: NewNote):
    if not any(c["equipment_id"] == n.equipment_id and c["revision"] == n.revision and c["source_type"] == "manual" for c in base.chunks):
        raise HTTPException(400, "unknown equipment/revision")  # a typo'd revision would make the note unreachable
    note = store.submit(**n.model_dump())
    pipeline.audit({"event": "note_submitted", "note_id": note["note_id"], "author_id": n.author_id})
    return note


@app.get("/notes")
def notes(status: str | None = None):
    return store.list_notes(status)


@app.post("/notes/{note_id}/review")
def review(note_id: str, r: Review):
    try:
        note = store.review(note_id, r.reviewer_id, r.decision)
    except ValueError as e:
        raise HTTPException(400, str(e))
    pipeline.audit({"event": "note_" + note["status"], "note_id": note_id, "reviewer_id": r.reviewer_id})
    return note


@app.get("/page/{doc_id}/{page}")
def page(doc_id: str, page: int):
    if not re.fullmatch(r"[\w.-]+", doc_id):
        raise HTTPException(400, "bad doc_id")
    f = INDEX / "pages" / f"{doc_id}_p{page}.png"
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f)
