#!/usr/bin/env python3
"""Ork server: web UI, API and the per-project agent chats."""
import atexit
import base64
import hashlib
import hmac
import http.cookies
import json
import os
import re
import secrets
import selectors
import shutil
import stat
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import backup
import config
import context
import harnesses
import hosts
import kb
import multipart
import pools
import prompts
import provision
import services
import teams
import twofa
import updates
import vault


BASE_DIR = config.CODE_DIR
UPLOAD_DIR = config.UPLOAD_DIR
INDEX_FILE = BASE_DIR / "index.html"
API_VERSION = 1   # bump on incompatible changes of the HTTP API (reported by /api/info)
NO_WEB_UI_TEXT = (b"Ork is running without its web UI (ORK_NO_WEB_UI=1).\n"
                  b"Use the HTTP API under /api/ (GET /api/info), e.g. with ork-cli.\n")
DB_FILE = config.DB_FILE
HOST = "127.0.0.1"  # bind only to loopback — nginx (TLS) is the public-facing edge
PORT = config.PORT

CLAUDE_BIN = config.CLAUDE_BIN
TTYD_BIN = shutil.which("ttyd") or "/usr/bin/ttyd"
TMUX_BIN = shutil.which("tmux") or "/usr/bin/tmux"
TMUX_CONF = str(Path(__file__).resolve().parent / "tmux.conf")
# Ork chats live on their own tmux socket, served by a tmux server that Ork starts
# in a separate systemd scope, so restarting Ork does not kill the chats.
TMUX_SOCKET = config.INSTANCE
# User mode: the tmux server runs as the harness user on a socket in a folder shared with Ork
# (group of the harness user), and lets Ork in with `server-access`; Ork's commands run there
# as the harness user. Root mode: a named socket of root's.
TMUX_SOCK = config.TMUX_DIR / "tmux.sock"
TMUX_ARGS = ["-S", str(TMUX_SOCK)] if config.USER_MODE else ["-L", TMUX_SOCKET]
CHAT_LAUNCHER = str(BASE_DIR / "ork-chat.sh")
LAUNCH_DIR = config.RUN_DIR / "chats"       # <slug>.env: how ork-chat.sh starts the chat
TTYD_PORT_RANGE = (17000, 17999)
CHAT_IDLE_REAP = 6 * 3600        # close chats with no output and no viewer for 6 h
AUTOSAVE_EVERY = 30 * 60         # git autosave of the Ork-managed project repos
RULES_EVERY = 15 * 60            # refresh of the per-project rules (vault list, knowledgebase pages)
GROUPS_DIR = UPLOAD_DIR / ".ork-groups"   # group context files, one <gid>.md each
GIT_MAX_FILE = 20 * 1024 * 1024  # bigger files stay out of the project repos
STATS_SKIP_DIRS = {"venv", "node_modules", "__pycache__", "site-packages"}
# Kept out of the per-project git repos: media, caches, envs and Ork's own files.
PROJECT_GITIGNORE = """# Managed by Ork: files kept out of the project's git autosave
.ork/
.claude/rules/ork-group.md
.env
.venv/
venv/
node_modules/
__pycache__/
*.pyc
.cache/
.pytest_cache/
*.log
# media: too large for git (they are in the backups anyway)
*.mp4
*.mov
*.webm
*.mkv
*.avi
*.wav
*.mp3
*.m4a
*.aac
*.flac
*.ogg
*.opus
"""

SESSION_MAX_AGE = 30 * 24 * 3600  # 30 days
LOGIN_WINDOW = 15 * 60            # 15 min
LOGIN_MAX_ATTEMPTS = 5

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,49}$")
ATTACH_BODY_MAX = 16 * 1024 * 1024   # a team message with attachments for a pool seat (base64)
FILENAME_SAFE = re.compile(r"[^A-Za-z0-9._-]")
RESERVED_SLUGS = {"api", "uploads", "upload", "index.html", "assets",
                  "terminal", "login", "_"}

UPLOAD_DIR.mkdir(exist_ok=True)

# The new-project instruction file template is an editable prompt: prompts/project.md
# (default) or prompts.local/project.md (edited in Settings → Prompts).


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def human_size(n: int) -> str:
    f = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if f < 1024:
            return f"{int(f)} {unit}" if unit == "B" else f"{f:.1f} {unit}"
        f /= 1024
    return f"{f:.1f} PB"


def slugify(name: str) -> str:
    s = (name or "").lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    s = s[:50]
    if not s or not SLUG_RE.match(s):
        s = "project"
    return s


def safe_filename(name: str, keep_dot: bool = False) -> str:
    name = os.path.basename(name or "").strip().replace(" ", "_")
    name = FILENAME_SAFE.sub("_", name)
    if not keep_dot:   # only inside an uploaded folder: .env, .github/ stay as they are
        name = name.lstrip(".")
    return name.strip(".") and name or "file"


def make_project_file(harness, name: str, description: str, slug: str, created_at: str) -> str:
    desc = description.strip() or "_No description provided._"
    pdir = project_dir(slug)
    if not pdir.exists() and (config.SEATS_DIR / slug).is_dir():     # a seat being created
        pdir = config.SEATS_DIR / slug
    path = str(pdir.resolve())
    return prompts.render_project_file(
        harness, name=name, description=desc, slug=slug, path=path, created_at=created_at,
    )


# ---------- DB ----------

def db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def db_init():
    with db() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        c.execute("""
            CREATE TABLE IF NOT EXISTS groups (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                icon TEXT DEFAULT '',
                color TEXT DEFAULT '',
                created_at TEXT NOT NULL
            )
        """)
        # Migration: add projects.group_id (pure metadata, never touches folders).
        cols = [r[1] for r in c.execute("PRAGMA table_info(projects)")]
        if "group_id" not in cols:
            c.execute("ALTER TABLE projects ADD COLUMN group_id TEXT")
        # Migration: archive / favourite flags.
        if "archived" not in cols:
            c.execute("ALTER TABLE projects ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
        if "starred" not in cols:
            c.execute("ALTER TABLE projects ADD COLUMN starred INTEGER NOT NULL DEFAULT 0")
        # Migration: the harness that runs the project's chat (see harnesses/).
        if "harness" not in cols:
            c.execute("ALTER TABLE projects ADD COLUMN harness TEXT NOT NULL DEFAULT 'claude'")
            c.execute("ALTER TABLE projects ADD COLUMN harness_config TEXT NOT NULL DEFAULT '{}'")
        if "run_as_root" not in cols:   # user mode: this project's chat runs as root (opt-in, 2FA)
            c.execute("ALTER TABLE projects ADD COLUMN run_as_root INTEGER NOT NULL DEFAULT 0")
        if "pool_seat" not in cols:     # a seat of another Ork's pool (pools.py): no keys, no root, no KB
            c.execute("ALTER TABLE projects ADD COLUMN pool_seat INTEGER NOT NULL DEFAULT 0")
        if "vault_override" not in cols:    # a seat whose user allowed vault keys (Safety Override)
            c.execute("ALTER TABLE projects ADD COLUMN vault_override INTEGER NOT NULL DEFAULT 0")
        c.execute("""CREATE TABLE IF NOT EXISTS admin_log (
            ts TEXT NOT NULL, username TEXT NOT NULL, project TEXT NOT NULL, action TEXT NOT NULL)""")
    kb.init_db()   # knowledgebase tokens (kb.py)


def get_setting(key, default=None):
    with db() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def set_setting(key, value):
    with db() as c:
        c.execute(
            "INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


RECONNECT_MAX_LIMIT = 20


def chat_reconnect_settings():
    """Settings → Other: what a chat page does when its connection drops."""
    try:
        n = int(get_setting("chat_reconnect_max", "3"))
    except ValueError:
        n = 3
    return {"enabled": get_setting("chat_reconnect", "1") == "1",
            "max": min(max(n, 1), RECONNECT_MAX_LIMIT), "delay": 10}


def save_chat_reconnect_settings(body):
    if "enabled" in body:
        set_setting("chat_reconnect", "1" if body["enabled"] else "0")
    if "max" in body:
        try:
            n = int(body["max"])
        except (TypeError, ValueError):
            raise ValueError("Max attempts: a whole number")
        if not 1 <= n <= RECONNECT_MAX_LIMIT:
            raise ValueError(f"Max attempts: from 1 to {RECONNECT_MAX_LIMIT}")
        set_setting("chat_reconnect_max", str(n))
    return chat_reconnect_settings()


# ---------- Projects ----------

def _host_public(h):
    """The non-secret fields of a remote host, for the UI (None for a local project)."""
    if not h:
        return None
    return {k: h.get(k) for k in ("id", "name", "user", "host", "port", "fingerprint")}


def project_get(pid):
    with db() as c:
        row = c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
    return dict(row) if row else None


def project_list_db():
    with db() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM projects ORDER BY created_at DESC"
        )]


def project_insert(pid, name, description, created_at, harness=harnesses.DEFAULT,
                   harness_config=None):
    with db() as c:
        c.execute(
            "INSERT INTO projects (id,name,description,created_at,harness,harness_config) "
            "VALUES (?,?,?,?,?,?)",
            (pid, name, description, created_at, harness,
             json.dumps(harness_config or {}, ensure_ascii=False)),
        )


def project_harness(pid):
    """The harness adapter that runs this project's chat."""
    proj = project_get(pid)
    return harnesses.get(proj.get("harness") if proj else None)


def copy_project_file(src, dst):
    """Clone (Graph Editor): the instruction file of project src becomes dst's, its paths, UI link
    and title pointing to dst. Local projects only (not remote, not pool seats)."""
    ps, pd = project_get(src), project_get(dst)
    if not ps or not pd:
        raise LookupError("project not found")
    if src == dst or any(p.get("host_id") or p.get("pool_seat") for p in (ps, pd)):
        raise ValueError("only between two local projects")
    fs = project_dir(src) / project_harness(src).project_file
    fd = project_dir(dst) / project_harness(dst).project_file
    if not fs.is_file() or fs.is_symlink() or fs.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("no instruction file to copy")
    text = read_project_file(fs).decode("utf-8", errors="replace")
    text = text.replace(str(project_dir(src).resolve()), str(project_dir(dst).resolve()))
    text = text.replace(f"#/p/{src}", f"#/p/{dst}")
    lines = text.split("\n")
    for i, line in enumerate(lines):      # the title: the first heading
        if line.startswith("#"):
            lines[i] = line.replace(ps["name"], pd["name"])
            break
    config.write_project_file(fd, "\n".join(lines))
    return {"path": fd.name, "size": fd.stat().st_size}


def project_delete_db(pid):
    try:        # a pool seat project leaves its seat first (no-op when the route already did it)
        pools.seat_project_deleting(pid)
    except Exception as e:      # noqa: BLE001
        print(f"pools: seat of {pid}: {e}", file=sys.stderr, flush=True)
    seat = bool((project_get(pid) or {}).get("pool_seat"))
    with db() as c:
        c.execute("DELETE FROM projects WHERE id=?", (pid,))
    vault.drop_project_token(pid)
    if seat:         # keys the user allowed it (Safety Override) do not pass to a later project of that name
        vault.seats_changed()
        vault.drop_assignments(pid)
    teams.on_project_deleted(pid)


class MoveRefused(Exception):
    """A project linked in its workspace's graph cannot change workspace (HTTP 409)."""


def project_move_blocker(pid, group_id):
    """Why `pid` cannot move to `group_id` (None: it can). A project with links in the graph of its
    workspace stays: moving it would silently drop the links (and the messages on them)."""
    p = project_get(pid)
    cur = (p or {}).get("group_id") or None
    if not p or cur == (group_id or None):
        return None
    why = pools.move_blocker(pid, group_id)       # pool seats and the workspaces of pools joined
    if why or not cur:
        return why
    with db() as c:
        n = c.execute("SELECT COUNT(*) FROM team_links WHERE group_id=? AND (a=? OR b=?)", (cur, pid, pid)).fetchone()[0]
    if not n:
        return None
    g = group_get(cur) or {}
    return (f"{p['name']} is linked in the graph of {g.get('name') or 'its workspace'}: "
            f"remove its links first ({n} link{'s' if n != 1 else ''})")


def project_set_group(pid, group_id):
    why = project_move_blocker(pid, group_id)
    if why:
        raise MoveRefused(why)
    with db() as c:
        c.execute("UPDATE projects SET group_id=? WHERE id=?", (group_id, pid))
    teams.on_project_group_change(pid, group_id)    # a team never spans two groups
    sync_group_rules(pid)


def project_update(pid, fields):
    """Update name/description/archived/starred (only the keys present)."""
    allowed = {"name", "description", "archived", "starred"}
    data = {k: v for k, v in fields.items() if k in allowed}
    if not data:
        return
    cols = ", ".join(f"{k}=?" for k in data)
    with db() as c:
        c.execute(f"UPDATE projects SET {cols} WHERE id=?", (*data.values(), pid))


# ---------- Groups (pure metadata grouping; never touches folders) ----------

def group_get(gid):
    with db() as c:
        row = c.execute("SELECT * FROM groups WHERE id=?", (gid,)).fetchone()
    return dict(row) if row else None


def group_list_db():
    with db() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM groups ORDER BY created_at ASC"
        )]


def group_insert(gid, name, icon, color, created_at):
    with db() as c:
        c.execute(
            "INSERT INTO groups (id,name,icon,color,created_at) VALUES (?,?,?,?,?)",
            (gid, name, icon, color, created_at),
        )


def group_update(gid, name, icon, color):
    with db() as c:
        c.execute(
            "UPDATE groups SET name=?, icon=?, color=? WHERE id=?",
            (name, icon, color, gid),
        )


def delete_project_fully(pid):
    """Delete a project: its chat, folder, database row and KB token. A pool seat leaves its pool
    first (the owner is told). (True, note about the pool or None) or (False, why not)."""
    seat_note = None
    if project_get(pid).get("pool_seat"):
        try:
            seat_note = pools.seat_project_deleting(pid)
        except Exception as e:      # noqa: BLE001 — deleting must still work
            seat_note = f"the seat was not left cleanly ({e})"
    stop_terminal(pid)
    kill_tmux(pid)
    if hosts.project_remote(pid)[0] and not hosts.sync_terminate(pid):
        # Never delete Ork's copy while the sync runs: it would empty the host's folder.
        return False, "cannot stop the sync with the remote host: project not deleted"
    pdir = project_dir(pid)
    remove_project_folder(pdir, seat=bool(project_get(pid).get("pool_seat")))
    project_delete_db(pid)
    kb.revoke(pid)      # its pages stay in the knowledgebase (and in its history)
    return True, seat_note


def group_delete_db(gid):
    # Ungroup members (project files untouched), then drop the group.
    with db() as c:
        members = [r[0] for r in c.execute("SELECT id FROM projects WHERE group_id=?", (gid,))]
        c.execute("UPDATE projects SET group_id=NULL WHERE group_id=?", (gid,))
        c.execute("DELETE FROM groups WHERE id=?", (gid,))
    teams.on_group_deleted(gid)
    pools.on_participant_group_deleted(gid)
    ctx = group_context_path(gid)
    if ctx.exists():  # keep the text around in case the delete was a mistake
        ctx.rename(ctx.with_name(f"deleted-{gid}-{int(time.time())}.md"))
    for pid in members:
        sync_group_rules(pid)


# ---------- Group context (shared CLAUDE context for every project in a group) ----------
#
# The text lives in uploads/.ork-groups/<gid>.md and is copied into each member
# project as .claude/rules/ork-group.md, which Claude Code loads automatically.
# (A copy, not a symlink or an @import: Claude Code ignores symlinked rules and
# asks for approval before loading imports from outside the project.)

def group_context_path(gid):
    return GROUPS_DIR / f"{gid}.md"


def group_context_get(gid):
    try:
        return group_context_path(gid).read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


def group_context_set(gid, text):
    GROUPS_DIR.mkdir(exist_ok=True)
    path = group_context_path(gid)
    if text.strip():
        path.write_text(text.rstrip() + "\n", encoding="utf-8")
    elif path.exists():
        path.unlink()
    with db() as c:
        members = [r[0] for r in c.execute("SELECT id FROM projects WHERE group_id=?", (gid,))]
    for pid in members:
        sync_group_rules(pid)


def sync_group_rules(pid):
    """Deliver the group context (and Ork's managed block, where the harness uses one)."""
    context.sync_project(pid)


def create_group(name, icon="", color=""):
    name = (name or "").strip()
    if not name:
        raise ValueError("Workspace name is required")
    if len(name) > 80:
        raise ValueError("Workspace name is too long")
    gid = "g" + secrets.token_hex(8)
    created_at = now_iso()
    group_insert(gid, name, icon or "", color or "", created_at)
    return {"id": gid, "name": name, "icon": icon or "", "color": color or "",
            "created_at": created_at}


def ensure_first_workspace():
    """A new installation starts with one empty workspace, "Main Workspace", so the home page is not
    blank. Only once: an installation that already has projects or workspaces gets none, and a user
    who deletes it does not see it come back."""
    if get_setting("first_workspace_done"):
        return
    with db() as c:
        empty = not c.execute("SELECT 1 FROM groups LIMIT 1").fetchone() \
            and not c.execute("SELECT 1 FROM projects LIMIT 1").fetchone()
    if empty:
        create_group("Main Workspace", "rocket")
    set_setting("first_workspace_done", "1")


def unique_slug(name: str) -> str:
    base = slugify(name)
    candidate = base
    i = 2
    while (candidate in RESERVED_SLUGS
           or project_get(candidate)
           or (UPLOAD_DIR / candidate).exists()
           or (config.SEATS_DIR / candidate).exists()):
        candidate = f"{base}-{i}"
        i += 1
    return candidate


