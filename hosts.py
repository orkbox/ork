"""Remote hosts: machines where a project's harness runs, reached over SSH.

Credentials
  The password is used once, to install an SSH key made by Ork for that host; it is never
  stored. The private key lives only in the vault (entry SSH_HOST_<ID>). At run time keys are
  loaded from the vault into an ssh-agent (memory only) at AGENT_SOCK, so no key file exists
  on disk. The host key is pinned in Ork's own known_hosts at the first connection.

SSH
  Ork writes its own ssh config (SSH_DIR/config, alias "ork-<id>" per host) and every ssh call
  (Ork, the chats, Mutagen) uses it through the wrapper SSH_DIR/bin/ssh.

Sync
  Mutagen (two-way-safe) keeps uploads/<slug> and the remote folder in sync. Its daemon and
  the agent run in their own systemd scopes, so they survive Ork restarts.

User mode (Ork without root)
  Everything that touches SSH runs as the harness user: the chats run ssh, and what Mutagen and
  rsync write into the project folders must be the harness user's. Ork keeps what must be
  trusted: the private keys (vault) and the pinned host keys (SSH_DIR/known_hosts, its master
  copy). The harness side reads copies in PUB_DIR (run/ssh: owned by Ork, sticky, so the harness
  user cannot replace them), where it also keeps the agent socket and the ControlMaster sockets.
  Ork never runs ssh itself with files the harness user can write. Hosts that point to this
  machine are refused: with the shared agent they would give every chat this machine's account
  (root: past "run as root" and its 2FA; Ork's user: the vault key).
"""
import functools
import ipaddress
import json
import os
import re
import secrets
import shlex
import socket
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path

import config

SSH_DIR = config.ORK_HOME / ".ssh"             # Ork's own (0700): the master copy of the host pins
MASTER_KNOWN_HOSTS = SSH_DIR / "known_hosts"
# What ssh uses (Ork's process in root mode, the harness user in user mode): see the header.
PUB_DIR = config.RUN_DIR / "ssh" if config.USER_MODE else SSH_DIR
SSH_CONFIG = PUB_DIR / "config"
KNOWN_HOSTS = PUB_DIR / "known_hosts"
AGENT_SOCK = PUB_DIR / "agent.sock"
WRAP_DIR = PUB_DIR / "bin"
MUTAGEN_DIR = config.HARNESS_HOME / ".local" / "share" / "ork-runtimes" / "mutagen"
MUTAGEN_BIN = MUTAGEN_DIR / "mutagen"
MUTAGEN_DATA = config.HARNESS_HOME / ".local" / "share" / "ork-runtimes" / "mutagen-data"
MUTAGEN_VERSION = "v0.18.1"
SYNC_IGNORES = [".ork/*", "!.ork/uploads.log", "!.ork/kb-token", "node_modules/", ".venv/", "venv/",
                "__pycache__/", "*.pyc", ".cache/"]
NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,253}$")
USER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9._-]{0,63}$")


# ---------- database ----------

