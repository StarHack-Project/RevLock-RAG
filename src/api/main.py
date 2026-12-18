"""FastAPI service. Run from the repo root:  uvicorn main:app --app-dir src/api --host 127.0.0.1 --port 8000"""
import os
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import ollama
import pipeline
import retrieval

INDEX = Path(os.getenv("INDEX_DIR", "data/index"))
retriever = retrieval.load(INDEX, embed_fn=ollama.embed)
app = FastAPI(title="RevLock RAG")


class Ask(BaseModel):
    query: str
    equipment_id: str
    revision: str | None = None
    loto_confirmed: bool = False


@app.get("/health")
def health():
    return {"chunks": len(retriever.chunks), "vectors": retriever.vecs is not None, "network_isolated": pipeline.network_isolated()}


@app.post("/ask")
def ask(a: Ask):
    return pipeline.run(a.query, a.equipment_id, retriever, ollama.llm, a.revision, a.loto_confirmed, ollama.translate)


@app.get("/page/{doc_id}/{page}")
def page(doc_id: str, page: int):
    if not re.fullmatch(r"[\w.-]+", doc_id):
        raise HTTPException(400, "bad doc_id")
    f = INDEX / "pages" / f"{doc_id}_p{page}.png"
    if not f.exists():
        raise HTTPException(404)
    return FileResponse(f)
