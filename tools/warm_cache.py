"""Translate the whole manual ahead of time, now (needs Ollama): example questions, every alarm/fault/parameter row, every section.
After one full run every answer comes from data/cache/chat.jsonl in milliseconds; only the question itself still goes to the model.
The API does the same in the background when it starts (src/api/warm.py); use this to do it all at once, e.g. overnight before a demo:

    python tools/warm_cache.py            # everything
    python tools/warm_cache.py F300 A079  # only codes starting with these (no sections)

Stop it any time; a re-run skips what is already done.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
os.chdir(ROOT)  # main.py reads data/index relative to the repo root
sys.path.insert(0, str(ROOT / "src" / "api"))
import main  # noqa: E402  the API's own machine settings, so the cache holds exactly what a question will ask for
import ollama  # noqa: E402
import warm  # noqa: E402

if __name__ == "__main__":
    for eq in sorted({c["equipment_id"] for c in main.base.chunks if c["source_type"] == "manual"}):
        warm.warm_all(main.base, eq, ollama.translate_row, prefixes=sys.argv[1:], idle=0, lang=main.manual_lang(eq), prof=main.PROFILES.get(eq),
                      translate=ollama.translate, questions=main.EQUIP.get(eq, {}).get("examples", []))