def _db():
    c = sqlite3.connect(config.DB_FILE)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS hosts (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, host TEXT NOT NULL, port INTEGER NOT NULL,
            user TEXT NOT NULL, vault_entry TEXT NOT NULL, public_key TEXT NOT NULL,
            fingerprint TEXT DEFAULT '', created_at TEXT NOT NULL)""")
        cols = [r[1] for r in c.execute("PRAGMA table_info(projects)")]
        if "host_id" not in cols:
            c.execute("ALTER TABLE projects ADD COLUMN host_id TEXT")
            c.execute("ALTER TABLE projects ADD COLUMN remote_dir TEXT")
        if "remote_sync" not in cols:   # 0 = the harness works on the host only, no copy on Ork
            c.execute("ALTER TABLE projects ADD COLUMN remote_sync INTEGER NOT NULL DEFAULT 1")
    SSH_DIR.mkdir(mode=0o700, exist_ok=True)
    write_ssh_config()


def list_hosts():
    with _db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM hosts ORDER BY name")]
        used = {}
        for r in c.execute("SELECT host_id, COUNT(*) FROM projects WHERE host_id IS NOT NULL GROUP BY 1"):
            used[r[0]] = r[1]
    for r in rows:
        r["projects"] = used.get(r["id"], 0)
        r.pop("public_key", None)
        r["blocked"] = blocked(r)
    return rows


def get_host(hid):
    with _db() as c:
        r = c.execute("SELECT * FROM hosts WHERE id=?", (hid,)).fetchone()
    return dict(r) if r else None


def alias(hid):
    return f"ork-{hid}"


def project_remote(slug):
    """(host row, remote dir) of a remote project, or (None, None) for a local one."""
    try:
        with _db() as c:
            r = c.execute("SELECT host_id, remote_dir FROM projects WHERE id=?", (slug,)).fetchone()
    except sqlite3.Error:
        return None, None
    if not r or not r["host_id"]:
        return None, None
    return get_host(r["host_id"]), r["remote_dir"]


# ---------- ssh config, wrapper, agent ----------

def _pub_dir():
    """PUB_DIR: in user mode Ork's, group = the harness user's, setgid + sticky (3770)."""
    SSH_DIR.mkdir(mode=0o700, exist_ok=True)
    if PUB_DIR == SSH_DIR:
        return
    PUB_DIR.mkdir(exist_ok=True)
    WRAP_DIR.mkdir(exist_ok=True)
    gid = config._hp.pw_gid if config._hp else -1
    for d, mode in ((PUB_DIR, 0o3770), (WRAP_DIR, 0o2750)):
        os.chown(d, -1, gid)
        os.chmod(d, mode)


def _write(path, text, mode):
    """Write a file Ork owns (atomically, so the harness side never reads half of it)."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, mode)
    if PUB_DIR != SSH_DIR and config._hp:
        os.chown(tmp, -1, config._hp.pw_gid)
    os.replace(tmp, path)


def sync_pins():
    """The harness side's known_hosts = Ork's master copy (user mode)."""
    if KNOWN_HOSTS == MASTER_KNOWN_HOSTS:
        return
    try:
        text = MASTER_KNOWN_HOSTS.read_text(encoding="utf-8")
    except OSError:
        text = ""
    _write(KNOWN_HOSTS, text, 0o640)


def write_ssh_config():
    _pub_dir()
    lines = ["# Managed by Ork (hosts.py): remote hosts of mode-3 projects. Do not edit.\n"]
    for h in list_hosts():
        lines.append(f"""Host {alias(h['id'])}
  HostName {h['host']}
  Port {h['port']}
  User {h['user']}
  IdentityAgent {AGENT_SOCK}
  IdentityFile none
  UserKnownHostsFile {KNOWN_HOSTS}
  HostKeyAlias {alias(h['id'])}
  StrictHostKeyChecking yes
  ServerAliveInterval 15
  ServerAliveCountMax 3
  ConnectTimeout 8
  ControlMaster auto
  ControlPath {PUB_DIR}/cm-%C
  ControlPersist 60
""")
    shared = PUB_DIR != SSH_DIR
    _write(SSH_CONFIG, "\n".join(lines), 0o640 if shared else 0o600)
    WRAP_DIR.mkdir(exist_ok=True)
    for tool in ("ssh", "scp"):
        _write(WRAP_DIR / tool,
               f'#!/bin/sh\n# Ork: {tool} with Ork\'s own config and agent (remote hosts).\n'
               f'SSH_AUTH_SOCK="{AGENT_SOCK}" exec /usr/bin/{tool} -F "{SSH_CONFIG}" "$@"\n',
               0o750 if shared else 0o755)
    sync_pins()


def _ssh_env():
    """Environment of every ssh-side command (no secrets: it may end up in an argv)."""
    return {"HOME": str(config.HARNESS_HOME), "SSH_AUTH_SOCK": str(AGENT_SOCK),
            "PATH": f"{WRAP_DIR}:{config.HARNESS_HOME}/.local/bin:/usr/local/bin:/usr/bin:/bin"}


def _run(argv, extra_env=None, **kw):
    """subprocess.run of an ssh-side command: as the harness user in user mode (see the
    header), in Ork's process otherwise. Secrets go on stdin, never in argv or env."""
    env = {**_ssh_env(), **(extra_env or {})}
    if config.USER_MODE and not config.IS_HARNESS:
        return subprocess.run(config.as_harness(list(argv), env=env), **kw)
    return subprocess.run(list(argv), env={**os.environ, **env}, **kw)


def _agent_alive():
    r = _run(["ssh-add", "-l"], capture_output=True, text=True, timeout=10)
    return r.returncode in (0, 1)       # 1 = alive, no keys; 2 = cannot connect


