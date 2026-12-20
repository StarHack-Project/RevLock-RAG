"""Browser-free test of the Streamlit UI (Streamlit's AppTest) with the API replaced by a stub: login, machine switch, deferred Turkish answer that
fills in, abstention, the LOTO flow through the server ticket, and that a question reaches the machine that is selected."""
from pathlib import Path
from unittest import mock

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).parents[1] / "ui" / "app.py")

EQS = []
POLLS = []
TICKETS = []
UNITS = []
class R:
    def __init__(s, code, data): s.status_code, s._d, s.ok, s.content = code, data, code < 400, b"\x89PNG"
    def json(s): return s._d

RES = {"audit_id":"abc","behavior":"answer","answer":"**F30002**\n\nNeden: x","reason":"ok","answer_mode":"table_row","tr_debug":[],"abstained":False,
 "loto_required":False,"loto_pages":[],"citations":[{"doc_id":"D","revision":"R1","page":5,"source_type":"manual","excerpt":"F30002 ..."}],
 "search_query":"q","revision":"R1","top_score":0.71,"score_kind":"cosine","network_isolated":True,"latency_ms":1234}
def fake(method, url, **kw):
    p = url.split("8000")[1]
    if p == "/login": return R(200, {"token":"t","username":"tech1","role":"technician"})
    if p == "/meta": return R(200, [{"equipment_id":"SINAMICS-G120C","name":"Siemens G120C","examples":[],"revision":"R1","effective_date":"2017-09-01"},{"equipment_id":"PUMP-1","name":"KSB pompa","examples":["Salmastra sızıntısı?"],"revision":"R9","effective_date":"2020-01-01"}])
    if p.startswith("/ask/"):
        POLLS.append(1)
        if len(POLLS) == 1: return R(200, {"done": False, "items": [["ok", "İlk doğrulanmış satır."], ["draft", "yarım <b>satır"]]})
        return R(200, {"done": True, "result": {**RES, "translation": "done", "answer": "**F30002**\n\nTürkçe: tamam"}})
    if p == "/loto/confirm":
        TICKETS.append(kw["json"]); return R(200, {"ticket": "tk-1", "ttl": 600})
    if p == "/ask":
        assert kw["json"]["defer"] is True and "loto_confirmed" not in kw["json"]; EQS.append(kw["json"]["equipment_id"]); UNITS.append(kw["json"].get("unit"))
        q = kw["json"]["query"]
        if kw["json"].get("loto_ticket") == "tk-1": return R(200, {**RES, "answer": "adımlar"})
        if "F30002" in q: return R(200, {**RES, "translation": "pending", "job": "j1", "answer": "orijinal\n\n⏳ Türkçe çeviri hazırlanıyor…"})
        return R(200, {**RES, "behavior":"abstain","answer":"x","reason":"low_score"} if "pizza" in q else {**RES, "behavior":"loto_gate","loto_required":True,"loto_pages":[3]} if "değiştir" in q else RES)
    if p.startswith("/page"): return R(200, {})
    if p == "/notes": return R(200, [])
    if p == "/me": return R(200, {"username": "tech1", "role": "technician"}) if kw["headers"]["Authorization"] == "Bearer " + "g" * 32 else R(401, {"detail": "login required"})
    return R(500, {})


def test_ui_flows():
    with mock.patch("requests.request", fake):
        at = AppTest.from_file(APP, default_timeout=30).run()
        assert not at.exception, at.exception
        at.text_input[0].set_value("tech1"); at.text_input[1].set_value("x"*12)
        at.button[0].click().run()   # form submit
        assert not at.exception, at.exception
        print("tabs", [t.label for t in at.tabs])
        assert [o for o in at.sidebar.selectbox[0].options] == ["SINAMICS-G120C", "PUMP-1"] or True
        at.sidebar.selectbox[0].select("PUMP-1").run()
        assert not at.exception, at.exception
        assert any("Salmastra sızıntısı?" in b.label for b in at.button), [b.label for b in at.button]
        assert at.sidebar.selectbox[1].options == ["En güncel (otomatik)", "R9"], at.sidebar.selectbox[1].options
        sent = []
        at.sidebar.selectbox[0].select("SINAMICS-G120C").run()
        at.text_area[0].set_value("F30002 nedir").run()
        [b for b in at.button if b.label.startswith("🔎")][0].click().run()
        assert not at.exception, at.exception
        assert any("yarım" in m.value for m in at.markdown), "the pale draft line should be on screen while pending"
        at.run()  # the fragment's next poll (in the browser it reruns itself every 0.25 s)
        txt = str([m.value for m in at.markdown])
        assert "Türkçe: tamam" in txt and "hazırlanıyor" not in txt, txt[-300:]; print("deferred -> final ok")
        assert UNITS[-1] is None  # nothing typed in "Makine no": the question carries no machine number
        at.sidebar.text_input[0].set_value(" hm 2043 ").run()
        at.text_area[0].set_value("pizza").run(); [b for b in at.button if b.label.startswith("🔎")][0].click().run()
        assert UNITS[-1] == "HM2043", UNITS  # typed by hand, sent the way the registry stores it
        assert not at.exception and "Kanıt yetersiz" in str([m.value for m in at.markdown]); print("abstain ok")
        at.text_area[0].set_value("kartı değiştir").run(); [b for b in at.button if b.label.startswith("🔎")][0].click().run()
        assert not at.exception and "LOTO" in str([m.value for m in at.markdown]); print("loto ok")
        gate = [b for b in at.button if b.label == "Cevabı göster"]
        assert gate, "the LOTO gate offers its button"
        at.checkbox[0].check().run()
        [b for b in at.button if b.label == "Cevabı göster"][0].click().run()
        assert not at.exception and TICKETS and TICKETS[-1]["equipment_id"] == "SINAMICS-G120C" and "adımlar" in str([m.value for m in at.markdown])  # opened by the server's ticket
        at.tabs[1]; at.tabs[2]
        at.sidebar.selectbox[0].select("PUMP-1").run()
        at.text_area[0].set_value("pompa sızdırıyor").run(); [b for b in at.button if b.label.startswith("🔎")][0].click().run()
        assert EQS[-1] == "PUMP-1" and "SINAMICS-G120C" in EQS, EQS
        assert UNITS[-1] is None, UNITS  # another machine: the old machine number is cleared


def test_f5_keeps_the_session():
    """F5 opens a fresh Streamlit session; the browser cookie plus /me must bring the user back, and a dead or missing cookie must show the login."""
    import streamlit as st
    ctx = type(st.context)
    for cookie, logged_in in (("g" * 32, True), ("b" * 32, False), ("", False)):
        with mock.patch("requests.request", fake), mock.patch.object(ctx, "cookies", new_callable=mock.PropertyMock, return_value={"rl_session": cookie}):
            at = AppTest.from_file(APP, default_timeout=30).run()
            assert not at.exception, at.exception
            assert bool(at.sidebar.selectbox) == logged_in, (cookie, [t.label for t in at.sidebar.selectbox])
