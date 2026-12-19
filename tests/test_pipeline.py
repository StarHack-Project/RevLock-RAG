import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import pipeline  # noqa: E402
import retrieval  # noqa: E402


def ch(text, page, rev="R2", status="active", date="2026-01-01", loto=False, source="manual", doc="D"):
    return {"text": text, "doc_id": doc, "equipment_id": "EQ1", "revision": rev, "effective_date": date, "status": status,
            "source_type": source, "page": page, "error_codes": [], "loto_required": loto}


CHUNKS = [ch("F01018 Power-up aborted. Remedy: switch the converter off and on again", 5),
          ch("F01018 OLD edition: do something else entirely", 9, rev="R1", date="2020-01-01"),
          ch("Replacing the inverter WARNING disconnect the line voltage before removal", 7, loto=True),
          ch("p0294 factory setting 95 percent", 3)]


def run(q, monkeypatch, tmp_path, chunks=CHUNKS, **kw):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    monkeypatch.setitem(pipeline.MIN_SCORE, "bm25", 0.1)  # BM25 scores are tiny on a tiny corpus
    return pipeline.run(q, "EQ1", retrieval.Retriever(chunks), **kw)


def test_answer_uses_only_the_locked_revision(monkeypatch, tmp_path):
    out = run("F01018 nedir?", monkeypatch, tmp_path, translate=lambda q: "F01018 power-up aborted")
    assert out["behavior"] == "answer" and out["revision"] == "R2" and out["answer_mode"] == "passage"
    assert {c["page"] for c in out["citations"]} <= {3, 5, 7} and all(c["revision"] == "R2" for c in out["citations"])
    assert "OLD edition" not in out["answer"]


def test_unknown_code_abstains(monkeypatch, tmp_path):
    out = run("F99999 nedir?", monkeypatch, tmp_path)
    assert out["behavior"] == "abstain" and out["answer"] == "Kanıt yetersiz — Mühendise Devret" and not out["citations"]


def test_loto_gate_blocks_until_confirmed(monkeypatch, tmp_path):
    tr = lambda q: "how to replace the inverter"
    out = run("inverter nasıl değiştirilir", monkeypatch, tmp_path, translate=tr)
    assert out["behavior"] == "loto_gate" and out["answer"] is None and out["loto_pages"] == [7]
    out = run("inverter nasıl değiştirilir", monkeypatch, tmp_path, translate=tr, loto_confirmed=True)
    assert out["behavior"] == "answer" and "Replacing the inverter" in out["answer"]


def test_a_question_the_manual_does_not_cover_is_not_answered(monkeypatch, tmp_path):
    out = run("Türkiye satış fiyatı nedir?", monkeypatch, tmp_path, translate=lambda q: "what is the sales price of the factory in Turkey")
    assert out["behavior"] == "abstain" and out["reason"].startswith("no_matching_passage") and not out["citations"]


def test_audit_line_written(monkeypatch, tmp_path):
    run("F01018 nedir?", monkeypatch, tmp_path, translate=lambda q: "F01018 power-up aborted")
    rec = json.loads((tmp_path / "audit.jsonl").read_text().splitlines()[0])
    assert rec["behavior"] == "answer" and "network_isolated" in rec and rec["latency_ms"] >= 0 and "answer" not in rec


def test_translation_feeds_search_only_and_keeps_codes(monkeypatch, tmp_path):
    out = run("fabrika ayarı p0294 nedir", monkeypatch, tmp_path, translate=lambda q: "what is the factory setting")
    assert out["search_query"] == "what is the factory setting p0294" and out["behavior"] == "answer"
    assert [c["page"] for c in out["citations"]] == [3]


def test_citations_carry_the_sources_own_text(monkeypatch, tmp_path):
    out = run("F01018 nedir?", monkeypatch, tmp_path, translate=lambda q: "F01018 power-up aborted")
    assert out["citations"] and all(c["excerpt"] and c["excerpt"] in next(x["text"] for x in CHUNKS if x["page"] == c["page"]) for c in out["citations"])