def _local_addresses():
    addrs = {"127.0.0.1", "::1"}
    try:
        out = subprocess.run(["ip", "-o", "addr", "show"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            parts = line.split()
            if len(parts) > 3 and parts[2] in ("inet", "inet6"):
                addrs.add(parts[3].split("/")[0])
    except (OSError, subprocess.SubprocessError):
        pass
    return addrs


@functools.lru_cache(maxsize=64)
def points_here(host):
    """True when `host` is this machine (loopback, one of its addresses or its own name)."""
    host = (host or "").strip().lower()
    if host in ("localhost", socket.gethostname().lower(), config.host_info()["hostname"].lower()):
        return True
    try:
        ips = {ai[4][0] for ai in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    local = _local_addresses()
    return any(ip in local or ipaddress.ip_address(ip.split("%")[0]).is_loopback for ip in ips)


SELF_HOST_NOTE = ("This host is this Ork server. Ork runs without root and every chat shares the "
                  "remote hosts' keys, so a key to this machine would give all the chats its account "
                  "(root, past \"run as root\" and its 2FA; Ork's own user, the vault). Use a project "
                  "on this server instead (with \"run as root\" if it needs root).")


def _self_check():
    # ORK_TEST_ALLOW_SELF_HOST=1: tests only (a test host over 127.0.0.1); never in a real install.
    return config.USER_MODE and os.environ.get("ORK_TEST_ALLOW_SELF_HOST") != "1"


def blocked(h):
    """Reason a registered host is not used in user mode ("" = usable)."""
    return SELF_HOST_NOTE if _self_check() and points_here(h.get("host", "")) else ""


def ensure_agent():
    """Start the ssh-agent (own scope, survives Ork restarts) and load every host key from the vault."""
    import vault
    _pub_dir()
    if not _agent_alive():
        # an agent left without a usable socket (e.g. a chown of run/ took it from the
        # harness user) only gets in the way: stop it, then drop the socket. Ork owns
        # PUB_DIR, so it can remove the file whoever owns it (the dir is sticky).
        subprocess.run([*config.systemctl_cmd("harness"), "stop", f"{config.unit('ssh-agent')}-*.scope"],
                       capture_output=True, timeout=15)
        try:
            AGENT_SOCK.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            _run(["rm", "-f", str(AGENT_SOCK)], capture_output=True, timeout=10)
        cmd = [*config.systemd_run_cmd("harness"), "--scope", "--quiet", "--collect",
               f"--unit={config.unit('ssh-agent')}-{int(time.time())}",
               "ssh-agent", "-a", str(AGENT_SOCK)]
        subprocess.run(cmd, capture_output=True, timeout=15)
        for _ in range(30):
            if _agent_alive():
                break
            time.sleep(0.1)
        else:
            raise ValueError("the ssh-agent for the remote hosts does not start")
    loaded = _run(["ssh-add", "-L"], capture_output=True, text=True, timeout=10).stdout
    for h in list_hosts():
        full = get_host(h["id"]) or {}
        pub = full.get("public_key", "")
        if blocked(full):
            if pub:     # loaded before the rule (or by an older Ork): take it out
                _run(["ssh-add", "-d", "-"], input=pub + "\n", capture_output=True, text=True, timeout=10)
            continue
        if pub and pub.split()[1] in loaded:
            continue
        key = vault.reveal(name=h["vault_entry"]) or ""
        if key:     # the private key goes to the agent on stdin only
            _run(["ssh-add", "-q", "-"], input=key + "\n", capture_output=True, text=True, timeout=10)


def ssh(hid, command, stdin=None, timeout=60, tty=False):
    """Run a command on a host (through the agent). Returns CompletedProcess (text)."""
    h = get_host(hid)
    if h and blocked(h):
        raise ValueError(SELF_HOST_NOTE)
    ensure_agent()
    cmd = ["/usr/bin/ssh", "-F", str(SSH_CONFIG), *(["-t"] if tty else ["-T"]), alias(hid), command]
    return _run(cmd, input=stdin, capture_output=True, text=True, timeout=timeout)


def ssh_argv(hid, remote_command):
    """argv for a chat: interactive ssh to the host running `remote_command`."""
    return [str(WRAP_DIR / "ssh"), "-t", alias(hid), remote_command]


def reachable(hid, timeout=4):
    try:
        if config.IS_HARNESS:
            # The chat side (user mode): no database, no vault. Ork has loaded the keys into the
            # agent and refused blocked hosts already: the wrapper is all it needs.
            r = subprocess.run([str(WRAP_DIR / "ssh"), "-T", "-o", "BatchMode=yes",
                                "-o", f"ConnectTimeout={timeout}", alias(hid), "true"],
                               capture_output=True, text=True, timeout=timeout + 4)
        else:
            r = ssh(hid, "true", timeout=timeout + 2)
        return r.returncode == 0
    except (subprocess.TimeoutExpired, ValueError):
        return False


# ---------- adding a host: password once -> Ork key ----------

def add_host(name, host, port, user, password):
    """Install an Ork key on the host with the password (used once, not stored)."""
    import vault
    host, user, name = (host or "").strip(), (user or "").strip(), (name or "").strip() or host
    port = int(port or 22)
    if not NAME_RE.match(host) or not USER_RE.match(user) or not 0 < port < 65536:
        raise ValueError("Check host, port and user")
    if _self_check() and points_here(host):
        raise ValueError(SELF_HOST_NOTE)
    if not password:
        raise ValueError("The password is needed once, to install Ork's key")
    hid = secrets.token_hex(4)
    entry = f"SSH_HOST_{hid.upper()}"
    with tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as tmp:
        key = Path(tmp) / "k"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", f"ork@{config.host_info()['hostname']}",
                        "-f", str(key)], check=True, capture_output=True, timeout=20)
        private, public = key.read_text(), (Path(tmp) / "k.pub").read_text().strip()
        askpass = Path(tmp) / "askpass"
        askpass.write_text('#!/bin/sh\nprintf "%s\\n" "$ORK_SSH_PASSWORD"\n')
        os.chmod(askpass, 0o700)
        env = {**os.environ, "SSH_ASKPASS": str(askpass), "SSH_ASKPASS_REQUIRE": "force",
               "ORK_SSH_PASSWORD": password, "DISPLAY": ":0"}
        install = ("umask 077; mkdir -p ~/.ssh; k=$(cat); touch ~/.ssh/authorized_keys; "
                   "grep -qxF \"$k\" ~/.ssh/authorized_keys || printf '%s\\n' \"$k\" >> ~/.ssh/authorized_keys; "
                   "echo ORK_KEY_OK")
        try:
            r = subprocess.run(
                ["/usr/bin/ssh", "-F", "/dev/null", "-p", str(port), "-T",
                 "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password,keyboard-interactive",
                 "-o", "NumberOfPasswordPrompts=1", "-o", "ConnectTimeout=10",
                 "-o", f"UserKnownHostsFile={MASTER_KNOWN_HOSTS}", "-o", "StrictHostKeyChecking=accept-new",
                 "-o", f"HostKeyAlias={alias(hid)}",
                 f"{user}@{host}", install],
                input=public + "\n", capture_output=True, text=True, timeout=40, env=env,
                start_new_session=True)   # no controlling tty: ssh uses SSH_ASKPASS
        except subprocess.TimeoutExpired:
            raise ValueError(f"No answer from {host}:{port}")
        if "ORK_KEY_OK" not in r.stdout:
            err = (r.stderr or "").strip().splitlines()
            raise ValueError("Connection failed: " + (err[-1] if err else f"exit {r.returncode}"))
    # The password login above ran in Ork's process (-F /dev/null, Ork's master pins): the
    # password never reaches the harness user. The pin goes to the harness side's copy.
    sync_pins()
    fp = subprocess.run(["ssh-keygen", "-lF", alias(hid), "-f", str(MASTER_KNOWN_HOSTS)],
                        capture_output=True, text=True).stdout
    fp = next((t for l in fp.splitlines() for t in l.split() if t.startswith("SHA256:")), "")
    vault.create_secret({"name": entry, "label": f"SSH key of Ork for {user}@{host}:{port}",
                         "provider": "SSH", "projects": "", "notes": "Created by Ork (remote hosts). "
                         "Removing the host in Settings → Services removes this entry.",
                         "value": private})
    with _db() as c:
        c.execute("INSERT INTO hosts VALUES (?,?,?,?,?,?,?,?,?)",
                  (hid, name, host, port, user, entry, public, fp, time.strftime("%Y-%m-%dT%H:%M:%S")))
    write_ssh_config()
    ensure_agent()
    if not reachable(hid):
        raise ValueError("The key was installed but the key login failed: check the server's sshd settings")
    return {**get_host(hid), "public_key": None}


def remove_host(hid):
    """Forget a host: its key leaves the remote authorized_keys (if reachable), the vault and the agent."""
    import vault
    h = get_host(hid)
    if not h:
        raise ValueError("unknown host")
    if any(x["id"] == hid and x["projects"] for x in list_hosts()):
        raise ValueError("projects still use this host")
    pub = h["public_key"].split()[1]
    try:
        ssh(hid, f"sed -i '\\#{pub}#d' ~/.ssh/authorized_keys", timeout=15)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        pass        # unreachable or blocked: the key stays in that authorized_keys (say so)
    _run(["ssh-add", "-d", "-"], input=h["public_key"] + "\n", capture_output=True, text=True, timeout=10)
    for s in vault.list_secrets():
        if s["name"] == h["vault_entry"]:
            vault.delete_secret(s["id"])
    with _db() as c:
        c.execute("DELETE FROM hosts WHERE id=?", (hid,))
    subprocess.run(["ssh-keygen", "-R", alias(hid), "-f", str(MASTER_KNOWN_HOSTS)], capture_output=True)
    write_ssh_config()


# ---------- on the host ----------

def machine_info(hid):
    script = r'''export PATH="$HOME/.local/bin:$PATH"
echo "os=$(uname -s) $(uname -r)"; echo "arch=$(uname -m)"; echo "home=$HOME"
echo "disk=$(df -Pk "$HOME" | awk 'NR==2{print $4*1024}')"
for t in git curl tar xz node python3 claude pi; do printf "%s=" "$t"; command -v "$t" >/dev/null 2>&1 && echo yes || echo no; done'''
    r = ssh(hid, f"bash -c {shlex.quote(script)}", timeout=30)
    if r.returncode != 0:
        raise ValueError((r.stderr or "cannot run commands on the host").strip()[-300:])
    return dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)


