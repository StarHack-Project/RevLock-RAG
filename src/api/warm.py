"""Translate every alarm/fault/parameter row of the manual ahead of time, in the background, while nobody is asking.

It runs the normal pipeline for each code, so data/cache/chat.jsonl ends up with exactly what a technician's question would
produce, and "F30002 ne demek?" answers in seconds. Nothing here changes an answer: it only fills the cache.
"""
import re
import threading
import time

import pipeline

ROW = re.compile(r"^([AF]\d{5}|[pr]\d{4})\s{2,}\S", re.M)
IDLE = 30  # seconds without a question before the next code is warmed
progress = {"done": 0, "total": 0, "running": False}


def codes_of(retriever, equipment_id, prefixes=()):
    found = {m for c in retriever.chunks if c["source_type"] == "manual" and c["equipment_id"] == equipment_id for m in ROW.findall(c["text"])}
    return sorted(c for c in found if not prefixes or any(c.lower().startswith(p.lower()) for p in prefixes))


def warm_all(retriever, equipment_id, tr_row, back_row, busy=lambda: False, stop=lambda: False, prefixes=(), idle=IDLE, log=print, lang="en"):
    codes = codes_of(retriever, equipment_id, prefixes)
    progress.update(done=0, total=len(codes), running=True)
    t0 = time.time()
    for code in codes:
        while busy() and not stop():  # a technician's question always goes first
            time.sleep(idle / 6)
        if stop():
            break
        while True:
            t = time.time()
            o = pipeline.run(code, equipment_id, retriever, loto_confirmed=True, user="warm", tr_row=tr_row, back_row=back_row, audit_it=False, lang=lang)
            if not any(f.get("line") == "(tüm istek)" for f in o["tr_debug"]):  # the model was down: wait and try this code again
                break
            if stop():
                return
            time.sleep(60)
        progress["done"] += 1
        log(f"[{progress['done']}/{len(codes)}] {code} {o['answer_mode']} {time.time() - t:.0f}s (toplam {time.time() - t0:.0f}s)")
    progress["running"] = False


def start(retriever_fn, equipment_ids, tr_row, back_row, busy, log=print, lang_of=lambda eq: "en"):
    """Daemon thread: warms each equipment's codes once after the API is up."""
    def work():
        for eq in equipment_ids:
            warm_all(retriever_fn(), eq, tr_row, back_row, busy=busy, log=log, lang=lang_of(eq))
    threading.Thread(target=work, daemon=True, name="warm-cache").start()
