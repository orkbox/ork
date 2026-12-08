"""The TOML subset Ork writes into Codex/Grok config files reads the same with the Python 3.10
fallback parser as with tomllib."""
import importlib
import sys

import pytest

BLOCK = '''# ORK:BEGIN custom endpoints (managed by Ork)
[model_providers.ork-local]
name = "llm.lan"
base_url = "http://100.64.0.10:8080/v1"
env_key = "ORK_ENDPOINT_KEY"
wire_api = "responses"

[model.qwen-3]
model = "qwen \\"3\\" \\\\ big"
name = "qwen (llm.lan)"

# ORK:END
'''


def _fallback(monkeypatch):
    monkeypatch.setitem(sys.modules, "tomllib", None)        # import tomllib fails, as on 3.10
    import harnesses._tomlblock as tb
    return importlib.reload(tb)


def test_fallback_parser_matches_tomllib(monkeypatch):
    tomllib = pytest.importorskip("tomllib")
    expected = tomllib.loads(BLOCK)
    tb = _fallback(monkeypatch)
    assert tb.loads(BLOCK) == expected
    assert expected["model"]["qwen-3"]["model"] == 'qwen "3" \\ big'


def test_fallback_parser_refuses_what_it_does_not_know(monkeypatch):
    tb = _fallback(monkeypatch)
    with pytest.raises(tb.TOMLDecodeError):
        tb.loads("[model.x]\nn = 3\n")


def teardown_module():
    import harnesses._tomlblock as tb
    importlib.reload(tb)
