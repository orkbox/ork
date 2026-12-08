"""Ork Services page backend: the long-running apps of the projects.

Discovers the systemd units that serve project apps: units written by appctl.py for this
installation, plus any unit whose WorkingDirectory is inside one of the service roots
(ORK_SERVICE_ROOTS, a colon-separated list of folders; default: the projects folder).
For each one it reports state, memory, restarts, listening ports, the public nginx route and a
local HTTP health check. It also lists nginx routes whose port nothing listens on (the "502"
case) and the timers that start these units.
"""
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from urllib.parse import urlparse
from pathlib import Path

import config

# The apps' units: system units in root mode; the harness user's own units in user mode
# (Ork itself is then a unit of the service user's manager).
UNIT_DIR = config.unit_dir("harness")
_ORK = str(config.CODE_DIR)
SERVICE_ROOTS = [r.rstrip("/") + "/" for r in
                 (os.environ.get("ORK_SERVICE_ROOTS") or str(config.UPLOAD_DIR)).split(":") if r]
NGINX_SITES = Path("/etc/nginx/sites-enabled")
META_PREFIX = "# ork-app: "
UNIT_RE = re.compile(r"^[a-zA-Z0-9@._-]+$")
# Ork itself is shown, but never stopped/restarted from its own page.
READONLY = {config.INSTANCE}
SHOW_PROPS = ("Description", "ActiveState", "SubState", "MainPID", "MemoryCurrent",
              "MemoryMax", "NRestarts", "ActiveEnterTimestamp", "WorkingDirectory",
              "StandardOutput", "UnitFileState", "Type", "Result", "ExecMainExitTimestamp")


def _run(args, timeout=10):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout)


def _unit_meta(path):
    meta, workdir, log = None, "", ""
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(META_PREFIX):
                try:
                    meta = json.loads(line[len(META_PREFIX):])
                except ValueError:
                    pass
            elif line.startswith("WorkingDirectory="):
                workdir = line.split("=", 1)[1].strip()
            elif line.startswith("StandardOutput=append:"):
                log = line.split(":", 1)[1].strip()
    except OSError:
        pass
    return meta, workdir, log


def app_units():
    """name -> {meta, workdir, log} for the units this page manages."""
    out = {}
    for p in sorted(UNIT_DIR.glob("*.service")):
        meta, workdir, log = _unit_meta(p)
        ours = meta is not None and meta.get("instance", "ork") == config.INSTANCE
        if ours or (meta is None and any(workdir.startswith(r) for r in SERVICE_ROOTS)):
            out[p.stem] = {"meta": meta or {}, "workdir": workdir,
                           "log": (meta or {}).get("log") or log}
    out[config.INSTANCE] = {"meta": {}, "workdir": _ORK, "log": ""}
    return out


def _manager(unit):
    return "service" if unit == config.INSTANCE else "harness"


def _show_many(units):
    """unit -> properties, one systemctl call per manager (in user mode each harness call is
    a sudo)."""
    out = {}
    for mgr in ("service", "harness"):
        names = [u for u in units if _manager(u) == mgr]
        if not names:
            continue
        r = _run([*config.systemctl_cmd(mgr), "show", "--timestamp=unix", *names,
                  *[f"-p{p}" for p in SHOW_PROPS]], timeout=30)
        blocks = r.stdout.split("\n\n")
        for name, block in zip(names, blocks):
            d = {}
            for line in block.splitlines():
                if "=" in line:
                    k, v = line.split("=", 1)
                    d[k] = v
            out[name] = d
    return out


def _show(unit):
    return _show_many([unit]).get(unit, {})


