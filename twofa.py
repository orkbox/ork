#!/usr/bin/env python3
"""Ork two-factor login: TOTP (RFC 6238), compatible with Google Authenticator.

The per-user secret is stored encrypted with the vault key (vault._cipher), so a
copy of ork.db alone does not reveal it. Each code is accepted once (the last
used time step is remembered), within ±1 step (30 s) of clock drift. Enabling
2FA also issues 8 single-use recovery codes, stored hashed.

Emergency (shell as root, e.g. via SSH or your provider's console):
    python3 <ork>/twofa.py status USER
    python3 <ork>/twofa.py disable USER
"""
import base64
import hashlib
import hmac
import json
import secrets
import sqlite3

import config
import struct
import sys
import time
from urllib.parse import quote

import vault

DB_FILE = config.DB_FILE
ISSUER = "Ork"
STEP = 30
DIGITS = 6
WINDOW = 1          # accept the previous/next 30 s step too
RECOVERY_CODES = 8


def _db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init():
    with _db() as c:
        cols = [r[1] for r in c.execute("PRAGMA table_info(users)")]
        for col, decl in (("totp_secret_enc", "TEXT"), ("totp_last_step", "INTEGER"),
                          ("recovery_hashes", "TEXT")):
            if col not in cols:
                c.execute(f"ALTER TABLE users ADD COLUMN {col} {decl}")


# ---------- TOTP ----------

def _hotp(secret_b32, counter):
    key = base64.b32decode(secret_b32.upper() + "=" * (-len(secret_b32) % 8))
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 10 ** DIGITS
    return str(code).zfill(DIGITS)


def _match_step(secret_b32, code, now=None):
    """Return the time step `code` belongs to, or None."""
    step = int((now or time.time()) // STEP)
    for s in range(step - WINDOW, step + WINDOW + 1):
        if hmac.compare_digest(_hotp(secret_b32, s), code):
            return s
    return None


def _clean(code):
    return "".join(ch for ch in str(code or "") if ch.isalnum()).lower()


def _hash(code):
    return hashlib.sha256(_clean(code).encode()).hexdigest()


# ---------- per-user state ----------

def _row(username):
    with _db() as c:
        return c.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()


def is_enabled(username):
    r = _row(username)
    return bool(r and r["totp_secret_enc"])


def status(username):
    r = _row(username)
    left = len(json.loads(r["recovery_hashes"] or "[]")) if r else 0
    return {"enabled": bool(r and r["totp_secret_enc"]), "recovery_left": left}


def _pending_key(username):
    return f"totp_pending:{username}"


def begin_setup(username):
    """New secret (pending until confirmed with a valid code)."""
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    enc = vault._cipher().encrypt(secret.encode()).decode()
    with _db() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (_pending_key(username), json.dumps({"enc": enc, "ts": int(time.time())})))
    label = quote(f"{ISSUER}:{username}")
    uri = f"otpauth://totp/{label}?secret={secret}&issuer={ISSUER}&algorithm=SHA1&digits={DIGITS}&period={STEP}"
    return {"secret": secret, "uri": uri}


def confirm_setup(username, code):
    """Enable 2FA if `code` matches the pending secret. Returns the recovery codes."""
    with _db() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (_pending_key(username),)).fetchone()
    if not r:
        raise ValueError("no setup in progress: start again")
    pending = json.loads(r[0])
    if time.time() - pending["ts"] > 15 * 60:
        raise ValueError("setup expired (15 min): start again")
    secret = vault._cipher().decrypt(pending["enc"].encode()).decode()
    step = _match_step(secret, _clean(code))
    if step is None:
        raise ValueError("invalid code: check the time on your phone and try again")
    codes = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}-{secrets.token_hex(2)}"
             for _ in range(RECOVERY_CODES)]
    with _db() as c:
        c.execute("UPDATE users SET totp_secret_enc=?, totp_last_step=?, recovery_hashes=? "
                  "WHERE username=?",
                  (pending["enc"], step, json.dumps([_hash(x) for x in codes]), username))
        c.execute("DELETE FROM settings WHERE key=?", (_pending_key(username),))
    return codes


def verify(username, code):
    """Check a login code (TOTP, or a recovery code which is then consumed)."""
    r = _row(username)
    if not r or not r["totp_secret_enc"]:
        return True
    code = _clean(code)
    if not code:
        return False
    if code.isdigit() and len(code) == DIGITS:
        secret = vault._cipher().decrypt(r["totp_secret_enc"].encode()).decode()
        step = _match_step(secret, code)
        if step is None or step <= (r["totp_last_step"] or -1):
            return False   # wrong, or already used (replay)
        with _db() as c:
            c.execute("UPDATE users SET totp_last_step=? WHERE username=?", (step, username))
        return True
    hashes = json.loads(r["recovery_hashes"] or "[]")
    h = _hash(code)
    if h in hashes:
        hashes.remove(h)
        with _db() as c:
            c.execute("UPDATE users SET recovery_hashes=? WHERE username=?",
                      (json.dumps(hashes), username))
        return True
    return False


def disable(username):
    with _db() as c:
        c.execute("UPDATE users SET totp_secret_enc=NULL, totp_last_step=NULL, "
                  "recovery_hashes=NULL WHERE username=?", (username,))
        c.execute("DELETE FROM settings WHERE key=?", (_pending_key(username),))


def _cli(argv):
    init()
    if len(argv) != 3 or argv[1] not in ("status", "disable"):
        sys.exit(__doc__)
    if not _row(argv[2]):
        sys.exit(f"no such user: {argv[2]}")
    if argv[1] == "disable":
        disable(argv[2])
        print(f"2FA turned off for {argv[2]}")
    else:
        print(json.dumps(status(argv[2])))


if __name__ == "__main__":
    _cli(sys.argv)
