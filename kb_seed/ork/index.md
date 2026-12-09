# Shared Documentation

The **Ork Knowledgebase**: Markdown pages every project's agent can search and read, and that
the user edits at `{ork_url}/kb/`.

- **Shared Documentation** (`ork/…`, this section): what is common to all projects.
- **Projects** (`projects/<slug>/…`): one section per project; a project's agent writes only
  there, `projects/<slug>/index` is its home page.

## Pages

- [[ork/introduction|Introduction to Ork]]: what Ork is, the words (project, harness, workspace,
  graph, pool, vault…) and how they fit.
- [[ork/web-ui|The web interface]]: a map of the screens.
- [[ork/how-to|Things Ork can do for you]]: keys, <!-- if apps -->services, <!-- endif -->files, <!-- if root-chats -->root mode, <!-- endif -->a support project.
- [[ork/ork-guide|Guide to Ork]]: how Ork works, one page per topic (projects, apps, vault,
  workspace graph, pools, remote hosts, backups).
- [[ork/resources/index|Resources]]: the vault entries; machines and services with usage notes
  (generated from Vault).

## Rules and reference

The **rules** every chat follows (where each kind of knowledge goes, what an agent may touch) are
the shared context in Ork → Settings → Prompts, loaded on every turn; Ork adds to each project the
vault entries it may use and the list of its pages here. This knowledgebase holds **reference**
read on demand and does not repeat the rules.

## Conventions

- One topic per page, a `# Title` on the first line, short sections.
- Link pages with `[[ork/page]]`, `[[projects/<slug>/page|label]]` or Markdown links; a path
  without `ork/` or `projects/` is relative to the current page's folder.
- Search before writing: update a page rather than creating a near-duplicate.
- Decisions: `projects/<slug>/decisions`, newest first, dated, with the reason.
- History of a project's status: `projects/<slug>/status-history` (moved there by `/wrap`).
- **No secrets.** A page may name a vault entry, never its value. Writes that look like
  secrets are refused.
