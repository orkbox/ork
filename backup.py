#!/usr/bin/env python3
"""Ork backup: rsync snapshots of the projects (and Ork itself) on an NFS share.

The share is mounted on demand at MOUNTPOINT, used, then unmounted. Every run
makes a dated snapshot folder; unchanged files are hardlinked to the previous
snapshot (rsync --link-dest), so each snapshot is a complete, browsable copy
that only costs the space of what changed. Retention keeps N daily, weekly and
monthly snapshots.

Configured from Ork's Settings page (stored in ork.db, settings key
"backup_config"). Runs are started by Ork's scheduler as transient systemd
units (so an Ork restart does not kill a running backup), or by hand:

    backup.py run [--force]      # run now (--force: even if not due / disabled)
    backup.py test               # mount, write/read a test file, unmount
    backup.py list               # snapshots on the share
    backup.py status
"""
import fcntl
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import config
from vault import VAULT_KEY_FILE

BASE_DIR = config.ORK_HOME
DB_FILE = config.DB_FILE
STATE_DIR = BASE_DIR / ".ork-backup"
STATUS_FILE = STATE_DIR / "status.json"
LOG_FILE = STATE_DIR / "last-run.log"
# In Ork's own state folder: /run is not writable without root (user mode), and a lock left
# there by a root-mode run would block every later run.
LOCK_FILE = STATE_DIR / "backup.lock"
MOUNTPOINT = Path(f"/mnt/{config.unit('backup')}")
SNAP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
HOST_RE = re.compile(r"^[A-Za-z0-9._:\[\]-]{1,255}$")
EXPORT_RE = re.compile(r"^/[A-Za-z0-9._/ -]{0,500}$")
OPTIONS_RE = re.compile(r"^[A-Za-z0-9=,._-]{0,300}$")
SUBDIR_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
# Parallel rsync passes: over NFS each file costs a few network round trips, so
# a run is latency-bound, not bandwidth-bound; parallel passes overlap the waits.
PARALLEL = 6


def tz():
    """Schedule times and snapshot names use the timezone set in Settings → Prompts → Variables and constants."""
    try:
        return ZoneInfo(config.get("timezone"))
    except Exception:
        return ZoneInfo("UTC")


_H, _U, _C = str(config.ORK_HOME), str(config.UPLOAD_DIR), str(config.CLAUDE_HOME)
# What a snapshot can contain. Paths are copied with their absolute layout
# (rsync --relative), so a snapshot mirrors the filesystem: <snap><ORK_HOME>/...
# Each source is one rsync pass with its own filter rules ("- " exclude, "+ " include).
BASE_SOURCES = {
    "ork": {"label": f"Ork: code, database, configuration ({_H})",
            "paths": [_H],
            # Projects are their own source; the live db is copied through a
            # consistent sqlite snapshot; the rest of .ork-backup is not data.
            "filters": [f"+ {_H}/.ork-backup/", f"+ {_H}/.ork-backup/ork.db.snapshot",
                        f"- {_H}/.ork-backup/*", f"- {_U}/",
                        # runtime state (sockets, chat environments), rebuilt by Ork and install.sh
                        f"- {_H}/run/",
                        f"- {_H}/ork.db", f"- {_H}/ork.db-*"]},
    "projects": {"label": f"Projects ({_U})", "paths": [_U],
                 "filters": [f"- {_U}/*/.ork/next-chat-new"],
                 # one rsync per project, run in parallel (see _jobs)
                 "split": _U},
    "vault_key": {"label": f"Vault key ({VAULT_KEY_FILE.parent})",
                  "paths": [str(VAULT_KEY_FILE.parent)], "filters": []},
    "claude": {"label": f"Claude Code: chats, memory, settings ({_C})",
               "paths": [_C, str(config.CLAUDE_JSON)],
               # in the harness user's home: read as that user (see _harness_rsh)
               "harness": True,
               # Login token: re-login is easy, a leaked token is not. Plugin
               # checkouts and caches are re-downloaded by Claude Code (~11k files).
               "filters": [f"- {_C}/.credentials.json",
                           f"- {_C}/plugins/cache/", f"- {_C}/plugins/marketplaces/",
                           f"- {_C}/cache/", f"- {_C}/telemetry/",
                           f"- {_C}/shell-snapshots/"]},
    "system": {"label": "System config (systemd units, nginx, fstab)",
               "paths": ["/etc/systemd/system", "/etc/nginx", "/etc/fstab", "/etc/sysctl.d"],
               "filters": []},
}


