"""Local Ollama calls. 127.0.0.1 only: this is the single network hop of the whole system.

One model, TranslateGemma, does all the translating: the question into English for the search, manual lines and free text
into Turkish. It never answers a question. trans.py checks every line it returns.
"""
import hashlib
import json
import os
import re
import threading
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
# TranslateGemma: the fastest and most natural Turkish in the 52-line comparison (eval/tr_compare.md). Another size: translategemma:12b.
TR_MODEL = os.getenv("TR_MODEL", "translategemma:4b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
NAMES = {"en": ("English", "en"), "de": ("German", "de"), "fr": ("French", "fr"), "es": ("Spanish", "es"), "it": ("Italian", "it"),
         "ru": ("Russian", "ru"), "ar": ("Arabic", "ar"), "zh": ("Chinese", "zh-Hans"), "ja": ("Japanese", "ja"), "ko": ("Korean", "ko"),
         "tr": ("Turkish", "tr")}


# Same model + same text at temperature 0 gives the same answer, so a repeated line is served from disk instead of asking the model again.
CACHE = Path(os.getenv("CHAT_CACHE", "data/cache/chat.jsonl"))
NUM_CTX = int(os.getenv("NUM_CTX", "4096"))  # a numbered batch of short lines needs far less than 8192; a smaller context is faster and uses less VRAM
EMBED_CPU = os.getenv("EMBED_CPU", "0") == "1"  # bge-m3 (~1.2 GB) fits next to the one 2.9 GB translator; on the CPU its calls timed out (60 s)
PARALLEL = int(os.getenv("TR_PARALLEL", "4"))  # per-line TranslateGemma calls in flight; set OLLAMA_NUM_PARALLEL on the Ollama side too
_mem, _lock = {}, threading.Lock()


def _key(*parts):
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _cached():
    with _lock:
        if not _mem and CACHE.exists():
            for line in CACHE.read_text(encoding="utf-8").splitlines():
                try:
                    k, v = json.loads(line)
                    _mem[k] = v
                except ValueError:
                    pass  # a half-written last line after a crash
            _mem.setdefault("", "")
        return _mem


def _remember(k, v):
    with _lock:
        _mem[k] = v
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        with CACHE.open("a", encoding="utf-8") as f:
            f.write(json.dumps([k, v], ensure_ascii=False) + "\n")


@lru_cache(maxsize=256)
def _embed(text):
    opts = {"options": {"num_gpu": 0}} if EMBED_CPU else {}
    r = requests.post(f"{URL}/api/embed", json={"model": EMBED_MODEL, "input": [text], "keep_alive": "30m", **opts}, timeout=60)
    r.raise_for_status()
    return tuple(r.json()["embeddings"][0])


def embed(text):
    return list(_embed(text))


def chat(model, system, user, timeout=180, on_text=None):
    """on_text(text so far) is called as the model writes (a cached answer arrives in one piece)."""
    k = _key(model, system, user, NUM_CTX)
    hit = _cached().get(k)
    if hit:
        on_text and on_text(hit)
        return hit
    out = _chat(model, system, user, timeout, on_text)
    if out:
        _remember(k, out)
    return out


def _chat(model, system, user, timeout, on_text=None):
    body = {"model": model, "stream": bool(on_text), "keep_alive": "30m", "options": {"temperature": 0, "num_ctx": NUM_CTX},
            "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]}
    if on_text:
        acc = ""
        with requests.post(f"{URL}/api/chat", timeout=timeout, json=body, stream=True) as r:
            r.raise_for_status()
            for raw in r.iter_lines():
                if raw:
                    acc += json.loads(raw).get("message", {}).get("content", "")
                    on_text(acc)
        return re.sub(r"<think>.*?</think>", "", acc, flags=re.S).strip()
    r = requests.post(f"{URL}/api/chat", timeout=timeout, json=body)
    r.raise_for_status()
    return re.sub(r"<think>.*?</think>", "", r.json()["message"]["content"], flags=re.S).strip()


def gemma_translate(text, src, dst, model=None, on_text=None):
    """TranslateGemma wants exactly this single user message (two blank lines before the text)."""
    (sn, sc), (dn, dc) = NAMES[src], NAMES[dst]
    return chat(model or TR_MODEL, None, f"You are a professional {sn} ({sc}) to {dn} ({dc}) translator. Your goal is to accurately convey the meaning and "
                f"nuances of the original {sn} text while adhering to {dn} grammar, vocabulary, and cultural sensitivities.\n"
                f"Produce only the {dn} translation, without any additional explanations or commentary. Please translate the following "
                f"{sn} text into {dn}:\n\n\n{text}", 120, on_text)


def translate(query):
    """Question -> English, for the search only (the guardrails keep judging the original question). English stays as it is;
    a language the detector can not name is taken as Turkish, the technicians' language."""
    from trans import lang_of
    lang = lang_of(query)
    if lang == "en":
        return query
    return gemma_translate(query, lang if lang in NAMES else "tr", "en")


def translate_row(text, lang="en", partial=None):
    """Numbered lines in, numbered Turkish lines out: one model call per line, in parallel, order kept."""
    if lang not in NAMES or lang == "tr":
        raise ValueError(f"no translation from {lang!r}")  # the line is shown as it is

    def one(l):
        n, body = re.match(r"(\d+)\.\s*(.*)", l).groups()
        return f"{n}. {gemma_translate(body, lang, 'tr', on_text=partial)}"
    with ThreadPoolExecutor(max(1, PARALLEL)) as ex:
        return "\n".join(ex.map(one, text.split("\n")))


translate_row.streams = True  # accepts partial(text so far): the answer can be shown word by word while it is being checked
