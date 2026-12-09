"""Ork system prompts: the texts Ork injects into every project chat.

Each prompt has a default ("source", tracked in git) and an optional local override written
from Settings → Prompts. Overrides live in prompts.local/ (outside git, inside the backup).
Restoring the default deletes the override. After every change the prompt is applied to
where the harnesses read it (see context.py).
"""
import config
import harnesses

BASE_DIR = config.CODE_DIR                     # defaults, tracked in git
LOCAL_DIR = config.ORK_HOME / "prompts.local"  # overrides written from Settings → Prompts
MAX_LEN = 200_000

_HARNESS_PH = {"{project_file}": "the project's instruction file for the chat's harness "
                                 "(CLAUDE.md, AGENTS.md…)",
               "{harness_label}": "name of the harness running the chat"}

PROMPTS = {
    "shared": {
        "title": "Shared context",
        "desc": "Common rules read by every project chat, whatever its harness.",
        "placeholders": {"{project_rules_where}": "where that harness finds Ork's per-project rules (the "
                                                  "vault entries the project may use, its knowledgebase pages)",
                         "{table}": "(legacy) the whole vault list; the default no longer uses it: each "
                                    "project gets only its own entries in its project rules",
                         "{harness_notes}": "the notes of the chat's harness (the "
                                            "«Harness notes» prompts below)",
                         "{group_context_where}": "where that harness finds the workspace context",
                         "<!-- if NAME -->…<!-- endif -->": "text kept only where this installation "
                                    "has NAME: apps, chat-limits, root-chats, root, user-mode, "
                                    "single-user (!NAME: where it has not)",
                         **_HARNESS_PH},
        "default": BASE_DIR / "shared_context.md",
        "applies": "Immediately, for every chat (next time it reads its instructions).",
    },
    "project": {
        "title": "Instruction file of new projects",
        "desc": "Template of the file created with every new project "
                "(CLAUDE.md, AGENTS.md… depending on the harness).",
        "placeholders": {"{name}": "project name", "{description}": "description",
                         "{slug}": "slug", "{path}": "project folder",
                         "{created_at}": "creation date"},
        "default": BASE_DIR / "prompts" / "project.md",
        "applies": "Only for projects created from now on.",
    },
    "remote": {
        "title": "Context of remote projects",
        "desc": "Rules for chats that run on a remote machine, in place of the shared "
                "context: written in Ork's block at the top of the project file, synced there.",
        "placeholders": {"{remote_host}": "user@host of the machine", "{remote_dir}": "project folder there",
                         "{harness_notes}": "the notes of the chat's harness", **_HARNESS_PH},
        "default": BASE_DIR / "prompts" / "remote_context.md",
        "applies": "Immediately, for every remote project.",
    },
    "wrap": {
        "title": "/wrap command",
        "desc": "Instructions of the /wrap command that closes a block of work.",
        "placeholders": {"$ARGUMENTS": "text written after /wrap", **_HARNESS_PH},
        "default": BASE_DIR / "prompts" / "wrap.md",
        "applies": "Immediately, for every chat.",
    },
}


def notes_id(hid):
    return f"harness_{hid}"


# One "Harness notes" prompt per usable harness: what is true only for that tool
# (memory, plugins, resume…). It fills {harness_notes} in the shared context.
for _h in harnesses.REGISTRY.values():
    _f = BASE_DIR / "prompts" / f"harness_{_h.id}.md"
    if _h.status == "ready" and _f.exists():
        PROMPTS[notes_id(_h.id)] = {
            "title": f"Harness notes: {_h.label}",
            "desc": f"Rules that apply only to chats running on {_h.label}; inserted in the "
                    "shared context at {harness_notes}.",
            "placeholders": dict(_HARNESS_PH),
            "default": _f,
            "applies": f"Immediately, for every {_h.label} chat.",
        }


def _override(pid):
    return LOCAL_DIR / f"{pid}.md"


def default_text(pid):
    return PROMPTS[pid]["default"].read_text(encoding="utf-8")


def get_text(pid):
    o = _override(pid)
    return o.read_text(encoding="utf-8") if o.exists() else default_text(pid)


