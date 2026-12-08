#!/usr/bin/env python3
"""End-to-end test of master provisioning (docs/graph-editor.md, "Master provisioning"): a master
chat adds nodes to its own workspace with team.py; everything else is refused.

    python3 tests/team_provision_e2e.py [SCRATCH_DIR]

One disposable Ork instance from this checkout (ORK_INSTANCE=orkprov, port 19840 by default, or
$ORK_PROV_TEST_PORT), ORK_HOME in SCRATCH_DIR (keep it short: unix socket paths). No chat is
started. Everything is removed at the end (the process, its tmux server, the scratch folder,
/etc/orkprov and the ttyd folder if the instance created them).
"""
import http.cookiejar
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

CODE = Path(__file__).resolve().parent.parent
S = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/orkprov-e2e").resolve()
PORT = int(os.environ.get("ORK_PROV_TEST_PORT") or 19840)
INST = "orkprov"
RESULTS = []
PROCS = []


def env():
    e = {k: v for k, v in os.environ.items() if not k.startswith(("ORK_", "CLAUDE_"))}
    e.update({"ORK_HOME": str(S), "ORK_PORT": str(PORT), "ORK_INSTANCE": INST, "ORK_NO_SCHEDULER": "1",
              "PYTHONDONTWRITEBYTECODE": "1", "ORK_VAULT_KEY": str(S / "vault.key"), "HOME": str(S / "home"),
              "ORK_KB_PORT": str(PORT + 1), "ORK_KB_LOCAL_ONLY": "1"})
    return e


def check(name, cond, info=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -- {str(info)[:400]}"), flush=True)
    return cond


def wait_for(fn, timeout=60, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        try:
            r = fn()
            if r:
                return r
        except Exception:       # noqa: BLE001
            pass
        time.sleep(step)
    return None


class Client:
    def __init__(self):
        self.base = f"http://127.0.0.1:{PORT}"
        self.jar = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))

    def req(self, method, path, body=None, token=None):
        h = {"Content-Type": "application/json"}
        if token:
            h["Authorization"] = f"Bearer {token}"
        r = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None,
                                   method=method, headers=h)
        try:
            resp = (urllib.request.urlopen if token else self.op.open)(r, timeout=60)
            st, out = resp.status, resp.read()
        except urllib.error.HTTPError as e:
            st, out = e.code, e.read()
        try:
            return st, json.loads(out.decode() or "{}")
        except ValueError:
            return st, {"_raw": out.decode("utf-8", "replace")[:300]}

    def login(self):
        st, _ = self.req("POST", "/api/auth/login", {"username": "t", "password": "test-password-1"})
        for c in self.jar:
            c.secure = False
        return st


def db_rows(sql, args=()):
    with sqlite3.connect(S / "ork.db") as c:
        return c.execute(sql, args).fetchall()


def cleanup():
    for p in PROCS:
        try:
            p.terminate()
            p.wait(timeout=5)
        except Exception:       # noqa: BLE001
            p.kill()
    subprocess.run(["fuser", "-k", f"{PORT}/tcp"], capture_output=True)
    subprocess.run(["tmux", "-L", INST, "kill-server"], capture_output=True)
    for d in (Path("/etc") / INST, Path("/run") / f"{INST}-ttyd",
              Path(os.environ.get("XDG_RUNTIME_DIR") or "/nonexistent") / f"{INST}-ttyd"):
        if d.is_dir():
            shutil.rmtree(d, ignore_errors=True)
    logs = S.parent / (S.name + "-logs")
    shutil.rmtree(logs, ignore_errors=True)
    if (S / "server.log").exists():
        logs.mkdir()
        shutil.copy(S / "server.log", logs / "server.log")
    shutil.rmtree(S, ignore_errors=True)