def table_chunk(text, page=11):
    return {**ch(text, page), "error_codes": ["F30002"]}


TABLE = ("Number             Cause                                                   Remedy\n"
         "F30001             Overcurrent                                             Check the following:\n"
         "●     Motor data\n"
         "F30002             DC-link voltage overvoltage                             Increase the ramp-down time (p1121).\n"
         "F30003             Undervoltage                                            Check the line supply")


def test_fault_code_is_answered_from_the_table_row(monkeypatch, tmp_path):
    out = run("F30002 ne demek?", monkeypatch, tmp_path, chunks=[table_chunk(TABLE)])
    assert out["answer_mode"] == "table_row" and "Increase the ramp-down time (p1121)." in out["answer"]
    assert "F30001" not in out["answer"] and "F30003" not in out["answer"] and [c["page"] for c in out["citations"]] == [11]


def test_two_codes_need_both_rows_otherwise_no_row_answer(monkeypatch, tmp_path):
    both = run("F30001 ve F30002", monkeypatch, tmp_path, chunks=[table_chunk(TABLE)])
    assert both["answer_mode"] == "table_row" and "Overcurrent" in both["answer"] and "ramp-down" in both["answer"]
    assert "devamı sonraki sayfada" not in both["answer"]  # F30002 is not the last row of the chunk
    last = run("F30003 nedir", monkeypatch, tmp_path, chunks=[table_chunk(TABLE)])
    assert "devamı sonraki sayfada" in last["answer"]  # the last row of the last chunk may continue on the next page


def test_a_question_without_a_code_gets_the_matching_row_of_an_alarm_table(monkeypatch, tmp_path):
    out = run("aşırı akım", monkeypatch, tmp_path, chunks=[table_chunk(TABLE)] + CHUNKS, translate=lambda q: "overcurrent motor data")
    assert out["answer_mode"] == "table_row" and "F30001" in out["answer"] and "F30002" not in out["answer"]


NEXT = ("Set the rounding times (p1130, p1136).\n"
        "Activate the DC-link voltage controller (p1240, p1280).\n"
        "F30003             Undervoltage                                            Check the line supply\n"
        "SINAMICS G120C converter")
HEAD = TABLE.split("F30003")[0]  # chunk 1 ends with the F30002 row, as on the real page 365
TWO = [table_chunk(HEAD, 11), {**table_chunk(NEXT, 12), "error_codes": ["F30003"]}]


def ask(q, tr_row, monkeypatch, tmp_path, chunks=TWO):
    return run(q, monkeypatch, tmp_path, chunks=chunks, tr_row=tr_row)


def test_row_continues_into_the_next_chunk(monkeypatch, tmp_path):
    out = ask("F30002 ne demek?", None, monkeypatch, tmp_path)
    assert "Set the rounding times (p1130, p1136)." in out["answer"] and "Activate the DC-link" in out["answer"]
    assert "F30003" not in out["answer"] and "SINAMICS" not in out["answer"] and "devamı sonraki sayfada" not in out["answer"]


def test_a_row_does_not_swallow_the_page_header_or_the_next_section(monkeypatch, tmp_path):
    nxt = ("Alarms, faults and system messages\n8.5 List of alarms and faults\nNumber             Cause            Remedy\n"
           "Check the line phases.\nF30004             Overtemperature                  Check the fan\n")
    after = "Alarms, faults and system messages\n8.5 List of alarms and faults\nCorrective maintenance\n9.1 Spare parts compatibility\nText of another chapter\n"
    chunks = [table_chunk(HEAD + "SINAMICS G120C converter", 11), table_chunk(nxt, 12)]
    out = ask("F30002", None, monkeypatch, tmp_path, chunks=chunks)["answer"]
    assert "Check the line phases." in out and "Number" not in out.split("```")[1] and "F30004" not in out
    end = ask("F30003", None, monkeypatch, tmp_path, chunks=[table_chunk(TABLE, 11), table_chunk(after, 12)])["answer"]
    assert "Text of another chapter" not in end and "Spare parts" not in end


