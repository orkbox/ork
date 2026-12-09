"""Updates: releases are git tags vX.Y.Z of the repository Ork was cloned from.

Ork checks the remote's tags now and then (at start and every ORK_UPDATE_CHECK_HOURS, default
12) and tells the user when a newer release exists: in the server log and in the web UI.
The update itself is always update.sh (also run by hand: sudo ./update.sh); the API only starts
it in a systemd unit of its own, because install.sh restarts Ork.

The options of the installation come from install.conf, written by install.sh. A private
repository is read with a vault entry (UPDATE_CREDENTIAL there), never copied out of the vault.

An installation that is not a git clone (a container image, a package) is updated where it came
from: Ork only tells the user about new releases, read from ORK_UPDATE_REMOTE (a repository URL)
when it is set, and never offers to update itself.
"""

import json
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

import config

VERSION_FILE = config.CODE_DIR / "VERSION"
INSTALL_CONF = config.CODE_DIR / "install.conf"
UPDATE_SH = config.CODE_DIR / "update.sh"
LOG_DIR = config.CODE_DIR / "logs"                  # update.sh writes here too
LAST_FILE = LOG_DIR / "update-last.json"           # result of the last update.sh run
RUN_LOG = LOG_DIR / "update.log"                   # output of the last update.sh run (its own tee)
STATE_FILE = config.ORK_HOME / "logs" / "update-check.json"
TAG_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
GIT_TIMEOUT = 30


def is_clone():
    return (config.CODE_DIR / ".git").exists()


def remote():
    """Where the releases are read: the clone's origin, or ORK_UPDATE_REMOTE for an installation
    that is not a git clone; "" = nowhere (no checks)."""
    return "origin" if is_clone() else os.environ.get("ORK_UPDATE_REMOTE", "").strip()


NOT_A_CLONE = ("Ork was installed from an image or a package, not from a git clone: "
               "update it there (for a container, pull the new image)")


def checks_off():
    """Why there are no automatic checks, or "" when there are."""
    if not remote():
        return "not a git clone and ORK_UPDATE_REMOTE is not set"
    if not check_every():
        return "ORK_UPDATE_CHECK_HOURS=0"
    return ""


def check_every():
    """Seconds between checks; 0 = no automatic checks."""
    if not remote():
        return 0
    try:
        return max(0.0, float(os.environ.get("ORK_UPDATE_CHECK_HOURS", "12"))) * 3600
    except ValueError:
        return 12 * 3600


def unit():
    return config.unit("update")


def current_version():
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _key(version):
    m = TAG_RE.match("v" + version.lstrip("v"))
    return tuple(int(x) for x in m.groups()) if m else None


def newer(a, b):
    """True if version a is newer than b (both like 1.2.3 or v1.2.3)."""
    ka, kb = _key(a or ""), _key(b or "")
    return ka is not None and (kb is None or ka > kb)


def read_conf():
    """install.conf: KEY=value lines, values shell-quoted by install.sh."""
    out = {}
    try:
        lines = INSTALL_CONF.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        try:
            parts = shlex.split(v)
        except ValueError:
            continue
        out[k.strip()] = parts[0] if parts else ""
    return out


