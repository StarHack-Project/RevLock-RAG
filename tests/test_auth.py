import importlib
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
for sub in ("auth", "quarantine", "api", "guardrails"):
    sys.path.insert(0, str(ROOT / "src" / sub))
import make_cert  # noqa: E402,F401
import users  # noqa: E402

PW = "correct-horse-1"


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(users, "PATH", tmp_path / "users.json")
    monkeypatch.setattr(users, "STATE", tmp_path / "state.json")


def test_password_is_hashed_and_login_works():
    users.add_user("tech1", "technician", PW)
    assert PW not in users.PATH.read_text()
    tok = users.login("tech1", PW)
    assert users.whoami(tok) == {"username": "tech1", "role": "technician"}
    users.logout(tok)
    assert users.whoami(tok) is None


def test_bad_inputs_rejected():
    for args in (("Tech1", "technician", PW), ("tech1", "admin", PW), ("tech1", "technician", "short"), ("tech1", "technician", "my-tech1-password")):
        with pytest.raises(ValueError):
            users.add_user(*args)
    users.add_user("tech1", "technician", PW)
    with pytest.raises(ValueError, match="exists"):
        users.add_user("tech1", "engineer", PW)


def test_wrong_password_and_unknown_user_look_the_same():
    users.add_user("tech1", "technician", PW)
    for name, pw in (("tech1", "wrong-password"), ("nobody", PW)):
        with pytest.raises(PermissionError, match="invalid"):
            users.login(name, pw)


def test_lockout_after_five_failures_even_for_the_right_password(monkeypatch):
    users.add_user("tech1", "technician", PW)
    for _ in range(users.MAX_FAILS):
        with pytest.raises(PermissionError, match="invalid"):
            users.login("tech1", "wrong-password")
    with pytest.raises(PermissionError, match="locked"):
        users.login("tech1", PW)
    real = time.time()
    monkeypatch.setattr(users.time, "time", lambda: real + users.LOCK_SECONDS + 1)
    assert users.login("tech1", PW)


def test_state_file_holds_no_usable_token_and_survives_a_restart():
    users.add_user("tech1", "technician", PW)
    tok = users.login("tech1", PW)
    assert tok not in users.STATE.read_text()  # only the sha256 of the token is stored
    # a restart loses nothing: all state is read from the files on every call
    assert users.whoami(tok)["username"] == "tech1"


def test_lockout_survives_a_restart():
    users.add_user("tech1", "technician", PW)
    for _ in range(users.MAX_FAILS):
        with pytest.raises(PermissionError):
            users.login("tech1", "wrong-password")
    assert json.loads(users.STATE.read_text())["fails"]["tech1"][0] == users.MAX_FAILS
    with pytest.raises(PermissionError, match="locked"):
        users.login("tech1", PW)
    users.unlock("tech1")
    assert users.login("tech1", PW)


def test_password_change_and_removal_end_open_sessions():
    users.add_user("tech1", "technician", PW)
    users.add_user("tech2", "technician", PW)
    t1, t2 = users.login("tech1", PW), users.login("tech2", PW)
    users.set_password("tech1", "another-long-pass-9")
    assert users.whoami(t1) is None and users.whoami(t2)
    with pytest.raises(PermissionError):
        users.login("tech1", PW)
    assert users.login("tech1", "another-long-pass-9")
    users.remove_user("tech2")
    assert users.whoami(t2) is None


def test_role_change_applies_to_open_sessions_at_once():
    users.add_user("eng1", "engineer", PW)
    tok = users.login("eng1", PW)
    users.set_role("eng1", "technician")
    assert users.whoami(tok)["role"] == "technician"
    with pytest.raises(ValueError):
        users.set_role("eng1", "admin")
    with pytest.raises(ValueError, match="unknown user"):
        users.set_role("ghost", "engineer")


def test_session_expires(monkeypatch):
    users.add_user("tech1", "technician", PW)
    tok = users.login("tech1", PW)
    real = time.time()
    monkeypatch.setattr(users.time, "time", lambda: real + users.SESSION_TTL + 1)
    assert users.whoami(tok) is None