def info(pid, with_text=False):
    p = PROMPTS[pid]
    out = {"id": pid, "title": p["title"], "desc": p["desc"], "applies": p["applies"],
           "placeholders": {**p["placeholders"], **config.placeholder_help()},
           "custom": _override(pid).exists()}
    if with_text:
        out["text"] = get_text(pid)
        out["default"] = default_text(pid)
    return out


def list_prompts():
    return [info(pid) for pid in PROMPTS]


def set_text(pid, text):
    if pid not in PROMPTS:
        raise KeyError(pid)
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The text cannot be empty (use «Restore default»)")
    if len(text) > MAX_LEN:
        raise ValueError("Text too long")
    text = text.replace("\r\n", "\n")
    if text == default_text(pid):
        _override(pid).unlink(missing_ok=True)
    else:
        LOCAL_DIR.mkdir(exist_ok=True)
        _override(pid).write_text(text, encoding="utf-8")
    apply(pid)
    return info(pid, with_text=True)


def reset(pid):
    if pid not in PROMPTS:
        raise KeyError(pid)
    _override(pid).unlink(missing_ok=True)
    apply(pid)
    return info(pid, with_text=True)


def apply(pid=None):
    """Deliver the effective prompts to the harnesses. "project" is only read at creation."""
    if pid != "project":
        import context
        context.write_all()


def render_project_file(harness, **values):
    # plain replace: user text may contain other braces
    h = harnesses.get(harness)
    extra = {"{" + k + "}": str(v) for k, v in values.items()}
    extra.update({"{project_file}": h.project_file, "{harness_label}": h.label})
    return config.render(get_text("project"), extra)


# ---------- what the chats read on every turn (Settings → Prompts shows it) ----------

SHARED_BUDGET = 5 * 1024          # the shared context, rendered for one harness (+ /wrap when inline)
PROJECT_FILE_BUDGET = 4 * 1024    # a project's own instruction file (/wrap keeps it under this)
TOTAL_BUDGET = 12 * 1024          # everything a chat reads before any work


def _size(path):
    try:
        return path.stat().st_size if path.is_file() and not path.is_symlink() else 0
    except OSError:
        return 0


def context_sizes(top=12):
    """Bytes read on every turn: the shared context per harness, and per project its own file,
    Ork's generated rules and the total (tokens ≈ bytes / 4). The largest projects first."""
    import sqlite3
    import context
    shared = {}
    for h in harnesses.REGISTRY.values():
        if h.status == "ready":
            try:
                n = len(context.shared_text(h).encode())
                inline = len(context.wrap_text(h).encode()) if h.wrap_command is None else 0
                shared[h.id] = {"label": h.label, "bytes": n, "over": n > SHARED_BUDGET + inline}
            except Exception:      # noqa: BLE001 — a harness that cannot render is left out
                pass
    projects = []
    try:
        with sqlite3.connect(config.DB_FILE) as c:
            rows = c.execute("SELECT id, name, harness FROM projects WHERE COALESCE(archived,0)=0").fetchall()
    except sqlite3.Error:
        rows = []
    for slug, name, hid in rows:
        h = harnesses.get(hid)
        pdir = config.project_dir(slug)
        own = _size(pdir / h.project_file)
        rules = sum(_size(pdir / rel) for rel in (h.project_rules_rel, h.group_rules_rel) if rel is not None)
        sh = shared.get(h.id, {}).get("bytes", 0) if h.shared_global is not None else 0
        total = own + rules + sh            # block harnesses: shared and rules are inside `own`
        projects.append({"slug": slug, "name": name, "harness": h.label, "project_file": h.project_file,
                         "own": own, "rules": rules, "shared": sh, "total": total,
                         "over": own > PROJECT_FILE_BUDGET + (0 if h.shared_global is not None else
                                                              shared.get(h.id, {}).get("bytes", 0))
                         or total > TOTAL_BUDGET})
    projects.sort(key=lambda p: -p["total"])
    return {"shared": shared, "projects": projects[:top], "count": len(projects),
            "budgets": {"shared": SHARED_BUDGET, "project_file": PROJECT_FILE_BUDGET, "total": TOTAL_BUDGET}}
