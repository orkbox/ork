#!/usr/bin/env python3
"""Command-line client for a self-hosted, OpenAI-compatible LLM listed in the vault
(Ork → Vault), e.g. llama.cpp, Ollama, vLLM or LM Studio on a machine of the network.

The endpoint is the first http(s) URL in the description or notes of the vault entry named by
ORK_LLM_ENTRY (default LOCAL_LLM); the entry needs no secret value. Edit the URL there and
every chat follows. The model is, in order: -m, a model marked "`name` (default" in the notes,
the first model the endpoint lists.

    llm.py "question"                                     # default model, no thinking
    echo "$TEXT" | llm.py "summarize in 3 bullet points"  # stdin is appended to the prompt
    llm.py -m MODEL -s "You are a translator" "translate to French: ..."
    llm.py --think "a problem that needs reasoning"
    llm.py status                                         # online/offline + models (JSON)

Exit code 2 when the resource is offline: in that case do the task without it.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

VAULT_ENTRY = os.environ.get("ORK_LLM_ENTRY", "LOCAL_LLM")


def get_resource(rid=None):
    """{'id', 'url', 'default_model'} from the vault entry, or None."""
    name = rid or VAULT_ENTRY
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import vault
        try:   # inside a project: the entries assigned to it, through Ork
            rows = vault.client_entries()
        except RuntimeError:
            if not vault.VAULT_KEY_FILE.exists() or not os.access(vault.VAULT_KEY_FILE, os.R_OK):
                raise
            rows = vault.list_secrets()      # host administrator, outside a project
        row = next((r for r in rows if r["name"] == name), None)
    except Exception:
        row = None
    if not row:
        return None
    text = " ".join(row.get(k) or "" for k in ("label", "notes"))
    url = re.search(r"https?://[^\s`'\")]+", text)
    if not url:
        return None
    model = re.search(r"`([\w.:/-]+)`\s*\(default", text)  # e.g. `my-model` (default)
    return {"id": name, "url": url.group(0).rstrip(".,;"),
            "default_model": model.group(1) if model else None}


def _req(url, body=None, timeout=5):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def probe(res, timeout=3):
    """Live status of the resource (never raises)."""
    out = dict(res)
    t0 = time.time()
    try:
        data = _req(res["url"].rstrip("/") + "/models", timeout=timeout)
        out["online"] = True
        out["latency_ms"] = int((time.time() - t0) * 1000)
        out["models"] = [{"id": m.get("id"), "status": (m.get("status") or {}).get("value")}
                         for m in data.get("data", [])]
    except Exception as e:  # offline, timeout, bad JSON
        out["online"] = False
        out["error"] = str(getattr(e, "reason", e))[:200]
    return out


def chat(prompt, model=None, system=None, think=False, max_tokens=2048, rid=None,
         timeout=600):
    res = get_resource(rid)
    if not res:
        raise SystemExit(f"vault entry {rid or VAULT_ENTRY} missing or without a URL")
    model = model or res.get("default_model")
    if not model:   # nothing configured: the first model the endpoint lists
        listed = probe(res).get("models") or []
        if not listed:
            raise SystemExit(f"no model given and {res['url']} lists none: use -m MODEL")
        model = listed[0]["id"]
    body = {"model": model,
            "messages": ([{"role": "system", "content": system}] if system else [])
                        + [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens}
    if not think:
        body["chat_template_kwargs"] = {"enable_thinking": False}
    data = _req(res["url"].rstrip("/") + "/chat/completions", body, timeout=timeout)
    return data["choices"][0]["message"].get("content") or "", data.get("usage", {})


def _stdin_has_data():
    """True for `< file` or a pipe that delivers data; False for a terminal or an idle,
    never-closed stdin (as in agent shells), which would otherwise block forever."""
    import os, select, stat
    try:
        mode = os.fstat(sys.stdin.fileno()).st_mode
    except (OSError, ValueError):
        return False
    if stat.S_ISREG(mode):
        return True
    if stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode):
        return bool(select.select([sys.stdin], [], [], 1)[0])
    return False


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ask the self-hosted LLM listed in Ork's vault")
    ap.add_argument("prompt", nargs="*", help="prompt text ('status' for the status)")
    ap.add_argument("-m", "--model", help="model (default: the entry's default, else the first listed)")
    ap.add_argument("-s", "--system", help="system prompt")
    ap.add_argument("-r", "--resource", help=f"vault entry name (default {VAULT_ENTRY})")
    ap.add_argument("--think", action="store_true", help="let the model reason")
    ap.add_argument("--max-tokens", type=int, default=2048)
    ap.add_argument("--timeout", type=int, default=600, help="seconds (default 600)")
    ap.add_argument("-v", "--verbose", action="store_true", help="token usage on stderr")
    a = ap.parse_args(argv)

    if a.prompt == ["status"]:
        res = get_resource(a.resource)
        print(json.dumps(probe(res) if res else {"error": f"vault entry {a.resource or VAULT_ENTRY} missing or without a URL"},
                         indent=2, ensure_ascii=False))
        return 0
    prompt = " ".join(a.prompt)
    if _stdin_has_data():
        extra = sys.stdin.read()
        if extra.strip():
            prompt = f"{prompt}\n\n{extra}" if prompt else extra
    if not prompt.strip():
        ap.error("empty prompt")
    res = get_resource(a.resource)
    if not res or not probe(res)["online"]:
        print("LLM offline (machine off or service stopped): do the task without it.", file=sys.stderr)
        return 2
    try:
        text, usage = chat(prompt, a.model, a.system, a.think, a.max_tokens, a.resource,
                           a.timeout)
    except urllib.error.HTTPError as e:
        print(f"HTTP error {e.code}: {e.read().decode(errors='replace')[:500]}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(text.strip())
    if a.verbose:
        print(f"[{usage}]", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
