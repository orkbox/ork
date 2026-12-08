"""pi coding agent (open source, any provider): context delivered, history readable.

Behaviour as of pi 1.5:
- context files: AGENTS.md (preferred over CLAUDE.md in the same folder) from the working
  directory and every parent, so one uploads/AGENTS.md serves all pi projects;
- `pi --continue` resumes the last session of the working directory;
- sessions: <agent-dir>/sessions/--<cwd with / as ->--/<timestamp>_<id>.jsonl;
- prompt templates in <agent-dir>/prompts/*.md become slash commands (same format as Claude's);
- tools run without permission prompts, with the rights of the user running Ork.
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path

import config
from . import endpoints
from .base import Harness

SESSION_ID_RE = re.compile(r"^[0-9a-f-]{8,40}$")


def _text(content):
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        return "\n\n".join(x.get("text", "") for x in content
                           if isinstance(x, dict) and x.get("type") == "text").strip()
    return ""


class Pi(Harness):
    id = "pi"
    label = "pi"
    provider = "Open source"
    icon = "pi.svg"
    status = "ready"
    binary = "pi"
    project_file = "AGENTS.md"
    shared_global = config.UPLOAD_DIR / "AGENTS.md"
    install_hint = "npm install -g @earendil-works/pi-coding-agent   (needs Node >= 22.19)"
    package = "@earendil-works/pi-coding-agent"
    endpoint_support = True
    endpoint_keys = "reference"      # /login with !python3 <ork>/vault.py get NAME

    @property
    def agent_dir(self):
        return Path(os.environ.get("PI_CODING_AGENT_DIR") or config.HARNESS_HOME / ".pi" / "agent")

    @property
    def wrap_command(self):
        return self.agent_dir / "prompts" / "wrap.md"

    def bin_path(self):
        local = config.HARNESS_HOME / ".local" / "bin" / "pi"
        return super().bin_path() or (str(local) if local.exists() else None)

    # ---- models: whatever pi has credentials or an endpoint for ----
    _models = (0, [])

    def _listed(self):
        """[(provider, model id)] from `pi --list-models`, cached for a minute."""
        exe = self.bin_path()
        if not exe:
            return []
        if time.time() - Pi._models[0] > 60:
            found = []
            try:
                out = subprocess.run([exe, "--list-models"], capture_output=True, text=True,
                                     timeout=20, stdin=subprocess.DEVNULL,
                                     env={**os.environ, "PI_OFFLINE": "1"}).stdout
                for line in out.splitlines()[1:]:
                    cols = line.split()
                    if len(cols) >= 2 and not line.startswith(" "):
                        found.append((cols[0], cols[1]))
            except (OSError, subprocess.SubprocessError):
                pass
            Pi._models = (time.time(), found)
        return Pi._models[1]

    def _default(self):
        try:
            d = json.loads((self.agent_dir / "settings.json").read_text(encoding="utf-8"))
            return f"{d['defaultProvider']}/{d['defaultModel']}"
        except (OSError, ValueError, KeyError):
            return ""

    def _logged_in(self):
        try:
            return set(json.loads((self.agent_dir / "auth.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return set()

    def _usable(self):
        """Models pi can use; its own gateway (radius) lists a catalog even without a login."""
        return [(p, m) for p, m in self._listed() if p != "radius" or "radius" in self._logged_in()]

    def models(self):
        # Hundreds of models: the wizard offers the default and each family's "latest" alias.
        default = self._default()
        out = [{"id": "", "label": f"Default ({default.partition('/')[2] or 'as set in pi'})"}]
        out += [{"id": f"{p}/{m}", "label": f"{m.lstrip('~').replace('-latest', '')} (latest, {p})"}
                for p, m in self._usable() if m.startswith("~")]
        return out

    def check_config(self, cfg):
        if (cfg or {}).get("endpoint"):
            return Harness.check_config(self, cfg)
        # Any model pi lists is accepted, not only the ones the wizard shows.
        model = str((cfg or {}).get("model") or "")
        if model and model not in {f"{p}/{m}" for p, m in self._listed()}:
            raise ValueError(f"Unknown model for {self.label}: {model}")
        return Harness.check_config(self, {k: v for k, v in (cfg or {}).items() if k != "model"}) | \
            ({"model": model} if model else {})

    def auth(self):
        n = len(self._usable())
        if n:
            return {"ok": True, "detail": f"{n} models available", "vault": []}
        return {"ok": False, "vault": [],
                "detail": "no provider yet: run `pi` and /login, or add an endpoint to models.json"}

    # ---- launch ----
    def session_dir(self, pdir):
        cwd = str(Path(pdir).resolve())
        return self.agent_dir / "sessions" / ("--" + cwd.strip("/").replace("/", "-") + "--")

    def session_dir_portable(self, pdir):
        return self.session_dir(pdir)

    # ---- custom endpoint: a provider in pi's models.json ----
    def configure_endpoint(self, cfg):
        """Add the endpoint and model to pi's models.json: base URL, model, context — no key."""
        path = self.agent_dir / "models.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        prov = data.setdefault("providers", {}).setdefault(cfg["provider"], {})
        prov.update({"name": endpoints.host_of(cfg["endpoint"]),
                     "baseUrl": cfg["endpoint"], "api": "openai-completions"})
        if cfg.get("login", "none") == "none":
            prov["apiKey"] = "none"       # a placeholder, not a secret: the endpoint needs no key
        elif prov.get("apiKey") == "none":
            prov.pop("apiKey")            # the user logs in from the chat with a vault reference
        entry = {"id": cfg["model"]}
        if cfg.get("context"):
            entry["contextWindow"] = cfg["context"]
            entry["maxTokens"] = endpoints.max_tokens(cfg)
        elif cfg.get("max_tokens"):
            entry["maxTokens"] = cfg["max_tokens"]
        models = [m for m in prov.get("models", []) if m.get("id") != cfg["model"]]
        prov["models"] = models + [entry]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        self.forget()

    def endpoint_args(self, cfg):
        return ["--model", f"{cfg['provider']}/{cfg['model']}"]

    def login_hint(self, cfg):
        if cfg.get("login", "none") == "none":
            return ""
        return (f'/login → Sign in with an API key → "{endpoints.host_of(cfg["endpoint"])}" → '
                f'!python3 {config.CODE_DIR}/vault.py get {cfg["login"]}')

    def launch(self, pdir, cfg):
        exe = self.bin_path() or "pi"
        opts = self.endpoint_args(cfg) if cfg.get("endpoint") else \
            ["--model", cfg["model"]] if cfg.get("model") else []
        sdir = self.session_dir(pdir)
        has_history = sdir.is_dir() and any(sdir.glob("*.jsonl"))
        return {"new": [exe, *opts],
                "resume": [exe, "--continue", *opts] if has_history else None}

    def data_paths(self):
        return [str(self.agent_dir.parent)]

    def backup_filters(self):
        a = str(self.agent_dir)
        return [f"- {a}/auth.json", f"- {a}/bin/", f"- {a}/models-store.json"]

    def recipe(self, action):
        import provision
        node = "$HOME/" + provision.NODE22_REL
        cli = f"{node}/lib/node_modules/{self.package}/dist/bundle/cli.js"
        if action in ("install", "update"):
            return provision.node_snippet() + f"""
echo "== npm install -g {self.package}@latest"
npm install -g --no-fund --no-audit {self.package}@latest
npm cache clean --force 2>/dev/null || true
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/pi" <<WRAP
#!/bin/sh
# pi coding agent, installed by Ork: runs on Ork's Node 22 runtime.
exec "{node}/bin/node" "{cli}" "\\$@"
WRAP
chmod +x "$HOME/.local/bin/pi"
"$HOME/.local/bin/pi" --version
"""
        if action == "uninstall":
            return f"""
export PATH="{node}/bin:$PATH"
npm uninstall -g {self.package} || true
rm -f "$HOME/.local/bin/pi"
echo "pi removed (its data in ~/.pi is kept)"
"""
        return ""

    def forget(self):
        Pi._models = (0, [])

    # ---- transcripts ----
    def _sessions(self, pdir):
        sdir = self.session_dir(pdir)
        return sorted(sdir.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True) \
            if sdir.is_dir() else []

    def session_size(self, pdir):
        files = self._sessions(pdir)
        return files[0].stat().st_size if files else 0

    def _messages(self, path, limit=None):
        msgs = []
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"type":"message"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                m = d.get("message") or {}
                role = m.get("role")
                text = _text(m.get("content")) if role in ("user", "assistant") else ""
                if not text:
                    continue
                if msgs and msgs[-1]["role"] == role == "assistant":
                    msgs[-1]["text"] += "\n\n" + text
                    continue
                msgs.append({"role": role, "text": text, "ts": d.get("timestamp", "")})
                if limit and len(msgs) >= limit:
                    break
        return msgs

    def list_transcripts(self, pdir):
        out = []
        for p in self._sessions(pdir):
            try:
                first = self._messages(p, limit=1)
            except OSError:
                first = []
            st = p.stat()
            out.append({"id": p.stem.rpartition("_")[2], "mtime": st.st_mtime, "size": st.st_size,
                        "title": first[0]["text"][:120] if first and first[0]["role"] == "user" else ""})
        return out

    def read_transcript(self, pdir, sid):
        if not SESSION_ID_RE.match(sid):
            return None
        for p in self._sessions(pdir):
            if p.stem.rpartition("_")[2] == sid:
                return self._messages(p)
        return None
