#!/usr/bin/env python3
"""CLI of the harness adapters (see harnesses/).

  harness.py shell <slug> <project-dir>   export lines for ork-chat.sh: the commands
                                          that start a new chat / resume the last one
  harness.py list                         the registered harnesses, with install state
  harness.py wait <slug>                  before a chat starts: wait for the harness's remote
                                          endpoint (exit 0 = go, 1 = quit)
  harness.py rpc                          one adapter call for Ork in user mode (JSON on stdin)
  harness.py recipe <id> <action>         the adapter's install/update bash (paths under $HOME):
                                          a root chat installs root's own harness with it
"""
import json
import shlex
import sys
import time

import config
import harnesses


RETRY_DELAYS = (3, 6, 9)   # after the first try: 3 retries, about 30 s in all with 3 s timeouts


def wait(slug):
    """Show "Connecting…" and retry a few times without hammering; then ask the user."""
    import urllib.parse
    from harnesses.endpoints import reachable
    import os
    import hosts
    if not config.DB_FILE.exists() or not os.access(config.DB_FILE, os.R_OK):
        # user mode, chat side: what to wait for comes from the launch file
        rid = os.environ.get("ORK_CHAT_WAIT_REMOTE", "")
        rhost = {"id": rid, "host": rid, "user": ""} if rid else None
        h, cfg = None, {"endpoint": os.environ.get("ORK_CHAT_WAIT_URL", "")}
    else:
        h, cfg = harnesses.project_settings(slug)
        rhost, _ = hosts.project_remote(slug)
    if rhost:
        # A new remote project is set up in the background first (install, first copy, sync).
        while hosts.setup_state(slug).get("state") == "running":
            print(f"Setting up the workspace on {rhost['host']}: {hosts.setup_state(slug).get('step')}…", flush=True)
            time.sleep(5)
        if hosts.setup_state(slug).get("state") == "failed":
            print(f"The setup failed: {hosts.setup_state(slug).get('step')}\nSee the log in the project page.")
        check, host = (lambda: hosts.reachable(rhost["id"], timeout=3)), rhost["host"]
        url = f"{rhost['user']}@{rhost['host']}"
    else:
        url = h.preflight(cfg) if h else cfg["endpoint"]
        if not url:
            return 0
        host = urllib.parse.urlparse(url).netloc
        check = lambda: reachable(url)
    while True:
        for i, delay in enumerate((0, *RETRY_DELAYS)):
            if delay:
                print(f"  not reachable, retry {i}/{len(RETRY_DELAYS)} in {delay} s…", flush=True)
                time.sleep(delay)
            print(f"Connecting to {host}…", flush=True)
            if check():
                return 0
        print(f"\nCannot reach {url}.\nThe machine may be off or busy.")
        try:
            ans = input("[Enter] try again · [s] start the chat anyway · [q] quit: ").strip().lower()
        except EOFError:
            return 1
        if ans == "s":
            return 0
        if ans == "q":
            return 1


