#!/usr/bin/env python3
"""Ork configuration: paths, host facts and the variables of Settings → Prompts.

Nothing host-specific is hard-coded elsewhere: modules import these values, prompts use the
placeholders from placeholders(), and ork-chat.sh reads `config.py shell`.

Paths   ORK_HOME (env, default: this folder), UPLOAD_DIR, DB_FILE, USER_HOME, CLAUDE_HOME
        (env CLAUDE_CONFIG_DIR, default ~/.claude), CLAUDE_BIN (env ORK_CLAUDE_BIN, else
        `claude` on PATH, else ~/.local/bin/claude), PORT (env ORK_PORT, default 8888).
Backup folders are part of the backup config (backup.py), not of these settings.
Settings stored as JSON in the `settings` table of ork.db (key "ork_config"); a missing or
empty value means "automatic" (derived from the host). User-defined variables live under
"custom" in the same JSON: {key: {"value": str, "desc": str}}.

Settings → Prompts → "Variables and constants" shows three kinds, all usable as {key} in
the prompts: constants (detected, read-only), Ork's variables (editable, empty = automatic)
and custom variables (added by the user).

CLI:  config.py shell   # export lines for ork-chat.sh
      config.py show    # effective configuration (JSON)
"""
import json
import os
import pwd
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

# CODE_DIR: where Ork's files are. ORK_HOME: where its data lives (database, projects,
# knowledgebase, logs); by default the same folder.
CODE_DIR = Path(__file__).resolve().parent
ORK_HOME = Path(os.environ.get("ORK_HOME") or CODE_DIR)
# Name of this installation. It prefixes the systemd units, the tmux socket and the default
# vault key path, so several installations can run on one host (e.g. "ork" and "ork2").
INSTANCE = os.environ.get("ORK_INSTANCE", "ork")
UPLOAD_DIR = ORK_HOME / "uploads"
DB_FILE = ORK_HOME / "ork.db"
PORT = int(os.environ.get("ORK_PORT", "8888"))
# Knowledgebase service (kb.py): its own port, on loopback and the tailnet address.
KB_PORT = int(os.environ.get("ORK_KB_PORT", "19700"))
# Headless: no web UI pages (Ork's and the knowledgebase's); the HTTP API is unchanged.
NO_WEB_UI = os.environ.get("ORK_NO_WEB_UI", "").strip().lower() in ("1", "true", "yes", "on")
USER_HOME = Path(os.environ.get("HOME") or Path.home())

# ---------- run mode ----------
# "root": Ork, its chats and apps run as root (the original model, `install.sh --run-as-root`).
# "user": Ork runs as an unprivileged service user (owns ork.db, the vault key and the code);
#         chats, harnesses and project apps run as a second user, HARNESS_USER, that cannot
#         read them. Ork drives the chats through a tmux socket shared with it and runs
#         harness-side commands with `sudo -u HARNESS_USER` (one downward sudoers rule).
RUN_MODE = "user" if os.environ.get("ORK_RUN_MODE", "").strip().lower() == "user" else "root"
USER_MODE = RUN_MODE == "user"
HARNESS_USER = (os.environ.get("ORK_HARNESS_USER") or f"{INSTANCE}-harness") if USER_MODE else ""
RUN_DIR = ORK_HOME / "run"          # what the chat side may read: settings snapshot, launch files
SETTINGS_SNAPSHOT = RUN_DIR / "settings.json"
TMUX_DIR = RUN_DIR / "tmux"         # user mode: the chats' tmux socket (harness user, group shared)
# Pool seats (pools.py): projects that work for another Ork. They live outside uploads/ and, in
# user mode, run as a third user that cannot read the other projects (install.sh creates it).
SEATS_DIR = ORK_HOME / "seats"               # <slug>/: the seat folders (Ork : seat group, 2770)
SEAT_TMUX_DIR = RUN_DIR / "tmux-seat"        # the seat chats' own tmux server (seat : Ork, 2770)
SEAT_RUN_DIR = RUN_DIR / "seat"              # launch files + locked harness settings (Ork : seat, 2750)
SEAT_GIT_DIR = ORK_HOME / "pools" / "seat-git"   # Ork's own git repos of the seat folders (autosave)
SEAT_HELPER = os.environ.get("ORK_SEAT_HELPER") or "/usr/local/sbin/ork-seat-chat"


