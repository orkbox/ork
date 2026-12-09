# Configuration

Most settings live in Ork's database and are edited from the web UI. A few values that must be
known before Ork starts come from the environment of its systemd unit (written by
`install.sh`).

## Settings → Prompts

### Prompts

The texts Ork gives to every agent, each with a default (in the repository) and an optional
local override (saved in `prompts.local/`):

| Prompt | What it is |
|---|---|
| Shared context | Rules every project chat receives, whatever its harness |
| Instruction file of new projects | Template of `CLAUDE.md` / `AGENTS.md` created with a project |
| Context of remote projects | Rules for chats that run on a remote host |
| /wrap command | Closing a block of work: knowledgebase, short status, commit |
| Harness notes | One per harness: what is true only for that tool |

"Restore default" deletes the override. Changes are applied at once to the files the harnesses
read.

### Variables and constants

Every value can be used in the prompts as a `{placeholder}`.

| Variable | Meaning | Empty = |
|---|---|---|
| `ork_url` | Public URL of Ork, as reached from the browser | `http://127.0.0.1:<port>` |
| `kb_url` | Address of the knowledgebase API, as agents reach it | the host's Tailscale IP (or 127.0.0.1) and the KB port |
| `timezone` | Timezone for backup times and snapshot names | the system timezone |
| `chat_memory_high` | Memory above which a chat is throttled (e.g. `1536M`) | 40% of the RAM |
| `chat_memory_max` | Hard memory limit of a chat (e.g. `2304M`) | 60% of the RAM |
| `app_memory` | Default memory limit of apps installed with `appctl.py` | 16% of the RAM |
| `quick_links` | Links shown in the header, one per line: `name \| url \| description` | none |

**Constants** are detected from the host and read-only: `{ork_home}` (installation folder),
`{uploads_dir}` (projects folder), `{ork_port}`, `{hostname}`, `{host_os}`, `{host_ram}`,
`{host_cpus}`, `{host_disk_total}`, `{host_disk_free}`, `{system_timezone}`, `{claude_home}`,
`{claude_bin}`.

**Custom variables**: add your own (lowercase name, a value and a description) and use them in
any prompt, for example `{company_name}`.

## Vault

API keys and passwords, encrypted. Each entry has a name (used as environment variable name),
a service, a description and the projects that use it. An entry may have no secret value: it
then describes a *resource* (a machine, a local LLM, a GPU) and its notes explain how to use
it; Ork publishes those notes as knowledgebase pages under `ork/resources/`.

**Projects that may use it** (multi-select, or "All projects" = `*`): an entry is usable by a
project's chats and apps **only when it is assigned to that project**. Ork enforces it: inside a
project folder `vault.py` asks Ork with the project's token (`.ork/vault-token`), and Ork refuses
entries that are not assigned and logs every use (**Recent use by projects**). An entry with no
project is usable only by Ork itself (for example the SSH keys of remote hosts) and from
Settings. The vault entry picked as a harness login in the project wizard is assigned to the
new project automatically.

From a chat, an app or a script, inside the project folder:

```sh
eval "$(python3 /opt/ork/vault.py env NAME [NAME ...])"   # export into the shell
python3 /opt/ork/vault.py get NAME
python3 /opt/ork/vault.py list                            # the entries assigned to this project
python3 /opt/ork/vault.py exec NAME [NAME ...] -- command args
```

A project can also **create** entries: `vault.py set NAME [--label …] [--provider …] [--notes …]`
with the value on stdin or `--from-file PATH`. The entry is assigned to that project only and
marked "created by project …"; the project may update it or `vault.py delete NAME`, never
entries made by the user or by other projects. When you assign such an entry to other projects
in Settings, it becomes yours (the project can no longer change or delete it).