def sources(cfg=None):
    """Base sources plus the extra folders listed in the backup config ("x:<path>" keys)."""
    cfg = cfg or get_config()
    out = dict(BASE_SOURCES)
    # Data of the other installed harnesses (Claude's folder is the "claude" source above).
    import harnesses
    for h in harnesses.REGISTRY.values():
        if h.id != "claude" and h.status == "ready" and h.data_paths() and h.detect()["installed"]:
            paths = [p for p in h.data_paths() if os.path.exists(p)]
            if paths:
                out["h:" + h.id] = {"label": f"{h.label}: chats, settings ({', '.join(paths)})",
                                    "paths": paths, "filters": h.backup_filters(), "harness": True}
    for x in cfg.get("extra") or []:
        out["x:" + x["path"]] = {"label": f"{x.get('label') or x['path']} ({x['path']})",
                                 "paths": [x["path"]], "filters": []}
    return out


# Regenerable environments and caches, everywhere.
COMMON_FILTERS = ["- .venv/", "- venv/", "- node_modules/", "- __pycache__/", "- *.pyc",
                  "- .cache/", "- .pytest_cache/"]

DEFAULT_CONFIG = {
    "enabled": False,
    "server": "",
    "export": "",
    "options": "nfsvers=4.1,soft,timeo=600,retrans=3,noatime",
    "subdir": os.uname().nodename,
    "schedule": {"mode": "daily", "time": "03:30", "every_hours": 6},
    "keep_daily": 7,
    "keep_weekly": 4,
    "keep_monthly": 6,
    "include": {k: True for k in BASE_SOURCES},   # missing key = included
    "exclude": [],
    "extra": [],                                    # [{label, path}] extra folders
    # Without root: read the chats' folders (Claude Code and the other harnesses) as the
    # harness user, so their private files (mode 600) are in the snapshot too.
    "read_as_harness": True,
}


# ---------- config / status ----------

def _db():
    return sqlite3.connect(DB_FILE)


def get_config():
    try:
        with _db() as c:
            r = c.execute("SELECT value FROM settings WHERE key='backup_config'").fetchone()
        saved = json.loads(r[0]) if r else {}
    except (sqlite3.Error, ValueError):
        saved = {}
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    for k, v in saved.items():
        if k in ("schedule", "include") and isinstance(v, dict):
            cfg[k].update(v)
        elif k in cfg:
            cfg[k] = v
    return cfg


def validate_config(body):
    cfg = get_config()
    errs = []
    if "enabled" in body:
        cfg["enabled"] = bool(body["enabled"])
    if "read_as_harness" in body:
        cfg["read_as_harness"] = bool(body["read_as_harness"])
    for key, rx in (("server", HOST_RE), ("export", EXPORT_RE),
                    ("options", OPTIONS_RE), ("subdir", SUBDIR_RE)):
        if key in body:
            v = str(body[key] or "").strip()
            if v and not rx.match(v):
                errs.append(f"invalid {key}")
            cfg[key] = v
    if "schedule" in body and isinstance(body["schedule"], dict):
        s = body["schedule"]
        mode = s.get("mode", cfg["schedule"]["mode"])
        if mode not in ("daily", "hours"):
            errs.append("invalid frequency")
        t = str(s.get("time", cfg["schedule"]["time"]))
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", t):
            errs.append("invalid time (HH:MM)")
        try:
            every = int(s.get("every_hours", cfg["schedule"]["every_hours"]))
            if not 1 <= every <= 168:
                raise ValueError
        except (TypeError, ValueError):
            errs.append("every N hours: 1–168")
            every = 6
        cfg["schedule"] = {"mode": mode, "time": t, "every_hours": every}
    for k in ("keep_daily", "keep_weekly", "keep_monthly"):
        if k in body:
            try:
                n = int(body[k])
                if not 0 <= n <= 365:
                    raise ValueError
                cfg[k] = n
            except (TypeError, ValueError):
                errs.append(f"{k}: number 0–365")
    if cfg["keep_daily"] + cfg["keep_weekly"] + cfg["keep_monthly"] == 0:
        errs.append("retention must keep at least one snapshot")
    if "extra" in body:
        extra = body["extra"] or []
        if not isinstance(extra, list):
            errs.append("extra folders: a list is required")
            extra = []
        clean = []
        for x in extra[:50]:
            path = str((x or {}).get("path", "")).strip().rstrip("/")
            if not path.startswith("/") or ".." in path.split("/") or len(path) > 300:
                errs.append(f"invalid extra folder: {path or '(empty)'}")
                continue
            clean.append({"label": str(x.get("label") or "").strip()[:80] or path, "path": path})
        cfg["extra"] = clean
    if "include" in body and isinstance(body["include"], dict):
        cfg["include"] = {k: bool(body["include"].get(k, cfg["include"].get(k, True)))
                          for k in sources(cfg)}
    if "exclude" in body:
        lines = body["exclude"]
        if isinstance(lines, str):
            lines = lines.splitlines()
        cfg["exclude"] = [l.strip() for l in lines if l.strip()][:200]
        if any(len(l) > 300 or "\n" in l for l in cfg["exclude"]):
            errs.append("exclusion pattern too long")
    if cfg["enabled"] and not (cfg["server"] and cfg["export"]):
        errs.append("to enable backups an NFS server and export are required")
    if errs:
        raise ValueError("; ".join(errs))
    return cfg


