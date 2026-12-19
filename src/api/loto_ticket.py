"""The LOTO confirmation is the server's, not the browser's: POST /loto/confirm records who confirmed what and when (audit log) and hands
back a short-lived ticket bound to that user, machine and question. /ask opens the LOTO gate only for a valid ticket; a client that merely
claims "confirmed" is still stopped. Tickets live in memory, so a server restart invalidates them (the technician confirms again)."""
import hashlib
import secrets
import threading
import time

TTL = 600  # seconds
MAX = 5000  # open tickets; the oldest are dropped first
_lock = threading.Lock()
_tickets = {}  # sha256(ticket) -> (user, equipment_id, query hash, expires)


def _qh(query):
    return hashlib.sha256(" ".join(query.lower().split()).encode()).hexdigest()


def issue(user, equipment_id, query):
    t = secrets.token_urlsafe(24)
    now = time.time()
    with _lock:
        for k in [k for k, v in _tickets.items() if v[3] < now]:
            del _tickets[k]
        while len(_tickets) >= MAX:
            del _tickets[next(iter(_tickets))]
        _tickets[hashlib.sha256(t.encode()).hexdigest()] = (user, equipment_id, _qh(query), now + TTL)
    return t


def valid(ticket, user, equipment_id, query):
    """True only for a live ticket issued to this user, for this machine and this very question."""
    if not ticket:
        return False
    with _lock:
        rec = _tickets.get(hashlib.sha256(ticket.encode()).hexdigest())
    return bool(rec) and rec[3] >= time.time() and rec[:3] == (user, equipment_id, _qh(query))