def list_dirs(hid, path=""):
    """Sub-folders of `path` (default: home) on the host, one level, hidden ones left out."""
    script = ('cd -- "${1:-$HOME}" 2>/dev/null || exit 3; pwd; '
              'find . -mindepth 1 -maxdepth 1 -type d ! -name ".*" -printf "%f\\n" 2>/dev/null | sort | head -500')
    r = ssh(hid, f"bash -c {shlex.quote(script)} _ {shlex.quote(path)}", timeout=20)
    if r.returncode == 3:
        raise ValueError(f"no such folder: {path}")
    if r.returncode != 0:
        raise ValueError((r.stderr or "cannot list folders").strip()[-300:])
    lines = r.stdout.splitlines()
    return {"path": lines[0] if lines else path, "dirs": lines[1:]}


# Folders left out of the copy and the sync (same list as SYNC_IGNORES, plus git's own data).
_SIZE_PRUNE = [".git", "node_modules", ".venv", "venv", "__pycache__", ".cache"]


def dir_size(hid, path):
    """What syncing `path` would copy to Ork: {path, files, bytes, partial, free_ork, ignored}.
    One `find` pass on the host, capped at 45 s (partial=True when it was cut short)."""
    prune = " -o ".join(f"-name {shlex.quote(n)}" for n in _SIZE_PRUNE)
    script = ('set -o pipefail; cd -- "$1" 2>/dev/null || exit 3; pwd; '
              f'out=$(timeout 45 find . -path ./.ork -prune -o \\( {prune} \\) -prune -o '
              '-type f ! -name "*.pyc" -printf "%s\\n" 2>/dev/null'
              ' | awk \'{n++; s+=$1} END {printf "%d %.0f", n, s}\'); '
              'rc=$?; echo "$out"; echo "rc=$rc"')
    r = ssh(hid, f"bash -c {shlex.quote(script)} _ {shlex.quote(path)}", timeout=70)
    if r.returncode == 3:
        raise ValueError(f"no such folder: {path}")
    lines = r.stdout.splitlines()
    if len(lines) < 3:
        raise ValueError((r.stderr or "cannot measure the folder").strip()[-300:])
    files, size = (int(float(x)) for x in lines[1].split())
    import shutil
    return {"path": lines[0], "files": files, "bytes": size, "partial": lines[2] == "rc=124",
            "free_ork": shutil.disk_usage(config.UPLOAD_DIR).free,
            "ignored": _SIZE_PRUNE + ["*.pyc"]}


