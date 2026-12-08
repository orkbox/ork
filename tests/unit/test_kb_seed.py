"""Default knowledgebase pages (kb_seed/): created when missing, updated while nobody edited them."""
import shutil

import kb


def _store(tmp_path, monkeypatch, seed_dir):
    monkeypatch.setattr(kb, "SEED_DIR", seed_dir)
    st = kb.Store(tmp_path / "kb")
    st.init()
    return st


def test_seed_creates_every_shipped_page(tmp_path, monkeypatch):
    st = _store(tmp_path, monkeypatch, kb.config.CODE_DIR / "kb_seed")
    for page in ("index", "introduction", "web-ui", "how-to", "ork-guide", "projects", "apps", "vault", "graph",
                 "pools", "remote-hosts", "backups"):
        text = (st.root / "ork" / f"{page}.md").read_text()
        assert text.startswith("# "), page
        assert "{ork_home}" not in text and "{ork_url}" not in text, page     # placeholders rendered


def test_guide_links_resolve_to_seeded_pages(tmp_path, monkeypatch):
    import re
    st = _store(tmp_path, monkeypatch, kb.config.CODE_DIR / "kb_seed")
    guide = (st.root / "ork" / "ork-guide.md").read_text()
    pages = "".join((st.root / "ork" / f).read_text() for f in ("ork-guide.md", "index.md", "introduction.md"))
    text = re.sub(r"`[^`]*`", "", guide + pages)               # examples in code spans are not links
    for target in re.findall(r"\[\[(ork/[a-z-]+(?:/[a-z-]+)?)(?:\|[^\]]*)?\]\]", text):
        if target.startswith("ork/resources/"):           # generated from the vault, not seeded
            continue
        assert (st.root / f"{target}.md").exists(), target


def test_unedited_page_is_updated_edited_page_is_kept(tmp_path, monkeypatch):
    seeds = tmp_path / "seeds"
    (seeds / "ork").mkdir(parents=True)
    (seeds / "ork" / "a.md").write_text("# A\n\nversion 1\n")
    (seeds / "ork" / "b.md").write_text("# B\n\nversion 1\n")
    st = _store(tmp_path, monkeypatch, seeds)
    (st.root / "ork" / "b.md").write_text("# B\n\nedited by the user\n")      # the user changed b
    (seeds / "ork" / "a.md").write_text("# A\n\nversion 2\n")
    (seeds / "ork" / "b.md").write_text("# B\n\nversion 2\n")
    st.seed()
    assert "version 2" in (st.root / "ork" / "a.md").read_text()
    assert "edited by the user" in (st.root / "ork" / "b.md").read_text()
    shutil.rmtree(st.root)


def test_page_seeded_before_the_state_file_is_updated(tmp_path, monkeypatch):
    seeds = tmp_path / "seeds"
    (seeds / "ork").mkdir(parents=True)
    (seeds / "ork" / "old.md").write_text("# Old\n\nversion 1\n")
    (seeds / "ork" / "mine.md").write_text("# Mine\n\nversion 1\n")
    st = _store(tmp_path, monkeypatch, seeds)
    (st.root / "ork" / "mine.md").write_text("# Mine\n\nthe user's text\n")
    st.commit(["ork/mine.md"], "edit", ("web:user", "u@x"))
    (st.root / ".seeds.json").unlink()                         # as on installs older than the state file
    (seeds / "ork" / "old.md").write_text("# Old\n\nversion 2\n")
    (seeds / "ork" / "mine.md").write_text("# Mine\n\nversion 2\n")
    st.seed()
    assert "version 2" in (st.root / "ork" / "old.md").read_text()      # only Ork ever wrote it
    assert "the user's text" in (st.root / "ork" / "mine.md").read_text()


def test_retired_default_page_is_removed_unless_edited(tmp_path, monkeypatch):
    seeds = tmp_path / "seeds"
    (seeds / "ork").mkdir(parents=True)
    (seeds / "ork" / "gone.md").write_text("# Gone\n")
    (seeds / "ork" / "kept.md").write_text("# Kept\n")
    st = _store(tmp_path, monkeypatch, seeds)
    (st.root / "ork" / "kept.md").write_text("# Kept\n\nmy notes\n")         # the user edited it
    (seeds / "ork" / "gone.md").unlink()
    (seeds / "ork" / "kept.md").unlink()
    st.seed()
    assert not (st.root / "ork" / "gone.md").exists()
    assert "my notes" in (st.root / "ork" / "kept.md").read_text()
