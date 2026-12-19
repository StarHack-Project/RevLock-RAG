"""Real timings on this machine (needs Ollama and the index): every question twice, cold then warm.

    python tools/bench.py HAAS-MILL-NGC "How do I warm up the spindle?" "tool offset"
Also prints how long the model-free part takes, so you can see what is the model and what is not.
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT / "src" / "api"), str(ROOT / "src" / "guardrails")]
import json  # noqa: E402

import machine_profile  # noqa: E402
import ollama  # noqa: E402
import pipeline  # noqa: E402
import retrieval  # noqa: E402

if __name__ == "__main__":
    eq, qs = sys.argv[1], sys.argv[2:]
    idx = ROOT / "data" / "index"
    ret = retrieval.load(str(idx), embed_fn=ollama.embed)
    reg = json.loads((idx / "equipment.json").read_text(encoding="utf-8")) if (idx / "equipment.json").exists() else {}
    e = reg.get(eq, {})
    prof, name, hints, lang = machine_profile.of_machine(eq, ret.chunks, reg), e.get("name"), e.get("hints", ""), e.get("lang", "en")
    for q in qs:
        for label in ("soguk", "sicak"):
            t = time.time()
            o = pipeline.run(q, eq, ret, loto_confirmed=True, audit_it=False, tr_row=ollama.translate_row, back_row=ollama.back_row, lang=lang, prof=prof,
                             translate=lambda x: ollama.translate(x, name, hints))
            print(f"{label:6} {time.time() - t:6.1f}s  {o['behavior']}/{o['answer_mode']}  | {q}")
