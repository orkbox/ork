# Architecture

Ork is a small Python program (standard library plus `cryptography`) and two single-page web
UIs. It does not run the agent loop itself: it starts, places, configures and remembers the
coding agents (*harnesses*) that do.

```
                         ┌──────────────────── Ork host ─────────────────────────┐
 browser ── HTTPS ─▶ nginx ─▶ server.py (127.0.0.1:<port>)                        │
                         │     ├─ index.html        UI: projects, files, settings │
                         │     ├─ /terminal/<slug>  ─▶ ttyd ─▶ tmux ─▶ harness    │
                         │     ├─ /kb/              ─▶ kb.py (knowledgebase)      │
                         │     └─ scheduler         autosave, backups, idle chats │
                         │                                                        │
                         │  per chat: systemd scope with a memory limit           │
                         │  apps:     systemd units made by appctl.py             │
                         └────────────────────────────────────────────────────────┘
                                   │ SSH + Mutagen (optional)
                                   ▼
                           remote host: harness running in a synced folder
```

## Components

| File | Role |
|---|---|
| `server.py` | HTTP server: login, API, file manager, terminal proxy, scheduler |
| `index.html` | The web UI (no build step, no dependencies) |
| `config.py` | Paths, instance name, settings, prompt placeholders |
| `harnesses/` | One adapter per harness: install, launch, resume, history, context files |
| `harness.py`, `ork-chat.sh` | Start a project's chat with its harness, inside a memory-limited scope |
| `context.py`, `prompts.py` | Render the prompts and deliver them where each harness reads them |
| `kb.py`, `kb.html`, `kb_seed/` | Knowledgebase service, its web UI and default pages |
| `vault.py` | Encrypted key store and its CLI |
| `appctl.py`, `services.py` | Install project apps as systemd units; the Services page |
| `provision.py` | Install / update / remove harnesses on demand |
| `hosts.py` | Remote hosts: SSH keys, folder browsing, Mutagen sync |
| `backup.py` | rsync snapshots on an NFS share, retention, restore |
| `twofa.py` | TOTP two-factor login |
| `multipart.py` | Streaming reader for file uploads |

## Projects and chats

A project is a folder `uploads/<slug>/`, a row in the database and its own git repository. Ork
commits the repositories it created every 30 minutes; files over 20 MB, media files, virtual
environments and `node_modules` stay out of git.

Each project's chat is a tmux session on Ork's own tmux socket, served to the browser through
ttyd and proxied by `server.py`. `ork-chat.sh` starts the harness inside a transient systemd
scope with `MemoryHigh`/`MemoryMax`, so a process that grows too much is throttled or killed
without affecting Ork. The tmux server runs in its own scope too: restarting Ork does not end
the chats. Opening a project resumes its last conversation; "New chat" starts a fresh one.
Chats with no output and no viewer for 6 hours are closed.

