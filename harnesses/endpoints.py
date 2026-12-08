"""Custom OpenAI-compatible endpoints: any harness that supports them can be pointed at
a URL + model chosen in the wizard (llama.cpp, Ollama, LM Studio, vLLM, OpenRouter…).

Ork writes the endpoint into the harness's own configuration — base URL, model id, context
size — never a key. Login "none" (default) is for keyless servers: a non-secret placeholder is
written where the harness insists on one. A vault entry is offered only by harnesses that can
read it from the vault at run time (pi: `!python3 <ork>/vault.py get NAME`), so no copy of the
key exists outside the vault.

Context size: the OpenAI /models format has no such field, so it is read from the extensions
that common servers add (OpenRouter, vLLM, LM Studio, llama.cpp's /props); when none is
reported the user can type it.
"""
import hashlib
import json
import re
import urllib.error
import urllib.parse
import urllib.request



def provider_id(url):
    u = urllib.parse.urlparse(url)
    host = re.sub(r"[^a-z0-9]+", "-", (u.hostname or "endpoint").lower()).strip("-")[:30]
    return f"ork-{host}-{hashlib.sha1(url.encode()).hexdigest()[:6]}"


def check_url(url):
    url = str(url or "").strip().rstrip("/")
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or len(url) > 500:
        raise ValueError("The endpoint must be an http(s) URL, e.g. https://example.com/v1")
    return url


def _get_json(url, key="", timeout=15):
    req = urllib.request.Request(url, headers={
        "Accept": "application/json", "User-Agent": "Ork",
        **({"Authorization": f"Bearer {key}"} if key else {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(5_000_000))


def _int(v):
    try:
        v = int(v)
        return v if 512 <= v <= 100_000_000 else None
    except (TypeError, ValueError):
        return None


def _context_of(m):
    """Context window from the fields compatible servers add to an OpenAI /models entry."""
    meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
    top = m.get("top_provider") if isinstance(m.get("top_provider"), dict) else {}
    for v in (m.get("context_length"),        # OpenRouter, Together, DeepInfra…
              m.get("max_model_len"),         # vLLM, SGLang
              m.get("context_window"), m.get("max_context_length"),   # Groq, LM Studio
              top.get("context_length"), meta.get("n_ctx")):          # llama.cpp (when loaded)
        if _int(v):
            return _int(v)
    return None


def _llama_props_ctx(url, key=""):
    """llama.cpp's server reports its real context in /props (outside /v1). No model is loaded:
    without ?model= a router answers for itself, and a single-model server for its model."""
    root = re.sub(r"/v1$", "", url)
    try:
        p = _get_json(root + "/props", key, timeout=5)
    except (urllib.error.URLError, OSError, ValueError):
        return None
    gen = p.get("default_generation_settings") if isinstance(p, dict) else None
    return _int((gen or {}).get("n_ctx")) or _int((p or {}).get("n_ctx"))


def fetch_models(url, key=""):
    """[{"id", "context", "max_tokens"}] from <url>/models. The key, if any, is used for these
    requests and dropped."""
    url = check_url(url)
    try:
        data = _get_json(url + "/models", key)
    except urllib.error.HTTPError as e:
        raise ValueError(f"{url}/models answered {e.code}"
                         + (" (a key may be needed)" if e.code in (401, 403) else ""))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ValueError(f"cannot read {url}/models: {getattr(e, 'reason', e)}")
    items = data.get("data") if isinstance(data, dict) else data
    out = {}
    for m in items or []:
        if isinstance(m, dict) and m.get("id"):
            top = m.get("top_provider") if isinstance(m.get("top_provider"), dict) else {}
            out[str(m["id"])] = {"id": str(m["id"]), "context": _context_of(m),
                                 "max_tokens": _int(top.get("max_completion_tokens"))}
    if not out:
        raise ValueError("the endpoint listed no models")
    if not any(m["context"] for m in out.values()):
        ctx = _llama_props_ctx(url, key)       # one value for the whole server
        for m in out.values():
            m["context"] = ctx
    return sorted(out.values(), key=lambda m: m["id"])[:2000]


def reachable(url, timeout=3):
    """True when the endpoint answers at all (any HTTP status counts: no key is sent)."""
    try:
        urllib.request.urlopen(urllib.request.Request(check_url(url) + "/models",
                                                      headers={"User-Agent": "Ork"}), timeout=timeout)
        return True
    except urllib.error.HTTPError:
        return True
    except (urllib.error.URLError, OSError, ValueError):
        return False




def check_config(cfg, keys_mode):
    """Normalise the endpoint part of a harness_config (raises ValueError)."""
    url = check_url(cfg.get("endpoint"))
    model = str(cfg.get("model") or "").strip()
    if not model or len(model) > 200:
        raise ValueError("Choose the model to use on the endpoint")
    login = str(cfg.get("login") or "none")
    if login != "none":
        if keys_mode != "reference":
            raise ValueError("This harness cannot read a key from the vault: use a keyless endpoint, or pi")
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$", login):
            raise ValueError("login must be \"none\" or a vault entry name")
    out = {"endpoint": url, "model": model, "provider": provider_id(url), "login": login}
    for k in ("context", "max_tokens"):
        if cfg.get(k) not in (None, ""):
            if not _int(cfg.get(k)):
                raise ValueError(f"{k} must be a number of tokens")
            out[k] = _int(cfg[k])
    return out


def max_tokens(cfg):
    """Output budget written with the model: the endpoint's own value, at most a quarter of the context."""
    if cfg.get("context"):
        return min(cfg.get("max_tokens") or 16384, max(1024, cfg["context"] // 4))
    return cfg.get("max_tokens") or None


def host_of(url):
    return urllib.parse.urlparse(url).hostname or url
