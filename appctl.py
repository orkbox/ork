#!/usr/bin/env python3
"""appctl — install and manage the long-running web apps of Ork projects.

Every app that must stay up becomes a systemd unit with Restart=always, a memory
limit, a log file inside the project and its API keys injected from the Ork vault
(so no secret is ever written into the unit file).

    appctl.py install NAME --project SLUG --port N --exec "CMD" [--keys K1,K2]
                      [--memory 600M] [--desc TEXT] [--url URL] [--log REL]
                      [--workdir REL] [--env K=V ...] [--no-start]
    appctl.py list
    appctl.py status|logs|restart|start|stop NAME
    appctl.py uninstall NAME

Units written by this tool carry a `# ork-app:` header line with their metadata;
Ork's Services page reads it. In user mode the apps are units of the harness user's own
systemd manager (~/.config/systemd/user); --keys reads the entries assigned to the project
through Ork (vault.py exec), so an app gets only what its project may use.
"""
import argparse
import os
import json
import re
import shlex
import subprocess
import sys
import getpass

import config

UNIT_DIR = config.unit_dir("harness")
UPLOAD_DIR = config.UPLOAD_DIR
VAULT = str(config.CODE_DIR / "vault.py")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
MEM_RE = re.compile(r"^\d+[KMG]$")
META_PREFIX = "# ork-app: "
# Units that are Ork itself or system plumbing: never managed from here.
PROTECTED = {config.INSTANCE, config.unit("tmux"), config.unit("kb"), config.unit("mutagen"),
             "nginx", "postgresql", "ssh", "sshd"}


def mine(meta):
    """True for units written by this installation (units without the field predate it)."""
    return meta is not None and meta.get("instance", "ork") == config.INSTANCE


def unit_path(name):
    return UNIT_DIR / f"{name}.service"


def read_meta(path):
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(META_PREFIX):
                return json.loads(line[len(META_PREFIX):])
    except (OSError, ValueError):
        pass
    return None


def systemctl(*args, check=True):
    return subprocess.run([*config.systemctl_cmd("harness"), *args], check=check,
                          capture_output=True, text=True)


def mem_high(limit):
    n, unit = int(limit[:-1]), limit[-1]
    return f"{max(1, n * 85 // 100)}{unit}"


def build_unit(a):
    pdir = UPLOAD_DIR / a.project
    workdir = (pdir / a.workdir).resolve() if a.workdir else pdir.resolve()
    argv = shlex.split(a.exec)
    if not argv:
        sys.exit("--exec is empty")
    # systemd wants an absolute executable. Make it absolute without resolving
    # symlinks: a venv's bin/python is a symlink, and following it drops the venv.
    if "/" in argv[0] and not argv[0].startswith("/"):
        argv[0] = os.path.normpath(workdir / argv[0])
    keys = [k for k in (a.keys or "").split(",") if k]
    if keys:
        argv = ["/usr/bin/python3", VAULT, "exec", *keys, "--", *argv]
    log = (pdir / (a.log or f"logs/{a.name}.log")).resolve()
    meta = {"instance": config.INSTANCE, "project": a.project, "port": a.port, "url": a.url or "",
            "keys": keys, "log": str(log)}
    env_lines = "".join(f"Environment={shlex.quote(e)}\n" for e in a.env or [])
    return log, f"""{META_PREFIX}{json.dumps(meta)}
[Unit]
Description={a.desc or a.name} (Ork app, project {a.project}, 127.0.0.1:{a.port})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
{"" if config.USER_MODE else f"User={getpass.getuser()}" + chr(10)}WorkingDirectory={workdir}
Environment=HOME={config.HARNESS_HOME}
Environment=PATH={config.SERVICE_PATH}
Environment=ORK_PROJECT_DIR={pdir.resolve()}
{env_lines}ExecStart={" ".join(shlex.quote(x) for x in argv)}
Restart=always
RestartSec=3
MemoryHigh={mem_high(a.memory)}
MemoryMax={a.memory}
StandardOutput=append:{log}
StandardError=append:{log}

[Install]
WantedBy={"default.target" if config.USER_MODE else "multi-user.target"}
"""