def test_a_parameter_is_its_own_line_only(monkeypatch, tmp_path):
    par = ("Parameter   Description\n"
           "p0292       Power unit temperature warning threshold  (factory setting: Heat sink [0] 5 °C, power\n"
           "semiconductor [1] 15 °C)\n"
           "p0294       Power unit warning at I2t overload (factory setting: 95 %)\n"
           "Overload response for p0290 = 0\n"
           "p0295       Fan run-on time (factory setting: 0 s)")
    out = ask("p0294 fabrika ayarı", None, monkeypatch, tmp_path, chunks=[table_chunk(par, 20)])["answer"]
    assert "factory setting: 95 %" in out and "Overload response" not in out and "p0295" not in out and "p0292" not in out
    wrapped = ask("p0292 nedir", None, monkeypatch, tmp_path, chunks=[table_chunk(par, 20)])["answer"]
    assert "semiconductor [1] 15 °C" in wrapped


TR = {"DC-link voltage overvoltage": "DC-link aşırı gerilimi",
      "Increase the ramp-down time (p1121).": "Yavaşlama süresini artırın (p1121).",
      "Set the rounding times (p1130, p1136).": "Yuvarlama sürelerini ayarlayın (p1130, p1136).",
      "Activate the DC-link voltage controller (p1240, p1280).": "DC-link gerilim denetleyicisini etkinleştirin (p1240, p1280)."}


def fake(over=None, table=TR):
    """Behaves like the model: numbered lines in, numbered Turkish lines out."""
    def f(text, lang="en"):
        out = []
        for l in text.split("\n"):
            n, en = re.match(r"(\d+)\.\s*(.*)", l).groups()
            out.append(f"{n}. {over[en] if over and en in over else table.get(en, en)}")
        return "\n".join(out)
    return f


def test_every_line_is_translated_and_checked(monkeypatch, tmp_path):
    out = ask("F30002 ne demek?", fake(), monkeypatch, tmp_path)
    assert "Yavaşlama süresini artırın (p1121)." in out["answer"] and "çevrilemedi" not in out["answer"] and not out["tr_debug"]
    assert "```" in out["answer"] and "Increase the ramp-down time (p1121)." in out["answer"]  # the verbatim English row stays underneath


def test_a_line_that_stays_bad_falls_back_to_english_and_the_rest_stays_turkish(monkeypatch, tmp_path):
    flipped = ask("F30002", fake({"Increase the ramp-down time (p1121).": "Yavaşlama süresini azaltın (p1121)."}), monkeypatch, tmp_path)
    assert "azaltın" not in flipped["answer"] and "_(çevrilemedi)_ Increase the ramp-down time (p1121)." in flipped["answer"]
    assert "Yuvarlama sürelerini ayarlayın" in flipped["answer"] and "yön" in flipped["tr_debug"][0]["why"]
    wrong = ask("F30002", fake({"Increase the ramp-down time (p1121).": "Yavaşlama süresini artırın (p1122)."}), monkeypatch, tmp_path)
    assert "p1122" not in wrong["answer"] and "sayı" in wrong["tr_debug"][0]["why"]


def test_a_dead_model_never_loses_the_english_and_is_not_asked_once_per_line(monkeypatch, tmp_path):
    n = []

    def boom(t, lang="en"):
        n.append(1)
        raise ConnectionError("ollama down")  # what requests raises when nothing listens
    monkeypatch.setattr(pipeline.trans if hasattr(pipeline, "trans") else __import__("trans"), "PAR", 1)  # side by side, all lines would already be in flight when the first fails
    dead = ask("F30002", boom, monkeypatch, tmp_path)
    assert "hazırlanamadı" in dead["answer"] and "Set the rounding times (p1130, p1136)." in dead["answer"] and dead["tr_debug"] and len(n) == 1


