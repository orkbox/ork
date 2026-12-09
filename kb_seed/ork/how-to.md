# Things Ork can do for you

Ask a project's agent in plain words; this page says what it does and what stays your decision.
Agents follow Ork's rules: they write only in their own project, never show secret values, and
leave public routing, other projects and Ork itself to you unless you ask.

## Keys and passwords

- **"Store this key / password in the vault."** Paste it in the chat or upload it as a file. The
  agent runs `vault.py set NAME --label "…"` with the value on stdin (never as a command-line
  argument), then deletes the file. The entry is **assigned to that project automatically**
  ("created by project …" in the Vault). Other projects get it only if **you** assign it there
  (Vault → the entry → projects, or the other project's Project Vault tab).
- **"Generate a strong password for X and keep it."** The agent generates it and stores it the
  same way without printing it; you read it in the Vault (reveal).
- **"Rotate the key X."** Possible for entries the project created itself (`vault.py set` again);
  entries you created are changed by you in the Vault.
- **"I need a key that isn't assigned."** The agent cannot take it: it tells you which entry to
  assign in the project's **Project Vault** tab.

## Services and apps

<!-- if !apps -->
This installation has no systemd (for example a container): there are no project apps nor
scheduled jobs, and `appctl.py` does not work. A program can run while the chat uses it (with
`timeout`), not stay up on its own; ask whoever installed Ork if you need a permanent service.
<!-- endif -->
<!-- if apps -->
- **"Keep this running."** The agent installs it with `appctl.py install` (restart on failure,
  memory limit, logs in the project, keys from the vault) on a port above 19000, bound to the
  server only. It appears in Settings → Services → Web apps.
- **"Make it public at app.example.com."** Public routing (nginx, TLS) is global configuration:
  the agent prepares the details, you decide and apply it<!-- if root-chats --> (or allow the agent explicitly, in a
  project that runs as root)<!-- endif -->.
- **"Why is my app down?"** `appctl.py status|logs NAME`, restart, fix, report.
- **"Run this every night."** A periodic job as a systemd timer of the agents' user (ask first);
  it shows in Settings → Services → Scheduled jobs.
<!-- endif -->

## Files, reports, history

- **"Take the zip I just uploaded."** The agent reads the tail of `.ork/uploads.log`, unpacks it,
  works on it.
- **"Make me a report / a page."** A complete HTML or Markdown file in the project folder, opened
  from the Files tab; nothing is published outside.
- **"Bring back yesterday's version of this file."** From git (Ork autosaves every 30 minutes):
  `git log -- FILE`, then restore that version.
- **"Back up before you try this."** You press **Back up now** in Settings → Backups (when backups
  are configured); the agent can also commit first.

## Knowledge and continuity

- **"/wrap"** — the agent records decisions and how-tos in the knowledgebase, rewrites its short
  status, keeps its instruction file small and commits. Use it at the end of a block of work.
- **"Where were we?"** — status, recent commits, the project's pages.
- **"Write a runbook for X."** A page under `projects/<slug>/…`, linked from the project's index.

## Workspaces and graphs

- **"Split this into workers."** In a workspace with Enable Graph on and "Masters can add nodes",
  the master agent adds worker projects and links them (every change shown to you); otherwise it
  asks you to create them.
- **"Ask the model of the compute seat."** A project linked to a compute seat calls it with
  `team.py ask`.

<!-- if root-chats -->
## Run a project as root (and the risks)

Some work needs the whole server: installing system packages, changing `/etc`, nginx, other
services, Ork itself. Ork never gives that to agents by default.

- **How:** project → **Settings** → **Run as root** → your password and a two-step code (enable
  two-step verification first in Settings → Security). The chat restarts as root; root uses its
  own harness installs and logins (`/root`), so the first time you may have to log in again.
- **Not possible for:** pool seat projects, remote projects, installations where every chat
  already runs as root.
- **Risks:** a root chat can change anything on the server, restart Ork, and read **every** vault
  key and Ork's database. If its agent is tricked (a malicious repository, web page or file it
  reads), the attacker gets root. **Turn it off as soon as the job is done** (same switch; the
  chat goes back to the agents' user and resumes).

<!-- endif -->
## An "Ork Support" project

A project dedicated to looking after Ork itself and the server, used only when something is wrong.

1. **New project** "Ork Support", description "Troubleshooting of Ork, its services and projects
   on this server".
2. In its instruction file, give it rules such as: *diagnose first and report before changing
   anything; change Ork, `/etc` or other projects only after I say so; never print secret values;
   note every change in `projects/ork-support/changes` with how to undo it; no package upgrades
   without asking.*
<!-- if root-chats -->
3. Turn on **Run as root** only for a session that needs it, and off afterwards. Without root it
   can still read its own logs and check apps (`appctl.py list`, `df -h`, `free -m`).
4. Useful things to ask it: *"Why is project X's chat not starting?"*, *"Ork shows Disconnected"*,
   *"the disk is full: what can go?"*, *"check the backups"*, *"read Ork's logs for errors since
   this morning"* (as root: `journalctl --user-unit=<instance>.service` for Ork's user),
   *"is the certificate about to expire?"*.
<!-- endif -->
<!-- if !root-chats -->
3. Useful things to ask it: *"Why is project X's chat not starting?"*, *"Ork shows Disconnected"*,
   *"the disk is full: what can go?"*, *"check the backups"*, *"read Ork's logs for errors since
   this morning"* (`{ork_home}/logs`), *"is the certificate about to expire?"*.
<!-- endif -->

## Things only you do

Creating and deleting projects (unless a graph master may add nodes), assigning keys to other
projects, <!-- if root-chats -->turning root on, <!-- endif -->opening a pool and its keys, public routing, updates of Ork, restoring
backups, inviting people. An agent may prepare them and tell you exactly where to click.
