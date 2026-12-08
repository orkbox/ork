# Installation

## Prerequisites

- Debian or Ubuntu with systemd, and root access to run the installer (Ork itself does not run
  as root, see below).
- Python 3.10 or newer (the distribution's `python3`).
- Internet access during the installation (packages, and later the harnesses).
- For HTTPS: a domain name whose DNS A (and AAAA, if the server has IPv6) record points to the
  server, and ports 80 and 443 open.
- Optional: Tailscale on the server, if agents on other machines must reach the knowledgebase
  API, or if you use remote hosts on a private network.

## Install

```sh
sudo git clone <repository-url> /opt/ork
cd /opt/ork
sudo ./install.sh --domain ork.example.com --email you@example.com
```

The folder you clone into is the installation: Ork runs from it and keeps its data there
(database, projects, knowledgebase, logs), outside git.

### Users

Root is needed only for `install.sh`. Ork then runs without it, as two system users the
script creates:

- **`<instance>`** (e.g. `ork`, HOME `/var/lib/<instance>`) runs Ork and its knowledgebase as
  systemd **user** units, and owns the code, `ork.db` and the vault key.
- **`<instance>-harness`** (HOME `/var/lib/<instance>-harness`) runs the chats, the coding
  agents and the project apps. It cannot read the vault key, the database or Ork's code; the
  vault entries it gets are those assigned to the project, through Ork. The harness logins and
  settings live in its HOME.

The script also enables lingering for both users (their units start at boot), delegates the
memory controller to user managers when the distribution does not (chat memory limits), and
writes one sudoers rule, `/etc/sudoers.d/ork-<instance>`: `<instance>` may run commands as
`<instance>-harness` (to start the chats' tmux server, apps and installs), never as root.

**Run as root, per project:** a project's settings have a "Run as root" switch (off by default;
password and two-step code to turn it on). Its chat then runs as root in a separate tmux server
started by `/usr/local/sbin/ork-root-chat`, a root-owned helper that install.sh installs with its
settings in `/etc/ork-root-chat/` and one more sudoers line. Root chats use root's own harness
installs and logins (`/root`): when root has no install of the project's harness yet, the chat
installs it with the same recipe Ork uses for the harness user, and the user logs in once.
Switching either way closes the chat and carries its conversations to the other user's HOME,
so the chat resumes where it was (harnesses that keep one folder per project: Claude Code, pi;
the others start a new chat). See [SECURITY.md](../SECURITY.md).

`--run-as-root` keeps the older model: Ork, its chats and apps run as root (a system unit in
`/etc/systemd/system`). Installations made before 0.2 keep running as root when the script is
run again; moving one to the two users is a separate step. Not yet available without root:
remote hosts. Backups need one extra step (see [backups.md](backups.md), "Without root").

### Options

```
sudo ./install.sh [options]

  --instance NAME   name of the installation (default: ork); prefixes its systemd units
  --port N          port Ork listens on, on 127.0.0.1 (default: 8888)
  --kb-port N       port of the knowledgebase service (default: 19700)
  --domain NAME     public domain: configure an nginx site and a Let's Encrypt certificate
  --email ADDR      e-mail for Let's Encrypt (expiry notices)
  --admin USER      name of the first user (default: admin)
  --home DIR        HOME of Ork's user (default: /var/lib/<instance>; with --run-as-root:
                    root's home, also used by the chats)
  --harness-home DIR  HOME of the harness user: logins and settings of the coding agents
                    (default: /var/lib/<instance>-harness)
  --run-as-root     run Ork, its chats and apps as root (single-user machines only)
  --no-nginx        do not configure nginx, even with --domain
  --no-web-ui       headless: no web UI, only the HTTP API (see below)
  --update-credential NAME
                    vault entry with a token to read a private repository (see Updates)
  --no-packages     do not install system packages
  --yes             non-interactive: generate the admin password and print it
  --dry-run         show what would be done, change nothing
  --force           overwrite existing files written by a previous installation
```

### What the script does

1. Checks that it runs as root on a systemd system with a recent enough Python, and creates
   the two users with their folders and permissions (see Users).
2. Installs the system packages (unless `--no-packages`): `python3`, `python3-cryptography`,
   `git`, `tmux`, `ttyd`, `rsync`, `curl`; with `--domain` also `nginx`, `certbot` and its nginx
   plugin.
3. Writes Ork's unit, `~<instance>/.config/systemd/user/<instance>.service` (with
   `--run-as-root`: `/etc/systemd/system/<instance>.service`), with the `ORK_*` environment of
   this installation (instance name, ports, data folder, vault key, run mode, `HOME`). Logs:
   `journalctl --user-unit=<instance>.service` (root mode: `journalctl -u <instance>`).
4. Creates the first user. The password is asked on the terminal, taken from
   `ORK_ADMIN_PASSWORD`, or generated and printed once with `--yes`.
5. Sets Ork's public URL (`https://<domain>` with `--domain`).
6. With `--domain`: writes an nginx site that proxies to Ork (including WebSockets for the
   terminals) and, when the DNS already points to this server, obtains a Let's Encrypt
   certificate with certbot. If the DNS is not ready yet, re-run the script later.
7. Enables and starts the service. At its first start Ork creates the vault key
   (`/etc/<instance>/vault.key`), installs and starts its knowledgebase service
   (`<instance>-kb`), and writes the default prompts and knowledgebase pages.

Without `--domain`, Ork is reachable only on `127.0.0.1:<port>`. Put a reverse proxy with TLS
in front of it, forwarding WebSocket upgrades, and set the public URL in
**Settings → Prompts → Variables** (`ork_url`).

