"""Translation into Turkish that never shows a line it could not check.

One model, one call per line. Every line is checked on its own against its source, without the model: codes and numbers,
quoted screen labels, direction words, glossary terms, script, truncation, repetition, language. A line that fails a check is
shown in its source language instead of a doubtful Turkish one. Nothing here decides anything about safety: that stays in the deterministic guardrails.
"""
import contextvars
import os
import re
import time
import threading
from concurrent.futures import ThreadPoolExecutor

import machine_profile as profile

FACT = re.compile(r"[A-Za-z]{1,3}\d{3,6}|\d+(?:[.,]\d+)?", re.I)  # any code-like token (F01018, p0294, Q100, M130) and every number must survive the translation
FOREIGN = re.compile(r"[\u0370-\u03FF\u0400-\u04FF\u0590-\u06FF\u3000-\u9FFF\uAC00-\uD7AF]")  # Greek, Cyrillic, Hebrew/Arabic, CJK, Hangul
tok = re.compile(r"\w+").findall
BATCH = 20
PAR = int(os.getenv("TR_PARALLEL", "4"))  # lines translated and checked at the same time


class Live:
    """Verified Turkish lines of a running answer, in source order, for a client that wants to show them as they arrive.
    Only a line that passed every check is shown; a line still being translated holds back the ones after it for a moment, a line given up on does not."""
    def __init__(self):
        self.lines, self.sizes, self.drafts = {}, {}, {}

    def sink(self, n):
        call = len(self.sizes)
        self.sizes[call] = n

        def on_line(i, text):  # text None: the line was given up on
            self.lines[(call, i)] = text
            self.drafts.pop((call, i), None)
        on_line.draft = lambda i, text: self.drafts.__setitem__((call, i), text)  # the model's words so far, not yet checked
        return on_line

    def items(self):
        """[("ok", verified line) | ("draft", words so far)] in source order, up to the first line that has not started."""
        out = []
        for call in sorted(self.sizes):
            for i in range(self.sizes[call]):
                k = (call, i)
                if k in self.lines:
                    if self.lines[k]:
                        out.append(["ok", self.lines[k]])
                elif k in self.drafts:
                    out.append(["draft", self.drafts[k]])
                else:
                    return out
        return out

    def ordered(self):
        out = []
        for call in sorted(self.sizes):
            for i in range(self.sizes[call]):
                if (call, i) not in self.lines:
                    return out
                if self.lines[(call, i)]:
                    out.append(self.lines[(call, i)])
        return out


LOG_LINES = os.getenv("TR_LOG", "1") != "0"
LIVE = contextvars.ContextVar("live", default=None)  # set by the caller of a pipeline run that wants the lines as they are verified
# direction words: (english, turkish). A line that has only one side in English may not come back with only the opposite side in Turkish.
PAIRS = [(re.compile(r"\b(increas|rais|extend)", re.I), re.compile(r"art[ıi]r|yükselt|uzat|çoğalt|yüksel", re.I)),
         (re.compile(r"\b(decreas|reduc|lower|shorten)", re.I), re.compile(r"azalt|düşür|kıs")),
         (re.compile(r"\b(switch(es)? off|turn(s)? off|power(s)? off|disable|deactivat|disconnect)", re.I), re.compile(r"kapat|devre dışı|kes|ayır|pasif")),
         (re.compile(r"\b(switch(es)? on|turn(s)? on|power(s)? on|enable|activat|connect)", re.I), re.compile(r"\baç|çalıştır|etkinleştir|aktif|bağla"))]