def test_wrapped_cause_and_numbered_steps():
    cause, steps = pipeline.row_units(["F01018             Power-up aborted more than                              1. Switch off the power supply.", "once", "2. The inverter powers up with factory settings."])
    assert cause == "Power-up aborted more than once" and steps == [("1", "Switch off the power supply."), ("2", "The inverter powers up with factory settings.")]


SEC_A = ("Commissioning\n5.6 Restoring the factory setting\n5.6.2 Restore the factory settings\n"
         "Proceed as follows to reset the inverter to factory settings:\n1. Select your drive.\n2. Go online.\n"
         "3. Open \"Drive Navigator\".\nThe inverter responds depending on the control mode that has been set and the motor\n")
SEC_B = ("running.\n4. Start the reset.\nWARNING\n5. Wait until the inverter has been reset.\nYou have reset the inverter.\n"
         "5.6.3 Restore safety functions\nSomething else entirely.")
FILL = [ch(f"filler text number {i} about cables and cooling fans", 40 + i) for i in range(3)]
PASSAGE = [ch(SEC_A, 20), ch(SEC_B, 21)] + FILL
PTR = {"Restore the factory settings": "Fabrika ayarlarını geri yükleme",
       "Proceed as follows to reset the inverter to factory settings:": "İnvertörü fabrika ayarlarına sıfırlamak için şöyle ilerleyin:",
       "Select your drive.": "Sürücünüzü seçin.", "Go online.": "Çevrimiçi olun.", "Open [L1].": "[L1] öğesini açın.",
       "The inverter responds depending on the control mode that has been set and the motor running.": "İnvertör, ayarlanan kontrol moduna ve çalışan motora göre tepki verir.",
       "Start the reset.": "Sıfırlamayı başlatın.", "Wait until the inverter has been reset.": "İnvertör sıfırlanana kadar bekleyin.",
       "You have reset the inverter.": "İnvertörü sıfırladınız."}


def passage(monkeypatch, tmp_path, q="how do I reset the inverter to factory settings", **kw):
    monkeypatch.setattr(pipeline, "AUDIT", tmp_path / "audit.jsonl")
    monkeypatch.setitem(pipeline.MIN_SCORE, "bm25", 0.1)
    return pipeline.run(q, "EQ1", retrieval.Retriever(PASSAGE), translate=lambda x: x, **kw)


def test_a_passage_runs_to_the_end_of_its_section_across_chunks(monkeypatch, tmp_path):
    out = passage(monkeypatch, tmp_path, tr_row=fake(table=PTR))
    a = out["answer"]
    assert out["answer_mode"] == "passage" and [c["page"] for c in out["citations"]] == [20, 21]
    assert "**5.6.2 Fabrika ayarlarını geri yükleme**" in a and "1. Sürücünüzü seçin." in a and "5. İnvertör sıfırlanana kadar bekleyin." in a
    assert "**⚠️ UYARI**" in a  # the signal word is never left to the model
    assert "Something else entirely" not in a and "Restore safety functions" not in a  # the next section is not part of the answer
    assert '"Drive Navigator" öğesini açın.' in a and not out["tr_debug"]
    assert "motor running." in a  # a sentence cut by the chunk boundary was joined first


def test_a_screen_label_must_stay_as_it_is(monkeypatch, tmp_path):
    bad = {"Open [L1].": "Sürücü Gezgini öğesini açın."}  # the model translated the label away: its placeholder is gone
    out = passage(monkeypatch, tmp_path, tr_row=fake(bad, table=PTR))
    assert "Sürücü Gezgini" not in out["answer"] and "ekran yazısı" in json.dumps(out["tr_debug"], ensure_ascii=False)