def save_config(body):
    cfg = validate_config(body)
    with _db() as c:
        c.execute("INSERT INTO settings(key,value) VALUES('backup_config',?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(cfg),))
    return cfg


def get_status():
    try:
        st = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    st["running"] = _is_running()
    return st


def _set_status(**kw):
    STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    st = get_status()
    st.pop("running", None)
    st.update(kw)
    tmp = STATUS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1), encoding="utf-8")
    tmp.replace(STATUS_FILE)


def _is_running():
    try:
        STATE_DIR.mkdir(mode=0o700, exist_ok=True)
        with open(LOCK_FILE, "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    except OSError:
        return False


# ---------- scheduling (called every minute by Ork's scheduler thread) ----------

def _last_slot(cfg, now):
    s = cfg["schedule"]
    if s["mode"] == "hours":
        return None
    hh, mm = map(int, s["time"].split(":"))
    slot = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return slot if slot <= now else slot - timedelta(days=1)


def is_due(cfg, status, now=None):
    if not cfg["enabled"] or not cfg["server"] or not cfg["export"]:
        return False
    now = now or datetime.now(tz())
    last = status.get("last_attempt")
    last_dt = datetime.fromisoformat(last) if last else None
    if cfg["schedule"]["mode"] == "hours":
        return not last_dt or now - last_dt >= timedelta(hours=cfg["schedule"]["every_hours"])
    slot = _last_slot(cfg, now)
    if last_dt and last_dt >= slot:
        return False
    # A failed attempt for this slot is retried at most once an hour.
    if last_dt and not status.get("last_ok") and now - last_dt < timedelta(hours=1):
        return False
    return True


def launch(force=False):
    """Start a run as a transient systemd unit (survives Ork restarts)."""
    if _is_running():
        raise RuntimeError("a backup is already running")
    cmd = [sys.executable, str(Path(__file__).resolve()), "run"] + (["--force"] if force else [])
    unit = f"{config.unit('backup')}-{int(time.time())}"
    r = subprocess.run([*config.systemd_run_cmd("service"), "--quiet", "--collect", f"--unit={unit}",
                        "-p", "Nice=10", "-p", "IOSchedulingClass=idle", *config.setenv_args(), *cmd],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "systemd-run failed")
    return unit


# Without root (user mode) Ork cannot mount by itself: install.sh writes the share into
# /etc/fstab with the "user" option (noauto), so Ork's user may mount exactly that share at
# MOUNTPOINT with exactly those options, and nothing else. Changing the share in Settings
# means running install.sh again (as root) to update that line.
FSTAB = Path("/etc/fstab")


def fstab_entry():
    """(source, options) of the /etc/fstab line for MOUNTPOINT, or (None, None)."""
    try:
        for line in FSTAB.read_text(encoding="utf-8").splitlines():
            f = line.split()
            if len(f) >= 4 and not f[0].startswith("#") and f[1] == str(MOUNTPOINT):
                return f[0], f[3]
    except OSError:
        pass
    return None, None


def user_mount_problem(cfg):
    """Why Ork's user cannot mount the configured share ("" = it can)."""
    want = f"{cfg['server']}:{cfg['export']}"
    src, opts = fstab_entry()
    fix = (f"run `sudo {config.CODE_DIR / 'install.sh'} --backup-mount` once (it writes "
           f"{want} → {MOUNTPOINT} into /etc/fstab, mountable by Ork's user)")
    if not src:
        return f"Without root Ork mounts the share through /etc/fstab: {fix}."
    if src != want or "user" not in opts.split(","):
        return f"/etc/fstab has {src} ({opts}) for {MOUNTPOINT}, not {want} mountable by users: {fix}."
    return ""


def run_if_due():
    if is_due(get_config(), get_status()) and not _is_running():
        _set_status(last_attempt=datetime.now(tz()).isoformat(timespec="seconds"))
        launch()


# ---------- mount ----------

class Mounted:
    """Context manager: mount the share (unless already mounted), unmount after."""

    def __init__(self, cfg, log=print):
        self.cfg, self.log, self.mounted_here = cfg, log, False

    def __enter__(self):
        user = config.USER_MODE and os.geteuid() != 0
        if user:
            why = user_mount_problem(self.cfg)
            if why:
                raise RuntimeError(why)
        if not shutil.which("mount.nfs"):
            raise RuntimeError("NFS client not installed (apt install nfs-common)")
        if not user:
            MOUNTPOINT.mkdir(parents=True, exist_ok=True)
        if os.path.ismount(MOUNTPOINT):
            self.log(f"{MOUNTPOINT} is already mounted: using it")
            return MOUNTPOINT
        src = f"{self.cfg['server']}:{self.cfg['export']}"
        host = self.cfg["server"].strip("[]")
        try:  # fail fast (and clearly) when the offsite server or the VPN is down
            socket.create_connection((host, 2049), timeout=5).close()
        except OSError as e:
            raise RuntimeError(f"NFS port 2049 not reachable on {host} ({e}): "
                               "is the offsite server on and the VPN up?")
        args = ["mount", "-t", "nfs"]
        if self.cfg["options"]:
            args += ["-o", self.cfg["options"]]
        self.log(f"mount {src} → {MOUNTPOINT} ({self.cfg['options'] or 'default'})")
        # without root: the source and options come from the /etc/fstab line (user option)
        argv = ["mount", str(MOUNTPOINT)] if user else [*args, src, str(MOUNTPOINT)]
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"mount of {src} timed out after 90 s: are the offsite server and the VPN reachable?")
        if r.returncode != 0:
            raise RuntimeError(f"mount failed: {(r.stderr or r.stdout).strip()}")
        self.mounted_here = True
        return MOUNTPOINT

    def __exit__(self, *exc):
        if self.mounted_here:
            r = subprocess.run(["umount", str(MOUNTPOINT)], capture_output=True, text=True,
                               timeout=120)
            if r.returncode != 0:
                subprocess.run(["umount", "-l", str(MOUNTPOINT)], capture_output=True, timeout=30)
            self.log("unmounted")
        return False


