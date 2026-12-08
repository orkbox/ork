"""opencode (open source, many providers). Behaviour as of opencode 1.19:
- instructions: ~/.config/opencode/AGENTS.md (global), then AGENTS.md from the working directory
  upward, stopping at the project root for folders outside the home (Ork's projects): the shared
  rules go into the global file (without it, opencode would read ~/.claude/CLAUDE.md);
- resume: `opencode -c` (last session of the project);
- custom commands: ~/.config/opencode/commands/<name>.md -> /<name>, $ARGUMENTS supported;
- models: `-m provider/model`; logins with `opencode auth login` (providers).
"""
from .base import Harness
import config

CONF = config.HARNESS_HOME / ".config" / "opencode"
DATA = config.HARNESS_HOME / ".local" / "share" / "opencode"


class Opencode(Harness):
    id = "opencode"
    label = "opencode"
    provider = "Open source"
    icon = "opencode.svg"
    status = "ready"
    binary = "opencode"
    package = "opencode-ai"
    project_file = "AGENTS.md"
    shared_global = CONF / "AGENTS.md"
    wrap_command = CONF / "commands" / "wrap.md"
    resume_args = ("-c",)
    model_flag = "-m"
    install_hint = "npm install -g opencode-ai (Ork: Install, on its Node 22 runtime)"

    def recipe(self, action):
        import provision
        return provision.npm_recipe(self.package, self.binary, action)

    def data_paths(self):
        return [str(CONF), str(DATA)]

    def backup_filters(self):
        return [f"- {DATA}/auth.json", f"- {DATA}/bin/", f"- {DATA}/log/"]


# ---- custom endpoint (opencode 1.19 config format, checked with `opencode models`) ----
import json as _json
from . import endpoints as _ep


def _configure(self, cfg):
    """A provider in ~/.config/opencode/opencode.json (AI SDK openai-compatible): URL, model,
    limits, placeholder key "none" — the endpoint must be keyless (opencode cannot read the vault)."""
    path = CONF / "opencode.json"
    try:
        data = _json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {"$schema": "https://opencode.ai/config.json"}
    prov = data.setdefault("provider", {}).setdefault(cfg["provider"], {})
    prov.update({"npm": "@ai-sdk/openai-compatible", "name": _ep.host_of(cfg["endpoint"]),
                 "options": {"baseURL": cfg["endpoint"], "apiKey": "none"}})
    model = {"name": cfg["model"]}
    if cfg.get("context"):
        model["limit"] = {"context": cfg["context"], "output": _ep.max_tokens(cfg)}
    prov.setdefault("models", {})[cfg["model"]] = model
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_json.dumps(data, indent=2) + "\n", encoding="utf-8")


Opencode.endpoint_support = True
Opencode.configure_endpoint = _configure
Opencode.endpoint_args = lambda self, cfg: ["-m", f"{cfg['provider']}/{cfg['model']}"]