def _listening():
    """port -> unit name, from the listening sockets' process cgroups."""
    r = _run(["ss", "-ltnpH"])
    ports = {}
    for line in r.stdout.splitlines():
        cols = line.split()
        if len(cols) < 4:
            continue
        local = cols[3]
        port = local.rsplit(":", 1)[-1]
        for pid in re.findall(r"pid=(\d+)", line):
            try:
                cg = Path(f"/proc/{pid}/cgroup").read_text()
            except OSError:
                continue
            m = re.search(r"/([^/\n]+)\.(service|scope)\n?$", cg.strip() + "\n")
            if m and port.isdigit():
                ports.setdefault(int(port), m.group(1))
    return ports


def nginx_routes():
    """[(public url, local port)] from the enabled nginx sites (read-only)."""
    routes = []
    for f in sorted(NGINX_SITES.glob("*")):
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        server_name = ""
        loc = None
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            m = re.match(r"server_name\s+([^;\s]+)", line)
            if m:
                server_name = m.group(1)
            m = re.match(r"location\s+(?:[=~^]+\s*)?(\S+)\s*\{", line)
            if m:
                loc = m.group(1)
            m = re.search(r"proxy_pass\s+https?://(?:127\.0\.0\.1|localhost):(\d+)", line)
            if m and loc is not None and server_name:
                url = f"https://{server_name}{loc}"
                if (url, int(m.group(1))) not in routes:
                    routes.append((url, int(m.group(1))))
    return routes


def _health(port):
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{port}/", method="GET")
        with urllib.request.urlopen(req, timeout=3) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def _int(v):
    return int(v) if str(v).isdigit() else None


def _ts(v):
    """systemctl --timestamp=unix value ("@1793044629") -> epoch seconds."""
    return int(v[1:]) if v.startswith("@") and v[1:].isdigit() else None


def _short(desc):
    """Drop the "(serves https://…)" / "(Ork app, …)" tails: shown in their own column."""
    d = re.sub(r"\s*\((?:serves|Ork app)[^)]*\)", "", desc).strip()
    return d.rstrip(" ·-—")


def host_stats():
    mem = {}
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            mem[k] = int(v.split()[0]) * 1024
    except (OSError, ValueError):
        pass
    du = shutil.disk_usage("/")
    try:
        load = Path("/proc/loadavg").read_text().split()[:3]
    except OSError:
        load = []
    return {"mem_total": mem.get("MemTotal"), "mem_available": mem.get("MemAvailable"),
            "swap_total": mem.get("SwapTotal"), "swap_free": mem.get("SwapFree"),
            "disk_total": du.total, "disk_free": du.free, "load": load,
            "cpus": os.cpu_count()}


def list_services():
    units = app_units()
    listening = _listening()
    routes = nginx_routes()
    timers = list_timers()
    services = []
    shown = _show_many(list(units))
    for name, info in units.items():
        st = shown.get(name, {})
        desc = st.get("Description", "")
        ports = sorted(p for p, u in listening.items() if u == name)
        if not ports and info["meta"].get("port"):
            ports = [int(info["meta"]["port"])]
        urls = [u for u, p in routes if p in ports]
        # A stopped app has no socket: recognise its route from the unit itself.
        for u, p in routes:
            whole = re.search(re.escape(u) + r"(?![\w/.-])", desc)  # not just a prefix
            if u not in urls and (whole or u == info["meta"].get("url")):
                urls.append(u)
                ports = sorted(set(ports) | {p})
        if info["meta"].get("url") and info["meta"]["url"] not in urls:
            urls.insert(0, info["meta"]["url"])
        workdir = info["workdir"]
        project = info["meta"].get("project") or ""
        m = re.match(re.escape(str(config.UPLOAD_DIR)) + r"/([a-z0-9_-]+)", workdir)
        if not project and m:
            project = m.group(1)
        kind = "ork" if name == config.INSTANCE else "job" if st.get("Type") == "oneshot" else "app"
        timer = next((t for t in timers if t["activates"] == f"{name}.service"), None)
        active = st.get("ActiveState", "")
        services.append({
            "name": name,
            "kind": kind,
            "description": _short(desc),
            "active": active,
            "sub": st.get("SubState", ""),
            "since": _ts(st.get("ActiveEnterTimestamp", "")),
            "last_exit": _ts(st.get("ExecMainExitTimestamp", "")),
            "result": st.get("Result", ""),
            "memory": _int(st.get("MemoryCurrent")),
            "memory_max": _int(st.get("MemoryMax")),
            "restarts": _int(st.get("NRestarts")) or 0,
            "enabled": st.get("UnitFileState", ""),
            "type": st.get("Type", ""),
            "project": project,
            "ports": ports,
            "urls": urls,
            "health": _health(ports[0]) if ports and kind == "app" and active == "active" else None,
            "timer": timer,
            "managed": bool(info["meta"]),
            "readonly": name in READONLY,
        })
    # nginx routes pointing at a port that no unit claims: the user sees a 502.
    known_ports = {p for s in services for p in s["ports"]}
    # Only this installation's routes: its own domain, or a port declared by one of its apps
    # (other installations and sites on the same host are not its business).
    own_host = urlparse(config.effective()["public_url"]).hostname
    app_ports = {int(i["meta"]["port"]) for i in units.values() if str(i["meta"].get("port", "")).isdigit()}
    dead_routes = [{"url": u, "port": p} for u, p in routes
                   if p not in listening and p not in known_ports
                   and (urlparse(u).hostname == own_host or p in app_ports)]
    return {"services": services, "dead_routes": dead_routes, "host": host_stats()}