def create_project(name, description, harness=harnesses.DEFAULT, harness_config=None,
                   host_id=None, remote_dir=None, remote_sync=True, pool_seat=False):
    if not harnesses.usable(harness):
        raise ValueError(f"Harness not available: {harness}")
    if host_id:
        h = hosts.get_host(host_id)
        if not h:
            raise ValueError("Unknown remote host")
        if hosts.blocked(h):
            raise ValueError(hosts.SELF_HOST_NOTE)
        remote_dir = str(remote_dir or "").rstrip("/")
        if not remote_dir.startswith("/") or "\n" in remote_dir or len(remote_dir) > 500:
            raise ValueError("Choose the folder on the remote host")
        if (harness_config or {}).get("endpoint"):
            raise ValueError("A custom API endpoint is available on the Ork server only (for now)")
    if harness_config is not None and not isinstance(harness_config, dict):
        raise ValueError("harness_config must be an object")
    if pool_seat and (host_id or (harness_config or {}).get("endpoint") or (harness_config or {}).get("login")):
        raise ValueError("a pool seat project runs on this server with the harness's own login")
    if pool_seat and not config.seats_mode():
        raise ValueError(config.seat_refusal())
    harness_config = harnesses.get(harness).check_config(harness_config)
    name = (name or "").strip()
    if not name:
        raise ValueError("Project name is missing")
    if len(name) > 200:
        raise ValueError("Project name is too long (max 200 characters)")
    if name.startswith("-") or not any(ch.isalnum() for ch in name):
        # "--help" from a command line once became a project: a name is never an option
        raise ValueError("Project name must contain a letter or a digit and cannot start with \"-\"")
    description = (description or "").strip()
    if len(description) > 2000:
        raise ValueError("Description is too long (max 2000 characters)")

    slug = unique_slug(name)
    created_at = now_iso()
    pdir = UPLOAD_DIR / slug
    if pool_seat:
        # outside uploads/ (no shared rules file above it, no harness access): SEATS_DIR is Ork's
        # (the seat user cannot rename the folders in it); the folder is Ork's with the seat
        # user's group (install.sh: setgid SEATS_DIR), so the seat writes inside and nothing else
        pdir = config.SEATS_DIR / slug
        config.SEATS_DIR.mkdir(mode=0o2750, exist_ok=True)
        os.mkdir(pdir, 0o2770)
        os.chmod(pdir, 0o2770)
    elif config.USER_MODE:
        # The harness user's, like the folders migrate-to-user.sh handed over: what the chat,
        # rsync and Mutagen write there is theirs, and Ork writes through the shared group.
        r = config.run_harness(["mkdir", "-m", "2775", "--", str(pdir)], timeout=15)
        if r.returncode != 0:
            raise ValueError(f"cannot create the project folder: {(r.stderr or '').strip()}")
    else:
        pdir.mkdir(parents=True)
    try:
        return _fill_project(slug, pdir, name, description, created_at, harness, harness_config,
                             host_id, remote_dir, remote_sync, pool_seat)
    except Exception:
        # A half-made project would block its name: remove what was created.
        project_delete_db(slug)
        remove_project_folder(pdir, seat=pool_seat)
        raise


def _fill_project(slug, pdir, name, description, created_at, harness, harness_config,
                  host_id, remote_dir, remote_sync, pool_seat=False):
    h = harnesses.get(harness)
    if host_id:
        # Remote project: the folder is filled from the host first, then Ork adds what is missing.
        project_insert(slug, name, description, created_at, harness, harness_config)
        with db() as c:
            c.execute("UPDATE projects SET host_id=?, remote_dir=?, remote_sync=? WHERE id=?",
                      (host_id, remote_dir, 0 if remote_sync is False else 1, slug))

        def finish(s):
            pf = pdir / h.project_file
            if not pf.exists():
                config.write_project_file(pf, make_project_file(harness, name, description, s, created_at))
            context.sync_project(s)
            init_project_git(pdir)
            _kb_token(s)
        _kb_token(slug)
        hosts.start_setup(slug, h, pdir, finish)
        return project_get(slug)
    config.write_project_file(pdir / h.project_file,
                              make_project_file(harness, name, description, slug, created_at))
    project_insert(slug, name, description, created_at, harness, harness_config)
    if pool_seat:     # before anything reads it: rules, tokens, vault
        with db() as c:
            c.execute("UPDATE projects SET pool_seat=1 WHERE id=?", (slug,))
    else:
        _assign_login_entry(slug, harness_config)
    h.on_create(harness_config)
    context.sync_project(slug)
    init_project_git(pdir)
    _kb_token(slug)
    return project_get(slug)


def _assign_login_entry(slug, cfg):
    """The vault entry chosen in the wizard for the harness login is assigned to the project
    (the chat reads it through the broker, which only serves assigned entries)."""
    login = str((cfg or {}).get("login") or "")
    if login and login != "none" and vault.NAME_RE.match(login):
        try:
            vault.assign(login, slug)
        except Exception as e:
            print(f"Warn: assigning {login} to {slug}: {e}", file=sys.stderr, flush=True)


def _kb_token(slug):
    """The project's tokens: knowledgebase (.ork/kb-token: reads everything, writes its section)
    and vault (.ork/vault-token: the entries assigned to the project, through Ork). A pool seat
    gets no knowledgebase token (kb.ensure_token removes one) and no vault token, unless the user
    turned on its Safety Override (set_vault_override)."""
    try:
        kb.ensure_token(slug)
    except Exception as e:
        print(f"Warn: knowledgebase token for {slug}: {e}", file=sys.stderr, flush=True)
    _vault_token(slug)


def _vault_token(slug):
    try:
        vault.ensure_project_token(slug, project_dir(slug))
    except Exception as e:
        print(f"Warn: vault token for {slug}: {e}", file=sys.stderr, flush=True)


def set_vault_override(slug, enabled):
    """The Safety Override of a pool seat's vault (docs/pools-security.md, V1). Only the logged-in
    user reaches this (PUT /api/projects/<slug>/vault-override, session cookie): never a project
    token, team.py, pool.py or another Ork. On: the seat gets a vault token that opens the entries
    the user assigns to it by name (never "*" entries); it still cannot create entries. Off: its
    assignments are removed and its token is deleted."""
    p = project_get(slug)
    if not p:
        raise LookupError("project not found")
    if not p.get("pool_seat"):
        raise ValueError("only pool seat projects have a vault safety override")
    enabled = bool(enabled)
    with db() as c:
        c.execute("UPDATE projects SET vault_override=? WHERE id=?", (int(enabled), slug))
    vault.seats_changed()
    if not enabled:
        vault.drop_assignments(slug)
    _vault_token(slug)
    try:        # the seat's rules say whether it has keys
        context.sync_project(slug)
    except Exception as e:      # noqa: BLE001
        print(f"Warn: rules of {slug}: {e}", file=sys.stderr, flush=True)
    return project_get(slug)


# ---------- Per-project git (own memory + undo history) ----------
#
# Every project is its own git repo. Besides giving an undo history, this keeps
# Claude Code's auto-memory per project: the memory is keyed on the git root, so without
# a repo every project would share the memory of the parent folder.
# Repos Ork creates carry .ork/managed-git and get a periodic autosave commit;
# repos the user made by hand are never committed to by Ork.

def seat_git_dir(slug):
    return config.SEAT_GIT_DIR / f"{slug}.git"


def _git(pdir, *args, check=True):
    # User mode: as the harness user. The repo (hooks, config, filters) is under the chats'
    # control, so git must never run there as Ork.
    # The folder is Ork's (created by it), the repo the harness user's: tell git that is fine.
    slug = Path(pdir).name
    if config.is_seat(slug):
        # A pool seat: Ork's own repo outside the seat folder (the seat controls nothing of its
        # config, hooks or filters), the seat folder only as work tree; no hooks, no fsmonitor.
        argv = ["git", "-c", "safe.directory=*", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
                "-c", "core.symlinks=true", "-c", "protocol.allow=never",
                f"--git-dir={seat_git_dir(slug)}", f"--work-tree={pdir}", *args]
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
        return subprocess.run(argv, check=check, capture_output=True, text=True, timeout=300, env=env,
                              cwd=str(config.SEAT_GIT_DIR))
    argv = ["git", "-c", f"safe.directory={pdir}", "-C", str(pdir), *args]
    if not is_root_project(Path(pdir).name):    # a root project's folder: no harness access
        argv = config.as_harness(argv)
    return subprocess.run(argv, check=check, capture_output=True, text=True, timeout=300)


def init_project_git(pdir):
    if config.is_seat(pdir.name):
        gd = seat_git_dir(pdir.name)
        if gd.exists():
            return False
        config.SEAT_GIT_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        _git(pdir, "init", "-q", "-b", "main")
        _git(pdir, "config", "user.name", "Ork autosave")
        _git(pdir, "config", "user.email", "autosave@ork.local")
        autosave_project(pdir, "Ork: initial seat state")
        return True
    if (pdir / ".git").exists():
        return False
    (pdir / ".ork").mkdir(exist_ok=True)
    gi = pdir / ".gitignore"
    if not gi.exists():
        config.write_project_file(gi, PROJECT_GITIGNORE)
    _git(pdir, "init", "-q", "-b", "main")
    _git(pdir, "config", "user.name", "Ork autosave")
    _git(pdir, "config", "user.email", "autosave@ork.local")
    config.write_project_file(pdir / ".ork" / "managed-git",
                              "Repo created by Ork: periodic autosave is on.\n")
    autosave_project(pdir, "Ork: initial project state")
    return True


def _exclude_big_files(pdir):
    """Keep files over GIT_MAX_FILE out of git via .git/info/exclude."""
    if config.is_seat(pdir.name):
        exc_dir = seat_git_dir(pdir.name) / "info"
        out = _git(pdir, "ls-files", "--others", "--exclude-standard", "-z", check=False).stdout
        big = ["/" + rel for rel in filter(None, out.split("\0"))
               if (lambda st: st is not None and st.st_size > GIT_MAX_FILE)(_lstat(pdir / rel))]
        if big:
            exc_dir.mkdir(parents=True, exist_ok=True)
            with open(exc_dir / "exclude", "a", encoding="utf-8") as f:
                f.write("\n".join(b.replace("\\", "\\\\").replace("*", "\\*").replace("?", "\\?")
                                  .replace("[", "\\[") for b in big) + "\n")
        return
    context.exclude_managed(pdir)
    out = _git(pdir, "ls-files", "--others", "--exclude-standard", "-z", check=False).stdout
    big = []
    for rel in filter(None, out.split("\0")):
        try:
            if (pdir / rel).stat().st_size > GIT_MAX_FILE:
                big.append("/" + rel.replace("\\", "\\\\").replace("*", "\\*")
                           .replace("?", "\\?").replace("[", "\\["))
        except OSError:
            pass
    if big:
        exc = pdir / ".git" / "info" / "exclude"
        config.write_project_file(exc, "\n".join(big) + "\n", append=True)


def _lstat(p):
    try:
        return os.lstat(p)
    except OSError:
        return None


def autosave_project(pdir, message=None):
    """Commit everything in an Ork-managed project repo. Returns True if committed."""
    if config.is_seat(pdir.name):
        if not seat_git_dir(pdir.name).is_dir() or (seat_git_dir(pdir.name) / "index.lock").exists():
            return False
    elif not (pdir / ".ork" / "managed-git").exists() or not (pdir / ".git").is_dir():
        return False
    elif (pdir / ".git" / "index.lock").exists():
        return False  # a git command (maybe Claude's) is running: next round
    _exclude_big_files(pdir)
    _git(pdir, "add", "-A", check=False)
    if not _git(pdir, "status", "--porcelain", check=False).stdout.strip():
        return False
    msg = message or f"Ork autosave {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC"
    return _git(pdir, "commit", "-q", "-m", msg, check=False).returncode == 0


def autosave_all():
    for p in project_list_db():
        pdir = project_dir(p["id"])
        if pdir.is_dir():
            try:
                autosave_project(pdir)
            except Exception as e:
                print(f"autosave {p['id']}: {e}", flush=True)


def project_dir(pid):
    """A project's folder: uploads/<slug>, or seats/<slug> for a pool seat (config.project_dir)."""
    return config.project_dir(pid)


def remove_project_folder(pdir, seat=False):
    """Delete a project folder. A seat folder holds files of the seat user that Ork may not be
    able to delete (a folder made private): the seat helper empties it as that user first."""
    pdir = Path(pdir)
    if seat and config.seats_mode() == "user" and pdir.is_dir():
        r = config.seat_helper("clear", pdir.name, timeout=120)
        if r.returncode != 0:
            print(f"seat helper clear {pdir.name}: {(r.stderr or r.stdout).strip()[:300]}", flush=True)
    if pdir.is_symlink():
        pdir.unlink()
    elif pdir.is_dir():
        shutil.rmtree(pdir, ignore_errors=seat)
    if seat:
        shutil.rmtree(seat_git_dir(pdir.name), ignore_errors=True)


def _iter_visible(pdir, is_root=True):
    """Entries shown in the UI: no hidden files, no instruction file of the project's harness."""
    hidden = project_harness(pdir.name).project_file if is_root else None
    for p in sorted(pdir.iterdir(), key=lambda x: x.name.lower()):
        if p.name.startswith("."):
            continue
        if p.name == hidden:
            continue
        yield p


def list_project_files(pid, rel=""):
    """List entries inside a project, optionally inside a subdirectory.

    Returns None if `rel` is set but does not resolve to a directory inside the project.
    """
    proot = project_dir(pid)
    if rel:
        target = resolve_upload_path(pid, rel)
        if not target or not target.is_dir():
            return None
    else:
        target = proot
    if not target.is_dir():
        return []
    is_root = target.resolve() == proot.resolve()
    items = []
    for p in _iter_visible(target, is_root=is_root):
        st = p.stat()
        if p.is_file():
            items.append({
                "name": p.name,
                "size": st.st_size,
                "size_human": human_size(st.st_size),
                "mtime": int(st.st_mtime),
                "ctime": int(getattr(st, "st_birthtime", st.st_ctime)),
                "is_dir": False,
            })
        elif p.is_dir():
            total = 0
            count = 0
            try:
                for f in p.rglob("*"):
                    if f.is_file():
                        total += f.stat().st_size
                        count += 1
            except OSError:
                pass
            items.append({
                "name": p.name,
                "size": total,
                "size_human": human_size(total),
                "mtime": int(st.st_mtime),
                "ctime": int(getattr(st, "st_birthtime", st.st_ctime)),
                "is_dir": True,
                "file_count": count,
            })
    return items


# ---------- Chat transcripts (read by the project's harness adapter, when it can) ----------

def list_transcripts(pid):
    if hosts.project_remote(pid)[0]:
        return []          # the harness keeps its history on the remote host
    return project_harness(pid).list_transcripts(project_dir(pid)) or []


def read_transcript(pid, sid):
    """Messages of one conversation, or None (not found / harness keeps no readable log)."""
    if hosts.project_remote(pid)[0]:
        return None
    return project_harness(pid).read_transcript(project_dir(pid), sid)


def project_stats(pid):
    pdir = project_dir(pid)
    if not pdir.is_dir():
        return {"file_count": 0, "total_size": 0, "total_size_human": "0 B", "mtime": None}
    total = 0
    count = 0
    latest = 0
    for p in _iter_visible(pdir, is_root=True):
        try:
            if p.is_file():
                st = p.stat()
                total += st.st_size
                count += 1
                latest = max(latest, st.st_mtime)
            elif p.is_dir() and p.name not in STATS_SKIP_DIRS:
                for root, dirs, files in os.walk(p):
                    # environments and caches are not project content
                    dirs[:] = [d for d in dirs
                               if d not in STATS_SKIP_DIRS and not d.startswith(".")]
                    for name in files:
                        try:
                            fst = os.stat(os.path.join(root, name))
                        except OSError:
                            continue
                        total += fst.st_size
                        count += 1
                        latest = max(latest, fst.st_mtime)
        except OSError:
            pass
    return {
        "file_count": count,
        "total_size": total,
        "total_size_human": human_size(total),
        "mtime": int(latest) if latest else None,
    }


def resolve_upload_path(pid, rel):
    base = project_dir(pid).resolve()
    try:
        target = (base / unquote(rel).lstrip("/")).resolve()
        target.relative_to(base)
    except (ValueError, OSError):
        return None
    if target != base:
        first = target.relative_to(base).parts[0]
        if first.startswith(".") or first == project_harness(pid).project_file:
            return None
    return target


def read_project_file(target):
    """Bytes of a file in a project. In user mode a file the chats made private (mode 600) is
    not readable by Ork: it is read as the harness user (whose file it is) instead."""
    try:
        return Path(target).read_bytes()
    except PermissionError:
        if not config.USER_MODE:
            raise
        r = subprocess.run(config.as_harness(["cat", "--", str(target)]), capture_output=True, timeout=120)
        if r.returncode != 0:
            raise PermissionError(f"{Path(target).name}: not readable ({r.stderr.decode(errors='replace').strip()})")
        return r.stdout


def log_upload(pid, dest, source="upload"):
    """Append to .ork/uploads.log, so a chat can tell "the last uploaded file"
    apart from the files Claude generated itself."""
    proot = project_dir(pid).resolve()
    try:
        rel = str(Path(dest).resolve().relative_to(proot))
        size = Path(dest).stat().st_size if Path(dest).is_file() else None
        config.write_project_file(proot / ".ork" / "uploads.log",
                                  json.dumps({"ts": now_iso(), "path": rel, "size": size,
                                              "source": source}, ensure_ascii=False) + "\n", append=True)
    except (OSError, ValueError) as e:
        print(f"uploads.log {pid}: {e}", flush=True)


# ---------- Auth ----------

def hash_password(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt,
                          n=2**14, r=8, p=1, dklen=32).hex()


def create_user(username: str, password: str):
    salt = secrets.token_bytes(16)
    ph = hash_password(password, salt)
    with db() as c:
        c.execute(
            "INSERT INTO users(username,salt,password_hash,created_at) VALUES(?,?,?,?)",
            (username, salt.hex(), ph, now_iso()),
        )


def verify_password(username: str, password: str) -> bool:
    with db() as c:
        r = c.execute(
            "SELECT salt, password_hash FROM users WHERE username=?", (username,)
        ).fetchone()
    if not r:
        return False
    salt = bytes.fromhex(r[0])
    expected = r[1]
    got = hash_password(password, salt)
    return hmac.compare_digest(expected, got)


