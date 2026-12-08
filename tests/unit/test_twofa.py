import base64

import twofa

# RFC 4226 appendix D: secret "12345678901234567890"
SECRET = base64.b32encode(b"12345678901234567890").decode()


def test_hotp_rfc4226_vectors():
    want = ["755224", "287082", "359152", "969429", "338314", "254676", "287922", "162583", "399871", "520489"]
    assert [twofa._hotp(SECRET, i) for i in range(10)] == want


def test_match_step_window():
    now = 1_000_000_000
    step = now // twofa.STEP
    assert twofa._match_step(SECRET, twofa._hotp(SECRET, step), now) == step
    assert twofa._match_step(SECRET, twofa._hotp(SECRET, step - 1), now) == step - 1
    assert twofa._match_step(SECRET, twofa._hotp(SECRET, step + 1), now) == step + 1
    assert twofa._match_step(SECRET, twofa._hotp(SECRET, step + 2), now) is None


def test_clean_ignores_spaces_and_case():
    assert twofa._clean(" AB-cd 12 ") == "abcd12"
    assert twofa._hash("AB cd") == twofa._hash("abcd")