def project_syncs(slug):
    """False for a remote project created without the copy/sync on Ork."""
    try:
        with _db() as c:
            r = c.execute("SELECT remote_sync FROM projects WHERE id=?", (slug,)).fetchone()
    except sqlite3.Error:
        return True
    return not r or r[0] != 0


def make_dir(hid, path):
    r = ssh(hid, f"mkdir -p -- {shlex.quote(path)} && cd -- {shlex.quote(path)} && pwd", timeout=20)
    if r.returncode != 0:
        raise ValueError((r.stderr or "cannot create the folder").strip()[-300:])
    return r.stdout.strip()


def remote_detect(hid, binary):
    r = ssh(hid, f'export PATH="$HOME/.local/bin:$PATH"; command -v {shlex.quote(binary)} >/dev/null && '
                 f'{shlex.quote(binary)} --version 2>/dev/null | head -1', timeout=30)
    return {"installed": r.returncode == 0, "version": r.stdout.strip()[:80]}


def run_script(hid, script, log, timeout=900):
    """Run a provisioning script on the host (bash on stdin), output into the open log file."""
    ensure_agent()
    p = _run(["/usr/bin/ssh", "-F", str(SSH_CONFIG), "-T", alias(hid), "bash -s"],
             input=script, stdout=log, stderr=subprocess.STDOUT, text=True, timeout=timeout)
    return p.returncode


