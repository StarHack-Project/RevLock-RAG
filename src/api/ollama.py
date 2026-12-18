"""Local Ollama calls. 127.0.0.1 only: this is the single network hop of the whole system."""
import os

import requests

URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")

SYSTEM = ("Sen bir endüstriyel bakım asistanısın. SADECE verilen KANIT parçalarından cevap ver. "
          "Her cümlenin sonuna kaynağı [s.SAYFA] biçiminde yaz; saha notlarını [not:NOT_ID] biçiminde yaz. Saha notu kılavuz değildir, kılavuzla çelişirse kılavuz geçerlidir. Kanıtta olmayan hiçbir değeri, kodu veya adımı uydurma. "
          "Cevap kanıtta yoksa tam olarak şunu yaz: Kanıt yetersiz — Mühendise Devret")


def embed(text):
    r = requests.post(f"{URL}/api/embed", json={"model": EMBED_MODEL, "input": [text]}, timeout=60)
    r.raise_for_status()
    return r.json()["embeddings"][0]


def llm(query, hits):
    tag = lambda c: f"[s.{c['page']}]" if c["source_type"] == "manual" else f"[not:{c['doc_id']}]"
    evidence = "\n\n".join(f"{tag(c)} {c['text']}" for c in hits)
    r = requests.post(f"{URL}/api/chat", timeout=300, json={
        "model": LLM_MODEL, "stream": False, "options": {"temperature": 0},
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": f"KANIT:\n{evidence}\n\nSORU: {query}"}]})
    r.raise_for_status()
    return r.json()["message"]["content"].strip()


TRANSLATE_SYSTEM = ("Translate the user's industrial maintenance question into English for searching a technical manual. "
                    "Keep codes such as F01018, A07800 or p0294 exactly as written. Output only the translation.")


def translate(query):
    r = requests.post(f"{URL}/api/chat", timeout=120, json={
        "model": LLM_MODEL, "stream": False, "options": {"temperature": 0},
        "messages": [{"role": "system", "content": TRANSLATE_SYSTEM}, {"role": "user", "content": query}]})
    r.raise_for_status()
    return r.json()["message"]["content"].strip()