def _git_env():
    """Environment and extra git options to read the remote (vault entry for a private repo)."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    opts = []
    name = read_conf().get("UPDATE_CREDENTIAL", "")
    if name:
        import vault
        token = vault.reveal(name=name)
        if not token:
            raise RuntimeError(f"vault entry {name} (UPDATE_CREDENTIAL) not found or empty")
        env["ORK_GIT_TOKEN"] = token
        opts = ["-c", "credential.helper=",
                "-c", 'credential.helper=!f() { echo username=oauth2; echo "password=$ORK_GIT_TOKEN"; }; f']
    return env, opts


def remote_releases():
    """Release tags on the remote (newest first), without fetching anything."""
    env, opts = _git_env()
    where = remote()
    if not where:
        raise RuntimeError(checks_off())
    r = subprocess.run(["git", *opts, "ls-remote", "--tags", "--refs", where],
                       cwd=config.CODE_DIR, env=env, capture_output=True, text=True,
                       timeout=GIT_TIMEOUT)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip().splitlines()
        raise RuntimeError(msg[-1] if msg else f"git ls-remote failed ({r.returncode})")
    tags = []
    for line in r.stdout.splitlines():
        ref = line.split("\t")[-1]
        tag = ref.rsplit("/", 1)[-1]
        if ref.startswith("refs/tags/") and TAG_RE.match(tag):
            tags.append(tag)
    return sorted(set(tags), key=_key, reverse=True)


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def cached():
    """The last check, refreshed for the version installed now."""
    s = _read_json(STATE_FILE)
    cur = current_version()
    latest = s.get("latest", "")
    return {"current": cur, "latest": latest, "available": newer(latest, cur),
            "checked_at": s.get("checked_at"), "error": s.get("error", "")}


def check():
    """Ask the remote for its releases; remember the answer."""
    s = {"checked_at": int(time.time()), "latest": "", "error": ""}
    try:
        tags = remote_releases()
        s["latest"] = tags[0].lstrip("v") if tags else ""
    except Exception as e:
        s["error"] = str(e)[:300]
        s["latest"] = _read_json(STATE_FILE).get("latest", "")   # keep what we knew
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(s), encoding="utf-8")
    except OSError:
        pass
    return cached()


def message(state=None):
    """One line for the server log, or "" when there is nothing to say."""
    s = state or cached()
    if not s["available"]:
        return ""
    how = f"sudo {UPDATE_SH}" + ("" if config.NO_WEB_UI else ", or Settings → Updates in the web UI")
    if not is_clone():
        how = "the image or package Ork was installed from (for a container, pull the new image)"
    elif config.USER_MODE:
        how = f"{UPDATE_SH} (as {config.SERVICE_USER or 'Ork' + chr(39) + 's user'} or root)" + \
              ("" if config.NO_WEB_UI else ", or Settings → Updates in the web UI")
    return f"Update available: Ork {s['latest']} (installed {s['current'] or 'unknown'}). Update with: {how}"


def check_if_due():
    every = check_every()
    if not every:
        return None
    last = _read_json(STATE_FILE).get("checked_at") or 0
    if time.time() - last < every:
        return None
    s = check()
    if s["error"]:
        print(f"Update check failed: {s['error']}", flush=True)
    elif s["available"]:
        print(message(s), flush=True)
    return s


def configured():
    """Why updates cannot run from here, or "" if they can."""
    if not is_clone():
        return NOT_A_CLONE
    if not UPDATE_SH.exists():
        return "update.sh is missing"
    if not INSTALL_CONF.exists():
        return "install.conf is missing: run install.sh once (it saves its options there)"
    if not (config.CODE_DIR / ".git").exists():
        return "this folder is not a git clone"
    if config.USER_MODE:
        return ""            # update.sh runs as Ork's user and refreshes its user units
    if os.geteuid() != 0:
        return "Ork does not run as root"
    return ""


def running():
    try:
        r = subprocess.run([*config.systemctl_cmd("service"), "is-active", unit()], capture_output=True,
                           text=True, timeout=10)
        return r.stdout.strip() in ("active", "activating")
    except (OSError, subprocess.SubprocessError):
        return False


ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _tail(path, n=60):
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    lines = ANSI_RE.sub("", text).splitlines()
    return "\n".join(lines[-n:])


def status(do_check=False):
    s = check() if do_check else cached()
    s.update({"unavailable": configured(), "running": running(), "last": _read_json(LAST_FILE),
              "log": _tail(RUN_LOG), "check_every_hours": check_every() / 3600,
              "checks_off": checks_off()})
    return s


def start():
    """Start update.sh in its own unit (it survives the restart of Ork)."""
    why = configured()
    if why:
        raise RuntimeError(why)
    if running():
        raise RuntimeError("an update is already running")
    if not cached()["available"]:
        raise RuntimeError("already at the newest known release (check again first)")
    r = subprocess.run([*config.systemd_run_cmd("service"), f"--unit={unit()}", "--collect", "--quiet",
                        f"--working-directory={config.CODE_DIR}",
                        "/bin/bash", str(UPDATE_SH), "--yes"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or "systemd-run failed")
    return {"started": True, "unit": unit()}
