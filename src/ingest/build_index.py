"""Ingest a manual PDF into chunks.jsonl (+ page PNGs, + optional local embeddings).

Only talks to localhost (Ollama) and only with --embed. No other network access.
"""
import argparse
import datetime
import json
import re
import sys
from pathlib import Path

import jsonschema
import pymupdf

SCHEMA = json.loads((Path(__file__).parents[2] / "schemas" / "chunk_metadata.json").read_text(encoding="utf-8"))
CODE_RE = re.compile(r"\b[A-Za-z]\d{3,6}\b")  # any one-letter + digits identifier; the exact shapes of a machine are in its profile
sys.path.insert(0, str(Path(__file__).parents[1] / "guardrails"))
from loto_gate import HAZARD_TEXT as LOTO_RE  # noqa: E402  one definition of "energy/hazard warning" for ingest and for the gate
MAX_CHARS = 900
CTRL = re.compile(r"[\x00-\x08\x0b-\x1f]")


def fix_line(line):
    """Chart and figure text in this PDF comes out shifted by 29 ('2XWSXW' is 'Output'), a third of all chunks: decode it.
    A line that is mostly normal text with a stray bullet glyph just loses the glyph."""
    if not CTRL.search(line):
        return line
    letters = [c for c in line if c.isalpha()]
    if letters and sum(c.islower() and c.isascii() for c in letters) / len(letters) > 0.15:
        return CTRL.sub("", line)
    # shortcut: a shifted line with no control character at all is not detected, so some chart labels stay garbled
    return "".join(chr(ord(c) + 29) if 3 <= ord(c) <= 98 else c for c in line)


def split_text(text, max_chars=MAX_CHARS):
    """Greedy split on line boundaries so a table row is never cut in half."""
    chunks, cur = [], ""
    for line in (l.strip() for l in text.splitlines()):
        if not line:
            continue
        if cur and len(cur) + len(line) + 1 > max_chars:
            chunks.append(cur)
            cur = ""
        cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)
    return chunks


def make_chunk(text, page, base):
    meta = {**base, "page": page, "error_codes": sorted(set(CODE_RE.findall(text))), "loto_required": bool(LOTO_RE.search(text))}
    datetime.date.fromisoformat(meta["effective_date"])  # schema's "format" is not enforced by default
    jsonschema.validate(meta, SCHEMA)  # reject bad metadata at ingest, not at query time
    return {"text": text, **meta}


def ingest(pdf, base, out, png_dpi=110, keep=()):
    """keep: chunks of OTHER documents already in the index; they are written back first, so a second manual never replaces the first."""
    out = Path(out)
    pages_dir = out / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    chunks = []
    doc = pymupdf.open(pdf)
    for i, page in enumerate(doc, 1):
        text = "\n".join(fix_line(l) for l in page.get_text("text", sort=True).split("\n"))  # not splitlines(): it also splits on \x1c-\x1e
        if len(text.strip()) < 20:
            continue  # figure-only page
        page.get_pixmap(dpi=png_dpi).save(pages_dir / f"{base['doc_id']}_p{i}.png")
        chunks += [make_chunk(t, i, base) for t in split_text(text)]
    (out / "chunks.jsonl").write_text("\n".join(json.dumps(c, ensure_ascii=False) for c in [*keep, *chunks]) + "\n", encoding="utf-8")
    return chunks


def embed(chunks, model="bge-m3", url="http://127.0.0.1:11434/api/embed", batch=16):
    import numpy as np
    import requests

    vecs = []
    for i in range(0, len(chunks), batch):
        r = requests.post(url, json={"model": model, "input": [c["text"] for c in chunks[i:i + batch]]}, timeout=120)
        r.raise_for_status()
        vecs += r.json()["embeddings"]
    return np.array(vecs, dtype="float32")