### After the installation

1. Log in at your public URL.
2. **Settings → Security**: enable two-factor authentication.
3. **Settings → Services → Harnesses**: install at least one harness.
4. Create a project; log the harness in from its chat the first time.

### Headless (`--no-web-ui`)

Ork runs the same way (scheduler, backups, projects, chats, knowledgebase), but serves no web UI:
`/` answers with a short plain-text notice, and the knowledgebase pages at `/kb/` and the browser
page of a chat are turned off. Everything a client needs stays: `/api/*` (with login and 2FA),
uploads and downloads, `/kb/api/*`, and the chat WebSocket at `/terminal/<slug>/ws`. Use a client
such as ork-cli, with the same steps as above. `GET /api/info` (no login) tells clients whether
the web UI is on: `{"name": "ork", "version": "0.1.0", "api": 1, "web_ui": false}` (`version`
is the release installed, from `VERSION`; `api` changes only on incompatible API changes).

To switch, run `install.sh` again with or without `--no-web-ui`; the setting is the `ORK_NO_WEB_UI`
variable in the unit, and the knowledgebase service picks it up when Ork restarts.

## Updates

Ork follows **releases**: git tags `vX.Y.Z` of the repository you cloned. `VERSION` holds the
installed one.

- Ork asks the repository for its tags at every start and every 12 hours
  (`ORK_UPDATE_CHECK_HOURS`, `0` = never). When a newer release exists it says so in its log
  (also at every start) and with a banner in the web UI.
- **Settings → Updates** shows the installed and the newest release, checks on demand and
  installs the update after asking for your password again. The same over the API:
  `GET /api/system/update` (`?check=1` asks the repository now), `POST /api/system/update`
  with `{"password": "…"}`.
- From a shell: `sudo ./update.sh` (`--check` only shows the versions, `--to vX.Y.Z` picks a
  release, also an older one). Without `--run-as-root` the script runs as Ork's user (started
  as root it switches to it) and only refreshes Ork's units (`install.sh --refresh`); a release
  that needs root again (new users, sudoers rules: `BOOTSTRAP_VERSION` in `install.sh`) is
  refused with the command to run, `git checkout vX.Y.Z && sudo ./install.sh`.

An update moves the folder to the release tag and runs `install.sh` again with the options
saved in `install.conf` at the first installation, without touching system packages. If Ork
does not answer afterwards, the previous version is put back. Running chats survive the restart.
The update runs in its own systemd unit, `<instance>-update`; its output is in
`logs/update.log`. Local changes to the code stop the update: commit or discard them first.

**Private repository:** give `install.sh --update-credential NAME`, where `NAME` is a vault entry
(Ork → Vault) holding a token that can read the repository. Ork passes it to git only
for the call; it is not written anywhere else. The name is kept for later runs of `install.sh`.

**Making a release** (maintainers): `tools/release.sh X.Y.Z` writes `VERSION`, commits and tags;
then `git push origin HEAD vX.Y.Z`.

Re-running `sudo ./install.sh <options>` by hand still works (it is idempotent: data, users and
settings are kept) and also rewrites `install.conf`.

## Uninstall

```sh
sudo ./uninstall.sh [--instance NAME] [--purge] [--yes]
```

It stops and removes the services of the installation (`<instance>`, `<instance>-kb`) and its
nginx site. The data (database, projects, knowledgebase, vault key) is kept unless you pass
`--purge`. Apps you installed with `appctl.py` are not removed: list them first with
`python3 appctl.py list`.

## Several instances on one host

Each installation needs its own folder, instance name, ports and, ideally, its own `HOME` so
that the harnesses' logins and settings stay separate:

```sh
sudo git clone <repository-url> /opt/ork2
cd /opt/ork2
sudo ./install.sh --instance ork2 --port 8890 --kb-port 19701 \
     --home /opt/ork2/home --domain ork2.example.com --email you@example.com
```

The instance name prefixes everything that must be unique on the host: the systemd units
(`ork2`, `ork2-kb`, chat scopes `ork2-chat-*`), the tmux socket and the default vault key
path (`/etc/ork2/vault.key`). The Services page of each installation lists only its own units.

## Troubleshooting

- **Logs**: `journalctl -u <instance> -f` (Ork) and `journalctl -u <instance>-kb` or
  `<data folder>/logs/kb.log` (knowledgebase). Harness installations log to
  `<data folder>/logs/harness-<id>.log`.
- **502 from nginx**: check that the service runs (`systemctl status <instance>`) and listens on
  the expected port (`ss -ltnp | grep <port>`).
- **No certificate**: certbot needs the DNS record to point to this server and port 80 to be
  reachable. Check with `getent hosts <domain>`, then re-run `install.sh`.
- **Port already in use**: choose other values with `--port` / `--kb-port`.
- **Lost admin password**: `cd /opt/ork && sudo python3 server.py passwd admin`
  (set the same `ORK_*` environment as the service if you use a non-default instance).
- **Lost two-factor device**: `sudo python3 twofa.py disable <user>`.
- **Certificate limit**: Let's Encrypt issues at most 5 certificates per week for the same domain.
  When you reinstall an instance, keep its certificate (do not `certbot delete` it): the installer
  reuses it.
- **Your own reverse proxy with a Content-Security-Policy**: Ork needs `connect-src 'self' wss:`
  (terminals, live updates) and, for the welcome video on the home page,
  `media-src 'self' https://video.orkbox.com`.
