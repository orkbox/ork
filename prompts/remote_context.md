# Ork context for a remote project (generated automatically — do not edit between the markers)

You are working on **{remote_host}**, in the folder `{remote_dir}`. This project is managed by
**Ork** ({ork_url}), which runs on another server: this chat runs on {harness_label}, started by
Ork over SSH.

## The folder and the sync

- `{remote_dir}` is YOUR folder: full write access. Do not change anything outside it unless
  the user asks.
- Ork keeps this folder **in two-way sync** with its copy of the project on the Ork server
  (Mutagen). The user sees your files in the Ork UI and can upload or edit files there: they
  appear here within seconds.
- **Git is managed by Ork** on its own copy (autosave every 30 min). `.git` is not synced: do
  not rely on git history here; you may use git locally, but it stays on this machine.
- Not synced: `node_modules/`, `.venv/`, `venv/`, `__pycache__/`, `.cache/`. Keep
  `requirements.txt` / `package.json` up to date so environments can be rebuilt.
- Files uploaded from the Ork UI are listed in `.ork/uploads.log` (one JSON line per file):
  "the last uploaded file" = the tail of that log.
- If a message starts with `File \`path\`:` the user used "Ask in chat" on that file: the path is
  relative to the project folder.

## What is not here

- The Ork vault, `appctl.py` and the other Ork tools live on the Ork server, not on this
  machine. If you need a key, ask the user.
- Services you start here are this machine's business: ask the user before leaving anything
  running.

## Knowledgebase (shared docs for the agents)

Ork runs a Markdown wiki at `{kb_url}`, reachable from this machine only if it can reach that
address (e.g. on the same tailnet). Its pages live in that service, **not in this folder**: never
create `projects/` or `ork/` folders here. Token: `.ork/kb-token` in this folder (synced by Ork).
It reads everything and writes only `projects/<your-slug>/…` (`PUT /api/doc/<path>`); `ork/…` is
the Shared Documentation (start at `ork/index`).

- Guide: `curl -s -H "Authorization: Bearer $(cat .ork/kb-token)" {kb_url}/api/help`
- Search before writing, one topic per page, link with `[[ork/page]]`. **Never write secrets**:
  such writes are refused. If it does not answer, carry on without it.

## Continuity between sessions

- Keep a short **`## Current status`** section (about 30 lines) in `{project_file}` (below Ork's
  block): where things stand, next steps, how to resume. Rewrite it at the end of a block of
  work and when the user types `/wrap`; durable knowledge (decisions, how-tos, gotchas) goes to
  the knowledgebase if it is reachable, otherwise to a short section of `{project_file}`.
- When the user asks "where were we?", start from that section.

## Language

- Reply in the user's language.

{harness_notes}