# ---------- Mutagen ----------

def mutagen_recipe():
    return f"""set -euo pipefail
v={MUTAGEN_VERSION}
d="{MUTAGEN_DIR}"
tmp=$(mktemp -d)
base=https://github.com/mutagen-io/mutagen/releases/download/$v
f=mutagen_linux_amd64_$v.tar.gz
curl -fsSL "$base/SHA256SUMS" -o "$tmp/SHA256SUMS"
curl -fsSL "$base/$f" -o "$tmp/$f"
(cd "$tmp" && grep " $f\\$" SHA256SUMS | sha256sum -c -)
mkdir -p "$d"
tar -xzf "$tmp/$f" -C "$d"
rm -rf "$tmp"
"$d/mutagen" version
"""


def _menv():
    return {"MUTAGEN_DATA_DIRECTORY": str(MUTAGEN_DATA), "MUTAGEN_SSH_PATH": str(WRAP_DIR),
            "MUTAGEN_DISABLE_AUTOSTART": "1"}


def mutagen(*args, timeout=120):
    return _run([str(MUTAGEN_BIN), *args], extra_env=_menv(), capture_output=True, text=True,
                timeout=timeout)


_mutagen_ok = False


def mutagen_installed():
    """Mutagen lives in the harness user's HOME, which Ork may not see into: ask that side."""
    global _mutagen_ok
    if not _mutagen_ok:
        _mutagen_ok = _run(["test", "-x", str(MUTAGEN_BIN)], capture_output=True, timeout=10).returncode == 0
    return _mutagen_ok


