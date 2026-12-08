import base64
import re

import pools


def test_sign_and_verify(ork_db):
    _priv, pub, fp = pools.identity()
    msg = pools._req_msg("POST", "/fed/v1/task", "1700000000", "nonce1", b'{"a":1}', aud=pub)
    sig = pools._sign(msg)
    assert pools._verify(pub, msg, sig)
    assert re.fullmatch(r"[0-9A-F]{4}(-[0-9A-F]{4}){3}", fp)
    assert pools.fingerprint(pub) == fp


def test_verify_refuses_changes(ork_db):
    _priv, pub, _fp = pools.identity()
    msg = pools._req_msg("POST", "/fed/v1/task", "1700000000", "n", b"body", aud=pub)
    sig = pools._sign(msg)
    other_body = pools._req_msg("POST", "/fed/v1/task", "1700000000", "n", b"BODY", aud=pub)
    other_aud = pools._req_msg("POST", "/fed/v1/task", "1700000000", "n", b"body", aud="someone-else")
    assert not pools._verify(pub, other_body, sig)
    assert not pools._verify(pub, other_aud, sig)       # a request cannot be replayed to another Ork


def test_verify_garbage_is_false_not_an_error():
    assert not pools._verify("", b"m", "")
    assert not pools._verify("not base64!", b"m", "x")
    assert not pools._verify(base64.b64encode(b"short").decode(), b"m", base64.b64encode(b"s" * 64).decode())
    assert pools.fingerprint("not base64!") == ""
