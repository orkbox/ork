"""Hermes Agent (Nous Research, many providers). Behaviour as of hermes-agent 0.19:
- instructions: one project file per session, first match of .hermes.md, AGENTS.override.md,
  AGENTS.md, CLAUDE.md, from the git root down to the working directory; the only global file is
  ~/.hermes/SOUL.md, which is the agent's *identity*, so Ork does not touch it: shared rules and
  group context go into Ork's managed block at the top of the project's AGENTS.md;
- resume: `hermes -c` (most recent session, workspace-scoped);
- models: `-m <model>` (provider set with `hermes model`); keys in ~/.hermes (setup wizard);
- installed from PyPI into its own virtualenv (the official script may install system packages
  with sudo: not used).
"""
from .base import Harness
import config

HOME = config.HARNESS_HOME / ".hermes"
VENV_REL = ".local/share/ork-runtimes/hermes"


class Hermes(Harness):
    id = "hermes"
    label = "Hermes Agent"
    provider = "Nous Research"
    icon = "hermes.svg"
    status = "ready"
    binary = "hermes"
    project_file = "AGENTS.md"
    shared_global = None
    wrap_command = None
    resume_args = ("-c",)
    model_flag = "-m"
    group_context_where = "The «Workspace context» section below these rules, when present,"
    install_hint = "pip install hermes-agent in a virtualenv (Python 3.11–3.13)"

    def recipe(self, action):
        venv = "$HOME/" + VENV_REL
        if action in ("install", "update"):
            return f"""
py=""
for c in python3.13 python3.12 python3.11 python3; do
  if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] < (3,14)))'; then py="$c"; break; fi
done
[ -n "$py" ] || {{ echo "Hermes needs Python 3.11–3.13"; exit 1; }}
# a virtualenv copied from another home (e.g. /root before the switch to user mode) keeps
# scripts pointing at the old path: rebuild it when its pip does not run from here
if [ -d "{venv}" ] && ! "{venv}/bin/pip" --version >/dev/null 2>&1; then
  echo "== rebuilding the virtualenv (it was created for another location)"
  rm -rf "{venv}"
fi
[ -x "{venv}/bin/python" ] || "$py" -m venv "{venv}" || {{ echo "cannot create a virtualenv (python3-venv missing?)"; exit 1; }}
"{venv}/bin/python" -m pip install -q --disable-pip-version-check --upgrade pip
echo "== pip install -U hermes-agent"
"{venv}/bin/python" -m pip install --disable-pip-version-check -U hermes-agent
mkdir -p "$HOME/.local/bin"
ln -sf "{venv}/bin/hermes" "$HOME/.local/bin/hermes"
"$HOME/.local/bin/hermes" --version | head -1
"""
        if action == "uninstall":
            return f"""
rm -rf "{venv}" "$HOME/.local/bin/hermes"
echo "Hermes removed (its settings and chats in ~/.hermes are kept)"
"""
        return ""

    def data_paths(self):
        return [str(HOME)]

    def backup_filters(self):
        return [f"- {HOME}/.env", f"- {HOME}/auth.json", f"- {HOME}/hermes-agent/", f"- {HOME}/logs/"]


# ---- custom endpoint: a named provider in ~/.hermes/config.yaml ----
from . import endpoints as _ep


def _configure(self, cfg):
    """providers.<id> (base_url, placeholder api_key "none", default_model, per-model
    context_length) — keyless endpoints only: Hermes cannot read the vault. model.default is
    set only when empty, so Hermes' first-run check passes without overriding a user's choice;
    each project selects its endpoint at launch (--provider custom:<id> -m <model>)."""
    import yaml
    path = HOME / "config.yaml"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    entry = {"name": _ep.host_of(cfg["endpoint"]), "base_url": cfg["endpoint"], "api_key": "none",
             "default_model": cfg["model"]}
    if cfg.get("context"):
        entry["models"] = {cfg["model"]: {"context_length": cfg["context"]}}
    providers = data.get("providers") if isinstance(data.get("providers"), dict) else {}
    old = providers.get(cfg["provider"]) or {}
    if old.get("models") and entry.get("models"):
        entry["models"] = {**old["models"], **entry["models"]}
    providers[cfg["provider"]] = entry
    data["providers"] = providers
    model = data.get("model")
    if not (isinstance(model, dict) and model.get("default")) and not (isinstance(model, str) and model):
        data["model"] = {"default": cfg["model"], "provider": f"custom:{cfg['provider']}"}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


Hermes.endpoint_support = True
Hermes.configure_endpoint = _configure
Hermes.endpoint_args = lambda self, cfg: ["--provider", f"custom:{cfg['provider']}", "-m", cfg["model"]]