def shell_lines(slug, pdir, h, cfg, seat=None):
    """Export lines for ork-chat.sh: how to start a new chat / resume the last one.
    Computed by Ork (it has the database) and written to run/chats/<slug>.env in user mode.
    seat = {"mode": "user"|"test", "settings": path}: a pool seat's chat (run/seat/<slug>.env)."""
    out = []
    try:
        l = h.launch(pdir, cfg)
    except NotImplementedError as e:
        return f"ORK_CHAT_ERROR={shlex.quote(str(e))}\n"
    if seat:
        # The seat user has its own HOME and harness install: the binary by name (its PATH), the
        # harness's seat flags (locked settings, never a permission-skipping flag), resume by flag.
        exe = h.binary if seat.get("mode") == "user" else l["new"][0]
        extra = list(h.seat_args(seat.get("settings") or "")) if hasattr(h, "seat_args") else []
        args = [a for a in l["new"][1:] if not str(a).startswith("--dangerously")]
        out.append("ORK_SEAT_CHAT=1")
        out.append("ORK_CHAT_SCOPE=1")      # the seats' tmux server runs in one limited scope
        out.append(f"ORK_CHAT_HARNESS={shlex.quote(h.id)}")
        for k, v in h.chat_env(cfg).items():
            out.append(f"export {k}={shlex.quote(v)}")
        out.append("ORK_CHAT_PREFLIGHT=")
        out.append(f"ORK_CHAT_NEW={shlex.quote(shlex.join([exe, *extra, *args]))}")
        resume = [exe, *h.resume_args, *extra, *args] if h.resume_args else None
        out.append(f"ORK_CHAT_RESUME={shlex.quote(shlex.join(resume) if resume else '')}")
        return "\n".join(out) + "\n"
    import hosts
    host, rdir = hosts.project_remote(slug)
    if host:      # remote project: the same command, run on the host over ssh, in its folder
        hosts.ensure_agent()
        args = l["new"][1:]
        def remote(extra):
            inner = shlex.join([h.binary, *extra, *args])
            return shlex.join(hosts.ssh_argv(host["id"],
                f'cd {shlex.quote(rdir)} && export PATH="$HOME/.local/bin:$PATH" && exec {inner}'))
        from pathlib import Path
        started = (Path(pdir) / ".ork" / f"chat-started-{h.id}").exists()
        l = {"new": shlex.split(remote([])),
             "resume": shlex.split(remote(list(h.resume_args)))
             if h.resume_args and started else None}
        out.append("ORK_CHAT_PREFLIGHT=1")
        out.append(f"ORK_CHAT_WAIT_REMOTE={shlex.quote(host['id'])}")
    out.append(f"ORK_CHAT_HARNESS={shlex.quote(h.id)}")
    for k, v in h.chat_env(cfg).items():      # non-secret only (placeholders, config paths)
        out.append(f"export {k}={shlex.quote(v)}")
    if not host:
        url = h.preflight(cfg)
        out.append(f"ORK_CHAT_PREFLIGHT={'1' if url else ''}")
        out.append(f"ORK_CHAT_WAIT_URL={shlex.quote(url or '')}")
    out.append(f"ORK_CHAT_NEW={shlex.quote(shlex.join(l['new']))}")
    out.append(f"ORK_CHAT_RESUME={shlex.quote(shlex.join(l['resume']) if l.get('resume') else '')}")
    return "\n".join(out) + "\n"


def rpc():
    """One adapter call, run as the harness user for Ork (see harnesses.AsHarness).
    Request on stdin: {"id", "method", "args", "kwargs"}; the JSON answer is the last line."""
    req = json.loads(sys.stdin.read() or "{}")
    real_stdout, sys.stdout = sys.stdout, sys.stderr      # adapters may print: keep the answer clean
    try:
        if req.get("method") not in harnesses.HARNESS_SIDE or req.get("id") not in harnesses.ADAPTERS:
            raise ValueError("unknown harness method")
        h = harnesses.ADAPTERS[req["id"]]
        out = {"result": getattr(h, req["method"])(*req.get("args", []), **req.get("kwargs", {}))}
    except Exception as e:
        out = {"error": type(e).__name__, "message": str(e)}
    sys.stdout = real_stdout
    print(json.dumps(out, default=str))
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "shell" and len(argv) >= 4:
        h, cfg = harnesses.project_settings(argv[2])
        print(shell_lines(argv[2], argv[3], h, cfg), end="")
        return 0
    if cmd == "rpc":
        return rpc()
    if cmd == "wait" and len(argv) >= 3:
        return wait(argv[2])
    if cmd == "recipe" and len(argv) >= 4:
        h = harnesses.REGISTRY.get(argv[2])
        script = h.recipe(argv[3]) if h and argv[3] in ("install", "update") else ""
        print(script, end="")
        return 0 if script else 1
    if cmd == "list":
        print(json.dumps(harnesses.all_info(probe=True), indent=2, ensure_ascii=False))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