def _pw(name):
    try:
        return pwd.getpwnam(name) if name else None
    except KeyError:
        return None


_hp = _pw(HARNESS_USER) if USER_MODE else None
HARNESS_UID = _hp.pw_uid if _hp else None
# HOME of the harnesses (logins, settings, runtimes): the harness user's home in user mode.
HARNESS_HOME = Path(_hp.pw_dir) if _hp else USER_HOME
IS_HARNESS = USER_MODE and HARNESS_UID is not None and os.geteuid() == HARNESS_UID
SERVICE_USER = pwd.getpwuid(os.geteuid()).pw_name if not IS_HARNESS else ""


SEAT_USER = (os.environ.get("ORK_SEAT_USER") or f"{INSTANCE}-seat") if USER_MODE else ""
_sp = _pw(SEAT_USER) if USER_MODE else None
SEAT_UID = _sp.pw_uid if _sp else None
SEAT_HOME = Path(_sp.pw_dir) if _sp else None
# Tests only: seats run as Ork's own user (in SEATS_DIR, on their own tmux socket) without the seat
# user, so the end-to-end test works on a machine where no users may be created.
TEST_SEATS = os.environ.get("ORK_POOLS_TEST_SEATS", os.environ.get("ORK_POOLS_ALLOW_ROOT_SEATS", "")
                            ).strip().lower() in ("1", "true", "yes", "on")
SEAT_REFUSED = ("pool seats need Ork in user mode with the seat user: re-run install.sh "
                "(it creates the user {u})")


def seats_mode():
    """How agent seats run here: "user" (the seat user, through the root-owned helper), "test"
    (ORK_POOLS_TEST_SEATS=1: as Ork's own user) or None (refused: root mode or no seat user)."""
    if USER_MODE and SEAT_UID is not None and os.path.exists(SEAT_HELPER):
        return "user"
    if TEST_SEATS:
        return "test"
    return None


def seat_refusal():
    return SEAT_REFUSED.format(u=SEAT_USER or f"{INSTANCE}-seat")


# ---------- what this installation can do ----------
# The same code runs under install.sh (systemd; root, or Ork's user + the harness user) and in
# other packagings, such as a container with no systemd, no root and no sudo. The text the user
# and the agents read (default knowledgebase pages, shared context, web UI, log) describes only
# what works here: see features() and the <!-- if NAME --> blocks of render().
IS_ROOT = os.geteuid() == 0
HAS_SYSTEMD = Path("/run/systemd/system").is_dir()
ROOT_HELPER = os.environ.get("ORK_ROOT_HELPER") or "/usr/local/sbin/ork-root-chat"


def features():
    """{name: bool} of what this installation offers. Names used in templates:
      root-chats   a project's chat can be switched to root (user mode + the root-owned helper)
      apps         project apps and scheduled jobs (appctl: systemd units)
      chat-limits  each chat runs in a systemd scope with a memory limit
      root         Ork itself runs as root (`install.sh --run-as-root`), its chats too
      user-mode    Ork's user + the harness user (`install.sh`, the default)
      single-user  one user runs Ork and the chats, root or not (--run-as-root, containers)"""
    return {"root-chats": USER_MODE and HAS_SYSTEMD and os.path.exists(ROOT_HELPER),
            "apps": HAS_SYSTEMD,
            "chat-limits": HAS_SYSTEMD,
            "root": IS_ROOT and not USER_MODE,
            "user-mode": USER_MODE,
            "single-user": not USER_MODE}


def run_label():
    """Who runs what, for the log and the web UI."""
    if USER_MODE:
        return f"runs as {SERVICE_USER}, chats and apps as {HARNESS_USER}"
    if IS_ROOT:
        return "runs as root (chats and apps too)"
    return (f"runs as {SERVICE_USER or 'uid ' + str(os.geteuid())} without root, "
            + ("chats and apps too" if HAS_SYSTEMD else "chats too; no systemd: no project apps"))


