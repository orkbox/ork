#!/usr/bin/env python3
"""End-to-end test of the lifecycle of pools and graphs (docs/pools.md, "Lifecycle"): moving linked
projects, deleting a pool / a workspace with a pool, a participant deleting its seat project, the
participant's join ending (410 tombstone, 404 three times) and retrying on network errors.

    python3 tests/pools_lifecycle_e2e.py [SCRATCH_DIR]

Reuses the helpers of tests/pools_e2e.py (two instances from this checkout, same ports:
$ORK_POOLS_TEST_PORT on). Cleans up like it (KEEP=1 keeps everything).
"""
import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pools_e2e as E          # noqa: E402
from pools_e2e import check, wait_for, Client, S   # noqa: E402

_env_for = E.env_for


def env_for(who):
    e = _env_for(who)
    e["ORK_POOLS_STRIKE_WAIT"] = "1"     # 404 strikes one second apart (default 10 s)
    return e


E.env_for = env_for


def db(who, q, a=()):
    c = sqlite3.connect(S / who / "ork.db", timeout=15)
    c.row_factory = sqlite3.Row
    try:
        with c:
            return [dict(r) for r in c.execute(q, a)]
    finally:
        c.close()


def owner_syncs():
    return (S / "own.log").read_text(errors="replace").count("/fed/v1/sync")