def _root(mnt, cfg):
    return mnt / cfg["subdir"]


def _snapshots(root):
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir() and SNAP_RE.match(p.name))


# ---------- test ----------

def test_connection(cfg=None):
    cfg = cfg or get_config()
    if not cfg["server"] or not cfg["export"]:
        raise ValueError("enter the NFS server and export")
    lines = []
    with Mounted(cfg, lines.append) as mnt:
        root = _root(mnt, cfg)
        root.mkdir(parents=True, exist_ok=True)
        probe = root / f".ork-probe-{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        ok = probe.read_text(encoding="utf-8") == "ok"
        os.link(probe, str(probe) + ".hl")   # snapshots rely on hardlinks
        os.unlink(str(probe) + ".hl")
        st = os.stat(probe)
        probe.unlink()
        du = shutil.disk_usage(mnt)
        lines.append(f"write/read: {'ok' if ok else 'ERROR'}; hardlinks: ok")
        squash = st.st_uid != 0
        lines.append("root_squash on: files belong to another user on the share"
                     if squash else "file ownership preserved (no_root_squash)")
        snaps = _snapshots(root)
    return {"ok": ok, "free": du.free, "total": du.total, "snapshots": len(snaps),
            "root_squash": squash, "log": lines}


# ---------- run ----------