_IF_COND = r"<!-- if (!?[a-z][a-z-]*(?: !?[a-z][a-z-]*)*) -->"
# a block whose markers stand on lines of their own (the marker lines go too), or one inside a line
_IF_LINES_RE = re.compile(r"^" + _IF_COND + r"[ \t]*\n(.*?)^<!-- endif -->[ \t]*(?:\n|\Z)", re.S | re.M)
_IF_INLINE_RE = re.compile(_IF_COND + r"(.*?)<!-- endif -->", re.S)


def keep_features(text, feats=None):
    """Keep or drop the <!-- if NAME --> … <!-- endif --> blocks by this installation's features:
    `!NAME` for the opposite, several names (`<!-- if single-user !root -->`) when all must hold.
    Blocks do not nest. An unknown NAME counts as true, so a typo in a customised prompt hides
    nothing."""
    if "<!-- if " not in text:
        return text
    feats = features() if feats is None else feats

    def holds(cond):
        name = cond.lstrip("!")
        return name not in feats or bool(feats[name]) != cond.startswith("!")
    def one(m):
        return m.group(2) if all(holds(c) for c in m.group(1).split()) else ""
    return _IF_INLINE_RE.sub(one, _IF_LINES_RE.sub(one, text))


def seat_helper(*args, input=None, timeout=60):
    """Run the root-owned seat helper as the seat user (sudoers: Ork -> seat user, that helper only)."""
    return subprocess.run(["sudo", "-n", "-u", SEAT_USER, "--", SEAT_HELPER, INSTANCE, *args],
                          input=input, capture_output=True, text=True, timeout=timeout)


def is_seat(slug):
    """True for a pool seat project (from the database: a folder name proves nothing)."""
    try:
        with sqlite3.connect(DB_FILE) as c:
            r = c.execute("SELECT COALESCE(pool_seat, 0) FROM projects WHERE id=?", (slug,)).fetchone()
        return bool(r and r[0])
    except sqlite3.Error:
        return False


def project_base(slug):
    """The folder that holds a project's folder: SEATS_DIR for a pool seat, else UPLOAD_DIR."""
    return SEATS_DIR if is_seat(slug) else UPLOAD_DIR


def project_dir(slug):
    return project_base(slug) / slug


def unit(kind):
    """Name of a systemd unit of this installation, e.g. unit("kb") -> "ork-kb"."""
    return f"{INSTANCE}-{kind}"

# CLAUDE_CONFIG_DIR of Ork's own environment applies to its harness only when both are one user.
_ccd = os.environ.get("CLAUDE_CONFIG_DIR") if (IS_HARNESS or not USER_MODE) else ""
CLAUDE_HOME = Path(_ccd) if _ccd else HARNESS_HOME / ".claude"
CLAUDE_JSON = HARNESS_HOME / ".claude.json"
CLAUDE_PROJECTS_DIR = CLAUDE_HOME / "projects"


def _claude_bin():
    env = os.environ.get("ORK_CLAUDE_BIN")
    if env:
        return env
    local = HARNESS_HOME / ".local" / "bin" / "claude"
    try:
        if local.exists():
            return str(local)
    except OSError:                  # Ork's user may not see inside the harness user's HOME
        return str(local)
    return shutil.which("claude") or str(local)


CLAUDE_BIN = _claude_bin()
# PATH for app units and chats: the harness user's local bin first (claude, pipx tools…).
SERVICE_PATH = f"{HARNESS_HOME}/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


def harness_env():
    """Environment of commands run as the harness user (no secrets, no ORK_VAULT_KEY)."""
    env = {"HOME": str(HARNESS_HOME), "PATH": SERVICE_PATH, "LANG": os.environ.get("LANG") or "C.UTF-8",
           "ORK_RUN_MODE": RUN_MODE, "ORK_INSTANCE": INSTANCE, "ORK_HOME": str(ORK_HOME),
           "ORK_PORT": str(PORT), "ORK_KB_PORT": str(KB_PORT)}
    if USER_MODE:
        env.update({"ORK_HARNESS_USER": HARNESS_USER, "USER": HARNESS_USER, "LOGNAME": HARNESS_USER,
                    "XDG_RUNTIME_DIR": f"/run/user/{HARNESS_UID}",
                    "DBUS_SESSION_BUS_ADDRESS": f"unix:path=/run/user/{HARNESS_UID}/bus"})
    return env