def change_user_password(username: str, old: str, new: str) -> bool:
    if len(new) < 8:
        raise ValueError("New password is too short (min 8 characters)")
    if not verify_password(username, old):
        return False
    salt = secrets.token_bytes(16)
    ph = hash_password(new, salt)
    with db() as c:
        c.execute("UPDATE users SET salt=?, password_hash=? WHERE username=?",
                  (salt.hex(), ph, username))
    return True


def session_cookie(username: str) -> str:
    return (f"ork_sess={make_session_token(username)}; Path=/; Max-Age={SESSION_MAX_AGE}; "
            "HttpOnly; Secure; SameSite=Lax")


def rotate_sessions():
    """Invalidate every existing session cookie (all browsers must log in again)."""
    set_setting("session_key", secrets.token_hex(32))


def session_secret() -> bytes:
    return bytes.fromhex(get_setting("session_key"))


def make_session_token(username: str) -> str:
    ts = str(int(time.time()))
    msg = f"{username}|{ts}".encode("utf-8")
    sig = hmac.new(session_secret(), msg, hashlib.sha256).hexdigest()
    uname_b64 = base64.urlsafe_b64encode(username.encode("utf-8")).decode("ascii").rstrip("=")
    return f"{uname_b64}.{ts}.{sig}"


def parse_session_token(token: str):
    try:
        uname_b64, ts_str, sig = token.split(".")
        pad = "=" * (-len(uname_b64) % 4)
        username = base64.urlsafe_b64decode(uname_b64 + pad).decode("utf-8")
        ts = int(ts_str)
        if time.time() - ts > SESSION_MAX_AGE:
            return None
        msg = f"{username}|{ts}".encode("utf-8")
        expected = hmac.new(session_secret(), msg, hashlib.sha256).hexdigest()
        if hmac.compare_digest(expected, sig):
            return username
    except Exception:
        return None
    return None


def user_from_cookie_header(cookie_header: str):
    if not cookie_header:
        return None
    try:
        c = http.cookies.SimpleCookie()
        c.load(cookie_header)
        if "ork_sess" in c:
            return parse_session_token(c["ork_sess"].value)
    except Exception:
        return None
    return None


def bootstrap_auth():
    if not get_setting("session_key"):
        set_setting("session_key", secrets.token_hex(32))
    with db() as c:
        exists = c.execute("SELECT 1 FROM users LIMIT 1").fetchone()
    if not exists:
        password = secrets.token_urlsafe(18)
        create_user("admin", password)
        print("=" * 60, flush=True)
        print("SEED ADMIN CREATED (save this password, it is shown only once)", flush=True)
        print("  username: admin", flush=True)
        print(f"  password: {password}", flush=True)
        print(f"  Login: {config.get('public_url')}/#/login", flush=True)
        print("=" * 60, flush=True)


# ---------- Login rate limit ----------

_login_attempts = {}
_login_lock = threading.Lock()


def login_rate_ok(ip: str) -> bool:
    with _login_lock:
        now = time.time()
        attempts = [t for t in _login_attempts.get(ip, []) if now - t < LOGIN_WINDOW]
        _login_attempts[ip] = attempts
        return len(attempts) < LOGIN_MAX_ATTEMPTS


def record_login_fail(ip: str):
    with _login_lock:
        _login_attempts.setdefault(ip, []).append(time.time())


# ---------- Terminal manager ----------

_terminals = {}  # slug -> {port, proc, started_at}
_terminals_lock = threading.Lock()


def _find_free_port():
    for port in range(*TTYD_PORT_RANGE):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("no free port in range")


def _terminal_alive(slug):
    info = _terminals.get(slug)
    return bool(info and info["proc"].poll() is None)


# Projects with "run as root" (user mode): their chats live in a tmux server of root's, started
# by the root helper (install.sh puts it in /usr/local/sbin, owned by root), on a socket in
# /run that only root and Ork's group can open. Ork is on that server's access list.
ROOT_HELPER = config.ROOT_HELPER
ROOT_SOCK = Path(f"/run/{config.INSTANCE}-rootchat/tmux.sock")


# Pool seats: their chats live in a tmux server of their own (the seat user's in user mode, started
# through the root-owned seat helper; Ork's own in test mode), never on the harness user's.
SEAT_SOCK = config.SEAT_TMUX_DIR / "tmux.sock"


def is_root_project(slug):
    if not config.USER_MODE:
        return False
    p = project_get(slug)
    return bool(p and p.get("run_as_root"))


def chat_server(slug):
    """Which tmux server holds this project's chat: "seat", "root" or "harness"."""
    p = project_get(slug)
    if p and p.get("pool_seat"):
        return "seat"
    if config.USER_MODE and p and p.get("run_as_root"):
        return "root"
    return "harness"


def _sock_args(server):
    if server == "root":
        return ["-S", str(ROOT_SOCK)]
    if server == "seat":
        return ["-S", str(SEAT_SOCK)]
    return list(TMUX_ARGS)


def _servers():
    """The tmux servers that may hold chats on this installation."""
    out = ["harness"]
    if config.USER_MODE:
        out.append("root")
    if SEAT_SOCK.exists():
        out.append("seat")
    return out


def tmux(*args, check=False, timeout=10, root=False, server=None):
    sock = _sock_args(server or ("root" if root else "harness"))
    return subprocess.run([TMUX_BIN, *sock, *args], capture_output=True,
                          text=True, check=check, timeout=timeout)


def stmux(slug, *args, **kw):
    """tmux on the server that holds this project's chat."""
    return tmux(*args, server=chat_server(slug), **kw)


def root_helper(*args):
    r = subprocess.run(["sudo", "-n", ROOT_HELPER, config.INSTANCE, *args], capture_output=True,
                       text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"root helper: {(r.stderr or r.stdout).strip() or r.returncode} "
                           f"(is it installed? run install.sh as root)")
    return r.stdout


_switching = set()     # projects whose chat is moving between the harness user and root


def set_run_as_root(slug, enabled, username):
    """Switch a project's chat between the harness user and root. While it switches no chat
    starts (a browser reconnecting at once would get a bridge to the old side); the chat is
    closed on both tmux servers, its conversations are carried to the other user's HOME (for
    harnesses that keep one folder per project), the folder is handed over (root: root and
    Ork's group, no harness access; back: the harness user), then the flag changes. The chat
    resumes on the other side. The caller has checked password and 2FA."""
    p = project_get(slug)
    if not p:
        raise ValueError("no such project")
    if not config.USER_MODE:
        raise ValueError("this installation runs every chat as root already (--run-as-root)"
                         if config.IS_ROOT else "this installation has no root: chats cannot run as root")
    if enabled and not config.features()["root-chats"]:
        raise ValueError("this installation cannot run chats as root (no root helper: run install.sh)")
    if enabled and p.get("pool_seat"):
        raise ValueError("a pool seat project works for another Ork: it never runs as root")
    if bool(p.get("run_as_root")) == bool(enabled):
        return p
    if enabled and p.get("host_id"):
        raise ValueError("a remote project's chat runs on its host: \"run as root\" applies to "
                         "projects on this server")
    with _terminals_lock:
        if slug in _switching:
            raise ValueError("this project's chat is already switching")
        _switching.add(slug)
    try:
        close_chat_everywhere(slug)
        h = project_harness(slug)
        pdir = str(project_dir(slug).resolve())
        carried = 0
        if enabled:
            carried = _carry(h, "carry_out", pdir)      # harness user's sessions → .ork/carry
            root_helper("own", slug, "root", h.id)      # folder → root, .ork/carry → /root
        else:
            root_helper("own", slug, "harness", h.id)   # /root → .ork/carry, folder → harness
        with db() as c:
            c.execute("UPDATE projects SET run_as_root=? WHERE id=?", (1 if enabled else 0, slug))
            c.execute("INSERT INTO admin_log VALUES (?,?,?,?)",
                      (now_iso(), username, slug, "run as root: on" if enabled else "run as root: off"))
        if not enabled:
            carried = _carry(h, "carry_in", pdir)       # .ork/carry → harness user's HOME
        close_chat_everywhere(slug)      # anything that slipped in while switching
    finally:
        with _terminals_lock:
            _switching.discard(slug)
    print(f"project {slug}: run as root {'ON' if enabled else 'off'} (by {username}; "
          f"{carried} session files carried)", flush=True)
    return project_get(slug)


def _carry(h, method, pdir):
    try:
        return getattr(h, method)(pdir) or 0
    except Exception as e:     # the switch goes on: the chat just starts fresh on the other side
        print(f"carry ({method}, {h.id}) failed: {e}", flush=True)
        return 0


def close_chat_everywhere(slug):
    """Close the project's chat on Ork's (harness) tmux server and on root's, and its bridge."""
    stop_terminal(slug)
    for srv in ("harness", "root", "seat"):
        if (srv == "root" and not ROOT_SOCK.exists()) or (srv == "seat" and not SEAT_SOCK.exists()):
            continue
        try:
            tmux("kill-session", "-t", f"={session_name(slug)}", server=srv, timeout=5)
        except Exception:
            pass


def _check_not_switching(slug):
    if slug in _switching:
        raise RuntimeError("this project's chat is switching user: retry in a few seconds")


def ensure_root_tmux_server():
    err = tmux("list-sessions", root=True).stderr
    if "no server running" in err or "error connecting" in err or "access not allowed" in err \
            or "No such file" in err:
        root_helper("start")


def session_name(slug):
    return f"ork-{slug}"


def ensure_seat_tmux_server():
    """The pool seats' tmux server: as the seat user (user mode: the root-owned helper starts it, in
    a scope of Ork's user manager with the chats' memory limits and a task limit), or as Ork's own
    user on its own socket (ORK_POOLS_TEST_SEATS=1). Refused when seats cannot run here."""
    mode = config.seats_mode()
    if not mode:
        raise RuntimeError(config.seat_refusal())
    if len(str(SEAT_SOCK).encode()) > 100:
        raise RuntimeError(f"the seat tmux socket path is too long for a unix socket: {SEAT_SOCK}")
    err = tmux("list-sessions", server="seat").stderr
    if "no server running" not in err and "error connecting" not in err and "access not allowed" not in err \
            and "No such file" not in err:
        return
    eff = config.effective()
    limits = ["-p", f"MemoryHigh={os.environ.get('ORK_CHAT_MEMORY_HIGH') or eff['chat_memory_high']}",
              "-p", f"MemoryMax={os.environ.get('ORK_CHAT_MEMORY_MAX') or eff['chat_memory_max']}",
              "-p", "TasksMax=1024", "-p", "CPUWeight=50"]
    unit = f"--unit={config.unit('seat-tmux')}-{int(time.time())}"
    if mode == "user":
        what = "access" if "access not allowed" in err else "start"
        if what == "access":
            r = config.seat_helper("access", timeout=20)
        else:
            r = subprocess.run([*config.systemd_run_cmd("service"), "--scope", "--quiet", "--collect", unit, *limits,
                                "sudo", "-n", "-u", config.SEAT_USER, "--", config.SEAT_HELPER, config.INSTANCE,
                                "start"], capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            print(f"seat tmux server ({what}) failed: {(r.stderr or r.stdout).strip()[:300]}", flush=True)
        return
    config.SEAT_TMUX_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = {k: v for k, v in os.environ.items() if k not in NO_CHAT_ENV}
    cmd = [TMUX_BIN, "-S", str(SEAT_SOCK), "-f", TMUX_CONF, "start-server"]
    try:
        subprocess.run(["systemd-run", "--scope", "--quiet", "--collect", unit, *limits, *cmd],
                       capture_output=True, timeout=15, check=True, env=env)
    except (OSError, subprocess.SubprocessError):
        subprocess.run(cmd, capture_output=True, timeout=15, env=env)
    for k in NO_CHAT_ENV:
        tmux("set-environment", "-g", "-u", k, server="seat")


def ensure_tmux_server():
    """Start Ork's tmux server, if needed, in its own transient systemd scope.

    Processes Ork spawns directly live in ork.service's cgroup and die with it
    on every restart. A server started through `systemd-run --scope` lives in a
    separate scope, so the chats survive restarts of the web UI.
    """
    err = tmux("list-sessions").stderr
    if "no server running" not in err and "error connecting" not in err and "access not allowed" not in err:
        _clean_tmux_env()
        return
    if config.USER_MODE:
        _start_harness_tmux(err)
        return
    cmd = [TMUX_BIN, "-L", TMUX_SOCKET, "-f", TMUX_CONF, "start-server"]
    # Settings of this Ork process (a test instance's ORK_PORT, ORK_NO_WEB_UI…) must not leak
    # into the shared tmux server and from there into every chat.
    env = {k: v for k, v in os.environ.items() if k not in NO_CHAT_ENV}
    try:
        subprocess.run(["systemd-run", "--scope", "--quiet", "--collect",
                        f"--unit={config.unit('tmux')}-{int(time.time())}", *cmd],
                       capture_output=True, timeout=15, check=True, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"tmux server via systemd-run failed ({e}); starting it directly", flush=True)
        subprocess.run(cmd, capture_output=True, timeout=15, env=env)
    _clean_tmux_env()


# Variables of the Ork process that are never passed into tmux and the chats.
NO_CHAT_ENV = ("ORK_PORT", "ORK_NO_SCHEDULER", "ORK_NO_WEB_UI")


def _start_harness_tmux(err):
    """User mode: the harness user starts the tmux server in a scope of its own user manager,
    adds Ork to the server's access list and opens the socket to their shared group."""
    sock = str(TMUX_SOCK)
    if "no server running" in err or "No such file" in err or "Connection refused" in err:
        script = (f'{TMUX_BIN} -S "$1" -f "$2" start-server \\; server-access -a "$3" && chmod 660 "$1"')
        cmd = [*config.systemd_run_cmd("harness"), "--scope", "--quiet", "--collect",
               f"--unit={config.unit('tmux')}-{int(time.time())}", "/bin/sh", "-c", script,
               "sh", sock, TMUX_CONF, config.SERVICE_USER]
    else:   # a server runs but Ork is not let in (restarted by hand): open it again
        cmd = config.as_harness(["/bin/sh", "-c", f'{TMUX_BIN} -S "$1" server-access -a "$2"; chmod 660 "$1"',
                                 "sh", sock, config.SERVICE_USER])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        print(f"tmux server as {config.HARNESS_USER} failed: {(r.stderr or r.stdout).strip()}", flush=True)


def write_launch_file(slug):
    """run/chats/<slug>.env: the configuration and launch commands ork-chat.sh needs, written
    by Ork (which can read the database) for a chat side that cannot (user mode). A pool seat's
    goes to run/seat/ (readable by the seat user, not by the harness user)."""
    import harness as harness_cli
    pdir = str(project_dir(slug).resolve())
    if chat_server(slug) == "seat":
        return _write_seat_launch(slug, pdir)
    proj = project_get(slug) or {}
    try:
        cfg = json.loads(proj.get("harness_config") or "{}") if isinstance(proj.get("harness_config"), str) \
            else (proj.get("harness_config") or {})
    except ValueError:
        cfg = {}
    text = config.shell_lines() + harness_cli.shell_lines(slug, pdir, project_harness(slug), cfg)
    LAUNCH_DIR.mkdir(parents=True, exist_ok=True)
    f = LAUNCH_DIR / f"{slug}.env"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o640)
    os.replace(tmp, f)
    return str(f)


def _write_seat_launch(slug, pdir):
    import harness as harness_cli
    proj = project_get(slug) or {}
    try:
        cfg = json.loads(proj.get("harness_config") or "{}") if isinstance(proj.get("harness_config"), str) \
            else (proj.get("harness_config") or {})
    except ValueError:
        cfg = {}
    h = project_harness(slug)
    d = config.SEAT_RUN_DIR
    d.mkdir(parents=True, exist_ok=True, mode=0o2750)
    settings_path = None
    locked = h.seat_settings(pdir) if hasattr(h, "seat_settings") else None
    if locked is not None:      # the harness's settings for seats, locked down (not writable by the seat)
        settings_path = d / f"{h.id}-settings.json"
        tmp = settings_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(locked, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o640)
        os.replace(tmp, settings_path)
    text = config.shell_lines(seat=True) + harness_cli.shell_lines(
        slug, pdir, h, cfg, seat={"mode": config.seats_mode(), "settings": str(settings_path or "")})
    f = d / f"{slug}.env"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, 0o640)
    os.replace(tmp, f)
    return str(f)


def _clean_tmux_env():
    for k in NO_CHAT_ENV:
        tmux("set-environment", "-g", "-u", k)


def session_exists(slug):
    return stmux(slug, "has-session", "-t", f"={session_name(slug)}").returncode == 0


def _chat_command(slug):
    pdir = str(project_dir(slug).resolve())
    if is_root_project(slug):
        # root's own HOME and harness installs, never the harness user's (a planted binary
        # there would run as root); the launcher computes the commands itself, as root
        return ["/usr/bin/env", "-i", "HOME=/root", "USER=root", "LOGNAME=root",
                "PATH=/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                f"LANG={os.environ.get('LANG') or 'C.UTF-8'}", "TERM=xterm-256color",
                "ORK_RUN_MODE=root", f"ORK_INSTANCE={config.INSTANCE}", f"ORK_HOME={config.ORK_HOME}",
                f"ORK_PORT={config.PORT}", f"ORK_KB_PORT={config.KB_PORT}", "ORK_ROOT_CHAT=1",
                CHAT_LAUNCHER, slug, pdir]
    return [CHAT_LAUNCHER, slug, pdir, write_launch_file(slug)]


def provisioning(slug):
    """The setup state of a remote project while it is being set up (folder, harness
    install, first copy), else None: its chat cannot start before the setup ends."""
    p = project_get(slug)
    if p and p.get("pool_seat"):      # a seat waiting for the pool owner's approval
        st = pools.seat_setup(slug)
        return st if st and st.get("state") == "running" else None
    if not p or not p.get("host_id"):
        return None
    st = hosts.setup_state(slug)
    return st if st.get("state") == "running" else None


def ensure_chat_server(slug):
    srv = chat_server(slug)
    if srv == "seat":
        ensure_seat_tmux_server()
    elif srv == "root":
        ensure_root_tmux_server()
    else:
        ensure_tmux_server()


