"""Local login, fully offline: scrypt-hashed passwords in data/users.json, sessions and lockouts in data/auth_state.json.

Accounts are managed in a terminal (passwords are typed at a hidden prompt, never on the command line):
    python src/auth/users.py add NAME technician|engineer
    python src/auth/users.py passwd NAME        # also ends all open sessions of NAME
    python src/auth/users.py role NAME technician|engineer
    python src/auth/users.py remove NAME        # also ends all open sessions of NAME
    python src/auth/users.py unlock NAME
    python src/auth/users.py list
"""
import getpass
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).parents[2]
PATH = Path(os.getenv("USERS_FILE", ROOT / "data" / "users.json"))
STATE = Path(os.getenv("AUTH_STATE_FILE", ROOT / "data" / "auth_state.json"))
ROLES = ("technician", "engineer")
SESSION_TTL = 8 * 3600
MAX_FAILS, LOCK_SECONDS = 5, 300
MIN_PASSWORD = 10
_lock = threading.Lock()  # FastAPI runs sync endpoints in a thread pool


def _hash(password, salt):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32).hex()


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()  # only this is stored: a leaked state file contains no usable token


def _users():
    return json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else {}


def _save_users(users):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(users, indent=1), encoding="utf-8")
    os.replace(tmp, PATH)


def _state():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"sessions": {}, "fails": {}}


def _save_state(st):
    now = time.time()
    st["sessions"] = {k: v for k, v in st["sessions"].items() if v["exp"] > now}
    st["fails"] = {k: v for k, v in st["fails"].items() if now - v[1] < LOCK_SECONDS}  # also bounds the file against username spraying
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st), encoding="utf-8")
    os.replace(tmp, STATE)


def _check_password(username, password):
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password: at least {MIN_PASSWORD} characters")
    if username.lower() in password.lower():
        raise ValueError("password must not contain the username")


def add_user(username, role, password):
    if not re.fullmatch(r"[a-z0-9_.-]{3,32}", username):
        raise ValueError("username: 3-32 chars, a-z 0-9 _ . -")
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    _check_password(username, password)
    with _lock:
        users = _users()
        if username in users:
            raise ValueError("user exists")
        salt = secrets.token_bytes(16)
        users[username] = {"role": role, "salt": salt.hex(), "hash": _hash(password, salt)}
        _save_users(users)


def _revoke(st, username):
    st["sessions"] = {k: v for k, v in st["sessions"].items() if v["username"] != username}


def _existing(users, username):
    if username not in users:
        raise ValueError("unknown user")
    return users[username]


def set_password(username, password):
    _check_password(username, password)
    with _lock:
        users = _users()
        u = _existing(users, username)
        u["salt"] = secrets.token_bytes(16).hex()
        u["hash"] = _hash(password, bytes.fromhex(u["salt"]))
        _save_users(users)
        st = _state()
        _revoke(st, username)
        st["fails"].pop(username, None)
        _save_state(st)


def set_role(username, role):
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    with _lock:
        users = _users()
        _existing(users, username)["role"] = role
        _save_users(users)  # whoami reads the role live, so open sessions follow immediately


def remove_user(username):
    with _lock:
        users = _users()
        _existing(users, username)
        del users[username]
        _save_users(users)
        st = _state()
        _revoke(st, username)
        _save_state(st)


def unlock(username):
    with _lock:
        st = _state()
        st["fails"].pop(username, None)
        _save_state(st)


def login(username, password):
    """Return a session token. PermissionError("locked") after too many failures, PermissionError("invalid") otherwise."""
    with _lock:
        now, st = time.time(), _state()
        count, last = st["fails"].get(username, [0, 0.0])
        if now - last >= LOCK_SECONDS:
            count = 0
        if count >= MAX_FAILS:
            raise PermissionError("locked")
        st["fails"][username] = [count + 1, now]  # counted before the unlocked scrypt: parallel guesses can not all pass the check above
        _save_state(st)
        u = _users().get(username)
    salt = bytes.fromhex(u["salt"]) if u else bytes(16)  # hash anyway: unknown users must not answer faster
    # scrypt runs OUTSIDE the lock: inside it, every logged-in request (whoami) would wait for each login attempt
    ok = hmac.compare_digest(_hash(password, salt), u["hash"] if u else "0" * 64) and u is not None
    with _lock:
        st = _state()
        if not ok:
            raise PermissionError("invalid")  # already counted above
        st["fails"].pop(username, None)
        token = secrets.token_urlsafe(32)
        st["sessions"][_token_hash(token)] = {"username": username, "exp": time.time() + SESSION_TTL}
        _save_state(st)
        return token


def whoami(token):
    """{"username", "role"} for a live session, else None. The role is read from the user file on every call."""
    with _lock:
        st = _state()
        s = st["sessions"].get(_token_hash(token))
        if s is None:
            return None
        u = _users().get(s["username"])
        if s["exp"] < time.time() or u is None:
            st["sessions"].pop(_token_hash(token), None)
            _save_state(st)
            return None
        return {"username": s["username"], "role": u["role"]}


def logout(token):
    with _lock:
        st = _state()
        st["sessions"].pop(_token_hash(token), None)
        _save_state(st)


def _ask_password():
    pw = getpass.getpass("Parola: ")
    if pw != getpass.getpass("Parola (tekrar): "):
        sys.exit("Parolalar aynı değil.")
    return pw


if __name__ == "__main__":
    a = sys.argv[1:]
    try:
        if len(a) == 3 and a[0] == "add":
            add_user(a[1], a[2], _ask_password())
        elif len(a) == 2 and a[0] == "passwd":
            _existing(_users(), a[1])
            set_password(a[1], _ask_password())
        elif len(a) == 3 and a[0] == "role":
            set_role(a[1], a[2])
        elif len(a) == 2 and a[0] == "remove":
            remove_user(a[1])
        elif len(a) == 2 and a[0] == "unlock":
            unlock(a[1])
        elif a == ["list"]:
            for name, u in _users().items():
                print(name, u["role"])
            sys.exit(0)
        else:
            sys.exit(__doc__)
    except ValueError as e:
        sys.exit(f"Hata: {e}")
    print("Tamam.")