def _db_snapshot():
    STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    dst = STATE_DIR / "ork.db.snapshot"
    src = sqlite3.connect(DB_FILE)
    out = sqlite3.connect(dst)
    with out:
        src.backup(out)
    src.close()
    out.close()
    return dst


def _retention(root, cfg, log):
    snaps = _snapshots(root)
    if len(snaps) <= 1:
        return
    keep = {snaps[-1]}
    # Everything from the last 24 h stays (several runs a day in "every N hours").
    day_ago = datetime.now(tz()).replace(tzinfo=None) - timedelta(hours=24)
    keep.update(s for s in snaps if datetime.strptime(s, "%Y-%m-%d_%H%M%S") > day_ago)
    def pick(keyfn, n):
        seen = []
        for s in reversed(snaps):
            k = keyfn(datetime.strptime(s, "%Y-%m-%d_%H%M%S"))
            if k not in seen:
                seen.append(k)
                if len(seen) <= n:
                    keep.add(s)
    pick(lambda d: d.date(), cfg["keep_daily"])
    pick(lambda d: d.isocalendar()[:2], cfg["keep_weekly"])
    pick(lambda d: (d.year, d.month), cfg["keep_monthly"])
    for s in snaps:
        if s not in keep:
            log(f"retention: deleting {s}")
            shutil.rmtree(root / s, ignore_errors=True)


README = """Ork backups ({host})
==================

Each YYYY-MM-DD_HHMMSS folder is a complete snapshot with the original paths
(e.g. {u_rel}/<project>/, {c_rel}/, {k_rel}). Files identical to the previous
snapshot are hardlinks: each snapshot only takes the space of what changed.
"latest" points to the last successful snapshot.

Restore one project: from Ork's Settings page (Backups → Restore), or
  rsync -a <snapshot>{u}/<project>/ {u}/<project>-restore/

Full restore on a new host (as root, with the share mounted):
  rsync -a <snapshot>{h}/ {h}/   (plus the configured extra folders)
  rsync -a <snapshot>{k_dir}/ {k_dir}/
  rsync -a <snapshot>{c}/ {c}/ ; cp <snapshot>{cj} {cj}
  cp <snapshot>{h}/.ork-backup/ork.db.snapshot {h}/ork.db
  then the systemd units and nginx from <snapshot>/etc/, and recreate the venvs from requirements.txt.

Contains sensitive data (.env files, the encrypted vault and its key): protect the share.
"""


def _harness_rsh():
    """rsync remote-shell command that starts the sending side as the harness user, through
    Ork's sudo rule for that user: it reads the chats' private files, while the receiving
    side (Ork's user) writes the snapshot as in every other pass. None when not needed."""
    if not (config.USER_MODE and config.HARNESS_USER) or os.geteuid() == 0 \
            or config.IS_HARNESS:
        return None
    # rsync runs: <rsh> localhost rsync --server --sender ...; the shell drops "localhost"
    return (f"sudo -n -u {config.HARNESS_USER} -- /bin/sh -c 'shift; exec \"$@\"' sh")


def _rsync_pass(paths, filters, dest, link_dest, log, harness=False):
    rsh = _harness_rsh() if harness else None
    if rsh:
        try:
            return _rsync_pass1(paths, filters, dest, link_dest, log, rsh)
        except RuntimeError as e:
            log(f"  reading as {config.HARNESS_USER} failed ({str(e)[:200]}): copying as Ork's user")
    return _rsync_pass1(paths, filters, dest, link_dest, log, None)