# English term in the source -> the Turkish term the line must use (the 7B model once wrote "hacim gerilimi" for "line voltage")
GLOSSARY = [(re.compile(p_, re.I), re.compile(t_, re.I), name) for p_, t_, name in [
    (r"line voltage", r"şebeke (gerilim|voltaj)", "şebeke gerilimi"), (r"line phase", r"şebeke faz", "şebeke fazları"),
    (r"line supply|line quality", r"şebeke", "şebeke"), (r"ramp-down", r"yavaşlama|rampa|ramp", "yavaşlama süresi/rampası"),
    (r"ramp-up|acceleration ramp", r"hızlanma|ivmelenme", "hızlanma rampası"), (r"rounding", r"yuvarlama", "yuvarlama"),
    (r"overvoltage", r"aşırı.*(gerilim|voltaj)|(gerilim|voltaj).*aşırı", "aşırı gerilim"), (r"undervoltage", r"düşük.*(gerilim|voltaj)|(gerilim|voltaj).*düşük", "düşük gerilim"),
    (r"overcurrent", r"aşırı.*akım|akım.*aşırı", "aşırı akım"), (r"power supply", r"besleme|güç kaynağı", "besleme"),
    (r"memory card", r"bellek kartı|hafıza kartı", "bellek kartı"), (r"commission", r"devreye", "devreye alma"),
    (r"short-circuit", r"kısa devre", "kısa devre"), (r"ground fault", r"toprak", "toprak hatası"),
    (r"factory setting", r"fabrika", "fabrika ayarları"), (r"\bload\b", r"\byük", "yük"),
    (r"inverter|converter", r"invertör|inverter|invertor|konvertör|dönüştürücü|sürücü|çevirici", "invertör"), (r"replace", r"değiştir", "değiştirin"),
    (r"\bdrive\b", r"sürücü|sür|drive|invertör|inverter|tahrik", "sürücü"),
    (r"internal", r"dahili|\biç\b|iç ", "dahili / iç"),
    (r"identif", r"belirle|tanımla|tanıma|tanıt|tanı", "belirleyin / tanımlayın"),
    (r"switch (on|off)", r"aç|kapat|devreye|çalıştır|durdur|besleme|enerji", "açın / kapatın"),
    (r"\bselect\b", r"seç", "seçin"), (r"\bcheck\b", r"kontrol|denetle|incele|doğrula|bak", "kontrol edin")]]
# manual words the translator reads the wrong way ("line voltage" became "çizgi voltajı"): the model gets the unambiguous English word,
# the check still judges the manual's own line
CLEAR = [(re.compile(r"\bline (voltage|phase|supply|side|frequency|filter|reactor)", re.I), r"mains \1")]


ORDERS = set("do don't dont never press check switch turn remove disconnect wait ensure make use touch open close connect disable enable set select "
             "replace insert tighten loosen verify danger warning caution notice note notes".split())


def is_label(line):
    """A short title-case menu or table label ("Setting Description Page", "Stop Program 414"). A small model drops or invents words in such a line,
    and a checker cannot tell, so it is shown as the manual wrote it: the technician reads the screen's own words."""
    ws = line.strip().split()
    if ws and ws[0].lower() in ORDERS:  # an instruction or a safety word is never left to chance
        return False
    if sum(w[:1].isalpha() for w in ws) < 2 or any(re.fullmatch(r"[A-Za-z]{1,3}\d{3,6}", w) for w in ws):  # one word, or a fault/parameter code line: translated
        return False
    return 0 < len(ws) <= 4 and line.rstrip()[-1:] not in ".!?:;" and not re.search(r"[.!?]\s", line) \
        and all(w[:1].isupper() or any(ch.isdigit() for ch in w) or w in ("&", "-", "/") for w in ws) and any(w[:1].isalpha() for w in ws)


def clarify(line):
    for rx, rep in CLEAR:
        line = rx.sub(rep, line)
    return line


# safety signal words are never left to the model
SIGNAL = {"WARNING": "UYARI", "DANGER": "TEHLİKE", "CAUTION": "DİKKAT", "NOTICE": "DİKKAT (maddi hasar)", "NOTE": "NOT", "NOTES": "NOTLAR"}

STOPS = {  # a few function words per language: enough to tell the languages of an industrial text apart
    "en": "the of and to in is are for with that this on be as by or an at from it not can must if which when",
    "de": "der die das und ist nicht mit von zu den für auf ein eine sich werden wird bei oder wenn nach",
    "fr": "le la les des et est pour avec que une dans du sur pas par ou au aux ce être",
    "es": "el la los las de y es para con que una en del por no se al lo como más",
    "it": "il lo la gli le di e è per con che una in del non si al come più sono",
    "tr": "ve bir bu için ile değil olarak gibi daha çok ne nasıl mi mı mu mü da de ki ama veya kadar sonra önce olan ise"}
STOPS = {k: set(v.split()) for k, v in STOPS.items()}
SCRIPTS = [(re.compile(r"[\u0400-\u04FF]"), "ru"), (re.compile(r"[\u0600-\u06FF]"), "ar"), (re.compile(r"[\u3040-\u30FF]"), "ja"),
           (re.compile(r"[\u4E00-\u9FFF]"), "zh"), (re.compile(r"[\uAC00-\uD7AF]"), "ko")]
