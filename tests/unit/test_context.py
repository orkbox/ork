"""The context every chat reads: shared rules (same for all), per-project rules (vault entries the
project may use, its knowledgebase pages), budgets shown in Settings → Prompts."""
import re

import pytest

import context
import harnesses
import prompts
import vault


def _project(slug, harness="claude", seat=0):
    with vault._db() as c:
        c.execute("INSERT OR REPLACE INTO projects(id, name, created_at, harness, pool_seat) VALUES(?,?,?,?,?)",
                  (slug, slug.title(), "2026-01-01T00:00:00+00:00", harness, seat))
    vault.seats_changed()


def _secret(name, projects, label="", empty=False, notes=""):
    with vault._db() as c:
        c.execute("DELETE FROM secrets WHERE name=?", (name,))
        c.execute("INSERT INTO secrets(id,name,label,provider,projects,notes,value_enc,created_at,updated_at) "
                  "VALUES(?,?,?,?,?,?,?,?,?)",
                  (name.lower(), name, label, "", projects, notes,
                   vault._cipher().encrypt(b"" if empty else b"v").decode(), "t", "t"))


@pytest.fixture
def no_kb(monkeypatch):
    monkeypatch.setattr(context, "kb_pages", lambda cache=None: {})


def test_shared_context_has_no_vault_table_and_no_disk_figure(ork_db):
    _secret("SOME_KEY", "*", "a key")
    for h in harnesses.REGISTRY.values():
        if h.status != "ready":
            continue
        text = context.shared_text(h)
        assert "SOME_KEY" not in text, h.id          # the vault list is per project now
        assert "{table}" not in text and "{project_rules_where}" not in text
        assert not re.search(r"\d\s*[KMGT]i?B?\s+free disk", text, re.I)   # a changing figure: df -h
        inline_wrap = len(context.wrap_text(h).encode()) if h.wrap_command is None else 0
        assert len(text.encode()) <= prompts.SHARED_BUDGET + inline_wrap, (h.id, len(text))


def test_shared_context_points_each_harness_to_its_rules(ork_db):
    assert "`.claude/rules/ork-project.md`" in context.shared_text(harnesses.get("claude"))
    codex = harnesses.get("codex")
    assert f"Ork's block at the top of `{codex.project_file}`" in context.shared_text(codex)


def test_legacy_table_placeholder_still_renders(ork_db, monkeypatch):
    _secret("LEGACY_KEY", "*", "old style")
    monkeypatch.setattr(prompts, "get_text", lambda pid: "Keys:\n{table}\n" if pid == "shared" else "")
    assert "LEGACY_KEY" in context.shared_text(harnesses.get("claude"))


def test_project_rules_list_only_assigned_entries(ork_db, no_kb):
    _project("alpha")
    _secret("ALPHA_KEY", "alpha", "for alpha")
    _secret("BETA_KEY", "beta", "for beta")
    _secret("ALL_KEY", "*", "for everyone")
    _secret("GPU_BOX", "alpha", "a machine", empty=True, notes="ssh gpu")
    text = context.project_rules("alpha", harnesses.get("claude"))
    assert "`ALPHA_KEY` — for alpha" in text and "`ALL_KEY`" in text
    assert "BETA_KEY" not in text                    # another project's entry: not even its name
    assert "`ork/resources/GPU_BOX`" in text          # usage notes live in the knowledgebase


def test_pool_seat_gets_no_vault_entries(ork_db, no_kb):
    _project("seat-x", seat=1)
    _secret("ALL_KEY", "*", "for everyone")
    assert "_None assigned._" in context.project_rules("seat-x", harnesses.get("claude"))


def test_remote_project_rules_have_no_vault_section(ork_db, no_kb):
    _project("far")
    _secret("FAR_KEY", "far")
    text = context.project_rules("far", harnesses.get("claude"), remote=True)
    assert "Vault" not in text and "FAR_KEY" not in text


def test_project_rules_list_kb_pages_index_first(ork_db, monkeypatch):
    _project("gamma")
    pages = {"gamma": [("projects/gamma/deploy.md", "Deploy"), ("projects/gamma/index.md", "Gamma"),
                       ("projects/gamma/api.md", "API")]}
    monkeypatch.setattr(context, "kb_pages", lambda cache=None: pages)
    text = context.project_rules("gamma", harnesses.get("claude"))
    lines = [l for l in text.splitlines() if l.startswith("- `projects/gamma/")]
    assert lines[0].startswith("- `projects/gamma/index`")
    assert "- `projects/gamma/deploy` — Deploy" in text


