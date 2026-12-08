"""A new installation starts with one empty "Main Workspace"; existing ones and users who delete it
do not get it (again)."""


def _reset(server, projects=False):
    with server.db() as c:
        c.execute("DELETE FROM settings WHERE key='first_workspace_done'")
        c.execute("DELETE FROM groups")
        c.execute("DELETE FROM projects")
        if projects:
            c.execute("INSERT INTO projects(id, name, created_at) VALUES('old', 'Old', 't')")


def _groups(server):
    with server.db() as c:
        return c.execute("SELECT name, icon FROM groups").fetchall()


def test_new_installation_gets_main_workspace_once(ork_db):
    server = ork_db
    _reset(server)
    server.ensure_first_workspace()
    assert [tuple(r) for r in _groups(server)] == [("Main Workspace", "rocket")]
    server.ensure_first_workspace()                       # a restart does not add another
    assert len(_groups(server)) == 1
    with server.db() as c:
        c.execute("DELETE FROM groups")                   # the user deletes it
    server.ensure_first_workspace()
    assert _groups(server) == []


def test_existing_installation_gets_none(ork_db):
    server = ork_db
    _reset(server, projects=True)
    server.ensure_first_workspace()
    assert _groups(server) == []
    _reset(server)


def test_welcome_is_shown_until_dismissed(ork_db):
    server = ork_db
    with server.db() as c:
        c.execute("DELETE FROM settings WHERE key='welcome_dismissed'")
    assert not server.get_setting("welcome_dismissed")
    server.set_setting("welcome_dismissed", server.now_iso())       # what POST /api/welcome/dismiss does
    assert server.get_setting("welcome_dismissed")