def _rsync_pass1(paths, filters, dest, link_dest, log, rsh):
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".filter") as ff:
        ff.write("\n".join(filters) + "\n")
        filter_file = ff.name
    args = ["rsync", "-rlpt", "--relative", "--numeric-ids", "--stats",
            f"--filter=merge {filter_file}"]
    if link_dest:
        args.append(f"--link-dest={link_dest}")
    if rsh:
        args += ["-e", rsh]
        paths = ["localhost:" + paths[0], *[":" + x for x in paths[1:]]]
    try:
        p = subprocess.run([*args, *paths, str(dest) + "/"], capture_output=True, text=True)
    finally:
        os.unlink(filter_file)
    stats = {}
    for line in p.stdout.splitlines():
        m = re.match(r"^(Number of files|Number of regular files transferred|"
                     r"Total file size|Total transferred file size): ([\d,.]+)", line)
        if m:
            stats[m.group(1)] = int(re.sub(r"[^\d]", "", m.group(2)) or 0)
    # 24 = some files vanished during the copy (normal on a live system)
    # 23 = some files could not be read: without root, private files of the harness user
    # (mode 600) are not readable by Ork's user. The rest of the snapshot is complete.
    if p.returncode == 23 and config.USER_MODE and os.geteuid() != 0 and not rsh:
        log("  rsync: some files were not readable by Ork's user (private files of the chats): skipped")
    elif p.returncode not in (0, 24):
        tail = "\n".join((p.stderr or "").strip().splitlines()[-8:])
        raise RuntimeError(f"rsync rc={p.returncode}: {tail}")
    if p.stderr.strip():
        log("  rsync warnings: " + " | ".join(p.stderr.strip().splitlines()[-3:]))
    return stats


def _jobs(key, cfg=None):
    """(label, paths, filters, as_harness) rsync passes for one source. A "split" source gets
    one pass per child folder, plus one for its loose files."""
    cfg = cfg or get_config()
    src = sources(cfg)[key]
    h = bool(src.get("harness")) and bool(cfg.get("read_as_harness", True))
    paths = [p for p in src["paths"] if os.path.exists(p)]
    split = src.get("split")
    if not paths or not split or not os.path.isdir(split):
        return [(src["label"], paths, src["filters"], h)] if paths else []
    jobs = []
    for d in sorted(os.scandir(split), key=lambda e: e.name):
        if d.is_dir(follow_symlinks=False):
            jobs.append((d.name, [d.path], src["filters"], h))
    # Files directly in the split folder (e.g. uploads/CLAUDE.md), not its subfolders.
    jobs.append((src["label"] + ": loose files", [split], src["filters"] + [f"- {split}/*/"], h))
    return jobs


