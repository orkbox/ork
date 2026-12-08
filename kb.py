#!/usr/bin/env python3
"""Ork Knowledgebase — a small Markdown wiki the agents read and write over HTTP.

Documents are plain .md files under KB_DIR, versioned in their own git repo:

    ork/...                  Shared Documentation (top level, all projects read it)
    projects/<slug>/...      one hierarchy per project

Access
  agents   `Authorization: Bearer <token>`; every Ork project gets its own token in
           `<project>/.ork/kb-token` (hash in ork.db, table kb_tokens). A token reads the
           whole knowledgebase and writes only under projects/<its slug>/ (plus ork/ when
           the web user allows it for that project).
  web UI   served by Ork at <ork_url>/kb/, behind the Ork login: Ork proxies the request to
           127.0.0.1 and adds X-KB-Session, a short-lived value signed with the key shared
           with Ork (settings kb_secret). That user can edit every page.
  network  the service listens on 127.0.0.1 and on this host's tailnet address only, and
           refuses any other client address; the web session header is accepted from
           127.0.0.1 only (i.e. from Ork's proxy).

Writes that look like secrets (key formats, credentials in URLs, any value stored in the
Ork vault) are refused: secrets belong in the vault (Ork → Vault).

Service   kb.py serve                 (systemd unit <instance>-kb, installed by Ork)
Agents    kb.py help | whoami | ls [PREFIX] | search QUERY [--in PREFIX] | read PATH [--rev R]
          | write PATH [FILE] | append PATH [FILE] | edit PATH --old A --new B | rm PATH
          | mv FROM TO | links PATH | history PATH
          The token comes from $ORK_KB_TOKEN or the nearest .ork/kb-token above the cwd.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import posixpath
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import config

KB_DIR = Path(os.environ.get("ORK_KB_DIR") or config.ORK_HOME / "knowledgebase")
KB_PORT = config.KB_PORT
UNIT = config.unit("kb")
UNIT_FILE = config.unit_dir("service") / f"{UNIT}.service"   # a user unit of Ork's user in user mode
LOG_FILE = config.ORK_HOME / "logs" / "kb.log"
UI_FILE = config.CODE_DIR / "kb.html"
SEED_DIR = config.CODE_DIR / "kb_seed"           # default pages, e.g. kb_seed/ork/index.md
SNARKDOWN = config.CODE_DIR / "assets" / "snarkdown.js"
TOKEN_REL = ".ork/kb-token"
TOKEN_PREFIX = "okb_"
TOKEN_RE = re.compile(r"^okb_[A-Za-z0-9_-]{40,}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,49}$")
SEG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
SHARED, PROJECTS = "ork", "projects"
POOLS = "pools"     # sections shared with the seats of a pool (pools.py), written as "pool:<seat>"
MAX_DOC = 512 * 1024
MAX_DEPTH = 10
SESSION_AGE = 300            # X-KB-Session values signed by Ork's proxy, per request
TAILNET_V4 = ipaddress.ip_network("100.64.0.0/10")
TAILNET_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- tokens and signing (also used by server.py) ----------

def _db():
    return sqlite3.connect(config.DB_FILE, timeout=10)


def init_db():
    with _db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS kb_tokens (
                         slug TEXT PRIMARY KEY,
                         token_hash TEXT NOT NULL UNIQUE,
                         created_at TEXT NOT NULL,
                         can_write_shared INTEGER NOT NULL DEFAULT 0)""")


def _hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


_SECRET = []


def _secret():
    """HMAC key shared by Ork (its /kb/ proxy signs X-KB-Session) and the service."""
    if _SECRET:
        return _SECRET[0]
    with _db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        r = c.execute("SELECT value FROM settings WHERE key='kb_secret'").fetchone()
        if r:
            return bytes.fromhex(r[0])
        key = secrets.token_hex(32)
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('kb_secret', ?)", (key,))
        r = c.execute("SELECT value FROM settings WHERE key='kb_secret'").fetchone()
    _SECRET.append(bytes.fromhex(r[0]))
    return _SECRET[0]


def _is_pool_seat(slug):
    try:
        with _db() as c:
            r = c.execute("SELECT COALESCE(pool_seat,0) FROM projects WHERE id=?", (slug,)).fetchone()
        return bool(r and r[0])
    except sqlite3.Error:
        return False


def drop_seat_token(slug):
    """A pool seat project: its token is revoked and its token file removed."""
    with _db() as c:
        c.execute("DELETE FROM kb_tokens WHERE slug=?", (slug,))
    try:
        p = token_path(slug)
        if p.is_file() or p.is_symlink():
            p.unlink()
    except OSError:
        pass


def token_path(slug):
    return config.project_dir(slug) / TOKEN_REL


def _exclude_from_git(pdir):
    """The token file never goes into the project's git, whatever its .gitignore says."""
    git = pdir / ".git"
    if not git.is_dir():
        return
    exc = git / "info" / "exclude"
    try:
        text = exc.read_text(encoding="utf-8") if exc.exists() else ""
        if "/" + TOKEN_REL not in text.split("\n"):
            config.write_project_file(exc, ("" if text.endswith("\n") or not text else "\n")
                                      + "/" + TOKEN_REL + "\n", append=True)
    except OSError:
        pass


def ensure_token(slug, rotate=False):
    """Make sure the project has a valid token file and its hash is registered.

    Returns the token file path (never the token), or None when the project has no folder.
    """
    if not SLUG_RE.match(slug or ""):
        raise ValueError("invalid project slug")
    pdir = config.project_dir(slug)
    if not pdir.is_dir():
        return None
    if _is_pool_seat(slug):         # works for another Ork's pool: no knowledgebase at all
        drop_seat_token(slug)
        return None
    f = token_path(slug)
    tok = None
    if not rotate:
        try:
            tok = f.read_text(encoding="utf-8").strip()
        except OSError:
            tok = None
        if tok and not TOKEN_RE.match(tok):
            tok = None
    init_db()
    with _db() as c:
        row = c.execute("SELECT token_hash FROM kb_tokens WHERE slug=?", (slug,)).fetchone()
        if tok and row and hmac.compare_digest(row[0], _hash(tok)):
            if config.USER_MODE and not f.is_symlink():
                os.chmod(f, 0o640)    # the chats run as the harness user (group of the folder)
            _exclude_from_git(pdir)
            return f
        if not tok:
            tok = TOKEN_PREFIX + secrets.token_urlsafe(36)
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.name + ".tmp")
            mode = 0o640 if config.USER_MODE else 0o600
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(tok + "\n")
            os.chmod(tmp, mode)
            os.replace(tmp, f)
        c.execute("INSERT INTO kb_tokens(slug, token_hash, created_at) VALUES(?,?,?) "
                  "ON CONFLICT(slug) DO UPDATE SET token_hash=excluded.token_hash, "
                  "created_at=excluded.created_at", (slug, _hash(tok), now_iso()))
    _exclude_from_git(pdir)
    return f


def revoke(slug):
    init_db()
    with _db() as c:
        c.execute("DELETE FROM kb_tokens WHERE slug=?", (slug,))