def main():
    S.mkdir(parents=True, exist_ok=True)
    for who in E.INST:
        (S / who / "home").mkdir(parents=True, exist_ok=True)
    for who in E.INST:
        r = E.py_in(who, "import server, vault; server.db_init(); vault.init(context=False); "
                         "server.create_user('t','test-password-1')")
        assert r.returncode == 0, r.stderr
    logs = {}
    for who in E.INST:
        logs[who] = open(S / f"{who}.log", "w")
        E.PROCS.append(subprocess.Popen(["timeout", "900", sys.executable, "server.py"], cwd=str(E.CODE),
                                        env=env_for(who), stdout=logs[who], stderr=subprocess.STDOUT))
    o, p = Client(E.OWN), Client(E.PART)
    wait_for(lambda: o.req("GET", "/api/auth/me")[0] in (200, 401) and p.req("GET", "/api/auth/me")[0] in (200, 401),
             30, 0.5)
    o.login("t", "test-password-1")
    p.login("t", "test-password-1")
    url = f"http://127.0.0.1:{E.OWN}"

    def workspace(name, projects=("master", "worker", "spare")):
        st, g = o.req("POST", "/api/groups", {"name": name})
        gid = g["id"]
        slugs = {}
        for n in projects:
            st, pr = o.req("POST", "/api/projects", {"name": f"{name} {n}", "description": n, "harness": "codex",
                                                     "group_id": gid})
            slugs[n] = pr["id"]
        T, P = f"/api/groups/{gid}/team", f"/api/groups/{gid}/pool"
        o.req("PUT", T + "/settings", {"enabled": True})
        o.req("PUT", f"{T}/roles/{slugs['master']}", {"role": "master"})
        o.req("POST", T + "/links", {"a": slugs["master"], "b": slugs["worker"]})
        return gid, slugs, T, P

    def open_pool(gid, P, T, slugs, seat="Researcher"):
        st, pv = o.req("PUT", P, {"enabled": True, "approve_joins": "auto"})
        st, na = o.req("POST", P + "/nodes", {"name": seat, "kind": "agent", "description": "Does tasks"})
        nid = na["node"]["nid"]
        o.req("POST", T + "/links", {"a": slugs["master"], "b": f"pool:{nid}"})
        return pv["invite"]["key"], nid

    def join(pool, key, nid):
        st, j = p.req("POST", "/api/pools/join", {"url": url, "pool": pool, "key": key,
                                                   "seats": [{"nid": nid, "kind": "agent", "harness": "codex"}],
                                                   "limits": {"approve_tasks": False}})
        assert st == 200, j
        jid = j["join"]["jid"]
        live = wait_for(lambda: p.req("GET", f"/api/pools/{jid}")[1].get("state") == "live", 40, 0.5)
        return jid, j["seats"][0], bool(live)

    def pjoin(jid):
        return p.req("GET", f"/api/pools/{jid}")[1]

    # ================= 1. moving projects: linked refused, unlinked allowed =================
    gid, slugs, T, P = workspace("Alpha Team")
    o.req("PUT", f"{T}/roles/{slugs['spare']}", {"role": "worker"})
    st, r = o.req("PUT", f"/api/projects/{slugs['master']}/group", {"group_id": None})
    check("move: linked master refused with 409", st == 409 and "linked in the graph of Alpha Team" in r.get("error", ""), (st, r))
    st, r = o.req("PUT", f"/api/projects/{slugs['worker']}/group", {"group_id": None})
    check("move: linked worker refused with 409", st == 409 and "remove its links first" in r.get("error", ""), (st, r))
    tv = o.req("GET", T)[1]
    check("move: master keeps role and links after a refused move",
          any(n["slug"] == slugs["master"] and n.get("role") == "master" for n in tv["nodes"]) and len(tv["links"]) == 1, tv)
    st, g2 = o.req("POST", "/api/groups", {"name": "Elsewhere"})
    st, r = o.req("PUT", f"/api/projects/{slugs['spare']}/group", {"group_id": g2["id"]})
    check("move: unlinked project (with a role) moves", st == 200, (st, r))
    st, r = o.req("PUT", f"/api/projects/{slugs['spare']}/group", {"group_id": gid})
    check("move: and back", st == 200, (st, r))
    st, r = o.req("PUT", f"/api/projects/{slugs['master']}/group", {"group_id": gid})
    check("move: same workspace is not a move (200)", st == 200, (st, r))

    # ================= 2. delete pool / workspace with an active pool =================
    key, nid = open_pool(gid, P, T, slugs)
    jid, seat, live = join("Alpha Team", key, nid)
    check("join A live", live, pjoin(jid))
    rid = db("part", "SELECT request_id FROM pool_joins WHERE jid=?", (jid,))[0]["request_id"]
    st, r = o.req("DELETE", f"/api/groups/{gid}")
    check("workspace delete refused while the pool is open (409)", st == 409 and r.get("pool_open") and
          "close the pool first" in r.get("error", ""), (st, r))
    st, r = o.req("DELETE", P, {"confirm": "Alpha Team"})
    check("Delete pool refused while open (409)", st == 409 and "close the pool first" in r.get("error", ""), (st, r))
    st, sm = o.req("GET", P + "/summary")
    check("pool summary", st == 200 and sm.get("nodes") == 1 and sm.get("filled") == 1 and sm.get("enabled") is True
          and sm.get("exists") is True and "waiting" in sm, sm)
    o.req("PUT", P, {"enabled": False})
    st, r = o.req("DELETE", P, {"confirm": "wrong name"})
    check("Delete pool refused with a wrong name (400)", st == 400 and "Alpha Team" in r.get("error", ""), (st, r))
    st, r = o.req("DELETE", P)
    check("Delete pool refused without a name (400)", st == 400, (st, r))
    st, r = o.req("DELETE", P, {"confirm": "alpha team"})
    check("Delete pool with the name (case-insensitive)", st == 200 and r.get("deleted") and r.get("seats") == 1, (st, r))
    ended = wait_for(lambda: pjoin(jid).get("state") == "ended" and pjoin(jid), 40, 0.5)
    check("participant: join ended", ended, pjoin(jid))
    if ended:
        check("participant: reason 'the owner deleted the pool'", ended.get("detail") == "the owner deleted the pool", ended)
        check("participant: seat removed with the reason", all(s["state"] == "removed" and "deleted the pool" in s["detail"]
                                                               for s in ended["seats"]), ended["seats"])
    sp = p.req("GET", f"/api/projects/{seat['slug']}/remote")[1]
    check("participant: seat page says the pool ended", (sp.get("setup") or {}).get("state") == "failed" and
          "ended" in (sp.get("setup") or {}).get("title", "") and "deleted the pool" in (sp["setup"].get("error") or ""), sp)
    time.sleep(2)
    n0 = owner_syncs()
    time.sleep(8)
    check("participant: the join loop stopped (no more syncs)", owner_syncs() == n0, (n0, owner_syncs()))
    tv = o.req("GET", T)[1]
    check("owner: workspace, projects and graph intact, pool nodes gone",
          o.req("GET", f"/api/groups/{gid}/team")[0] == 200 and {slugs["master"], slugs["worker"]} <= {n["slug"] for n in tv["nodes"]}
          and not any(n["slug"].startswith("pool:") for n in tv["nodes"])
          and [(l["a"], l["b"]) for l in tv["links"]] == [(slugs["master"], slugs["worker"])], tv)
    check("owner: pool rows gone", not any(db("own", f"SELECT 1 FROM {t} WHERE group_id=?", (gid,))
                                           for t in ("pool_settings", "pool_nodes", "pool_seats", "pool_peers", "pool_keys")))
    lay = db("own", "SELECT layout FROM team_settings WHERE group_id=?", (gid,))
    check("owner: layout has no pool node", not lay or "pool:" not in (lay[0]["layout"] or ""), lay)
    st, r = o.req("DELETE", P, {"confirm": "alpha team"})
    check("Delete pool again: 404", st == 404, (st, r))
    # the tombstone: 410 only to the Ork that held the request, 404 to anyone else
    r = E.py_in("part", f"import pools, json\nj = pools._join({jid!r})\n"
                        f"st, res, _ = pools.fed_call(j['owner_url'], 'sync', {{'request_id': {rid!r}}}, pinned=j['owner_pubkey'])\n"
                        "print(json.dumps([st, res]))")
    try:
        st, res = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        st, res = None, r.stdout + r.stderr
    check("tombstone: signed 410 with reason pool_deleted", st == 410 and res.get("reason") == "pool_deleted", (st, res))
    E.OWNER_PUB[0] = db("part", "SELECT owner_pubkey FROM pool_joins WHERE jid=?", (jid,))[0]["owner_pubkey"]
    st, res, _, _ = E.fed_raw("sync", {"request_id": rid})
    check("tombstone: another Ork gets 404, not 410", st == 404 and "reason" not in res, (st, res))

    # ================= 3. workspace delete with a closed pool =================
    gidb, slb, Tb, Pb = workspace("Beta Team")
    keyb, nidb = open_pool(gidb, Pb, Tb, slb)
    jidb, seatb, live = join("Beta Team", keyb, nidb)
    check("join B live", live, pjoin(jidb))
    o.req("PUT", Pb, {"enabled": False})
    st, r = o.req("DELETE", f"/api/groups/{gidb}")
    check("workspace with a closed pool: deleted", st == 200, (st, r))
    ended = wait_for(lambda: pjoin(jidb).get("state") == "ended" and pjoin(jidb), 40, 0.5)
    check("participant: join B ended (workspace deleted)", ended and "deleted the pool" in ended.get("detail", ""), pjoin(jidb))
    check("owner: B projects ungrouped, not deleted", all(x["group_id"] is None for x in o.req("GET", "/api/projects")[1]["projects"]
                                                          if x["id"] in slb.values()), slb)

    # ================= 4. participant deletes a live seat project =================
    gidc, slc, Tc, Pc = workspace("Gamma Team")
    keyc, nidc = open_pool(gidc, Pc, Tc, slc)
    jidc, seatc, live = join("Gamma Team", keyc, nidc)
    check("join C live", live, pjoin(jidc))
    st, r = p.req("DELETE", f"/api/projects/{seatc['slug']}")
    check("participant: seat project deleted, owner told", st == 200 and "told" in (r.get("pool") or ""), (st, r))
    seats = {s["sid"]: s for s in o.req("GET", Pc)[1]["seats"]}
    check("owner: the seat is left", (seats.get(seatc["sid"]) or {}).get("state") == "left", seats)
    node = next((n for n in o.req("GET", Pc)[1]["nodes"] if n["nid"] == nidc), {})
    check("owner: the pool node is free again", node.get("open") is True and node.get("filled") == 0, node)
    jc = pjoin(jidc)
    check("participant: join C left, seat left, project unlinked", jc.get("state") == "left" and
          jc["seats"][0]["state"] == "left" and jc["seats"][0]["slug"] == "", jc)
    st, r = p.req("GET", f"/api/projects/{seatc['slug']}")
    check("participant: the project is gone", st == 404, st)
    o.req("PUT", Pc, {"enabled": False})
    o.req("DELETE", Pc, {"confirm": "Gamma Team"})

    # ================= 5. 404 three times (no tombstone) -> ended =================
    gidd, sld, Td, Pd = workspace("Delta Team")
    keyd, nidd = open_pool(gidd, Pd, Td, sld)
    jidd, seatd, live = join("Delta Team", keyd, nidd)
    check("join D live", live, pjoin(jidd))
    db("own", "DELETE FROM pool_seats WHERE group_id=?", (gidd,))     # the owner forgot it (no tombstone)
    seen = []

    def strikes():
        d = pjoin(jidd)
        seen.append(d.get("detail"))
        return d.get("state") == "ended" and d
    ended = wait_for(strikes, 60, 0.3)
    check("404 x3: join ended 'the owner no longer knows this join'",
          ended and ended.get("detail") == "the owner no longer knows this join", pjoin(jidd))
    check("404 x3: strikes shown while counting", any("1/3" in (x or "") or "2/3" in (x or "") for x in seen), seen[-10:])

    # ================= 6. network errors keep retrying =================
    gide, sle, Te, Pe = workspace("Eps Team")
    keye, nide = open_pool(gide, Pe, Te, sle)
    jide, seate, live = join("Eps Team", keye, nide)
    check("join E live", live, pjoin(jide))
    db("part", "UPDATE pool_joins SET owner_url=? WHERE jid=?", ("http://127.0.0.1:19859", jide))
    time.sleep(12)
    je = pjoin(jide)
    check("network error: not ended, says unreachable", je.get("state") in ("live", "error") and
          "unreachable" in je.get("detail", ""), je)
    db("part", "UPDATE pool_joins SET owner_url=? WHERE jid=?", (url, jide))
    back = wait_for(lambda: pjoin(jide).get("state") == "live" and pjoin(jide).get("detail") == "", 90, 1)
    check("network error: the loop kept retrying (live again)", back, pjoin(jide))

    for who in E.INST:
        logs[who].flush()
    tb = [w for w in E.INST if "Traceback" in (S / f"{w}.log").read_text()]
    check("no tracebacks in the server logs", not tb, "\n".join((S / f"{w}.log").read_text()[-3000:] for w in tb))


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
            print(f"KEEP set: leaving {S} and the processes")
        else:
            E.cleanup()
    ok = sum(1 for _, r in E.RESULTS if r)
    print(f"\n{ok}/{len(E.RESULTS)} checks passed in {time.time() - t0:.0f} s")
    for n, r in E.RESULTS:
        if not r:
            print("  FAILED:", n)
    sys.exit(0 if E.RESULTS and ok == len(E.RESULTS) else 1)