@pytest.fixture
def api(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    chunk = {"text": "F30001 Overcurrent. Check the motor cable", "doc_id": "D", "equipment_id": "EQ1", "revision": "R1",
             "effective_date": "2017-09-01", "status": "active", "source_type": "manual", "page": 5, "error_codes": ["F30001"],
             "loto_required": False}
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
    users.add_user("tech1", "technician", PW)
    users.add_user("eng1", "engineer", PW)
    c = TestClient(main.app)

    def as_(name):
        return {"Authorization": "Bearer " + c.post("/login", json={"username": name, "password": PW}).json()["token"]}

    return c, as_


def test_everything_needs_a_login(api):
    c, _ = api
    assert c.post("/ask", json={"query": "F30001", "equipment_id": "EQ1"}).status_code == 401
    assert c.get("/notes").status_code == 401
    assert c.get("/page/D/5").status_code == 401
    assert c.post("/login", json={"username": "tech1", "password": "wrong-password"}).status_code == 401


def test_only_an_engineer_can_review_and_the_author_comes_from_the_session(api):
    c, as_ = api
    note = c.post("/notes", headers=as_("tech1"), json={"equipment_id": "EQ1", "revision": "R1", "summary": "F30001: kablo sıkıldı",
                                                         "author_id": "eng1"}).json()
    assert note["author_id"] == "tech1" and note["author_role"] == "technician"  # a spoofed author_id in the body is ignored
    url = f"/notes/{note['note_id']}/review"
    assert c.post(url, headers=as_("tech1"), json={"decision": "approved"}).status_code == 403
    assert c.post(url, headers=as_("eng1"), json={"decision": "approved"}).json()["reviewer_id"] == "eng1"


def test_an_engineer_can_not_approve_their_own_note(api):
    c, as_ = api
    note = c.post("/notes", headers=as_("eng1"), json={"equipment_id": "EQ1", "revision": "R1", "summary": "F30001 notu"}).json()
    r = c.post(f"/notes/{note['note_id']}/review", headers=as_("eng1"), json={"decision": "approved"})
    assert r.status_code == 400 and r.json()["detail"] == "self_review"


def test_a_technician_sees_only_their_own_notes_and_ask_is_audited_with_the_user(api, tmp_path):
    c, as_ = api
    c.post("/notes", headers=as_("tech1"), json={"equipment_id": "EQ1", "revision": "R1", "summary": "benim notum"})
    c.post("/notes", headers=as_("eng1"), json={"equipment_id": "EQ1", "revision": "R1", "summary": "mühendis notu"})
    assert len(c.get("/notes", headers=as_("tech1")).json()) == 1 and len(c.get("/notes", headers=as_("eng1")).json()) == 2
    c.post("/ask", headers=as_("tech1"), json={"query": "F30001", "equipment_id": "EQ1"})
    events = [json.loads(line) for line in (tmp_path / "audit.jsonl").read_text().splitlines()]
    assert [e["user"] for e in events if e["event"] == "ask"] == ["tech1"]


def test_cert_is_generated_offline_and_names_the_requested_hosts(tmp_path):
    from cryptography import x509
    import make_cert
    cert, key = make_cert.make(["192.168.1.20", "plant-pc"], out=tmp_path)
    c = x509.load_pem_x509_certificate(cert.read_bytes())
    names = [str(n.value) for n in c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value]
    assert {"localhost", "127.0.0.1", "192.168.1.20", "plant-pc"} <= set(names) and key.read_bytes().startswith(b"-----BEGIN PRIVATE KEY")


def test_server_refuses_to_open_to_the_network_without_tls():
    sys.path.insert(0, str(ROOT / "src"))
    import serve
    assert serve.check_bind("0.0.0.0", has_tls=False) and serve.check_bind("192.168.1.20", False)
    assert serve.check_bind("127.0.0.1", False) is None and serve.check_bind("0.0.0.0", True) is None


def test_translate_needs_a_login_and_a_sensible_text(api):
    c, as_ = api
    assert c.post("/translate", json={"text": "Check the line voltage."}).status_code == 401
    assert c.post("/translate", json={"text": "  "}, headers=as_("tech1")).status_code == 400
    assert c.post("/translate", json={"text": "x" * 6001}, headers=as_("tech1")).status_code == 400
    r = c.post("/translate", json={"text": "Check the line voltage before you switch on the inverter."}, headers=as_("tech1"))
    assert r.status_code == 200 and r.json()["lang"] == "en" and "çevrilemedi" in r.json()["turkish"]  # the stub model returns the English unchanged: refused, shown marked


def test_meta_lists_manual_revisions_and_inputs_are_bounded(api):
    c, as_ = api
    assert c.get("/meta").status_code == 401
    assert c.get("/meta", headers=as_("tech1")).json() == [{"equipment_id": "EQ1", "name": "EQ1", "examples": [], "revision": "R1", "effective_date": "2017-09-01"}]
    h = as_("tech1")
    assert c.post("/ask", headers=h, json={"query": "x" * 1001, "equipment_id": "EQ1"}).status_code == 422
    assert c.post("/ask", headers=h, json={"query": "", "equipment_id": "EQ1"}).status_code == 422
    assert c.post("/notes", headers=h, json={"equipment_id": "EQ1", "revision": "R1", "summary": "x" * 2001}).status_code == 422


def test_parallel_note_submissions_are_not_lost(api):
    from concurrent.futures import ThreadPoolExecutor
    c, as_ = api
    h = as_("tech1")
    body = {"equipment_id": "EQ1", "revision": "R1", "summary": "F30001: kablo sıkıldı"}
    with ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(lambda _: c.post("/notes", headers=h, json=body).status_code, range(24)))
    assert set(codes) == {200}
    assert len(c.get("/notes", headers=h).json()) == 24  # without the store lock, concurrent read-modify-write drops notes


