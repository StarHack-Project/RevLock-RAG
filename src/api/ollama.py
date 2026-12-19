"""Local Ollama calls. 127.0.0.1 only: this is the single network hop of the whole system.

The model never answers a question here: it only translates (the question into English for the search, manual lines and
free text into Turkish, and Turkish back into English for the meaning check). trans.py checks every line it returns.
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
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b")
# TranslateGemma wrote the most natural Turkish in the 52-line comparison (eval/tr_compare.md); Qwen is the second translator for lines the checks refuse.
TR_MODEL = os.getenv("TR_MODEL", "translategemma:4b")
# a line the first model cannot get past the checks goes to a second one; a different model fails differently. "none" turns it off.
TR_MODEL2 = os.getenv("TR_MODEL2") or ("translategemma:4b" if "gemma" not in TR_MODEL.lower() else LLM_MODEL)
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
NAMES = {"en": ("English", "en"), "de": ("German", "de"), "fr": ("French", "fr"), "es": ("Spanish", "es"), "it": ("Italian", "it"),
         "ru": ("Russian", "ru"), "ar": ("Arabic", "ar"), "zh": ("Chinese", "zh-Hans"), "ja": ("Japanese", "ja"), "ko": ("Korean", "ko"),
         "tr": ("Turkish", "tr")}


# Same model + same text at temperature 0 gives the same answer, so a repeated line is served from disk instead of asking the model again.
CACHE = Path(os.getenv("CHAT_CACHE", "data/cache/chat.jsonl"))
NUM_CTX = int(os.getenv("NUM_CTX", "4096"))  # a numbered batch of short lines needs far less than 8192; a smaller context is faster and uses less VRAM
EMBED_CPU = os.getenv("EMBED_CPU", "1") != "0"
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
    opts = {"options": {"num_gpu": 0}} if EMBED_CPU else {}  # bge-m3 on the CPU: the GPU's 8 GB stay with the translation models (no reload between question and answer)
    r = requests.post(f"{URL}/api/embed", json={"model": EMBED_MODEL, "input": [text], **opts}, timeout=60)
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
    if "qwen3" in model:
        body["think"] = False  # a translation needs no reasoning trace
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


def is_gemma(model=None):
    return "translategemma" in (model or TR_MODEL).lower()


SEARCH_MODEL = os.getenv("SEARCH_MODEL", LLM_MODEL)  # a general model with instructions: TranslateGemma's fixed template has no room for the domain ("motor" became "engine")
SEARCH_SYSTEM = ("Translate the user's question, written in any language, into English. It is a question of a maintenance technician about the Siemens SINAMICS G120C frequency "
                 "converter (inverter) and its electric motor. Use the manual's words: 'motor' is the electric motor (never 'engine'); inverter, converter and 'sürücü' are the inverter; "
                 "hata/arıza = fault; uyarı = alarm; devreye alma = commissioning; fabrika ayarı = factory setting; 'Umrichter' = inverter. "
                 "Keep codes such as F01018, A07800 or p0294 exactly as written. Output only the English question, nothing else.")


SEARCH_BASE = ("Translate the user's question, written in any language, into English. It is a question of a maintenance technician about {machine}. {hints}"
               "Keep codes, parameter numbers and part numbers exactly as written. Output only the English question, nothing else.")


def translate(query, machine=None, hints=""):
    """Question -> English, for the search only (the guardrails keep judging the original question). English stays as it is.
    machine=None: the Siemens G120C wording this project started with; otherwise the machine's name (and its optional hints) from equipment.json."""
    from trans import lang_of
    if lang_of(query) == "en":
        return query
    system = SEARCH_SYSTEM if machine is None else SEARCH_BASE.format(machine=machine, hints=(hints + " ") if hints else "")
    return chat(SEARCH_MODEL, system, query, 120)


ROW_SYSTEM = ("You are a professional technical translator into Turkish for industrial maintenance manuals. The source language is whatever the text is written in. "
              "Translate each numbered line into natural, fluent Turkish for a maintenance technician. "
              "Output the SAME numbers, one translated line per number, nothing else: no extra lines, no merging, no comments, no explanations. "
              "Write Turkish only: never use Chinese, Cyrillic, Arabic or other scripts, and translate every word except product names. "
              "Be complete and literal: translate every word of the line, do not shorten it, do not add anything. "
              "Keep codes (F30002, p1121, r0036), numbers, units and product names exactly as in the source. "
              "Keep text in double quotation marks exactly as in the source: it is a button or menu label on the screen. "
              "Instructions use the polite imperative ('check' = 'kontrol edin', 'increase' = 'artırın', 'reduce' = 'azaltın', "
              "'switch off' = 'kapatın', 'switch on' = 'açın', 'replace' = 'değiştirin', 'select' = 'seçin', 'press' = 'basın').")
ROW_GLOSSARY = (" Use exactly these technical terms: line (mains) = şebeke (line voltage = şebeke gerilimi, line phases = şebeke fazları, line supply = şebeke beslemesi); "
                "ramp-down time = yavaşlama süresi; ramp-up time / acceleration ramp = hızlanma süresi / hızlanma rampası; rounding times = yuvarlama süreleri; "
                "overvoltage = aşırı gerilim; undervoltage = düşük gerilim; overcurrent = aşırı akım; inverter / converter = invertör; power supply = besleme; "
                "power up = açılış; commissioning = devreye alma, recommission = yeniden devreye alın; memory card = bellek kartı; "
                "factory settings = fabrika ayarları; fault = arıza; alarm = alarm; short circuit = kısa devre; ground fault = toprak hatası; load = yük; "
                "motor = motor; torque = tork; speed = hız; setpoint = referans değeri; drive = sürücü; parameter = parametre; safety function = güvenlik fonksiyonu.")


def translate_row(text, hint=None, lang="en", model=None, partial=None):
    """Numbered lines in, numbered Turkish lines out. hint = why the previous try of this line was refused."""
    if is_gemma(model) and lang in NAMES and lang != "tr":
        def one(l):
            n, body = re.match(r"(\d+)\.\s*(.*)", l).groups()
            return f"{n}. {gemma_translate(body, lang, 'tr', model, partial and (lambda t: partial(t)))}"
        with ThreadPoolExecutor(max(1, PARALLEL)) as ex:  # order is kept; the lines are independent
            return "\n".join(ex.map(one, text.split("\n")))
    user = text if not hint else f"{text}\n\nYour previous translation of this line was rejected by an automatic check: {hint}. Translate it again and fix exactly that."
    return chat(model or TR_MODEL, ROW_SYSTEM + (ROW_GLOSSARY if lang == "en" else ""), user, 240)


def translate_row2(text, hint=None, lang="en"):
    if TR_MODEL2.lower() == "none" or TR_MODEL2 == TR_MODEL:
        raise RuntimeError("no second translator")
    return translate_row(text, hint, lang, TR_MODEL2)


translate_row.second = translate_row2
translate_row.streams = True  # accepts partial(text so far): the answer can be shown word by word while it is being checked


BACK_SYSTEM = ("Translate each numbered Turkish line into English, literally and completely. "
               "Output the SAME numbers, one English line per number, nothing else. Keep codes, numbers and quoted labels as they are.")


def back_row(text):
    """Turkish -> English, only to check that a translation still means what its source meant."""
    return chat(TR_MODEL, BACK_SYSTEM, text, 240)
