"""Unit tests: fast, no network, no tmux, no root. Every Ork module reads its paths from the
environment at import time, so the environment is set here, before any import: a throwaway
ORK_HOME and vault key per test session, never the real installation."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

_HOME = Path(tempfile.mkdtemp(prefix="ork-unit-"))
os.environ.update({
    "ORK_HOME": str(_HOME),
    "ORK_VAULT_KEY": str(_HOME / "vault.key"),
    "ORK_INSTANCE": "orkunit",
    "ORK_NO_SCHEDULER": "1",
    "ORK_NO_POOLS": "1",
    "ORK_NO_TEAMS": "1",
})
(_HOME / "uploads").mkdir()
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


@pytest.fixture(scope="session")
def ork_db():
    """The database of the throwaway ORK_HOME, with the tables of server, vault, 2FA and pools."""
    import server
    import vault
    import twofa
    import pools
    server.db_init()
    vault.init(context=False)
    twofa.init()
    pools.init_db()
    return server
