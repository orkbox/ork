# Knowledgebase

A Markdown wiki shared by all projects. Agents search and read it on demand and write their own
project's section; you read and edit every page from the web UI. It holds the knowledge that is
useful but not needed on every turn: decisions, how-tos, runbooks, architecture notes, gotchas,
the machines and services of your setup.

## Layout

```
ork/                       Shared Documentation (common to all projects)
  index.md                 home page and conventions
  ork-guide.md             guide to Ork for the agents: index of the topic pages
  introduction.md, web-ui.md, how-to.md, projects.md, apps.md, vault.md, graph.md, pools.md, remote-hosts.md, backups.md
                           one page per topic (seeded from kb_seed/, updated while unedited)
  resources/<NAME>.md      generated from the vault entries without credentials
projects/<slug>/           one section per project
  index.md                 the section's home page
  decisions.md, …          pages written by the project's agent
```

Pages are plain `.md` files in `<data folder>/knowledgebase/`, versioned in their own git
repository: every change is a commit with its author (the project's slug, or `web:<user>`).
Default pages ship in `kb_seed/`; Ork updates them only while nobody has edited them.

Links: `[[ork/page]]`, `[[page]]` (same folder), `[[projects/<slug>/page|label]]`, or normal
Markdown links. A path starting with `ork/` or `projects/` is absolute, any other is relative to
the current page's folder. The UI shows links, backlinks and broken links of every page.

## Access

| Who | How | Reads | Writes |
|---|---|---|---|
| A project's agent | `Authorization: Bearer <token>` | everything | `projects/<its slug>/` (and `ork/` if allowed) |
| You, in the browser | the Ork login, at `<ork_url>/kb/` | everything | everything |
| Anyone else | — | nothing | nothing |

- Every project gets a token in `<project>/.ork/kb-token` (mode 600, kept out of git); Ork
  stores only its hash. Tokens are created with the project and revoked when it is deleted
  (its pages stay). The web UI's **Access** page issues new tokens and lets a project edit the
  Shared Documentation.
- The service listens on `127.0.0.1` and on the host's Tailscale address, and refuses any other
  client. The web UI is served by Ork at `/kb/`, behind its login.
- Writes that look like secrets are refused (HTTP 422): known key formats, private keys,
  credentials in URLs (placeholders such as `<password>` are fine) and any value stored in the
  vault. Pages may name a vault entry, never its value.

Token checks protect against mistakes through the API; they are not a sandbox (see
[SECURITY.md](../SECURITY.md)).

## Command line (on the Ork host)

Run from a project folder (the token is found in `.ork/kb-token`) or set `ORK_KB_TOKEN`:

```sh
python3 /opt/ork/kb.py search "deploy nginx"
python3 /opt/ork/kb.py read projects/my-app/deploy
python3 /opt/ork/kb.py write projects/my-app/deploy notes.md     # or from stdin
python3 /opt/ork/kb.py append projects/my-app/decisions decision.md
python3 /opt/ork/kb.py edit projects/my-app/deploy --old "port 19100" --new "port 19200"
python3 /opt/ork/kb.py ls projects/my-app
python3 /opt/ork/kb.py links projects/my-app/deploy
python3 /opt/ork/kb.py history projects/my-app/deploy
python3 /opt/ork/kb.py whoami | help
```

## HTTP API

Base URL: the `kb_url` variable (by default `http://<tailscale-ip>:19700`). `GET /api/help`
returns a compact guide.

| Request | Result |
|---|---|
| `GET /api/whoami` | who the token belongs to, writable paths |
| `GET /api/tree?prefix=projects/x` | documents: path, title, updated, author |
| `GET /api/search?q=words&prefix=ork` | ranked results with snippets |
| `GET /api/doc/<path>` | raw Markdown, `ETag` = version |
| `GET /api/doc/<path>?meta=1` | JSON: content, etag, links, backlinks, broken links |
| `GET /api/doc/<path>?rev=<sha>` | an old version |
| `PUT /api/doc/<path>` | create or replace (body: Markdown); `If-Match: <etag>` → 409 if it changed, `If-Match: new` → create only |
| `PATCH /api/doc/<path>` | JSON `{"old": "...", "new": "..."}` (exactly one match) or `{"append": "..."}` |
| `DELETE /api/doc/<path>` | delete (it stays in the history) |
| `POST /api/move` | JSON `{"from": "...", "to": "..."}`; returns pages still linking to the old path |
| `GET /api/links/<path>` | links, broken links, backlinks |
| `GET /api/history/<path>` · `GET /api/recent` | change history |

Paths use letters, digits, `.`, `_` and `-` (no spaces); `.md` is added when missing.

```sh
curl -s -H "Authorization: Bearer $(cat .ork/kb-token)" \
     "http://100.64.0.1:19700/api/search?q=backup"
```

## Web UI

`<ork_url>/kb/` (also the **Knowledgebase** link in Ork's header): page tree, search, page view
with links and backlinks, an editor with live preview, history with restore, recent changes and
the Access page. New pages: the **+** next to a section, a red link to a missing page, or
`<ork_url>/kb/#/edit/<path>`.

## Service

The knowledgebase runs as its own systemd unit, `<instance>-kb`, installed and started by Ork
at its first start. Stop it from **Settings → Services** to disable it (it stays off across
restarts); agents are told to carry on without it when it does not answer, and the vault's
resource notes then go back inline into each project's generated rules.
