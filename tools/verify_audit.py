"""Check the audit log's hash chain:  python tools/verify_audit.py [logs/audit.jsonl]
Rotated files (audit-YYYYmmdd-HHMMSS.jsonl next to it) are checked first, oldest to newest. Exit code 1 when the chain is broken."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src" / "api"))
import auditlog  # noqa: E402

cur = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parents[1] / "logs" / "audit.jsonl")
files = sorted(cur.parent.glob(cur.stem + "-*" + cur.suffix)) + ([cur] if cur.exists() else [])
if not files:
    sys.exit(f"{cur}: kayıt yok")
n, bad = auditlog.verify(files)
print(f"{len(files)} dosya, {n} satır kontrol edildi:", "ZİNCİR SAĞLAM" if not bad else "BOZUK -> " + bad)
sys.exit(1 if bad else 0)