def ensure_mutagen():
    """Install Mutagen if missing, start its daemon in its own scope (survives Ork restarts)."""
    global _mutagen_ok
    if not mutagen_installed():
        r = _run(["bash", "-c", mutagen_recipe()], capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise ValueError("cannot install Mutagen: " + (r.stderr or r.stdout).strip()[-300:])
        _mutagen_ok = True
    ensure_agent()
    # Autostart is off: `sync list` fails when no daemon runs. ("daemon start" would start it as
    # a child of the caller, inside the caller's cgroup: it must get its own scope instead.)
    if mutagen("sync", "list", timeout=10).returncode == 0:
        return
    # A transient system service (not a scope: "daemon run" stays in the foreground), so the
    # daemon has its own cgroup, survives Ork restarts and is restarted if it crashes.
    # User mode: a service of the harness user's manager, so the daemon writes the project
    # folders as that user.
    env = {**_ssh_env(), **_menv()}
    subprocess.run([*config.systemctl_cmd("harness"), "reset-failed", config.unit("mutagen") + ".service"],
                   capture_output=True, timeout=15)
    subprocess.run([*config.systemd_run_cmd("harness"), f"--unit={config.unit('mutagen')}", "--quiet", "--collect",
                    "--description=Mutagen daemon of Ork (sync of remote projects)",
                    "-p", "Restart=on-failure",
                    *[f"--setenv={k}={v}" for k, v in env.items()
                      if k in ("SSH_AUTH_SOCK", "MUTAGEN_DATA_DIRECTORY", "MUTAGEN_SSH_PATH", "PATH", "HOME")],
                    str(MUTAGEN_BIN), "daemon", "run"],
                   capture_output=True, timeout=15)
    for _ in range(50):
        if mutagen("sync", "list", timeout=10).returncode == 0:
            return
        time.sleep(0.2)
    raise ValueError("the Mutagen daemon does not start")


def sync_name(slug):
    return f"ork-{slug}"


def sync_create(slug, hid, remote_dir, local_dir):
    ensure_mutagen()
    # Ork's side (alpha): files and folders the shared group can use (Mutagen's default is
    # 0600/0700, which Ork could not read in user mode); the folders stay setgid by inheritance.
    args = ["sync", "create", "--name", sync_name(slug), "--sync-mode", "two-way-safe",
            "--ignore-vcs", "--label", f"ork-project={slug}",
            "--default-file-mode-alpha", "0664", "--default-directory-mode-alpha", "0775"]
    for ig in SYNC_IGNORES:
        args += ["--ignore", ig]
    r = mutagen(*args, str(local_dir), f"{alias(hid)}:{remote_dir}", timeout=240)
    if r.returncode != 0:
        raise ValueError("Mutagen: " + (r.stderr or r.stdout).strip()[-400:])


def sync_terminate(slug):
    """Stop a project's sync. Returns True when no session is left (must hold before Ork deletes
    its copy: a live session would delete the files on the host too)."""
    if not mutagen_installed():
        return True
    mutagen("sync", "terminate", sync_name(slug), timeout=30)
    return mutagen("sync", "list", sync_name(slug), timeout=15).returncode != 0


def sync_flush(slug):
    if mutagen_installed():
        mutagen("sync", "flush", sync_name(slug), timeout=60)


def sync_status(slug):
    """{state, conflicts, problems, last_error} of a project's sync (state "" = no session)."""
    if not mutagen_installed():
        return {"state": ""}
    r = mutagen("sync", "list", "--template", "{{ json . }}", sync_name(slug), timeout=15)
    if r.returncode != 0:
        return {"state": ""}
    try:
        s = (json.loads(r.stdout) or [{}])[0]
    except (ValueError, IndexError):
        return {"state": ""}
    return {"state": s.get("status", ""), "paused": s.get("paused", False),
            "conflicts": len(s.get("conflicts") or []),
            "problems": len((s.get("alpha") or {}).get("scanProblems") or [])
            + len((s.get("beta") or {}).get("scanProblems") or []),
            "last_error": s.get("lastError", ""),
            "connected": (s.get("beta") or {}).get("connected", False)}


# ---------- setting up a remote project (background job) ----------

LOG_DIR = config.ORK_HOME / "logs"


def _state_file(slug):
    # In the project's .ork/ (not synced, not in git): the chat launcher reads it too.
    return config.UPLOAD_DIR / slug / ".ork" / "remote-setup.json"


def setup_state(slug):
    """{"state": running|done|failed, "step": str, "started": t} of a remote project's setup."""
    try:
        st = json.loads(_state_file(slug).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if st.get("state") == "running" and time.time() - st.get("beat", 0) > 120:
        st.update(state="failed", step="interrupted (Ork restarted during the setup)")
    return st


def _save_state(slug, st):
    f = _state_file(slug)
    f.parent.mkdir(parents=True, exist_ok=True)
    st["beat"] = time.time()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st), encoding="utf-8")
    tmp.replace(f)


def setup_log(slug, n=12000):
    try:
        return (LOG_DIR / f"remote-{slug}.log").read_text(encoding="utf-8", errors="replace")[-n:]
    except OSError:
        return ""


def start_setup(slug, adapter, local_dir, finish):
    """Prepare a remote project in a thread: folder, harness install, first copy, Mutagen sync.
    `finish(slug)` (Ork's side: project file, git, context) runs after the first copy."""
    import threading
    host, remote_dir = project_remote(slug)
    if not host:
        raise ValueError("not a remote project")
    _save_state(slug, {"state": "running", "step": "starting", "started": time.time()})
    threading.Thread(target=_run_setup, args=(slug, host, remote_dir, adapter, Path(local_dir), finish),
                     daemon=True).start()


