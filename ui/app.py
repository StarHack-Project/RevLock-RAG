"""RevLock RAG arayüzü (Streamlit). Önce API'yi başlat:  python src/serve.py
Sonra:  streamlit run ui/app.py
Arayüz sadece yerel API ile konuşur; kural kararlarının hepsi API tarafındadır, burada karar verilmez.
"""
import base64
import os
from pathlib import Path

import requests
import streamlit as st

ROOT = Path(__file__).parents[1]
CERT = ROOT / "data" / "tls" / "cert.pem"
API = os.getenv("API_URL", ("https" if CERT.exists() else "http") + "://127.0.0.1:8000")
VERIFY = str(CERT) if API.startswith("https") and CERT.exists() else True  # kendi imzalı sertifikaya güven
EQUIPMENT = os.getenv("EQUIPMENT_ID", "SINAMICS-G120C")
SS = st.session_state

st.set_page_config(page_title="RevLock RAG", page_icon="🔒", layout="wide")


def call(method, path, **kw):
    h = {"Authorization": f"Bearer {SS.get('token', '')}"}
    try:
        r = requests.request(method, API + path, headers=h, timeout=180, verify=VERIFY, **kw)
    except requests.RequestException as e:
        st.error(f"API'ye ulaşılamadı ({API}). `python src/serve.py` çalışıyor mu? {type(e).__name__}")
        st.stop()
    if r.status_code == 401 and SS.get("token"):
        SS.pop("token", None)
        st.warning("Oturum bitti, tekrar giriş yap.")
        st.rerun()
    return r


def login_screen():
    st.title("🔒 RevLock RAG — Giriş")
    with st.form("login"):
        u = st.text_input("Kullanıcı adı")
        p = st.text_input("Parola", type="password")
        if st.form_submit_button("Giriş"):
            r = call("POST", "/login", json={"username": u, "password": p})
            if r.ok:
                SS.update(token=r.json()["token"], username=r.json()["username"], role=r.json()["role"])
                st.rerun()
            st.error(r.json().get("detail", "Giriş başarısız"))


def show_citations(res):
    for c in res["citations"]:
        tag = "📘 Kılavuz" if c["source_type"] == "manual" else "🛠️ Onaylı saha notu"
        st.markdown(f"**{tag}** · {c['doc_id']} · rev {c['revision']} · sayfa {c['page']}")
        with st.expander("Kılavuzdan alıntı (cevabın dayandığı metin)"):
            st.text(c["excerpt"])
    for i, c in enumerate(c for c in res["citations"] if c["source_type"] == "manual"):
        img = call("GET", f"/page/{c['doc_id']}/{c['page']}")
        if img.ok:  # base64 inline: Streamlit's media cache showed a broken image for the same bytes
            with st.expander(f"Kanıt sayfası {c['page']}", expanded=i == 0):
                st.markdown(f'<img style="width:100%" src="data:image/png;base64,{base64.b64encode(img.content).decode()}">', unsafe_allow_html=True)