def test_project_rules_cap_long_page_lists(ork_db, monkeypatch):
    _project("delta")
    pages = {"delta": [(f"projects/delta/p{i:03}.md", f"P{i}") for i in range(context.KB_PAGES_MAX + 5)]}
    monkeypatch.setattr(context, "kb_pages", lambda cache=None: pages)
    text = context.project_rules("delta", harnesses.get("claude"))
    assert "… 5 more" in text


def test_sync_writes_rules_file_for_claude_and_block_for_others(ork_db, no_kb, tmp_path):
    import config
    for slug, hid in (("claude-p", "claude"), ("codex-p", "codex")):
        _project(slug, harness=hid)
        config.project_dir(slug).mkdir(parents=True, exist_ok=True)
    _secret("SHARED_KEY", "*", "everyone")
    context.sync_project("claude-p")
    context.sync_project("codex-p")
    rules = (config.project_dir("claude-p") / ".claude/rules/ork-project.md").read_text()
    assert "SHARED_KEY" in rules
    block = (config.project_dir("codex-p") / "AGENTS.md").read_text()
    assert context.BEGIN in block and "SHARED_KEY" in block


def test_context_sizes_flags_a_large_project_file(ork_db, no_kb):
    import config
    _project("big")
    pdir = config.project_dir("big")
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "CLAUDE.md").write_text("x" * (prompts.PROJECT_FILE_BUDGET + 100))
    d = prompts.context_sizes(top=100)
    row = next(p for p in d["projects"] if p["slug"] == "big")
    assert row["over"] and row["own"] > prompts.PROJECT_FILE_BUDGET
    assert row["total"] >= row["own"] + row["shared"]


def test_managed_rule_files_are_excluded_from_project_git(ork_db, no_kb):
    import subprocess
    import config
    _project("gitp")
    pdir = config.project_dir("gitp")
    pdir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(pdir)], check=True)
    context.sync_project("gitp")                      # writes the rules file and the exclude at once
    context.exclude_managed(pdir)                     # idempotent
    exc = (pdir / ".git" / "info" / "exclude").read_text().splitlines()
    for m in context.MANAGED_EXCLUDES:
        assert exc.count("/" + m) == 1
    status = subprocess.run(["git", "-C", str(pdir), "status", "--porcelain", "--untracked-files=all"],
                            capture_output=True, text=True).stdout
    assert ".claude/rules/ork-project.md" not in status


def test_without_knowledgebase_resource_notes_are_inline(ork_db, monkeypatch):
    monkeypatch.setattr(context, "kb_pages", lambda cache=None: None)
    _project("offline")
    _secret("LAB_BOX", "offline", "a machine", empty=True, notes="ssh lab@10.0.0.9\nGPU: 1")
    text = context.project_rules("offline", harnesses.get("claude"))
    assert "ssh lab@10.0.0.9" in text and "ork/resources" not in text
    assert "Knowledgebase pages" not in text


def test_kb_pages_uses_a_listing_the_knowledgebase_accepts(monkeypatch):
    import urllib.parse
    import kb

    def fake_api(method, path, body=None, user="ork"):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)
        if q.get("prefix"):
            kb.norm_path(q["prefix"][0], folder=True)     # raises like the service does
        return 200, {"docs": [{"path": "projects/a/index.md", "title": "A"},
                              {"path": "projects/a/x.md", "title": "X"},
                              {"path": "ork/ork-guide.md", "title": "Guide"}]}
    monkeypatch.setattr(kb, "status", lambda: {"active": True})
    monkeypatch.setattr(kb, "_api", fake_api)
    assert context.kb_pages() == {"a": [("projects/a/index.md", "A"), ("projects/a/x.md", "X")]}


def test_every_harness_is_told_who_it_is_and_that_kb_pages_are_not_files(ork_db):
    for hid, h in harnesses.REGISTRY.items():
        text = context.shared_text(h)
        assert "coding agent of **one Ork project**" in text, hid
        assert "not files in your folder" in text and "never create `projects/`" in text, hid
        assert "kb.py`:" in text and "write PATH FILE" in text, hid
        assert "index.md" not in text, hid                          # page names, not file names


def test_project_rules_name_the_project_and_how_to_write_pages(ork_db, no_kb, monkeypatch):
    monkeypatch.setattr(context, "kb_pages", lambda cache=None: {})
    _project("named")
    text = context.project_rules("named", harnesses.get("opencode"))
    assert "Ork project **`named`**" in text
    assert "kb.py write PATH FILE" in text and "not files in this folder" in text
    assert "projects/named/index.md" not in text
    remote = context.project_rules("named", harnesses.get("opencode"), remote=True)
    assert "/api/help" in remote and "kb.py write" not in remote
