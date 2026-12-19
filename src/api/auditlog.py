"""Tamper-evident audit log: every JSON line carries "prev", the SHA-256 of the line before it. Editing, deleting or reordering a line breaks the chain
from that point on, and `python tools/verify_audit.py` says where. The file rolls over at MAX_BYTES; the new file's first line points at the last line
of the old one, so the chain survives the rotation. (Someone who rewrites every later line can still forge a log: keep a copy of the last hash elsewhere.)"""
import hashlib
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

MAX_BYTES = int(os.getenv("AUDIT_MAX_MB", "8")) * 1024 * 1024
_lock = threading.Lock()
GENESIS = "0" * 64


def digest(line):
    return hashlib.sha256(line.rstrip("\r\n").encode("utf-8")).hexdigest()  # Windows text mode writes \r\n; the hash must not depend on it


def _last_line(path):
    if not path.exists() or path.stat().st_size == 0:
        return None
    with path.open("rb") as f:
        f.seek(0, 2)
        size, pos, chunk = f.tell(), f.tell(), b""
        while pos > 0:
            step = min(4096, pos)
            pos -= step
            f.seek(pos)
            chunk = f.read(step) + chunk
            lines = [x for x in chunk.split(b"\n") if x.strip()]
            if len(lines) >= 2 or pos == 0:
                return lines[-1].decode("utf-8") if lines else None
    return None


def append(path, record):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        last = _last_line(path)
        if last and path.stat().st_size > MAX_BYTES:
            path.rename(path.with_name(f"{path.stem}-{datetime.now(timezone.utc):%Y%m%d-%H%M%S-%f}{path.suffix}"))
        row = {"ts": datetime.now(timezone.utc).isoformat(), **record, "prev": digest(last) if last else GENESIS}
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def verify(paths):
    """paths oldest first -> (number of lines, None) or (number of lines checked, "file:line problem")."""
    prev, n = None, 0
    for p in map(Path, paths):
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                return n, f"{p.name}:{i} satır bozuk (JSON değil)"
            if "prev" not in row:  # lines written before the chain existed: accepted only at the very beginning
                if prev is not None:
                    return n, f"{p.name}:{i} zincir alanı yok (satır sonradan eklenmiş olabilir)"
            elif prev is not None and row["prev"] != prev:
                return n, f"{p.name}:{i} önceki satırla uyuşmuyor (bir satır değişmiş, silinmiş veya eklenmiş)"
            prev, n = digest(line), n + 1
    return n, None
