#!/usr/bin/env python3
"""Ork vault — encrypted store for API keys / passwords used by the projects.

Values are encrypted with Fernet (AES-128-CBC + HMAC-SHA256). The key lives in
VAULT_KEY_FILE (outside the repo and outside ork.db, mode 600), so a copy of the
database alone does not reveal any secret.

Projects: an entry is usable by a project only when it is assigned to it ("projects" column:
slugs separated by commas, or "*" for every project). Inside a project the CLI does not open
the vault itself: it asks Ork (POST /api/vault/project) with the project's token
(.ork/vault-token, found from the current folder upwards, or $ORK_VAULT_TOKEN), and Ork answers
only for the entries assigned to that project, logging each use.

CLI (for scripts, chats and project apps, run inside a project folder):
    vault.py list                 # names of the entries assigned to this project
    vault.py get NAME             # print the plain value
    vault.py env NAME [NAME ...]  # print `export NAME='value'` lines
    vault.py exec NAME [NAME ...] -- CMD [ARGS]   # run CMD with the keys in its env
    vault.py set NAME [--label TEXT] [--provider TEXT] [--notes TEXT] [--from-file PATH]
                                  # create/update an entry of this project (value on stdin
                                  # or from the file; never on the command line)
    vault.py delete NAME          # delete an entry this project created
A project may create entries (assigned only to itself) and change or delete the entries it
created; never the ones the user made or assigned to it.
    eval "$(python3 <ork>/vault.py env OPENROUTER_API_KEY)"
Host administrators (the user that can read the vault key) add --admin to read any entry
directly, e.g. `vault.py --admin get NAME`.
"""
import hashlib
import json
import os
import re
import secrets as _secrets
import shlex
import sqlite3
import sys
import urllib.error
import urllib.request

import config
from datetime import datetime, timezone
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

DB_FILE = config.DB_FILE
# Outside the Ork folder and outside the db, so a copy of either alone reveals nothing.
VAULT_KEY_FILE = Path(os.environ.get("ORK_VAULT_KEY") or f"/etc/{config.INSTANCE}/vault.key")

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
FIELDS = ("name", "label", "provider", "projects", "notes")
ALL_PROJECTS = "*"
_ALL_WORDS = {"*", "all", "tutti"}            # older free-text values meaning every project
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")
TOKEN_FILE = "vault-token"                    # <project>/.ork/vault-token

