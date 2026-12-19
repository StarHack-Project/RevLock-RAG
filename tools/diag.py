"""Where does the time go? Run with Ollama up:  python tools/diag.py
Times the embedding model and the translator (first word and whole line), once cold and once warm, and prints what Ollama has loaded."""
import json, os, sys, time
import requests
URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "api"))
import ollama  # noqa: E402


def t(label, fn):
    t0 = time.time()
    try:
        out = fn()
        print(f"{label:34s} {time.time() - t0:6.1f}s  {str(out)[:70]!r}")
    except Exception as e:
        print(f"{label:34s} {time.time() - t0:6.1f}s  HATA {type(e).__name__}: {str(e)[:80]}")


try:
    print("Ollama'da yüklü:", [(m['name'], m.get('size_vram', 0) // 2**20, 'MB vram') for m in requests.get(f"{URL}/api/ps", timeout=5).json().get('models', [])])
except Exception as e:
    sys.exit(f"Ollama'ya ulaşılamadı: {e}")
for k in ("cold", "warm"):
    t(f"embed ({k})", lambda: len(ollama.embed("What does fault F30002 mean?")))
    first = []
    def go():
        t0 = time.time()
        return ollama.translate_row("1. Increase the ramp-down time (p1121).", lang="en", partial=lambda s: first or first.append(round(time.time() - t0, 1)))
    t(f"çeviri ({k})", go)
    print(f"   ilk kelime: {first[0] if first else '-'} s")
from concurrent.futures import ThreadPoolExecutor
def one(i): return ollama.translate_row(f"1. Check the line voltage (p0210), test {i}.", lang="en")
t0 = time.time()
with ThreadPoolExecutor(4) as ex:
    list(ex.map(one, range(4)))
print(f"4 satır aynı anda: {time.time() - t0:.1f}s (OLLAMA_NUM_PARALLEL=1 ise ~4x tek satır)")
