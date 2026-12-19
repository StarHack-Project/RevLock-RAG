import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import trans  # noqa: E402


def test_the_language_is_found_without_being_told():
    assert trans.lang_of("Check the line voltage (p0210) before you switch on the inverter.") == "en"
    assert trans.lang_of("Invertörü açmadan önce şebeke gerilimini kontrol edin.") == "tr"
    assert trans.lang_of("Überprüfen Sie die Netzspannung, bevor Sie den Umrichter nicht mit der Hand anfassen.") == "de"
    assert trans.lang_of("Vérifiez la tension du réseau avant de mettre le convertisseur sous tension, pas avant.") == "fr"
    assert trans.lang_of("Проверьте напряжение сети") == "ru" and trans.lang_of("检查电源电压后再接通") == "zh" and trans.lang_of("Overcurrent") == "other"


def test_a_good_line_passes_and_each_kind_of_bad_line_is_named():
    ok = trans.check_line("Check the line voltage (p0210).", "Şebeke gerilimini kontrol edin (p0210).")
    assert ok is None
    assert "Çince" in trans.check_line("Power-up aborted more than once", "Kuvvet供給多次中断")
    assert "şebeke gerilimi" in trans.check_line("Check the line voltage (p0210).", "Hacim gerilimini kontrol edin (p0210).")
    assert "kod/sayı" in trans.check_line("Check the line voltage (p0210).", "Şebeke gerilimini kontrol edin (p0211).")
    assert "yön" in trans.check_line("Increase the ramp-down time (p1121).", "Yavaşlama süresini azaltın (p1121).")
    assert "yarım" in trans.check_line("Check the line voltage and the line phases.", "Şebeke gerilimini ve şebeke fazlarını")
    assert "parantez" in trans.check_line("Check the line voltage (p0210).", "Şebeke gerilimini kontrol edin (p0210.")
    assert "tekrar" in trans.check_line("Check the line voltage (p0210).", "Şebeke gerilimini kontrol edin kontrol kontrol kontrol kontrol (p0210).")
    assert "çevrilmemiş" in trans.check_line("Wait until the inverter has been reset.", "Wait until the inverter has been reset.")
    assert "Türkçe değil" in trans.check_line("Schalten Sie den Umrichter aus und warten Sie fünf Minuten.", "Switch off the converter and wait for five minutes, then go on.", lang="de")
    assert "ekran yazısı" in trans.check_line('Select the "Commissioning" button.', 'Devreye alma düğmesini seçin.', keep_quotes=True)
    assert trans.check_line('Select the "Commissioning" button.', '"Commissioning" düğmesini seçin.', keep_quotes=True) is None


def test_a_dotted_capital_i_does_not_break_the_glossary():
    assert trans.check_line("The inverter powers up with factory settings.", "İnvertör fabrika ayarlarıyla açılır.") is None


SRC = "Check the line voltage.\n\n1. Switch off the inverter.\n2. Wait 5 min.\nOverview of the manuals (Page 459)"
DICT = {"Check the mains voltage.": "Şebeke gerilimini kontrol edin.",  # the model is sent "mains" for the manual's "line"
        "Switch off the inverter.": "İnvertörü kapatın.", "Wait 5 min.": "5 dk bekleyin.",
        "Overview of the manuals (Page 459)": "Kılavuzlara genel bakış (Sayfa 459)"}


def tr(text, lang="en"):
    return "\n".join(f"{n}. {DICT[b]}" for n, b in (re.match(r"(\d+)\.\s*(.*)", l).groups() for l in text.split("\n")))


def test_free_text_keeps_its_paragraphs_and_numbering():
    out = trans.translate_text(SRC, tr)
    assert out["lang"] == "en" and out["ok"] and not out["failed"]
    assert out["turkish"] == "Şebeke gerilimini kontrol edin.\n\n1. İnvertörü kapatın.\n2. 5 dk bekleyin.\n\nKılavuzlara genel bakış (Sayfa 459)"


def test_text_that_is_already_turkish_is_not_sent_to_the_model():
    def boom(*a, **k):
        raise AssertionError("model called")
    out = trans.translate_text("Invertörü açmadan önce şebeke gerilimini kontrol edin.", boom)
    assert out["lang"] == "tr" and out["turkish"].startswith("Invertörü")