def as_harness(argv, env=None):
    """argv run as the harness user (user mode, from Ork); unchanged otherwise."""
    if not USER_MODE or IS_HARNESS:
        return list(argv)
    if HARNESS_UID is None:
        raise RuntimeError(f"user {HARNESS_USER} does not exist (run install.sh)")
    e = {**harness_env(), **(env or {})}
    # umask 002: what the harness user creates in the projects stays writable by Ork (group)
    return ["sudo", "-n", "-u", HARNESS_USER, "--", "/usr/bin/env", "-i",
            *[f"{k}={v}" for k, v in e.items()], "/bin/sh", "-c", 'umask 002; exec "$@"', "sh", *argv]


def systemctl_cmd(manager="service"):
    """systemctl for Ork's own units ("service") or for the chats and apps ("harness")."""
    if not USER_MODE:
        return ["systemctl"]
    return as_harness(["systemctl", "--user"]) if manager == "harness" else ["systemctl", "--user"]


def setenv_args():
    """--setenv arguments that give a transient service Ork's own settings (ORK_*): unlike a scope,
    a service starts from its manager's environment, not from Ork's."""
    return [f"--setenv={k}={v}" for k, v in sorted(os.environ.items())
            if k.startswith("ORK_") and "\n" not in v and len(v) < 1000]


def systemd_run_cmd(manager="service"):
    if not USER_MODE:
        return ["systemd-run"]
    return as_harness(["systemd-run", "--user"]) if manager == "harness" else ["systemd-run", "--user"]


def unit_dir(manager="service"):
    if not USER_MODE:
        return Path("/etc/systemd/system")
    return (HARNESS_HOME if manager == "harness" else USER_HOME) / ".config" / "systemd" / "user"


def run_harness(argv, input=None, timeout=60, check=False):
    """Run argv as the harness user and capture its output (text)."""
    return subprocess.run(as_harness(argv), input=input, capture_output=True, text=True,
                          timeout=timeout, check=check)


def write_harness_file(path, text, mode="640"):
    """Write a file in the harness user's home. In user mode it is written by that user: Ork
    never writes into folders the harnesses control (a planted symlink would redirect it)."""
    path = Path(path)
    if not USER_MODE or IS_HARNESS:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return
    script = ('set -e; umask 027; mkdir -p "$(dirname "$1")"; t="$1.ork-tmp.$$"; cat > "$t"; '
              'chmod "$2" "$t"; mv -f "$t" "$1"')
    r = run_harness(["/bin/sh", "-c", script, "sh", str(path), mode], input=text, timeout=30)
    if r.returncode != 0:
        raise OSError(f"cannot write {path} as {HARNESS_USER}: {(r.stderr or '').strip()}")


def under(path, root):
    try:
        Path(os.path.abspath(path)).relative_to(os.path.abspath(root))
        return True
    except ValueError:
        return False


def write_project_file(path, text, append=False, mode=0o664):
    """Write a file inside a project folder (which a chat controls: the harness user, or the seat
    user for a pool seat). The folder must be inside UPLOAD_DIR or SEATS_DIR and every component
    below it is opened without following symlinks (safefs): a planted link never redirects Ork."""
    import safefs
    path = Path(os.path.abspath(path))
    for base in (UPLOAD_DIR, SEATS_DIR):
        if under(path, base) and path != Path(os.path.abspath(base)):
            rel = path.relative_to(os.path.abspath(base))
            safefs.write_path(base, rel, text, mode=mode, how="append" if append else "replace")
            return
    if USER_MODE:
        raise OSError(f"{path}: outside the projects folder")
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, mode)
    with os.fdopen(fd, "a" if append else "w", encoding="utf-8") as f:
        f.write(text)