def test_an_approved_field_note_is_shown_as_a_note_not_as_the_manual(monkeypatch, tmp_path):
    note = ch("Saha notu (onaylı, engineer): F30002 alarmında yavaşlama süresini 20 saniyeye çıkardık.", 1, source="approved_field_note", doc="N1")
    out = run("F30002 yavaşlama süresi", monkeypatch, tmp_path, chunks=[table_chunk(TABLE), note], tr_row=fake())
    assert "**🛠️ Onaylı saha notu** `N1`" in out["answer"] and "kılavuzla çelişirse kılavuz geçerlidir" in out["answer"]
    assert "Saha notu (onaylı" not in out["answer"] and {c["source_type"] for c in out["citations"]} == {"manual", "approved_field_note"}
    other = ch("Saha notu (onaylı, engineer): kayış gerginliği kontrol edildi", 1, source="approved_field_note", doc="N2")
    assert "N2" not in run("F30002 nedir", monkeypatch, tmp_path, chunks=[table_chunk(TABLE), other])["answer"]


def test_a_typed_code_reaches_the_manuals_spelling():
    assert pipeline.normalize_codes("f1018 error, what do I do") == "F01018 error, what do I do"
    assert pipeline.normalize_codes("F-1018 hatası, a 2000 rpm, p1018") == "F01018 hatası, a 2000 rpm, p1018"
    assert pipeline.normalize_codes("alarm A7991") == "alarm A07991"


def test_model_outage_degrades_to_keyword_search_instead_of_crashing():
    import numpy as np
    import retrieval

    chunk = {"text": "F30002 DC link overvoltage\n● Increase the ramp-down time.", "doc_id": "D", "equipment_id": "EQ", "revision": "R", "effective_date": "2017-09-01",
             "status": "active", "source_type": "manual", "page": 7, "error_codes": ["F30002"], "loto_required": False}

    def down(*a, **k):
        raise ConnectionError("ollama is down")

    ret = retrieval.Retriever([chunk], np.ones((1, 4), dtype="float32"), down)
    out = pipeline.run("What does F30002 mean?", "EQ", ret, translate=down)
    assert out["behavior"] == "answer" and out["degraded"] is True and out["score_kind"] == "bm25"


def test_the_manual_language_reaches_the_row_translator():
    import numpy as np  # noqa: F401
    chunk = {"text": "F30002  DC link overvoltage\n● Check the line voltage.", "doc_id": "D", "equipment_id": "EQ", "revision": "R", "effective_date": "2017-09-01",
             "status": "active", "source_type": "manual", "page": 7, "error_codes": ["F30002"], "loto_required": False}
    ret = retrieval.Retriever([chunk])
    langs = []

    def tr(text, lang="en"):
        langs.append(lang)
        return text
    pipeline.run("F30002", "EQ", ret, loto_confirmed=True, tr_row=tr, audit_it=False, lang="de")
    assert langs and set(langs) == {"de"}


def test_a_code_typed_without_its_letter_is_found_next_to_a_fault_word(monkeypatch, tmp_path):
    out = ask("30002 hatası nedir?", fake(), monkeypatch, tmp_path)
    assert out["behavior"] != "abstain" and "F30002" in out["answer"]
    kept = [{"text": "F30002  overvoltage\np2000 reference"}]
    assert pipeline.add_letter("30002 hatası", kept) == "F30002 hatası"
    assert pipeline.add_letter("30002 nedir", kept) == "F30002 nedir"  # five digits with one match: unambiguous
    assert pipeline.add_letter("2000 rpm", kept) == "2000 rpm"  # four digits need a fault word
    assert pipeline.add_letter("99999 hatası", kept) == "99999 hatası"  # the manual has no such code: as typed


