"""RevLock RAG arayüzü (Streamlit). Önce API'yi başlat:  python src/serve.py
Sonra:  streamlit run ui/app.py
Arayüz sadece yerel API ile konuşur; kural kararlarının hepsi API tarafındadır, burada karar verilmez.
"""
import base64
import os
import re
import time
from pathlib import Path

import requests
import streamlit as st

ROOT = Path(__file__).parents[1]
CERT = ROOT / "data" / "tls" / "cert.pem"
API = os.getenv("API_URL", ("https" if CERT.exists() else "http") + "://127.0.0.1:8000")
VERIFY = str(CERT) if API.startswith("https") and CERT.exists() else True  # kendi imzalı sertifikaya güven
DEFAULT_EQ = os.getenv("EQUIPMENT_ID", "SINAMICS-G120C")  # which machine is preselected
LATEST = "En güncel (otomatik)"
PENDING_TEXT = "⏳ Türkçe çeviri hazırlanıyor…"  # same text the API puts into a pending answer
SS = st.session_state

st.set_page_config(page_title="RevLock RAG", page_icon="🔒", layout="wide", initial_sidebar_state="expanded")

CSS = """
<style>
#MainMenu, footer {visibility: hidden;}
.block-container {padding-top: 4rem; max-width: 1180px;}
.rl-hero {display:flex; align-items:center; gap:.9rem; padding:1.1rem 1.4rem; margin-bottom:1.1rem; border-radius:16px;
  background: linear-gradient(120deg,#0f2b46 0%,#14507a 55%,#1b7f9e 100%); color:#fff;}
.rl-hero .ico {font-size:2rem; line-height:1;}
.rl-hero h1 {margin:0; padding:0; font-size:1.45rem; font-weight:700; color:#fff;}
.rl-hero p {margin:.15rem 0 0 0; font-size:.88rem; opacity:.85;}
.rl-chip {display:inline-block; padding:.12rem .65rem; margin:0 .35rem .35rem 0; border-radius:999px; font-size:.78rem; font-weight:600;
  border:1px solid rgba(128,128,128,.35); background: rgba(128,128,128,.10);}
.rl-ok {background:#e3f6ea; color:#14663a; border-color:#9fd9b6;}
.rl-warn {background:#fff3d6; color:#8a5a00; border-color:#f0cf85;}
.rl-bad {background:#fde4e4; color:#9b1c1c; border-color:#f1a9a9;}
.rl-info {background:#e1effb; color:#0f4c81; border-color:#a6cdee;}
.rl-banner {padding:.9rem 1.1rem; border-radius:12px; margin:.4rem 0 .8rem 0; font-weight:600; border-left:6px solid;}
.rl-banner small {display:block; font-weight:400; opacity:.85; margin-top:.2rem;}
.rl-banner.ok {background:#eaf7ef; border-color:#2e9e5b; color:#14532d;}
.rl-banner.warn {background:#fff6e0; border-color:#e0a100; color:#7a4e00;}
.rl-banner.bad {background:#fdeaea; border-color:#d33; color:#7f1d1d;}
.rl-note {font-size:.82rem; opacity:.75;}
div[data-testid="stMetric"] {background: rgba(128,128,128,.08); padding:.55rem .8rem; border-radius:10px;}
div[data-testid="stMetricValue"] {font-size:1.15rem;}
.stButton>button {border-radius:10px;}
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

GENERIC_EXAMPLES = ["Bu makinede hata kodu verirse ne yapmalıyım?", "Periyodik bakım adımları nelerdir?", "Teknik özellikler nelerdir?",
            "Güvenlik uyarıları nelerdir?"]


def chip(text, kind=""):
    return f'<span class="rl-chip rl-{kind}">{text}</span>'


def banner(kind, title, detail=""):
    st.markdown(f'<div class="rl-banner {kind}">{title}' + (f"<small>{detail}</small>" if detail else "") + "</div>", unsafe_allow_html=True)


def hero(sub="Makineni seç, sorunu sor: cevap kılavuzun kendi sözleriyle, kanıtıyla birlikte."):
    st.markdown(f'<div class="rl-hero"><div class="ico">🔒</div><div><h1>RevLock RAG</h1><p>{sub}</p></div></div>', unsafe_allow_html=True)


def call(method, path, **kw):
    h = {"Authorization": f"Bearer {SS.get('token', '')}"}
    try:
        r = requests.request(method, API + path, headers=h, timeout=kw.pop("timeout", 180), verify=VERIFY, **kw)
    except requests.Timeout:
        st.error("İstek zaman aşımına uğradı: çeviri/arama beklenenden uzun sürdü. Metni kısaltıp tekrar dene; Ollama çalışıyor mu kontrol et.")
        st.stop()
    except requests.RequestException as e:
        st.error(f"API'ye ulaşılamadı ({API}). `python src/serve.py` çalışıyor mu? ({type(e).__name__})")
        st.stop()
    if r.status_code == 401 and SS.get("token"):
        SS.pop("token", None)
        st.warning("Oturum bitti, tekrar giriş yap.")
        st.rerun()
    return r


def body(r):
    """Cevabın JSON gövdesi; sunucu hata sayfası dönerse boş sözlük (arayüz çökmesin)."""
    try:
        return r.json()
    except ValueError:
        return {}


def detail(r, default="Beklenmeyen hata"):
    d = body(r).get("detail", default) if r.status_code != 422 else "Girdi geçersiz: boş ya da çok uzun olabilir."
    return d if isinstance(d, str) else default


@st.cache_data(ttl=600, show_spinner=False)
def meta(token):
    r = call("GET", "/meta")
    return body(r) if r.ok and isinstance(body(r), list) else []


def machines():
    """{equipment_id: name} of every machine in the index."""
    return {m["equipment_id"]: m["name"] for m in meta(SS.token)}


def equipment():
    return SS.get("eq") or DEFAULT_EQ


def revisions():
    return [m["revision"] for m in meta(SS.token) if m["equipment_id"] == equipment()]


def examples():
    own = next((m["examples"] for m in meta(SS.token) if m["equipment_id"] == equipment() and m.get("examples")), None)
    return own or GENERIC_EXAMPLES


def switch_machine():
    """Another machine: the old answer and revision belong to the previous one."""
    for k in ("res", "last", "rev_choice", "q", "live", "typed"):
        SS.pop(k, None)


@st.cache_data(ttl=3600, max_entries=64, show_spinner=False)
def page_png(token, doc_id, page):
    r = call("GET", f"/page/{doc_id}/{page}")
    return r.content if r.ok else None


def login_screen():
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid:
        hero("Devam etmek için giriş yap")
        with st.form("login"):
            u = st.text_input("Kullanıcı adı")
            p = st.text_input("Parola", type="password")
            if st.form_submit_button("Giriş yap", type="primary", use_container_width=True):
                r = call("POST", "/login", json={"username": u, "password": p})
                if r.ok:
                    SS.update(token=body(r)["token"], username=body(r)["username"], role=body(r)["role"])
                    st.rerun()
                st.error({401: "Kullanıcı adı veya parola hatalı.", 429: "Çok fazla hatalı deneme: 5 dakika bekle."}.get(r.status_code, detail(r, "Giriş başarısız")))
        st.markdown('<p class="rl-note">Bu sistem internetsiz çalışır; her soru denetim kaydına yazılır.</p>', unsafe_allow_html=True)


def show_citations(res):
    cites = [c for c in res["citations"] if c["source_type"] == "manual"]
    notes = [c for c in res["citations"] if c["source_type"] != "manual"]
    if cites:
        st.markdown("**Kaynak:** " + " ".join(chip(f"📘 Kılavuz · sayfa {c['page']}", "info") for c in cites), unsafe_allow_html=True)
    if notes:
        st.markdown(chip("🛠️ Onaylı saha notu (kılavuz değildir)", "warn"), unsafe_allow_html=True)
    for i, c in enumerate(cites):
        png = page_png(SS.token, c["doc_id"], c["page"])
        if png:  # base64 inline: Streamlit's media cache showed a broken image for the same bytes
            with st.expander(f"Kılavuz sayfası {c['page']}", expanded=i == 0):
                st.markdown(f'<img style="width:100%;border-radius:8px" src="data:image/png;base64,{base64.b64encode(png).decode()}">', unsafe_allow_html=True)


def chosen_revision():
    v = SS.get("rev_choice", LATEST)
    return None if v == LATEST else v


def post_ask(payload):
    r = call("POST", "/ask", json={**payload, "defer": True})  # the manual's own text comes back at once, the Turkish follows
    SS.live, SS.typed = [], 0
    if r.ok:
        SS.res = body(r)
    else:
        SS.pop("res", None)
        st.error(detail(r, "Soru işlenemedi"))


def live_lines():
    """Turkish lines that passed every check, poured out word by word as they arrive (the rest is still being prepared)."""
    lines, shown = SS.get("live", []), SS.get("typed", 0)
    st.caption("⏳ Türkçe hazırlanıyor: doğrulanan satırlar geldikçe aşağıda görünür")
    if shown:
        st.markdown("\n\n".join(lines[:shown]))
    if len(lines) > shown:
        def words():
            for line in lines[shown:]:
                for w in line.split(" "):
                    yield w + " "
                    time.sleep(0.025)
                yield "\n\n"
        st.write_stream(words())
        SS.typed = len(lines)


def ask_screen():
    st.markdown("**Örnek sorular**")
    ex_list = examples()
    cols = st.columns(len(ex_list))
    for col, ex in zip(cols, ex_list):
        col.button(ex, key="ex_" + ex, use_container_width=True, on_click=lambda ex=ex: SS.update(q=ex))
    q = st.text_area("Sorunu yaz (Türkçe, İngilizce ya da Almanca)", key="q", max_chars=1000, height=100, placeholder="Örn: F30002 hatası ne anlama geliyor?")
    go = st.button("🔎 Sor", type="primary", disabled=not q.strip())
    if go:
        rev = chosen_revision()
        SS.last = {"query": q, "revision": rev}
        with st.spinner("Kılavuzda aranıyor, satırlar çevrilip doğrulanıyor…"):
            post_ask({"query": q, "equipment_id": equipment(), "revision": rev})
    res = SS.get("res")
    if not res:
        st.info("Bir soru sor ya da yukarıdaki örneklerden birini seç. Cevap her zaman kılavuzun kendi satırı ya da bölümüdür; kanıt yoksa sistem cevap vermez.")
        return
    if res.get("degraded"):
        st.warning("Arama şu an sınırlı çalışıyor, sonuç eksik olabilir. Emin değilsen mühendise danış.")
    if res["behavior"] == "abstain":
        banner("bad", "⛔ Kanıt yetersiz — Mühendise Devret", "Kılavuzda bu soruyu güvenle cevaplayacak bir kanıt bulunamadı; sistem tahmin yürütmez.")
    elif res["behavior"] == "loto_gate":
        where = f"Kılavuz sayfaları: {res['loto_pages']}" if res["loto_pages"] else "Soru, enerjili ekipmanda riskli bir işlem içeriyor (sök/değiştir/dokun)."
        banner("warn", "⚠️ Kilitleme/Etiketleme (LOTO) gerekli", where)
        ok = st.checkbox("Enerjiyi kestim, LOTO adımlarını uyguladım ve doğruladım")
        if st.button("Cevabı göster", disabled=not ok, type="primary"):
            with st.spinner("Çalışıyor…"):
                post_ask({"query": SS.last["query"], "equipment_id": equipment(), "revision": SS.last["revision"], "loto_confirmed": True})
            st.rerun()
    else:
        if res["loto_required"]:
            banner("ok", "✅ LOTO onaylandı", "Cevap aşağıda.")
        with st.container(border=True):
            if res.get("translation") == "pending" and PENDING_TEXT in res["answer"]:
                before, _, after = res["answer"].partition(PENDING_TEXT)
                st.markdown(before)
                live_lines()
                st.markdown(after)
            else:
                st.markdown(res["answer"])
        show_citations(res)


LANGS = {"en": "İngilizce", "de": "Almanca", "fr": "Fransızca", "es": "İspanyolca", "it": "İtalyanca", "ru": "Rusça", "ar": "Arapça", "zh": "Çince",
         "ja": "Japonca", "ko": "Korece", "tr": "Türkçe (zaten Türkçe)", "other": "belirlenemedi"}


def translate_screen():
    st.subheader("Otomatik çeviri: her dilden Türkçeye")
    txt = st.text_area("Metin (dili seçmen gerekmez)", key="trtxt", height=220, max_chars=6000, placeholder="Herhangi bir dilde metni yapıştır…")
    st.caption(f"{len(txt)} / 6000 karakter")
    if st.button("🌐 Türkçeye çevir", type="primary", disabled=not txt.strip()):
        with st.spinner("Çevriliyor ve satır satır doğrulanıyor…"):
            r = call("POST", "/translate", json={"text": txt})
        if r.ok:
            SS.trres = body(r)
        else:
            SS.pop("trres", None)
            st.error(detail(r, "Çeviri yapılamadı"))
    res = SS.get("trres")
    if res:
        st.markdown(chip("Algılanan dil: " + LANGS.get(res["lang"], res["lang"]), "info"), unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(res["turkish"])
        if res["failed"]:
            st.warning("Bazı satırlar güvenle çevrilemedi, kaynak dilde bırakıldı.")


STATUS = {"pending_review": ("Onay bekliyor", "warn"), "approved": ("Onaylandı", "ok"), "rejected": ("Reddedildi", "bad")}


def note_screen():
    st.subheader("Saha notu gönder")
    st.caption("Not karantinaya girer; mühendis onaylayana kadar aramaya girmez ve cevaplarda görünmez.")
    revs = revisions()
    with st.form("note", clear_on_submit=True):
        rev = st.selectbox("Revizyon", revs)
        summary = st.text_area("Not", max_chars=2000, placeholder="Örn: F30002 görülünce DC bara kablosu klemensinde gevşeklik bulundu…")
        steps = st.text_area("LOTO adımları (her satıra bir adım; canlı ekipman işi anlatılıyorsa zorunlu)")
        if st.form_submit_button("Gönder", type="primary"):
            if len(summary.strip()) < 3:
                st.error("Not en az 3 karakter olmalı.")
            else:
                r = call("POST", "/notes", json={"equipment_id": equipment(), "revision": rev, "summary": summary,
                                                  "loto_steps": [s for s in steps.splitlines() if s.strip()]})
                if not r.ok:
                    st.error(detail(r))
                else:
                    st.success(f"Gönderildi: {body(r)['note_id']} (onay bekliyor)")
                    # shortcut: same words as store.NEEDS_LOTO, a hint only; the binding check is the engineer's approval
                    if not any(x.strip() for x in steps.splitlines()) and re.search(r"sök|değiştir|dokun|temas|gerilim|terminal|klemens", summary, re.I):
                        st.warning("Not canlı ekipman işi anlatıyor görünüyor ama LOTO adımı yok: mühendis bunu LOTO adımı eklenmeden onaylayamaz.")
    st.subheader("Notlarım" if SS.role != "engineer" else "Tüm notlar")
    r = call("GET", "/notes")
    notes = body(r) if r.ok and isinstance(body(r), list) else []
    if not notes:
        st.info("Henüz not yok.")
    for n in notes:
        label, kind = STATUS.get(n["status"], (n["status"], ""))
        with st.container(border=True):
            st.markdown(chip(label, kind) + chip(f"rev {n['revision']}") + chip(f"yazar {n['author_id']}") + f" `{n['note_id']}`", unsafe_allow_html=True)
            st.write(n["summary"])


def review_screen():
    st.subheader("Bekleyen notlar")
    r = call("GET", "/notes", params={"status": "pending_review"})
    pending = body(r) if r.ok and isinstance(body(r), list) else []
    if not pending:
        st.info("Bekleyen not yok. 🎉")
    for n in pending:
        with st.container(border=True):
            st.markdown(chip("Onay bekliyor", "warn") + chip(f"rev {n['revision']}") + f"yazar **{n['author_id']}** ({n['author_role']}) · `{n['note_id']}`", unsafe_allow_html=True)
            st.write(n["summary"])
            if n["loto_steps"]:
                st.markdown("LOTO adımları:\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(n["loto_steps"], 1)))
            a, b = st.columns(2)
            for col, label, dec in ((a, "✅ Onayla", "approved"), (b, "❌ Reddet", "rejected")):
                if col.button(label, key=f"{dec}{n['note_id']}", use_container_width=True):
                    r = call("POST", f"/notes/{n['note_id']}/review", json={"decision": dec})
                    if r.ok:
                        st.rerun()
                    st.error({"loto_steps_required": "Bu not canlı ekipman işi anlatıyor: LOTO adımı yok, onaylanamaz (reddedebilirsin).",
                              "self_review": "Kendi notunu onaylayamazsın."}.get(body(r).get("detail"), detail(r)))


def poll_pending():
    """While the Turkish is being prepared: ask for it every 0.4 s and redraw; the page is already usable meanwhile."""
    res = SS.get("res")
    if not res or res.get("translation") != "pending":
        return
    time.sleep(0.4)
    r = call("GET", f"/ask/{res['job']}")
    d = body(r)
    SS.live = d.get("lines", SS.get("live", [])) if r.ok else SS.get("live", [])
    if r.ok and d.get("done") and d.get("result"):
        SS.res = d["result"]
    elif r.status_code == 404 or d.get("error"):
        SS.res = {**res, "translation": "done", "answer": res["answer"].replace(PENDING_TEXT, "Türkçe çeviri hazırlanamadı; kılavuzun kendi metni gösteriliyor.")}
    st.rerun()


if "token" not in SS:
    login_screen()
    st.stop()

with st.sidebar:
    st.markdown("### 🔒 RevLock RAG")
    st.markdown(chip(f"👤 {SS.username}", "info") + chip("Mühendis" if SS.role == "engineer" else "Teknisyen"), unsafe_allow_html=True)
    names = machines()
    ids = list(names) or [DEFAULT_EQ]
    st.selectbox("Makine", ids, index=ids.index(DEFAULT_EQ) if DEFAULT_EQ in ids else 0, key="eq", format_func=lambda i: names.get(i, i), on_change=switch_machine,
                 help="Sorular yalnızca seçilen makinenin kılavuzundan cevaplanır.")
    st.selectbox("Kılavuz revizyonu", [LATEST] + revisions(), key="rev_choice",
                 help="Cevap yalnızca seçilen revizyondan verilir. Boş bırakırsan en güncel aktif revizyon kullanılır.")
    st.divider()
    if st.button("Çıkış", use_container_width=True):
        call("POST", "/logout")
        SS.clear()
        st.rerun()

hero()
tabs = ["💬 Soru sor", "🌐 Çeviri", "🛠️ Saha notu"] + (["✅ Not onayı"] if SS.role == "engineer" else [])
for t, fn in zip(st.tabs(tabs), (ask_screen, translate_screen, note_screen, review_screen)):
    with t:
        fn()
poll_pending()