def set_shared_writer(slug, allowed):
    init_db()
    with _db() as c:
        n = c.execute("UPDATE kb_tokens SET can_write_shared=? WHERE slug=?",
                      (1 if allowed else 0, slug)).rowcount
    if not n:
        raise ValueError("this project has no knowledgebase token")


def ensure_all():
    """Every project folder gets a token (run by Ork at startup)."""
    init_db()
    try:
        with _db() as c:
            slugs = [r[0] for r in c.execute("SELECT id FROM projects")]
    except sqlite3.Error:
        return
    for s in slugs:
        try:
            ensure_token(s)
        except Exception as e:
            print(f"kb: token for {s}: {e}", file=sys.stderr, flush=True)


def _api(method, path, body=None, user="ork"):
    """Call the running service as the web user `user` (Ork's own writes: commits by "web:ork")."""
    import http.client
    headers = {"X-KB-Session": web_session(user), "X-KB-UI": "1", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    conn = http.client.HTTPConnection("127.0.0.1", KB_PORT, timeout=15)
    try:
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
    finally:
        conn.close()
    try:
        return r.status, json.loads(raw or b"{}")
    except ValueError:
        return r.status, {"raw": raw.decode("utf-8", "replace")}


RESOURCE_MARK = "> Generated by Ork from the vault"


def sync_resources():
    """ork/resources/<NAME>.md for every vault entry without credentials that has usage
    notes (the vault stays the source: edit them in Ork → Vault), plus an index."""
    import vault
    if not status()["active"]:
        return "inactive"
    rows = vault.list_secrets()
    want = {}
    for r in rows:
        if r.get("empty") and r.get("notes"):
            meta = " · ".join(x for x in (r["provider"], r["label"]) if x)
            want[f"{SHARED}/resources/{r['name']}.md"] = (
                f"# {r['name']}\n\n{RESOURCE_MARK} entry `{r['name']}` (Ork → Vault): edit the "
                f"notes there, changes made here are overwritten.\n\n**{meta}**"
                + (f" · projects: {r['projects']}" if r["projects"] else "") + "\n\n" + r["notes"].strip() + "\n")
    lines = [f"# Resources\n\n{RESOURCE_MARK} (Ork → Vault): the entries of the vault. Values are "
             "never here; entries without credentials are machines and services with usage notes.\n",
             "| Entry | Service | What it is for | Projects |", "|---|---|---|---|"]
    for r in rows:
        name = f"[[{r['name']}]]" if f"{SHARED}/resources/{r['name']}.md" in want else f"`{r['name']}`"
        cells = [name, r["provider"] or "—", r["label"] or "—", r["projects"] or "—"]
        lines.append("| " + " | ".join(c.replace("|", "/").replace("\n", " ") for c in cells) + " |")
    want[f"{SHARED}/resources/index.md"] = "\n".join(lines) + "\n"
    out = []
    for path, text in want.items():
        st, res = _api("PUT", "/api/doc/" + quote(path), {"content": text})
        if st >= 400:
            out.append(f"{path}: {res.get('error')}")
    st, tree = _api("GET", f"/api/tree?prefix={SHARED}/resources")
    for d in tree.get("docs", []) if st == 200 else []:
        if d["path"] not in want:
            st2, doc = _api("GET", "/api/doc/" + quote(d["path"]) + "?meta=1")
            if st2 == 200 and RESOURCE_MARK in doc.get("content", ""):
                _api("DELETE", "/api/doc/" + quote(d["path"]))
    return "; ".join(out) or "ok"


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign(payload):
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return body + "." + hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()


def unsign(value, kind):
    body, _, sig = (value or "").partition(".")
    if not body or not sig:
        return None
    good = hmac.new(_secret(), body.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good, sig):
        return None
    try:
        p = json.loads(_unb64(body))
    except (ValueError, TypeError):
        return None
    if not isinstance(p, dict) or p.get("k") != kind or p.get("exp", 0) < time.time():
        return None
    return p


def web_session(user):
    """Header value Ork's /kb/ proxy sends for the signed-in Ork user."""
    return sign({"k": "session", "u": user, "exp": int(time.time()) + SESSION_AGE})


def url():
    """Address of the API for the agents (tailnet / this host)."""
    return config.effective()["kb_url"].rstrip("/")


def ui_url():
    """Address of the web UI: through Ork, behind its login."""
    return config.effective()["public_url"].rstrip("/") + "/kb/"


# ---------- the systemd unit (installed and refreshed by Ork) ----------

def _unit_env():
    """Environment lines that tie the service to this installation (same values as Ork's)."""
    env = {"ORK_INSTANCE": config.INSTANCE, "ORK_HOME": str(config.ORK_HOME),
           "ORK_KB_PORT": str(KB_PORT), "HOME": str(config.USER_HOME)}
    for k in ("ORK_VAULT_KEY", "ORK_KB_DIR", "ORK_KB_LISTEN", "ORK_NO_WEB_UI", "ORK_RUN_MODE",
              "ORK_HARNESS_USER"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return "".join(f'Environment="{k}={v}"\n' for k, v in env.items())


def unit_text():
    meta = {"instance": config.INSTANCE, "project": "", "port": KB_PORT, "url": ui_url(), "keys": [],
            "log": str(LOG_FILE), "ork": "knowledgebase"}
    return f"""# ork-app: {json.dumps(meta)}
[Unit]
Description=Ork Knowledgebase: Markdown docs API and wiki for the agents (tailnet only)
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
Type=simple
{"" if config.USER_MODE else "User=root" + chr(10)}WorkingDirectory={config.CODE_DIR}
{_unit_env()}ExecStart=/usr/bin/python3 {config.CODE_DIR / 'kb.py'} serve
Restart=always
RestartSec=3
UMask=0077
MemoryHigh=200M
MemoryMax=256M
StandardOutput=append:{LOG_FILE}
StandardError=append:{LOG_FILE}

[Install]
WantedBy={"default.target" if config.USER_MODE else "multi-user.target"}
"""


def _systemctl(*args):
    return subprocess.run([*config.systemctl_cmd("service"), *args], capture_output=True, text=True,
                          timeout=60)


def ensure_unit():
    """Install the unit the first time (enabled and started: the knowledgebase is on by
    default); afterwards only refresh its text, keeping the user's enabled/disabled choice."""
    if not Path("/run/systemd/system").exists() or (not config.USER_MODE and os.geteuid() != 0):
        return "skipped"
    text = unit_text()
    first = not UNIT_FILE.exists()
    if not first and UNIT_FILE.read_text(encoding="utf-8") == text:
        return "unchanged"
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    UNIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    UNIT_FILE.write_text(text, encoding="utf-8")
    _systemctl("daemon-reload")
    if first:
        _systemctl("enable", "--now", UNIT)
        return "installed"
    if _systemctl("is-active", UNIT).stdout.strip() == "active":
        _systemctl("restart", UNIT)
    return "updated"


def status():
    if not UNIT_FILE.exists():
        return {"installed": False, "enabled": False, "active": False, "url": url(), "ui": ui_url()}
    try:
        active = _systemctl("is-active", UNIT).stdout.strip() == "active"
        enabled = _systemctl("is-enabled", UNIT).stdout.strip() == "enabled"
    except (OSError, subprocess.SubprocessError):
        active = enabled = False
    return {"installed": True, "enabled": enabled, "active": active, "url": url(), "ui": ui_url()}


# ---------- paths and links ----------

class KBError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


def norm_path(p, folder=False):
    """A safe document path: ork/... or projects/<slug>/..., ending in .md (added if missing)."""
    p = unquote(str(p or "")).strip().strip("/")
    p = re.sub(r"/+", "/", p)
    if not folder and p and not p.lower().endswith(".md"):
        p += ".md"
    parts = p.split("/") if p else []
    if not parts or len(parts) > MAX_DEPTH:
        raise KBError(400, f"invalid path {p!r}: use ork/… or projects/<slug>/…")
    if parts[0] == SHARED:
        min_len = 1 if folder else 2
    elif parts[0] == POOLS:          # sections shared with pool seats (pools.py)
        if len(parts) < 2 or not SLUG_RE.match(parts[1]):
            raise KBError(400, f"invalid path {p!r}: pools/<pool>/… needs a pool slug")
        min_len = 2 if folder else 3
    elif parts[0] == PROJECTS:
        if len(parts) < 2 or not SLUG_RE.match(parts[1]):
            raise KBError(400, f"invalid path {p!r}: projects/<slug>/… needs a project slug")
        min_len = 2 if folder else 3
    else:
        raise KBError(400, f"invalid path {p!r}: it must start with ork/ or projects/<slug>/")
    if len(parts) < min_len:
        raise KBError(400, f"invalid path {p!r}: name the document")
    for s in parts:
        if not SEG_RE.match(s) or s in (".", ".."):
            raise KBError(400, f"invalid path segment {s!r}: letters, digits, . _ - "
                               "(no spaces, no leading dot)")
    return "/".join(parts)


_FENCE_RE = re.compile(r"^(```|~~~).*?^\1[^\n]*$", re.S | re.M)
_CODE_RE = re.compile(r"`[^`\n]*`")
WIKI_RE = re.compile(r"\[\[([^\[\]|#\n]+)(#[^\[\]|\n]*)?(?:\|([^\[\]\n]*))?\]\]")
MDLINK_RE = re.compile(r"(?<!!)\[[^\]\n]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")


def resolve_link(base, target):
    """Document path a link points to, or None for external links and anchors.

    `ork/…` and `projects/…` (or with a leading /) are absolute; anything else is relative
    to the folder of the linking document. ".md" is optional.
    """
    t = unquote(target.strip())
    if not t or t.startswith("#") or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", t):
        return None
    t = t.split("#", 1)[0].split("?", 1)[0].strip()
    if not t:
        return None
    if t.startswith("/") or t.startswith((SHARED + "/", PROJECTS + "/", POOLS + "/")):
        cand = t.lstrip("/")
    else:
        cand = posixpath.normpath(posixpath.join(posixpath.dirname(base), t))
    if not cand.lower().endswith(".md"):
        cand += ".md"
    return cand


def extract_links(path, text):
    clean = _CODE_RE.sub("", _FENCE_RE.sub("", text))
    out = []
    for m in WIKI_RE.finditer(clean):
        r = resolve_link(path, m.group(1))
        if r and r not in out:
            out.append(r)
    for m in MDLINK_RE.finditer(clean):
        r = resolve_link(path, m.group(1))
        if r and r not in out:
            out.append(r)
    return out


def doc_title(path, text):
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
    if m:
        t = re.search(r"^title:\s*(.+)$", m.group(1), re.M)
        if t:
            return t.group(1).strip().strip("\"'")[:200]
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()[:200]
    return posixpath.basename(path)[:-3]


def etag(text):
    return hashlib.sha1(text.encode()).hexdigest()[:16]


# ---------- secrets guard ----------

SECRET_PATTERNS = [
    ("private key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("API key (sk-…)", re.compile(r"\bsk-(?:ant-|proj-|or-v1-|or-)?[A-Za-z0-9_-]{20,}")),
    ("GitLab token", re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("Slack token", re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}")),
    ("AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Hugging Face token", re.compile(r"\bhf_[A-Za-z0-9]{30,}")),
    ("xAI key", re.compile(r"\bxai-[A-Za-z0-9]{30,}")),
    ("Stripe key", re.compile(r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{20,}")),
    ("knowledgebase token", re.compile(r"\bokb_[A-Za-z0-9_-]{30,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
]
_URL_CRED_RE = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.-]*://([^\s/:@]+):([^\s/@]+)@")
_PLACEHOLDER_RE = re.compile(r"^(?:[<{\[$*%].*|x+|\.+|password|passwd|pass|secret|pwd|"
                             r"changeme|redacted|hidden|example|your[-_]?password)$", re.I)


def _mask(v):
    return (v[:4] + "…") if len(v) > 4 else "…"


def _vault_values():
    """Plain values of the Ork vault (read on each write, never kept)."""
    try:
        import vault
        with sqlite3.connect(config.DB_FILE, timeout=10) as c:
            rows = c.execute("SELECT name, value_enc FROM secrets").fetchall()
        out = []
        for name, enc in rows:
            if not enc:
                continue
            try:
                v = vault._cipher().decrypt(enc.encode()).decode().strip()
            except Exception:
                continue
            if len(v) >= 8:
                out.append((name, v))
        return out
    except Exception:
        return []


def find_secrets(text):
    found = []
    for label, rx in SECRET_PATTERNS:
        m = rx.search(text)
        if m:
            found.append(f"{label} ({_mask(m.group(0))})")
    for m in _URL_CRED_RE.finditer(text):
        if not _PLACEHOLDER_RE.match(m.group(2)):
            found.append(f"credentials in a URL ({_mask(m.group(0))})")
            break
    for name, v in _vault_values():
        if v in text:
            found.append(f"the value of the vault entry {name}")
    return found


# ---------- the store (files + git) ----------

class Store:
    def __init__(self, root):
        self.root = Path(root)
        self.lock = threading.RLock()       # writes and commits
        self.ilock = threading.Lock()       # the index
        self.docs = {}                      # path -> {title, text, low, mtime, size, links, etag}
        self.meta = {}                      # path -> (author, iso) of the last commit
        self.scanned = 0.0

    # -- git --
    def git(self, *args, check=True, env=None):
        r = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True,
                           timeout=60, env={**os.environ, **(env or {})})
        if check and r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).strip()[-400:])
        return r

    def init(self):
        (self.root / SHARED).mkdir(parents=True, exist_ok=True)
        (self.root / PROJECTS).mkdir(parents=True, exist_ok=True)
        if not (self.root / ".git").is_dir():
            self.git("init", "-q", "-b", "main")
            self.git("config", "user.name", "Ork Knowledgebase")
            self.git("config", "user.email", "kb@ork.local")
        self.commit_external()
        self.seed()
        self.load_meta()
        self.refresh(force=True)

    def seed(self):
        """Default pages shipped in kb_seed/: created when missing, and replaced by a newer
        default only while nobody has edited them (Ork records what it wrote in .seeds.json)."""
        if not SEED_DIR.is_dir():
            return
        state_file = self.root / ".seeds.json"
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        for f in sorted(SEED_DIR.rglob("*.md")):
            rel = f.relative_to(SEED_DIR).as_posix()
            new = config.render(f.read_text(encoding="utf-8"))   # {ork_url}, {ork_home}…
            dest = self.root / rel
            cur = dest.read_text(encoding="utf-8") if dest.exists() else None
            untouched = cur is not None and (etag(cur) == state.get(rel) or etag(cur) in OLD_SEEDS
                                             or (rel not in state and self._only_seeded(rel)))
            if cur != new and (cur is None or untouched):
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(new, encoding="utf-8")
                self.commit([rel], f"{'Update' if cur else 'Create'} {rel} (Ork default page)",
                            ("Ork", "kb@ork.local"))
                cur = new
            if cur == new:
                state[rel] = etag(new)
        shipped = {f.relative_to(SEED_DIR).as_posix() for f in SEED_DIR.rglob("*.md")}
        for rel in sorted(set(state) - shipped):      # a default page Ork no longer ships (renamed)
            dest = self.root / rel
            cur = dest.read_text(encoding="utf-8") if dest.exists() else None
            if cur is not None and etag(cur) == state[rel]:        # nobody edited it: remove it
                dest.unlink()
                self.commit([rel], f"Remove {rel} (Ork default page no longer shipped)", ("Ork", "kb@ork.local"))
            state.pop(rel)                                         # edited pages stay, as the user's
        state_file.write_text(json.dumps(state, indent=1), encoding="utf-8")

    def _only_seeded(self, rel):
        """A page written before .seeds.json existed: untouched when every commit of it is Ork's
        own default-page commit and the file has no uncommitted change."""
        log = self.git("log", "--format=%an%x09%s", "--", rel, check=False).stdout.strip().splitlines()
        dirty = self.git("status", "--porcelain", "--", rel, check=False).stdout.strip()
        return bool(log) and not dirty and all(l.split("\t", 1)[0] == "Ork" and l.endswith("(Ork default page)")
                                               for l in log)

    def commit(self, paths, message, author):
        name, email = author
        self.git("add", "-A", "--", *paths, check=False)
        if not self.git("diff", "--cached", "--quiet", check=False).returncode:
            return
        self.git("commit", "-q", "-m", message, "--author", f"{name} <{email}>",
                 env={"GIT_COMMITTER_NAME": "Ork Knowledgebase", "GIT_COMMITTER_EMAIL": "kb@ork.local"})

    def commit_external(self):
        """Files changed on disk outside the API are committed as such."""
        with self.lock:
            if self.git("status", "--porcelain", check=False).stdout.strip():
                self.git("add", "-A", "--", SHARED, PROJECTS, POOLS, check=False)
                if self.git("diff", "--cached", "--quiet", check=False).returncode:
                    self.git("commit", "-q", "-m", "Changes made on disk", "--author",
                             "disk <disk@kb.ork>", check=False)

    def load_meta(self):
        r = self.git("log", "--format=@@%an|%aI", "--name-only", check=False)
        meta, cur = {}, None
        for line in r.stdout.splitlines():
            if line.startswith("@@"):
                a, _, d = line[2:].partition("|")
                cur = (a, d)
            elif line.strip() and cur and line not in meta:
                meta[line] = cur
        self.meta = meta

    # -- index --
    def refresh(self, force=False):
        if not force and time.time() - self.scanned < 2:
            return
        seen = {}
        for top in (SHARED, PROJECTS, POOLS):
            base = self.root / top
            for dirpath, dirnames, filenames in os.walk(base):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for fn in filenames:
                    if fn.endswith(".md") and not fn.startswith("."):
                        full = Path(dirpath) / fn
                        rel = full.relative_to(self.root).as_posix()
                        try:
                            st = full.stat()
                        except OSError:
                            continue
                        seen[rel] = (st.st_mtime, st.st_size, full)
        with self.ilock:
            for rel in list(self.docs):
                if rel not in seen:
                    del self.docs[rel]
            for rel, (mt, sz, full) in seen.items():
                d = self.docs.get(rel)
                if d and d["mtime"] == mt and d["size"] == sz:
                    continue
                try:
                    text = full.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                self._index(rel, text, mt, sz)
            self.scanned = time.time()

    def _index(self, rel, text, mt, sz):
        self.docs[rel] = {"title": doc_title(rel, text), "text": text, "low": text.lower(),
                          "mtime": mt, "size": sz, "links": extract_links(rel, text),
                          "etag": etag(text)}

    def reindex_one(self, rel):
        f = self.root / rel
        with self.ilock:
            if f.exists():
                st = f.stat()
                self._index(rel, f.read_text(encoding="utf-8", errors="replace"), st.st_mtime, st.st_size)
            else:
                self.docs.pop(rel, None)

    # -- reads --
    def get(self, rel):
        self.refresh()
        return self.docs.get(rel)

    def updated(self, rel):
        d = self.docs.get(rel)
        a, iso = self.meta.get(rel, (None, None))
        if not iso and d:
            iso = datetime.fromtimestamp(d["mtime"], timezone.utc).isoformat(timespec="seconds")
        return a or "disk", iso

    def backlinks(self, rel):
        return sorted(p for p, d in self.docs.items() if rel in d["links"] and p != rel)

    def listing(self, prefix=""):
        self.refresh()
        out = []
        for p in sorted(self.docs):
            if prefix and not (p == prefix or p.startswith(prefix.rstrip("/") + "/")):
                continue
            d = self.docs[p]
            a, iso = self.updated(p)
            out.append({"path": p, "title": d["title"], "size": d["size"], "updated": iso, "author": a})
        return out

    def search(self, q, prefix="", limit=20):
        self.refresh()
        terms = [t for t in re.findall(r"[\w.-]+", q.lower()) if t]
        if not terms:
            return []
        res = []
        for p, d in self.docs.items():
            if prefix and not p.startswith(prefix.rstrip("/") + "/") and p != prefix:
                continue
            low, tl, pl = d["low"], d["title"].lower(), p.lower()
            score = 0
            for t in terms:
                body = low.count(t)
                if not body and t not in tl and t not in pl:
                    score = 0
                    break
                score += min(body, 20) + (8 if t in tl else 0) + (4 if t in pl else 0)
            if score:
                i = low.find(terms[0])
                i = max(0, i if i >= 0 else 0)
                start = max(0, i - 80)
                snip = d["text"][start:i + 160].replace("\n", " ").strip()
                res.append({"path": p, "title": d["title"], "score": score,
                            "snippet": ("…" if start else "") + snip + "…"})
        res.sort(key=lambda r: (-r["score"], r["path"]))
        return res[:max(1, min(limit, 100))]

    def history(self, rel, limit=50):
        r = self.git("log", f"-n{limit}", "--follow", "--format=%H|%an|%aI|%s", "--", rel, check=False)
        out = []
        for line in r.stdout.splitlines():
            h, a, d, s = (line.split("|", 3) + ["", "", ""])[:4]
            out.append({"rev": h, "author": a, "date": d, "message": s})
        return out

    def recent(self, limit=30):
        r = self.git("log", f"-n{limit}", "--format=@@%H|%an|%aI|%s", "--name-status", check=False)
        out, cur = [], None
        for line in r.stdout.splitlines():
            if line.startswith("@@"):
                h, a, d, s = (line[2:].split("|", 3) + ["", "", ""])[:4]
                cur = {"rev": h, "author": a, "date": d, "message": s, "paths": []}
                out.append(cur)
            elif line.strip() and cur is not None:
                st, _, p = line.partition("\t")
                cur["paths"].append({"status": st[:1], "path": p.split("\t")[-1]})
        return out

    def at_rev(self, rel, rev):
        if not re.fullmatch(r"[0-9a-f]{7,40}", rev or ""):
            raise KBError(400, "invalid revision")
        r = self.git("show", f"{rev}:{rel}", check=False)
        if r.returncode != 0:
            raise KBError(404, "this document does not exist at that revision")
        return r.stdout

    # -- writes --
    def write(self, who, rel, text, base=None, message=None):
        if len(text.encode()) > MAX_DOC:
            raise KBError(413, f"document too large (max {MAX_DOC // 1024} KB)")
        text = text.replace("\r\n", "\n")
        bad = find_secrets(text)
        if bad:
            raise KBError(422, "refused: the text looks like it contains secrets (" + "; ".join(bad) +
                          "). The knowledgebase is not for secrets: keep them in Ork's Resources "
                          "(vault) and document only the entry's name.", secrets=bad)
        with self.lock:
            f = self.root / rel
            exists = f.exists()
            cur = f.read_text(encoding="utf-8", errors="replace") if exists else None
            if base is not None and base != "*":
                if (base in ("", "new") and exists) or (base not in ("", "new") and (cur is None or etag(cur) != base)):
                    raise KBError(409, "the document changed since you read it (or already exists): "
                                       "read it again and retry", etag=etag(cur) if cur is not None else None)
            if cur == text:
                return {"changed": False, "created": False}
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name("." + f.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, f)
            self.commit([rel], message or (f"{'Update' if exists else 'Create'} {rel}"), who["author"])
            self.meta[rel] = (who["author"][0], now_iso())
            self.reindex_one(rel)
            return {"changed": True, "created": not exists}

    def delete(self, who, rel, base=None):
        with self.lock:
            f = self.root / rel
            if not f.exists():
                raise KBError(404, "no such document")
            if base and base != "*" and etag(f.read_text(encoding="utf-8", errors="replace")) != base:
                raise KBError(409, "the document changed since you read it")
            f.unlink()
            self._prune(f.parent)
            self.commit([rel], f"Delete {rel}", who["author"])
            self.meta.pop(rel, None)
            self.reindex_one(rel)

    def move(self, who, src, dst):
        with self.lock:
            fs, fd = self.root / src, self.root / dst
            if not fs.exists():
                raise KBError(404, "no such document")
            if fd.exists():
                raise KBError(409, "the destination already exists")
            fd.parent.mkdir(parents=True, exist_ok=True)
            os.replace(fs, fd)
            self._prune(fs.parent)
            self.commit([src, dst], f"Move {src} -> {dst}", who["author"])
            self.meta[dst] = (who["author"][0], now_iso())
            self.meta.pop(src, None)
            self.reindex_one(src)
            self.reindex_one(dst)
        return self.backlinks(src)

    def _prune(self, d):
        stop = {self.root / SHARED, self.root / PROJECTS, self.root / POOLS}
        while d not in stop and self.root in d.parents:
            try:
                d.rmdir()
            except OSError:
                return
            d = d.parent


# etags of default pages shipped by earlier versions: such pages are upgraded automatically.
OLD_SEEDS = {"6409188ff1beb69c"}


# ---------- the HTTP service ----------

STORE = None
_TOKENS_CACHE = {"at": 0.0, "rows": {}}


def _tokens():
    if time.time() - _TOKENS_CACHE["at"] > 5:
        try:
            with _db() as c:
                try:        # never a pool seat's token, even one left over
                    rows = c.execute("SELECT t.token_hash, t.slug, t.can_write_shared FROM kb_tokens t "
                                     "LEFT JOIN projects p ON p.id = t.slug "
                                     "WHERE COALESCE(p.pool_seat, 0) = 0").fetchall()
                except sqlite3.OperationalError:
                    rows = c.execute("SELECT token_hash, slug, can_write_shared FROM kb_tokens").fetchall()
            _TOKENS_CACHE["rows"] = {h: (s, bool(w)) for h, s, w in rows}
            _TOKENS_CACHE["at"] = time.time()
        except sqlite3.Error:
            pass
    return _TOKENS_CACHE["rows"]


def _project_names():
    try:
        with _db() as c:
            return {r[0]: {"name": r[1], "archived": bool(r[2])} for r in
                    c.execute("SELECT id, name, archived FROM projects")}
    except sqlite3.Error:
        return {}


def can_write(who, rel):
    if who["kind"] == "pool":
        return rel.startswith(POOLS + "/")
    if who["kind"] == "web":
        return True
    if rel.startswith(f"{PROJECTS}/{who['slug']}/"):
        return True
    return who.get("shared") and rel.startswith(SHARED + "/")


def help_text(who=None):
    u = url()
    mine = f"projects/{who['slug']}/" if who and who.get("kind") == "project" else "projects/<your-slug>/"
    return f"""# Ork Knowledgebase — guide for agents

Base URL: {u}   (tailnet and the Ork host only)
Auth: `Authorization: Bearer $(cat .ork/kb-token)` (your project's token file).
You can READ everything and WRITE only under `{mine}`{" and `ork/`" if who and who.get("shared") else ""}.

Pages live in this service, **not in your project folder**: create them with `kb.py write`
(on the Ork host, see the end) or `PUT`, never as files or folders of your project.

## Layout
- `ork/…` Shared Documentation (start at `ork/index`)
- `projects/<slug>/…` one section per project; keep `projects/<slug>/index` as its home page

## API (JSON unless noted)
- `GET  /api/whoami`
- `GET  /api/tree?prefix=projects/x`        list documents (path, title, updated, author)
- `GET  /api/search?q=words&prefix=ork`     ranked results with snippets
- `GET  /api/doc/<path>`                     raw Markdown (ETag header = version)
- `GET  /api/doc/<path>?meta=1`              JSON: content, etag, links, backlinks, broken links
- `GET  /api/doc/<path>?rev=<sha>`           an old version
- `PUT  /api/doc/<path>`                     create/replace; body = raw Markdown
                                             (optional `If-Match: <etag>` → 409 if it changed;
                                             `If-Match: new` → create only)
- `PATCH /api/doc/<path>`                    JSON {{"old": "...", "new": "..."}} (exactly one match)
                                             or {{"append": "..."}}
- `DELETE /api/doc/<path>`
- `POST /api/move`                           JSON {{"from": "...", "to": "..."}}
- `GET  /api/history/<path>` · `GET /api/recent`

Paths: letters, digits, `. _ -`, no spaces; `.md` is added when missing.
Links: `[[ork/page]]`, `[[page]]` (same folder), `[[projects/x/page|label]]`, or Markdown links.

## Rules
- Search first; update a page rather than creating a near-duplicate. One topic per page.
- Put durable knowledge here (how-tos, runbooks, architecture notes, decisions, resources and
  how to use them); keep the project's status in its own instruction file.
- NEVER write secrets (keys, passwords, tokens, credentials in URLs): such writes are refused
  (HTTP 422). Name the vault entry instead (Ork → Vault).

## On the Ork host
`python3 {config.CODE_DIR}/kb.py search "words" | read PATH | write PATH [FILE] | append PATH [FILE]
 | edit PATH --old A --new B | ls [PREFIX] | links PATH | history PATH | rm PATH | mv A B`
(FILE omitted: the text is read from stdin. Example: `kb.py write {mine}index notes.md`.)
"""


class Handler(BaseHTTPRequestHandler):
    server_version = "OrkKB/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stdout.write("%s %s %s\n" % (now_iso(), self.client_address[0], fmt % args))
        sys.stdout.flush()

    # -- helpers --
    def _send(self, status, body, ctype, headers=()):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status, obj, headers=()):
        self._send(status, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8", headers)

    def _err(self, e):
        self._json(e.status, {"error": e.message, **e.extra})

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_DOC + 64 * 1024:
            raise KBError(413, "request too large")
        return self.rfile.read(n) if n else b""

    def _json_body(self):
        raw = self._body()
        try:
            v = json.loads(raw or b"{}")
        except ValueError:
            raise KBError(400, "invalid JSON")
        if not isinstance(v, dict):
            raise KBError(400, "a JSON object is required")
        return v

    def _allowed(self):
        try:
            ip = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return False
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        return ip.is_loopback or ip in TAILNET_V4 or ip in TAILNET_V6

    def _loopback(self):
        try:
            ip = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return False
        return ip.is_loopback or bool(getattr(ip, "ipv4_mapped", None) and ip.ipv4_mapped.is_loopback)

    def _who(self):
        auth = self.headers.get("Authorization") or ""
        if auth.lower().startswith("bearer "):
            tok = auth[7:].strip()
            row = _tokens().get(_hash(tok)) if TOKEN_RE.match(tok) else None
            if not row:
                raise KBError(401, "invalid or revoked token")
            slug, shared = row
            return {"kind": "project", "slug": slug, "shared": shared,
                    "author": (slug, f"{slug}@kb.ork")}
        s = unsign(self.headers.get("X-KB-Session"), "session") if self._loopback() else None
        if s and str(s.get("u", "")).startswith("pool:"):     # Ork, for a seat of one of its pools
            return {"kind": "pool", "user": s["u"], "author": (s["u"], "pool@kb.ork")}
        if s:
            return {"kind": "web", "user": s["u"], "author": (f"web:{s['u']}", "web@kb.ork")}
        raise KBError(401, f"open the web UI from Ork ({ui_url()}) or send a project token")

    def _check_write(self, who):
        # The browser session writes only from this page's scripts (a custom header cannot be
        # sent cross-site without a CORS preflight, which this service never allows).
        if who["kind"] == "web" and self.headers.get("X-KB-UI") != "1":
            raise KBError(403, "missing X-KB-UI header")

    def _route(self):
        u = urlparse(self.path)
        return u.path, {k: v[-1] for k, v in parse_qs(u.query).items()}

    # -- dispatch --
    def handle_one_request(self):
        try:
            super().handle_one_request()
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def _dispatch(self, method):
        if not self._allowed():
            self._send(403, "Forbidden: the knowledgebase answers on the tailnet and on the Ork host only.\n",
                       "text/plain; charset=utf-8")
            return
        path, q = self._route()
        try:
            if method == "GET" and path in ("/", "/index.html", "/assets/snarkdown.js") \
                    and config.NO_WEB_UI:
                raise KBError(404, "web UI disabled (ORK_NO_WEB_UI): use /api/")
            if method == "GET" and path in ("/", "/index.html"):
                return self._ui()
            if method == "GET" and path == "/assets/snarkdown.js":
                return self._send(200, SNARKDOWN.read_bytes(), "text/javascript; charset=utf-8")
            if method == "GET" and path == "/healthz":
                return self._json(200, {"ok": True})
            if path == "/api/help" and method == "GET":
                try:
                    who = self._who()
                except KBError:
                    who = None
                return self._send(200, help_text(who), "text/markdown; charset=utf-8")
            if not path.startswith("/api/"):
                raise KBError(404, "not found")
            who = self._who()
            if method != "GET":
                self._check_write(who)
            return self._api(method, path, q, who)
        except KBError as e:
            self._err(e)
        except Exception as e:      # keep the service up; the log has the details
            import traceback
            traceback.print_exc()
            self._json(500, {"error": f"internal error: {e}"})

    def do_GET(self):
        self._dispatch("GET")

    def do_HEAD(self):
        self._dispatch("GET")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_PATCH(self):
        self._dispatch("PATCH")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_OPTIONS(self):
        self._send(405, "", "text/plain")

    # -- pages --
    def _ui(self):
        html = UI_FILE.read_text(encoding="utf-8").replace("{{KB_UI_URL}}", ui_url())
        self._send(200, html, "text/html; charset=utf-8", [
            ("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; "
             "style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; connect-src 'self'; "
             "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),
            ("X-Frame-Options", "DENY")])

    # -- API --
    def _pool_scope(self, path, q):
        """L2: Ork's sessions for pool seats ("pool:…") read and write only under pools/ (Ork checks
        the exact section; this is the KB service's own fence)."""
        if path == "/api/whoami":
            return
        if path in ("/api/tree", "/api/search"):
            pre = q.get("prefix", "").strip("/")
            if pre and norm_path(pre, folder=True).startswith(POOLS + "/"):
                return
        m = re.match(r"^/api/(doc|history|links)/(.+)$", path)
        if m:
            try:
                if norm_path(m.group(2)).startswith(POOLS + "/"):
                    return
            except KBError:
                pass
        raise KBError(403, "a pool seat reads and writes only under pools/")

    def _api(self, method, path, q, who):
        st = STORE
        if who["kind"] == "pool":
            self._pool_scope(path, q)
        if path == "/api/whoami" and method == "GET":
            if who["kind"] == "pool":
                return self._json(200, {"kind": "pool", "user": who["user"], "write": [POOLS + "/"]})
            if who["kind"] == "web":
                return self._json(200, {"kind": "web", "user": who["user"], "write": ["ork/", "projects/"],
                                        "ork_url": config.effective()["public_url"]})
            w = [f"{PROJECTS}/{who['slug']}/"] + ([SHARED + "/"] if who["shared"] else [])
            return self._json(200, {"kind": "project", "project": who["slug"], "write": w, "read": ["ork/", "projects/"]})
        if path == "/api/tree" and method == "GET":
            prefix = q.get("prefix", "").strip("/")
            if prefix:
                prefix = norm_path(prefix, folder=True)
            names = _project_names()
            docs = st.listing(prefix)
            slugs = sorted({d["path"].split("/")[1] for d in docs if d["path"].startswith(PROJECTS + "/")} |
                           (set(names) if not prefix else set()))
            projects = [{"slug": s, "name": names.get(s, {}).get("name") or s,
                         "archived": names.get(s, {}).get("archived", False),
                         "deleted": s not in names} for s in slugs]
            return self._json(200, {"docs": docs, "projects": projects})
        if path == "/api/search" and method == "GET":
            prefix = q.get("prefix", "").strip("/")
            if prefix:
                prefix = norm_path(prefix, folder=True)
            try:
                limit = int(q.get("limit", "20"))
            except ValueError:
                limit = 20
            return self._json(200, {"query": q.get("q", ""), "results": st.search(q.get("q", ""), prefix, limit)})
        if path == "/api/recent" and method == "GET":
            try:
                limit = max(1, min(int(q.get("limit", "30")), 200))
            except ValueError:
                limit = 30
            return self._json(200, {"changes": st.recent(limit)})
        if path == "/api/move" and method == "POST":
            b = self._json_body()
            src, dst = norm_path(b.get("from")), norm_path(b.get("to"))
            if not (can_write(who, src) and can_write(who, dst)):
                raise KBError(403, self._denied(who))
            stale = st.move(who, src, dst)
            return self._json(200, {"ok": True, "path": dst, "stale_backlinks": stale})
        if path == "/api/access":
            return self._access(method, q, who)
        m = re.match(r"^/api/(doc|history|links)/(.+)$", path)
        if not m:
            raise KBError(404, "unknown endpoint (see /api/help)")
        kind, rel = m.group(1), norm_path(m.group(2))
        if kind == "history" and method == "GET":
            return self._json(200, {"path": rel, "history": st.history(rel)})
        if kind == "links" and method == "GET":
            d = st.get(rel)
            if not d:
                raise KBError(404, "no such document")
            return self._json(200, self._links(rel, d))
        if kind != "doc":
            raise KBError(405, "method not allowed")
        if method == "GET":
            return self._get_doc(rel, q, who)
        if not can_write(who, rel):
            raise KBError(403, self._denied(who))
        base = self.headers.get("If-Match")
        base = base.strip().strip('"') if base else None
        if method == "PUT":
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype == "application/json":
                b = self._json_body()
                text = b.get("content")
                if not isinstance(text, str):
                    raise KBError(400, "JSON body needs a \"content\" string")
                base = b.get("base", base)
                msg = b.get("message")
            else:
                text = self._body().decode("utf-8", errors="replace")
                msg = None
            r = st.write(who, rel, text, base, msg if isinstance(msg, str) and msg.strip() else None)
            return self._json(201 if r["created"] else 200, {**r, **self._meta(rel, who)})
        if method == "PATCH":
            b = self._json_body()
            d = st.get(rel)
            if not d:
                raise KBError(404, "no such document (use PUT to create it)")
            cur = d["text"]
            if "append" in b:
                add = str(b["append"])
                text = cur.rstrip("\n") + "\n\n" + add.strip("\n") + "\n"
            elif "old" in b and "new" in b:
                old, new = str(b["old"]), str(b["new"])
                n = cur.count(old) if old else 0
                if n != 1:
                    raise KBError(409 if n else 422, f"\"old\" must occur exactly once (found {n})")
                text = cur.replace(old, new, 1)
            else:
                raise KBError(400, "PATCH needs {\"old\", \"new\"} or {\"append\"}")
            r = st.write(who, rel, text, base or d["etag"])
            return self._json(200, {**r, **self._meta(rel, who)})
        if method == "DELETE":
            st.delete(who, rel, base)
            return self._json(200, {"ok": True, "path": rel, "stale_backlinks": st.backlinks(rel)})
        raise KBError(405, "method not allowed")

    def _denied(self, who):
        return (f"read-only for project {who['slug']}: it writes only under projects/{who['slug']}/"
                + (" and ork/" if who.get("shared") else ""))

    def _links(self, rel, d):
        st = STORE
        links = d["links"]
        return {"links": [l for l in links if l in st.docs], "broken": [l for l in links if l not in st.docs],
                "backlinks": st.backlinks(rel)}

    def _meta(self, rel, who):
        d = STORE.get(rel)
        if not d:
            return {"path": rel}
        a, iso = STORE.updated(rel)
        return {"path": rel, "title": d["title"], "etag": d["etag"], "updated": iso, "author": a,
                "writable": bool(can_write(who, rel)), **self._links(rel, d)}

    def _get_doc(self, rel, q, who):
        if q.get("rev"):
            text = STORE.at_rev(rel, q["rev"])
            if q.get("meta"):
                return self._json(200, {"path": rel, "rev": q["rev"], "content": text, "title": doc_title(rel, text)})
            return self._send(200, text, "text/markdown; charset=utf-8")
        d = STORE.get(rel)
        if not d:
            raise KBError(404, "no such document", path=rel, writable=bool(can_write(who, rel)))
        if q.get("meta") or "application/json" in (self.headers.get("Accept") or ""):
            return self._json(200, {**self._meta(rel, who), "content": d["text"]}, [("ETag", f'"{d["etag"]}"')])
        return self._send(200, d["text"], "text/markdown; charset=utf-8", [("ETag", f'"{d["etag"]}"')])

    def _access(self, method, q, who):
        if who["kind"] != "web":
            raise KBError(403, "only the web user manages access")
        names = _project_names()
        if method == "GET":
            init_db()
            with _db() as c:
                rows = {r[0]: (r[1], bool(r[2])) for r in
                        c.execute("SELECT slug, created_at, can_write_shared FROM kb_tokens")}
            out = [{"slug": s, "name": names.get(s, {}).get("name") or s, "token": s in rows,
                    "since": rows.get(s, (None, False))[0], "can_write_shared": rows.get(s, (None, False))[1]}
                   for s in sorted(set(names) | set(rows))]
            return self._json(200, {"projects": out})
        if method == "POST":
            b = self._json_body()
            slug = str(b.get("slug") or "")
            if slug not in names:
                raise KBError(404, "unknown project")
            if b.get("rotate"):
                ensure_token(slug, rotate=True)
            if "can_write_shared" in b:
                set_shared_writer(slug, bool(b["can_write_shared"]))
            _TOKENS_CACHE["at"] = 0
            return self._json(200, {"ok": True})
        raise KBError(405, "method not allowed")


def next_route(nxt):
    """Hash route of the web UI for a link: a page (`PATH`, `doc/PATH`, `edit/PATH`, `history/PATH`),
    `recent` or `access`; anything else goes to the home page."""
    nxt = (nxt or "").strip().lstrip("#/")
    if nxt in ("recent", "access"):
        return nxt
    m = re.match(r"^(doc|edit|history)/(.+)$", nxt)
    kind, p = (m.group(1), m.group(2)) if m else ("doc", nxt)
    try:
        return f"{kind}/{quote(norm_path(p))}" if p else ""
    except KBError:
        return ""


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 32


def _listen(addr, port):
    srv = _Server((addr, port), Handler)
    threading.Thread(target=srv.serve_forever, name=f"kb-{addr}", daemon=True).start()
    print(f"{now_iso()} listening on http://{addr}:{port}", flush=True)
    return srv


def serve():
    global STORE
    init_db()
    _secret()
    STORE = Store(KB_DIR)
    STORE.init()
    port = KB_PORT
    _listen("127.0.0.1", port)
    extra = [a.strip() for a in os.environ.get("ORK_KB_LISTEN", "").split(",") if a.strip()]
    pending = set(extra)
    auto = not extra and os.environ.get("ORK_KB_LOCAL_ONLY") != "1"
    bound = set()
    last_sweep = time.time()
    while True:
        # The tailnet address may come up after this service (boot order, tailscale restart).
        if auto:
            ip = config.tailnet_ip()
            if ip:
                pending.add(ip)
        for a in list(pending - bound):
            try:
                _listen(a, port)
                bound.add(a)
            except OSError as e:
                print(f"{now_iso()} cannot listen on {a}:{port} yet: {e}", flush=True)
        if time.time() - last_sweep > 600:
            last_sweep = time.time()
            try:
                STORE.commit_external()
                STORE.refresh(force=True)
            except Exception as e:
                print(f"{now_iso()} sweep: {e}", flush=True)
        time.sleep(15)


# ---------- CLI for the agents ----------

def _find_token():
    t = os.environ.get("ORK_KB_TOKEN", "").strip()
    if t:
        return t
    d = Path.cwd().resolve()
    for p in [d, *d.parents]:
        f = p / TOKEN_REL
        if f.is_file():
            return f.read_text(encoding="utf-8").strip()
    sys.exit("kb: no token (set ORK_KB_TOKEN or run inside a project folder with .ork/kb-token)")


def _cli_base():
    return os.environ.get("ORK_KB_URL", "").rstrip("/") or f"http://127.0.0.1:{KB_PORT}"


def _req(method, path, body=None, ctype=None, headers=None):
    import urllib.error
    import urllib.request
    h = {"Authorization": "Bearer " + _find_token(), **(headers or {})}
    data = None
    if body is not None:
        data = body.encode() if isinstance(body, str) else body
        h["Content-Type"] = ctype or "text/markdown; charset=utf-8"
    req = urllib.request.Request(_cli_base() + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        sys.exit(f"kb: the knowledgebase does not answer at {_cli_base()} ({e.reason}); "
                 "it may be disabled in Ork → Settings → Services")


def _out(status, text, as_json=True):
    if status >= 400:
        try:
            msg = json.loads(text).get("error", text)
        except ValueError:
            msg = text
        sys.exit(f"kb: HTTP {status}: {msg}")
    print(text if not as_json else json.dumps(json.loads(text), indent=2, ensure_ascii=False))


def _read_input(arg):
    if arg and arg != "-":
        return Path(arg).read_text(encoding="utf-8")
    return sys.stdin.read()


def cli(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="kb.py", description="Ork Knowledgebase client")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("help")
    sub.add_parser("whoami")
    sub.add_parser("serve")
    sub.add_parser("install-unit")
    p = sub.add_parser("ls"); p.add_argument("prefix", nargs="?", default="")
    p = sub.add_parser("search"); p.add_argument("query", nargs="+"); p.add_argument("--in", dest="prefix", default="")
    p = sub.add_parser("read"); p.add_argument("path"); p.add_argument("--rev", default="")
    p = sub.add_parser("write"); p.add_argument("path"); p.add_argument("file", nargs="?")
    p.add_argument("--if-match", default=None)
    p = sub.add_parser("append"); p.add_argument("path"); p.add_argument("file", nargs="?")
    p = sub.add_parser("edit"); p.add_argument("path"); p.add_argument("--old", required=True); p.add_argument("--new", required=True)
    p = sub.add_parser("rm"); p.add_argument("path")
    p = sub.add_parser("mv"); p.add_argument("src"); p.add_argument("dst")
    p = sub.add_parser("links"); p.add_argument("path")
    p = sub.add_parser("history"); p.add_argument("path")
    p = sub.add_parser("token"); p.add_argument("slug"); p.add_argument("--rotate", action="store_true")
    a = ap.parse_args(argv)
    enc = lambda p: quote(p.strip("/"), safe="/")
    if a.cmd == "serve":
        return serve()
    if a.cmd == "install-unit":
        print(ensure_unit())
        return
    if a.cmd == "token":      # admin: (re)create a project's token file; prints its path only
        print(ensure_token(a.slug, rotate=a.rotate) or "no such project folder")
        return
    if a.cmd == "help":
        s, t = _req("GET", "/api/help")
        return _out(s, t, as_json=False)
    if a.cmd == "whoami":
        return _out(*_req("GET", "/api/whoami"))
    if a.cmd == "ls":
        s, t = _req("GET", "/api/tree" + (f"?prefix={quote(a.prefix)}" if a.prefix else ""))
        if s >= 400:
            return _out(s, t)
        for d in json.loads(t)["docs"]:
            print(f"{d['path']}\t{d['title']}\t{(d['updated'] or '')[:10]} {d['author'] or ''}")
        return
    if a.cmd == "search":
        q = quote(" ".join(a.query))
        s, t = _req("GET", f"/api/search?q={q}" + (f"&prefix={quote(a.prefix)}" if a.prefix else ""))
        if s >= 400:
            return _out(s, t)
        res = json.loads(t)["results"]
        if not res:
            print("(no results)")
        for r in res:
            print(f"{r['path']}  —  {r['title']}\n    {r['snippet']}")
        return
    if a.cmd == "read":
        s, t = _req("GET", f"/api/doc/{enc(a.path)}" + (f"?rev={quote(a.rev)}" if a.rev else ""))
        return _out(s, t, as_json=False)
    if a.cmd == "write":
        h = {"If-Match": a.if_match} if a.if_match else {}
        return _out(*_req("PUT", f"/api/doc/{enc(a.path)}", _read_input(a.file), headers=h))
    if a.cmd == "append":
        return _out(*_req("PATCH", f"/api/doc/{enc(a.path)}", json.dumps({"append": _read_input(a.file)}),
                          "application/json"))
    if a.cmd == "edit":
        return _out(*_req("PATCH", f"/api/doc/{enc(a.path)}", json.dumps({"old": a.old, "new": a.new}),
                          "application/json"))
    if a.cmd == "rm":
        return _out(*_req("DELETE", f"/api/doc/{enc(a.path)}"))
    if a.cmd == "mv":
        return _out(*_req("POST", "/api/move", json.dumps({"from": a.src, "to": a.dst}), "application/json"))
    if a.cmd == "links":
        return _out(*_req("GET", f"/api/links/{enc(a.path)}"))
    if a.cmd == "history":
        return _out(*_req("GET", f"/api/history/{enc(a.path)}"))


if __name__ == "__main__":
    cli(sys.argv[1:])
