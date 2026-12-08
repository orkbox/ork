"""Claude Code (Anthropic): the reference adapter, fully integrated."""
import json
import os
import re
from pathlib import Path

import config
from .base import Harness

SESSION_ID_RE = re.compile(r"^[0-9a-f-]{36}$")
_REMINDER_RE = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
_COMMAND_RE = re.compile(r"<command-name>(.*?)</command-name>.*?(?:<command-args>(.*?)</command-args>)?", re.S)
_SPINNER_RE = re.compile(r"^\s*\S\s+([A-Z][\w-]+)…\s*\(([^)]*)\)", re.M)


def _user_text(content):
    if isinstance(content, list):
        content = "\n\n".join(x.get("text", "") for x in content
                              if isinstance(x, dict) and x.get("type") == "text")
    if not isinstance(content, str):
        return ""
    text = _REMINDER_RE.sub("", content).strip()
    if text.startswith("<"):
        m = _COMMAND_RE.match(text)  # slash command → show it as typed
        if m:
            return f"{m.group(1)} {(m.group(2) or '').strip()}".strip()
        return ""  # local-command output, hook/bash wrappers, etc.
    return text


class Claude(Harness):
    id = "claude"
    label = "Claude Code"
    provider = "Anthropic"
    icon = "claude.svg"
    status = "ready"
    binary = "claude"
    project_file = "CLAUDE.md"
    group_rules_rel = Path(".claude/rules/ork-group.md")
    project_rules_rel = Path(".claude/rules/ork-project.md")
    # Claude Code also loads the CLAUDE.md of the parent folders: one file serves every project.
    shared_global = config.UPLOAD_DIR / "CLAUDE.md"
    wrap_command = config.CLAUDE_HOME / "commands" / "wrap.md"
    group_context_where = "If `.claude/rules/ork-group.md` exists, it"
    prompt_ready = ("shift+tab to cycle", "? for shortcuts", "\n❯")
    trust_marker = "trust this folder"
    pool_safe = True                 # Ork never passes --dangerously-skip-permissions: it asks first
    trust_keys = ("Down", "Enter")   # the dialog opens on "No, exit"; the next choice is "Yes, I trust"

    def bin_path(self):
        p = config.CLAUDE_BIN
        return p if p and os.path.exists(p) else None

    def auth(self):
        if (config.CLAUDE_HOME / ".credentials.json").is_file():
            return {"ok": True, "detail": "logged in (subscription)", "vault": []}
        if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"):
            return {"ok": True, "detail": "key in the environment", "vault": []}
        return {"ok": False, "detail": "run `claude` once and log in", "vault": []}

    def transcript_dir(self, pdir):
        # Claude Code keys its project logs on the cwd with every non-alnum char → "-".
        return config.CLAUDE_PROJECTS_DIR / re.sub(r"[^A-Za-z0-9]", "-", str(Path(pdir).resolve()))

    def session_dir_portable(self, pdir):
        return self.transcript_dir(pdir)

    def launch(self, pdir, cfg):
        exe = config.CLAUDE_BIN
        tdir = self.transcript_dir(pdir)
        has_history = tdir.is_dir() and any(tdir.glob("*.jsonl"))
        opts = ["--model", cfg["model"]] if cfg.get("model") else []
        return {"new": [exe, *opts],
                "resume": [exe, "--continue", *opts] if has_history else None}

    # ---- pool seats: locked settings (never a permission-skipping flag) ----
    def seat_args(self, settings_path):
        args = ["--permission-mode", "default"]
        if settings_path:
            args += ["--settings", settings_path]
        return args

    def seat_settings(self, pdir):
        """Claude Code settings for a seat, passed with --settings from a file the seat user cannot
        change (deny rules of any settings source win over allow rules): default permission mode,
        bypass mode disabled, no web fetch, no reads or edits outside the seat folder's tree in the
        usual places (the OS already refuses most: the seat user owns nothing else), no reading its
        own login."""
        pdir = os.path.abspath(pdir)
        roots = ["/etc", "/root", "/home", "/var", "/srv", "/opt", "/mnt", "/media", "/usr/local", "/tmp", "/proc",
                 "/sys", "/run", "/boot"]
        outside = [r for r in roots if not (pdir + "/").startswith(r + "/")]
        # inside a root that holds the seat folder: its siblings that matter (the Ork folder's data)
        ork_home = os.path.abspath(str(config.ORK_HOME))
        for sub in ("uploads", "knowledgebase", "run", "logs", "pools", "home", ".ssh", "ork.db", "install.conf",
                    "prompts.local", ".ork-backup"):
            outside.append(f"{ork_home}/{sub}")
        deny = ["WebFetch", "Read(~/.claude/**)", "Read(~/.claude.json)", "Read(~/.ssh/**)", "Edit(~/.claude/**)",
                "Edit(~/.claude.json)", "Edit(~/.bashrc)", "Edit(~/.profile)"]
        for r in outside:
            deny += [f"Read(/{r}/**)", f"Edit(/{r}/**)"]     # "//path": an absolute path for Claude Code
        return {"permissions": {"defaultMode": "default", "disableBypassPermissionsMode": "disable",
                                "deny": deny},
                "enableAllProjectMcpServers": False}

    def models(self):
        # Aliases of `claude --model`: each follows the latest model of its family.
        return [{"id": "", "label": "Default (as set in Claude Code)"},
                {"id": "fable", "label": "Fable"},
                {"id": "opus", "label": "Opus"},
                {"id": "sonnet", "label": "Sonnet"},
                {"id": "haiku", "label": "Haiku"}]

    def data_paths(self):
        return [str(config.CLAUDE_HOME), str(config.CLAUDE_JSON)]

    def recipe(self, action):
        # Anthropic's native installer (into ~/.local/bin). No uninstall from Ork: it is the
        # default harness and the chats of existing projects depend on it.
        if action == "install":
            return 'curl -fsSL https://claude.ai/install.sh | bash\n"$HOME/.local/bin/claude" --version\n'
        if action == "update":
            return 'export PATH="$HOME/.local/bin:$PATH"\nclaude update\nclaude --version\n'
        return ""

    # ---- transcripts: read-only view of Claude Code's .jsonl logs ----
    def session_size(self, pdir):
        latest = max(self.transcript_dir(pdir).glob("*.jsonl"),
                     key=lambda x: x.stat().st_mtime, default=None)
        return latest.stat().st_size if latest else 0

    def list_transcripts(self, pdir):
        tdir = self.transcript_dir(pdir)
        if not tdir.is_dir():
            return []
        out = []
        for p in sorted(tdir.glob("*.jsonl"), key=lambda x: x.stat().st_mtime, reverse=True):
            title = ""
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    for i, line in enumerate(f):
                        if i > 400:
                            break
                        if '"type":"user"' not in line:
                            continue
                        d = json.loads(line)
                        if d.get("isMeta") or d.get("isSidechain"):
                            continue
                        title = _user_text((d.get("message") or {}).get("content"))
                        if title:
                            break
            except (OSError, ValueError):
                pass
            st = p.stat()
            out.append({"id": p.stem, "mtime": st.st_mtime, "size": st.st_size,
                        "title": title[:120]})
        return out

    def read_transcript(self, pdir, sid):
        """User prompts + assistant text, one entry per turn (tool calls/results skipped)."""
        path = self.transcript_dir(pdir) / f"{sid}.jsonl"
        if not SESSION_ID_RE.match(sid) or not path.is_file():
            return None
        msgs = []
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"type":"user"' not in line and '"type":"assistant"' not in line:
                    continue  # cheap pre-filter: logs can be tens of MB
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("isSidechain") or d.get("isMeta"):
                    continue
                role = d.get("type")
                content = (d.get("message") or {}).get("content")
                if role == "user":
                    text = _user_text(content)
                elif role == "assistant" and isinstance(content, list):
                    text = "\n\n".join(x.get("text", "") for x in content
                                       if isinstance(x, dict) and x.get("type") == "text").strip()
                else:
                    continue
                if not text:
                    continue
                if msgs and msgs[-1]["role"] == role == "assistant":
                    msgs[-1]["text"] += "\n\n" + text  # several text blocks in one turn
                    continue
                msgs.append({"role": role, "text": text, "ts": d.get("timestamp", "")})
        return msgs

    # ---- state read from the screen ----
    def state(self, pane):
        """Read Claude Code's state from the bottom of its chat screen.

        Only the UI chrome is inspected (input box, status line, dialogs), never the
        conversation above it, which can contain any text.
        working  — generating ("esc to interrupt" in the status line); detail =
                   Claude's own spinner verb and elapsed time, e.g. "Ruminating · 7s"
        waiting  — a permission prompt or a question is waiting for the user
        trust    — the "trust this folder" dialog of a brand-new project
        ready    — idle at the prompt
        starting — none of the above yet
        """
        lines = pane.rstrip().splitlines()
        rules = [i for i, l in enumerate(lines) if re.match(r"^─{20,}\s*$", l)]
        # Input box = "❯ ..." between the last two horizontal rules.
        if len(rules) >= 2 and rules[-1] >= len(lines) - 6 and \
                any(l.lstrip().startswith("❯") for l in lines[rules[-2] + 1:rules[-1]]):
            status = "\n".join(lines[rules[-1] + 1:])
            if "esc to interrupt" not in status:
                return "ready", ""
            spinner = None
            for l in reversed(lines[max(0, rules[-2] - 6):rules[-2]]):
                spinner = _SPINNER_RE.match(l)
                if spinner:
                    break
            if spinner:
                elapsed = spinner.group(2).split("·")[0].strip()
                return "working", f"{spinner.group(1)} · {elapsed}" if elapsed else spinner.group(1)
            return "working", ""
        # No input box: a dialog has taken its place at the bottom.
        bottom = "\n".join(lines[-14:])
        if "trust this folder" in bottom:
            return "trust", ""
        if re.search(r"Do you want|Would you like|❯ 1\.|Enter to (select|confirm)|Esc to cancel", bottom):
            return "waiting", ""
        return "starting", ""