LANG_NAME = {"en": "English", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian", "ru": "Russian", "ar": "Arabic",
             "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "tr": "Turkish"}
EN_STOP = ("a an the of to in on at for from by with and or is are was were be been do does did how what which when where why who can could should must "
           "may might will would i you we it this that these those my me our your as if than then there here not no yes about into over under after before "
           "during while also any each other such some steps step procedure explain mean means meaning need want tell show give please use used using")
STOP = set(EN_STOP.split())


def lang_of(text):
    """'tr', 'en', 'de', 'fr', 'es', 'it', a script language ('ru', 'ar', 'zh', 'ja', 'ko') or 'other' when it cannot tell."""
    for rx, code in SCRIPTS:
        if len(rx.findall(text)) >= max(2, len(text) // 20):
            return code
    words = [w.lower() for w in tok(text) if not w.isdigit()]
    if not words:
        return "other"
    share = sorted(((sum(w in s for w in words) / len(words), k) for k, s in STOPS.items()), reverse=True)
    (top, code), second = share[0], share[1][0]
    if re.search(r"[ğışĞİŞ]", text):  # ğ ı ş do not occur in the other five languages (ç does: French)
        return "tr"
    return code if top >= 0.1 and top >= 1.3 * second else "other"


# words manuals use for the same thing: they count as one content word
SYN = {"cancel": "abort", "termin": "abort", "interr": "abort", "stoppe": "abort", "multip": "once", "severa": "once", "times": "once",
       "openin": "power", "start": "power", "switch": "power", "failed": "abort", "fail": "abort"}


def stems(text):
    """Content words cut to six letters, so 'restoring' = 'restore' and 'restrictions' = 'restriction'. Codes and numbers are left out: FACT checks them."""
    def base(w):
        for _ in range(2):  # alarms -> alarm, restoring -> restor, settings -> sett
            for suf in ("ing", "ed", "es", "s"):
                if w.endswith(suf) and len(w) - len(suf) >= 4:
                    w = w[:-len(suf)]
                    break
        return w[:6]
    return {SYN.get(base(w), base(w)) for w in (x.lower() for x in tok(text)) if len(w) > 2 and w not in STOP and not FACT.fullmatch(w)}


def check_line(src, tr, lang="en", keep_quotes=False):
    """None when the Turkish line is consistent with its source line, else the reason it was refused."""
    norm = lambda x: {m.lower().replace(",", ".") for m in FACT.findall(x)}
    if not tr:
        return "boş çıktı"
    if set(FOREIGN.findall(tr)) - set(FOREIGN.findall(src)):
        return "Türkçe dışı yazı karışmış (ör. Çince/Kiril)"
    if norm(src) != norm(tr):
        return f"kod/sayı farkı: kaynakta {sorted(norm(src) - norm(tr))} eksik, çeviride {sorted(norm(tr) - norm(src))} fazla"
    wide = bool(FOREIGN.search(src))
    if not (0.8 if wide else 0.3) <= len(tr) / max(len(src), 1) <= (14 if wide else 4):
        return "uzunluk oranı uygunsuz"
    if any(src.count(a) != tr.count(a) for a in "()[]"):
        return "parantez sayısı farklı (kesik çeviri?)"
    end = tr.rstrip()[-1:]
    if (end in ",(-–:" and src.rstrip()[-1:] != end) or re.search(r"\b(ve|veya|ile|için|gibi|bir)\s*$", tr, re.I):
        return "cümle yarım kalmış"
    if src.rstrip()[-1:] in ".!?" and tr.rstrip()[-1:] not in ".!?)\"”'":
        return "cümle yarım kalmış (sonda noktalama yok)"
    if re.search(r"\b(\w+)(\s+\1\b){3,}", tr, re.I):
        return "aynı sözcük tekrar ediyor"
    words, mine = [w for w in tok(src.lower()) if len(w) > 2 and not w.isdigit()], set(tok(tr.lower()))
    if len(words) >= 4 and lang != "tr" and sum(w in mine for w in words) / len(words) >= 0.7:
        return "çevrilmemiş (kaynakla aynı)"
    if len(tr.split()) >= 5 and lang_of(tr) not in ("tr", "other"):
        return "Türkçe değil"
    if keep_quotes:
        for q in re.findall(r"[“\"]([^”\"]{2,60})[”\"]", src):
            if q.lower() not in tr.lower():
                return f"ekran yazısı değişmiş: \"{q}\" aynen kalmalı"
    if lang == "en":
        src = re.sub(r"[“\"][^”\"]*[”\"]", "", src)  # a screen label stays English, so it is not held to the Turkish glossary
        low = tr.replace("İ", "i").replace("I", "i").lower()  # "İnvertör".lower() would carry a combining dot and match nothing
        for i, (en_re, tr_re) in enumerate(PAIRS):
            opp = i ^ 1  # pairs are ordered increase/decrease, off/on
            if en_re.search(src) and not PAIRS[opp][0].search(src) and not tr_re.search(low) and PAIRS[opp][1].search(low):
                return "yön tersine çevrilmiş (artır/azalt veya aç/kapat)"
        for en_re, tr_re, name in GLOSSARY:
            if en_re.search(src) and not tr_re.search(low):
                return f"terim: '{en_re.pattern}' için '{name}' bekleniyordu"
    return None


SUFFIX = {"i": "ü", "u": "ü", "ı": "ü", "in": "ün", "un": "ün", "ın": "ün", "yi": "yü", "yu": "yü"}  # after "invertör" (front, rounded): -ü, -ün
INVERTER = re.compile(r"\b([İIi])nverter(?:'?(lerin|ler|in|i|e|de|den))?\b")
APOSTROPHE = re.compile(r"\b(motor)'([a-zçğıöşü]+)", re.I)


def fix_terms(t):
    """Deterministic clean-up of terms the model writes inconsistently: one Turkish word for 'inverter', no apostrophe before a common noun's suffix."""
    t = INVERTER.sub(lambda m: ("İ" if m.group(1) in "İI" else "i") + "nvertör" + SUFFIX.get(m.group(2) or "", m.group(2) or ""), t)
    t = re.sub(r"\b(invertör)'([a-zçğıöşü]+)", lambda m: m.group(1) + SUFFIX.get(m.group(2), m.group(2)), t, flags=re.I)
    t = APOSTROPHE.sub(lambda m: m.group(1) + m.group(2), t)
    return re.sub(r"\bInvertör", "İnvertör", t)


def parse(raw):
    """'1. text' lines -> {1: text}. A line without a number continues the previous one."""
    got, last = {}, None
    for l in raw.split("\n"):
        m = re.match(r"\s*(\d+)[.)]\s*(.*)", l)
        if m:
            last = int(m.group(1))
            got[last] = m.group(2).strip()
        elif l.strip() and last is not None:
            got[last] += " " + l.strip()
    return got


def numbered(units):
    return "\n".join(f"{i}. {u}" for i, u in enumerate(units, 1))


LABEL = re.compile(r"[“\"][^”\"]{2,60}[”\"]")


def mask(unit):
    """Screen labels in quotation marks become [L1], [L2]... before translation, so a model cannot translate or drop them."""
    labels = []

    def sub(m):
        labels.append(m.group(0))
        return f"[L{len(labels)}]"
    return LABEL.sub(sub, unit), labels


def unmask(text, labels):
    for i, lab in enumerate(labels, 1):
        text = text.replace(f"[L{i}]", lab)
    return text


def translate_units(units, tr, lang="en", keep_quotes=False, on_line=None, labels=True):
    """-> (Turkish line or None for each unit, failures). tr(numbered text, lang=...) returns numbered Turkish lines.
    One call per line, lines side by side; a line is handed on the moment it is checked."""
    if not units:
        return [], []
    if on_line is None and LIVE.get() is not None:
        on_line = LIVE.get().sink(len(units))
    masked = [mask(u) if keep_quotes else (u, []) for u in units]
    src = [m[0] for m in masked]
    dead = threading.Event()
    as_written = {i for i, u in enumerate(src) if labels and lang == "en" and is_label(u)}  # labels=False: free text, where "Hello World" is not a menu label

    def settle(i):
        if i in as_written:
            if on_line:
                on_line(i, unmask(src[i], masked[i][1]))
            return src[i], None, None
        if dead.is_set():  # the model is down: do not wait for it once per line
            return None, None, "model hatası: atlandı"
        draft = getattr(on_line, "draft", None) if getattr(tr, "streams", False) else None
        t0, first = time.time(), []

        def seen(t):
            if not first:
                first.append(time.time() - t0)
            if draft:
                draft(i, unmask(t, masked[i][1]))
        try:
            raw, e = tr(numbered([clarify(src[i]) if lang == "en" else src[i]]), lang=lang, **({"partial": seen} if draft else {})), None
        except Exception as ex:
            raw, e = "", f"model hatası: {type(ex).__name__}"
        if LOG_LINES:  # the API console shows where the time goes (model queue, first word, whole line)
            print(f"[çeviri] satır {i + 1}/{len(units)}: " + (f"ilk kelime {first[0]:.1f}s, " if first else "") + f"bitti {time.time() - t0:.1f}s"
                  + (f" HATA {e}" if e else "" if first else " (önbellekten/akışsız)"), flush=True)
        if e:
            if "ConnectionError" in e or "Timeout" in e:  # no service, or no word for the whole timeout: the other lines would only wait just as long
                dead.set()
                return None, None, e
            if on_line:
                on_line(i, None)
            return None, {"line": units[i], "got": None, "why": e}, None  # a slow or failed line costs only itself
        got = parse(raw)
        if 1 not in got and raw.strip() and "\n" not in raw.strip():  # some models do not echo the number of a single line
            got = {1: re.sub(r"^\s*1[.)]\s*", "", raw.strip())}
        t = got.get(1, "")
        why = next((f"ekran yazısı [L{k}] kayboldu veya değişti" for k in range(1, len(masked[i][1]) + 1) if t.count(f"[L{k}]") != 1), None) \
            or check_line(src[i], t, lang, False)
        if on_line:
            on_line(i, None if why else unmask(fix_terms(t), masked[i][1]))  # None: given up, the lines after it do not wait
        return (None if why else t), ({"line": units[i], "got": t or None, "why": why} if why else None), None

    with ThreadPoolExecutor(max(1, min(PAR, len(units)))) as ex:
        done = list(ex.map(settle, range(len(units))))
    # Second chance: a line the model answered but a rule rejected is asked again inside its row. Alone, "Replace the inverter." can come back
    # as "İndirgeci değiştirin."; next to its neighbours the same model gets it right. Taken only if the row splits back into one sentence per line.
    redo = [i for i, d in enumerate(done) if d[1] and d[1].get("got") and i not in as_written]
    if redo and len(src) > 1 and not dead.is_set() and not any(m[1] for m in masked):
        joined = " ".join(s if s.rstrip()[-1:] in ".!?" else s.rstrip(". ") + "." for s in ((clarify(u) if lang == "en" else u) for u in src))
        try:
            raw = tr(numbered([joined]), lang=lang)
            got = parse(raw)
            if 1 not in got and raw.strip() and "\n" not in raw.strip():
                got = {1: re.sub(r"^\s*1[.)]\s*", "", raw.strip())}
            pieces = re.split(r"(?<=[.!?])\s+", got.get(1, "").strip())
        except Exception:
            pieces = []
        if len(pieces) == len(src) == len(re.split(r"(?<=[.!?])\s+", joined)):
            for i in redo:
                if not check_line(src[i], pieces[i], lang, False):
                    done[i] = (pieces[i], None, None)
                    on_line and on_line(i, fix_terms(pieces[i]))
    out = [(src[i] if i in as_written else unmask(fix_terms(d[0]), masked[i][1])) if d[0] else None for i, d in enumerate(done)]
    err = next((d[2] for d in done if d[2]), None)
    if err:  # the model is down or timed out; lines checked before that still show their screen labels, not [L1]
        return out, [{"line": "(tüm istek)", "why": err}]
    return out, [d[1] for d in done if d[1]]


# ---- splitting a text into lines that can be checked one by one ----------------------------------------------------------
HEAD = re.compile(r"^(\d+(?:\.\d+)+)\s+(\S.*)$")
ENUM = re.compile(r"^(\d+)\.\s+(\S.*)$")
BULLET = re.compile(r"^[●•▪☑◦-]\s*(\S.*)$")
SENT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ\"“])")


def units_of(text, pdf=False, crumbs=False):
    """Text -> [{'pre': '1. ' | '- ' | '', 'text': ..., 'kind': 'p' | 'h' | 'sig'}]. pdf=True cleans page noise out of manual text;
    crumbs=True also drops the chapter breadcrumb at the top of a page (keeping its deepest numbered heading)."""
    raw = [re.sub(r"\s{2,}", " ", l.strip().replace("☑", "")).strip() for l in text.split("\n")]
    if pdf:
        raw = [l for l in raw if l and "===" not in l and not profile.now().footer.match(l) and not re.fullmatch(r"\d{1,4}", l)]
    if pdf and crumbs and len(raw) > 1 and HEAD.match(raw[1]) and not HEAD.match(raw[0]):  # "Chapter / 9.2 Section / 9.2.2 Subsection"
        lead = 1
        while lead < min(4, len(raw)) and HEAD.match(raw[lead]):
            lead += 1
        keep = lead - 1
        raw = [l for i, l in enumerate(raw) if i == keep or (i >= lead and l != raw[keep])]
    out = []
    for l in raw:
        if not l:
            out.append({"pre": "", "text": "", "kind": "blank"})
        elif l.upper() in SIGNAL and l.isupper():
            out.append({"pre": "", "text": l, "kind": "sig"})
        elif HEAD.match(l):
            n, t = HEAD.match(l).groups()
            out.append({"pre": n + " ", "text": t, "kind": "h"})
        elif ENUM.match(l):
            n, t = ENUM.match(l).groups()
            out.append({"pre": n + ". ", "text": t, "kind": "p"})
        elif BULLET.match(l):
            out.append({"pre": "- ", "text": BULLET.match(l).group(1), "kind": "p"})
        elif pdf and out and out[-1]["kind"] == "p" and not out[-1]["text"].endswith((".", ":", "!", "?")) and (l[0].islower() or len(out[-1]["text"]) >= 70):
            out[-1]["text"] += " " + l  # a wrapped line of the PDF
        else:
            out.append({"pre": "", "text": l, "kind": "p"})
    res = []
    for u in out:  # long units are cut at sentence ends: shorter lines are easier to translate and to check
        parts = SENT.split(u["text"]) if u["kind"] == "p" and len(u["text"]) > 200 else [u["text"]]
        res += [{**u, "text": p, "pre": u["pre"] if k == 0 else ""} for k, p in enumerate(parts)]
    return [u for u in res if u["kind"] == "blank" or len(u["text"]) >= 3]


def render(units, tr_lines):
    """Markdown from units and their Turkish lines (None = not verified: the source line is shown, marked)."""
    out, prev = [], None
    for u, t in zip(units, tr_lines):
        if u["kind"] == "blank":
            continue
        body = SIGNAL[u["text"]] if u["kind"] == "sig" else (t or f"_(çevrilemedi)_ {u['text']}")
        line = {"h": f"**{u['pre']}{body}**", "sig": f"**⚠️ {body}**"}.get(u["kind"], u["pre"] + body)
        listy = bool(u["pre"]) and u["kind"] == "p"
        if out and (not (listy and prev == "list")):
            out.append("")
        out.append(line)
        prev = "list" if listy else "p"
    return "\n".join(out)


def translate_units_of(units, tr, lang="en", keep_quotes=False, labels=True):
    """Translate the units that need the model; signal words and blanks never go to it. -> (Turkish list aligned with units, failures)"""
    need = [i for i, u in enumerate(units) if u["kind"] in ("p", "h")]
    done, fails = translate_units([units[i]["text"] for i in need], tr, lang, keep_quotes, labels=labels)
    res = [None] * len(units)
    for i, t in zip(need, done):
        res[i] = t
    return res, fails


def translate_text(text, tr):
    """Any language -> Turkish, line by line with checks. -> {'lang', 'assumed', 'turkish', 'failed', 'ok'}. Text that is already Turkish is returned as it is."""
    lang = lang_of(text)
    if lang == "tr":
        return {"lang": "tr", "turkish": text, "failed": [], "ok": True}
    units = units_of(text)
    src = "en" if lang == "other" else lang  # shortcut: a word or two ("hello") has no stop words to tell the language by; English is the likeliest, and the line check still runs. Upgrade: a real detector.
    res, fails = translate_units_of(units, tr, src, False, labels=False)
    out = render(units, res)
    return {"lang": lang, "assumed": src if src != lang else None, "turkish": out, "failed": fails, "ok": not fails and any(res)}
