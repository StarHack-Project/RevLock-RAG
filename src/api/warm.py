"""Translate a machine's manual ahead of time, in the background, while nobody is asking.

Three steps per machine, most useful first: its example questions (the whole pipeline, question translation included), every
table row with a code, then every section passage (in page order). It runs the normal pipeline functions, so data/cache/chat.jsonl
ends up with exactly what a technician's question would produce, and the same question later answers in seconds.
Nothing here changes an answer: it only fills the cache. It waits for a quiet moment and a technician's question always goes first.
"""
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import machine_profile
import pipeline
import trans
from revision_lock import revision_lock

IDLE = 30  # seconds without a question before the next item is warmed
# items translated at once: most rows are 2-4 lines, so one item at a time left Ollama's parallel slots half idle (GPU at 56%)
WORKERS = int(os.getenv("WARM_PARALLEL", "3"))
progress = {"done": 0, "total": 0, "running": False}


def codes_of(retriever, equipment_id, prefixes=(), prof=None):
    row = re.compile(r"^(" + (prof or machine_profile.DEFAULT).code + r")\s{2,}\S", re.M)
    found = {m for c in retriever.chunks if c["source_type"] == "manual" and c["equipment_id"] == equipment_id for m in row.findall(c["text"])}
    return sorted(c for c in found if not prefixes or any(c.lower().startswith(p.lower()) for p in prefixes))


def passage_starts(retriever, equipment_id, prof=None):
    """Chunks that open a numbered section: where a section answer starts."""
    token = machine_profile.CURRENT.set(prof or machine_profile.DEFAULT)
    try:
        return [c for c in retriever.chunks if c["source_type"] == "manual" and c["equipment_id"] == equipment_id and c["status"] == "active"
                and (u := trans.units_of(c["text"], pdf=True, crumbs=True)) and u[0]["kind"] == "h"]
    finally:
        machine_profile.CURRENT.reset(token)


def warm_all(retriever, equipment_id, tr_row, busy=lambda: False, stop=lambda: False, prefixes=(), idle=IDLE, log=print, lang="en",
             prof=None, translate=None, questions=(), passages=True, workers=None):
    prof = prof or machine_profile.DEFAULT
    codes, starts = codes_of(retriever, equipment_id, prefixes, prof), (passage_starts(retriever, equipment_id, prof) if passages and not prefixes else [])
    kept, _ = revision_lock(retriever.chunks, equipment_id)
    jobs = [(q, lambda q=q: pipeline.run(q, equipment_id, retriever, loto_confirmed=True, user="warm", tr_row=tr_row, audit_it=False,
                                          lang=lang, translate=translate, prof=prof)["tr_debug"]) for q in questions]
    jobs += [(c, lambda c=c: pipeline.run(c, equipment_id, retriever, loto_confirmed=True, user="warm", tr_row=tr_row, audit_it=False,
                                          lang=lang, prof=prof)["tr_debug"]) for c in codes]

    def passage(c):
        token = machine_profile.CURRENT.set(prof)
        try:
            return pipeline.format_passage(c, kept, tr_row, lang)[1]
        finally:
            machine_profile.CURRENT.reset(token)
    jobs += [(f"s.{c['page']}", lambda c=c: passage(c)) for c in starts]
    progress.update(done=0, total=len(jobs), running=True)
    t0, lock = time.time(), threading.Lock()

    def one(job):
        name, fn = job
        while busy() and not stop():  # a technician's question always goes first
            time.sleep(idle / 6)
        if stop():
            return
        while True:
            t = time.time()
            try:
                fails = fn()
            except Exception as e:  # one bad item must not stop warming the rest
                log(f"{equipment_id} {name}: {type(e).__name__}: {e}")
                fails = []
            if not any(f.get("line") == "(tüm istek)" for f in fails):  # the model was down: wait and try this item again
                break
            if stop():
                return
            time.sleep(60)
        with lock:
            progress["done"] += 1
            log(f"[{progress['done']}/{len(jobs)}] {equipment_id} {name} {time.time() - t:.0f}s (toplam {time.time() - t0:.0f}s)")
    with ThreadPoolExecutor(max(1, workers or WORKERS)) as ex:  # jobs start in list order: example questions first
        list(ex.map(one, jobs))
    progress["running"] = False


def start(retriever_fn, equipment_ids, tr_row, busy, log=print, lang_of=lambda eq: "en", prof_of=lambda eq: None, translate_of=lambda eq: None,
          questions_of=lambda eq: ()):
    """Daemon thread: warms each equipment once after the API is up."""
    def work():
        for eq in equipment_ids:
            warm_all(retriever_fn(), eq, tr_row, busy=busy, log=log, lang=lang_of(eq), prof=prof_of(eq), translate=translate_of(eq), questions=questions_of(eq),
                     workers=1)  # inside the API: one item at a time, so a question never queues behind several in-flight items
    threading.Thread(target=work, daemon=True, name="warm-cache").start()
