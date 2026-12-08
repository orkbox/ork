import pytest

import vault


def _project(server, slug, seat=0, override=0):
    with vault._db() as c:
        c.execute("INSERT OR REPLACE INTO projects(id, name, created_at, pool_seat, vault_override) VALUES(?,?,?,?,?)",
                  (slug, slug, "2026-01-01T00:00:00+00:00", seat, override))
    vault.seats_changed()


def test_parse_projects():
    assert vault.parse_projects("a, b c;d") == {"a", "b", "c", "d"}
    assert vault.parse_projects("*") == {vault.ALL_PROJECTS}
    assert vault.parse_projects("—") == set()
    assert vault.parse_projects("ok, ../bad, UPPER") == {"ok", "upper"}     # not a slug: dropped
    assert vault.parse_projects("a, tutti") == {vault.ALL_PROJECTS}         # old free text for "every project"


def test_format_projects():
    assert vault.format_projects({"b", "a"}) == "a,b"
    assert vault.format_projects({"a", vault.ALL_PROJECTS}) == vault.ALL_PROJECTS


def test_assigned_plain_project(ork_db):
    _project(ork_db, "plain")
    assert vault.assigned("plain,other", "plain")
    assert vault.assigned("*", "plain")
    assert not vault.assigned("other", "plain")


def test_pool_seat_gets_nothing_without_override(ork_db):
    _project(ork_db, "seat-a", seat=1)
    assert not vault.assigned("*", "seat-a")
    assert not vault.assigned("seat-a", "seat-a")


def test_pool_seat_with_override_named_only(ork_db):
    _project(ork_db, "seat-b", seat=1, override=1)
    assert vault.assigned("seat-b", "seat-b")
    assert not vault.assigned("*", "seat-b")      # never the entries shared with every project


def test_project_entries_belong_to_their_creator(ork_db):
    _project(ork_db, "maker")
    _project(ork_db, "intruder")
    assert vault.project_set("maker", "UNIT_KEY", "v1") == "created"
    assert vault.project_set("maker", "UNIT_KEY", "v2") == "updated"
    with pytest.raises(PermissionError):
        vault.project_set("intruder", "UNIT_KEY", "evil")
    with pytest.raises(PermissionError):
        vault.project_delete("intruder", "UNIT_KEY")
    assert vault.project_reveal("maker", ["UNIT_KEY"]) == {"UNIT_KEY": "v2"}
    with pytest.raises((PermissionError, KeyError)):
        vault.project_reveal("intruder", ["UNIT_KEY"])
    vault.project_delete("maker", "UNIT_KEY")


def test_seat_cannot_create_entries(ork_db):
    _project(ork_db, "seat-c", seat=1, override=1)
    with pytest.raises(PermissionError):
        vault.project_set("seat-c", "SEAT_KEY", "x")


def test_invalid_names(ork_db):
    _project(ork_db, "maker2")
    for bad in ("", "has space", "semi;colon"):
        with pytest.raises(ValueError):
            vault.project_set("maker2", bad, "x")
