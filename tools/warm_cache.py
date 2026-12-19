"""Translate every alarm/fault/parameter row of the manual ahead of time, now (needs Ollama). The API does the same in the background
when it starts (src/api/warm.py); use this to run it by hand or for a subset:

    python tools/warm_cache.py            # all codes
    python tools/warm_cache.py F300 A079  # only codes starting with these
"""
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src" / "api"))
import ollama  # noqa: E402
import retrieval  # noqa: E402
import warm  # noqa: E402

if __name__ == "__main__":
    ret = retrieval.load(str(ROOT / "data" / "index"), embed_fn=ollama.embed)
    for eq in sorted({c["equipment_id"] for c in ret.chunks if c["source_type"] == "manual"}):
        warm.warm_all(ret, eq, ollama.translate_row, ollama.back_row, prefixes=sys.argv[1:], idle=0)
