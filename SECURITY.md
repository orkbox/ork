# Security

## What Ork is, security-wise

Ork is a tool for the owner of a server: it starts coding agents with a shell on that server.
Since 0.2 it does **not run as root**. `install.sh` needs root once; afterwards two
unprivileged users do the work:

| User | Runs | Can read |
|---|---|---|
| `<instance>` (e.g. `ork`) | Ork, the knowledgebase | its code, `ork.db`, the vault key, the knowledgebase files |
| `<instance>-harness` | the chats, the coding agents, the project apps | the project folders, Ork's code (read-only), the harness logins |

A prompt-injected agent therefore cannot read the vault key, the database (sessions, password
hashes) or other services' files, cannot change Ork's code, and has no sudo. Vault entries reach
a project only when they are assigned to it (see below).

**Run as root, per project.** When one project really needs root (configuring the host for a
remote harness, installing packages, changing Ork itself), its settings have a "Run as root"
switch, off by default. Turning it on asks for the password and a two-step code (2FA must be set
up), restarts that chat as root and is logged; the project folder then belongs to root (Ork's
group) and is closed to the harness user, so other chats cannot plant scripts or git hooks for
it. Such a chat can do anything on the host and read every vault key. Ork's user may run one
root-owned helper (`/usr/local/sbin/ork-root-chat`) for this, so a compromise of Ork itself
leads to root. Turn the switch off when it is no longer needed.

`install.sh --run-as-root` keeps the older model, where Ork and its agents run as root: use it
only on a single-user machine you control, and treat every chat as having root on it.

## Protections in place

- **Web access**: everything except the login page requires a session (30 days). Login attempts
  are rate-limited per address; TOTP two-factor authentication can be enabled per user
  (Settings → Security). Ork listens on `127.0.0.1` only; a reverse proxy with TLS (nginx, set
  up by `install.sh --domain`) is the public edge.
- **Remote hosts** (user mode): SSH runs as the harness user; Ork keeps the private keys and the
  host pins and hands the keys to the harness user's ssh-agent on stdin. Hosts that point to the
  Ork server itself are refused (they would give every chat that account). All chats share the
  agent, so any project can reach any registered host.
- **Vault**: API keys and passwords are encrypted (Fernet: AES-128-CBC + HMAC-SHA256). The key
  is kept outside the database (`/etc/<instance>/vault.key`, mode 600, Ork's user only), so a
  copy of the database alone reveals nothing. **An entry is usable by a project only when it is
  assigned to it** (Ork → Vault); chats and apps ask Ork for it with the project's token,
  Ork refuses entries that are not assigned and logs every use (Vault → Recent use).
  The broker answers on `127.0.0.1` only, never through the reverse proxy. Ork never passes keys
  to the harnesses; each harness keeps its own login. Apps installed with `appctl.py` receive
  their keys at start, not in their unit file.
- **Two users**: Ork never runs code the agents control (harness binaries, git hooks in the
  projects) as itself: those run as the harness user. It does not write through symlinks in the
  project folders, and writes into the harness user's home only as that user. Its one sudo
  rule is downward (`<instance>` may act as `<instance>-harness`, never as root).
- **Knowledgebase**: its API listens on `127.0.0.1` and the host's Tailscale address only, and
  refuses other client addresses. Agents use a per-project token; the web UI is served through
  Ork behind its login. Writes that look like secrets (known key formats, credentials in URLs,
  any value stored in the vault) are refused.
- **Memory limits**: every chat runs in a systemd scope with a memory limit, so a runaway
  process does not take the host down.
- **Remote hosts**: SSH passwords are used once to install a key and never stored; private keys
  live only in the vault and in an in-memory ssh-agent; host keys are pinned.

## Limits to be aware of

- **Projects are not isolated from each other yet.** All chats run as the same harness user:
  an agent can read other project folders, and a deliberately malicious one can read another
  project's tokens and so ask for that project's vault entries or write its knowledgebase
  section. Entries assigned to no project, the vault key, the database and Ork's code stay out
  of reach. One Unix user per project is planned.
- In `--run-as-root` installations every agent runs as root and can read any file on the host,
  including the vault key: there the project assignment of vault entries is a policy, not a
  boundary.
- Not yet available without root: remote hosts (mode 3); use `--run-as-root` for them for now.
  Without root, backups mount their share through a `user` line in `/etc/fstab` written by
  `install.sh --backup-mount`, and cannot read the chats' private files (mode 600).
- Agents follow the rules in their instructions; weaker models follow them less reliably.
- Anyone who can log in to Ork can run commands through a chat (as the harness user; as root
  with `--run-as-root`) and read every vault value in Settings: protect the admin account with
  a strong password and two-factor authentication.

## Reporting a vulnerability

Please report security problems privately to [ork@orkbox.com](mailto:ork@orkbox.com), with a description and the steps
to reproduce. Do not open a public issue. You will get an answer as soon as possible, and
credit in the fix if you wish.
