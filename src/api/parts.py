"""Part-model check. A question about a part of the machine (a screw, a cover, a fan ...) is answered from the manual, but the manual describes
ONE part model. If the machine in front of the technician carries another one (it was repaired, modified, tampered with), the manual's advice
may not apply. The part model registered for that machine number is compared with the models the evidence page names.
Nothing here changes the answer: it only produces a notice that is shown with it."""
import re

PARTS = {  # key -> (label shown to the user, words that mean it in Turkish / English / German)
    "screw": ("Vida / cıvata", r"vida|cıvata|civata|screw|bolt|schraube"),
    "cover": ("Kapak / kasa", r"kapa[kğ]|kasa\b|cover|\blid\b|housing|abdeckung|gehäuse"),
    "fan": ("Fan", r"\bfan|vantilat|lüfter"),
    "fuse": ("Sigorta", r"sigorta|fuse|sicherung"),
    "contactor": ("Kontaktör / röle", r"kontakt[oö]r|röle|contactor|relay|schütz"),
    "board": ("Kart / modül", r"\bkart|modül|\bmodule|\bboard|\bpcb|baugruppe"),
    "cable": ("Kablo / konnektör", r"kablo|konnekt|cable|connector|kabel|stecker"),
    "seal": ("Conta / salmastra", r"conta\b|salmastra|\bseal|gasket|dichtung"),
    "filter": ("Filtre", r"filtre|filter"),
    "bearing": ("Rulman", r"rulman|bearing|\blager"),
    "belt": ("Kayış", r"kay[ıi]ş|\bbelt|riemen"),
    "terminal": ("Klemens", r"klemens|\bterminal|klemme"),
}
_RX = {k: re.compile(rx, re.I) for k, (_, rx) in PARTS.items()}
MODEL = re.compile(r"\b(?=[A-Z0-9/-]*\d)[A-Z0-9]{2,}-[A-Z0-9/-]{3,}\b")  # a part / order number as manuals print it: 6SL3200-0AE17-5AB0, 93-1234
ACTIVE = ("approved",)


def _comparable(model):
    """An order number ("6SL3200-0AE17-5AB0", "6sl3200 0ae17 5ab0") can be looked up in the manual; a remark ("2021 model, M4") cannot."""
    return any(ch.isdigit() for ch in model) and not any(t.isalpha() and len(t) >= 4 for t in re.split(r"[\s,;]+", model))


def parts_in(query):
    """The part keys a question is about (may be empty)."""
    return [k for k, rx in _RX.items() if rx.search(query)]


def _squash(s):
    return re.sub(r"[\s_-]", "", s).upper()


def check(query, evidence, unit_parts):
    """-> list of {"part", "status", "registered", "note"}; [] when the question is not about a part.
    unit_parts: {part key: model or [models]} registered for the chosen machine number, or None when none is chosen."""
    asked = parts_in(query)
    if not asked:
        return []
    text = _squash(evidence)
    named = set(MODEL.findall(evidence))
    out = []
    for k in asked:
        label, reg = PARTS[k][0], (unit_parts or {}).get(k)
        models = [reg] if isinstance(reg, str) else list(reg or [])
        model = ", ".join(models)
        if unit_parts is None:
            st, note = "no_unit", "Makine numarası seçilmedi: parça modeli kılavuzla karşılaştırılamadı. Cevap kılavuzdaki modele göredir."
        elif not model:
            st, note = "unregistered", f"Bu makine numarası için «{label}» modeli kayıtlı değil. Cevap kılavuzdaki modele göredir; parçanın modelini kontrol et."
        elif not any(_comparable(m) for m in models):  # "2021 model, M4": a remark, not an order number, so there is nothing to compare mechanically
            st, note = "recorded", f"Bu makine numarasında «{label}» için kayıt var: {model}. Sipariş numarası olmadığı için kılavuzla otomatik karşılaştırılamadı; parça standarttan farklı olabilir, uygulamadan önce kaydı oku."
        elif any(_squash(m) in text for m in models):
            st, note = "match", f"«{label}» modeli ({model}) kılavuzdaki modelle uyuşuyor."
        elif named:
            st, note = "mismatch", (f"⚠️ Kayıtlı «{label}» modeli ({model}) bu kılavuz sayfasındaki modellerle ({', '.join(sorted(named)[:3])}) uyuşmuyor. "
                                    "Bu cevap senin makinendeki parça için geçerli olmayabilir: uygulamadan önce mühendise danış.")
        else:
            st, note = "unverifiable", f"Kayıtlı «{label}» modeli ({model}); bu kılavuz sayfası parça modeli belirtmiyor, karşılaştırılamadı."
        out.append({"part": label, "status": st, "registered": model, "note": note})
    return out
