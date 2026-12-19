import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
for sub in ("quarantine", "api", "guardrails"):
    sys.path.insert(0, str(ROOT / "src" / sub))
import parts  # noqa: E402
import units  # noqa: E402

EVIDENCE = "Fan replacement\nFan unit 6SL3200-0AE17-5AB0 is fixed with four screws."


@pytest.fixture(autouse=True)
def file(tmp_path, monkeypatch):
    monkeypatch.setattr(units, "PATH", tmp_path / "units.json")


def one(q, unit_parts, ev=EVIDENCE):
    return parts.check(q, ev, unit_parts)


def test_only_part_questions_are_checked():
    assert one("F30002 ne demek?", {}) == [] and one("fan nasıl değiştirilir?", {})[0]["part"] == "Fan"
    assert {c["part"] for c in one("kapak vidası nasıl sökülür?", None)} == {"Vida / cıvata", "Kapak / kasa"}


def test_the_registered_model_is_compared_with_the_models_the_page_names():
    assert one("fan değişimi", {"fan": "6SL3200-0AE17-5AB0"})[0]["status"] == "match"
    assert one("fan değişimi", {"fan": "6sl3200 0ae17 5ab0"})[0]["status"] == "match"  # spacing and case do not matter
    assert one("fan değişimi", {"fan": "6SL3200-9ZZ99-1XX1"})[0]["status"] == "mismatch"
    assert one("fan değişimi", {"fan": "ABC-12345"}, "Fan replacement, no part number here")[0]["status"] == "unverifiable"
    assert one("fan değişimi", {"screw": "M4"})[0]["status"] == "unregistered"
    assert one("fan değişimi", None)[0]["status"] == "no_unit"


def test_a_technician_entry_waits_for_an_engineer_and_the_newest_approved_entry_wins():
    t = units.submit("EQ1", "m-001", "fan", "OLD-1234", "tech1", "technician")
    assert t["status"] == "pending_review" and units.lookup("EQ1", "M-001") == {}  # pending entries are never used
    with pytest.raises(ValueError, match="self_review"):
        units.review(t["rec_id"], "tech1", "approved")
    units.review(t["rec_id"], "eng1", "approved")
    assert units.lookup("EQ1", " m-001 ") == {"fan": ["OLD-1234"]}
    e = units.submit("EQ1", "M-001", "fan", "NEW-5678", "eng1", "engineer")
    assert e["status"] == "approved" and units.lookup("EQ1", "M-001") == {"fan": ["NEW-5678"]}
    assert units.lookup("EQ2", "M-001") == {} and units.unit_numbers("EQ1") == ["M-001"]
    with pytest.raises(ValueError, match="already_reviewed"):
        units.review(t["rec_id"], "eng2", "rejected")


def test_bad_input_is_refused():
    for args in (("EQ1", "!", "fan", "MODEL-1", "tech1", "technician"), ("EQ1", "M-1", "fan", "x", "tech1", "technician")):
        with pytest.raises(ValueError):
            units.submit(*args)
    assert units.lookup("EQ1", "!!") == {}


def test_two_different_screws_of_one_machine_are_two_entries_and_either_model_may_match():
    units.submit("EQ1", "13", "screw", "M4-2021", "eng1", "engineer", label="sol alt vida", note="2021 yapım, teyit edildi")
    units.submit("EQ1", "13", "screw", "M5-STD", "eng1", "engineer", label="üst vida")
    units.submit("EQ1", "13", "screw", "M4-2022", "eng1", "engineer", label="Sol alt vida")  # same place again: the newest replaces it
    assert sorted(units.lookup("EQ1", "13")["screw"]) == ["M4-2022", "M5-STD"]
    assert one("vida nasıl sökülür", units.lookup("EQ1", "13"), "Remove the screw M5-STD with a torx")[0]["status"] in ("match", "unverifiable")
    assert one("vida nasıl sökülür", {"screw": ["M4-2022", "M5-STD"]}, "Use screw 6SL3200-0AE17-5AB0")[0]["status"] == "mismatch"
    rec = units.list_records("EQ1")[0]
    assert rec["label"] == "sol alt vida" and rec["note"].startswith("2021")


def test_a_remark_instead_of_an_order_number_is_shown_not_compared():
    out = one("vida nasıl sökülür", {"screw": ["2021 model, M4"]}, "Remove screw 6SL3200-0AE17-5AB0.")
    assert out[0]["status"] == "recorded" and "2021 model, M4" in out[0]["note"]
    mixed = one("vida nasıl sökülür", {"screw": ["2021 model, M4", "93-1234"]}, "Remove screw 6SL3200-0AE17-5AB0.")
    assert mixed[0]["status"] == "mismatch"  # one comparable number is enough to compare