def run(force=False):
    STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    try:
        lockf = open(LOCK_FILE, "a")
    except OSError as e:      # say so in Settings, instead of failing silently every night
        _set_status(last_ok=False, last_error=f"cannot open the lock file {LOCK_FILE}: {e}",
                    current_started=None)
        raise
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("backup already running", file=sys.stderr)
        return 1
    cfg = get_config()
    if not force and not cfg["enabled"]:
        print("backup disabled", file=sys.stderr)
        return 0
    started = datetime.now(tz())
    _set_status(last_attempt=started.isoformat(timespec="seconds"),
                current_started=started.isoformat(timespec="seconds"))
    logf = open(LOG_FILE, "w", encoding="utf-8")

    def log(msg):
        line = f"{datetime.now(tz()):%H:%M:%S} {msg}"
        print(line, flush=True)
        logf.write(line + "\n")
        logf.flush()

    snap = started.strftime("%Y-%m-%d_%H%M%S")
    ok, err, stats = False, "", {}
    try:
        selected = [k for k in sources(cfg) if cfg["include"].get(k, True)]
        if not selected:
            raise RuntimeError("nothing to copy: no source selected")
        if "ork" in selected:
            _db_snapshot()
        user_filters = [f"- {x}" for x in cfg["exclude"]]
        with Mounted(cfg, log) as mnt:
            root = _root(mnt, cfg)
            root.mkdir(parents=True, exist_ok=True)
            (root / "LEGGIMI.txt").unlink(missing_ok=True)   # older name of the README
            (root / "README.txt").write_text(README.format(
                host=cfg["subdir"], h=_H, u=_U, c=_C, cj=config.CLAUDE_JSON,
                k_dir=VAULT_KEY_FILE.parent, u_rel=_U.lstrip("/"), c_rel=_C.lstrip("/"),
                k_rel=str(VAULT_KEY_FILE).lstrip("/")), encoding="utf-8")
            for old in root.glob(".inprogress-*"):   # leftovers of an interrupted run
                log(f"removing the incomplete snapshot {old.name}")
                shutil.rmtree(old, ignore_errors=True)
            work = root / f".inprogress-{snap}"
            work.mkdir()
            prev = _snapshots(root)
            link = str(root / prev[-1]) if prev else None
            log("first full snapshot" if not prev else f"hardlinking unchanged files to {prev[-1]}")
            jobs = [j for key in selected for j in _jobs(key, cfg)]
            # Parent folders exist before the parallel passes, so two rsyncs never
            # race to create the same one.
            for _, paths, _, _ in jobs:
                for pth in paths:
                    (work / os.path.dirname(pth).lstrip("/")).mkdir(parents=True, exist_ok=True)
            log(f"{len(jobs)} rsync passes, {PARALLEL} in parallel")

            def one(job):
                label, paths, filters, harness = job
                t0 = time.time()
                st = _rsync_pass(paths, filters + COMMON_FILTERS + user_filters, work, link, log,
                                 harness=harness)
                if time.time() - t0 > 60:
                    log(f"  {label}: {int(time.time() - t0)} s")
                return st

            with ThreadPoolExecutor(PARALLEL) as pool:
                for st in pool.map(one, jobs):
                    for k, v in st.items():
                        stats[k] = stats.get(k, 0) + v
            work.rename(root / snap)
            latest = root / "latest"
            if latest.is_symlink() or latest.exists():
                latest.unlink()
            latest.symlink_to(snap)
            log(f"snapshot {snap} done: {stats.get('Number of regular files transferred', 0)} "
                f"files copied, {stats.get('Total transferred file size', 0) // 1048576} MB")
            _retention(root, cfg, log)
            du = shutil.disk_usage(mnt)
            stats["free"] = du.free
            stats["snapshots"] = len(_snapshots(root))
        ok = True
    except Exception as e:
        err = str(e)
        log(f"ERROR: {err}")
    finally:
        ended = datetime.now(tz())
        prev_status = get_status()
        _set_status(last_ok=ok, last_error=err,
                    last_snapshot=snap if ok else prev_status.get("last_snapshot"),
                    last_end=ended.isoformat(timespec="seconds"),
                    last_duration=int((ended - started).total_seconds()), last_stats=stats,
                    current_started=None,
                    **({"last_success": ended.isoformat(timespec="seconds")} if ok else {}))
        logf.close()
        fcntl.flock(lockf, fcntl.LOCK_UN)
        lockf.close()
    return 0 if ok else 2


# ---------- snapshots / restore ----------

def list_snapshots(cfg=None):
    cfg = cfg or get_config()
    with Mounted(cfg, lambda m: None) as mnt:
        root = _root(mnt, cfg)
        out = []
        for s in reversed(_snapshots(root)):
            pdir = root / s / _U.lstrip("/")
            projects = sorted(p.name for p in pdir.iterdir()
                              if p.is_dir() and not p.name.startswith(".")) if pdir.is_dir() else []
            out.append({"name": s, "projects": projects})
        return out


def restore_project(snapshot, project, dest_dir, cfg=None):
    """Copy one project out of a snapshot into dest_dir (a new folder)."""
    cfg = cfg or get_config()
    if not SNAP_RE.match(snapshot or "") or not re.match(r"^[a-z0-9][a-z0-9_-]{0,49}$", project or ""):
        raise ValueError("invalid snapshot or project")
    if Path(dest_dir).exists():
        raise ValueError("the destination folder already exists")
    with Mounted(cfg, lambda m: None) as mnt:
        src = _root(mnt, cfg) / snapshot / _U.lstrip("/") / project
        if not src.is_dir():
            raise ValueError("project not in this snapshot")
        r = subprocess.run(["rsync", "-rlpt", str(src) + "/", str(dest_dir) + "/"],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip()[-400:] or "rsync failed")


def log_tail(lines=60):
    try:
        return "\n".join(LOG_FILE.read_text(encoding="utf-8").splitlines()[-lines:])
    except OSError:
        return ""


def _cli(argv):
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "run":
        sys.exit(run(force="--force" in argv))
    elif cmd == "test":
        print(json.dumps(test_connection(), indent=1))
    elif cmd == "list":
        for s in list_snapshots():
            print(s["name"], len(s["projects"]), "projects")
    elif cmd == "status":
        print(json.dumps({"config": get_config(), "status": get_status()}, indent=1))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    _cli(sys.argv)