def ensure_session(slug):
    """Create the project's chat session (detached) if it is not running."""
    _check_not_switching(slug)
    if provisioning(slug):
        raise ValueError("the project is still being set up on its host: try again when it is ready")
    _vault_token(slug)
    ensure_chat_server(slug)
    if session_exists(slug):
        return False
    try:      # fresh project rules (vault list, knowledgebase pages) for the new chat
        context.sync_project(slug)
    except Exception as e:      # noqa: BLE001
        print(f"Warn: rules of {slug}: {e}", file=sys.stderr, flush=True)
    pdir = str(project_dir(slug).resolve())
    stmux(slug, "new-session", "-d", "-s", session_name(slug), "-x", "200", "-y", "50",
          "-c", pdir, *_chat_command(slug), check=True)
    return True


def ttyd_auth_on(slug=None):
    """Does a chat's ttyd bridge require Ork's per-terminal credential? ORK_TTYD_AUTH: "all"
    (default) or "none". Without it any local process could type into any chat through ttyd."""
    v = (os.environ.get("ORK_TTYD_AUTH") or "all").strip().lower()
    return v not in ("none", "0", "off", "false", "no")


def _ttyd_sock_dir():
    """A folder only Ork's user can enter, with a short path (unix sockets: 108 bytes), or None."""
    cands = []
    if os.environ.get("XDG_RUNTIME_DIR"):
        cands.append(Path(os.environ["XDG_RUNTIME_DIR"]) / f"{config.INSTANCE}-ttyd")
    if os.geteuid() == 0:
        cands.append(Path(f"/run/{config.INSTANCE}-ttyd"))
    for d in cands:
        try:
            d.mkdir(mode=0o700, exist_ok=True)
            st = os.lstat(d)
            if stat.S_ISDIR(st.st_mode) and st.st_uid == os.geteuid() and not st.st_mode & 0o077:
                return d
        except OSError:
            continue
    return None


def terminal_target(slug):
    """(port, unix socket path or None, Authorization header value or None) of a running bridge."""
    info = _terminals.get(slug) or {}
    return info.get("port"), info.get("sock"), info.get("auth")


def start_terminal(slug: str) -> int:
    with _terminals_lock:
        _check_not_switching(slug)
        if provisioning(slug):
            raise ValueError("the project is still being set up on its host")
        srv = chat_server(slug)
        if _terminal_alive(slug):
            if _terminals[slug].get("server") == srv:
                return _terminals[slug]["port"]
            _kill_bridge(_terminals[slug])      # a bridge to the other side (before a switch)
        _terminals.pop(slug, None)
        if not project_get(slug):
            raise ValueError("no such project")
        ensure_chat_server(slug)
        pdir = str(project_dir(slug).resolve())
        base_path = f"/terminal/{slug}"
        # ttyd asks for a random credential that only Ork's proxy knows and adds (Authorization:
        # Basic) when it forwards, and listens on a unix socket in a folder only Ork's user can
        # enter when there is one (the credential is visible in the process list)
        auth = sock = None
        port = 0
        listen = []
        if ttyd_auth_on(slug):
            cred = "ork:" + secrets.token_urlsafe(18)
            auth = "Basic " + base64.b64encode(cred.encode()).decode()
            sd = _ttyd_sock_dir()
            if sd:
                sock = str(sd / f"t-{hashlib.sha256(slug.encode()).hexdigest()[:12]}.sock")
                try:
                    os.unlink(sock)
                except FileNotFoundError:
                    pass
                listen = ["-p", "0", "-i", sock]
            listen += ["-c", cred]
        if not sock:
            port = _find_free_port()
            listen = ["-p", str(port), "-i", "127.0.0.1"] + listen
        cmd = [
            TTYD_BIN,
            *listen,
            "-W",
            "-b", base_path,
            "-t", "fontSize=13",
            "-t", f"titleFixed={project_harness(slug).label} — {slug}",
            "-t", "enableZmodem=false",
            "-t", "disableLeaveAlert=true",
            "-t", "disableReconnect=true",     # Ork's page script handles it (assets/term-reconnect.js)
            "-t", "macOptionClickForcesSelection=true",   # Option+drag selects text on macOS
            TMUX_BIN, *_sock_args(srv), "-f", TMUX_CONF,
            "new-session", "-A", "-s", session_name(slug), "-c", pdir,
            *_chat_command(slug),
        ]
        env = os.environ.copy()
        env.setdefault("TERM", "xterm-256color")
        proc = subprocess.Popen(
            cmd, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(0.35)
        if proc.poll() is not None:
            raise RuntimeError(f"ttyd exited immediately (rc={proc.returncode})")
        if sock:
            for _ in range(20):
                if os.path.exists(sock):
                    break
                time.sleep(0.1)
        _terminals[slug] = {
            "port": port, "proc": proc, "started_at": time.time(), "root": srv == "root", "server": srv,
            "sock": sock, "auth": auth,
        }
        return port


class _UnixHTTPConnection(__import__("http.client").client.HTTPConnection):
    """http.client over a unix socket (a ttyd bridge listening on one)."""

    def __init__(self, path, timeout=10):
        super().__init__("localhost", timeout=timeout)
        self._unix_path = path

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._unix_path)
        self.sock = s


def _kill_bridge(info):
    try:
        info["proc"].terminate()
        info["proc"].wait(timeout=3)
    except Exception:
        try:
            info["proc"].kill()
        except Exception:
            pass


def stop_terminal(slug: str):
    with _terminals_lock:
        info = _terminals.pop(slug, None)
    if info:
        _kill_bridge(info)


def kill_tmux(slug: str):
    try:
        stmux(slug, "kill-session", "-t", f"={session_name(slug)}", timeout=5)
    except Exception:
        pass


def shutdown_all_terminals():
    # Only the ttyd bridges: the tmux sessions (the chats) outlive Ork restarts.
    with _terminals_lock:
        slugs = list(_terminals.keys())
    for s in slugs:
        stop_terminal(s)


def new_chat(slug):
    """Close the running chat and start a fresh conversation (no --continue)."""
    config.write_project_file(project_dir(slug) / ".ork" / "next-chat-new", "")
    kill_tmux(slug)
    ensure_session(slug)


def _pane_text(slug):
    return stmux(slug, "capture-pane", "-p", "-t", f"={session_name(slug)}:").stdout


def project_vault(slug):
    """Vault entries a project may use: assigned to it, or to every project."""
    return [s for s in vault.list_secrets() if vault.assigned(s.get("projects") or "", slug)]


def _prompt_state(h, pane, tail=6):
    """"ready", "trust" or "" from the bottom of the chat screen only: the
    conversation above can quote the trust dialog or show old prompts. The
    harness footer ("? for shortcuts"…) wins over the trust text, which in turn
    wins over a bare line-start marker ("\n❯", also the dialog's selection arrow)."""
    lines = [l for l in pane.splitlines() if l.strip()][-tail:]
    bottom = "\n" + "\n".join(lines)
    footer = [m for m in h.prompt_ready if not m.startswith("\n")]
    if any(m in bottom for m in footer):
        return "ready"
    if h.trust_marker and h.trust_marker in bottom:
        return "trust"
    if any(m in bottom for m in h.prompt_ready if m.startswith("\n")):
        return "ready"
    return ""


def ask_in_chat(slug, text, wait=20):
    """Type `text` into the chat prompt (without sending it). Returns a status."""
    h = project_harness(slug)
    if not h.prompt_ready:
        return "unsupported"
    ensure_session(slug)
    deadline = time.time() + wait
    while True:
        state = _prompt_state(h, _pane_text(slug))
        if state == "trust":
            return "needs_trust"
        if state == "ready":
            break
        if time.time() > deadline:
            return "not_ready"
        time.sleep(0.5)
    stmux(slug, "send-keys", "-t", f"={session_name(slug)}:", "-l", text, check=True)
    return "ok"


def chat_state(slug, pane):
    """(state, detail) of a chat, read from its screen by the harness adapter:
    working / waiting / trust / ready / starting — or ("", "") when the harness
    cannot tell (the chat then shows as running, with no badge)."""
    return project_harness(slug).state(pane) or ("", "")


def chat_activity(only=None):
    """slug -> {idle, state, detail} for every running chat (or only the slugs in `only`: reading
    each chat's screen costs a tmux call, and the Graph Editor polls one group)."""
    lines = []
    for srv in _servers():
        r = tmux("list-sessions", "-F", "#{session_name}\t#{window_activity}", server=srv)
        lines += r.stdout.splitlines() if r.returncode == 0 else []
    now = time.time()
    out = {}
    for line in lines:
        name, _, act = line.partition("\t")
        if name.startswith("ork-") and act.isdigit():
            slug = name[4:]
            if only is not None and slug not in only:
                continue
            state, detail = chat_state(slug, _pane_text(slug))
            out[slug] = {"idle": int(now - int(act)), "state": state, "detail": detail}
    return out


def chat_sessions():
    """Running chats: slug, idle seconds, attached clients, scope memory."""
    lines = []
    for srv in _servers():
        r = tmux("list-sessions", "-F",
                 "#{session_name}\t#{session_attached}\t#{window_activity}\t#{session_created}", server=srv)
        lines += r.stdout.splitlines() if r.returncode == 0 else []
    if not lines:
        return []
    mem = _chat_memory() if config.USER_MODE else {}
    for line in [] if config.USER_MODE else subprocess.run(
            ["systemctl", "list-units", "--type=scope", "--no-legend", "--plain",
             f"{config.unit('chat')}-*"], capture_output=True, text=True).stdout.splitlines():
        unit = line.split()[0] if line.split() else ""
        m = re.match(rf"^{re.escape(config.unit('chat'))}-(.+)-\d+\.scope$", unit)
        if m:
            cur = subprocess.run(["systemctl", "show", unit, "-p", "MemoryCurrent", "--value"],
                                 capture_output=True, text=True).stdout.strip()
            if cur.isdigit():
                mem[m.group(1)] = mem.get(m.group(1), 0) + int(cur)
    now = time.time()
    out = []
    for line in lines:
        name, attached, activity, created = (line.split("\t") + ["", "", "", ""])[:4]
        if not name.startswith("ork-"):
            continue
        slug = name[4:]
        act = int(activity or created or now)
        out.append({"slug": slug, "attached": int(attached or 0),
                    "idle": int(now - act), "created": int(created or 0),
                    "memory": mem.get(slug)})
    return out


def _chat_memory():
    """slug -> bytes, from the chat scopes' cgroup files in the harness user's manager
    (world-readable: no sudo needed)."""
    import glob
    uid = config.HARNESS_UID
    base = f"/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service"
    rx = re.compile(rf"^{re.escape(config.unit('chat'))}-(.+)-\d+\.scope$")
    mem = {}
    # root chats: scopes of the system manager
    for d in glob.glob(f"{base}/*.scope") + glob.glob(f"{base}/*/*.scope") + \
            glob.glob("/sys/fs/cgroup/system.slice/*.scope") + glob.glob("/sys/fs/cgroup/*.scope"):
        m = rx.match(os.path.basename(d))
        if m:
            try:
                cur = int(Path(d, "memory.current").read_text())
            except (OSError, ValueError):
                continue
            mem[m.group(1)] = mem.get(m.group(1), 0) + cur
    return mem


def reap_idle_chats():
    for c in chat_sessions():
        if c["attached"] == 0 and c["idle"] > CHAT_IDLE_REAP:
            print(f"closing idle chat {c['slug']} (idle {c['idle'] // 3600} h)", flush=True)
            kill_tmux(c["slug"])
            stop_terminal(c["slug"])


def scheduler_loop():
    """Background housekeeping: idle chats, git autosave, scheduled backups."""
    last_autosave = last_rules = time.time()
    while True:
        time.sleep(60)
        if time.time() - last_rules >= RULES_EVERY:
            last_rules = time.time()
            try:
                context.sync_all_projects()
            except Exception as e:
                print(f"scheduler rules: {e}", flush=True)
        for name, fn in (("reaper", reap_idle_chats), ("backup", backup.run_if_due),
                         ("updates", updates.check_if_due)):
            try:
                fn()
            except Exception as e:
                print(f"scheduler {name}: {e}", flush=True)
        if time.time() - last_autosave >= AUTOSAVE_EVERY:
            last_autosave = time.time()
            try:
                autosave_all()
            except Exception as e:
                print(f"scheduler autosave: {e}", flush=True)


# ---------- HTTP handler ----------

