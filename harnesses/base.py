"""Base class of the harness adapters: what Ork needs to know to run a chat tool.

Three support levels, so a harness is useful before it is fully integrated:
  1. terminal    launch() — the chat tab works as a terminal
  2. context     project_file / group_rules_rel — Ork's context reaches the harness
  3. integrated  transcripts, state, ask — history view, status badges, "Ask"
Optional methods return None / [] by default; capabilities() reports which are real.
"""
import os
import shutil
import subprocess
from pathlib import Path


def _carry(src, dst):
    """Copy the regular files of src into dst (symlinks skipped, newer files win).
    Returns how many files were copied; 0 when either side is missing."""
    if not src or not dst or not src.is_dir() or src.is_symlink():
        return 0
    n = 0
    for root, dirs, files in os.walk(src):
        rel = Path(root).relative_to(src)
        dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
        for f in files:
            s = Path(root) / f
            if s.is_symlink() or not s.is_file():
                continue
            d = dst / rel / f
            if d.is_symlink():
                continue
            if d.exists() and d.stat().st_mtime >= s.stat().st_mtime:
                continue
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, d)
            n += 1
    return n


class Harness:
    id = ""
    label = ""
    provider = ""
    icon = ""               # file name in assets/harness/
    status = "planned"      # "ready": selectable; "planned": shown, not usable yet
    binary = ""             # executable name looked up on PATH by detect()
    install_hint = ""       # how to install it (shown when it is missing)
    project_file = "AGENTS.md"   # the project's own instruction file
    group_rules_rel = None       # where the group context copy goes (relative), if supported
    project_rules_rel = None     # where Ork's per-project rules go (vault entries the project may
                                 # use, its knowledgebase pages); None: in the managed block
    shared_global = None         # a file every chat of this harness reads (the shared rules);
                                 # None: Ork keeps them in a managed block of the project file
    wrap_command = None          # where the /wrap custom command is installed; None: the
                                 # instructions go into the shared rules instead
    # How the shared rules point at the group context (start of a sentence).
    group_context_where = "If a «Workspace context» section follows these rules, it"
    endpoint_support = False     # can be pointed at a custom OpenAI-compatible endpoint
    endpoint_keys = "none"       # "reference": can read the endpoint's key from the vault at run time
    resume_args = ("--continue",)   # resumes the last conversation of the working directory
    model_flag = "--model"
    prompt_ready = ()            # screen markers of an idle prompt ("ask" needs them)
    trust_marker = ""            # screen text of a first-run trust dialog
    trust_keys = ()              # tmux keys that answer "yes" to it (the Graph Editor's "Trust folder")
    pool_safe = False            # runs in a restricted mode by default (asks before acting): pool seats
                                 # with other harnesses get a warning in the join form (docs/pools.md)

    # ---- level 1: terminal ----
    def bin_path(self):
        if not self.binary:
            return None
        local = os.path.expanduser(f"~/.local/bin/{self.binary}")
        return shutil.which(self.binary) or (local if os.path.exists(local) else None)

    def detect(self):
        path = self.bin_path()
        return {"installed": bool(path), "path": path or "", "version": self._version(path)}

    _versions = {}   # (path, mtime) -> version: `--version` of a CLI can take a second

    def _version(self, path):
        if not path:
            return ""
        try:
            key = (path, os.stat(path).st_mtime)
        except OSError:
            return ""
        if key not in Harness._versions:
            Harness._versions[key] = self._probe_version(path)
        return Harness._versions[key]

    def _probe_version(self, path):
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10)
            return (out.stdout or out.stderr).strip().splitlines()[0][:80]
        except (OSError, subprocess.SubprocessError, IndexError):
            return ""

    def auth(self):
        """{"ok": True/False/None (unknown), "detail": str, "vault": [entry names]}"""
        return {"ok": None, "detail": "", "vault": []}

    def launch(self, pdir, cfg):
        """{"new": argv, "resume": argv or None} for a chat in project folder `pdir`.
        Default: resume only once Ork has started a chat of this harness in the project
        (ork-chat.sh leaves .ork/chat-started-<id>), so a resume never opens an empty picker."""
        if self.status != "ready":
            raise NotImplementedError(f"harness {self.id} is not implemented yet")
        from pathlib import Path
        exe = self.bin_path() or self.binary
        opts = self.endpoint_args(cfg) if cfg.get("endpoint") else \
            [self.model_flag, cfg["model"]] if cfg.get("model") else []
        started = (Path(pdir) / ".ork" / f"chat-started-{self.id}").exists()
        return {"new": [exe, *opts],
                "resume": [exe, *self.resume_args, *opts] if started and self.resume_args else None}

    def models(self):
        """Models the user can pick for a project: [{"id", "label"}]; [] = no choice.
        The choice is stored as harness_config["model"] ("" = the harness's default)."""
        return []

    def check_config(self, cfg):
        """Validate/normalise a project's harness_config; raise ValueError on bad input."""
        cfg = dict(cfg or {})
        if cfg.get("endpoint"):
            if not self.endpoint_support:
                raise ValueError(f"{self.label} cannot use a custom API endpoint")
            from . import endpoints
            return endpoints.check_config(cfg, self.endpoint_keys)
        cfg.pop("vault", None)   # keys are never passed by Ork: each harness has its own login
        model = str(cfg.get("model") or "")
        if model and model not in {m["id"] for m in self.models()}:
            raise ValueError(f"Unknown model for {self.label}: {model}")
        if model:
            cfg["model"] = model
        else:
            cfg.pop("model", None)
        return cfg

    def data_paths(self):
        """Folders/files holding the harness's own data (chats, settings) for the backup."""
        return []

    def backup_filters(self):
        """rsync filter rules for data_paths(): leave out credentials and re-downloadable files."""
        return []

    # ---- provisioning (see provision.py) ----
    def recipe(self, action):
        """Bash for "install" / "update" / "uninstall", or "" when Ork cannot do it."""
        return ""

    def preflight(self, cfg):
        """URL to check before starting the chat ("" = none): remote endpoints may be offline."""
        return cfg.get("endpoint") or ""

    # ---- custom endpoint, for adapters with endpoint_support ----
    def configure_endpoint(self, cfg):
        """Write the endpoint (URL, model, context; never a key) into the harness's config."""
        raise NotImplementedError

    def endpoint_args(self, cfg):
        """Launch options that select the endpoint's model."""
        return []

    def seat_args(self, settings_path):
        """Extra arguments of a pool seat's chat (docs/pools.md: seat user). Default: none."""
        return []

    def seat_settings(self, pdir):
        """The harness's settings for a pool seat as a dict, written by Ork into run/seat/ (the seat
        user can read it, not change it) and passed with seat_args; None: the harness has none."""
        return None

    def chat_env(self, cfg):
        """Non-secret environment for the chat (e.g. a placeholder key a tool insists on)."""
        return {}

    def login_hint(self, cfg):
        """What the user does once in the chat to log in to the endpoint ("" = nothing)."""
        return ""

    def on_create(self, cfg):
        """Called when a project is created with this harness (after check_config)."""
        if cfg.get("endpoint"):
            self.configure_endpoint(cfg)

    def forget(self):
        """Drop cached probes after an install/update."""

    # ---- sessions that follow the chat between users ("run as root", see carry.py) ----
    def session_dir_portable(self, pdir):
        """The folder under the harness's HOME that holds only this project's conversations, so
        it can be copied to another user's HOME (same path below HOME) and resumed there.
        None = not portable (the harness keeps every project in one database): the other user
        starts a new chat. ork-root-chat computes the same path on root's side."""
        return None

    def carry_out(self, pdir):
        """This user's conversations of the project → <pdir>/.ork/carry/<id>/ (before a switch)."""
        return _carry(self.session_dir_portable(pdir), Path(pdir) / ".ork" / "carry" / self.id)

    def carry_in(self, pdir):
        """<pdir>/.ork/carry/<id>/ → this user's conversations of the project (after a switch);
        newer files win, the carry folder is removed."""
        src = Path(pdir) / ".ork" / "carry" / self.id
        n = _carry(src, self.session_dir_portable(pdir))
        shutil.rmtree(src, ignore_errors=True)
        return n

    # ---- level 3: integrated (optional) ----
    def session_size(self, pdir):
        return 0

    def list_transcripts(self, pdir):
        return None

    def read_transcript(self, pdir, sid):
        return None

    def state(self, pane):
        """(state, detail) read from the chat screen, or None when not supported."""
        return None

    def capabilities(self):
        own = lambda name: getattr(type(self), name) is not getattr(Harness, name)
        return {"launch": own("launch"), "transcripts": own("list_transcripts"),
                "state": own("state"), "ask": bool(self.prompt_ready)}

    def info(self, probe=False):
        d = {"id": self.id, "label": self.label, "provider": self.provider,
             "icon": self.icon, "status": self.status, "project_file": self.project_file,
             "capabilities": self.capabilities(), "models": self.models(),
             "install_hint": self.install_hint, "recipe": bool(self.recipe("install")),
             "endpoint_support": self.endpoint_support, "endpoint_keys": self.endpoint_keys,
             "binary": self.binary}
        if probe:
            import provision
            d["detect"] = self.detect()
            d["actions"] = provision.available(self)
            d["projects"] = len(provision.projects_using(self.id))
        return d
