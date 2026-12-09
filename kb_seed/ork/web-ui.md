# The Ork web interface

A short map of the screens. Everything is behind the login (password, plus a two-step code once
you enable it).

## Top bar

**Vault** (keys and passwords) · **Settings** · **Logout** · the theme switch (◐ same as the
system, ☀ light, ☾ dark; also in Settings → Other → Appearance). The ORK logo goes back to the home page. The knowledgebase is at `{ork_url}/kb/`.

## Home page

- **Favorites** on top, then the **running chats** (those waiting for you first), then the
  projects **by workspace**, then **Archived**. A card opens the project's chat; its menu has
  Move to a workspace…, Add to favorites, Archive, Delete. **Filter projects…** searches them.
- **New project**: a wizard — Details (name, description), Location (this server or a remote
  machine), Harness (and model or endpoint when it applies), Workspace, Summary.
- **New workspace**: a group of projects; its context (conventions shared by its projects) and
  icon are edited from its header. **Enable Graph** turns it into a graph of agents.
- **Join a pool**: fill a seat of someone else's pool with your agent or your model (you need an
  invite from its owner).
- **Battlestation Mode**: every running chat in its own browser tab, terminal and chat bar only.

## Project page

| Tab | What it is for |
|---|---|
| **Chat** | The agent's terminal. The chat bar sends text; files can be dropped in |
| **Files** | Browse, upload (files or folders), edit, download; "Ask in chat" about a file |
| **Project KB** | This project's knowledgebase pages, beside the chat |
| **Project Vault** | The keys this project's chat may use: assign or unassign entries |
| **Conversation** | The chat as text, with its history |
| **Pool** | Only for pool seat projects: incoming tasks, approve, limits, pause, leave |
| **Settings** | Name, description, harness, <!-- if root-chats -->**Run as root**, <!-- endif -->archive, delete |

## Graph Editor (a workspace with Enable Graph on)

The projects as nodes on a canvas. **Add node** (a new worker project, or a pool seat), drag to
link, click a node to open its **Inspector** (role, harness, settings, its chat below the map).
Tabs: **Inspector**, **Messages** (what agents sent each other; approve, retry, cancel),
**Requests** (projects a master asked to create), **Pool** (open seats to other Orks, keys,
limits, **Invite**). Pause stops every delivery.

## Vault page

**New key** (name, service, what it is for, value, the projects that may use it), **Keys and
passwords** (filter, edit, reveal, assign), **Recent use by projects** (every read by an agent or
an app, logged). Entries without a value describe resources (machines, local LLMs): their notes
become knowledgebase pages under `ork/resources/`.

## Settings

| Tab | Inside |
|---|---|
| **Services** | Server (CPU, memory, disk), <!-- if apps -->Web apps (start, stop, logs, public URL), <!-- endif -->Open chats, Harnesses (install, update, log in), Remote hosts<!-- if apps -->, Scheduled jobs<!-- endif --> |
| **Prompts** | Context read on every turn (sizes, budgets), the shared context and other texts Ork gives the agents, variables |
| **Security** | Password, Two-step verification<!-- if root-chats --> (needed for Run as root)<!-- endif --> |
| **Backups** | Offsite backups: destination (NFS), schedule and retention, what's included, snapshots and restore, **Back up now** |
| **Updates** | Installed and newest release, update |
| **Other** | Chats (reconnect behaviour), Appearance, Pools (this Ork's signing key) |