class Handler(BaseHTTPRequestHandler):
    server_version = "OrkUpload/3.0"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # ---- response helpers ----
    def _send_json(self, status, payload, extra_headers=()):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in extra_headers:
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _send_bytes(self, status, body, content_type, extra_headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in extra_headers:
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _send_dir_zip(self, folder):
        """Stream `folder` as a zip download (dot-entries skipped, as in the UI)."""
        with tempfile.TemporaryFile() as tmp:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
                for root, dirs, files in os.walk(folder):
                    dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                    for name in sorted(files):
                        if name.startswith("."):
                            continue
                        fp = Path(root) / name
                        try:
                            zf.write(fp, Path(folder.name) / fp.relative_to(folder))
                        except OSError:
                            pass
            size = tmp.tell()
            tmp.seek(0)
            fname = folder.name + ".zip"
            ascii_name = fname.encode("ascii", "replace").decode().replace('"', "_")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(size))
            self.send_header("Content-Disposition",
                             f'attachment; filename="{ascii_name}"; '
                             f"filename*=UTF-8''{quote(fname)}")
            self.send_header("Connection", "close")
            self.end_headers()
            shutil.copyfileobj(tmp, self.wfile, 1024 * 1024)
        self.close_connection = True

    def _send_redirect(self, location):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _read_json_body(self, limit=256 * 1024):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if not length:
            return {}
        if length > limit:
            return None
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return None

    # ---- auth ----
    def _current_user(self):
        return user_from_cookie_header(self.headers.get("Cookie", ""))

    def _vault_broker(self):
        """Vault entries for a project's chat or app, authenticated by the project token.

        Only on loopback and never through the reverse proxy: the token never leaves the host.
        Ork answers only for entries assigned to the project (vault.project_reveal)."""
        if self.client_address[0] not in ("127.0.0.1", "::1") or any(
                self.headers.get(h) for h in ("X-Forwarded-For", "X-Real-IP", "X-Forwarded-Host")):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        auth = self.headers.get("Authorization", "")
        slug = vault.project_for_token(auth[7:].strip() if auth.startswith("Bearer ") else "")
        if not slug or not project_get(slug):
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unknown project token"})
            return
        body = self._read_json_body() or {}
        op = body.get("op")
        names = body.get("names") or []
        if op in ("set", "delete"):      # a project's own entries
            try:
                if op == "set":
                    res = vault.project_set(slug, str(body.get("name") or ""), body.get("value"),
                                            str(body.get("label") or ""), str(body.get("provider") or ""),
                                            str(body.get("notes") or ""))
                else:
                    vault.project_delete(slug, str(body.get("name") or ""))
                    res = "deleted"
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            except KeyError as e:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(e).strip("'\"")})
                return
            except PermissionError as e:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, {"project": slug, "result": res})
            return
        if op == "list":
            self._send_json(HTTPStatus.OK, {"project": slug, "entries": vault.project_entries(slug)},
                            extra_headers=[("Cache-Control", "no-store")])
            return
        if op not in ("get", "env", "exec") or not names or not isinstance(names, list) \
                or not all(isinstance(n, str) and vault.NAME_RE.match(n) for n in names) or len(names) > 50:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "op get/env/exec/list with names"})
            return
        try:
            values = vault.project_reveal(slug, names, op)
        except KeyError as e:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(e).strip("'\"")})
            return
        except PermissionError as e:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": str(e)})
            return
        self._send_json(HTTPStatus.OK, {"project": slug, "values": values},
                        extra_headers=[("Cache-Control", "no-store")])

    def _loopback_only(self):
        """Requests from a project's chat or app: on loopback, never through the reverse proxy."""
        return self.client_address[0] in ("127.0.0.1", "::1") and not any(
            self.headers.get(h) for h in ("X-Forwarded-For", "X-Real-IP", "X-Forwarded-Host"))

    def _team_agent(self):
        """team.py from a project's chat: authenticated by the project token, loopback only
        (same rules as the vault broker)."""
        if not self._loopback_only():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        auth = self.headers.get("Authorization", "")
        slug = vault.project_for_token(auth[7:].strip() if auth.startswith("Bearer ") else "")
        if not slug or not project_get(slug):
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unknown project token"})
            return
        body = self._read_json_body(ATTACH_BODY_MAX)
        if not isinstance(body, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON (or attachments too large)"})
            return
        # H5 (as /pool-llm): team.py ask relays another Ork's model; in user mode a root process or
        # the seat user never reads it, whatever project token it holds (docs/pools-security.md)
        if body.get("op") == "ask" and config.USER_MODE:
            uid = self._peer_uid()
            if uid is not None and (uid == 0 or (config.SEAT_UID is not None and uid == config.SEAT_UID)):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": "pool compute is not available to chats that "
                                                                "run as root or to pool seats"})
                return
        try:
            res = teams.agent_op(slug, body)
        except pools.ComputeError as e:
            self._send_json(e.status, {"error": e.msg}, extra_headers=[("Cache-Control", "no-store")])
            return
        except teams.NotFound as e:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(e)})
            return
        except PermissionError as e:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": str(e)})
            return
        except ValueError as e:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return
        self._send_json(HTTPStatus.OK, res, extra_headers=[("Cache-Control", "no-store")])

    TEAM_RE = re.compile(r"^/api/groups/([a-z0-9_-]+)/team(?:/(.*))?$")

    def _team_api(self, method, path, query=""):
        """The Graph Editor's API (docs/graph-editor.md). True when the path was handled."""
        m = self.TEAM_RE.match(path)
        if not m:
            return False
        gid, rest = m.group(1), (m.group(2) or "").strip("/")
        if not group_get(gid):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "workspace not found"})
            return True
        parts = rest.split("/") if rest else []
        if method != "GET" and pools.join_of_group(gid):     # mirrors a pool joined: read-only
            try:
                pools.readonly_group(gid)
            except pools.Conflict as e:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(e), "participant": True})
                return True
        body = self._read_json_body(ATTACH_BODY_MAX if parts == ["messages"] else 256 * 1024) \
            if method in ("POST", "PUT") else None
        if method in ("POST", "PUT") and body is None:
            body = {}
        if body is not None and not isinstance(body, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
            return True
        try:
            res = self._team_route(method, gid, parts, body, parse_qs(query or ""))
        except teams.NotFound as e:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(e)})
            return True
        except (ValueError, PermissionError) as e:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return True
        if res is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        else:
            self._send_json(HTTPStatus.OK, res, extra_headers=[("Cache-Control", "no-store")])
        return True

    def _team_route(self, method, gid, parts, body, qs):
        n = len(parts)
        head = parts[0] if parts else ""
        if method == "GET":
            if n == 0:
                v = teams.team_view(gid)
                pj = pools.participant_groups().get(gid)
                if pj:      # the workspace of a pool joined: the editor shows the owner's map
                    v["participant"] = pj
                return v
            if parts == ["messages"]:
                return {"messages": teams.messages(gid, (qs.get("since") or [None])[0],
                                                   (qs.get("limit") or [200])[0]),
                        "now": teams._now()}
            if parts == ["requests"]:
                return {"requests": teams.requests(gid)}
            if parts == ["audit"]:
                return {"audit": teams.audit(gid, (qs.get("limit") or [100])[0])}
            return None
        if method == "PUT":
            if parts == ["settings"]:
                return {"settings": teams.save_settings(gid, body)}
            if parts == ["layout"]:
                return {"layout": teams.save_layout(gid, body)}
            if n == 2 and head == "roles":
                return teams.set_role(gid, parts[1], body.get("role"))
            if n == 2 and head == "links":
                return {"link": teams.update_link(gid, parts[1], body.get("kind"))}
            return None
        if method == "POST":
            if parts == ["links"]:
                return {"link": teams.add_link(gid, str(body.get("a") or ""), str(body.get("b") or ""),
                                               body.get("kind") or None)}
            if parts == ["messages"]:
                er = body.get("expect_reply")
                files = body.get("files") or body.get("attachments") or None
                if files is not None and not isinstance(files, list):
                    raise ValueError("files: a list of {name, data_b64}")
                return {"message": teams.send(gid, "user", str(body.get("to") or ""), body.get("text"),
                                              expect_reply=None if er is None else bool(er), files=files)}
            if n == 3 and head == "messages":
                return {"message": teams.message_action(gid, parts[1], parts[2])}
            if n == 3 and head == "requests":
                return {"request": teams.request_action(gid, parts[1], parts[2])}
            if n == 2 and head == "trust":      # answer "Yes, I trust this folder" for the user
                return teams.accept_trust(gid, parts[1])
            return None
        if method == "DELETE":
            if n == 2 and head == "links":
                return teams.delete_link(gid, parts[1])
            return None
        return None

    POOL_RE = re.compile(r"^/api/groups/([a-z0-9_-]+)/pool(?:/(.*))?$")

    def _send_result(self, fn):
        """Run fn() and answer with its JSON (None → 404), mapping the usual errors."""
        try:
            res = fn()
        except (teams.NotFound, pools.NotFound) as e:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": str(e)})
            return
        except PermissionError as e:
            self._send_json(HTTPStatus.FORBIDDEN, {"error": str(e)})
            return
        except (pools.Conflict, MoveRefused) as e:
            self._send_json(HTTPStatus.CONFLICT, {"error": str(e)})
            return
        except ValueError as e:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return
        if res is None:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        else:
            self._send_json(HTTPStatus.OK, res, extra_headers=[("Cache-Control", "no-store")])

    def _pool_api(self, method, path, query=""):
        """Owner side (/api/groups/<gid>/pool…) and participant side (/api/pools…) of pools
        (docs/pools.md). True when the path was handled."""
        m = self.POOL_RE.match(path)
        if not m and path != "/api/pools" and not path.startswith("/api/pools/"):
            return False
        body = self._read_json_body() if method in ("POST", "PUT", "DELETE") else None
        if method in ("POST", "PUT", "DELETE") and body is None:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
            return True
        if body is not None and not isinstance(body, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
            return True
        if m:
            gid, rest = m.group(1), (m.group(2) or "").strip("/")
            if not group_get(gid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "workspace not found"})
                return True
            parts = rest.split("/") if rest else []
            if method == "GET" and parts == ["participant"]:
                self._send_result(lambda: pools.participant_view(gid))
                return True
            if method != "GET" and pools.join_of_group(gid):
                self._send_result(lambda: pools.readonly_group(gid))
                return True
            if method == "GET" and len(parts) == 2 and parts[0] == "files":     # a file from a seat
                try:
                    f = pools.file_info(gid, parts[1])
                    data = Path(f["path"]).read_bytes()
                except (pools.NotFound, OSError):
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "file not found"})
                    return True
                self._send_bytes(HTTPStatus.OK, data, "application/octet-stream", extra_headers=[
                    ("Content-Disposition", f"attachment; filename*=UTF-8''{quote(f['name'])}"),
                    ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")])
                return True
            self._send_result(lambda: pools.owner_route(method, gid, parts, body))
            return True
        rest = path[len("/api/pools"):].strip("/")
        parts = rest.split("/") if rest else []
        self._send_result(lambda: pools.part_route(method, parts, body, parse_qs(query or "")))
        return True

    def _fed(self, op):
        """/fed/v1/<op>: federation between Orks (public, no cookie; signed requests and answers)."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        raw = self.rfile.read(n) if 0 <= n <= pools.FED_MAX else None
        status, payload, nonce = pools.fed_handle(op, self.headers, raw, self._client_ip())
        body = json.dumps(payload).encode("utf-8")
        try:
            hdrs = pools.fed_response_headers(status, body, nonce)
        except Exception as e:      # noqa: BLE001 — no identity: answer unsigned (the caller refuses it)
            print(f"pools: cannot sign: {e}", file=sys.stderr, flush=True)
            hdrs = []
        self._send_bytes(status, body, "application/json", extra_headers=hdrs)

    def _pool_llm(self, method, path):
        """/pool-llm/<gid>/<nid>/v1/…: the owner's compute seats as an OpenAI-compatible endpoint,
        for this host's own clients only (loopback, never through the reverse proxy)."""
        if not self._loopback_only():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        m = re.match(r"^/pool-llm/([a-z0-9_-]+)/([0-9a-f]{8})/v1(/.*)?$", path)
        if not m:
            self._send_json(HTTPStatus.NOT_FOUND, {"error": {"message": "not found"}})
            return
        # H5: a compute seat of another Ork writes these answers (tool calls included). Chats that
        # run as root ("run as root" projects) or as the seat user never use it. In root mode every
        # chat is root and the caller cannot be told apart (docs/pools-security.md).
        if config.USER_MODE:
            uid = self._peer_uid()
            if uid is not None and (uid == 0 or (config.SEAT_UID is not None and uid == config.SEAT_UID)):
                self._send_json(HTTPStatus.FORBIDDEN, {"error": {"message": "pool compute is not available to "
                                                       "chats that run as root or to pool seats"}})
                return
        raw = b""
        if method == "POST":
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if not 0 <= n <= 1024 * 1024:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": {"message": "request too large"}})
                return
            raw = self.rfile.read(n)
        status, ctype, data = pools.compute_relay(m.group(1), m.group(2), method, m.group(3) or "",
                                                  self.headers.get("Authorization", ""), raw)
        self._send_bytes(status, data, ctype, extra_headers=[("Cache-Control", "no-store")])

    def _pool_agent(self):
        """pool.py from a seat project's chat: authenticated by the seat's .ork/pool-token,
        loopback only (like the vault broker)."""
        if not self._loopback_only():
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        auth = self.headers.get("Authorization", "")
        seat = pools.seat_for_token(auth[7:].strip() if auth.startswith("Bearer ") else "")
        if not seat:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "unknown pool seat token"})
            return
        body = self._read_json_body(2 * 1024 * 1024)
        if not isinstance(body, dict):
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
            return
        self._send_result(lambda: pools.agent_op(seat, body))

    def _client_ip(self):
        """The client's address for rate limits (login, federation). Proxy headers count only when
        the connection comes from loopback (nginx on this host): X-Real-IP (nginx sets it to
        $remote_addr), else the right-most X-Forwarded-For entry (the one nginx appended). The
        left-most entries are whatever the client sent and are never trusted (H6)."""
        peer = self.client_address[0]
        if peer not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
            return peer
        real = (self.headers.get("X-Real-IP") or "").strip()
        if real and len(real) <= 64:
            return real
        xff = (self.headers.get("X-Forwarded-For") or "").strip()
        if xff:
            last = xff.split(",")[-1].strip()
            if last and len(last) <= 64:
                return last
        return peer

    def _same_origin_ok(self):
        """M6: a state-changing request carrying a browser's cross-site markers is refused. Browsers
        send Origin (and Sec-Fetch-Site) on every cross-site POST/PUT/DELETE; clients that are not
        browsers (ork-cli, team.py, curl) send neither and are let through (they hold the cookie
        or token themselves)."""
        sfs = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs and sfs not in ("same-origin", "none"):
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        if origin == "null":
            return False
        host = urlparse(origin).netloc.lower()
        allowed = {h.strip().lower() for h in (self.headers.get("Host") or "",
                                               self.headers.get("X-Forwarded-Host") or "") if h.strip()}
        pub = urlparse(config.get("public_url") or "").netloc.lower()
        if pub:
            allowed.add(pub)
        return host in allowed

    def _refuse_cross_site(self):
        """True (and a 403 sent) for a cross-site state-changing request (federation excluded)."""
        if urlparse(self.path).path.startswith("/fed/") or self._same_origin_ok():
            return False
        self._send_json(HTTPStatus.FORBIDDEN, {"error": "cross-site request refused"})
        return True

    def _peer_uid(self):
        """uid of the local process on the other end of this loopback TCP connection (from
        /proc/net/tcp*), or None."""
        try:
            cport = int(self.client_address[1])
        except (TypeError, ValueError, IndexError):
            return None
        for f in ("/proc/net/tcp", "/proc/net/tcp6"):
            try:
                with open(f) as fh:
                    next(fh, None)
                    for line in fh:
                        p = line.split()
                        if len(p) > 7 and int(p[1].rsplit(":", 1)[1], 16) == cport and \
                                int(p[2].rsplit(":", 1)[1], 16) == PORT:
                            return int(p[7])
            except (OSError, ValueError, IndexError):
                continue
        return None

    def _require_auth_api(self):
        u = self._current_user()
        if not u:
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "login required"})
            return None
        return u

    # ---- GET ----
    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        # public
        if path == "/api/info":   # what this server is, for clients (ork-cli): no secrets
            self._send_json(HTTPStatus.OK, {"name": "ork", "version": updates.current_version(),
                                            "api": API_VERSION, "web_ui": not config.NO_WEB_UI},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path in ("/", "/index.html"):
            if config.NO_WEB_UI:   # 200, so clients probing "/" still see a live server
                self._send_bytes(HTTPStatus.OK, NO_WEB_UI_TEXT, "text/plain; charset=utf-8")
                return
            try:
                data = INDEX_FILE.read_bytes()
            except FileNotFoundError:
                self._send_bytes(HTTPStatus.NOT_FOUND, b"index.html missing", "text/plain")
                return
            self._send_bytes(HTTPStatus.OK, data, "text/html; charset=utf-8")
            return

        if path == "/api/auth/me":
            u = self._current_user()
            if not u:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "not logged in"})
                return
            self._send_json(HTTPStatus.OK, {"username": u, "twofa": twofa.status(u)})
            return

        if path == "/kb" or path.startswith("/kb/"):
            self._proxy_kb()
            return

        # terminal proxy — auth required, but the response is raw
        m = re.match(r"^/terminal/([a-z0-9_-]+)(/.*)?$", path)
        if m:
            slug = m.group(1)
            if not self._current_user():
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "login required"})
                return
            if not project_get(slug):
                self._send_bytes(HTTPStatus.NOT_FOUND, b"project not found", "text/plain")
                return
            if provisioning(slug):
                if (m.group(2) or "/") in ("/", "/index.html") and \
                        self.headers.get("Upgrade", "").lower() != "websocket":
                    self._serve_provisioning_page(slug)
                else:
                    self._send_bytes(HTTPStatus.SERVICE_UNAVAILABLE, b"the project is being set up", "text/plain")
                return
            try:
                port = start_terminal(slug)
            except Exception as e:
                self._send_bytes(HTTPStatus.BAD_GATEWAY,
                                 f"terminal start failed: {e}".encode(), "text/plain")
                return
            if (m.group(2) or "/") in ("/", "/index.html") and \
                    self.headers.get("Upgrade", "").lower() != "websocket":
                if config.NO_WEB_UI:   # the browser page; the WebSocket below stays
                    self._send_bytes(HTTPStatus.NOT_FOUND, NO_WEB_UI_TEXT, "text/plain; charset=utf-8")
                    return
                self._serve_terminal_page(port, slug)
                return
            self._proxy_to_ttyd(port, slug)
            return

        if path.startswith("/pool-llm/"):
            self._pool_llm("GET", path)
            return

        # everything else needs auth
        if not self._current_user():
            self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "login required"})
            return

        if self._team_api("GET", path, parsed.query):
            return

        if self._pool_api("GET", path, parsed.query):
            return

        if path == "/api/projects":
            projs = project_list_db()
            chats = chat_activity()
            hmap = {h["id"]: h for h in hosts.list_hosts()}
            links = {}          # links of each project in the graph of its own workspace (a linked one cannot move)
            with db() as c:
                for r in c.execute("SELECT group_id, a, b FROM team_links"):
                    for s_ in (r[1], r[2]):
                        links[(r[0], s_)] = links.get((r[0], s_), 0) + 1
            for p in projs:
                p.update(project_stats(p["id"]))
                p["graph_links"] = links.get((p.get("group_id"), p["id"]), 0)
                p["chat"] = chats.get(p["id"])  # None = no chat running
                p["host"] = _host_public(hmap.get(p.get("host_id")))
                if p.get("pool_seat"):
                    p["pool"] = pools.seat_info(p["id"])
            self._send_json(HTTPStatus.OK, {"projects": projs,
                                            "welcome": not get_setting("welcome_dismissed")})
            return

        if path == "/api/chats":  # light: polled by the home page
            self._send_json(HTTPStatus.OK, {"chats": chat_activity()},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/groups":
            gs = group_list_db()
            try:
                pj = pools.participant_groups()
            except Exception:      # noqa: BLE001
                pj = {}
            try:
                po = pools.home_pools()
            except Exception:      # noqa: BLE001
                po = {}
            with db() as c:       # the team graph is on (home: outline and graph chevron)
                try:
                    tg = {r[0] for r in c.execute("SELECT group_id FROM team_settings WHERE enabled=1")}
                except sqlite3.Error:
                    tg = set()
            for g in gs:
                if g["id"] in pj:      # the workspace of a pool joined (read-only graph and pool)
                    g["pool_join"] = pj[g["id"]]
                g["graph"] = g["id"] in tg
                if g["id"] in po:      # an owner pool, enabled or not: its seat nodes are cards on the home
                    g["pool"] = po[g["id"]]
                    g["pool"]["name"] = g["pool"]["name"] or g["name"]
            self._send_json(HTTPStatus.OK, {"groups": gs})
            return

        m = re.match(r"^/api/groups/([a-z0-9_-]+)/context$", path)
        if m:
            if not group_get(m.group(1)):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "workspace not found"})
                return
            self._send_json(HTTPStatus.OK, {"text": group_context_get(m.group(1))})
            return

        if path == "/api/services":
            data = services.list_services()
            data["chats"] = chat_sessions()
            states = chat_activity()
            for c in data["chats"]:
                c.update({k: v for k, v in states.get(c["slug"], {}).items() if k != "idle"})
            self._send_json(HTTPStatus.OK, data, extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/services/([A-Za-z0-9@._-]+)/logs$", path)
        if m:
            try:
                self._send_json(HTTPStatus.OK, services.logs(m.group(1)),
                                extra_headers=[("Cache-Control", "no-store")])
            except ValueError as e:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(e)})
            return

        if path == "/api/backup":
            self._send_json(HTTPStatus.OK, {
                "config": backup.get_config(), "status": backup.get_status(),
                "sources": {k: v["label"] for k, v in backup.sources().items()},
                "log": backup.log_tail(), "nfs_client": bool(shutil.which("mount.nfs")),
                "mountpoint": str(backup.MOUNTPOINT),
                # without root the chats' folders can be read as this user (option read_as_harness)
                "harness_user": config.HARNESS_USER if config.USER_MODE else "",
                # without root: is the configured share in /etc/fstab, mountable by Ork's user?
                "mount_problem": (lambda c: backup.user_mount_problem(c) if config.USER_MODE
                                  and c.get("server") and c.get("export") else "")(backup.get_config()),
            }, extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/backup/snapshots":
            try:
                self._send_json(HTTPStatus.OK, {"snapshots": backup.list_snapshots()})
            except Exception as e:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(e)})
            return

        if path == "/api/system/update":   # installed and newest release; ?check=1 asks the remote
            self._send_json(HTTPStatus.OK, updates.status(do_check=qs.get("check") == ["1"]),
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/settings/chat-reconnect":
            self._send_json(HTTPStatus.OK, chat_reconnect_settings(),
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/system":
            self._send_json(HTTPStatus.OK, system_info(),
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/kb/open":   # link form used by agents: redirects to the web UI at /kb/
            if config.NO_WEB_UI:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "web UI disabled (ORK_NO_WEB_UI)"})
                return
            self._send_redirect("/kb/#/" + kb.next_route((qs.get("path") or [""])[0]))
            return

        if path == "/api/prompts":
            self._send_json(HTTPStatus.OK, {"prompts": prompts.list_prompts()},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/prompts/sizes":
            self._send_json(HTTPStatus.OK, prompts.context_sizes(),
                            extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/prompts/([a-z_]+)$", path)
        if m:
            if m.group(1) not in prompts.PROMPTS:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "prompt not found"})
                return
            self._send_json(HTTPStatus.OK, prompts.info(m.group(1), with_text=True),
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/secrets":
            self._send_json(HTTPStatus.OK, {"secrets": vault.list_secrets()},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if self._project_kb_api("GET", path, qs):   # the chat's Project KB panel
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/vault$", path)
        if m:     # the entries this project's chat may use (its own + "all projects")
            if not project_get(m.group(1)):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            self._send_json(HTTPStatus.OK, {"secrets": project_vault(m.group(1))},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/secrets/log":   # uses by projects (through the broker)
            self._send_json(HTTPStatus.OK, {"log": vault.access_log(200)},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/secrets/([a-f0-9]+)/value$", path)
        if m:
            value = vault.reveal(sid=m.group(1))
            if value is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "key not found"})
                return
            self._send_json(HTTPStatus.OK, {"value": value},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)$", path)
        if m:
            p = project_get(m.group(1))
            if not p:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            p.update(project_stats(p["id"]))
            p["path"] = str(project_dir(p["id"]).resolve())
            p["host"] = _host_public(p.get("host_id") and hosts.get_host(p["host_id"]))
            if p.get("pool_seat"):
                p["pool"] = pools.seat_info(p["id"])
            self._send_json(HTTPStatus.OK, p)
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/files$", path)
        if m:
            pid = m.group(1)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            rel = (qs.get("path", [""])[0] or "").strip("/")
            try:
                files = list_project_files(pid, rel)
            except PermissionError as e:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": f"folder not readable by Ork: {e}"})
                return
            if files is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "path not found"})
                return
            self._send_json(HTTPStatus.OK, {"files": files, "path": rel})
            return

        if path == "/api/harnesses":
            self._send_json(HTTPStatus.OK, {"default": harnesses.DEFAULT,
                                            "harnesses": harnesses.all_info(probe=True),
                                            "job": provision.status(),
                                            "ork_home": str(config.CODE_DIR)},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        if path == "/api/hosts":
            self._send_json(HTTPStatus.OK, {"hosts": hosts.list_hosts()},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/hosts/([a-f0-9]{8})/(info|dirs|size)$", path)
        if m:
            hid = m.group(1)
            if not hosts.get_host(hid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown host"})
                return
            try:
                if m.group(2) == "dirs":
                    out = hosts.list_dirs(hid, (qs.get("path", [""])[0] or ""))
                elif m.group(2) == "size":
                    out = hosts.dir_size(hid, qs.get("path", [""])[0] or "/nonexistent")
                else:
                    out = {"machine": hosts.machine_info(hid),
                           "harnesses": {h.id: hosts.remote_detect(hid, h.binary)
                                         for h in harnesses.REGISTRY.values()
                                         if h.status == "ready" and h.binary}}
            except (ValueError, subprocess.TimeoutExpired) as e:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(e) or "timeout"})
                return
            self._send_json(HTTPStatus.OK, out, extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/remote$", path)
        if m:
            pid = m.group(1)
            host, rdir = hosts.project_remote(pid)
            if not host:
                seat = pools.seat_setup(pid)     # a pool seat waiting for its owner: same page
                self._send_json(HTTPStatus.OK, {"remote": False, **({"setup": seat} if seat else {})},
                                extra_headers=[("Cache-Control", "no-store")])
                return
            self._send_json(HTTPStatus.OK, {
                "remote": True, "host": {k: host[k] for k in ("id", "name", "host", "user", "port")},
                "dir": rdir, "setup": hosts.setup_state(pid), "sync": hosts.sync_status(pid),
                "sync_on": hosts.project_syncs(pid),
                "log": hosts.setup_log(pid) if qs.get("log") else None},
                extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/harnesses/([a-z0-9_-]+)/log$", path)
        if m:
            if m.group(1) not in harnesses.REGISTRY:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown harness"})
                return
            self._send_json(HTTPStatus.OK, {"job": provision.status(),
                                            "log": provision.log_tail(m.group(1))},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/chat$", path)
        if m:
            pid = m.group(1)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            chat = next((c for c in chat_sessions() if c["slug"] == pid), None)
            h = project_harness(pid)
            info, remote = h.info(), hosts.project_remote(pid)[0]
            if remote:     # history lives on the host: no history view, no size
                info["capabilities"] = {**info["capabilities"], "transcripts": False}
            self._send_json(HTTPStatus.OK, {
                "running": chat is not None, "chat": chat,
                "session_size": 0 if remote else h.session_size(project_dir(pid)),
                "harness": info, "host": remote and f"{remote['user']}@{remote['host']}",
            }, extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/transcripts$", path)
        if m:
            if not project_get(m.group(1)):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            self._send_json(HTTPStatus.OK, {"sessions": list_transcripts(m.group(1))})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/transcripts/([0-9a-f-]+)$", path)
        if m:
            pid, sid = m.group(1), m.group(2)
            msgs = read_transcript(pid, sid) if project_get(pid) else None
            if msgs is None:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "conversation not found"})
                return
            limit = int((qs.get("limit", ["300"])[0] or 300))
            self._send_json(HTTPStatus.OK, {"session": sid, "total": len(msgs),
                                            "messages": msgs[-limit:] if limit > 0 else msgs},
                            extra_headers=[("Cache-Control", "no-store")])
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/files/(.+)/content$", path)
        if m:
            pid, rel = m.group(1), m.group(2)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            target = resolve_upload_path(pid, rel)
            if not target or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "file not found"})
                return
            if target.stat().st_size > 2 * 1024 * 1024:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                                {"error": "file too large (max 2 MB)"})
                return
            try:
                content = read_project_file(target).decode("utf-8", errors="replace")
            except OSError as e:
                self._send_json(HTTPStatus.FORBIDDEN, {"error": f"read failed: {e}"})
                return
            self._send_json(HTTPStatus.OK, {
                "path": rel, "content": content, "size": target.stat().st_size,
            })
            return

        m = re.match(r"^/assets/([A-Za-z0-9._/-]+)$", path)
        if m:
            assets_root = (BASE_DIR / "assets").resolve()
            asset_path = (assets_root / m.group(1)).resolve()
            try:
                asset_path.relative_to(assets_root)
            except ValueError:
                self._send_bytes(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return
            if not asset_path.is_file():
                self._send_bytes(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return
            ctype = {
                ".js": "application/javascript; charset=utf-8",
                ".css": "text/css; charset=utf-8",
                ".json": "application/json",
                ".svg": "image/svg+xml",
                ".webp": "image/webp",
                ".png": "image/png",
            }.get(asset_path.suffix.lower(), "application/octet-stream")
            self._send_bytes(HTTPStatus.OK, asset_path.read_bytes(), ctype)
            return

        m = re.match(r"^/uploads/([a-z0-9_-]+)/(.+)$", path)
        if m:
            pid, rel = m.group(1), m.group(2)
            if not project_get(pid):
                self._send_bytes(HTTPStatus.NOT_FOUND, b"project not found", "text/plain")
                return
            target = resolve_upload_path(pid, rel)
            if target and target.is_dir() and target != project_dir(pid).resolve():
                self._send_dir_zip(target)
                return
            if not target or not target.is_file():
                self._send_bytes(HTTPStatus.NOT_FOUND, b"not found", "text/plain")
                return
            try:
                data = read_project_file(target)
            except OSError as e:
                self._send_bytes(HTTPStatus.FORBIDDEN, f"cannot read {target.name}: {e}".encode(), "text/plain")
                return
            disp = f'attachment; filename="{target.name}"'
            self._send_bytes(HTTPStatus.OK, data, "application/octet-stream",
                             extra_headers=[("Content-Disposition", disp)])
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"not found", "text/plain")

    # ---- POST ----
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        if self._refuse_cross_site():
            return
        if path == "/kb" or path.startswith("/kb/"):
            self._proxy_kb()
            return

        if path == "/api/auth/login":
            ip = self._client_ip()
            if not login_rate_ok(ip):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS,
                                {"error": "too many attempts, wait 15 minutes"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            username = (body.get("username") or "").strip()
            password = body.get("password") or ""
            if not username or not password:
                self._send_json(HTTPStatus.BAD_REQUEST,
                                {"error": "missing username or password"})
                return
            if not verify_password(username, password):
                record_login_fail(ip)
                time.sleep(0.4)
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "invalid credentials"})
                return
            if twofa.is_enabled(username):
                # Second step: the client resends username + password + code.
                code = body.get("code") or ""
                if not code:
                    self._send_json(HTTPStatus.UNAUTHORIZED, {
                        "need_code": True,
                        "error": "enter your authenticator code"})
                    return
                if not twofa.verify(username, code):
                    record_login_fail(ip)
                    time.sleep(0.4)
                    self._send_json(HTTPStatus.UNAUTHORIZED, {
                        "need_code": True, "error": "invalid or already used code"})
                    return
            self._send_json(HTTPStatus.OK, {"ok": True, "username": username},
                            extra_headers=[("Set-Cookie", session_cookie(username))])
            return

        if path == "/api/auth/logout":
            cookie = "ork_sess=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax"
            self._send_json(HTTPStatus.OK, {"ok": True},
                            extra_headers=[("Set-Cookie", cookie)])
            return

        # terminal proxy (POST is unlikely but forwarded the same way)
        m = re.match(r"^/terminal/([a-z0-9_-]+)(/.*)?$", path)
        if m:
            if not self._current_user():
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "login required"})
                return
            slug = m.group(1)
            if not project_get(slug):
                self._send_bytes(HTTPStatus.NOT_FOUND, b"project not found", "text/plain")
                return
            if provisioning(slug):
                if (m.group(2) or "/") in ("/", "/index.html") and \
                        self.headers.get("Upgrade", "").lower() != "websocket":
                    self._serve_provisioning_page(slug)
                else:
                    self._send_bytes(HTTPStatus.SERVICE_UNAVAILABLE, b"the project is being set up", "text/plain")
                return
            try:
                port = start_terminal(slug)
            except Exception as e:
                self._send_bytes(HTTPStatus.BAD_GATEWAY,
                                 f"terminal start failed: {e}".encode(), "text/plain")
                return
            self._proxy_to_ttyd(port, slug)
            return

        if path == "/api/vault/project":
            try:
                self._vault_broker()
            except Exception as e:      # never drop the connection: the client shows the error
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"vault: {e}"})
            return

        if path == "/api/team/agent":
            try:
                self._team_agent()
            except Exception as e:      # noqa: BLE001
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"team: {e}"})
            return

        if path.startswith("/fed/v1/"):          # other Orks (pools): signed, no cookie
            self._fed(path[len("/fed/v1/"):])
            return

        if path.startswith("/pool-llm/"):
            self._pool_llm("POST", path)
            return

        if path == "/api/pool/agent":
            try:
                self._pool_agent()
            except Exception as e:      # noqa: BLE001
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": f"pool: {e}"})
            return

        user = self._require_auth_api()
        if not user:
            return

        if self._team_api("POST", path):
            return

        if self._pool_api("POST", path, parsed.query):
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/run-as-root$", path)
        if m:
            # Root for one project's chat: the password and a 2FA code again (it gives that chat
            # root on the server). Switching it off needs neither.
            body = self._read_json_body() or {}
            enabled = bool(body.get("enabled"))
            if enabled:
                if not twofa.is_enabled(user):
                    self._send_json(HTTPStatus.BAD_REQUEST, {
                        "error": "two-step verification is required: set it up in Settings → Security first"})
                    return
                ip = self._client_ip()
                if not login_rate_ok(ip):
                    self._send_json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "too many attempts, wait 15 minutes"})
                    return
                if not verify_password(user, body.get("password") or ""):
                    record_login_fail(ip)
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "wrong password"})
                    return
                if not body.get("code") or not twofa.verify(user, body.get("code")):
                    record_login_fail(ip)
                    self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "invalid or already used code"})
                    return
            try:
                self._send_json(HTTPStatus.OK, set_run_as_root(m.group(1), enabled, user))
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            except RuntimeError as e:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(e)})
            return

        if path == "/api/system/update":
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            ip = self._client_ip()
            if not login_rate_ok(ip):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS,
                                {"error": "too many attempts, wait 15 minutes"})
                return
            if not verify_password(user, body.get("password", "")):
                record_login_fail(ip)
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "wrong password"})
                return
            try:
                self._send_json(HTTPStatus.OK, updates.start())
            except RuntimeError as e:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(e)})
            return

        if path in ("/api/auth/2fa/setup", "/api/auth/2fa/confirm", "/api/auth/2fa/disable"):
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            ip = self._client_ip()
            if not login_rate_ok(ip):
                self._send_json(HTTPStatus.TOO_MANY_REQUESTS,
                                {"error": "too many attempts, wait 15 minutes"})
                return
            # Setup and disable ask for the password again: a stolen session
            # cookie alone must not be enough to change the second factor.
            if path != "/api/auth/2fa/confirm" and not verify_password(user, body.get("password", "")):
                record_login_fail(ip)
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "wrong password"})
                return
            if path == "/api/auth/2fa/setup":
                if twofa.is_enabled(user):
                    self._send_json(HTTPStatus.CONFLICT, {"error": "2FA is already on"})
                    return
                self._send_json(HTTPStatus.OK, twofa.begin_setup(user),
                                extra_headers=[("Cache-Control", "no-store")])
                return
            if path == "/api/auth/2fa/confirm":
                try:
                    codes = twofa.confirm_setup(user, body.get("code", ""))
                except ValueError as e:
                    record_login_fail(ip)
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                    return
                rotate_sessions()   # other browsers must log in again, with the code
                self._send_json(HTTPStatus.OK, {"recovery_codes": codes},
                                extra_headers=[("Set-Cookie", session_cookie(user)),
                                               ("Cache-Control", "no-store")])
                return
            # disable: password + a current code (or a recovery code)
            if not twofa.verify(user, body.get("code", "")):
                record_login_fail(ip)
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "invalid code"})
                return
            twofa.disable(user)
            rotate_sessions()
            self._send_json(HTTPStatus.OK, {"ok": True},
                            extra_headers=[("Set-Cookie", session_cookie(user))])
            return

        if path == "/api/auth/change_password":
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                ok = change_user_password(user, body.get("old", ""), body.get("new", ""))
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            if not ok:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "wrong current password"})
                return
            self._send_json(HTTPStatus.OK, {"ok": True})
            return

        if path == "/api/projects":
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            group_id = body.get("group_id") or None
            if group_id and not group_get(group_id):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "workspace not found"})
                return
            if group_id and pools.join_of_group(group_id):
                self._send_json(HTTPStatus.CONFLICT, {"error": pools.move_blocker("", group_id)})
                return
            try:
                proj = create_project(body.get("name", ""), body.get("description", ""),
                                      body.get("harness") or harnesses.DEFAULT,
                                      body.get("harness_config"),
                                      body.get("host_id") or None, body.get("remote_dir"),
                                      body.get("remote_sync") is not False)
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            if group_id:
                project_set_group(proj["id"], group_id)
                proj["group_id"] = group_id
            proj.update(project_stats(proj["id"]))
            self._send_json(HTTPStatus.OK, proj)
            return

        if path == "/api/welcome/dismiss":      # the one-time welcome card on the home page
            set_setting("welcome_dismissed", now_iso())
            self._send_json(HTTPStatus.OK, {"ok": True})
            return

        if path == "/api/groups":
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                grp = create_group(body.get("name", ""), body.get("icon", ""),
                                   body.get("color", ""))
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, grp)
            return

        m = re.match(r"^/api/prompts/([a-z_]+)/reset$", path)
        if m:
            if m.group(1) not in prompts.PROMPTS:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "prompt not found"})
                return
            try:
                self._send_json(HTTPStatus.OK, prompts.reset(m.group(1)))
            except OSError as e:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(e)})
            return

        if path == "/api/secrets":
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                sec = vault.create_secret(body)
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, sec)
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/terminal$", path)
        if m:
            slug = m.group(1)
            if not project_get(slug):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            body = self._read_json_body() or {}
            if provisioning(slug):      # the page shows "Provisioning…" and connects when it ends
                self._send_json(HTTPStatus.OK, {"url": f"/terminal/{slug}/", "provisioning": True})
                return
            try:
                if body.get("new"):
                    new_chat(slug)
                start_terminal(slug)
            except Exception as e:
                self._send_json(HTTPStatus.BAD_GATEWAY,
                                {"error": f"terminal start failed: {e}"})
                return
            self._send_json(HTTPStatus.OK, {"url": f"/terminal/{slug}/"})
            return

        if path == "/api/hosts":
            body = self._read_json_body() or {}
            try:
                h = hosts.add_host(body.get("name"), body.get("host"), body.get("port"),
                                   body.get("user"), body.get("password"))
            except (ValueError, OSError, subprocess.SubprocessError) as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, h)
            return

        m = re.match(r"^/api/hosts/([a-f0-9]{8})/dirs$", path)
        if m:
            body = self._read_json_body() or {}
            try:
                p = hosts.make_dir(m.group(1), str(body.get("path") or ""))
            except (ValueError, subprocess.TimeoutExpired) as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e) or "timeout"})
                return
            self._send_json(HTTPStatus.OK, {"path": p})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/remote/flush$", path)
        if m:
            hosts.sync_flush(m.group(1))
            self._send_json(HTTPStatus.OK, {"sync": hosts.sync_status(m.group(1))})
            return

        if path in ("/api/endpoints/models", "/api/harnesses/remote/models"):
            # Model list of an endpoint. A vault entry may be named to read it: the key is used
            # by Ork for this one request and never written anywhere.
            body = self._read_json_body() or {}
            from harnesses.endpoints import fetch_models
            name = str(body.get("vault") or "")
            try:
                key = (vault.reveal(name=name) or "") if name else ""
                if name and not key:
                    raise ValueError(f"vault entry {name} has no value")
                ids = fetch_models(body.get("url"), key)
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, {"models": ids})
            return

        m = re.match(r"^/api/harnesses/([a-z0-9_-]+)/(install|update|uninstall)$", path)
        if m:
            try:
                job = provision.start(m.group(1), m.group(2))
            except ValueError as e:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, {"job": job})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/instructions/copy$", path)
        if m:       # Graph Editor clone: {"from": <slug>} → its instruction file, adapted
            body = self._read_json_body() or {}
            src = str(body.get("from") or "")
            if not SLUG_RE.match(src):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid project"})
                return
            try:
                self._send_json(HTTPStatus.OK, copy_project_file(src, m.group(1)))
            except LookupError as e:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(e)})
            except (ValueError, OSError) as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/ask$", path)
        if m:
            slug = m.group(1)
            if not project_get(slug):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            body = self._read_json_body() or {}
            key = str(body.get("key") or "")
            if key:      # Project Vault: type the name of a key this project may use
                if not any(s["name"] == key for s in project_vault(slug)):
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "key not available to this project"})
                    return
                text = f"`{key}` "
            else:
                rel = str(body.get("path") or "").strip("/")
                target = resolve_upload_path(slug, rel) if rel else None
                if not target or not target.exists():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "file not found"})
                    return
                text = f"File `{rel}`: "
            try:
                status = ask_in_chat(slug, text)
            except Exception as e:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": f"chat not available: {e}"})
                return
            self._send_json(HTTPStatus.OK, {"status": status})
            return

        m = re.match(r"^/api/chats/([a-z0-9_-]+)/close$", path)
        if m:
            kill_tmux(m.group(1))
            stop_terminal(m.group(1))
            self._send_json(HTTPStatus.OK, {"closed": m.group(1)})
            return

        m = re.match(r"^/api/services/([A-Za-z0-9@._-]+)/(restart|start|stop)$", path)
        if m:
            try:
                services.action(m.group(1), m.group(2))
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            except Exception as e:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, {"ok": True})
            return

        if path == "/api/backup/test":
            body = self._read_json_body() or {}
            try:
                cfg = backup.validate_config({**body, "enabled": False}) if body else None
                self._send_json(HTTPStatus.OK, backup.test_connection(cfg))
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            except Exception as e:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(e)})
            return

        if path == "/api/backup/run":
            try:
                unit = backup.launch(force=True)
            except Exception as e:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, {"unit": unit})
            return

        if path == "/api/backup/restore":
            body = self._read_json_body() or {}
            snap, src = str(body.get("snapshot") or ""), str(body.get("project") or "")
            if not backup.SNAP_RE.match(snap) or not SLUG_RE.match(src):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid snapshot or project"})
                return
            slug = unique_slug(f"{src}-restore-{snap[:10]}")
            orig = project_get(src)
            try:
                backup.restore_project(snap, src, project_dir(slug))
            except Exception as e:
                self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(e)})
                return
            name = f"{orig['name'] if orig else src} (restore {snap[:10]})"
            project_insert(slug, name, f"Restore of {src} from snapshot {snap}.", now_iso())
            if orig and orig.get("group_id"):
                project_set_group(slug, orig["group_id"])
            self._send_json(HTTPStatus.OK, {"project": slug})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/files$", path)
        if m:
            pid = m.group(1)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            raw_name = (body.get("name") or "").strip()
            if not raw_name:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "missing file name"})
                return
            name = safe_filename(raw_name)
            if not name:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid file name"})
                return
            rel_dir = (body.get("path") or "").strip("/")
            proot = project_dir(pid)
            if rel_dir:
                target_dir = resolve_upload_path(pid, rel_dir)
                if not target_dir or not target_dir.is_dir():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "folder not found"})
                    return
            else:
                target_dir = proot
            dest = target_dir / name
            stem, ext = os.path.splitext(name)
            i = 1
            while dest.exists():
                dest = target_dir / f"{stem}_{i}{ext}"
                i += 1
            try:
                config.write_project_file(dest, "")
            except OSError as e:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR,
                                {"error": f"creation failed: {e}"})
                return
            rel_path = str(dest.relative_to(proot))
            self._send_json(HTTPStatus.OK, {"name": dest.name, "path": rel_path})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/folders$", path)
        if m:
            pid = m.group(1)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            raw_name = (body.get("name") or "").strip()
            if not raw_name:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "missing folder name"})
                return
            rel_dir = (body.get("path") or "").strip("/")
            proot = project_dir(pid)
            target_dir = resolve_upload_path(pid, rel_dir) if rel_dir else proot
            if not target_dir or not target_dir.is_dir():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "folder not found"})
                return
            name = safe_filename(raw_name)
            dest = target_dir / name
            i = 1
            while True:
                try:
                    dest.mkdir()
                    break
                except FileExistsError:   # never merge into what is already there
                    dest = target_dir / f"{name}_{i}"
                    i += 1
                except OSError as e:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR,
                                    {"error": f"creation failed: {e}"})
                    return
            self._send_json(HTTPStatus.OK, {"name": dest.name,
                                            "path": str(dest.relative_to(proot))})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/files/(.+)/copy$", path)
        if m:
            src_pid, rel = m.group(1), m.group(2)
            if not project_get(src_pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "source project not found"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            target_pid = (body.get("target_pid") or "").strip()
            if not target_pid or not project_get(target_pid):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid destination project"})
                return
            src = resolve_upload_path(src_pid, rel)
            if not src or not src.exists():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "file not found"})
                return
            move = bool(body.get("move"))
            troot = project_dir(target_pid).resolve()
            target_path = (body.get("target_path") or "").strip("/")
            tdir = resolve_upload_path(target_pid, target_path) if target_path else troot
            if not tdir or not tdir.is_dir():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "destination folder not found"})
                return
            if src.is_dir() and (tdir == src or src in tdir.parents):
                self._send_json(HTTPStatus.BAD_REQUEST,
                                {"error": "a folder cannot be moved into itself"})
                return
            if move and tdir == src.parent:
                self._send_json(HTTPStatus.OK, {"copied": src.name, "target": target_pid,
                                                "unchanged": True})
                return
            dest = tdir / src.name
            stem, ext = os.path.splitext(src.name)
            i = 1
            while dest.exists():
                dest = tdir / f"{stem}_{i}{ext}"
                i += 1
            # e.g. a nested .env brought to the project root, where dot names are off limits
            if not resolve_upload_path(target_pid, str(dest.relative_to(troot))):
                self._send_json(HTTPStatus.BAD_REQUEST,
                                {"error": f"\"{dest.name}\" is not allowed in this folder"})
                return
            try:
                if move:
                    shutil.move(str(src), str(dest))
                elif src.is_file():
                    shutil.copy2(src, dest)
                else:
                    shutil.copytree(src, dest)
            except Exception as e:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR,
                                {"error": f"{'move' if move else 'copy'} failed: {e}"})
                return
            if target_pid != src_pid or not move:
                log_upload(target_pid, dest, source=f"{'moved' if move else 'copied'} from {src_pid}")
            self._send_json(HTTPStatus.OK, {"copied": dest.name, "target": target_pid})
            return

        m = re.match(r"^/upload/([a-z0-9_-]+)$", path)
        if m:
            pid = m.group(1)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            rel = (qs.get("path", [""])[0] or "").strip("/")
            if rel:
                pdir = resolve_upload_path(pid, rel)
                if not pdir or not pdir.is_dir():
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "folder not found"})
                    return
            else:
                pdir = project_dir(pid)
            # Folder upload (folder=1): `sub` is the file's folder below `path`,
            # created on demand.
            in_folder = bool(qs.get("folder"))
            sub = (qs.get("sub", [""])[0] or "").strip("/")
            if in_folder and sub:
                parts = [safe_filename(x, keep_dot=True) for x in sub.split("/")]
                if any(x in ("", ".", "..") for x in sub.split("/")):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid folder"})
                    return
                pdir = resolve_upload_path(pid, "/".join([*filter(None, [rel]), *parts]))
                if not pdir:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid folder"})
                    return
                try:
                    pdir.mkdir(parents=True, exist_ok=True)
                except OSError as e:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"invalid folder: {e}"})
                    return
            ctype = self.headers.get("Content-Type", "")
            if not ctype.startswith("multipart/form-data"):
                self._send_json(HTTPStatus.BAD_REQUEST,
                                {"error": "multipart/form-data required"})
                return
            saved = []
            try:
                for part in multipart.read_parts(self.rfile, ctype,
                                                 self.headers.get("Content-Length"), pdir):
                    if part.name != "file" or not part.path:
                        continue
                    if not part.filename:
                        os.unlink(part.path)
                        continue
                    name = safe_filename(part.filename, keep_dot=in_folder)
                    dest = pdir / name
                    stem, ext = os.path.splitext(name)
                    i = 1
                    while dest.exists():
                        dest = pdir / f"{stem}_{i}{ext}"
                        i += 1
                    os.replace(part.path, dest)
                    os.chmod(dest, 0o644)
                    saved.append(dest.name)
                    log_upload(pid, dest)
            except (multipart.MultipartError, ValueError) as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"upload failed: {e}"})
                return
            if not saved:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "no file uploaded"})
                return
            self._send_json(HTTPStatus.OK, {"saved": saved})
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"not found", "text/plain")

    # ---- PUT ----
    def do_PUT(self):
        path = urlparse(self.path).path
        if self._refuse_cross_site():
            return
        if path == "/kb" or path.startswith("/kb/"):
            self._proxy_kb()
            return
        user = self._require_auth_api()
        if not user:
            return

        if self._team_api("PUT", path):
            return

        if self._pool_api("PUT", path, urlparse(self.path).query):
            return

        if self._project_kb_api("PUT", path, {}):
            return

        if path == "/api/settings/chat-reconnect":
            body = self._read_json_body()
            if not isinstance(body, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                self._send_json(HTTPStatus.OK, save_chat_reconnect_settings(body))
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return

        if path == "/api/system":
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                config.save(body)
                prompts.apply()   # placeholders in the prompts may have changed
            except (ValueError, OSError) as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, system_info())
            return

        m = re.match(r"^/api/variables/([A-Za-z0-9_]{1,40})$", path)
        if m:
            body = self._read_json_body()
            if not isinstance(body, dict):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                config.set_variable(m.group(1), body.get("value"), body.get("desc"),
                                    create=bool(body.get("create")))
                prompts.apply()   # placeholders in the prompts may have changed
            except (ValueError, OSError) as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, system_info())
            return

        m = re.match(r"^/api/prompts/([a-z_]+)$", path)
        if m:
            if m.group(1) not in prompts.PROMPTS:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "prompt not found"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid or too large JSON"})
                return
            try:
                self._send_json(HTTPStatus.OK, prompts.set_text(m.group(1), body.get("text")))
            except (ValueError, OSError) as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/vault-override$", path)
        if m:      # the user only (session cookie, checked above): a seat's vault Safety Override
            body = self._read_json_body()
            if not isinstance(body, dict) or not isinstance(body.get("enabled"), bool):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "enabled: true or false"})
                return
            try:
                self._send_json(HTTPStatus.OK, set_vault_override(m.group(1), body["enabled"]))
            except LookupError as e:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": str(e)})
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)$", path)
        if m:
            pid = m.group(1)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            fields = {}
            if "name" in body:
                name = str(body["name"] or "").strip()
                if not name or len(name) > 200:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid name (1–200 characters)"})
                    return
                fields["name"] = name
            if "description" in body:
                desc = str(body["description"] or "").strip()
                if len(desc) > 2000:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "description too long"})
                    return
                fields["description"] = desc
            for flag in ("archived", "starred"):
                if flag in body:
                    fields[flag] = 1 if body[flag] else 0
            project_update(pid, fields)
            if fields.get("archived"):
                kill_tmux(pid)   # an archived project keeps no chat running
                stop_terminal(pid)
            p = project_get(pid)
            p.update(project_stats(pid))
            self._send_json(HTTPStatus.OK, p)
            return

        m = re.match(r"^/api/groups/([a-z0-9_-]+)/context$", path)
        if m:
            gid = m.group(1)
            if not group_get(gid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "workspace not found"})
                return
            body = self._read_json_body()
            if body is None or not isinstance(body.get("text", ""), str):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "body must contain 'text'"})
                return
            if len(body.get("text", "")) > 100_000:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "text too long"})
                return
            group_context_set(gid, body.get("text", ""))
            self._send_json(HTTPStatus.OK, {"ok": True})
            return

        if path == "/api/backup/config":
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            try:
                cfg = backup.save_config(body)
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, {"config": cfg})
            return

        m = re.match(r"^/api/groups/([a-z0-9_-]+)$", path)
        if m:
            gid = m.group(1)
            if not group_get(gid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "workspace not found"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            cur = group_get(gid)
            name = (body.get("name", cur["name"]) or "").strip()
            if not name:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Workspace name is required"})
                return
            if len(name) > 80:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Workspace name is too long"})
                return
            icon = body.get("icon", cur["icon"]) or ""
            color = body.get("color", cur["color"]) or ""
            group_update(gid, name, icon, color)
            self._send_json(HTTPStatus.OK, group_get(gid))
            return

        m = re.match(r"^/api/secrets/([a-f0-9]+)$", path)
        if m:
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            if not body.get("value"):
                body.pop("value", None)  # empty value = keep the current one
            try:
                sec = vault.update_secret(m.group(1), body)
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            if not sec:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "key not found"})
                return
            self._send_json(HTTPStatus.OK, sec)
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/group$", path)
        if m:
            pid = m.group(1)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            body = self._read_json_body()
            if body is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                return
            gid = body.get("group_id")
            if gid is not None and not group_get(gid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "workspace not found"})
                return
            try:
                project_set_group(pid, gid)
            except MoveRefused as e:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(e), "linked": True})
                return
            self._send_json(HTTPStatus.OK, {"ok": True, "group_id": gid})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/files/(.+)/content$", path)
        if m:
            pid, rel = m.group(1), m.group(2)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            body = self._read_json_body()
            if body is None or "content" not in body:
                self._send_json(HTTPStatus.BAD_REQUEST,
                                {"error": "body must contain 'content'"})
                return
            content = body["content"]
            if not isinstance(content, str):
                self._send_json(HTTPStatus.BAD_REQUEST,
                                {"error": "'content' must be a string"})
                return
            if len(content.encode("utf-8")) > 2 * 1024 * 1024:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                                {"error": "content too large (max 2 MB)"})
                return
            target = resolve_upload_path(pid, rel)
            if not target:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "invalid path"})
                return
            if target.exists() and not target.is_file():
                self._send_json(HTTPStatus.BAD_REQUEST,
                                {"error": "destination is not a file"})
                return
            if not target.parent.is_dir():
                self._send_json(HTTPStatus.NOT_FOUND,
                                {"error": "destination folder does not exist"})
                return
            try:
                config.write_project_file(target, content)
            except OSError as e:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR,
                                {"error": f"write failed: {e}"})
                return
            self._send_json(HTTPStatus.OK,
                            {"path": rel, "size": target.stat().st_size})
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"not found", "text/plain")

    # ---- DELETE ----
    def do_DELETE(self):
        path = urlparse(self.path).path
        if self._refuse_cross_site():
            return
        if path == "/kb" or path.startswith("/kb/"):
            self._proxy_kb()
            return

        user = self._require_auth_api()
        if not user:
            return

        if self._team_api("DELETE", path):
            return

        if self._pool_api("DELETE", path, urlparse(self.path).query):
            return

        if self._project_kb_api("DELETE", path, parse_qs(urlparse(self.path).query)):
            return

        m = re.match(r"^/api/variables/([A-Za-z0-9_]{1,40})$", path)
        if m:
            try:
                config.delete_variable(m.group(1))
                prompts.apply()
            except (ValueError, OSError) as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, system_info())
            return

        m = re.match(r"^/api/hosts/([a-f0-9]{8})$", path)
        if m:
            try:
                hosts.remove_host(m.group(1))
            except ValueError as e:
                self._send_json(HTTPStatus.CONFLICT, {"error": str(e)})
                return
            self._send_json(HTTPStatus.OK, {"deleted": m.group(1)})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)$", path)
        if m:
            pid = m.group(1)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            ok, seat_note = delete_project_fully(pid)
            if not ok:
                self._send_json(HTTPStatus.CONFLICT, {"error": seat_note})
                return
            self._send_json(HTTPStatus.OK, {"deleted": pid, **({"pool": seat_note} if seat_note else {})})
            return

        m = re.match(r"^/api/groups/([a-z0-9_-]+)$", path)
        if m:
            gid = m.group(1)
            if not group_get(gid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            # ?leave=1: a participant's workspace, deleted in one step: leave its pool (the owner
            # is told), delete its seat projects with their local files, then the workspace
            if parse_qs(urlparse(self.path).query).get("leave") == ["1"]:
                try:
                    pools.leave_group(gid)
                except Exception as e:
                    self._send_json(HTTPStatus.BAD_GATEWAY, {"error": f"could not leave the pool: {e}"})
                    return
                if pools.join_of_group(gid):
                    with db() as c:
                        seats = [r[0] for r in c.execute(
                            "SELECT id FROM projects WHERE group_id=? AND pool_seat=1", (gid,))]
                    for spid in seats:
                        ok, why = delete_project_fully(spid)
                        if not ok:
                            self._send_json(HTTPStatus.CONFLICT, {"error": f"seat {spid}: {why}"})
                            return
            why = pools.group_delete_blocker(gid)
            if why:
                self._send_json(HTTPStatus.CONFLICT, {"error": why, "participant": True})
                return
            if pools.pool_enabled(gid):
                self._send_json(HTTPStatus.CONFLICT, {"error": "this workspace has an open pool: close the pool "
                                                      "first (Pool Settings), then delete it or the workspace",
                                                      "pool_open": True})
                return
            # Only ungroups member projects — folders/files are never touched. A closed pool is
            # deleted with it (its participants are told: pools.on_group_deleted).
            group_delete_db(gid)
            self._send_json(HTTPStatus.OK, {"deleted": gid})
            return

        m = re.match(r"^/api/secrets/([a-f0-9]+)$", path)
        if m:
            if not vault.delete_secret(m.group(1)):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "key not found"})
                return
            self._send_json(HTTPStatus.OK, {"deleted": m.group(1)})
            return

        m = re.match(r"^/api/projects/([a-z0-9_-]+)/terminal$", path)
        if m:
            pid = m.group(1)
            stop_terminal(pid)
            self._send_json(HTTPStatus.OK, {"stopped": pid})
            return

        m = re.match(r"^/uploads/([a-z0-9_-]+)/(.+)$", path)
        if m:
            pid, rel = m.group(1), m.group(2)
            if not project_get(pid):
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
                return
            target = resolve_upload_path(pid, rel)
            if not target or not target.exists():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            if target.is_file():
                target.unlink()
            else:
                shutil.rmtree(target)
            self._send_json(HTTPStatus.OK, {"deleted": target.name})
            return

        self._send_bytes(HTTPStatus.NOT_FOUND, b"not found", "text/plain")

    # ---- reverse proxy to ttyd ----
    def do_PATCH(self):
        path = urlparse(self.path).path
        if self._refuse_cross_site():
            return
        if path == "/kb" or path.startswith("/kb/"):
            self._proxy_kb()
            return
        self._send_json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"})

    # Headers passed through to and from the knowledgebase service (kb.py).
    KB_REQ_HEADERS = ("Content-Type", "Accept", "If-Match", "X-KB-UI")
    KB_RESP_HEADERS = ("Content-Type", "ETag", "Cache-Control", "Content-Security-Policy",
                       "X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy")

    def _proxy_kb(self):
        """The Knowledgebase web UI at /kb/, behind the Ork login.

        kb.py answers on loopback; Ork forwards the request with X-KB-Session, the signed-in
        user signed with the key it shares with the service (never the Ork cookie)."""
        import http.client
        u = urlparse(self.path)
        if config.NO_WEB_UI and not u.path.startswith("/kb/api/"):   # only the API is forwarded
            self._send_bytes(HTTPStatus.NOT_FOUND, NO_WEB_UI_TEXT, "text/plain; charset=utf-8")
            return
        user = self._current_user()
        if not user:
            if self.command == "GET" and not u.path.startswith("/kb/api/"):
                self._send_redirect("/")          # the login page
            else:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"error": "login required"})
            return
        if u.path == "/kb":
            self._send_redirect("/kb/")
            return
        n = int(self.headers.get("Content-Length") or 0)
        if n > kb.MAX_DOC + 64 * 1024:
            self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "request too large"})
            return
        body = self.rfile.read(n) if n else None
        headers = {k: self.headers[k] for k in self.KB_REQ_HEADERS if self.headers.get(k)}
        headers["X-KB-Session"] = kb.web_session(user)
        target = u.path[3:] + (f"?{u.query}" if u.query else "")
        conn = http.client.HTTPConnection("127.0.0.1", kb.KB_PORT, timeout=30)
        try:
            conn.request(self.command, target, body=body, headers=headers)
            r = conn.getresponse()
            data = r.read()
        except OSError:
            self._send_bytes(HTTPStatus.SERVICE_UNAVAILABLE,
                             b"The Knowledgebase is not running: start it from Settings -> Services.",
                             "text/plain; charset=utf-8")
            return
        finally:
            conn.close()
        self.send_response(r.status)
        for k in self.KB_RESP_HEADERS:
            v = r.getheader(k)
            if v:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # ---- Project KB: the chat's side panel, limited to the project's own section ----
    @staticmethod
    def _kb_section_path(slug, p):
        """A page path of `projects/<slug>/` (as kb.norm_path writes it), or ValueError.

        The path is taken literally: no percent-encoding (kb.norm_path would decode it a second
        time), no backslashes or leading slash; after normalising it must still lie in the section."""
        p = p if isinstance(p, str) else ""
        if not p or "%" in p or "\\" in p or "\x00" in p or p.startswith("/") or len(p) > 1024:
            raise ValueError("invalid page path")
        try:
            rel = kb.norm_path(p)
        except kb.KBError as e:
            raise ValueError(e.message)
        prefix = f"{kb.PROJECTS}/{slug}/"
        if not rel.startswith(prefix) or ".." in rel.split("/"):
            raise ValueError(f"only pages under {prefix} can be used here")
        return rel

    def _kb_call(self, method, target, body=None, if_match=None):
        """Call the knowledgebase service as the signed-in Ork user (commits by web:<user>).
        Returns (status, json) or None when the service does not answer."""
        import http.client
        headers = {"X-KB-Session": kb.web_session(self._current_user()), "X-KB-UI": "1",
                   "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if if_match:
            headers["If-Match"] = if_match
        conn = http.client.HTTPConnection("127.0.0.1", kb.KB_PORT, timeout=20)
        try:
            conn.request(method, target, body=data, headers=headers)
            r = conn.getresponse()
            raw = r.read()
        except OSError:
            return None
        finally:
            conn.close()
        try:
            out = json.loads(raw or b"{}")
        except ValueError:
            out = {"error": raw.decode("utf-8", "replace")[:300]}
        return r.status, out if isinstance(out, dict) else {"error": "unexpected answer"}

    def _project_kb_api(self, method, path, qs):
        """GET /api/projects/<slug>/kb (pages of the section), GET|PUT|DELETE
        /api/projects/<slug>/kb/page (?path= / JSON {path, content, base}). True when handled."""
        m = re.match(r"^/api/projects/([a-z0-9_-]+)/kb(/page)?$", path)
        if not m:
            return False
        slug, page = m.group(1), bool(m.group(2))
        nocache = [("Cache-Control", "no-store")]
        if not project_get(slug) or not kb.SLUG_RE.match(slug):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "project not found"})
            return True
        if project_get(slug).get("pool_seat"):
            self._send_json(HTTPStatus.FORBIDDEN, {"error": "pool seats have no knowledgebase"})
            return True
        if (method != "GET" and not page) or method not in ("GET", "PUT", "DELETE"):
            self._send_json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"})
            return True
        prefix = f"{kb.PROJECTS}/{slug}/"
        body = {}
        if method == "PUT":
            n = int(self.headers.get("Content-Length") or 0)
            if n > 2 * kb.MAX_DOC + 64 * 1024:
                self._send_json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "page too large"})
                return True
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            except (ValueError, UnicodeDecodeError):
                body = None
            if not isinstance(body, dict) or not isinstance(body.get("content"), str):
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "JSON {path, content} required"})
                return True
        if page:
            raw = body.get("path") if method == "PUT" else (qs.get("path") or [""])[-1]
            try:
                rel = self._kb_section_path(slug, raw)
            except ValueError as e:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(e)})
                return True
            target = "/api/doc/" + quote(rel, safe="/")
        if not page:
            res = self._kb_call("GET", "/api/tree?prefix=" + quote(prefix.rstrip("/"), safe="/"))
        elif method == "GET":
            res = self._kb_call("GET", target + "?meta=1")
        elif method == "PUT":
            base = body.get("base")
            res = self._kb_call("PUT", target, {"content": body["content"],
                                                **({"base": base} if isinstance(base, str) else {})})
        else:
            base = (qs.get("base") or [""])[-1]
            res = self._kb_call("DELETE", target, if_match=base or None)
        if res is None:
            st = kb.status()
            off = st.get("installed") and not st.get("enabled")
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {
                "error": "The Knowledgebase is turned off (Settings → Services)." if off else
                         "The Knowledgebase is not running (Settings → Services).",
                "kb_down": True}, extra_headers=nocache)
            return True
        status, d = res
        if status >= 400:
            out = {"error": d.get("error") or f"knowledgebase error {status}"}
            if "etag" in d:
                out["etag"] = d["etag"]
            self._send_json(status, out, extra_headers=nocache)
            return True
        if not page:
            docs = [x for x in d.get("docs", []) if str(x.get("path", "")).startswith(prefix)]
            self._send_json(HTTPStatus.OK, {"prefix": prefix, "docs": docs}, extra_headers=nocache)
        elif method == "GET":
            keep = ("path", "title", "etag", "updated", "author", "content", "links", "broken", "backlinks")
            self._send_json(HTTPStatus.OK, {k: d[k] for k in keep if k in d}, extra_headers=nocache)
        elif method == "PUT":
            keep = ("path", "title", "etag", "updated", "author", "changed", "created")
            self._send_json(status, {k: d[k] for k in keep if k in d}, extra_headers=nocache)
        else:
            self._send_json(HTTPStatus.OK, {"ok": True, "path": rel}, extra_headers=nocache)
        return True

    def _serve_provisioning_page(self, slug):
        """Shown in the chat's place while a remote project is set up; it reloads (and so
        connects to the chat) as soon as the setup ends."""
        try:
            page = (BASE_DIR / "assets" / "term-provisioning.html").read_text(encoding="utf-8")
        except OSError:
            page = "<p>Provisioning… reload in a moment.</p>"
        page = page.replace("__SLUG__", json.dumps(slug))
        self._send_bytes(HTTPStatus.OK, page.encode(), "text/html; charset=utf-8",
                         extra_headers=[("Cache-Control", "no-store")])

    def _serve_terminal_page(self, port, slug):
        """ttyd's page with Ork's clipboard script added (copy of tmux selections)."""
        import http.client
        _p, sock, auth = terminal_target(slug)
        if sock:
            conn = _UnixHTTPConnection(sock, timeout=10)
        else:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        hdrs = {"Accept-Encoding": "identity"}
        if auth:
            hdrs["Authorization"] = auth
        try:
            conn.request("GET", f"/terminal/{slug}/", headers=hdrs)
            r = conn.getresponse()
            page = r.read()
        except OSError as e:
            self._send_bytes(HTTPStatus.BAD_GATEWAY, f"upstream unreachable: {e}".encode(), "text/plain")
            return
        finally:
            conn.close()
        if r.status != 200 or r.getheader("Content-Encoding"):
            self._send_bytes(r.status, page, r.getheader("Content-Type") or "text/html")
            return
        try:
            script = (BASE_DIR / "assets" / "term-clipboard.js").read_bytes()
            page = page.replace(b"</body>", b"<script>" + script + b"</script></body>", 1)
        except OSError:
            pass
        try:     # before ttyd's own script, which opens the WebSocket as soon as it runs
            script = (BASE_DIR / "assets" / "term-reconnect.js").read_bytes()
            cfg = json.dumps(chat_reconnect_settings()).encode()
            page = page.replace(b"<head>", b"<head><script>window.ORK_RECONNECT=" + cfg + b";</script><script>"
                                + script + b"</script>", 1)
        except OSError:
            pass
        self._send_bytes(HTTPStatus.OK, page, "text/html; charset=utf-8",
                         extra_headers=[("Cache-Control", "no-store")])

    def _proxy_to_ttyd(self, port: int, slug=None):
        """Raw bidirectional TCP forwarding to ttyd, including WebSocket upgrade.

        The HTTP BaseHTTPRequestHandler has already parsed request line + headers.
        We reconstruct them (rewriting Host) and let ttyd handle its own base-path.
        After forwarding the initial request, we pump bytes in both directions until
        either side closes.
        """
        _p, sock, auth = terminal_target(slug) if slug else (port, None, None)
        try:
            if sock:
                upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                upstream.settimeout(5)
                upstream.connect(sock)
                upstream.settimeout(None)
            else:
                upstream = socket.create_connection(("127.0.0.1", port), timeout=5)
        except (OSError, socket.timeout) as e:
            self._send_bytes(HTTPStatus.BAD_GATEWAY,
                             f"upstream unreachable: {e}".encode(), "text/plain")
            return

        try:
            ws = self.headers.get("Upgrade", "").lower() == "websocket"
            lines = [f"{self.command} {self.path} HTTP/1.1"]
            for k, v in self.headers.items():
                if k.lower() == "host":
                    v = f"127.0.0.1:{port}"
                elif not ws and k.lower() in ("connection", "keep-alive"):
                    continue
                elif k.lower() in ("authorization", "cookie"):
                    continue        # the browser's own never reach ttyd; Ork's credential is added below
                lines.append(f"{k}: {v}")
            if "Host" not in self.headers:
                lines.append(f"Host: 127.0.0.1:{port}")
            if auth:
                lines.append(f"Authorization: {auth}")
            if not ws:
                # One request per connection: the bytes are pumped raw until a side closes, so a
                # browser reusing a kept-alive connection would send its next requests (Ork's API)
                # to ttyd. ttyd closes after this response and so does the browser's connection.
                lines.append("Connection: close")
            request_bytes = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")
            upstream.sendall(request_bytes)

            # forward request body if present (non-WS POSTs)
            cl = int(self.headers.get("Content-Length", "0") or 0)
            remaining = cl
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    break
                upstream.sendall(chunk)
                remaining -= len(chunk)

            self._pump(upstream)
        finally:
            try:
                upstream.close()
            except Exception:
                pass
            self.close_connection = True

    def _pump(self, upstream: socket.socket):
        downstream = self.connection
        downstream.setblocking(True)
        upstream.setblocking(True)
        sel = selectors.DefaultSelector()
        sel.register(downstream, selectors.EVENT_READ, "down")
        sel.register(upstream, selectors.EVENT_READ, "up")
        try:
            while True:
                events = sel.select(timeout=3600)
                if not events:
                    break
                done = False
                for key, _ in events:
                    try:
                        data = key.fileobj.recv(65536)
                    except (OSError, ConnectionResetError):
                        done = True
                        break
                    if not data:
                        done = True
                        break
                    peer = upstream if key.data == "down" else downstream
                    try:
                        peer.sendall(data)
                    except (OSError, BrokenPipeError):
                        done = True
                        break
                if done:
                    break
        finally:
            try:
                sel.close()
            except Exception:
                pass


