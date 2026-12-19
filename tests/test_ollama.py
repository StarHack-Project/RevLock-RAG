import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import ollama  # noqa: E402


class Resp:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": {"content": self.text}, "embeddings": [[1.0, 0.0]]}


def fresh(monkeypatch, tmp_path):
    monkeypatch.setattr(ollama, "CACHE", tmp_path / "c" / "chat.jsonl")
    ollama._mem.clear()
    ollama._embed.cache_clear()


def test_repeated_text_is_answered_from_the_cache_even_after_a_restart(monkeypatch, tmp_path):
    fresh(monkeypatch, tmp_path)
    calls = []
    monkeypatch.setattr(ollama.requests, "post", lambda *a, **k: calls.append(1) or Resp("1. merhaba"))
    assert ollama.chat("m", "sys", "1. hello") == ollama.chat("m", "sys", "1. hello") == "1. merhaba"
    assert len(calls) == 1
    ollama._mem.clear()  # new process: reloaded from the file
    assert ollama.chat("m", "sys", "1. hello") == "1. merhaba" and len(calls) == 1
    ollama.chat("m", "sys", "1. hello", 5) and ollama.chat("m2", "sys", "1. hello")  # another model is another answer
    assert len(calls) == 2


def test_failed_calls_are_not_cached(monkeypatch, tmp_path):
    fresh(monkeypatch, tmp_path)
    n = []

    def post(*a, **k):
        n.append(1)
        if len(n) == 1:
            raise ConnectionError("down")
        return Resp("1. tamam")
    monkeypatch.setattr(ollama.requests, "post", post)
    try:
        ollama.chat("m", None, "1. ok")
    except ConnectionError:
        pass
    assert ollama.chat("m", None, "1. ok") == "1. tamam"


def test_gemma_lines_keep_their_order_when_translated_in_parallel(monkeypatch, tmp_path):
    fresh(monkeypatch, tmp_path)
    monkeypatch.setattr(ollama, "gemma_translate", lambda body, *a, **k: body.upper())
    assert ollama.translate_row("1. a\n2. b\n3. c", model="translategemma:4b") == "1. A\n2. B\n3. C"