def list_timers():
    r = _run([*config.systemctl_cmd("harness"), "list-timers", "--all", "--no-legend", "--plain",
              "-o", "json"], timeout=30)
    try:
        rows = json.loads(r.stdout or "[]")
    except ValueError:
        return []
    keep = []
    for t in rows:
        unit = t.get("unit", "")
        stem = unit.rsplit(".", 1)[0]
        if (UNIT_DIR / unit).exists() and not stem.startswith(("apt-", "certbot", "dpkg")):
            # list-timers reports microseconds since the epoch
            keep.append({"unit": unit, "activates": t.get("activates", ""),
                         "next": (t.get("next") or 0) // 1_000_000 or None,
                         "last": (t.get("last") or 0) // 1_000_000 or None})
    return keep


def check_unit(name):
    if not UNIT_RE.match(name or "") or name not in app_units():
        raise ValueError("unknown service")


def action(name, verb):
    check_unit(name)
    if verb not in ("restart", "start", "stop"):
        raise ValueError("invalid action")
    if name in READONLY:
        raise ValueError("Ork cannot be managed from its own page")
    if _show(name).get("Type") == "oneshot":
        # A job: "start" runs it once now; its schedule belongs to its timer.
        if verb != "start":
            raise ValueError("a job can only be run")
        r = _run([*config.systemctl_cmd("harness"), "start", "--no-block", name], timeout=30)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip() or "start failed")
        return
    # Stopping from the page also disables the unit (it must not come back at
    # boot); starting enables it again. Restart leaves the boot setting alone.
    cmd = {"stop": ["disable", "--now"], "start": ["enable", "--now"]}.get(verb, [verb])
    r = _run([*config.systemctl_cmd("harness"), *cmd, name], timeout=60)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip() or f"{verb} failed")


def logs(name, lines=200):
    check_unit(name)
    log = app_units()[name]["log"]
    if log and Path(log).is_file():
        r = _run(["tail", "-n", str(lines), log])
        return {"source": log, "text": r.stdout}
    jr = config.as_harness(["journalctl", "--user"]) if config.USER_MODE and _manager(name) == "harness" \
        else ["journalctl", "--user"] if config.USER_MODE else ["journalctl"]
    r = _run([*jr, "-u", name, "-n", str(lines), "--no-pager", "-o", "short-iso"], timeout=30)
    return {"source": f"journalctl -u {name}", "text": r.stdout}
