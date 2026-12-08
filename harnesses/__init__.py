"""Harness registry: the chat tools Ork can run in a project's chat tab.

A project stores its harness id in projects.harness (default "claude") and its options
(model, endpoint, vault entry…) as JSON in projects.harness_config.
"""
import json
import sqlite3

import config
from .base import Harness  # noqa: F401 (re-exported: teams.py uses harnesses.Harness)
from .claude import Claude
from .pi import Pi
from .codex import Codex
from .opencode import Opencode
from .grok import Grok
from .hermes import Hermes
from .planned import PLANNED

DEFAULT = "claude"
ADAPTERS = {h.id: h for h in [Claude(), Pi(), Codex(), Opencode(), Grok(), Hermes(), *PLANNED]}

# Methods that read the harness's home (logins, settings, transcripts) or run its binaries.
# In user mode Ork never does that itself: the harness user controls those files, so a
# planted script or symlink would run or write as Ork. They run as the harness user instead
# (`harness.py rpc`), and only their JSON result comes back.
HARNESS_SIDE = {"detect", "auth", "launch", "models", "check_config", "configure_endpoint",
                "on_create", "session_size", "list_transcripts", "read_transcript", "info",
                "carry_out", "carry_in"}
CACHED = {"detect": 60, "auth": 30, "models": 60, "info": 30}     # seconds


class RemoteError(RuntimeError):
    pass


def _jsonable(v):
    import pathlib
    return str(v) if isinstance(v, pathlib.PurePath) else v


def rpc(hid, method, *args, **kwargs):
    req = json.dumps({"id": hid, "method": method, "args": [_jsonable(a) for a in args],
                      "kwargs": {k: _jsonable(v) for k, v in kwargs.items()}})
    r = config.run_harness(["/usr/bin/python3", str(config.CODE_DIR / "harness.py"), "rpc"],
                           input=req, timeout=180)
    lines = (r.stdout or "").strip().splitlines()
    try:
        out = json.loads(lines[-1]) if lines else {}
    except ValueError:
        out = {}
    if "result" in out:
        return out["result"]
    err = {"ValueError": ValueError, "NotImplementedError": NotImplementedError,
           "KeyError": KeyError, "FileNotFoundError": FileNotFoundError}.get(out.get("error"), RemoteError)
    raise err(out.get("message") or (r.stderr or "").strip()[-300:] or f"{method}: no answer")


class AsHarness:
    """An adapter seen from Ork in user mode: HARNESS_SIDE methods run as the harness user."""

    def __init__(self, h):
        self._h = h
        self._cache = {}

    def __getattr__(self, name):
        attr = getattr(self._h, name)
        if name not in HARNESS_SIDE or not callable(attr):
            return attr

        def call(*args, **kwargs):
            import time
            key = (name, json.dumps([[_jsonable(a) for a in args], kwargs], sort_keys=True, default=str))
            ttl = CACHED.get(name)
            hit = self._cache.get(key)
            if ttl and hit and time.time() - hit[0] < ttl:
                return hit[1]
            res = rpc(self._h.id, name, *args, **kwargs)
            if name == "info" and (kwargs.get("probe") or (args and args[0])):
                import provision      # the database is on Ork's side
                n = len(provision.projects_using(self._h.id))
                res["projects"] = n
                if n and "uninstall" in res.get("actions", []):
                    res["actions"] = [a for a in res["actions"] if a != "uninstall"]
            if ttl:
                self._cache[key] = (time.time(), res)
            return res
        return call

    def forget(self):
        self._cache.clear()


REGISTRY = ({hid: AsHarness(h) for hid, h in ADAPTERS.items()}
            if config.USER_MODE and not config.IS_HARNESS else dict(ADAPTERS))


def get(hid):
    """The adapter for an id; unknown or empty ids fall back to the default."""
    return REGISTRY.get(hid or DEFAULT) or REGISTRY[DEFAULT]


def usable(hid):
    h = REGISTRY.get(hid)
    return bool(h and h.status == "ready")


def all_info(probe=False):
    return [h.info(probe=probe) for h in REGISTRY.values()]


def project_settings(slug):
    """(adapter, config dict) of a project, read straight from Ork's database."""
    hid, cfg = DEFAULT, {}
    try:
        with sqlite3.connect(config.DB_FILE) as c:
            row = c.execute("SELECT harness, harness_config FROM projects WHERE id=?",
                            (slug,)).fetchone()
        if row:
            hid = row[0] or DEFAULT
            cfg = json.loads(row[1] or "{}")
    except (sqlite3.Error, ValueError):
        pass  # database older than the harness columns: everything is Claude
    return get(hid), cfg if isinstance(cfg, dict) else {}
