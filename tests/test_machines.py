import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import ollama  # noqa: E402


def test_the_question_goes_to_the_one_translation_model(monkeypatch):
    seen = []
    monkeypatch.setattr(ollama, "chat", lambda model, system, user, timeout=180, on_text=None: seen.append((model, user)) or "english question")
    assert ollama.translate("Pompa çalışmıyor, ne yapmalıyım?") == "english question"
    assert seen[0][0] == ollama.TR_MODEL and "Turkish (tr) to English (en)" in seen[0][1]
    assert ollama.translate("What is F30002?") == "What is F30002?"  # English is never sent to a model


def test_api_machine_lookup(monkeypatch, tmp_path):
    import importlib

    idx = tmp_path / "idx"
    idx.mkdir()
    (idx / "chunks.jsonl").write_text(json.dumps({"text": "x", "doc_id": "D", "equipment_id": "PUMP-1", "revision": "R", "effective_date": "2020-01-01",
                                                  "status": "active", "source_type": "manual", "page": 1, "error_codes": [], "loto_required": False}) + "\n")
    (idx / "equipment.json").write_text(json.dumps({"PUMP-1": {"name": "KSB pompa", "lang": "de"}}))
    monkeypatch.setenv("INDEX_DIR", str(idx))
    monkeypatch.setenv("WARM_CACHE", "0")
    sys.modules.pop("main", None)
    main = importlib.import_module("main")
    assert main.manual_lang("PUMP-1") == "de"
    assert main.manual_lang("OTHER") == "en"
