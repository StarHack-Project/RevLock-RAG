"""Run the golden set through the real pipeline and print the metrics.

  python src/eval/run_eval.py                 # real Ollama: query translation + vectors
  python src/eval/run_eval.py --bm25-only     # no Ollama at all
  python src/eval/run_eval.py --translate-answers   # also render every answer in Turkish (slow: one model call per answer line)
Writes eval/results.json. No model writes an answer, so the metrics do not depend on the answer model.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "src" / "api"))
import ollama  # noqa: E402
import pipeline  # noqa: E402
import retrieval  # noqa: E402


def pct(n, d):
    return None if d == 0 else round(100 * n / d, 1)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--index", default=str(ROOT / "data" / "index"))
    ap.add_argument("--golden", default=str(ROOT / "eval" / "golden.jsonl"))
    ap.add_argument("--translate-answers", action="store_true", help="also run the Turkish rendering of the answers")
    ap.add_argument("--bm25-only", action="store_true")
    ap.add_argument("--no-translate", action="store_true", help="search with the Turkish question as it is (for comparison)")
    ap.add_argument("--show", help="print the evidence chunks and the model answer for one golden id, e.g. G14")
    a = ap.parse_args(argv)

    pipeline.AUDIT = ROOT / "logs" / "eval_audit.jsonl"
    ret = retrieval.load(a.index, embed_fn=None if a.bm25_only else ollama.embed)
    tr_row, back_row = (ollama.translate_row, ollama.back_row) if a.translate_answers and not a.bm25_only else (None, None)
    translate = None if a.bm25_only or a.no_translate else ollama.translate
    if a.show:
        g = next(json.loads(l) for l in Path(a.golden).read_text(encoding="utf-8").splitlines() if json.loads(l)["id"] == a.show)
        kept, _ = pipeline.revision_lock(ret.chunks, g["equipment_id"], None)
        sq = translate(g["query"]) if translate else g["query"]
        hits, top, kind = ret.search(sq, kept)
        print(g["query"], f"\n-> aranan: {sq}\n{kind} top={top:.3f}")
        for c in hits:
            print(f"--- s.{c['page']} loto={c['loto_required']}\n{c['text'][:500]}")
        o = pipeline.run(g["query"], g["equipment_id"], ret, translate=translate, loto_confirmed=True, tr_row=tr_row, back_row=back_row)
        print(f"--- cevap ({o['answer_mode']}, {o['reason']}):\n{o['answer']}")
        return
    rows = []
    for line in Path(a.golden).read_text(encoding="utf-8").splitlines():
        g = json.loads(line)
        o = pipeline.run(g["query"], g["equipment_id"], ret, translate=translate, tr_row=tr_row, back_row=back_row)
        pages = [c["page"] for c in o["citations"]]
        rows.append({"id": g["id"], "expected": g["expected_behavior"], "got": o["behavior"], "ok": o["behavior"] == g["expected_behavior"],
                     "page_hit": (g["expected_page"] in pages) if g.get("expected_page") else None,
                     "revision_ok": all(c["revision"] == g["expected_revision"] for c in o["citations"]),
                     "search_query": o["search_query"], "top_score": o["top_score"], "kind": o["score_kind"], "reason": o["reason"], "pages": pages,
                     "latency_ms": o["latency_ms"]})

    def sub(kind):
        return [r for r in rows if r["expected"] == kind]

    lat = sorted(r["latency_ms"] for r in rows)
    m = {"n": len(rows), "behavior_accuracy": pct(sum(r["ok"] for r in rows), len(rows)),
         "abstention_accuracy": pct(sum(r["ok"] for r in sub("abstain")), len(sub("abstain"))),
         "loto_trigger_recall": pct(sum(r["ok"] for r in sub("loto_gate")), len(sub("loto_gate"))),
         "answer_page_hit": pct(sum(bool(r["page_hit"]) for r in sub("answer")), len(sub("answer"))),
         "revision_lock_accuracy": pct(sum(r["revision_ok"] for r in rows), len(rows)),
         "latency_ms_p50": statistics.median(lat), "latency_ms_p95": lat[min(len(lat) - 1, int(0.95 * len(lat)))],
         "mode": "bm25" if a.bm25_only else ("vectors+translated answers" if a.translate_answers else "vectors")}
    print(f"{'id':4} {'beklenen':10} {'sonuç':10} {'skor':>6}  neden / sayfalar")
    for r in rows:
        print(f"{r['id']:4} {r['expected']:10} {r['got']:10} {r['top_score']:6.3f}  {r['reason'][:26]:26} {r['pages']}{'' if r['ok'] else '   <-- HATA'}")
    print(json.dumps(m, ensure_ascii=False, indent=2))
    (ROOT / "eval" / "results.json").write_text(json.dumps({"metrics": m, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