# ---------- main ----------

def system_info():
    """Settings → Prompts → Variables and constants, header quick links, paths in hints."""
    return {"settings": config.effective(), "variables": config.table(),
            "version": updates.current_version(), "hostname": config.host_info()["hostname"],
            "paths": {"ork_home": str(config.CODE_DIR), "uploads": str(config.UPLOAD_DIR)},
            "kb": kb.status(),
            "run": {"mode": config.RUN_MODE, "service_user": config.SERVICE_USER,
                    "harness_user": config.HARNESS_USER or config.SERVICE_USER,
                    "root": config.IS_ROOT, "label": config.run_label()},
            "features": config.features()}


def _startup_update_check():
    """Ask for new releases at every start (unless checks are off), and say so in the log."""
    if not updates.check_every():
        return
    s = updates.check()
    if s["error"]:
        print(f"Update check failed: {s['error']}", flush=True)
    elif s["available"]:
        print(updates.message(s), flush=True)


def _kb_sync_resources():
    """Resource pages of the knowledgebase from the vault, once the service answers."""
    for _ in range(20):
        try:
            r = kb.sync_resources()
            if r != "inactive":
                print(f"Knowledgebase resources: {r}", flush=True)
                if r == "ok":
                    prompts.apply()   # the vault table points to the pages now
                return
        except OSError:
            pass
        time.sleep(1.5)


