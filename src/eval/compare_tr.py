"""Choose the TranslateGemma size by measurement: the same real manual lines go through every model and each Turkish line
is checked by trans.py. The checks catch wrong numbers, flipped directions, wrong terms, foreign script and cut sentences;
they do not judge style, so read eval/tr_compare.md before choosing.

  ollama pull translategemma:12b
  python src/eval/compare_tr.py translategemma:4b translategemma:12b
Then, before starting the API (PowerShell):  $env:TR_MODEL="translategemma:12b" ; python src/serve.py
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src" / "api"))
import ollama  # noqa: E402
import trans  # noqa: E402

PAGES = (155, 215, 361, 365, 373, 415)  # procedure, description, alarm tables, safety text, technical data
GERMAN = ["Schalten Sie den Umrichter aus und warten Sie fünf Minuten.", "Prüfen Sie die Netzspannung (p0210) vor dem Einschalten.",
          "Der Motor darf nicht länger als 10 s im Stillstand betrieben werden.", "Ziehen Sie die Klemmen mit 0,5 Nm fest."]


def sample(index):
    chunks = [json.loads(l) for l in (Path(index) / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    out = []
    for p in PAGES:
        c = next((c for c in chunks if c["page"] == p and c["source_type"] == "manual"), None)
        if c:
            out += [u["text"] for u in trans.units_of(c["text"], pdf=True, crumbs=True) if u["kind"] in ("p", "h")][:9]
    return out


def main():
    models = sys.argv[1:] or [ollama.TR_MODEL]
    lines = sample(ROOT / "data" / "index")
    report = ["# Çeviri modeli karşılaştırması\n", f"{len(lines)} İngilizce kılavuz satırı + {len(GERMAN)} Almanca satır\n",
              "| model | geçen satır | süre (s) |", "|---|---|---|"]
    detail = []
    for m in models:
        ollama.TR_MODEL = m
        try:
            ollama.translate_row("1. Check the line voltage.")  # load the model before the clock starts
            t0 = time.time()
            en, fe = trans.translate_units(lines, ollama.translate_row, "en", True)
            de, fd = trans.translate_units(GERMAN, ollama.translate_row, "de", False)
            secs = round(time.time() - t0)
        except Exception as e:
            report.append(f"| {m} | çalışmadı: {type(e).__name__} | |")
            print(m, "çalışmadı:", e)
            continue
        ok = sum(bool(x) for x in en + de)
        report.append(f"| {m} | {ok}/{len(lines) + len(GERMAN)} | {secs} |")
        print(f"{m}: {ok}/{len(lines) + len(GERMAN)} satır kontrolden geçti, {secs} s")
        detail.append(f"\n## {m}\n")
        for src, t in zip(lines + GERMAN, en + de):
            detail.append(f"- {src}\n  - {t or '**(geçemedi, kaynak dilde kalır)**'}")
        for f in fe + fd:
            detail.append(f"- ❌ `{f['line']}` → {f.get('got')!r}: {f['why']}")
    (ROOT / "eval").mkdir(exist_ok=True)
    (ROOT / "eval" / "tr_compare.md").write_text("\n".join(report + detail) + "\n", encoding="utf-8")
    print("Ayrıntı: eval/tr_compare.md (Türkçeyi kendin oku, en doğal olanı seç)")


if __name__ == "__main__":
    main()