SETTINGS_KEY = "ork_config"
# key -> (label, kind). Empty/missing = automatic.
FIELDS = {
    "public_url":       "Public URL of Ork (e.g. https://ork.example.com)",
    "timezone":         "Timezone for backup times and names (e.g. Europe/London)",
    "chat_memory_high": "Chat memory: throttling threshold (e.g. 1536M)",
    "chat_memory_max":  "Chat memory: hard limit (e.g. 2304M)",
    "app_memory":       "Default memory of the apps installed with appctl (e.g. 600M)",
    "quick_links":      "Header quick links: [{label, url, title}]",
    "kb_url":           "Address of the Knowledgebase (e.g. http://100.64.0.1:19700)",
}


# ---------- host facts ----------

def host_ram_bytes():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    except OSError:
        pass
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError):
        return 0


def system_timezone():
    tz = os.environ.get("TZ")
    if tz:
        return tz.lstrip(":")
    try:
        t = Path("/etc/timezone").read_text().strip()
        if t:
            return t
    except OSError:
        pass
    try:
        link = os.readlink("/etc/localtime")
        if "zoneinfo/" in link:
            return link.split("zoneinfo/", 1)[1]
    except OSError:
        pass
    return "UTC"


def tailnet_ip():
    """IPv4 address of this host on the tailnet (Tailscale), or "" when there is none."""
    import subprocess
    try:
        r = subprocess.run(["ip", "-4", "-o", "addr", "show", "dev", "tailscale0"],
                           capture_output=True, text=True, timeout=3)
        for tok in r.stdout.split():
            if tok.count(".") == 3 and "/" in tok:
                return tok.split("/", 1)[0]
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def human(n, unit="B"):
    f = float(n)
    for u in ("", "K", "M", "G", "T"):
        if f < 1024 or u == "T":
            return (f"{f:.1f}" if u in ("G", "T") else f"{f:.0f}") + f" {u}{unit}"
        f /= 1024


def host_info():
    ram = host_ram_bytes()
    try:
        du = shutil.disk_usage(ORK_HOME)
        disk_total, disk_free = du.total, du.free
    except OSError:
        disk_total = disk_free = 0
    os_name = ""
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                os_name = line.split("=", 1)[1].strip('"')
    except OSError:
        pass
    return {"ram": ram, "ram_h": human(ram), "cpus": os.cpu_count() or 1,
            "disk_total": disk_total, "disk_total_h": human(disk_total),
            "disk_free": disk_free, "disk_free_h": human(disk_free),
            "os": os_name, "hostname": os.uname().nodename,
            "timezone": system_timezone()}


def _mb(fraction, step=64, floor=256):
    """A fraction of the RAM as a systemd size string, rounded down to `step` MB."""
    mb = int(host_ram_bytes() / 1024 / 1024 * fraction) // step * step
    return f"{max(mb, floor)}M"


def auto_values():
    return {
        "public_url": f"http://127.0.0.1:{live_port()}",
        "timezone": system_timezone(),
        "chat_memory_high": _mb(0.40),
        "chat_memory_max": _mb(0.60),
        "app_memory": _mb(0.16, step=50),
        "quick_links": [],
        "kb_url": f"http://{tailnet_ip() or '127.0.0.1'}:{KB_PORT}",
    }


# ---------- settings ----------

def _db_readable():
    return os.access(DB_FILE, os.R_OK)