def existing(out):
    """(chunks, vectors or None) already in the index directory."""
    import numpy as np

    d = Path(out)
    chunks = [json.loads(l) for l in (d / "chunks.jsonl").read_text(encoding="utf-8").splitlines()] if (d / "chunks.jsonl").exists() else []
    return chunks, (np.load(d / "embeddings.npy") if (d / "embeddings.npy").exists() else None)


def register(out, equipment_id, name, lang, hints, prof=None):
    """data/index/equipment.json: what the UI shows for a machine and how its questions and answers are translated."""
    f = Path(out) / "equipment.json"
    reg = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    reg[equipment_id] = {**reg.get(equipment_id, {}), "name": name or reg.get(equipment_id, {}).get("name") or equipment_id,
                         "lang": lang, **({"hints": hints} if hints else {}), **({"profile": prof} if prof else {})}
    f.write_text(json.dumps(reg, ensure_ascii=False, indent=1), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--doc-id", required=True)
    ap.add_argument("--equipment", required=True)
    ap.add_argument("--revision", required=True)
    ap.add_argument("--effective-date", required=True, help="YYYY-MM-DD")
    ap.add_argument("--status", default="active", choices=["active", "superseded", "draft"])
    ap.add_argument("--supersedes", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--embed", action="store_true", help="also write embeddings via local Ollama (bge-m3)")
    ap.add_argument("--name", help="machine name shown in the UI, e.g. 'Siemens SINAMICS G120C frequency converter'")
    ap.add_argument("--lang", default="en", help="language of the manual (en, de, fr, ...): the answer is translated from it")
    ap.add_argument("--hints", help="optional English sentence for the question translator, e.g. 'Use the manual's words: ...'")
    a = ap.parse_args(argv)
    base = {"doc_id": a.doc_id, "equipment_id": a.equipment, "revision": a.revision, "effective_date": a.effective_date,
            "supersedes": a.supersedes, "status": a.status, "source_type": "manual"}
    import numpy as np

    old, old_vecs = existing(a.out)  # adding a manual keeps the others; re-adding the same doc_id replaces only that document
    idx = [i for i, c in enumerate(old) if c["doc_id"] != a.doc_id]
    if old_vecs is not None and len(old_vecs) != len(old):
        sys.exit("embeddings.npy, chunks.jsonl ile uyumsuz: indeksi sıfırdan kur (klasörü sil).")
    if idx and old_vecs is None and a.embed:
        sys.exit("Mevcut indeks vektörsüz: tüm kılavuzları --embed ile yeniden kur ya da bunu --embed olmadan ekle.")
    if idx and old_vecs is not None and not a.embed:
        sys.exit("Mevcut indeks vektörlü: yeni kılavuzu da --embed ile ekle (aksi halde arama bozulur).")
    keep = [old[i] for i in idx]
    chunks = ingest(a.pdf, base, a.out, keep=keep)
    vecs = None
    if a.embed:
        new = embed(chunks)
        vecs = new if not idx else np.vstack([old_vecs[idx], new])
        np.save(Path(a.out) / "embeddings.npy", vecs)
    elif (Path(a.out) / "embeddings.npy").exists():
        (Path(a.out) / "embeddings.npy").unlink()  # nothing else in the index: stale vectors of a replaced document
    sys.path.insert(0, str(Path(__file__).parents[1] / "api"))
    import machine_profile  # the machine's own code shapes, page footer and "not about this machine" threshold, learned from its manual

    mine = [i for i, c in enumerate([*keep, *chunks]) if c["equipment_id"] == a.equipment]
    prof = machine_profile.derive([[*keep, *chunks][i] for i in mine])
    if vecs is not None:
        prof.min_cosine = machine_profile.calibrate(vecs[mine], lambda t: embed([{"text": t}])[0])
    register(a.out, a.equipment, a.name, a.lang, a.hints, prof.dump())
    print("profil:", prof.dump())
    print(f"{len(chunks)} chunks, {len({c['page'] for c in chunks})} pages -> {a.out}")


if __name__ == "__main__":
    sys.exit(main())