def ask_screen():
    q = st.text_area("Soru", key="q", placeholder="Örn: F30002 hatası ne anlama geliyor?")
    rev = st.text_input("Revizyon (boşsa en güncel kılavuz revizyonu)", key="rev").strip() or None
    if st.button("Sor", type="primary") and q.strip():
        SS.last = {"query": q, "revision": rev}
        with st.spinner("Çalışıyor…"):
            SS.res = call("POST", "/ask", json={"query": q, "equipment_id": EQUIPMENT, "revision": rev}).json()
    res = SS.get("res")
    if not res:
        return
    st.caption(f"revizyon {res['revision']} · skor {res['top_score']} ({res['score_kind']}) · {res['latency_ms']} ms · kayıt {res['audit_id']}")
    if res["behavior"] == "abstain":
        st.error("⛔ Kanıt yetersiz — Mühendise Devret")
        st.caption(f"Neden: {res['reason']}")
    elif res["behavior"] == "loto_gate":
        where = f"Kılavuz sayfaları: {res['loto_pages']}" if res["loto_pages"] else "Soru, enerjili ekipmanda riskli bir işlem içeriyor (sök/değiştir/dokun)."
        st.warning(f"⚠️ Kilitleme/Etiketleme (LOTO) gerekli. {where}")
        ok = st.checkbox("Enerjiyi kestim, LOTO adımlarını uyguladım ve doğruladım")
        if st.button("Cevabı göster", disabled=not ok):
            with st.spinner("Çalışıyor…"):
                SS.res = call("POST", "/ask", json={"query": SS.last["query"], "equipment_id": EQUIPMENT,
                                                    "revision": SS.last["revision"], "loto_confirmed": True}).json()
            st.rerun()
    else:
        if res["loto_required"]:
            st.info("LOTO onaylandı.")
        st.markdown(res["answer"])
        st.caption("Bu cevap kılavuz tablosundan aynen alındı, yapay zekâ yorumu yok." if res.get("answer_mode") == "table_row" else "Bu cevabı yerel yapay zekâ yazdı: altındaki kılavuz alıntısıyla karşılaştır.")
        show_citations(res)
    st.caption("🔌 Ağ izole: " + ("evet" if res["network_isolated"] else "HAYIR — internet erişimi var"))


def note_screen():
    st.subheader("Saha notu gönder (karantinaya girer, mühendis onaylayana kadar aramaya girmez)")
    with st.form("note", clear_on_submit=True):
        rev = st.text_input("Revizyon", value=SS.get("note_rev", "09/2017-FW4.7SP9"))
        summary = st.text_area("Not")
        steps = st.text_area("LOTO adımları (her satıra bir adım; canlı ekipman işi anlatılıyorsa zorunlu)")
        if st.form_submit_button("Gönder"):
            r = call("POST", "/notes", json={"equipment_id": EQUIPMENT, "revision": rev, "summary": summary,
                                              "loto_steps": [s for s in steps.splitlines() if s.strip()]})
            st.success(f"Gönderildi: {r.json()['note_id']} (pending_review)") if r.ok else st.error(r.json().get("detail"))
    st.subheader("Notlarım" if SS.role != "engineer" else "Tüm notlar")
    for n in call("GET", "/notes").json():
        st.markdown(f"`{n['note_id']}` · **{n['status']}** · {n['author_id']} · rev {n['revision']}\n\n{n['summary']}")


def review_screen():
    st.subheader("Bekleyen notlar")
    pending = call("GET", "/notes", params={"status": "pending_review"}).json()
    if not pending:
        st.info("Bekleyen not yok.")
    for n in pending:
        with st.container(border=True):
            st.markdown(f"`{n['note_id']}` · yazar **{n['author_id']}** ({n['author_role']}) · rev {n['revision']}")
            st.write(n["summary"])
            if n["loto_steps"]:
                st.markdown("LOTO adımları:\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(n["loto_steps"], 1)))
            a, b = st.columns(2)
            for col, label, dec in ((a, "✅ Onayla", "approved"), (b, "❌ Reddet", "rejected")):
                if col.button(label, key=f"{dec}{n['note_id']}"):
                    r = call("POST", f"/notes/{n['note_id']}/review", json={"decision": dec})
                    st.toast("Kaydedildi") if r.ok else st.error(r.json().get("detail"))
                    st.rerun()


if "token" not in SS:
    login_screen()
    st.stop()

with st.sidebar:
    st.markdown(f"**{SS.username}** · {SS.role}")
    st.caption(f"Ekipman: {EQUIPMENT}")
    if st.button("Çıkış"):
        call("POST", "/logout")
        SS.clear()
        st.rerun()

tabs = ["Soru sor", "Saha notu"] + (["Not onayı"] if SS.role == "engineer" else [])
for t, fn in zip(st.tabs(tabs), (ask_screen, note_screen, review_screen)):
    with t:
        fn()
