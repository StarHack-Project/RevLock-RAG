import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import ollama  # noqa: E402


def test_question_translator_uses_the_chosen_machine_not_the_first_manual(monkeypatch):
    seen = []
    monkeypatch.setattr(ollama, "chat", lambda model, system, user, timeout=180: seen.append(system) or "english question")
    ollama.translate("Pompa çalışmıyor", "the KSB Etanorm centrifugal pump", "Use 'seal' for 'salmastra'.")
    ollama.translate("Sürücü hatası")  # no machine: the tuned wording of the project's first manual
    assert "KSB Etanorm" in seen[0] and "salmastra" in seen[0] and "G120C" not in seen[0]
    assert "G120C" in seen[1]
    assert ollama.translate("What is F30002?", "any machine") == "What is F30002?"  # English is never sent to a model


def test_api_machine_lookup(monkeypatch, tmp_path):
    import importlib

    idx = tmp_path / "idx"
    idx.mkdir()
    (idx / "chunks.jsonl").write_text(json.dumps({"text": "x", "doc_id": "D", "equipment_id": "PUMP-1", "revision": "R", "effective_date": "2020-01-01",
                                                  "status": "active", "source_type": "manual", "page": 1, "error_codes": [], "loto_required": False}) + "\n")
    (idx / "equipment.json").write_text(json.dumps({"PUMP-1": {"name": "KSB pompa", "lang": "de", "hints": "h"}}))
    monkeypatch.setenv("INDEX_DIR", str(idx))
    monkeypatch.setenv("WARM_CACHE", "0")
    sys.modules.pop("main", None)
    main = importlib.import_module("main")
    assert main.machine("PUMP-1") == ("KSB pompa", "h", "de")
    assert main.machine("SINAMICS-G120C") == (None, "", "en")  # legacy wording for the first manual
    assert main.machine("OTHER") == ("OTHER", "", "en")
