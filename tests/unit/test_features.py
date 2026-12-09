"""What an installation offers (config.features) and the text that follows from it: the
<!-- if NAME --> blocks of the default knowledgebase pages and prompts, update checks."""
import re

import pytest

import config
import kb
import updates

# three kinds of installation: install.sh (user mode), --run-as-root, a container (no root, no systemd)
PROFILES = {
    "user-mode": {"root-chats": True, "apps": True, "chat-limits": True, "root": False,
                  "user-mode": True, "single-user": False},
    "run-as-root": {"root-chats": False, "apps": True, "chat-limits": True, "root": True,
                    "user-mode": False, "single-user": True},
    "container": {"root-chats": False, "apps": False, "chat-limits": False, "root": False,
                  "user-mode": False, "single-user": True},
}


def test_blocks_on_their_own_lines_take_their_marker_lines_with_them():
    t = "a\n<!-- if apps -->\nAPPS\n<!-- endif -->\n<!-- if !apps -->\nNO APPS\n<!-- endif -->\nb\n"
    assert config.keep_features(t, {"apps": True}) == "a\nAPPS\nb\n"
    assert config.keep_features(t, {"apps": False}) == "a\nNO APPS\nb\n"


def test_inline_blocks_keep_the_line_break():
    t = "keys, <!-- if apps -->services, <!-- endif -->files<!-- if root -->, root<!-- endif -->\nnext"
    assert config.keep_features(t, {"apps": False, "root": False}) == "keys, files\nnext"
    assert config.keep_features(t, {"apps": True, "root": True}) == "keys, services, files, root\nnext"


def test_several_conditions_must_all_hold_and_unknown_names_hide_nothing():
    t = "<!-- if single-user !root -->X<!-- endif -->|<!-- if typo -->Y<!-- endif -->|<!-- if !typo -->Z<!-- endif -->"
    assert config.keep_features(t, {"single-user": True, "root": False}) == "X|Y|Z"
    assert config.keep_features(t, {"single-user": True, "root": True}) == "|Y|Z"


def test_features_name_every_condition_documented():
    assert set(config.features()) == set(PROFILES["container"])


def _seed(tmp_path, monkeypatch, profile):
    monkeypatch.setattr(config, "features", lambda: PROFILES[profile])
    monkeypatch.setattr(kb, "SEED_DIR", kb.config.CODE_DIR / "kb_seed")
    st = kb.Store(tmp_path / "kb")
    st.init()
    return {p.relative_to(st.root / "ork").as_posix(): p.read_text() for p in (st.root / "ork").rglob("*.md")}


@pytest.mark.parametrize("profile", sorted(PROFILES))
def test_no_markers_left_in_seeded_pages_nor_shared_context(tmp_path, monkeypatch, profile):
    pages = _seed(tmp_path, monkeypatch, profile)
    pages["(shared context)"] = config.render((config.CODE_DIR / "shared_context.md").read_text())
    for name, text in pages.items():
        assert "<!--" not in text, name
        assert not re.search(r"\n\n\n", text), name          # no hole where a block was dropped


def test_container_pages_do_not_offer_root_apps_or_memory_limits(tmp_path, monkeypatch):
    pages = _seed(tmp_path, monkeypatch, "container")
    for name in ("introduction.md", "how-to.md", "web-ui.md", "index.md"):
        assert not re.search(r"run as root|root mode|turning root on", pages[name], re.I), name
    assert "appctl.py install" not in pages["how-to.md"]
    assert "Not available on this installation" in pages["apps.md"]
    assert "systemd scope with a memory limit" not in pages["projects.md"]
    shared = config.render((config.CODE_DIR / "shared_context.md").read_text())
    assert "appctl" in shared and "appctl.py install" not in shared   # says it does not work
    assert "Chats are killed above" not in shared


def test_user_mode_pages_keep_root_chats_and_apps(tmp_path, monkeypatch):
    pages = _seed(tmp_path, monkeypatch, "user-mode")
    assert "## Run a project as root" in pages["how-to.md"]
    assert "**Run as root**" in pages["web-ui.md"]
    assert "appctl.py install" in pages["how-to.md"]
    assert "Not available on this installation" not in pages["apps.md"]


def test_not_a_clone_without_remote_checks_nothing_and_never_self_updates(monkeypatch):
    monkeypatch.setattr(updates, "is_clone", lambda: False)
    monkeypatch.delenv("ORK_UPDATE_REMOTE", raising=False)
    assert updates.check_every() == 0
    assert "ORK_UPDATE_REMOTE" in updates.checks_off()
    assert updates.configured() == updates.NOT_A_CLONE
    with pytest.raises(RuntimeError):
        updates.remote_releases()


def test_not_a_clone_with_remote_tells_to_pull_the_image(monkeypatch):
    monkeypatch.setattr(updates, "is_clone", lambda: False)
    monkeypatch.setenv("ORK_UPDATE_REMOTE", "https://example.invalid/ork.git")
    assert updates.remote() == "https://example.invalid/ork.git"
    assert updates.check_every() > 0 and updates.checks_off() == ""
    msg = updates.message({"available": True, "latest": "9.0.0", "current": "0.1.0"})
    assert "pull the new image" in msg and "update.sh" not in msg