Host administrators (Ork's user or root, who can read the vault key) read any entry directly
with `vault.py --admin get NAME`. Chats cannot: in a normal installation they run as the
harness user, which cannot read the key. With `--run-as-root` they could, so there the
assignment is a policy rather than a boundary.

Upgrading from a version without enforcement: the old free-text "projects" values are turned
into project slugs (`tutti`/`all` become `*`); words that are not project names are dropped.
Check the list after the upgrade: entries showing "no project" are no longer usable from chats.

## Environment variables

Set in the systemd unit by `install.sh`; change them by re-running it with other options.

| Variable | Default | Meaning |
|---|---|---|
| `ORK_INSTANCE` | `ork` | Name of the installation: prefixes its units, tmux socket and vault key path |
| `ORK_HOME` | the installation folder | Where the data lives |
| `ORK_PORT` | `8888` | Port of the web server (127.0.0.1 only) |
| `ORK_KB_PORT` | `19700` | Port of the knowledgebase service |
| `ORK_VAULT_KEY` | `/etc/<instance>/vault.key` | Vault key file |
| `HOME` | `/var/lib/<instance>` (root mode: root's home) | Home of Ork's user; in root mode also of the chats (harness logins and settings) |
| `ORK_RUN_MODE` | single-user when unset | `user` (written by `install.sh`): Ork runs as its own user, chats and apps as `ORK_HARNESS_USER`. Unset: one user runs Ork and the chats — root with `--run-as-root`, or an unprivileged user (e.g. a container). What the UI, the default knowledgebase pages and the shared context offer follows what the installation can do (root helper, systemd): `<!-- if NAME -->` blocks, see Settings → Prompts |
| `ORK_ROOT_HELPER` | `/usr/local/sbin/ork-root-chat` | The root-owned helper of "Run as root" (user mode); without it the option is not offered |
| `ORK_HARNESS_USER` | `<instance>-harness` | User of the chats, harnesses and project apps (user mode); its HOME holds the harness logins |
| `ORK_SERVICE_ROOTS` | the projects folder | Colon-separated folders: systemd units working there appear in Settings → Services even if not made by `appctl.py` |
| `ORK_LLM_ENTRY` | `LOCAL_LLM` | Vault entry describing the self-hosted LLM used by `llm.py` |
| `ORK_CLAUDE_BIN` | `claude` on the PATH | Claude Code executable |
| `CLAUDE_CONFIG_DIR` | `.claude` in the harness user's HOME | Claude Code configuration folder |
| `ORK_KB_DIR` | `<data>/knowledgebase` | Folder of the knowledgebase pages |
| `ORK_KB_LISTEN` | the Tailscale address | Extra addresses the knowledgebase listens on (comma-separated) |
| `ORK_CHAT_MEMORY_HIGH`, `ORK_CHAT_MEMORY_MAX` | the variables above | Override the chat memory limits |
| `ORK_NO_SCHEDULER` | unset | `1` for test instances: no autosave, backups or service installation |
| `ORK_UPDATE_CHECK_HOURS` | `12` | Hours between checks for new releases; `0` = no automatic checks (see Updates in installation.md) |
| `ORK_UPDATE_REMOTE` | — | For an installation that is not a git clone (a container image, a package): the repository URL whose release tags Ork checks. Ork then only reports new releases (update the image); unset, it checks nothing |
| `ORK_NO_WEB_UI` | unset | `1` = headless: no web UI pages (Ork's and the knowledgebase's), the HTTP API is unchanged (set by `install.sh --no-web-ui`) |

## Data layout

Inside `ORK_HOME` (the installation folder by default), all outside git:

```
ork.db              users, projects, workspaces (table groups), settings, vault entries (values encrypted)
uploads/<slug>/     one folder (and git repo) per project
uploads/.ork-groups/ workspace contexts
knowledgebase/      the knowledgebase pages (their own git repo)
prompts.local/      prompts edited from the UI
logs/               knowledgebase, harness installations, remote setups
.ssh/               ssh config, pinned host keys and agent socket for remote hosts (no keys)
.ork-backup/        backup state and a consistent copy of the database
```

Elsewhere:

```
/etc/<instance>/vault.key                 vault key (mode 600)
/etc/systemd/system/<instance>.service    Ork
/etc/systemd/system/<instance>-kb.service knowledgebase
$HOME/.claude, $HOME/.codex, …            harness logins, settings and histories
$HOME/.local/share/ork-runtimes/          runtimes Ork installs for the harnesses (Node.js, Mutagen)
```

Inside each project folder, `.ork/` holds Ork's files for the project: `uploads.log` (files
uploaded from the UI), `kb-token` (the project's knowledgebase token) and `managed-git`
(marks repos Ork created and autosaves).