def test_deferred_answer_is_instant_and_the_turkish_follows_in_a_job(api):
    import time
    c, as_ = api
    h = as_("tech1")
    body = {"query": "What does F30001 mean?", "equipment_id": "EQ1", "defer": True}
    quick = c.post("/ask", headers=h, json=body).json()
    assert quick["behavior"] == "answer" and quick["translation"] == "pending" and quick["job"]
    assert "Türkçe çeviri hazırlanıyor" in quick["answer"] and "Overcurrent" in quick["answer"]
    assert c.get(f"/ask/{quick['job']}", headers=as_("eng1")).status_code == 404  # a job belongs to the user who asked
    for _ in range(50):
        j = c.get(f"/ask/{quick['job']}", headers=h).json()
        if j["done"]:
            break
        time.sleep(0.05)
    assert j["done"] and j["result"]["translation"] == "done" and "hazırlanıyor" not in j["result"]["answer"]
    assert isinstance(j["lines"], list) and "live" not in j  # the verified lines so far; the stub model translates nothing here, so it may be empty
    full = c.post("/ask", headers=h, json={**body, "defer": False}).json()
    assert full["answer"] == j["result"]["answer"]  # the complete run gives exactly what the synchronous call gives
    # an abstention is final at once: no job, and it is audited
    no = c.post("/ask", headers=h, json={"query": "pizza recipe", "equipment_id": "EQ1", "defer": True}).json()
    assert no["behavior"] == "abstain" and no["translation"] == "done" and "job" not in no


def test_parallel_wrong_guesses_can_not_slip_past_the_lockout():
    from concurrent.futures import ThreadPoolExecutor
    users.add_user("tech1", "technician", PW)

    def guess(_):
        try:
            users.login("tech1", "wrong-password-xx")
        except PermissionError as e:
            return str(e)
    with ThreadPoolExecutor(20) as ex:
        res = list(ex.map(guess, range(20)))
    assert res.count("invalid") <= users.MAX_FAILS  # before: every in-flight guess got a full scrypt check


def test_the_loto_gate_opens_only_for_a_server_issued_ticket(api, monkeypatch):
    monkeypatch.setattr(__import__("pipeline"), "MIN_COVERAGE_BM25", 0.2)  # this one-chunk toy manual says nothing about "remove"
    c, as_ = api
    h = as_("tech1")
    q = "F30001 motor cable remove"
    body = {"query": q, "equipment_id": "EQ1"}
    assert c.post("/ask", headers=h, json=body).json()["behavior"] == "loto_gate"
    # the old client-side claim is ignored
    assert c.post("/ask", headers=h, json={**body, "loto_confirmed": True}).json()["behavior"] == "loto_gate"
    assert c.post("/ask", headers=h, json={**body, "loto_ticket": "forged"}).json()["behavior"] == "loto_gate"
    t = c.post("/loto/confirm", headers=h, json=body).json()["ticket"]
    assert c.post("/ask", headers=h, json={**body, "loto_ticket": t}).json()["behavior"] == "answer"
    assert c.post("/ask", headers=as_("eng1"), json={**body, "loto_ticket": t}).json()["behavior"] == "loto_gate"  # not transferable between users
    assert c.post("/ask", headers=h, json={**body, "query": "F30001 motor cable replace", "loto_ticket": t}).json()["behavior"] == "loto_gate"  # bound to the question
    assert c.post("/loto/confirm", json=body).status_code == 401
    assert c.post("/loto/confirm", headers=h, json={**body, "equipment_id": "NOPE"}).status_code == 400
    log = [json.loads(x) for x in Path(__import__("pipeline").AUDIT).read_text(encoding="utf-8").splitlines()]
    assert any(e["event"] == "loto_confirm" and e["user"] == "tech1" and e["equipment_id"] == "EQ1" for e in log)


def test_the_engineer_sees_pending_part_records_of_every_machine(api):
    c, as_ = api
    for eq in ("EQ1", "EQ2"):
        assert c.post("/units", headers=as_("tech1"), json={"equipment_id": eq, "unit_no": "13", "part": "screw", "model": "M4-2021"}).status_code in (200, 400)
    ok = c.post("/units", headers=as_("tech1"), json={"equipment_id": "EQ1", "unit_no": "13", "part": "screw", "model": "M4-2021"})
    assert ok.status_code == 200 and ok.json()["status"] == "pending_review"
    rows = c.get("/units", headers=as_("eng1"), params={"status": "pending_review"}).json()
    assert rows and all(r["status"] == "pending_review" for r in rows)
    assert c.post(f"/units/{ok.json()['rec_id']}/review", headers=as_("tech1"), json={"decision": "approved"}).status_code == 403
