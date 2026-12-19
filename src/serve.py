"""Start the API. Loopback only by default; opening it to the network requires a TLS certificate.

    python src/serve.py                 # http://127.0.0.1:8000 (or https if data/tls exists)
    HOST=0.0.0.0 python src/serve.py    # refused unless data/tls/cert.pem + key.pem exist (python src/auth/make_cert.py)
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]
TLS = ROOT / "data" / "tls"
LOOPBACK = ("127.0.0.1", "localhost", "::1")


def check_bind(host, has_tls):
    """Return an error message, or None when it is fine to start."""
    if host not in LOOPBACK and not has_tls:
        return "Ağa açmak için önce TLS sertifikası üret: python src/auth/make_cert.py"
    return None


if __name__ == "__main__":
    import uvicorn

    host, port = os.getenv("HOST", "127.0.0.1"), int(os.getenv("PORT", "8000"))
    tls = (TLS / "cert.pem").exists() and (TLS / "key.pem").exists()
    if err := check_bind(host, tls):
        sys.exit(err)
    os.chdir(ROOT)
    index = Path(os.getenv("INDEX_DIR", "data/index"))
    if not (index / "chunks.jsonl").exists():
        sys.exit(f"İndeks yok: {index / 'chunks.jsonl'}. Önce kılavuzu indeksle (README → 'Kılavuzu indeksle').")
    uvicorn.run("main:app", app_dir=str(ROOT / "src" / "api"), host=host, port=port,
                ssl_certfile=str(TLS / "cert.pem") if tls else None, ssl_keyfile=str(TLS / "key.pem") if tls else None)
