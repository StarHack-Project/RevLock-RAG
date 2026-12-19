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


def test_the_meaning_check():
    assert trans.drift("Increase the ramp-down time (p1121).", "Increase the deceleration time (p1121).") is None
    assert "anlam kayması" in trans.drift("Increase the ramp-down time (p1121).", "Increase the DC-link voltage (p1121).")
    assert trans.drift("Go online.", "Whatever") is None  # too short to judge


SRC = "Check the line voltage.\n\n1. Switch off the inverter.\n2. Wait 5 min.\nOverview of the manuals (Page 459)"
DICT = {"Check the line voltage.": "Şebeke gerilimini kontrol edin.", "Switch off the inverter.": "İnvertörü kapatın.", "Wait 5 min.": "5 dk bekleyin.",
        "Overview of the manuals (Page 459)": "Kılavuzlara genel bakış (Sayfa 459)"}


def tr(text, hint=None, lang="en"):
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
    bad = lambda text, hint=None, lang="en": tr(text).replace("kapatın", "açın")
    out = trans.translate_text(SRC, bad)
    assert "_(çevrilemedi)_ Switch off the inverter." in out["turkish"] and "Şebeke gerilimini kontrol edin." in out["turkish"]
    assert not out["ok"] and out["failed"][0]["line"] == "Switch off the inverter." and "yön" in out["failed"][0]["why"]


def test_long_texts_are_translated_one_line_per_call_and_verified_lines_stream_out_in_order():
    calls = []

    def one(text, hint=None, lang="en"):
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


def test_a_line_that_needs_a_retry_holds_back_the_lines_after_it():
    live = trans.Live()
    put = live.sink(3)
    put(0, "bir")
    put(2, "üç")
    assert live.ordered() == ["bir"]  # line 1 is not settled yet: nothing after it is shown
    put(1, "iki")
    assert live.ordered() == ["bir", "iki", "üç"]


def test_a_line_that_fails_twice_goes_to_the_second_translator():
    calls = []

    def first(text, hint=None, lang="en"):
        calls.append("first")
        return "1. Kapıyı aç."  # wrong every time: the code is missing

    first.second = lambda text, hint=None, lang="en": "1. F01018 hatasını giderin."
    out, fails = trans.translate_units(["Clear fault F01018."], first, None, "en")
    assert out == ["F01018 hatasını giderin."] and not fails and calls == ["first", "first"]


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

    def tr(text, hint=None, lang="en", partial=None):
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
