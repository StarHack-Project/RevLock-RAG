import json
import sys
from pathlib import Path

import jsonschema
import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "ingest"))
import build_index as bi  # noqa: E402

BASE = {"doc_id": "T1", "equipment_id": "EQ1", "revision": "R1", "effective_date": "2026-01-01",
        "supersedes": None, "status": "active", "source_type": "manual"}


def test_chunk_extracts_codes_and_loto():
    c = bi.make_chunk("F01018 Power-up aborted\nWARNING Electric shock, de-energize first", 3, BASE)
    assert c["error_codes"] == ["F01018"] and c["loto_required"] and c["page"] == 3


def test_split_keeps_rows_whole():
    rows = [f"F0{i:04d} fault row number {i} " + "x" * 80 for i in range(40)]
    parts = bi.split_text("\n".join(rows), max_chars=300)
    assert all(len(p) <= 300 + 120 for p in parts)
    assert "\n".join(parts).splitlines() == rows


def test_bad_metadata_rejected():
    with pytest.raises((jsonschema.ValidationError, ValueError)):
        bi.make_chunk("x", 1, {**BASE, "effective_date": "01/2026"})
    with pytest.raises(jsonschema.ValidationError):
        bi.make_chunk("x", 1, {**BASE, "status": "weird"})


def test_end_to_end(tmp_path):
    pdf = tmp_path / "m.pdf"
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), "F30001 Overcurrent\nCheck the motor data and the power cable connections.")
    d.new_page()  # empty page is skipped
    d.save(pdf)
    chunks = bi.ingest(str(pdf), BASE, tmp_path / "out")
    assert len(chunks) == 1 and chunks[0]["error_codes"] == ["F30001"]
    assert (tmp_path / "out" / "pages" / "T1_p1.png").exists()
    assert json.loads((tmp_path / "out" / "chunks.jsonl").read_text().splitlines()[0])["page"] == 1


def test_loto_electric_shock_only_as_warning_heading():
    assert bi.make_chunk("WARNING\nElectric shock due to interrupted protective conductor", 1, BASE)["loto_required"]
    assert not bi.make_chunk("Risk: Risk of electric shock: Measure: Safe switch off", 1, BASE)["loto_required"]


def test_fix_line_decodes_shifted_chart_text_and_strips_bullets():
    assert bi.fix_line("2XWSXW\x03FXUUHQW") == "Output current"
    assert bi.fix_line("\x14      Proceed as follows to reset") == "      Proceed as follows to reset"
    assert bi.fix_line("F01018 Power-up aborted") == "F01018 Power-up aborted"