def main():
    db_init()
    ensure_first_workspace()
    config.write_snapshot()          # the chat side reads settings and the port from it
    hosts.init()
    vault.init()
    twofa.init()
    teams.init_db()
    teams.bind(sys.modules[__name__])
    pools.init_db()
    pools.bind(sys.modules[__name__])
    try:        # joins made before workspaces per pool
        pools.migrate_joins()
    except Exception as e:      # noqa: BLE001
        print(f"Warn: pools: workspaces of the pools joined: {e}", file=sys.stderr, flush=True)
    bootstrap_auth()
    for p in project_list_db():      # a vault token per project (projects made before it existed)
        if project_dir(p["id"]).is_dir():
            _vault_token(p["id"])
    if not os.environ.get("ORK_NO_SCHEDULER"):   # the live server, not a test instance
        config.record_runtime()
        try:   # host facts and settings may have changed (new server, new paths)
            prompts.apply()
        except Exception as e:
            print(f"Warn: cannot apply prompts: {e}", file=sys.stderr, flush=True)
        try:   # knowledgebase: a token per project, the service installed (on by default)
            kb.ensure_all()
            print(f"Knowledgebase unit: {kb.ensure_unit()}", flush=True)
            threading.Thread(target=_kb_sync_resources, daemon=True).start()
        except Exception as e:
            print(f"Warn: knowledgebase: {e}", file=sys.stderr, flush=True)

    atexit.register(shutdown_all_terminals)
    signal.signal(signal.SIGTERM, lambda *a: (shutdown_all_terminals(), sys.exit(0)))
    print(f"Ork {updates.current_version() or '(no VERSION file)'} — {config.run_label()}", flush=True)
    note = updates.message()
    if note:
        print(note, flush=True)
    if not os.environ.get("ORK_NO_SCHEDULER"):  # set for test instances
        threading.Thread(target=scheduler_loop, name="scheduler", daemon=True).start()
        threading.Thread(target=_startup_update_check, name="update-check", daemon=True).start()

    if not os.environ.get("ORK_NO_TEAMS"):   # deliveries between team chats (test instances too)
        teams.start()
    if not os.environ.get("ORK_NO_POOLS"):   # pools: sync with the owners, tasks into seat chats
        pools.start()

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"Serving on http://{HOST}:{PORT}  "
          f"(db={DB_FILE}, uploads={UPLOAD_DIR}"
          f"{', no web UI' if config.NO_WEB_UI else ''})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.", flush=True)
    finally:
        server.server_close()
        shutdown_all_terminals()