**Project page** (`#/p/<slug>/chat|files|settings`): the chat, with a toolbar holding New chat,
the side panels (Pool, Project KB, Project Vault, conversation) and, last, **Files** and
**Settings**; the Files and Settings pages have a bar back to the chat. **Settings** is not offered
for the projects of a graph or pool workspace, nor for pool seats: the Graph Editor's inspector
has them (the page still answers its address). The Settings page is a component,
`window.OrkProjectSettings.mount(container, slug, {compact, onDeleted, onSaved, onChange})`, that the
inspector mounts too: name and description, harness, run as root (user mode; not for remote
projects or pool seats), archive, delete, instance details (folded when compact).
**Battlestation Mode** (`#/live/<slug>`, also `/files`, `/settings`) is the same page without the
header; it works inside an iframe (the Graph Editor's project pane), where it also hides the
project name and the link to the full vault.

**Home page**: favourites, the running chats (pool seats are left out, and out of Battlestation
Mode), then the workspaces. A workspace whose graph is on has a cyan outline and a graph
chevron on its coloured strip; a pool workspace (an owner pool, open or not, or a pool joined) has
a pink outline and a cloud chevron. The chevron opens the Graph Editor; in those workspaces a click
on a project or seat card opens the Graph Editor focused on it (`#/g/<gid>/graph/<slug>`), the
other workspaces open the project page. `GET /api/groups` gives the home what it needs per
workspace: `graph`, `pool` (owner: `exists`, `enabled`, `name`, `seats`) and `pool_join` (participant).

## Harnesses

An adapter (`harnesses/base.py`) declares how to detect, install and launch a harness, how to
resume the last conversation, where its history is, which instruction file it reads in the
project (`CLAUDE.md` or `AGENTS.md`) and where its global files are. See
[harnesses.md](harnesses.md).

## Context

Every chat receives four layers of context, rendered for its harness:

1. **Shared context**: the rules for every project (Settings → Prompts), the same for all.
   Harnesses with a global instruction file get it there (for Claude Code:
   `uploads/CLAUDE.md`, which it reads from the parent folder). Rules and triggers only: how
   things work is in the knowledgebase, command syntax in each tool's `help`.
2. **Project rules**, generated by Ork per project: the vault entries the project may use
   (names and labels, never values; other projects' entries are not listed) and the project's
   knowledgebase pages. Refreshed when the vault changes, when a chat starts and every 15
   minutes (Claude Code: `.claude/rules/ork-project.md`).
3. **Workspace context**: conventions shared by the projects of a workspace (edited from the
   home page) and the workspace graph section of the Graph Editor, copied into each member project
   (Claude Code: `.claude/rules/ork-group.md`).
4. **Project instruction file**: `CLAUDE.md` / `AGENTS.md` in the project, written by the agent:
   purpose, a short current status, project rules. `/wrap` keeps it under ~4 KB and moves old
   status items to `projects/<slug>/status-history`.

Harnesses without another way in receive the first three layers in a block managed by Ork at
the top of the project file. Settings → Prompts shows what each chat reads on every turn (shared
context per harness, the largest projects) against budgets: shared context 5 KB, project file
4 KB, total 12 KB. Ork's generated rule files are kept out of the projects' git
(`.git/info/exclude`).

Knowledge that is useful but not needed on every turn lives in the
[knowledgebase](knowledgebase.md), read on demand:

| What | Where | Loaded |
|---|---|---|
| Rules for every project | shared context | every turn |
| Vault entries the project may use, its knowledgebase pages | project rules (generated) | every turn |
| Purpose, current status, project rules, links | project instruction file | every turn |
| Decisions, how-tos, architecture, gotchas | knowledgebase `projects/<slug>/` | on demand |
| Ork reference, machines, resources | knowledgebase `ork/` | on demand |
| History | git | never |
| Secrets | vault | never |

## Users and privileges

Without `--run-as-root`, Ork runs as `<instance>` in that user's systemd manager (Ork, the
knowledgebase, updates); the chats, the harness installs and the project apps run as
`<instance>-harness` in its own manager. The chats' tmux server belongs to the harness user and
listens on `run/tmux/tmux.sock`; Ork is on its `server-access` list and drives the chats from
there (send-keys, capture-pane, ttyd's attach), so the commands run as the harness user. Ork
uses `sudo -u <instance>-harness` (its only sudo rule) to start that server, to manage the apps'
units, to run installs, and for every adapter call that reads the harness's home or runs its
binaries (`harness.py rpc`). Git in the project folders runs as the harness user too.

Projects with `run_as_root` (switched on with password + 2FA, `POST /api/projects/<id>/run-as-root`)
have their chat in a second tmux server, root's, on `/run/<instance>-rootchat/tmux.sock` (root and
Ork's group; Ork on its access list), started by the root helper `ork-root-chat`, which also hands
the project folder to root (group: Ork's) and back. Every change goes to `admin_log`.

The chat side never reads `ork.db`: Ork writes the launch commands into `run/chats/<slug>.env`
and a settings snapshot into `run/settings.json` (no secrets), which `ork-chat.sh`,
`config.py` and `kb.py` read instead.

## Vault

Entries are stored in the database with their value encrypted by a key kept in
`/etc/<instance>/vault.key`. Agents and scripts read values through `vault.py`; apps installed
with `appctl.py --keys` receive them as environment variables at start (the unit runs
`vault.py exec … -- <command>`). Ork never passes keys to the harnesses.

Inside a project, `vault.py` does not open the vault: it sends the project's token
(`.ork/vault-token`, hashed in `project_tokens`) to `POST /api/vault/project` on `127.0.0.1`
(refused through the reverse proxy). Ork answers only for entries whose `projects` column names
the project or `*`, and records each answer in `vault_log` (Vault → Recent use).

## Services

`appctl.py install` writes a systemd unit for a project's app: `Restart=always`, a memory
limit, logs in the project's `logs/` folder, keys from the vault, a metadata header naming the
installation. The Services page shows those units with state, memory, ports, public nginx
route and a health check, plus the harnesses, the remote hosts and the running chats. Ork's own
knowledgebase service (`<instance>-kb`) appears there and can be stopped and started.

## Backups

The scheduler starts `backup.py` as a transient systemd unit: an NFS share is mounted, a dated
rsync snapshot is made with hard links to the previous one, the share is unmounted. See
[backups.md](backups.md).

## Remote hosts

A project can run its harness on another machine over SSH. Ork keeps the project folder and the
remote folder in two-way sync with Mutagen (or not at all, for very large folders), and the chat
is a tmux session on Ork running `ssh -t` to the host. See [remote-hosts.md](remote-hosts.md).

## Several installations on one host

The instance name (`ORK_INSTANCE`) prefixes the systemd units (`<instance>`, `<instance>-kb`,
`<instance>-chat-*`, `<instance>-tmux-*`…), the tmux socket and the default vault key path.
Installations differ also by folder, ports and `HOME`.