def _snapshot():
    try:
        return json.loads(SETTINGS_SNAPSHOT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def stored():
    if not _db_readable():           # the chat side in user mode: Ork's non-secret snapshot
        data = _snapshot().get("settings") or {}
        return data if isinstance(data, dict) else {}
    try:
        with sqlite3.connect(DB_FILE, timeout=5) as c:
            r = c.execute("SELECT value FROM settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
        data = json.loads(r[0]) if r else {}
        return data if isinstance(data, dict) else {}
    except (sqlite3.Error, ValueError, TypeError):
        return {}


def write_snapshot():
    """Settings (no secrets: URLs, sizes, prompt variables) and the live port, readable by the
    chat side, which cannot open ork.db in user mode. Written by Ork at start and on changes."""
    try:
        RUN_DIR.mkdir(exist_ok=True)
        data = {"settings": stored(), "port": live_port()}
        tmp = SETTINGS_SNAPSHOT.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o640)
        os.replace(tmp, SETTINGS_SNAPSHOT)
    except OSError as e:
        print(f"Warn: settings snapshot: {e}", file=sys.stderr, flush=True)


def get(key):
    v = stored().get(key)
    return v if v not in (None, "", []) else auto_values()[key]


def effective():
    s, auto = stored(), auto_values()
    return {k: (s.get(k) if s.get(k) not in (None, "", []) else auto[k]) for k in FIELDS}


def _valid_size(v):
    import re
    return bool(re.fullmatch(r"\d+[KMG]", v))


def validate(data):
    """Clean a settings dict from the UI; raises ValueError."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    out = {}
    for k in FIELDS:
        if k not in data:
            continue
        v = data[k]
        if k == "quick_links":
            if v in (None, ""):
                v = []
            if not isinstance(v, list):
                raise ValueError(f"{k}: a list is required")
            clean = []
            for item in v:
                if not isinstance(item, dict):
                    raise ValueError(f"{k}: invalid entry")
                url = str(item.get("url", "")).strip()
                if not (url.startswith("/") or url.startswith("https://")
                        or url.startswith("http://")) or url.startswith("//"):
                    raise ValueError(f"Invalid link: {url!r}")
                label = str(item.get("label", "")).strip()[:40]
                if not label:
                    raise ValueError("Every quick link needs a name")
                clean.append({"label": label, "url": url,
                              "title": str(item.get("title", "")).strip()[:120]})
            out[k] = clean
            continue
        v = "" if v is None else str(v).strip()
        if not v:
            out[k] = ""
        elif k in ("public_url", "kb_url"):
            if not (v.startswith("http://") or v.startswith("https://")):
                raise ValueError("The URL must start with http:// or https://")
            out[k] = v.rstrip("/")
        elif k == "timezone":
            try:
                ZoneInfo(v)
            except (ZoneInfoNotFoundError, ValueError):
                raise ValueError(f"Unknown timezone: {v}")
            out[k] = v
        else:
            v = v.upper()
            if not _valid_size(v):
                raise ValueError(f"{k}: use a number with K, M or G (e.g. 1536M)")
            out[k] = v
    return out


def save(data):
    current = stored()
    merged = {**current, **validate(data)}
    merged = {k: v for k, v in merged.items() if k in FIELDS and v not in (None, "", [])}
    if current.get("custom"):
        merged["custom"] = current["custom"]
    _write(merged)
    return merged


# ---------- runtime facts recorded by the live server ----------

RUNTIME_KEY = "ork_runtime"


def record_runtime():
    """Called by the live server at startup (not by test instances): processes started
    from a chat may carry a stale ORK_PORT, the database has the real one."""
    with sqlite3.connect(DB_FILE, timeout=5) as c:
        c.execute("INSERT INTO settings(key, value) VALUES(?, ?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (RUNTIME_KEY, json.dumps({"port": PORT})))
    write_snapshot()


def live_port():
    if not _db_readable():
        try:
            return int(_snapshot().get("port") or PORT)
        except (TypeError, ValueError):
            return PORT
    try:
        with sqlite3.connect(DB_FILE, timeout=5) as c:
            r = c.execute("SELECT value FROM settings WHERE key=?", (RUNTIME_KEY,)).fetchone()
        return int(json.loads(r[0])["port"]) if r else PORT
    except (sqlite3.Error, ValueError, KeyError, TypeError):
        return PORT


# ---------- variables and constants (prompt placeholders) ----------

# Ork's variables: placeholder key -> (settings field, description). quick_links is a list
# shown in the header, not a placeholder.
VARIABLES = {
    "ork_url":          ("public_url", "Public URL of Ork, as reached from the browser "
                                       "(e.g. https://ork.example.com). Empty = the internal "
                                       "address."),
    "timezone":         ("timezone", "Timezone for backup times and snapshot names "
                                     "(e.g. Europe/London). Empty = the system timezone."),
    "chat_memory_high": ("chat_memory_high", "Chat memory above which the chat is throttled "
                                             "(e.g. 1536M). Empty = 40% of the RAM. Applies "
                                             "to chats opened from now on."),
    "chat_memory_max":  ("chat_memory_max", "Hard memory limit of a chat: a process above "
                                            "it is killed (e.g. 2304M). Empty = 60% of the "
                                            "RAM. Applies to chats opened from now on."),
    "app_memory":       ("app_memory", "Default MemoryMax of the apps installed with appctl "
                                       "(e.g. 600M). Empty = 16% of the RAM."),
    "kb_url":           ("kb_url", "Address of the Knowledgebase as the agents and the "
                                   "browser reach it. Empty = this host's tailnet IP and "
                                   "port " + str(KB_PORT) + "."),
    "quick_links":      ("quick_links", "Links in the header, one per line: "
                                        "name | url | description. Not a placeholder."),
}
NOT_PLACEHOLDERS = {"quick_links"}

CONSTANTS = {
    "ork_home":        "Ork installation folder",
    "uploads_dir":     "Projects folder",
    "ork_port":        "Internal port of Ork (127.0.0.1)",
    "claude_home":     "Claude Code configuration folder",
    "claude_bin":      "Claude Code executable",
    "hostname":        "Host name of the server",
    "host_os":         "Operating system",
    "host_ram":        "Server RAM",
    "host_cpus":       "Number of CPUs",
    "host_disk_total": "Total disk",
    "host_disk_free":  "Free disk (when the prompts were last applied)",
    "system_timezone": "Timezone of the operating system",
}

# Placeholders the prompts fill themselves: a custom variable cannot take these names.
RESERVED = {"name", "description", "slug", "path", "created_at", "table", "arguments"}
CUSTOM_MAX = 100


def constants():
    h = host_info()
    return {
        "ork_home": str(CODE_DIR), "uploads_dir": str(UPLOAD_DIR),
        "ork_port": str(live_port()), "claude_home": str(CLAUDE_HOME),
        "claude_bin": CLAUDE_BIN, "hostname": h["hostname"], "host_os": h["os"],
        "host_ram": h["ram_h"], "host_cpus": str(h["cpus"]),
        "host_disk_total": h["disk_total_h"], "host_disk_free": h["disk_free_h"],
        "system_timezone": h["timezone"],
    }


def custom():
    c = stored().get("custom")
    if not isinstance(c, dict):
        return {}
    return {k: {"value": str(v.get("value", "")), "desc": str(v.get("desc", ""))}
            for k, v in c.items() if isinstance(v, dict)}


def table():
    """Rows of the variables editor: kind = variable | custom | constant."""
    s, auto, eff = stored(), auto_values(), effective()
    rows = []
    for key, (field, desc) in VARIABLES.items():
        rows.append({"key": key, "kind": "variable", "desc": desc,
                     "value": eff[field], "stored": s.get(field, "") or "",
                     "auto": auto[field], "placeholder": key not in NOT_PLACEHOLDERS})
    for key, v in sorted(custom().items()):
        rows.append({"key": key, "kind": "custom", "desc": v["desc"], "value": v["value"],
                     "placeholder": True})
    for key, value in constants().items():
        rows.append({"key": key, "kind": "constant", "desc": CONSTANTS[key], "value": value,
                     "placeholder": True})
    return rows


def _write(data):
    with sqlite3.connect(DB_FILE, timeout=5) as c:
        c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        c.execute("INSERT INTO settings(key, value) VALUES(?, ?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (SETTINGS_KEY, json.dumps(data)))
    write_snapshot()


def set_variable(key, value, desc=None, create=False):
    """Set an Ork variable (empty = automatic) or create/update a custom variable."""
    import re
    key = str(key or "").strip()
    if key in CONSTANTS:
        raise ValueError(f"{key} is a constant: it is detected from the server")
    if key in VARIABLES:
        if create:
            raise ValueError(f"{key} already exists")
        field = VARIABLES[key][0]
        save({field: value})
        return
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key):
        raise ValueError("Key: lowercase letters, digits and _, starting with a letter "
                         "(max 40 characters)")
    if key in RESERVED:
        raise ValueError(f"{key} is used by the prompts themselves: pick another name")
    c = custom()
    if create and key in c:
        raise ValueError(f"{key} already exists")
    if not create and key not in c:
        raise ValueError(f"Unknown variable: {key}")
    if create and len(c) >= CUSTOM_MAX:
        raise ValueError(f"At most {CUSTOM_MAX} custom variables")
    value = "" if value is None else str(value)
    if len(value) > 4000:
        raise ValueError("Value too long (max 4000 characters)")
    old = c.get(key, {"desc": ""})
    desc = old["desc"] if desc is None else str(desc).strip()[:500]
    c[key] = {"value": value.replace("\r\n", "\n"), "desc": desc}
    data = stored()
    data["custom"] = c
    _write(data)


def delete_variable(key):
    """Delete a custom variable; for an Ork variable, go back to the automatic value."""
    if key in CONSTANTS:
        raise ValueError(f"{key} is a constant")
    if key in VARIABLES:
        save({VARIABLES[key][0]: ""})
        return
    c = custom()
    if key not in c:
        raise ValueError(f"Unknown variable: {key}")
    del c[key]
    data = stored()
    data["custom"] = c
    _write(data)


def placeholders():
    """Custom variables first, so their values may use the other placeholders."""
    eff = effective()
    out = {"{" + k + "}": v["value"] for k, v in custom().items()}
    for key, (field, _) in VARIABLES.items():
        if key not in NOT_PLACEHOLDERS:
            out["{" + key + "}"] = str(eff[field])
    out.update({"{" + k + "}": v for k, v in constants().items()})
    return out


def placeholder_help():
    out = {"{" + k + "}": d for k, d in CONSTANTS.items()}
    for key, (_, desc) in VARIABLES.items():
        if key not in NOT_PLACEHOLDERS:
            out["{" + key + "}"] = desc.split(". ")[0]
    for key, v in custom().items():
        out["{" + key + "}"] = v["desc"] or "custom variable"
    return out


def render(text, extra=None):
    """Keep the blocks of this installation's features (keep_features), then replace the known
    placeholders (plain replace: other braces stay untouched)."""
    text = keep_features(text)
    for k, v in {**placeholders(), **(extra or {})}.items():
        text = text.replace(k, v)
    return text


def shell_lines(seat=False):
    """Variable lines for ork-chat.sh (paths, memory limits, how to make the chat's scope).
    seat: a pool seat's chat (no paths of the harness user's HOME)."""
    import shlex
    e = effective()
    env = {"ORK_HOME": str(ORK_HOME), "ORK_INSTANCE": INSTANCE,
           "ORK_CLAUDE_BIN": "claude" if seat and seats_mode() == "user" else CLAUDE_BIN,
           "ORK_CLAUDE_PROJECTS": "" if seat else str(CLAUDE_PROJECTS_DIR), "ORK_RUN_MODE": RUN_MODE,
           "ORK_SCOPE_RUN": "systemd-run --user" if USER_MODE else "systemd-run",
           "ORK_CHAT_MEMORY_HIGH": os.environ.get("ORK_CHAT_MEMORY_HIGH") or e["chat_memory_high"],
           "ORK_CHAT_MEMORY_MAX": os.environ.get("ORK_CHAT_MEMORY_MAX") or e["chat_memory_max"]}
    if HARNESS_USER and not seat:
        env["ORK_HARNESS_USER"] = HARNESS_USER
    # Exported: the launcher's helpers (harness.py wait: remote hosts) must see the same
    # installation, also when ORK_HOME is not the code folder or the harness user has its own name.
    exported = ("ORK_HOME", "ORK_INSTANCE", "ORK_RUN_MODE", "ORK_HARNESS_USER")
    return "".join(f"{'export ' if k in exported else ''}{k}={shlex.quote(v)}\n" for k, v in env.items())


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "show"
    if cmd == "shell":
        print(shell_lines(), end="")
        return 0
    if cmd == "show":
        print(json.dumps({"paths": {"ork_home": str(ORK_HOME), "uploads": str(UPLOAD_DIR),
                                    "claude_home": str(CLAUDE_HOME), "claude_bin": CLAUDE_BIN,
                                    "port": PORT},
                          "host": host_info(), "settings": effective(), "stored": stored()},
                         indent=2, ensure_ascii=False))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
