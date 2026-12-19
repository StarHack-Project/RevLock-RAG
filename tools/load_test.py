"""How many people can ask at once?   python tools/load_test.py --users 10 --rounds 3 [--api http://127.0.0.1:8000] [--user NAME]
Logs in once per simulated user with the same account, asks the questions below in random order and prints the wait until the manual's own
answer appears (defer=True: the Turkish follows later) and until the whole Turkish answer is done. The password is read from the LOAD_PASSWORD
environment variable, never from the command line. Needs a running API; with the real model this measures the real thing."""
import argparse
import os
import random
import statistics
import sys
import threading
import time

import requests

Q = {"HAAS-MILL-NGC": ["M kodları nelerdir?", "spindle warm-up", "alarm 108 nedir", "G54 nedir"],
     "SINAMICS-G120C": ["F30002 hatası nedir?", "F30001 nedir", "A07991 nedir", "p0210 nedir"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--user", default="tech1")
    ap.add_argument("--equipment", default="SINAMICS-G120C")
    ap.add_argument("--users", type=int, default=5)
    ap.add_argument("--rounds", type=int, default=3)
    a = ap.parse_args()
    pw = os.environ.get("LOAD_PASSWORD") or sys.exit("LOAD_PASSWORD ortam değişkenini ayarla")
    tok = requests.post(f"{a.api}/login", json={"username": a.user, "password": pw}, timeout=20).json()["token"]
    h = {"Authorization": "Bearer " + tok}
    first, full, errors, lock = [], [], [], threading.Lock()

    def worker():
        for _ in range(a.rounds):
            q = random.choice(Q.get(a.equipment, Q["SINAMICS-G120C"]))
            t0 = time.time()
            try:
                r = requests.post(f"{a.api}/ask", headers=h, json={"query": q, "equipment_id": a.equipment, "defer": True}, timeout=120)
                r.raise_for_status()
                t1, out = time.time() - t0, r.json()
                if out.get("job"):
                    while True:
                        j = requests.get(f"{a.api}/ask/{out['job']}", headers=h, timeout=60).json()
                        if j["done"]:
                            break
                        time.sleep(0.25)
                with lock:
                    first.append(t1)
                    full.append(time.time() - t0)
            except Exception as e:
                with lock:
                    errors.append(type(e).__name__)

    ts = [threading.Thread(target=worker) for _ in range(a.users)]
    t0 = time.time()
    [t.start() for t in ts]
    [t.join() for t in ts]
    pct = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(len(xs) * p))] if xs else float("nan")
    print(f"{a.users} eşzamanlı kullanıcı x {a.rounds} soru, toplam {time.time() - t0:.1f} sn, hata: {len(errors)} {sorted(set(errors))}")
    for name, xs in (("kılavuz cevabı görünene kadar", first), ("tüm Türkçe bitene kadar", full)):
        if xs:
            print(f"  {name}: ortanca {statistics.median(xs):.2f} sn, %95 {pct(xs, 0.95):.2f} sn, en yavaş {max(xs):.2f} sn")


if __name__ == "__main__":
    main()