def test_a_failed_line_stays_in_its_language_and_is_reported():
    bad = lambda text, lang="en": tr(text).replace("kapatın", "açın")
    out = trans.translate_text(SRC, bad)
    assert "_(çevrilemedi)_ Switch off the inverter." in out["turkish"] and "Şebeke gerilimini kontrol edin." in out["turkish"]
    assert not out["ok"] and out["failed"][0]["line"] == "Switch off the inverter." and "yön" in out["failed"][0]["why"]


def test_long_texts_are_translated_one_line_per_call_and_verified_lines_stream_out_in_order():
    calls = []

    def one(text, lang="en"):
        calls.append(text.count("\n") + 1)
        return "\n".join(f"{n}. Parça {re.search(r'part (\d+)', b).group(1)} için kontrol edin." for n, b in (re.match(r"(\d+)\.\s*(.*)", l).groups() for l in text.split("\n")))
    live = trans.Live()
    token = trans.LIVE.set(live)
    try:
        out, fails = trans.translate_units([f"Check part {i} for wear." for i in range(45)], one)
    finally:
        trans.LIVE.reset(token)
    assert set(calls) == {1} and len(calls) == 45 and len(out) == 45 and all(out) and not fails
    assert live.ordered() == out  # the same lines, in source order


def test_a_line_still_being_translated_holds_back_the_lines_after_it():
    live = trans.Live()
    put = live.sink(3)
    put(0, "bir")
    put(2, "üç")
    assert live.ordered() == ["bir"]  # line 1 is not settled yet: nothing after it is shown
    put(1, "iki")
    assert live.ordered() == ["bir", "iki", "üç"]


def test_terms_are_normalised_without_touching_meaning():
    assert trans.fix_terms("Inverteri sıfırlayın") == "İnvertörü sıfırlayın"
    assert trans.fix_terms("invertör'u değiştirin, motor'u açın") == "invertörü değiştirin, motoru açın"
    assert trans.fix_terms("Inverter'in beslemesi") == "İnvertörün beslemesi"


def test_the_drive_is_not_a_request():
    assert trans.check_line("Select your drive.", "İsteğinizi belirtin.") is not None
    assert trans.check_line("Select your drive.", "Sürücünüzü seçin.") is None


def test_ramp_down_may_stay_a_ramp_term():
    assert trans.check_line("Increase the ramp-down time (p1121).", "Ramp-down süresini artırın (p1121).") is None


def test_identify_needs_an_identify_word():
    src = "Switch on the motor and identify the motor data."
    assert trans.check_line(src, "Motoru açın ve motor verilerini dinletin.") is not None
    assert trans.check_line(src, "Motoru açın ve motor verilerini belirleyin.") is None


def test_words_are_shown_while_they_are_written_and_turn_solid_when_the_line_is_verified():
    seen = []
    live = trans.Live()

    def tr(text, lang="en", partial=None):
        n, body = re.match(r"(\d+)\.\s*(.*)", text).groups()
        for w in ("Parça", "Parça 1", "Parça 1 için kontrol edin."):
            partial and partial(w)
            seen.append(live.items())
        return f"{n}. Parça 1 için kontrol edin."
    tr.streams = True
    token = trans.LIVE.set(live)
    try:
        out, fails = trans.translate_units(["Check part 1."], tr)
    finally:
        trans.LIVE.reset(token)
    assert [i[0][0] for i in seen] == ["draft"] * 3 and seen[0][0][1] == "Parça" and seen[2][0][1] == "Parça 1 için kontrol edin."
    assert live.items() == [["ok", "Parça 1 için kontrol edin."]] and out == ["Parça 1 için kontrol edin."] and not fails


def test_lines_done_before_the_model_went_down_keep_their_screen_labels():
    import requests
    calls = []

    def tr(text, lang="en"):
        calls.append(text)
        if len(calls) > 1:
            raise requests.ConnectionError()
        return '1. "OK" düğmesine basın.'.replace('"OK"', "[L1]")
    old = trans.PAR
    trans.PAR = 1
    try:
        out, fails = trans.translate_units(['Press "OK".', "Switch off the inverter."], tr, keep_quotes=True)
    finally:
        trans.PAR = old
    assert out[0] == '"OK" düğmesine basın.' and fails[0]["line"] == "(tüm istek)"