def main():
    if S.exists():
        shutil.rmtree(S)
    (S / "home").mkdir(parents=True)
    r = subprocess.run([sys.executable, "-c", "import server, vault; server.db_init(); vault.init(context=False); "
                        "server.create_user('t', 'test-password-1')"], cwd=str(CODE), env=env(),
                       capture_output=True, text=True, timeout=120)
    if not check("user created", r.returncode == 0, r.stderr):
        return
    log = open(S / "server.log", "w")
    PROCS.append(subprocess.Popen(["timeout", "600", sys.executable, "server.py"], cwd=str(CODE), env=env(),
                                  stdout=log, stderr=subprocess.STDOUT))
    o = Client()
    if not check("instance up", wait_for(lambda: o.req("GET", "/api/info")[0] == 200, 40)):
        return
    check("login", o.login() == 200)

    # ---- two workspaces ----
    gids, slugs = {}, {}
    for g in ("Alpha", "Beta"):
        st, r = o.req("POST", "/api/groups", {"name": g})
        gids[g] = r.get("id")
    for name, g in (("master", "Alpha"), ("worker", "Alpha"), ("seatlike", "Alpha"), ("boss2", "Beta"),
                    ("other2", "Beta")):
        st, r = o.req("POST", "/api/projects", {"name": name, "description": f"{name} project",
                                                 "harness": "claude", "group_id": gids[g]})
        slugs[name] = r.get("id")
        check(f"project {name}", st == 200 and r.get("id"), r)
    TA, TB = f"/api/groups/{gids['Alpha']}/team", f"/api/groups/{gids['Beta']}/team"
    check("teams on", o.req("PUT", TA + "/settings", {"enabled": True})[0] == 200 and
          o.req("PUT", TB + "/settings", {"enabled": True})[0] == 200)
    o.req("PUT", f"{TA}/roles/{slugs['master']}", {"role": "master"})
    o.req("PUT", f"{TB}/roles/{slugs['boss2']}", {"role": "master"})
    st, lk = o.req("POST", TA + "/links", {"a": slugs["master"], "b": slugs["worker"]})
    check("user link master→worker", st == 200, lk)
    st, tv = o.req("GET", TA)
    check("setting allow_provision defaults on, limits shown",
          tv["settings"].get("allow_provision") is True and tv["settings"].get("max_provisioned") == 12 and
          tv["settings"].get("provision_per_hour") == 6 and tv.get("provisioning", {}).get("created") == 0, tv)
    tok = {k: (S / "uploads" / v / ".ork" / "vault-token").read_text().strip() for k, v in slugs.items()}
    mdir = S / "uploads" / slugs["master"]

    def agent(who, body):
        return o.req("POST", "/api/team/agent", body, token=tok[who])

    def team_py(*args, who="master"):
        return subprocess.run([sys.executable, str(CODE / "team.py"), *args], cwd=str(S / "uploads" / slugs[who]),
                              env=env(), capture_output=True, text=True, timeout=60)

    def counts():
        return (db_rows("SELECT COUNT(*) FROM projects")[0][0], db_rows("SELECT COUNT(*) FROM pool_nodes")[0][0]
                if db_rows("SELECT name FROM sqlite_master WHERE name='pool_nodes'") else 0,
                db_rows("SELECT COUNT(*) FROM team_requests")[0][0], db_rows("SELECT COUNT(*) FROM team_links")[0][0])

    rules = mdir / ".claude" / "rules" / "ork-group.md"
    check("master rules list the provisioning commands", rules.exists() and "add-node" in rules.read_text()
          and "does not open the pool" in rules.read_text(), rules.read_text() if rules.exists() else "no file")
    wrules = S / "uploads" / slugs["worker"] / ".claude" / "rules" / "ork-group.md"
    check("worker rules do not", wrules.exists() and "add-node" not in wrules.read_text())

    # ---- help / bad options never create anything ----
    before = counts()
    for args in (["create", "--help"], ["create", "-h"], ["add-node", "--help"], ["add-seat", "-h"],
                 ["add-node", "slave", "--help"], ["link", "--help"], ["remove", "--help"],
                 ["help", "add-node"], ["send", slugs["worker"], "--help"]):
        r = team_py(*args)
        check(f"team.py {' '.join(args)}: help, exit 0", r.returncode == 0 and "usage: team.py" in r.stdout, r)
    for args in (["add-node", "--bogus", "x"], ["create", "--name=slave"], ["add-seat", "x", "--seats"],
                 ["graph", "extra"], ["link", "a"], ["add-seat", "NoRole"]):
        r = team_py(*args)
        check(f"team.py {' '.join(args)}: usage error, exit 2", r.returncode == 2, r)
    check("nothing was created by help/usage errors", counts() == before, (before, counts()))
    # server side: such names are refused whatever the client
    for nm in ("--help", "-h", "help", " ", "../x", "a" * 61):
        st, r = agent("master", {"op": "add_node", "name": nm})
        check(f"server refuses node name {nm[:10]!r}", st == 400, r)
    st, r = o.req("PUT", TA + "/settings", {"allow_create": True})
    st, r = agent("master", {"op": "create", "name": "--help"})
    check("server refuses a create request named --help", st == 400, r)
    st, r = o.req("POST", "/api/projects", {"name": "--help", "harness": "claude"})
    check("POST /api/projects refuses --help", st == 400, r)
    check("still nothing created", counts() == before, (before, counts()))

    # ---- master adds a worker, a pool seat, links ----
    r = team_py("add-node", "slave", "Runs the experiments the master gives it")
    check("team.py add-node slave", r.returncode == 0 and "Added the worker project" in r.stdout, r)
    st, tv = o.req("GET", TA)
    slave = next((n for n in tv["nodes"] if n["name"] == "slave"), None)
    check("slave in Alpha, role worker, created_by master",
          slave and slave["role"] == "worker" and slave["created_by"] == slugs["master"] and slave["harness"] == "claude",
          tv["nodes"])
    sl = slave["slug"] if slave else "?"
    check("command link master→slave marked created_by",
          any(l["a"] == slugs["master"] and l["b"] == sl and l["kind"] == "command" and
              l.get("created_by") == slugs["master"] for l in tv["links"]), tv["links"])
    check("slave project folder + rules", (S / "uploads" / sl / ".claude" / "rules" / "ork-group.md").exists())
    st, ms = o.req("GET", TA + "/messages")
    check("timeline shows the provisioning note to the user",
          any(m["to"] == "user" and m["from"] == slugs["master"] and "provisioning" in m["text"] and sl in m["text"]
              for m in ms["messages"]), ms)
    st, au = o.req("GET", TA + "/audit")
    check("audit API lists add_node", st == 200 and any(a["action"] == "add_node" and a["target"] == sl
                                                        for a in au["audit"]), au)
    check("server log line", "provisioning in" in (S / "server.log").read_text())
    r = team_py("add-node", "Slave", "dup")
    check("duplicate name refused", r.returncode == 1 and "already" in r.stderr, r)
    r = team_py("add-node", "x2", "y", "--harness", "codex")
    check("harness not installed refused", r.returncode == 1 and "not installed" in r.stderr, r)
    r = team_py("add-node", "x3", "y", "--harness", "nonexistent")
    check("unknown harness refused", r.returncode == 1, r)

    r = team_py("add-seat", "GPU box", "Runs big models", "--compute", "--seats", "2", "--min-vram", "24")
    check("team.py add-seat (compute)", r.returncode == 0 and "pool is closed" in r.stdout, r)
    st, tv = o.req("GET", TA)
    seat = next((n for n in tv["nodes"] if n["name"] == "GPU box"), None)
    check("seat node in the graph, created_by master", seat and seat["slug"].startswith("pool:") and
          seat["created_by"] == slugs["master"], tv["nodes"])
    seat_id = seat["slug"] if seat else "pool:?"
    check("link master→seat", any(l["a"] == slugs["master"] and l["b"] == seat_id for l in tv["links"]))
    st, pv = o.req("GET", f"/api/groups/{gids['Alpha']}/pool")
    check("the pool stays closed", st == 200 and not pv.get("settings", {}).get("enabled"), pv.get("settings"))
    st, r = agent("master", {"op": "add_seat", "name": "Researcher", "kind": "agent", "seats": 99})
    check("seats over the master limit refused", st == 400, r)
    st, r = agent("master", {"op": "add_seat", "name": "NoRole", "kind": "compute", "description": " "})
    check("N13: a seat without a role description refused", st == 400 and "Role description is required" in r.get("error", ""), r)

    r = team_py("link", "worker", "slave", "--peer")
    check("team.py link worker slave --peer (names)", r.returncode == 0 and "peer" in r.stdout, r)
    r = team_py("unlink", "worker", "slave")
    check("team.py unlink its own link", r.returncode == 0, r)
    r = team_py("unlink", "master", "worker")
    check("unlink a link the user drew: refused", r.returncode == 1 and "drawn by the user" in r.stderr, r)
    r = team_py("graph")
    check("team.py graph", r.returncode == 0 and "GPU box" in r.stdout and "added 2/12" in r.stdout, r)

    # ---- refusals ----
    st, r = agent("worker", {"op": "add_node", "name": "w-made"})
    check("non-master refused (403)", st == 403 and "master" in r.get("error", ""), r)
    st, r = agent("worker", {"op": "graph"})
    check("non-master graph refused", st == 403, r)
    st, r = agent("master", {"op": "link", "a": slugs["master"], "b": slugs["other2"]})
    check("link to another workspace's node refused", st in (400, 404), r)
    st, r = agent("boss2", {"op": "link", "a": slugs["boss2"], "b": sl})
    check("Beta's master cannot reach Alpha's nodes", st in (400, 404), r)
    st, r = agent("boss2", {"op": "remove", "node": seat_id})
    check("Beta's master cannot remove Alpha's seat", st in (400, 403, 404), r)
    with sqlite3.connect(S / "ork.db") as c:
        c.execute("UPDATE projects SET pool_seat=1 WHERE id=?", (slugs["seatlike"],))
    st, r = agent("seatlike", {"op": "add_node", "name": "seat-made"})
    check("pool seat project refused", st == 403 and "pool seat" in r.get("error", ""), r)
    st, r = agent("seatlike", {"op": "graph"})
    check("pool seat project: no graph either", st == 403, r)
    o.req("PUT", TA + "/settings", {"paused": True})
    st, r = agent("master", {"op": "add_node", "name": "while-paused"})
    check("paused team refused", st == 403 and "paused" in r.get("error", ""), r)
    o.req("PUT", TA + "/settings", {"paused": False})

    # ---- remove ----
    st, r = o.req("POST", f"/api/groups/{gids['Alpha']}/pool/nodes", {"name": "UserSeat", "kind": "agent", "description": "Added by the user"})
    user_seat = "pool:" + r["node"]["nid"]
    st, r = agent("master", {"op": "remove", "node": user_seat})
    check("remove a seat the user added: refused", st == 403, r)
    st, r = agent("master", {"op": "remove", "node": sl})
    check("remove a project: refused (user's decision)", st == 403 and "projects are removed by the user" in r["error"], r)
    r = team_py("remove", "GPU box")
    check("remove its own seat", r.returncode == 0, r)
    check("seat gone", not db_rows("SELECT 1 FROM pool_nodes WHERE nid=?", (seat_id[5:],)))

    # ---- limits ----
    o.req("PUT", TA + "/settings", {"max_provisioned": 2})
    st, r = agent("master", {"op": "add_node", "name": "second"})
    check("second node within max 2", st == 200, r)
    st, r = agent("master", {"op": "add_seat", "name": "third"})
    check("third refused by max_provisioned", st == 403 and "limit" in r.get("error", ""), r)
    o.req("PUT", TA + "/settings", {"max_provisioned": 50, "provision_per_hour": 3})
    st, r = agent("master", {"op": "add_seat", "name": "fourth"})
    check("per-hour limit (3 added this hour)", st == 403 and "last hour" in r.get("error", ""), r)
    o.req("PUT", TA + "/settings", {"provision_per_hour": 10})

    # ---- setting off ----
    st, r = o.req("PUT", TA + "/settings", {"allow_provision": False})
    check("setting off saved", st == 200 and r["settings"]["allow_provision"] is False, r)
    st, r = agent("master", {"op": "add_node", "name": "when-off"})
    check("setting off: add refused", st == 403 and "Masters can add nodes" in r.get("error", ""), r)
    st, r = agent("master", {"op": "link", "a": slugs["worker"], "b": sl})
    check("setting off: link refused", st == 403, r)
    st, r = agent("master", {"op": "graph"})
    check("setting off: graph still readable", st == 200 and r["provisioning"]["allowed"] is False, r)
    check("rules without provisioning when off", "add-node" not in rules.read_text() and
          "team.py create" in rules.read_text(), rules.read_text())

    st, pv = o.req("GET", f"/api/groups/{gids['Alpha']}/pool")
    check("the pool is still closed at the end", not pv.get("settings", {}).get("enabled"))
    names = [x[0] for x in db_rows("SELECT name FROM projects")]
    check("no project named like an option", not any(n.startswith("-") or n.lower() == "help" for n in names), names)


if __name__ == "__main__":
    t0 = time.time()
    try:
        main()
    except Exception as e:      # noqa: BLE001
        import traceback
        traceback.print_exc()
        check("test ran to the end", False, e)
    finally:
        if os.environ.get("KEEP"):
            print(f"KEEP set: leaving {S} and the process")
        else:
            cleanup()
    ok = sum(1 for _, r in RESULTS if r)
    print(f"\n{ok}/{len(RESULTS)} checks passed in {time.time() - t0:.0f} s")
    for n, r in RESULTS:
        if not r:
            print("  FAILED:", n)
    sys.exit(0 if RESULTS and ok == len(RESULTS) else 1)
