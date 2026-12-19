"""Learn every machine's profile (code shapes, page footer, off-topic threshold) from the index it already has and store it in
data/index/equipment.json. build_index.py does this for each new manual; use this for manuals ingested earlier.

    python tools/profile_machines.py            # needs Ollama (bge-m3) for the threshold
    python tools/profile_machines.py --no-embed # shapes and footer only
The project's first manual (SINAMICS-G120C) keeps its tuned values unless you name it: python tools/profile_machines.py SINAMICS-G120C
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "src" / "api"))
import machine_profile  # noqa: E402
import retrieval  # noqa: E402

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    embed_it = "--no-embed" not in sys.argv
    if embed_it:
        import ollama
    idx = ROOT / "data" / "index"
    ret = retrieval.load(str(idx), embed_fn=ollama.embed if embed_it else None)
    f = idx / "equipment.json"
    reg = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    for eq in sorted({c["equipment_id"] for c in ret.chunks if c["source_type"] == "manual"}):
        if eq == "SINAMICS-G120C" and eq not in args and "profile" not in reg.get(eq, {}):
            continue
        rows = [i for i, c in enumerate(ret.chunks) if c["equipment_id"] == eq]
        prof = machine_profile.derive([ret.chunks[i] for i in rows])
        if embed_it and ret.vecs is not None:
            prof.min_cosine = machine_profile.calibrate(ret.vecs[rows], ollama.embed)
        reg[eq] = {**reg.get(eq, {"name": eq, "lang": "en"}), "profile": prof.dump()}
        print(eq, prof.dump())
    f.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")
