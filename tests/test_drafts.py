"""Manual-writing projects: an engineer opens one, named people add sections, a second engineer approves, approved sections answer questions."""
import importlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
for sub in ("auth", "quarantine", "api", "guardrails"):
    sys.path.insert(0, str(ROOT / "src" / sub))
import drafts  # noqa: E402
import users  # noqa: E402

PW = "correct-horse-1"


@pytest.fixture
def api(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    monkeypatch.setattr(users, "PATH", tmp_path / "users.json")
    monkeypatch.setattr(users, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(drafts, "PATH", tmp_path / "projects.json")
    chunk = {"text": "F30001 Overcurrent. Check the motor cable", "doc_id": "D", "equipment_id": "EQ1", "revision": "R1",
             "effective_date": "2017-09-01", "status": "active", "source_type": "manual", "page": 5, "error_codes": ["F30001"], "loto_required": False}
    idx = tmp_path / "idx"
    idx.mkdir()
    (idx / "chunks.jsonl").write_text(json.dumps(chunk) + "\n", encoding="utf-8")
    monkeypatch.setenv("INDEX_DIR", str(idx))
    monkeypatch.setenv("NOTES_FILE", str(tmp_path / "notes.json"))
    monkeypatch.setenv("AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    sys.modules.pop("main", None)
    for mod in ("store", "pipeline"):
        importlib.reload(importlib.import_module(mod))
    main = importlib.import_module("main")
    monkeypatch.setattr(main.ollama, "translate_row", lambda text, lang="en": text)
    monkeypatch.setattr(main.ollama, "translate", lambda q: q)
    for name, role in (("tech1", "technician"), ("tech2", "technician"), ("eng1", "engineer"), ("eng2", "engineer")):
        users.add_user(name, role, PW)
    c = TestClient(main.app)

    def as_(name):
        return {"Authorization": "Bearer " + c.post("/login", json={"username": name, "password": PW}).json()["token"]}

    return c, as_


def test_only_an_engineer_opens_a_project_and_the_id_is_safe(api):
    c, as_ = api
    assert c.post("/drafts", headers=as_("tech1"), json={"name": "Kompresör KB-45", "members": []}).status_code == 403
    p = c.post("/drafts", headers=as_("eng1"), json={"name": "Kompresör KB-45 İ", "members": ["Tech1", "tech1", "eng1"]}).json()
    assert p["equipment_id"].startswith("TASLAK-KOMPRESOR-KB-45-I-") and p["members"] == ["tech1"] and p["created_by"] == "eng1"
    for bad in ({"name": "ab", "members": []}, {"name": "Geçerli ad", "members": ["bad name!"]}):
        assert c.post("/drafts", headers=as_("eng1"), json=bad).status_code in (400, 422)


def test_only_named_people_add_sections_and_they_wait_for_approval(api):
    c, as_ = api
    p = c.post("/drafts", headers=as_("eng1"), json={"name": "Kompresör KB-45", "members": ["tech1"]}).json()
    eq, body = p["equipment_id"], {"equipment_id": p["equipment_id"], "revision": "TASLAK", "summary": "Yağ seviyesi: gözetleme camının ortasında olmalı"}
    assert c.post("/notes", headers=as_("tech2"), json=body).status_code == 403  # not named
    assert c.post("/notes", headers=as_("tech1"), json={**body, "revision": "R1"}).status_code == 400  # a project has one revision
    note = c.post("/notes", headers=as_("tech1"), json=body).json()
    assert note["status"] == "pending_review"
    assert [x["equipment_id"] for x in c.get("/drafts", headers=as_("tech1")).json()] == [eq]
    assert c.get("/drafts", headers=as_("tech2")).json() == [] and len(c.get("/drafts", headers=as_("eng2")).json()) == 1
    # nobody can use the old route to write into a machine's real manual revision
    assert c.post("/notes", headers=as_("tech1"), json={"equipment_id": "EQ1", "revision": "TASLAK", "summary": "x y z"}).status_code == 400


def test_approved_sections_answer_questions_and_pending_ones_do_not(api):
    c, as_ = api
    p = c.post("/drafts", headers=as_("eng1"), json={"name": "Kompresör KB-45", "members": ["tech1"]}).json()
    eq = p["equipment_id"]
    assert eq in {m["equipment_id"] for m in c.get("/meta", headers=as_("tech2")).json()}
    ask = {"query": "yağ seviyesi nasıl kontrol edilir", "equipment_id": eq}
    assert c.post("/ask", headers=as_("tech2"), json=ask).json()["behavior"] == "abstain"  # nothing approved yet
    note = c.post("/notes", headers=as_("tech1"), json={"equipment_id": eq, "revision": "TASLAK", "summary": "Yağ seviyesi kontrolü: seviye gözetleme camının ortasında olmalı"}).json()
    assert c.post("/ask", headers=as_("tech2"), json=ask).json()["behavior"] == "abstain"  # pending is not evidence
    for title in ("Filtre değişimi: filtre her 500 saatte bir temizlenir", "Basınç ayarı: çalışma basıncı 8 bar olarak ayarlanır"):  # keyword search needs a few documents to score
        extra = c.post("/notes", headers=as_("tech1"), json={"equipment_id": eq, "revision": "TASLAK", "summary": title}).json()
        assert c.post(f"/notes/{extra['note_id']}/review", headers=as_("eng2"), json={"decision": "approved"}).status_code == 200
    assert c.post(f"/notes/{note['note_id']}/review", headers=as_("eng1"), json={"decision": "approved"}).status_code == 200  # the creator is not the author
    out = c.post("/ask", headers=as_("tech2"), json=ask).json()
    assert out["behavior"] == "answer" and out["answer_mode"] == "note" and "Taslak kılavuz bölümü" in out["answer"] and "gözetleme camının ortasında" in out["answer"]
    assert "Onaylı saha notu" not in out["answer"] and {x["source_type"] for x in out["citations"]} == {"approved_field_note"}
    # the real machine never answers from the draft machine's sections
    assert c.post("/ask", headers=as_("tech2"), json={"query": "yağ seviyesi nasıl kontrol edilir", "equipment_id": "EQ1"}).json()["behavior"] == "abstain"


def test_the_author_cannot_approve_their_own_section(api):
    c, as_ = api
    p = c.post("/drafts", headers=as_("eng1"), json={"name": "Pompa P-7", "members": []}).json()
    note = c.post("/notes", headers=as_("eng1"), json={"equipment_id": p["equipment_id"], "revision": "TASLAK", "summary": "Başlık: metin burada"}).json()
    r = c.post(f"/notes/{note['note_id']}/review", headers=as_("eng1"), json={"decision": "approved"})
    assert r.status_code == 400 and r.json()["detail"] == "self_review"
    assert c.post(f"/notes/{note['note_id']}/review", headers=as_("eng2"), json={"decision": "approved"}).status_code == 200
