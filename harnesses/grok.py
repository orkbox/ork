"""Grok Build (xAI). Behaviour as of grok 1.0.89:
- instructions: ~/.grok/AGENTS.md (global, always loaded); project files load only after the
  project is trusted (first start asks) — the shared rules go into the global file;
- resume: `grok -c` (most recent session of the working directory);
- no custom slash commands documented: /wrap is written into the shared rules instead;
- login: browser sign-in on first start (`grok login`), or XAI_API_KEY; models: `-m <id>`.
"""
from .base import Harness
import config

HOME = config.HARNESS_HOME / ".grok"


class Grok(Harness):
    id = "grok"
    label = "Grok Build"
    provider = "xAI"
    icon = "grok.svg"
    status = "ready"
    binary = "grok"
    package = "@xai-official/grok"
    project_file = "AGENTS.md"
    shared_global = HOME / "AGENTS.md"
    wrap_command = None
    resume_args = ("-c",)
    model_flag = "-m"
    install_hint = "npm i -g @xai-official/grok (Ork: Install, on its Node 22 runtime)"

    def recipe(self, action):
        import provision
        return provision.npm_recipe(self.package, self.binary, action)

    def data_paths(self):
        return [str(HOME)]

    def backup_filters(self):
        return [f"- {HOME}/auth.json", f"- {HOME}/bin/", f"- {HOME}/downloads/", f"- {HOME}/leader.sock"]


# ---- custom endpoint: [model.<name>] in ~/.grok/config.toml ----
import re as _re
from . import _tomlblock as _toml
from . import endpoints as _ep

_BEGIN, _END = "# ORK:BEGIN custom endpoints (managed by Ork)", "# ORK:END"


def _model_key(cfg):
    return f"{cfg['provider']}-" + _re.sub(r"[^A-Za-z0-9_-]+", "-", cfg["model"]).strip("-")[:60]


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _configure(self, cfg):
    """One [model.<name>] per endpoint model, in a block Ork manages at the end of config.toml.
    env_key names ORK_ENDPOINT_KEY, which the chat gets as the placeholder "none": with it Grok
    uses the endpoint without an xAI sign-in. Keyless endpoints only."""
    path = HOME / "config.toml"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    m = _re.search(_re.escape(_BEGIN) + r".*?" + _re.escape(_END) + r"\n?", text, _re.S)
    outside = (text[:m.start()] + text[m.end():]) if m else text
    entries = {}
    if m:
        try:
            entries = {k: v for k, v in (_toml.loads(m.group(0)).get("model") or {}).items()}
        except _toml.TOMLDecodeError:
            entries = {}
    entries[_model_key(cfg)] = {"model": cfg["model"], "base_url": cfg["endpoint"],
                                "name": f"{cfg['model']} ({_ep.host_of(cfg['endpoint'])})",
                                "env_key": "ORK_ENDPOINT_KEY"}
    block = [_BEGIN]
    for k, v in entries.items():
        block.append(f"[model.{k}]")
        block += [f"{f} = {_q(v[f])}" for f in ("model", "base_url", "name", "env_key") if f in v]
        block.append("")
    block.append(_END)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(outside.rstrip() + "\n\n" + "\n".join(block) + "\n", encoding="utf-8")


Grok.endpoint_support = True
Grok.configure_endpoint = _configure
Grok.endpoint_args = lambda self, cfg: ["-m", _model_key(cfg)]
Grok.chat_env = lambda self, cfg: {"ORK_ENDPOINT_KEY": "none"} if cfg.get("endpoint") else {}