_fernet = None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def _cipher():
    global _fernet
    if _fernet is None:
        if not VAULT_KEY_FILE.exists():
            VAULT_KEY_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(VAULT_KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(Fernet.generate_key())
        _fernet = Fernet(VAULT_KEY_FILE.read_bytes().strip())
    return _fernet


def init(context=True):
    with _db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS project_tokens (
            slug TEXT PRIMARY KEY, token_hash TEXT NOT NULL, created_at TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS vault_log (
            ts TEXT NOT NULL, project TEXT NOT NULL, name TEXT NOT NULL,
            op TEXT NOT NULL, ok INTEGER NOT NULL)""")
        c.execute("""
            CREATE TABLE IF NOT EXISTS secrets (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                label TEXT DEFAULT '',
                provider TEXT DEFAULT '',
                projects TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                value_enc TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        cols = [r[1] for r in c.execute("PRAGMA table_info(secrets)")]
        if "created_by" not in cols:      # the project that created it ("" = the user)
            c.execute("ALTER TABLE secrets ADD COLUMN created_by TEXT NOT NULL DEFAULT ''")
    _cipher()
    _normalize_projects()
    if context:
        write_context_file()


# ---------- project assignment ----------

def parse_projects(text):
    """{"*"} for every project, else the set of slugs (free text: commas, spaces)."""
    words = {w.strip().lower() for w in re.split(r"[,\s;]+", text or "") if w.strip()}
    words.discard("—")
    words.discard("-")
    if words & _ALL_WORDS:
        return {ALL_PROJECTS}
    return {w for w in words if SLUG_RE.match(w)}


def format_projects(items):
    items = set(items or ())
    if ALL_PROJECTS in items:
        return ALL_PROJECTS
    return ",".join(sorted(items))


_seats_cache = [0.0, frozenset(), frozenset()]     # [read at, locked seats, seats with the override]


def _seat_sets():
    """(locked, override): the pool seat projects (pools.py), split by the Safety Override the user
    may turn on in a seat's Project Vault (projects.vault_override). Cached 2 s; seats_changed()
    drops the cache at once when the user switches it."""
    import time
    if time.time() - _seats_cache[0] > 2:
        try:
            with _db() as c:
                try:
                    rows = c.execute("SELECT id, COALESCE(vault_override,0) FROM projects "
                                     "WHERE COALESCE(pool_seat,0)=1").fetchall()
                except sqlite3.OperationalError:       # no override column yet: every seat is locked
                    rows = [(r[0], 0) for r in c.execute(
                        "SELECT id FROM projects WHERE COALESCE(pool_seat,0)=1").fetchall()]
            _seats_cache[:] = [time.time(), frozenset(r[0] for r in rows if not r[1]),
                               frozenset(r[0] for r in rows if r[1])]
        except sqlite3.Error:      # an older database without the column: no seats
            _seats_cache[:] = [time.time(), frozenset(), frozenset()]
    return _seats_cache[1], _seats_cache[2]


def seats_changed():
    _seats_cache[0] = 0.0


def pool_seats():
    """Slugs of the pool seat projects whose vault is closed (the default): they never get vault
    entries, "*" included."""
    return _seat_sets()[0]


def override_seats():
    """Pool seats whose user turned on the Safety Override: they get only the entries assigned to
    them by name — never "*" (every project) — and still cannot create entries."""
    return _seat_sets()[1]


def seat_override(slug):
    """(is a pool seat, override on), read from the database (no cache: tokens depend on it)."""
    try:
        with _db() as c:
            r = c.execute("SELECT COALESCE(pool_seat,0), COALESCE(vault_override,0) FROM projects WHERE id=?",
                          (slug,)).fetchone()
    except sqlite3.OperationalError:
        import config
        return config.is_seat(slug), False
    return (bool(r and r[0]), bool(r and r[0] and r[1]))


def _refuse_seats(items):
    bad = sorted(set(items or ()) & pool_seats())
    if bad:
        raise ValueError(f"{', '.join(bad)}: pool seat project{'s' if len(bad) > 1 else ''} never get vault "
                         "entries (they work for another Ork's pool) unless you turn on the Safety Override "
                         "in the seat's Project Vault")


def assigned(projects_text, slug):
    if slug in pool_seats():
        return False
    p = parse_projects(projects_text)
    if slug in override_seats():       # a seat with the override: named entries only, never "*"
        return slug in p
    return ALL_PROJECTS in p or slug in p


def drop_assignments(slug):
    """Remove a project from every entry's assignment (a seat whose override is switched off, or
    deleted). Entries shared with every project ("*") are left as they are."""
    changed = False
    with _db() as c:
        for sid, text in c.execute("SELECT id, projects FROM secrets").fetchall():
            items = parse_projects(text)
            if slug in items and ALL_PROJECTS not in items:
                items.discard(slug)
                c.execute("UPDATE secrets SET projects=?, updated_at=? WHERE id=?",
                          (format_projects(items), _now(), sid))
                changed = True
    if changed:
        write_context_file()
    return changed


def _normalize_projects():
    """Older installations kept a free-text "projects" column: store it as slugs or "*"."""
    with _db() as c:
        for sid, text in c.execute("SELECT id, projects FROM secrets").fetchall():
            canon = format_projects(parse_projects(text))
            if canon != (text or ""):
                c.execute("UPDATE secrets SET projects=? WHERE id=?", (canon, sid))


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def ensure_project_token(slug, pdir):
    """Write <pdir>/.ork/vault-token if missing or unknown; returns nothing (Ork side). A pool seat
    gets no token file at all (its token would open nothing; the file is removed), unless the user
    turned on its Safety Override (then its token opens the entries assigned to it by name). The
    file is written without following symlinks (the chat controls the folder: config.write_project_file)."""
    import config
    f = Path(pdir) / ".ork" / TOKEN_FILE
    seat, override = seat_override(slug)
    if seat and not override:
        with _db() as c:
            c.execute("DELETE FROM project_tokens WHERE slug=?", (slug,))
        try:
            if f.is_file() and not f.is_symlink():
                f.unlink()
        except OSError:
            pass
        return
    with _db() as c:
        row = c.execute("SELECT token_hash FROM project_tokens WHERE slug=?", (slug,)).fetchone()
        try:
            cur = "" if f.is_symlink() else f.read_text(encoding="utf-8").strip()
        except OSError:
            cur = ""
        if row and cur and _hash(cur) == row[0]:
            return
        tok = _secrets.token_urlsafe(32)
        # mode 0640: the group of the project folder (the harness user) reads it
        config.write_project_file(f, tok + "\n", mode=0o640)
        c.execute("INSERT OR REPLACE INTO project_tokens VALUES (?,?,?)", (slug, _hash(tok), _now()))


def assign(name, slug):
    """Add a project to an entry's assignment (a choice the user made, e.g. in the project wizard)."""
    with _db() as c:
        r = c.execute("SELECT id, projects FROM secrets WHERE name=?", (name,)).fetchone()
        if not r:
            return False
        items = parse_projects(r["projects"])
        if slug in items:
            return True
        _refuse_seats({slug})
        if ALL_PROJECTS in items:
            if slug in override_seats():
                raise ValueError(f"{name} is shared with every project: a pool seat gets only entries "
                                 "assigned to it by name")
            return True
        items.add(slug)
        c.execute("UPDATE secrets SET projects=?, updated_at=? WHERE id=?",
                  (format_projects(items), _now(), r["id"]))
    write_context_file()
    return True


def drop_project_token(slug):
    with _db() as c:
        c.execute("DELETE FROM project_tokens WHERE slug=?", (slug,))


def project_for_token(token):
    if not token:
        return None
    with _db() as c:
        r = c.execute("SELECT slug FROM project_tokens WHERE token_hash=?", (_hash(token),)).fetchone()
    return r[0] if r else None


def _log(slug, name, op, ok):
    with _db() as c:
        c.execute("INSERT INTO vault_log VALUES (?,?,?,?,?)", (_now(), slug, name, op, int(ok)))
        c.execute("DELETE FROM vault_log WHERE rowid NOT IN "
                  "(SELECT rowid FROM vault_log ORDER BY ts DESC LIMIT 2000)")


def access_log(limit=100):
    with _db() as c:
        rows = c.execute("SELECT ts, project, name, op, ok FROM vault_log ORDER BY ts DESC LIMIT ?",
                         (limit,)).fetchall()
    return [dict(r) for r in rows]


def project_entries(slug):
    """Entries assigned to the project: name, label, provider, notes, empty (no values)."""
    out = []
    for r in list_secrets():
        if assigned(r.get("projects"), slug):
            out.append({k: r.get(k) for k in ("name", "label", "provider", "notes", "empty")})
    return out


def project_set(slug, name, value, label="", provider="", notes=""):
    """A project creates an entry for itself, or updates one it created. Returns "created" or
    "updated"; PermissionError when the name belongs to the user or to another project."""
    if not NAME_RE.match(name or ""):
        raise ValueError("Invalid name: use letters, digits and _ (e.g. SERVER_ROOT_PASSWORD)")
    if seat_override(slug)[0]:       # with or without the override: only the user adds keys to a seat
        raise PermissionError("a pool seat project cannot create vault entries")
    if not isinstance(value, str) or len(value) > 16 * 1024:
        raise ValueError("Invalid value (max 16 KB)")
    for k, v, limit in (("label", label, 120), ("provider", provider, 60), ("notes", notes, 4000)):
        if not isinstance(v, str) or len(v) > limit:
            raise ValueError(f"'{k}' is too long")
    enc = _cipher().encrypt(value.encode()).decode()
    with _db() as c:
        r = c.execute("SELECT id, created_by FROM secrets WHERE name=?", (name,)).fetchone()
        if r and r["created_by"] != slug:
            _log(slug, name, "set", False)
            raise PermissionError(f"{name} exists and was not created by project {slug}: "
                                  "choose another name, or ask the user to change it in the Vault")
        if r:          # an update keeps the description unless a new one is given
            cur = c.execute("SELECT label, provider, notes FROM secrets WHERE id=?", (r["id"],)).fetchone()
            c.execute("UPDATE secrets SET value_enc=?, label=?, provider=?, notes=?, updated_at=? WHERE id=?",
                      (enc, label.strip() or cur["label"], provider.strip() or cur["provider"],
                       notes.strip() or cur["notes"], _now(), r["id"]))
            result = "updated"
        else:
            ts = _now()
            c.execute("INSERT INTO secrets(id,name,label,provider,projects,notes,value_enc,created_at,"
                      "updated_at,created_by) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (_secrets.token_hex(6), name, label.strip(), provider.strip(), slug,
                       notes.strip(), enc, ts, ts, slug))
            result = "created"
    _log(slug, name, "set", True)
    write_context_file()
    return result


def project_delete(slug, name):
    if seat_override(slug)[0]:
        raise PermissionError("a pool seat project cannot delete vault entries")
    with _db() as c:
        r = c.execute("SELECT id, created_by FROM secrets WHERE name=?", (name,)).fetchone()
        if not r:
            raise KeyError(f"{name}: not found")
        if r["created_by"] != slug:
            _log(slug, name, "delete", False)
            raise PermissionError(f"{name} was not created by project {slug}: only the user can delete it")
        c.execute("DELETE FROM secrets WHERE id=?", (r["id"],))
    _log(slug, name, "delete", True)
    write_context_file()


def project_reveal(slug, names, op="get"):
    """{name: value} for entries assigned to the project; PermissionError/KeyError otherwise."""
    out = {}
    with _db() as c:
        rows = {r["name"]: r for r in c.execute("SELECT name, projects, value_enc FROM secrets")}
    for n in names:
        r = rows.get(n)
        if r is None:
            _log(slug, n, op, False)
            raise KeyError(f"{n}: not found")
        if not assigned(r["projects"], slug):
            _log(slug, n, op, False)
            raise PermissionError(f"{n} is not assigned to project {slug}: assign it in "
                                  "Ork → Vault (Projects)")
        out[n] = _cipher().decrypt(r["value_enc"].encode()).decode()
        _log(slug, n, op, True)
    return out


# ---------- client side (chats, apps, scripts inside a project folder) ----------

def _find_token():
    tok = os.environ.get("ORK_VAULT_TOKEN", "").strip()
    if tok:
        return tok
    d = Path.cwd().resolve()
    starts = [Path(os.environ["ORK_PROJECT_DIR"])] if os.environ.get("ORK_PROJECT_DIR") else []
    for p in (*starts, d, *d.parents):
        f = p / ".ork" / TOKEN_FILE
        try:
            return f.read_text(encoding="utf-8").strip()
        except OSError:
            continue
    return ""


def _broker(op, names=()):
    tok = _find_token()
    if not tok:
        raise RuntimeError("no project token here: run this inside an Ork project folder "
                           "(host administrators: vault.py --admin …)")
    url = f"http://127.0.0.1:{config.live_port()}/api/vault/project"
    req = urllib.request.Request(url, method="POST",
                                 data=json.dumps({"op": op, "names": list(names)}).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": f"Bearer {tok}"})
    import time
    deadline = time.time() + float(os.environ.get("ORK_VAULT_WAIT", "30"))
    while True:
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode()).get("error")
            except ValueError:
                msg = None
            raise RuntimeError(msg or f"HTTP {e.code}")
        except OSError as e:
            if time.time() > deadline:     # Ork restarting, or an app started before it at boot
                raise RuntimeError(f"Ork does not answer on port {config.live_port()} ({e})")
            time.sleep(2)


def client_values(names, op="get"):
    """{name: value} through Ork, for the project of the current folder."""
    return _broker(op, names)["values"]


def client_entries():
    return _broker("list")["entries"]


def _broker_body(body):
    """POST to the broker with a full JSON body (set/delete)."""
    tok = _find_token()
    if not tok:
        raise RuntimeError("no project token here: run this inside an Ork project folder")
    req = urllib.request.Request(f"http://127.0.0.1:{config.live_port()}/api/vault/project", method="POST",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {tok}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read().decode()).get("error")
        except ValueError:
            msg = None
        raise RuntimeError(msg or f"HTTP {e.code}")
    except OSError as e:
        raise RuntimeError(f"Ork does not answer on port {config.live_port()} ({e})")


# Source of the shared context: the common Ork rules for every project chat.
def context_table():
    """The vault list as it appears in the shared rules (the "{table}" placeholder).

    Usage notes of the entries without credentials (machines, local LLMs…) live in the
    knowledgebase as generated pages (ork/resources/<NAME>, see kb.sync_resources); they are
    inlined here only while the knowledgebase is not running."""
    rows = list_secrets()
    if not rows:
        return "_No keys saved._"
    try:
        import kb
        kb_on = kb.status()["active"]
    except Exception:
        kb_on = False
    lines = ["| Name | Service | What it is for | Projects |", "|---|---|---|---|"]
    for r in rows:
        what = r["label"] or "—"
        if r.get("empty") and r.get("notes") and kb_on:
            what += f" (how to use: `ork/resources/{r['name']}`)"
        cells = [f"`{r['name']}`", r["provider"] or "—", what, r["projects"] or "—"]
        lines.append("| " + " | ".join(c.replace("|", "/").replace("\n", " ") for c in cells) + " |")
    table = "\n".join(lines)
    usage = [r for r in rows if r.get("empty") and r.get("notes")]
    if usage and not kb_on:
        table += "\n\n### Resources without credentials (how to use them)\n"
        for r in usage:
            table += f"\n**`{r['name']}`** — {r['label'] or r['provider'] or ''}\n\n{r['notes'].strip()}\n"
    return table


def write_context_file():
    """Regenerate the context delivered to the chats (the vault list is part of it) and the
    resource pages of the knowledgebase."""
    import context
    try:
        context.write_all()
    except Exception as e:          # a harness that cannot be probed must not stop Ork
        print(f"Warn: context files: {e}", file=sys.stderr, flush=True)
    try:
        import kb
        kb.sync_resources()
    except Exception as e:
        print(f"Warn: knowledgebase resource pages: {e}", file=sys.stderr, flush=True)


def _mask(value):
    if not value:
        return "(no value)"
    if len(value) <= 8:
        return "•" * len(value)
    return value[:4] + "…" + value[-4:]


def _public(row):
    d = dict(row)
    enc = d.pop("value_enc")
    try:
        plain = _cipher().decrypt(enc.encode()).decode()
        d["masked"] = _mask(plain)
        d["empty"] = not plain
    except InvalidToken:
        d["masked"] = "⚠ cannot decrypt"
    return d


def _clean(body, partial=False):
    out = {}
    for k in FIELDS:
        if k in body or not partial:
            v = body.get(k, "")
            if k == "projects":      # a list of slugs from the UI, or text ("a,b", "*")
                items = v if isinstance(v, list) else parse_projects(v if isinstance(v, str) else "")
                if not all(isinstance(x, str) and (x == ALL_PROJECTS or SLUG_RE.match(x)) for x in items):
                    raise ValueError("'projects': project slugs, or * for every project")
                _refuse_seats(set(items) - {ALL_PROJECTS})
                v = format_projects(items)
            if not isinstance(v, str):
                raise ValueError(f"'{k}' must be a string")
            out[k] = v.strip()
    if "name" in out:
        if not NAME_RE.match(out["name"]):
            raise ValueError("Invalid name: use letters, digits and _ (e.g. OPENROUTER_API_KEY)")
    for k, limit in (("label", 120), ("provider", 60), ("projects", 500), ("notes", 4000)):
        if len(out.get(k, "")) > limit:
            raise ValueError(f"'{k}' is too long")
    if "value" in body or not partial:
        v = body.get("value", "")
        if not isinstance(v, str):
            raise ValueError("Invalid value")
        # An empty value is allowed: entries like a self-hosted LLM endpoint have no secret,
        # only a description of how to use them.
        if len(v) > 16 * 1024:
            raise ValueError("Value too long")
        out["value_enc"] = _cipher().encrypt(v.encode()).decode()
    return out


def list_secrets():
    with _db() as c:
        rows = c.execute("SELECT * FROM secrets ORDER BY lower(name)").fetchall()
    return [_public(r) for r in rows]


def get_secret(sid):
    with _db() as c:
        r = c.execute("SELECT * FROM secrets WHERE id=?", (sid,)).fetchone()
    return _public(r) if r else None


def reveal(sid=None, name=None):
    with _db() as c:
        if sid is not None:
            r = c.execute("SELECT value_enc FROM secrets WHERE id=?", (sid,)).fetchone()
        else:
            r = c.execute("SELECT value_enc FROM secrets WHERE name=?", (name,)).fetchone()
    if not r:
        return None
    return _cipher().decrypt(r[0].encode()).decode()


def create_secret(body):
    data = _clean(body)
    sid = _secrets.token_hex(6)
    ts = _now()
    try:
        with _db() as c:
            c.execute(
                "INSERT INTO secrets(id,name,label,provider,projects,notes,value_enc,"
                "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (sid, data["name"], data["label"], data["provider"], data["projects"],
                 data["notes"], data["value_enc"], ts, ts))
    except sqlite3.IntegrityError:
        raise ValueError(f"A key named {data['name']} already exists")
    write_context_file()
    return get_secret(sid)


def update_secret(sid, body):
    if not get_secret(sid):
        return None
    data = _clean(body, partial=True)
    if not data:
        return get_secret(sid)
    data["updated_at"] = _now()
    cur = get_secret(sid)
    if "projects" in data and cur.get("created_by") and data["projects"] != cur["created_by"]:
        data["created_by"] = ""      # the user shared it with other projects: it is the user's now
    cols = ", ".join(f"{k}=?" for k in data)
    try:
        with _db() as c:
            c.execute(f"UPDATE secrets SET {cols} WHERE id=?", (*data.values(), sid))
    except sqlite3.IntegrityError:
        raise ValueError(f"A key named {data['name']} already exists")
    write_context_file()
    return get_secret(sid)


def delete_secret(sid):
    with _db() as c:
        deleted = c.execute("DELETE FROM secrets WHERE id=?", (sid,)).rowcount > 0
    if deleted:
        write_context_file()
    return deleted


def _cli_admin(argv):
    if not os.access(VAULT_KEY_FILE, os.R_OK) or not os.access(DB_FILE, os.R_OK):
        sys.exit("vault --admin: only for the host administrator (Ork's user or root): the vault "
                 "key is not readable here. Inside a project use vault.py without --admin.")
    init(context=False)
    cmd = argv[1] if len(argv) > 1 else "list"
    if cmd == "list":
        for s in list_secrets():
            print(s["name"])
    elif cmd == "get" and len(argv) == 3:
        v = reveal(name=argv[2])
        if v is None:
            sys.exit(f"{argv[2]}: not found")
        print(v)
    elif cmd == "env":
        names = argv[2:] or [s["name"] for s in list_secrets()]
        for n in names:
            v = reveal(name=n)
            if v is None:
                sys.exit(f"{n}: not found")
            print(f"export {n}={shlex.quote(v)}")
    elif cmd == "exec" and "--" in argv[2:] and argv.index("--") < len(argv) - 1:
        # Used by systemd units: the keys never appear in the unit file.
        sep = argv.index("--")
        env = os.environ.copy()
        for n in argv[2:sep]:
            v = reveal(name=n)
            if v is None:
                sys.exit(f"{n}: not found")
            env[n] = v
        os.execvpe(argv[sep + 1], argv[sep + 1:], env)
    else:
        sys.exit(__doc__)


def _cli(argv):
    if len(argv) > 1 and argv[1] == "--admin":
        return _cli_admin([argv[0], *argv[2:]])
    cmd = argv[1] if len(argv) > 1 else "list"
    try:
        if cmd == "list":
            for e in client_entries():
                print(e["name"])
        elif cmd == "get" and len(argv) == 3:
            print(client_values([argv[2]])[argv[2]])
        elif cmd == "env" and len(argv) > 2:
            for n, v in client_values(argv[2:], "env").items():
                print(f"export {n}={shlex.quote(v)}")
        elif cmd == "exec" and "--" in argv[2:] and argv.index("--") < len(argv) - 1:
            # Used by app units: the keys never appear in the unit file.
            sep = argv.index("--")
            env = {**os.environ, **client_values(argv[2:sep], "exec")}
            os.execvpe(argv[sep + 1], argv[sep + 1:], env)
        elif cmd == "set" and len(argv) >= 3:
            import argparse
            ap = argparse.ArgumentParser(prog="vault.py set")
            ap.add_argument("name")
            ap.add_argument("--label", default="")
            ap.add_argument("--provider", default="")
            ap.add_argument("--notes", default="")
            ap.add_argument("--from-file", default="")
            a = ap.parse_args(argv[2:])
            if a.from_file:
                value = Path(a.from_file).read_text(encoding="utf-8")
            elif sys.stdin.isatty():
                import getpass
                value = getpass.getpass(f"value of {a.name}: ")
            else:
                value = sys.stdin.read()
            value = value.rstrip("\n")
            if not value:
                sys.exit("vault: empty value")
            r = _broker_body({"op": "set", "name": a.name, "value": value, "label": a.label,
                              "provider": a.provider, "notes": a.notes})
            print(f"{a.name}: {r['result']} (assigned to project {r['project']})")
        elif cmd == "delete" and len(argv) == 3:
            r = _broker_body({"op": "delete", "name": argv[2]})
            print(f"{argv[2]}: deleted")
        else:
            sys.exit(__doc__)
    except RuntimeError as e:
        sys.exit(f"vault: {e}")


if __name__ == "__main__":
    _cli(sys.argv)