def test_the_model_reads_mains_where_the_manual_says_line_and_the_check_judges_the_manual():
    sent = []

    def tr(text, lang="en"):
        sent.append(text)
        return "1. Şebeke gerilimini kontrol edin (p0210)."
    out, fails = trans.translate_units(["Check the line voltage (p0210)."], tr)
    assert sent == ["1. Check the mains voltage (p0210)."] and out == ["Şebeke gerilimini kontrol edin (p0210)."] and not fails
    out, fails = trans.translate_units(["Check the line voltage (p0210)."], lambda text, lang="en": "1. Çizgi voltajını kontrol edin (p0210).")
    assert out == [None] and "şebeke gerilimi" in fails[0]["why"]  # the glossary check still sees the manual's 'line voltage'


def test_short_title_case_labels_are_shown_as_written_and_instructions_are_translated():
    assert trans.is_label("Setting Description Page") and trans.is_label("Stop Program 414")
    assert not trans.is_label("Press CYCLE START") and not trans.is_label("Do Not Touch") and not trans.is_label("Danger")
    assert not trans.is_label("Switch off power.") and not trans.is_label("Check the line voltage (p0210)")
    calls = []
    out, fails = trans.translate_units(["Setting Description Page", "Switch off the power supply."], lambda raw, lang="en": calls.append(raw) or "1. Besleme gerilimini kapatın.")
    assert out[0] == "Setting Description Page" and out[1] and not fails
    assert len(calls) == 1  # the label never went to the model


def test_line_voltage_may_be_written_voltaj_or_gerilim():
    assert trans.check_line("Check the line voltage (p0210).", "Şebeke voltajını kontrol edin (p0210).") is None
    assert trans.check_line("Check the line voltage (p0210).", "Şebeke gerilimini kontrol edin (p0210).") is None
    assert trans.check_line("Check the line voltage (p0210).", "Çizgi voltajını kontrol edin (p0210).") is not None


def test_a_text_whose_language_cannot_be_told_is_translated_as_english_not_given_up():
    """"hello" has no stop words: lang_of says "other". It used to fail with "no translation from 'other'" and come back unchanged."""
    seen = []

    def model(text, lang="en"):
        seen.append(lang)
        return "\n".join(f"{re.match(r'(\d+)', l).group(1)}. Merhaba" for l in text.split("\n"))
    for src in ("hello", "Hello World"):  # the second one looks like a menu label, which a manual line would keep as written
        out = trans.translate_text(src, model)
        assert out["lang"] == "other" and out["assumed"] == "en" and out["ok"] and out["turkish"] == "Merhaba", out
    assert seen == ["en", "en"]



def test_a_line_rejected_alone_gets_a_second_chance_inside_its_row():
    # real model output (data/cache/chat.jsonl): alone both lines fail the glossary, together they come back right
    alone = {"Internal software error": "İçeriden yazılım hatası", "Replace the inverter.": "İndirgeci değiştirin."}
    together = "İç yazılım hatası. İnvertörü değiştirin."

    def tr(text, lang="en", partial=None):
        body = text.split(". ", 1)[1] if text.startswith("1. ") else text
        return "1. " + (alone.get(body) or (together if body == "Internal software error. Replace the inverter." else "?"))
    out, fails = trans.translate_units(["Internal software error", "Replace the inverter."], tr, "en", True)
    assert out == ["İç yazılım hatası.", "İnvertörü değiştirin."] and not fails

    def tr_bad(text, lang="en", partial=None):  # still wrong together: both lines stay given up, nothing is invented
        body = text.split(". ", 1)[1]
        return "1. " + (alone.get(body) or "İçeriden yazılım hatası. İndirgeci değiştirin.")
    out, fails = trans.translate_units(["Internal software error", "Replace the inverter."], tr_bad, "en", True)
    assert out == [None, None] and len(fails) == 2
