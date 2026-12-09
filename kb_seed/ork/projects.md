# Projects, folders and chats

## Folders and git

- Each project is a folder `{uploads_dir}/<slug>/` and its own git repo. Ork commits the repos it
  created (they contain `.ork/managed-git`) every 30 minutes ("Ork autosave"); repos made by
  hand are never committed by Ork.
- Kept out of git automatically: `.ork/`, Ork's generated rule files, `.env`, virtual
  environments, `node_modules`, caches, logs, media files (video/audio) and any file over 20 MB.
- `.ork/` holds Ork's files for the project: `uploads.log`, `kb-token` and `vault-token` (never
  committed), `managed-git`.
- Reading another project is allowed only when the user names it; copy what you need, never
  change the original.

## What the chat reads

| Layer | Written by | Content |
|---|---|---|
| Shared context | Ork (Settings → Prompts) | rules for every project |
| Project rules | Ork, generated | vault entries the project may use, its knowledgebase pages |
| Workspace context | the user (home page) + Ork | the workspace's conventions, the graph section |
| Project file (`CLAUDE.md`, `AGENTS.md`…) | the agent and the user | purpose, status, project rules |

Claude Code finds the generated layers in `.claude/rules/ork-project.md` and
`.claude/rules/ork-group.md`; other harnesses in Ork's block at the top of `AGENTS.md`. The
project rules are refreshed when the vault changes, when a chat starts and every 15 minutes.

## Files uploaded by the user

- Every upload from the Ork UI adds one JSON line to `.ork/uploads.log`: `ts`, `path`, `size`.
  "The last uploaded file / zip" = the tail of that log (not `ls -t`, which also lists files the
  agent generated).
- "Ask in chat" on a file sends a message starting with `File \`path\``, path relative to the
  project folder.

## Chats and continuity

- Opening a project resumes its last conversation; "New chat" starts a fresh one.
<!-- if chat-limits -->
- Each chat runs in a systemd scope with a memory limit; a process above it is killed inside the
  chat, Ork keeps running.
<!-- endif -->
<!-- if !chat-limits -->
- Chats have no memory limit of their own here: a runaway process can take the memory of Ork
  and of the other chats, so run heavy commands with `timeout` and watch `free -m`.
<!-- endif -->
- Chats with no output and no viewer for 6 hours are closed.
- `/wrap` closes a block of work: durable knowledge to the knowledgebase, the status section
  rewritten (≤ 30 lines, older items to `projects/<slug>/status-history`), the project file
  kept under ~4 KB, a commit.

## Workspaces

Projects can belong to an Ork workspace (home page). A workspace may have a shared context: Ork
copies it into each member project. It is edited from the workspace on the home page, never in
the copy. A workspace with Enable Graph on is a graph of agents: [[ork/graph]].

## Reports and documents

Reports, HTML pages and documents are files in the project folder, opened from the Ork UI; an
HTML file must be a complete document that opens on its own. Nothing is published to external
services.