def cli_user(argv):
    """server.py adduser|passwd USER: create a user or set a password (asked on the terminal,
    or read from stdin when it is not a terminal)."""
    import getpass
    if len(argv) != 2 or not re.fullmatch(r"[A-Za-z0-9._@-]{1,64}", argv[1]):
        sys.exit("usage: server.py adduser|passwd USER")
    cmd, user = argv
    db_init()
    with db() as c:
        exists = c.execute("SELECT 1 FROM users WHERE username=?", (user,)).fetchone()
    if cmd == "adduser" and exists:
        sys.exit(f"user {user} already exists (use passwd)")
    if cmd == "passwd" and not exists:
        sys.exit(f"no such user: {user}")
    if sys.stdin.isatty():
        pw = getpass.getpass("Password: ")
        if pw != getpass.getpass("Repeat: "):
            sys.exit("the passwords do not match")
    else:
        pw = sys.stdin.readline().rstrip("\n")
    if len(pw) < 10:
        sys.exit("the password needs at least 10 characters")
    salt = secrets.token_bytes(16)
    with db() as c:
        c.execute("INSERT INTO users(username, salt, password_hash, created_at) VALUES(?,?,?,?) "
                  "ON CONFLICT(username) DO UPDATE SET salt=excluded.salt, "
                  "password_hash=excluded.password_hash",
                  (user, salt.hex(), hash_password(pw, salt), now_iso()))
    print(f"{'created' if cmd == 'adduser' else 'password changed for'} {user}")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("adduser", "passwd"):
        cli_user(sys.argv[1:])
    else:
        main()
