# Remote hosts

A project's harness can run on another machine (a workstation, a GPU server, a second VPS, a
single-board computer) while you keep using it from Ork: the chat, the files, git and the
backups stay in Ork.

```
 Ork ── SSH ──▶ remote host: harness working in a folder
  │                 ▲
  └── Mutagen ──────┘  two-way sync of the project folder (optional)
```

## Requirements

- SSH access to the host with a user and a password (used once), and the host reachable from
  the Ork server. Behind NAT, use a private network such as Tailscale and the host's address on
  it.
- A Linux host with `git`, `curl` and `tar`; the harness is installed in that user's home if it
  is missing.

## Adding a host

In the new-project wizard, step **Location** → *Remote machine* → *Add a machine*: name,
address, port, user and password.

- The password is used once, to add a key made by Ork to the user's `~/.ssh/authorized_keys`;
  it is never stored.
- The private key is stored only in the vault (entry `SSH_HOST_<ID>`) and loaded into an
  in-memory ssh-agent when needed: no key file is written on disk.
- The host key is shown and pinned at the first connection.

Registered hosts are listed in **Settings → Services → Remote hosts**. Removing a host removes
Ork's key from the host, the vault and the agent; it is refused while projects use the host.

## Creating a remote project

After choosing the host, browse its folders, pick or create the project folder, then choose
the harness. Ork:

1. checks the machine and installs the harness there if needed;
2. copies the existing files of the folder to Ork (files already on the host are kept);
3. writes the project instruction file and Ork's context for remote projects in it;
4. starts the two-way sync with Mutagen.

The chat is a tmux session on Ork that runs the harness on the host through SSH; it reconnects
when the connection drops. The chat bar shows the state of the sync (setting up, synced,
syncing, disconnected, conflicts).

## Sync

- Mutagen runs in *two-way-safe* mode: changes on either side are propagated; conflicting
  changes are left untouched on both sides and counted in the chat bar, to be resolved by hand.
- `.git` stays on Ork (Ork's autosave keeps working); `node_modules`, virtual environments and
  caches are not synced.
- **Don't sync**: when choosing the folder, Ork measures it. For large folders choose "Don't
  sync": only the project instruction file is exchanged and the harness works on the host's
  files alone (they are then not in Ork's file manager, git or backups). Sync is turned off
  automatically when the copy would leave less than 500 MB free on the Ork server.

## What is different on a remote host

- The vault, `appctl.py` and the other Ork tools are on the Ork server, not on the host: the
  agent asks the user for keys, and services it starts there are that machine's business.
- The harness's login happens on the host, from the chat.
- The knowledgebase is reachable from the host only if the host can reach `kb_url` (for
  example on the same tailnet). The project's token is synced with the project folder.
- Custom model endpoints ("Remote model") are available for projects on the Ork server only.

## Without root (user mode)

When Ork runs without root, everything that touches SSH runs as the harness user: the agent
holding the hosts' keys, the chats' ssh, the first copy (rsync) and the Mutagen daemon, so the
files they write in the project folders belong to that user.

- Ork keeps the private keys (vault) and the pinned host keys (`<ORK_HOME>/.ssh/known_hosts`).
  The harness side reads copies in `<ORK_HOME>/run/ssh/` (owned by Ork, sticky: the harness user
  can read them, not replace them) and keeps its agent and connection sockets there.
- The password of a new host is used in Ork's own process and never reaches the harness user.
- **Hosts that point to this machine are refused** (loopback, the server's own addresses or
  name). Every chat shares the hosts' keys, so such a host would give all the chats that account:
  root, past "Run as root" and its two-step code, or Ork's own user and its vault. Hosts added
  before this rule are shown as not usable; remove them and take Ork's line out of that
  account's `~/.ssh/authorized_keys` by hand.
- Every project's chat can use every host's key (one agent): give remote hosts accounts you are
  happy for any project to use. One user per project, planned, will separate them.
- "Run as root" does not apply to remote projects: their chat runs on the host.

## Deleting a remote project

Ork stops the sync first (and refuses to delete if it cannot, so the host's folder is never
emptied), then deletes its own copy. The folder on the host is never deleted by Ork.