def cmd_install(a):
    if not NAME_RE.match(a.name) or a.name in PROTECTED:
        sys.exit(f"invalid name: {a.name}")
    if config.is_seat(a.project) or (config.SEATS_DIR / a.project).exists() or \
            (config.SEAT_UID is not None and os.geteuid() == config.SEAT_UID):
        sys.exit("a pool seat project cannot install apps (it works for another Ork: docs/pools.md)")
    if not (UPLOAD_DIR / a.project).is_dir():
        sys.exit(f"no such project: {a.project}")
    if not 19000 <= a.port <= 65535:
        sys.exit("port out of range: use a port above 19000")
    if not MEM_RE.match(a.memory):
        sys.exit("--memory: use a size such as 600M or 1G")
    keys = [k for k in (a.keys or "").split(",") if k]
    if keys:      # the project must be allowed to use them (Vault → Projects)
        import vault
        os.environ["ORK_PROJECT_DIR"] = str((UPLOAD_DIR / a.project).resolve())
        try:
            allowed = {e["name"] for e in vault.client_entries()}
        except RuntimeError as e:
            sys.exit(f"--keys: cannot check the vault: {e}")
        missing = [k for k in keys if k not in allowed]
        if missing:
            sys.exit(f"--keys: {', '.join(missing)} not assigned to project {a.project}: "
                     "ask the user to assign them in the Vault")
    path = unit_path(a.name)
    if path.exists() and not mine(read_meta(path)):
        sys.exit(f"{path} exists and is not managed by this installation: not overwriting it")
    log, text = build_unit(a)
    log.parent.mkdir(parents=True, exist_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    systemctl("daemon-reload")
    if not a.no_start:
        systemctl("enable", "--now", a.name)
        systemctl("restart", a.name)
    print(f"installed {path}")
    print(systemctl("is-active", a.name, check=False).stdout.strip() or "inactive")


def managed_units():
    out = []
    for p in sorted(UNIT_DIR.glob("*.service")):
        meta = read_meta(p)
        if mine(meta):
            out.append((p.stem, meta))
    return out


def cmd_list(_a):
    for name, meta in managed_units():
        state = systemctl("is-active", name, check=False).stdout.strip()
        print(f"{name:24} {state:10} {meta['project']:20} :{meta['port']}  {meta.get('url', '')}")


def require_managed(name):
    path = unit_path(name)
    meta = read_meta(path) if path.exists() else None
    if not mine(meta):
        sys.exit(f"{name}: not an app managed by this installation")
    return path, meta


def cmd_simple(a):
    require_managed(a.name)
    if a.cmd == "status":
        print(systemctl("status", "--no-pager", "-n", "0", a.name, check=False).stdout)
    else:
        # stop/start also switch the start at boot off/on, like the Services page
        cmd = {"stop": ["disable", "--now"], "start": ["enable", "--now"]}.get(a.cmd, [a.cmd])
        systemctl(*cmd, a.name)
        print(f"{a.cmd}: ok")


def cmd_logs(a):
    _, meta = require_managed(a.name)
    subprocess.run(["tail", "-n", str(a.lines), meta["log"]])


def cmd_uninstall(a):
    path, _ = require_managed(a.name)
    systemctl("disable", "--now", a.name, check=False)
    path.unlink()
    systemctl("daemon-reload")
    print(f"removed {path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("install")
    i.add_argument("name")
    i.add_argument("--project", required=True)
    i.add_argument("--port", type=int, required=True)
    i.add_argument("--exec", required=True)
    i.add_argument("--keys", default="")
    i.add_argument("--memory", default=config.get("app_memory"),
                   help="MemoryMax (default: Settings → Prompts → variables, now %(default)s)")
    i.add_argument("--desc", default="")
    i.add_argument("--url", default="")
    i.add_argument("--log", default="")
    i.add_argument("--workdir", default="")
    i.add_argument("--env", action="append")
    i.add_argument("--no-start", action="store_true")
    i.set_defaults(fn=cmd_install)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    for c in ("status", "restart", "start", "stop"):
        s = sub.add_parser(c)
        s.add_argument("name")
        s.set_defaults(fn=cmd_simple)
    lg = sub.add_parser("logs")
    lg.add_argument("name")
    lg.add_argument("-n", "--lines", type=int, default=80)
    lg.set_defaults(fn=cmd_logs)
    u = sub.add_parser("uninstall")
    u.add_argument("name")
    u.set_defaults(fn=cmd_uninstall)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
