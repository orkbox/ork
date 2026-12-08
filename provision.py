"""Install, update and uninstall harnesses on demand (Settings → Services, new-project wizard).

Nothing is bundled with Ork. Each adapter (harnesses/) carries a fixed recipe: a bash
script that installs into the user's home (no apt, no sudo, nothing in /etc). Ork only
runs those scripts, never a command typed in the UI, one job at a time, in a systemd scope
with a memory limit and a timeout. Output goes to logs/harness-<id>.log.

Harnesses on Node share one runtime managed here (RUNTIMES_DIR/node22).
"""
import subprocess
import threading
import time

import config
import harnesses
from harnesses.base import Harness

RUNTIMES_DIR = config.HARNESS_HOME / ".local" / "share" / "ork-runtimes"
NODE22 = RUNTIMES_DIR / "node22"
LOG_DIR = config.ORK_HOME / "logs"
JOB_TIMEOUT = 900          # s
JOB_MEMORY = "1G"
ACTIONS = ("install", "update", "uninstall")

_lock = threading.Lock()
_job = {}                  # the current or last job: id, action, state, rc, started, ended


# Paths inside recipes are relative to $HOME, so the same script installs on a remote machine.
NODE22_REL = ".local/share/ork-runtimes/node22"


def node_snippet():
    """Bash that makes sure the shared Node 22 runtime exists (official tarball, checksum verified)."""
    return """
NODE_DIR="$HOME/""" + NODE22_REL + """"
if [ ! -x "$NODE_DIR/bin/node" ]; then
  case "$(uname -m)" in x86_64) arch=x64;; aarch64|arm64) arch=arm64;; *) echo "unsupported CPU $(uname -m)"; exit 1;; esac
  echo "== Node 22 runtime -> $NODE_DIR ($arch)"
  tmp=$(mktemp -d)
  base=https://nodejs.org/dist/latest-v22.x
  curl -fsSL "$base/SHASUMS256.txt" -o "$tmp/SHASUMS256.txt"
  f=$(grep -o "node-v22[0-9.]*-linux-$arch\\.tar\\.xz" "$tmp/SHASUMS256.txt" | head -1)
  [ -n "$f" ] || { echo "no Node 22 build for linux-$arch"; exit 1; }
  curl -fsSL "$base/$f" -o "$tmp/$f"
  (cd "$tmp" && grep " $f\\$" SHASUMS256.txt | sha256sum -c -)
  mkdir -p "$NODE_DIR"
  tar -xJf "$tmp/$f" -C "$NODE_DIR" --strip-components=1
  rm -rf "$tmp"
fi
export PATH="$NODE_DIR/bin:$PATH"
echo "node $(node --version)"
"""


def npm_recipe(package, binary, action):
    """Install/update/uninstall an npm CLI on the shared Node 22 runtime, with a wrapper in
    ~/.local/bin that puts that runtime first on PATH (the CLI's #!/usr/bin/env node finds it)."""
    node = "$HOME/" + NODE22_REL
    if action in ("install", "update"):
        return node_snippet() + f"""
echo "== npm install -g {package}@latest"
npm install -g --no-fund --no-audit {package}@latest
npm cache clean --force 2>/dev/null || true   # these packages are hundreds of MB: no second copy
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/{binary}" <<WRAP
#!/bin/sh
# {binary}, installed by Ork on its Node 22 runtime.
PATH="{node}/bin:\\$PATH" exec "{node}/bin/{binary}" "\\$@"
WRAP
chmod +x "$HOME/.local/bin/{binary}"
"$HOME/.local/bin/{binary}" --version
"""
    if action == "uninstall":
        return f"""
export PATH="{node}/bin:$PATH"
npm uninstall -g {package} || true
rm -f "$HOME/.local/bin/{binary}"
echo "{binary} removed (its settings and chats are kept)"
"""
    return ""


def available(h):
    """Actions offered for a harness right now."""
    if h.status != "ready" or not h.recipe("install"):
        return []
    if not h.detect()["installed"]:
        return ["install"]
    acts = ["update"] if h.recipe("update") else []
    if h.recipe("uninstall") and not projects_using(h.id):
        acts.append("uninstall")
    return acts


def projects_using(hid):
    import sqlite3
    try:
        with sqlite3.connect(config.DB_FILE) as c:
            return [r[0] for r in c.execute("SELECT id FROM projects WHERE harness=?", (hid,))]
    except sqlite3.Error:
        return []


def log_path(hid):
    return LOG_DIR / f"harness-{hid}.log"


def status():
    with _lock:
        return dict(_job)


def log_tail(hid, n=12000):
    try:
        return log_path(hid).read_text(encoding="utf-8", errors="replace")[-n:]
    except OSError:
        return ""


def start(hid, action):
    """Start a job in the background; raises ValueError when it cannot run."""
    h = harnesses.REGISTRY.get(hid)
    if not h or action not in ACTIONS:
        raise ValueError("unknown harness or action")
    if action not in available(h):
        raise ValueError(f"{action} is not available for {h.label}")
    with _lock:
        if _job.get("state") == "running":
            raise ValueError(f"another job is running ({_job['id']} {_job['action']})")
        _job.clear()
        _job.update(id=hid, action=action, state="running", rc=None,
                    started=time.time(), ended=None)
    script = "set -euo pipefail\n" + h.recipe(action)
    threading.Thread(target=_run, args=(h, action, script), daemon=True).start()
    return status()


def _run(h, action, script):
    LOG_DIR.mkdir(exist_ok=True)
    rc = -1
    with open(log_path(h.id), "w", encoding="utf-8") as log:
        log.write(f"# {action} {h.label} — {time.strftime('%Y-%m-%d %H:%M:%S')}\n{script}\n# ---- output\n")
        log.flush()
        # As the harness user in user mode: the tools install into its home.
        cmd = [*config.systemd_run_cmd("harness"), "--scope", "--quiet", "--collect",
               f"--unit={config.unit('harness')}-{h.id}-{int(time.time())}", "-p", f"MemoryMax={JOB_MEMORY}",
               "--", "timeout", str(JOB_TIMEOUT), "bash", "-c", script]
        try:
            rc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                cwd=str(config.HARNESS_HOME), env={**_env(), "HOME": str(config.HARNESS_HOME)}).returncode
        except OSError as e:
            log.write(f"\ncannot start: {e}\n")
        log.write(f"\n# exit code {rc}\n")
    Harness._versions.clear()       # versions and model lists are probed again
    h.forget()
    if rc == 0 and action != "uninstall":
        try:                        # deliver Ork's rules and /wrap to the new tool
            import context
            context.write_all()
        except Exception as e:      # noqa: BLE001
            print(f"context after {action} of {h.id}: {e}", flush=True)
    with _lock:
        _job.update(state="done" if rc == 0 else "failed", rc=rc, ended=time.time())


def _env():
    import os
    env = dict(os.environ)
    env["PATH"] = f"{config.HARNESS_HOME}/.local/bin:" + env.get("PATH", "/usr/bin:/bin")
    return env