def _run_setup(slug, host, remote_dir, adapter, local_dir, finish):
    LOG_DIR.mkdir(exist_ok=True)
    import threading
    st = setup_state(slug)
    stop = threading.Event()

    def heartbeat():         # long steps (install, first copy) keep the state "alive"
        while not stop.wait(30):
            _save_state(slug, st)
    threading.Thread(target=heartbeat, daemon=True).start()
    try:
        _setup_steps(slug, host, remote_dir, adapter, local_dir, finish, st)
    finally:
        stop.set()


def _setup_steps(slug, host, remote_dir, adapter, local_dir, finish, st):
    with open(LOG_DIR / f"remote-{slug}.log", "w", encoding="utf-8") as log:
        def step(text):
            st["step"] = text
            _save_state(slug, st)
            log.write(f"\n== {text}\n")
            log.flush()
        try:
            hid = host["id"]
            step(f"checking {host['user']}@{host['host']}")
            info = machine_info(hid)
            log.write(json.dumps(info) + "\n")
            missing = [t for t in ("curl", "tar") if info.get(t) != "yes"]
            if missing:
                raise ValueError(f"missing on the host: {', '.join(missing)}")
            step(f"folder {remote_dir}")
            make_dir(hid, remote_dir)
            if not remote_detect(hid, adapter.binary)["installed"]:
                step(f"installing {adapter.label} on the host")
                if not adapter.recipe("install"):
                    raise ValueError(f"{adapter.label} cannot be installed by Ork")
                log.flush()
                if run_script(hid, "set -euo pipefail\n" + adapter.recipe("install"), log) != 0:
                    raise ValueError(f"the install of {adapter.label} failed (see above)")
            if not project_syncs(slug):
                # No copy on Ork: only the project file travels (Ork's rules for the harness).
                pf = adapter.project_file
                step("project file only (no sync)")
                _run(["rsync", "-ltO", "--chmod=Fug+rw", "-e", str(WRAP_DIR / "ssh"), "--ignore-missing-args",
                      f"{alias(hid)}:{remote_dir}/{pf}", f"{local_dir}/"],
                     stdout=log, stderr=subprocess.STDOUT, text=True, timeout=120)
                finish(slug)
                r = _run(["rsync", "-ltO", "--chmod=Fug+rw", "-e", str(WRAP_DIR / "ssh"), f"{local_dir}/{pf}",
                          f"{alias(hid)}:{remote_dir}/"],
                         stdout=log, stderr=subprocess.STDOUT, text=True, timeout=120)
                if r.returncode != 0:
                    raise ValueError("cannot write the project file on the host (see above)")
                st.update(state="done", step="ready (no sync)")
                _save_state(slug, st)
                log.write("\n== done (no sync)\n")
                return
            step("first copy from the host")
            excludes = [x for ig in SYNC_IGNORES if not ig.startswith("!")
                        for x in ("--exclude", ig)]
            # -rlt, not -a: the copy belongs to this side's user, not to the host's uid, and keeps
            # this side's modes (no -p: the project folder must stay setgid, folders Ork made stay
            # Ork's); new files are readable and writable by the shared group (Ork in user mode).
            # -O: the project folder's own times are not this side's to set.
            r = _run(["rsync", "-rltO", "--chmod=Dug+rwx,Fug+rw", "-e", str(WRAP_DIR / "ssh"), "--exclude", ".git/",
                      *excludes, f"{alias(hid)}:{remote_dir}/", f"{local_dir}/"],
                     stdout=log, stderr=subprocess.STDOUT, text=True, timeout=1800)
            if r.returncode != 0:
                raise ValueError("the first copy failed (see above)")
            step("project file and git on Ork")
            finish(slug)
            step("starting the two-way sync (Mutagen)")
            sync_create(slug, hid, remote_dir, local_dir)
            sync_flush(slug)
            st.update(state="done", step="synced")
            _save_state(slug, st)
            log.write("\n== done\n")
        except Exception as e:          # noqa: BLE001 — every failure must reach the UI
            log.write(f"\n== failed: {e}\n")
            st.update(state="failed", step=str(e)[:300])
            _save_state(slug, st)
