import time


def test_session_token_roundtrip(ork_db):
    server = ork_db
    server.bootstrap_auth()
    tok = server.make_session_token("alice")
    assert server.parse_session_token(tok) == "alice"


def test_session_token_tampered(ork_db):
    server = ork_db
    server.bootstrap_auth()
    u, ts, sig = server.make_session_token("alice").split(".")
    bob = server.make_session_token("bob").split(".")[0]
    assert server.parse_session_token(f"{bob}.{ts}.{sig}") is None
    assert server.parse_session_token(f"{u}.{ts}.{'0' * len(sig)}") is None
    assert server.parse_session_token("garbage") is None
    assert server.parse_session_token("") is None


def test_session_token_expires(ork_db, monkeypatch):
    server = ork_db
    server.bootstrap_auth()
    tok = server.make_session_token("alice")
    now = time.time()
    monkeypatch.setattr(server.time, "time", lambda: now + server.SESSION_MAX_AGE + 5)
    assert server.parse_session_token(tok) is None
