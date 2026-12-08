"""Codex CLI (OpenAI). Behaviour as of codex-cli 0.170:
- instructions: ~/.codex/AGENTS.md (global), then AGENTS.md from the project (git) root down to
  the working directory — it does not walk above the git root, so Ork's shared rules go into the
  global file; 32 KiB total by default;
- resume: `codex resume --last` (most recent session of the working directory; --all for others);
- custom prompts in ~/.codex/prompts/*.md, invoked as /prompts:<name> (deprecated, still work);
- login: `codex login` / "Sign in with ChatGPT" on first start, or an API key;
- approvals on and a workspace sandbox by default (network off inside the sandbox).
"""
import os
from pathlib import Path

import config
from .base import Harness

CODEX_HOME = Path(os.environ.get("CODEX_HOME") or config.HARNESS_HOME / ".codex")


class Codex(Harness):
    id = "codex"
    label = "Codex CLI"
    provider = "OpenAI"
    icon = "codex.svg"
    status = "ready"
    binary = "codex"
    package = "@openai/codex"
    project_file = "AGENTS.md"
    shared_global = CODEX_HOME / "AGENTS.md"
    wrap_command = CODEX_HOME / "prompts" / "wrap.md"
    resume_args = ("resume", "--last")
    model_flag = "-m"
    install_hint = "npm install -g @openai/codex (Ork: Install, on its Node 22 runtime)"

    def recipe(self, action):
        import provision
        return provision.npm_recipe(self.package, self.binary, action)

    def data_paths(self):
        return [str(CODEX_HOME)]

    def backup_filters(self):
        return [f"- {CODEX_HOME}/auth.json", f"- {CODEX_HOME}/tmp/", f"- {CODEX_HOME}/log/"]


# ---- custom endpoint: [model_providers.<id>] in ~/.codex/config.toml ----
import re as _re
from . import _tomlblock as _toml

_BEGIN, _END = "# ORK:BEGIN custom endpoints (managed by Ork)", "# ORK:END"


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _configure(self, cfg):
    """A model provider per endpoint in a block Ork manages in config.toml. Codex speaks only the
    Responses API (wire_api "responses", /v1/responses): llama.cpp, vLLM, Ollama, LM Studio and
    OpenRouter offer it. env_key names ORK_ENDPOINT_KEY, which the chat gets as the placeholder
    "none" (Codex needs the variable even for keyless servers). Keyless endpoints only."""
    from . import endpoints as ep
    path = CODEX_HOME / "config.toml"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = _re.search(_re.escape(_BEGIN) + r".*?" + _re.escape(_END) + r"\n?", text, _re.S)
    outside = (text[:m.start()] + text[m.end():]) if m else text
    entries = {}
    if m:
        try:
            entries = dict(_toml.loads(m.group(0)).get("model_providers") or {})
        except _toml.TOMLDecodeError:
            entries = {}
    entries[cfg["provider"]] = {"name": ep.host_of(cfg["endpoint"]), "base_url": cfg["endpoint"],
                                "env_key": "ORK_ENDPOINT_KEY", "wire_api": "responses"}
    block = [_BEGIN]
    for k, v in entries.items():
        block.append(f"[model_providers.{k}]")
        block += [f"{f} = {_q(v[f])}" for f in ("name", "base_url", "env_key", "wire_api") if f in v]
        block.append("")
    block.append(_END)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(outside.rstrip() + ("\n\n" if outside.strip() else "") + "\n".join(block) + "\n",
                    encoding="utf-8")


def _args(self, cfg):
    out = ["-c", f"model_provider={cfg['provider']}", "-m", cfg["model"]]
    if cfg.get("context"):
        out += ["-c", f"model_context_window={cfg['context']}"]
    return out


Codex.endpoint_support = True
Codex.configure_endpoint = _configure
Codex.endpoint_args = _args
Codex.chat_env = lambda self, cfg: {"ORK_ENDPOINT_KEY": "none"} if cfg.get("endpoint") else {}