def test_a_part_question_carries_a_part_notice_and_the_answer_is_unchanged(monkeypatch, tmp_path):
    chunks = [table_chunk(TABLE + "Replace the fan 6SL3200-0AE17-5AB0 (four screws).\n")]
    plain = run("fan nasıl değişir F30002", monkeypatch, tmp_path, chunks=chunks)
    other = run("fan nasıl değişir F30002", monkeypatch, tmp_path, chunks=chunks, unit_parts={"fan": "ZZZ-9999"})
    same = run("fan nasıl değişir F30002", monkeypatch, tmp_path, chunks=chunks, unit_parts={"fan": "6SL3200-0AE17-5AB0"})
    assert [c["status"] for c in plain["part_check"]] == ["no_unit"] and [c["status"] for c in other["part_check"]] == ["mismatch"]
    assert [c["status"] for c in same["part_check"]] == ["match"]
    assert plain["answer"] == other["answer"] == same["answer"]  # the notice sits beside the answer, it never edits it
    assert run("F30002 ne demek?", monkeypatch, tmp_path, chunks=chunks)["part_check"] == []


def test_a_machine_whose_part_belongs_to_an_older_edition_is_answered_from_that_edition(monkeypatch, tmp_path):
    new = ch("9.2 Fan unit 6SL3200-0SF99-0AA0 is held by four screws. Replace the fan unit.", 40, rev="2024", date="2024-06-01")
    old = ch("9.2 Fan unit 6SL3200-0SF12-0AA0 is held by two screws. Replace the fan unit.", 38, rev="2021", date="2021-12-01")
    q = "fan unit nasıl değiştirilir"
    filler = [ch(f"Chapter {i} commissioning of the converter, parameter p{i}00 factory setting", i, rev=r, date=d) for i in (1, 2, 3) for r, d in (("2024", "2024-06-01"), ("2021", "2021-12-01"))]
    kw = dict(chunks=[new, old] + filler, translate=lambda x: "how to replace the fan unit")
    auto = run(q, monkeypatch, tmp_path, unit_parts={"fan": "6SL3200-0SF12-0AA0"}, **kw)
    assert auto["revision"] == "2021" and auto["revision_switch"] == {"from": "2024", "to": "2021"}
    assert [c["status"] for c in auto["part_check"]] == ["match"] and 38 in {c["page"] for c in auto["citations"]} and 40 not in {c["page"] for c in auto["citations"]}
    newest = run(q, monkeypatch, tmp_path, unit_parts={"fan": "6SL3200-0SF99-0AA0"}, **kw)
    assert newest["revision"] == "2024" and newest["revision_switch"] is None  # the newest edition fits: no switch
    none = run(q, monkeypatch, tmp_path, unit_parts={"fan": "ZZZ-9999"}, **kw)
    assert none["revision"] == "2024" and none["revision_switch"] is None and [c["status"] for c in none["part_check"]] == ["mismatch"]  # no edition fits: newest + warning
    pinned = run(q, monkeypatch, tmp_path, revision="2024", unit_parts={"fan": "6SL3200-0SF12-0AA0"}, **kw)
    assert pinned["revision"] == "2024" and pinned["revision_switch"] is None  # a revision the technician chose stays
    assert run(q, monkeypatch, tmp_path, **kw)["revision"] == "2024"  # no machine number: the newest, as before


def test_without_vectors_a_passage_must_cover_more_of_the_question(monkeypatch, tmp_path):
    """Ollama down -> BM25 only: a question that shares only part of its words with a page is refused (a false refusal is the safe error)."""
    page = [ch("Spindle warm-up program runs twenty minutes before the first part", 3)] + [ch(f"Chapter {i} describes coolant, doors, lamps and filters", 10 + i) for i in range(8)]
    full = "spindle warm-up program twenty minutes"
    assert run(full, monkeypatch, tmp_path, chunks=page)["behavior"] == "answer"
    half = run("spindle weather today recipe", monkeypatch, tmp_path, chunks=page)
    assert half["behavior"] == "abstain" and half["reason"].startswith("no_matching_passage")
