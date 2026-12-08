#!/usr/bin/env bash
# Install (or upgrade) Ork from this folder.
#
#   git clone <repo> /opt/ork && cd /opt/ork && sudo ./install.sh --domain ork.example.com
#
# The folder you cloned is where Ork runs from; its data (database, projects, knowledgebase,
# logs) is kept in the same folder and ignored by git. Running the script again after a
# `git pull` upgrades the installation: it is safe to repeat.
#
# Ork does not run as root (unless --run-as-root): root is needed only for this script.
#   <instance>          runs Ork and the knowledgebase (systemd user units); owns the code,
#                       ork.db and the vault key
#   <instance>-harness  runs the chats, the coding agents and the project apps; cannot read
#                       the vault key, the database or Ork's code (keys come through Ork, only
#                       those assigned to the project)
#   <instance>-seat     runs the chats of pool seats (projects working for another Ork's pool):
#                       cannot read the other projects, the harness logins or Ork's data; its
#                       own HOME and harness logins (docs/pools.md, "Seat isolation")
#
# Options:
#   --instance NAME   name of this installation: systemd unit, tmux socket… (default: ork)
#   --port N          port of Ork on 127.0.0.1 (default: 8888)
#   --kb-port N       port of the knowledgebase service (default: 19700)
#   --domain NAME     public domain: configures an nginx site and a Let's Encrypt certificate
#   --email ADDR      e-mail for Let's Encrypt (optional)
#   --admin USER      first user (default: admin)
#   --home DIR        HOME of Ork's user (default: /var/lib/<instance>; with --run-as-root:
#                     root's home, also used by the chats)
#   --harness-home DIR  HOME of the harness user: logins and settings of the coding agents
#                     (default: /var/lib/<instance>-harness)
#   --run-as-root     run Ork, the chats and the apps as root (the model before 0.2: only for a
#                     single-user machine; agents then have root)
#   --no-nginx        do not touch nginx (even with --domain)
#   --no-web-ui       headless: no web UI, only the HTTP API (ork-cli and other clients)
#   --update-credential NAME
#                     vault entry with a token to read a private repository (for updates)
#   --no-packages     do not install system packages
#   --yes             no questions: a generated admin password is printed once
#   --dry-run         show what would be done, change nothing
#   --force           replace a unit of the same name that points to another folder
#   --backup-mount    only write the backup share configured in Settings → Backups into
#                     /etc/fstab, mountable by Ork's user (needed without root; run it again
#                     after changing the share)
#   --refresh         (used by update.sh) rewrite Ork's units with the saved options and restart;
#                     in user mode it runs as Ork's user, without root
set -euo pipefail

# Bumped when an update needs root again (new users, sudoers, packages…): update.sh then
# asks for `sudo ./install.sh` instead of updating by itself.
BOOTSTRAP_VERSION=4      # 2: the root helper for projects with "run as root"; 3: it carries the sessions;
                         # 4: the pool seat user, its helper and folders

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTANCE="ork"
PORT="8888"
KB_PORT="19700"
DOMAIN=""
EMAIL=""
ADMIN="admin"
HOME_DIR=""
NO_NGINX=0
NO_WEB_UI=0
UPDATE_CREDENTIAL=""
UPDATE_CREDENTIAL_SET=0
NO_PACKAGES=0
YES=0
DRY=0
FORCE=0
RUN_MODE=""
HARNESS_HOME=""
REFRESH=0
BACKUP_MOUNT_ONLY=0

usage() { sed -n '2,/^set -e/{/^#/p}' "$0" | sed 's/^# \{0,1\}//'; exit "${1:-0}"; }
say()   { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn()  { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()   { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

# run CMD…: execute, or only print it with --dry-run
run() {
  if [ "$DRY" = 1 ]; then printf '   [dry-run] %s\n' "$*"; else "$@"; fi
}

# write_file PATH MODE: write stdin to PATH (printed instead with --dry-run)
write_file() {
  local path="$1" mode="$2" tmp
  if [ "$DRY" = 1 ]; then
    printf '   [dry-run] write %s:\n' "$path"; sed 's/^/      | /'
    return
  fi
  tmp="$(mktemp "${path}.XXXX")"
  cat > "$tmp"
  chmod "$mode" "$tmp"
  mv "$tmp" "$path"
}

# Run again in an installed folder: its saved options are the defaults (the command line wins),
# so a plain `sudo ./install.sh` never resets the address, ports or HOMEs.
if [ -f "$REPO/install.conf" ]; then
  _bv="$BOOTSTRAP_VERSION"
  # shellcheck source=/dev/null
  . "$REPO/install.conf"
  BOOTSTRAP_VERSION="$_bv"
fi

while [ $# -gt 0 ]; do
  case "$1" in
    --instance) INSTANCE="${2:?}"; INSTANCE_SET=1; shift 2 ;;
    --port) PORT="${2:?}"; shift 2 ;;
    --kb-port) KB_PORT="${2:?}"; shift 2 ;;
    --domain) DOMAIN="${2:?}"; shift 2 ;;
    --email) EMAIL="${2:?}"; shift 2 ;;
    --admin) ADMIN="${2:?}"; shift 2 ;;
    --home) HOME_DIR="${2:?}"; shift 2 ;;
    --harness-home) HARNESS_HOME="${2:?}"; shift 2 ;;
    --run-as-root) RUN_MODE=root; shift ;;
    --refresh) REFRESH=1; shift ;;
    --backup-mount) BACKUP_MOUNT_ONLY=1; shift ;;
    --no-nginx) NO_NGINX=1; shift ;;
    --no-web-ui) NO_WEB_UI=1; shift ;;
    --update-credential) UPDATE_CREDENTIAL="${2?}"; UPDATE_CREDENTIAL_SET=1; shift 2 ;;
    --no-packages) NO_PACKAGES=1; shift ;;
    --yes|-y) YES=1; shift ;;
    --dry-run) DRY=1; shift ;;
    --force) FORCE=1; shift ;;
    -h|--help) usage 0 ;;
    *) warn "unknown option: $1"; usage 1 ;;
  esac
done

# ---------- checks ----------

# Run again in an installed folder without --instance: that folder's instance, not "ork".
if [ "${INSTANCE_SET:-0}" = 0 ] && [ -f "$REPO/install.conf" ]; then
  conf_instance="$(sed -n 's/^INSTANCE=//p' "$REPO/install.conf" | head -1)"
  [ -n "$conf_instance" ] && INSTANCE="$conf_instance"
fi

# --refresh and --backup-mount: the saved options (install.conf) instead of the command line.
if [ "$REFRESH" = 1 ] || { [ "$BACKUP_MOUNT_ONLY" = 1 ] && [ -f "$REPO/install.conf" ]; }; then
  [ -f "$REPO/install.conf" ] || die "--refresh: $REPO/install.conf is missing (run install.sh once)"
  # shellcheck source=/dev/null
  . "$REPO/install.conf"
  NO_PACKAGES=1; YES=1
fi
if [ -z "$RUN_MODE" ] && [ -f "$REPO/install.conf" ]; then
  RUN_MODE="$(sed -n 's/^RUN_MODE=//p' "$REPO/install.conf" | head -1)"
fi
if [ -z "$RUN_MODE" ] && [ -f "/etc/systemd/system/${INSTANCE}.service" ]; then
  RUN_MODE=root    # an installation made before user mode: it stays as it is
  say "Existing installation '$INSTANCE' runs as root: keeping it (migration is a separate step)"
fi
RUN_MODE="${RUN_MODE:-user}"
[[ "$RUN_MODE" =~ ^(user|root)$ ]] || die "invalid RUN_MODE in install.conf: $RUN_MODE"
SVC_USER="$INSTANCE"
HARNESS_USER="${INSTANCE}-harness"
SEAT_USER="${INSTANCE}-seat"
SEAT_HOME="/var/lib/${SEAT_USER}"

if [ "$REFRESH" = 1 ] && [ "$RUN_MODE" = user ] && [ "$(id -un)" = "$SVC_USER" ]; then
  :   # update.sh as Ork's user: only the units (no root)
elif [ "$(id -u)" != 0 ]; then
  die "run as root (sudo ./install.sh …)"
fi
[ -d /run/systemd/system ] || die "systemd is required"
[[ "$INSTANCE" =~ ^[a-z][a-z0-9-]{0,30}$ ]] || die "--instance: lowercase letters, digits and -, starting with a letter"
[[ "$PORT" =~ ^[0-9]+$ ]] && [ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ] || die "--port: a number between 1024 and 65535"
[[ "$KB_PORT" =~ ^[0-9]+$ ]] && [ "$KB_PORT" -ge 1024 ] && [ "$KB_PORT" -le 65535 ] || die "--kb-port: a number between 1024 and 65535"
[ "$PORT" != "$KB_PORT" ] || die "--port and --kb-port must differ"
[[ "$ADMIN" =~ ^[A-Za-z0-9._@-]{1,64}$ ]] || die "--admin: letters, digits and . _ @ -"
if [ -n "$DOMAIN" ]; then
  [[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || die "--domain: a host name such as ork.example.com"
fi
[ -f "$REPO/server.py" ] || die "run the script from the Ork folder (server.py not found in $REPO)"

KEY_DIR="/etc/${INSTANCE}"
if [ "$RUN_MODE" = root ]; then
  UNIT_FILE="/etc/systemd/system/${INSTANCE}.service"
  HOME_DIR="${HOME_DIR:-$(getent passwd root | cut -d: -f6)}"
else
  HOME_DIR="${HOME_DIR:-/var/lib/${INSTANCE}}"
  HARNESS_HOME="$(realpath -m "${HARNESS_HOME:-/var/lib/${HARNESS_USER}}")"
  UNIT_FILE="$(realpath -m "$HOME_DIR")/.config/systemd/user/${INSTANCE}.service"
  [ -f "/etc/systemd/system/${INSTANCE}.service" ] && [ "$FORCE" != 1 ] && \
    die "/etc/systemd/system/${INSTANCE}.service exists (a root installation): use --run-as-root, or remove it first"
fi
HOME_DIR="$(realpath -m "$HOME_DIR")"

# as_svc CMD…: run a command as Ork's user, with its systemd user manager reachable.
svc_uid() { id -u "$SVC_USER" 2>/dev/null; }
as_svc() {
  if [ "$RUN_MODE" = root ]; then "$@"; return; fi
  if [ "$(id -un)" = "$SVC_USER" ]; then
    env XDG_RUNTIME_DIR="/run/user/$(id -u)" "$@"; return
  fi
  runuser -u "$SVC_USER" -- env HOME="$HOME_DIR" XDG_RUNTIME_DIR="/run/user/$(svc_uid)" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(svc_uid)/bus" "$@"
}
# systemctl for Ork's units: the system manager (root mode) or Ork's user manager.
ork_systemctl() { if [ "$RUN_MODE" = root ]; then systemctl "$@"; else as_svc systemctl --user "$@"; fi; }
PUBLIC_URL="http://127.0.0.1:${PORT}"
[ -n "$DOMAIN" ] && PUBLIC_URL="https://${DOMAIN}"

# A unit with this name that runs Ork from another folder belongs to another installation.
if [ -f "$UNIT_FILE" ]; then
  other="$(sed -n 's/^WorkingDirectory=//p' "$UNIT_FILE" | head -1)"
  if [ "$other" != "$REPO" ] && [ "$FORCE" != 1 ]; then
    die "$UNIT_FILE already runs from ${other:-another folder}: choose another --instance, or use --force"
  fi
fi

# The port must be free, unless it is this installation already running (an upgrade).
port_busy() { ss -ltnH "( sport = :$1 )" 2>/dev/null | grep -q .; }
ork_active() { svc_uid >/dev/null || [ "$RUN_MODE" = root ] || return 1; ork_systemctl is-active --quiet "$1" 2>/dev/null; }
if [ "$REFRESH" = 0 ] && port_busy "$PORT" && ! ork_active "$INSTANCE"; then
  die "port $PORT is already in use: choose another --port"
fi
if [ "$REFRESH" = 0 ] && port_busy "$KB_PORT" && ! ork_active "${INSTANCE}-kb"; then
  die "port $KB_PORT is already in use: choose another --kb-port"
fi

# backup_fstab: the share of Settings → Backups as a "user" line in /etc/fstab (user mode).
backup_fstab() {
  local cfg src opts mnt="/mnt/${INSTANCE}-backup" mark="# ork-backup:${INSTANCE} (written by install.sh)"
  cfg="$(cd "$REPO" && as_svc env ORK_INSTANCE="$INSTANCE" ORK_HOME="$REPO" ORK_RUN_MODE=user \
         python3 -c 'import backup; c = backup.get_config(); print(c["server"] + ":" + c["export"] + "\t" + c["options"] if c["server"] and c["export"] else "")' 2>/dev/null || true)"
  if [ -z "$cfg" ]; then
    say "No backup share configured (Settings → Backups): /etc/fstab unchanged"
    return 0
  fi
  src="${cfg%%$'\t'*}"; opts="${cfg#*$'\t'}"
  [[ "$src" =~ ^[][A-Za-z0-9.:_-]+:/[A-Za-z0-9._/-]*$ ]] || die "backup share $src: unexpected characters"
  [[ "$opts" =~ ^[A-Za-z0-9=,._-]*$ ]] || die "backup options $opts: unexpected characters"
  local line="$src $mnt nfs noauto,user${opts:+,$opts} 0 0"
  if grep -qxF "$line" /etc/fstab 2>/dev/null; then
    say "Backup share already in /etc/fstab: $src → $mnt"
    return 0
  fi
  if awk -v m="$mnt" '$1 !~ /^#/ && $2 == m' /etc/fstab | grep -q . && ! grep -qxF "$mark" /etc/fstab; then
    die "/etc/fstab already has another entry for $mnt: not touching it"
  fi
  say "Writing the backup share into /etc/fstab: $src → $mnt (mountable by $SVC_USER)"
  if [ "$DRY" = 1 ]; then printf '   [dry-run] %s\n   [dry-run] %s\n' "$mark" "$line"; return 0; fi
  cp -p /etc/fstab "/etc/fstab.ork-$(date +%Y%m%d%H%M%S)"
  sed -i "\|^${mark}\$|,+1d" /etc/fstab
  printf '%s\n%s\n' "$mark" "$line" >> /etc/fstab
  mkdir -p "$mnt"
  systemctl daemon-reload
}

if [ "$BACKUP_MOUNT_ONLY" = 1 ]; then
  [ "$RUN_MODE" = user ] || die "--backup-mount is for installations without root (as root Ork mounts by itself)"
  [ "$(id -u)" = 0 ] || die "run as root (sudo ./install.sh --backup-mount)"
  backup_fstab
  exit 0
fi

say "Installing Ork '$INSTANCE' from $REPO ($([ "$RUN_MODE" = user ] && echo "runs as $SVC_USER, chats as $HARNESS_USER" || echo "runs as root"))"
[ "$DRY" = 1 ] && say "Dry run: nothing will be changed"

# ---------- system packages ----------

if [ "$NO_PACKAGES" = 0 ]; then
  [ "$RUN_MODE" = user ] && command -v sudo >/dev/null || true
  if command -v apt-get >/dev/null; then
    pkgs=(python3 python3-cryptography git tmux ttyd rsync curl ca-certificates)
    [ "$RUN_MODE" = user ] && pkgs+=(sudo)
    if [ -n "$DOMAIN" ] && [ "$NO_NGINX" = 0 ]; then
      pkgs+=(nginx certbot python3-certbot-nginx)
    fi
    # Only what is missing: packages already installed are left at their version, and
    # needrestart only lists services instead of restarting them (other services on this
    # host must not be restarted by the installer).
    missing=()
    for p in "${pkgs[@]}"; do
      dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "install ok installed" || missing+=("$p")
    done
    if [ "${#missing[@]}" -gt 0 ]; then
      say "Installing packages: ${missing[*]}"
      run env DEBIAN_FRONTEND=noninteractive apt-get update -q
      run env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l NEEDRESTART_SUSPEND=1 \
        apt-get install -y -q --no-upgrade "${missing[@]}"
    else
      say "System packages already installed"
    fi
  else
    warn "apt-get not found: install python3 (with the cryptography module), git, tmux, ttyd, rsync and curl yourself"
  fi
fi

tools=(python3 git tmux ttyd rsync curl systemd-run)
[ "$RUN_MODE" = user ] && tools+=(sudo runuser loginctl visudo)
for tool in "${tools[@]}"; do
  command -v "$tool" >/dev/null || { [ "$DRY" = 1 ] && warn "$tool not found" || die "$tool not found"; }
done
if command -v python3 >/dev/null; then
  python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
    || die "Python 3.10 or newer is required (found $(python3 -V 2>&1))"
  python3 -c 'import cryptography' 2>/dev/null \
    || { [ "$DRY" = 1 ] && warn "python3 cryptography module missing" || die "the python3 cryptography module is missing (apt install python3-cryptography)"; }
fi

# Headless: one more line in the unit (empty otherwise).
NO_WEB_UI_ENV=""
if [ "$NO_WEB_UI" = 1 ]; then NO_WEB_UI_ENV=$'Environment="ORK_NO_WEB_UI=1"\n'; fi

# The vault entry for updates is kept from the previous run unless given again.
if [ "$UPDATE_CREDENTIAL_SET" = 0 ] && [ -f "$REPO/install.conf" ]; then
  UPDATE_CREDENTIAL="$(sed -n 's/^UPDATE_CREDENTIAL=//p' "$REPO/install.conf" | head -1)"
  UPDATE_CREDENTIAL="${UPDATE_CREDENTIAL//\'/}"   # a bare name, or '' when empty
fi
[[ "$UPDATE_CREDENTIAL" =~ ^[A-Za-z0-9_]*$ ]] || die "--update-credential: a vault entry name such as GIT_TOKEN"

# Environment shared by the service and by the commands below.
ork_env=(ORK_INSTANCE="$INSTANCE" ORK_PORT="$PORT" ORK_KB_PORT="$KB_PORT" ORK_HOME="$REPO"
         HOME="$HOME_DIR" ORK_VAULT_KEY="$KEY_DIR/vault.key" ORK_RUN_MODE="$RUN_MODE")
[ "$RUN_MODE" = user ] && ork_env+=(ORK_HARNESS_USER="$HARNESS_USER")

# ---------- folders, users, permissions ----------

# ensure_user NAME HOME SHELL: a system user with its own group, created if missing.
ensure_user() {
  local name="$1" home="$2" shell="$3" cur
  if id "$name" >/dev/null 2>&1; then
    cur="$(getent passwd "$name" | cut -d: -f6)"
    [ "$cur" = "$home" ] || die "user $name exists with HOME $cur (expected $home): choose another --instance"
    return
  fi
  say "Creating user $name (HOME $home)"
  if getent group "$name" >/dev/null; then      # a group of that name left over: use it
    run useradd --system --gid "$name" --create-home --home-dir "$home" --shell "$shell" "$name"
  else
    run useradd --system --user-group --create-home --home-dir "$home" --shell "$shell" "$name"
  fi
}

# ---------- pool seats: the seat user (user mode) ----------
#
# Seat chats work for another Ork: they run as a third user that is in no group of the harness
# user or of Ork, with its own HOME (its own harness logins), in folders outside uploads/:
#   <REPO>/seats            Ork : seat group, 2750 (the seat user cannot rename or add folders)
#   <REPO>/seats/<slug>     Ork : seat group, 2770 (the seat writes inside; Ork, in the seat group,
#                           manages the files)
#   <REPO>/run/tmux-seat    seat : Ork, 2770 (the seat chats' tmux server, Ork on its access list)
#   <REPO>/run/seat         Ork : seat group, 2750 (launch files, locked harness settings)
# Ork acts as the seat user only through the root-owned helper /usr/local/sbin/ork-seat-chat
# (sudoers below). The seat user: no linger (no user units), no cron/at, and (when nft exists) no
# TCP to loopback except Ork's port (the knowledgebase, project apps and local models listen
# there). Re-running moves seats made by older versions out of uploads/ and rotates their tokens.
setup_seat_user() {
  ensure_user "$SEAT_USER" "$SEAT_HOME" /bin/bash
  if [ "$DRY" = 0 ]; then
    # never in the harness user's group or Ork's (an older setup may have put it there)
    for g in "$HARNESS_USER" "$SVC_USER"; do
      if id -nG "$SEAT_USER" | tr ' ' '\n' | grep -qx "$g"; then gpasswd -d "$SEAT_USER" "$g" >/dev/null; fi
    done
  fi
  run usermod -aG "$SEAT_USER" "$SVC_USER"            # Ork manages the files in the seat folders
  if [ "$DRY" = 0 ]; then
    # Ork's units get their groups from its user manager: restart it when it predates the new group
    local suid sgid mpid
    suid="$(id -u "$SVC_USER")"; sgid="$(getent group "$SEAT_USER" | cut -d: -f3)"
    mpid="$(systemctl show -p MainPID --value "user@$suid.service" 2>/dev/null || echo 0)"
    if [ "${mpid:-0}" != 0 ] && ! grep -E '^Groups:' "/proc/$mpid/status" 2>/dev/null | tr -s ' \t' '\n' | grep -qx "$sgid"; then
      say "Restarting the user manager of $SVC_USER (new group $SEAT_USER)"
      systemctl restart "user@$suid.service"
    fi
  fi
  run chown "$SEAT_USER:$SEAT_USER" "$SEAT_HOME"
  run chmod 750 "$SEAT_HOME"
  run loginctl disable-linger "$SEAT_USER" 2>/dev/null || true
  run install -d -o "$SVC_USER" -g "$SEAT_USER" -m 2750 "$REPO/seats"
  run install -d -o "$SVC_USER" -g "$SEAT_USER" -m 2750 "$REPO/run/seat"
  run install -d -o "$SEAT_USER" -g "$SVC_USER" -m 2770 "$REPO/run/tmux-seat"
  if [ -S "$REPO/run/tmux-seat/tmux.sock" ]; then run chgrp "$SVC_USER" "$REPO/run/tmux-seat/tmux.sock"; fi
  run chmod 2751 "$REPO/run"                           # the seat user only passes through run/
  if [ "$DRY" = 0 ]; then
    find "$REPO/run/seat" -mindepth 1 -maxdepth 1 ! -type s -exec chown -h "$SVC_USER:$SEAT_USER" {} +
  fi
  # migration: seat projects of older versions live in uploads/ and ran as the harness user
  if [ -f "$REPO/ork.db" ] && [ "$DRY" = 0 ]; then
    as_svc python3 - "$REPO/ork.db" <<'PYSEAT' | while read -r slug; do
import sqlite3, sys
try:
    for (s,) in sqlite3.connect(sys.argv[1]).execute("SELECT id FROM projects WHERE COALESCE(pool_seat,0)=1"):
        print(s)
except sqlite3.Error:
    pass
PYSEAT
      [[ "$slug" =~ ^[a-z0-9][a-z0-9_-]{0,49}$ ]] || continue
      if [ -d "$REPO/uploads/$slug" ] && [ ! -L "$REPO/uploads/$slug" ] && [ ! -e "$REPO/seats/$slug" ]; then
        say "Moving pool seat $slug out of uploads/ (it runs as $SEAT_USER from now on)"
        as_svc tmux -S "$REPO/run/tmux/tmux.sock" kill-session -t "=ork-$slug" 2>/dev/null || true
        mv "$REPO/uploads/$slug" "$REPO/seats/$slug"
        rm -rf "$REPO/seats/$slug/.git"          # Ork keeps the seat's history in its own repo now
        rm -f "$REPO/seats/$slug/.ork/vault-token" "$REPO/seats/$slug/.ork/kb-token" \
              "$REPO/seats/$slug/.ork/pool-token" "$REPO/seats/$slug/.ork/managed-git"
        as_svc python3 - "$REPO/ork.db" "$slug" <<'PYTOK'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.execute("UPDATE pool_myseats SET token_hash='' WHERE slug=?", (sys.argv[2],))
c.commit()
PYTOK
      fi
      if [ -d "$REPO/seats/$slug" ] && [ ! -L "$REPO/seats/$slug" ]; then
        chown -R -h -P "$SEAT_USER:$SEAT_USER" "$REPO/seats/$slug"
        chown "$SVC_USER:$SEAT_USER" "$REPO/seats/$slug"
        chmod -R g+rwX "$REPO/seats/$slug"
        find "$REPO/seats/$slug" -type d -exec chmod g+s {} +
        chmod 2770 "$REPO/seats/$slug"
      fi
    done
  fi
  # the helper: a root-owned copy and its settings (paths are never taken from Ork)
  say "Installing the seat helper /usr/local/sbin/ork-seat-chat (pool seats run as $SEAT_USER)"
  if [ "$DRY" = 0 ]; then
    install -o root -g root -m 755 "$REPO/ork-seat-chat" /usr/local/sbin/ork-seat-chat
    install -d -o root -g root -m 755 /etc/ork-seat-chat
    {
      echo "# Written by install.sh (instance $INSTANCE)"
      printf 'SVC_USER=%q\nSVC_GROUP=%q\nSEAT_USER=%q\nSEAT_HOME=%q\nSEATS_DIR=%q\nSEAT_TMUX_DIR=%q\nTMUX_CONF=%q\nORK_HOME=%q\nORK_PORT=%q\n' \
        "$SVC_USER" "$(id -gn "$SVC_USER")" "$SEAT_USER" "$SEAT_HOME" "$REPO/seats" "$REPO/run/tmux-seat" \
        "/etc/ork-root-chat/${INSTANCE}.tmux.conf" "$REPO" "$PORT"
    } > "/etc/ork-seat-chat/${INSTANCE}.conf"
    chmod 644 "/etc/ork-seat-chat/${INSTANCE}.conf"
  fi
  # no cron or at jobs for the seat user (cron.allow, when it exists, already leaves it out;
  # creating one would lock out everybody else, so the deny lists are used)
  local pair what allow deny
  for pair in "cron:/etc/cron.allow:/etc/cron.deny" "at:/etc/at.allow:/etc/at.deny"; do
    IFS=: read -r what allow deny <<<"$pair"
    if [ -f "$allow" ]; then
      if grep -qx "$SEAT_USER" "$allow"; then warn "$allow lists $SEAT_USER: remove it (pool seats must not run $what jobs)"; fi
    elif ! grep -qx "$SEAT_USER" "$deny" 2>/dev/null; then
      say "Adding $SEAT_USER to $deny"
      if [ "$DRY" = 0 ]; then echo "$SEAT_USER" >> "$deny"; fi
    fi
  done
  seat_firewall
}

# The seat user's TCP to loopback is dropped except to Ork's port (nftables, owner match), in a
# table of its own, reloaded at boot by a small unit. Skipped with a warning without nft.
seat_firewall() {
  local table="ork_${INSTANCE//-/_}_seat" nftf="/etc/ork-seat-chat/${INSTANCE}.nft"
  local unitf="/etc/systemd/system/${INSTANCE}-seat-nft.service" uid
  if ! command -v nft >/dev/null; then
    warn "nft not found: the pool seat user can reach every service on loopback (install nftables and re-run)"
    return 0
  fi
  uid="$(id -u "$SEAT_USER" 2>/dev/null || echo "")"
  if [ -z "$uid" ]; then
    if [ "$DRY" = 1 ]; then uid="SEAT_UID"; else die "no uid for $SEAT_USER"; fi
  fi
  say "Firewall: $SEAT_USER reaches only port $PORT on loopback (nft table inet $table)"
  # "table …" then "delete table …": the file loads the same way whether the table exists or not
  write_file "$nftf" 644 <<NFTRULES
# Written by install.sh (instance $INSTANCE): pool seat chats reach only Ork on loopback.
table inet $table
delete table inet $table
table inet $table {
    chain output {
        type filter hook output priority 0; policy accept;
        meta skuid $uid ip daddr 127.0.0.0/8 tcp dport != $PORT drop
        meta skuid $uid ip6 daddr ::1 tcp dport != $PORT drop
    }
}
NFTRULES
  write_file "$unitf" 644 <<NFTUNIT
# Written by install.sh (instance $INSTANCE)
[Unit]
Description=Ork '$INSTANCE': loopback firewall of the pool seat user
After=network-pre.target nftables.service
Before=network.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=$(command -v nft) -f $nftf
ExecStop=$(command -v nft) delete table inet $table

[Install]
WantedBy=multi-user.target
NFTUNIT
  run systemctl daemon-reload
  run systemctl enable "${INSTANCE}-seat-nft.service" --quiet
  run systemctl restart "${INSTANCE}-seat-nft.service" || warn "the nft rules for $SEAT_USER failed to load"
}

if [ "$REFRESH" = 0 ]; then
say "Folders: data in $REPO, HOME $HOME_DIR, vault key in $KEY_DIR"
run mkdir -p "$REPO/logs" "$REPO/uploads" "$REPO/run/chats"
run install -d -m 700 "$KEY_DIR"
if [ "$RUN_MODE" = root ]; then
  run mkdir -p "$HOME_DIR"
else
  ensure_user "$SVC_USER" "$HOME_DIR" /usr/sbin/nologin
  ensure_user "$HARNESS_USER" "$HARNESS_HOME" /bin/bash
  # Ork may enter the chats' tmux socket and the project folders (the harness user's group);
  # the harness user is in no group of Ork's.
  run usermod -aG "$HARNESS_USER" "$SVC_USER"
  say "Permissions: code and data owned by $SVC_USER; projects shared with $HARNESS_USER"
  run chown -R -h "$SVC_USER:$SVC_USER" "$HOME_DIR" "$KEY_DIR"
  # not the live sockets in run/ (below), not the pool seat folders (the seat user's: below)
  run find "$REPO" -path "$REPO/seats" -prune -o ! -type s -exec chown -h "$SVC_USER:$SVC_USER" {} +
  run chmod 755 "$REPO"                     # the chats read Ork's code (vault.py, kb.py…)
  run chmod 700 "$HOME_DIR" "$KEY_DIR" "$REPO/logs"
  for d in knowledgebase prompts.local .ssh .ork-backup home; do
    [ -e "$REPO/$d" ] && run chmod 700 "$REPO/$d"
  done
  for f in ork.db ork.db-wal ork.db-shm ork.db-journal install.conf; do
    [ -e "$REPO/$f" ] && run chmod 600 "$REPO/$f"
  done
  [ -e "$KEY_DIR/vault.key" ] && run chmod 600 "$KEY_DIR/vault.key"
  # projects: their contents belong to the harness user (the chats write them), the folder
  # to Ork; group of the harness user, setgid so new files keep it, group-writable
  run chown -R -h "$HARNESS_USER:$HARNESS_USER" "$REPO/uploads"
  run chown "$SVC_USER:$HARNESS_USER" "$REPO/uploads"
  run chmod -R g+rwX "$REPO/uploads"
  run find "$REPO/uploads" -type d -exec chmod g+s {} +
  run chmod 2770 "$REPO/uploads"
  # run/: what the chat side may read (settings snapshot, launch files); run/tmux: the socket
  # (not the sockets: run/tmux/tmux.sock and run/ssh/agent.sock belong to the live chat-side
  # servers, and an ssh-agent refuses clients once its socket changes owner)
  run find "$REPO/run" ! -type s -exec chown -h "$SVC_USER:$HARNESS_USER" {} +
  run chmod 2750 "$REPO/run" "$REPO/run/chats"
  run install -d -o "$HARNESS_USER" -g "$HARNESS_USER" -m 2770 "$REPO/run/tmux"
  run chown "$HARNESS_USER:$HARNESS_USER" "$HARNESS_HOME"
  run chmod 750 "$HARNESS_HOME"
  # user managers at boot (Ork, the knowledgebase, the chats and apps survive logouts and reboots)
  run loginctl enable-linger "$SVC_USER" "$HARNESS_USER"
  if [ "$DRY" = 0 ]; then
    for u in "$SVC_USER" "$HARNESS_USER"; do systemctl start "user@$(id -u "$u").service"; done
  fi
  # chat memory limits need the memory controller in the user managers
  if [ "$DRY" = 0 ]; then
    huid="$(id -u "$HARNESS_USER")"
    ctl="/sys/fs/cgroup/user.slice/user-$huid.slice/user@$huid.service/cgroup.controllers"
    if ! grep -qw memory "$ctl" 2>/dev/null; then
      say "Delegating the memory controller to user managers (chat memory limits)"
      mkdir -p /etc/systemd/system/user@.service.d
      printf '[Service]\nDelegate=cpu memory pids\n' > /etc/systemd/system/user@.service.d/ork-delegate.conf
      systemctl daemon-reload
      systemctl restart "user@$huid.service"
    fi
  fi
  # the only sudo rule: Ork acts as the harness user (downward: never as root)
  SUDOERS="/etc/sudoers.d/ork-${INSTANCE}"
  say "Writing $SUDOERS ($SVC_USER may run commands as $HARNESS_USER)"
  if [ "$DRY" = 1 ]; then
    printf '   [dry-run] %s ALL=(%s) NOPASSWD: ALL\n' "$SVC_USER" "$HARNESS_USER"
    printf '   [dry-run] %s ALL=(%s) NOPASSWD: /usr/local/sbin/ork-seat-chat %s *\n' "$SVC_USER" "$SEAT_USER" "$INSTANCE"
  else
    tmp="$(mktemp)"
    cat > "$tmp" <<EOF
# Managed by Ork install.sh (instance $INSTANCE): removed by uninstall.sh
# Ork ($SVC_USER) starts the chats' tmux server, apps and installs as $HARNESS_USER.
# Downward only: $HARNESS_USER has no sudo rights.
Defaults:$SVC_USER !log_allowed, !pam_session
$SVC_USER ALL=($HARNESS_USER) NOPASSWD: ALL
# Pool seats: as $SEAT_USER, Ork runs the root-owned seat helper only (tmux server, token, clear).
$SVC_USER ALL=($SEAT_USER) NOPASSWD: /usr/local/sbin/ork-seat-chat $INSTANCE *
# Projects with "run as root" (switched on with password + 2FA): root's tmux server and the
# hand-over of their folders. The helper is root's copy, not the one in Ork's folder.
$SVC_USER ALL=(root) NOPASSWD: /usr/local/sbin/ork-root-chat $INSTANCE *
EOF
    visudo -cqf "$tmp" || { rm -f "$tmp"; die "sudoers syntax check failed"; }
    install -m 440 -o root -g root "$tmp" "$SUDOERS"
    rm -f "$tmp"
  fi
  # the root helper: a root-owned copy (Ork's user cannot change it) and its settings
  say "Installing the root helper /usr/local/sbin/ork-root-chat (projects with \"run as root\")"
  if [ "$DRY" = 0 ]; then
    install -o root -g root -m 755 "$REPO/ork-root-chat" /usr/local/sbin/ork-root-chat
    install -d -o root -g root -m 755 /etc/ork-root-chat
    install -o root -g root -m 644 "$REPO/tmux.conf" "/etc/ork-root-chat/${INSTANCE}.tmux.conf"
    {
      echo "# Written by install.sh (instance $INSTANCE)"
      printf 'SVC_USER=%q\nSVC_GROUP=%q\nHARNESS_USER=%q\nUPLOAD_DIR=%q\nTMUX_CONF=%q\n' \
        "$SVC_USER" "$(id -gn "$SVC_USER")" "$HARNESS_USER" "$REPO/uploads" "/etc/ork-root-chat/${INSTANCE}.tmux.conf"
    } > "/etc/ork-root-chat/${INSTANCE}.conf"
    chmod 644 "/etc/ork-root-chat/${INSTANCE}.conf"
    # folders of projects that run as root stay root's (the chown above gave them to the harness user)
    if [ -f "$REPO/ork.db" ]; then
      python3 - "$REPO/ork.db" <<'PYROOT' | while read -r slug; do
import sqlite3, sys
try:
    for (s,) in sqlite3.connect(sys.argv[1]).execute("SELECT id FROM projects WHERE run_as_root=1"):
        print(s)
except sqlite3.Error:
    pass
PYROOT
        [ -n "$slug" ] && SUDO_USER="$SVC_USER" /usr/local/sbin/ork-root-chat "$INSTANCE" own "$slug" root \
          && echo "   $slug: runs as root, folder kept as root's"
      done
    fi
  fi
  setup_seat_user
  [ -f "$REPO/ork.db" ] && backup_fstab    # an upgrade: the share configured in Settings, if any
fi
fi

# ---------- first user ----------

user_exists() {
  [ -f "$REPO/ork.db" ] || return 1
  python3 - "$REPO/ork.db" "$ADMIN" <<'EOF'
import sqlite3, sys
try:
    row = sqlite3.connect(sys.argv[1]).execute(
        "SELECT 1 FROM users WHERE username=?", (sys.argv[2],)).fetchone()
except sqlite3.Error:
    row = None
sys.exit(0 if row else 1)
EOF
}

GENERATED_PW=""
if [ "$REFRESH" = 1 ]; then
  :
elif user_exists; then
  say "User '$ADMIN' already exists: keeping it"
elif [ "$DRY" = 1 ]; then
  printf '   [dry-run] create user %s (python3 server.py adduser)\n' "$ADMIN"
else
  say "Creating user '$ADMIN'"
  if [ -n "${ORK_ADMIN_PASSWORD:-}" ]; then
    printf '%s\n' "$ORK_ADMIN_PASSWORD" | as_svc env "${ork_env[@]}" python3 "$REPO/server.py" adduser "$ADMIN"
  elif [ "$YES" = 1 ] || [ ! -t 0 ]; then
    GENERATED_PW="$(python3 -c 'import secrets; print(secrets.token_urlsafe(18))')"
    printf '%s\n' "$GENERATED_PW" | as_svc env "${ork_env[@]}" python3 "$REPO/server.py" adduser "$ADMIN"
  else
    as_svc env "${ork_env[@]}" python3 "$REPO/server.py" adduser "$ADMIN"
  fi
fi

# Address Ork announces to the chats and in its links.
say "Public address: $PUBLIC_URL"
if [ "$DRY" = 1 ]; then
  printf '   [dry-run] set public_url = %s\n' "$PUBLIC_URL"
elif [ "$REFRESH" = 0 ]; then
  (cd "$REPO" && as_svc env "${ork_env[@]}" python3 -c 'import sys, config; config.save({"public_url": sys.argv[1]})' "$PUBLIC_URL")
fi

# ork.db holds sessions and password hashes, the rest Ork's own data: only Ork's user reads
# them (the first start above may have created some of them)
if [ "$RUN_MODE" = user ] && [ "$DRY" = 0 ]; then
  for f in ork.db ork.db-wal ork.db-shm; do [ -e "$REPO/$f" ] && chmod 600 "$REPO/$f"; done
  for d in knowledgebase prompts.local .ssh .ork-backup logs; do [ -d "$REPO/$d" ] && chmod 700 "$REPO/$d"; done
fi

# ---------- systemd unit ----------

if [ "$RUN_MODE" = user ]; then
  UNIT_USER_LINES="Environment=\"ORK_RUN_MODE=user\"
Environment=\"ORK_HARNESS_USER=$HARNESS_USER\"
# files Ork creates in the projects stay writable by the chats (same group), nothing else is
UMask=0007"
  UNIT_RUN_AS=""
  UNIT_WANTED_BY="default.target"
  [ "$DRY" = 1 ] || { mkdir -p "$(dirname "$UNIT_FILE")"; chown -R -h "$SVC_USER:$SVC_USER" "$HOME_DIR/.config" 2>/dev/null || true; }
else
  UNIT_USER_LINES=""
  UNIT_RUN_AS="User=root"
  UNIT_WANTED_BY="multi-user.target"
fi

say "Writing $UNIT_FILE"
write_file "$UNIT_FILE" 644 <<EOF
# Ork '$INSTANCE' — written by install.sh (run it again to update this file)
[Unit]
Description=Ork '$INSTANCE': projects and coding-agent chats (serves $PUBLIC_URL)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
${UNIT_RUN_AS}
WorkingDirectory=$REPO
Environment="ORK_INSTANCE=$INSTANCE"
Environment="ORK_PORT=$PORT"
Environment="ORK_KB_PORT=$KB_PORT"
Environment="ORK_HOME=$REPO"
Environment="HOME=$HOME_DIR"
Environment="ORK_VAULT_KEY=$KEY_DIR/vault.key"
${UNIT_USER_LINES}
${NO_WEB_UI_ENV}ExecStart=/usr/bin/python3 $REPO/server.py
Restart=always
RestartSec=2
SyslogIdentifier=$INSTANCE

[Install]
WantedBy=$UNIT_WANTED_BY
EOF
[ "$RUN_MODE" = user ] && [ "$DRY" = 0 ] && [ "$(id -u)" = 0 ] && chown "$SVC_USER:$SVC_USER" "$UNIT_FILE"

# The options of this installation, for update.sh (it runs install.sh again with them).
say "Saving the options in $REPO/install.conf"
{
  echo "# Written by install.sh: the options of this installation, reused by update.sh."
  for v in INSTANCE PORT KB_PORT DOMAIN EMAIL ADMIN HOME_DIR NO_NGINX NO_WEB_UI UPDATE_CREDENTIAL \
           RUN_MODE HARNESS_HOME BOOTSTRAP_VERSION; do
    printf '%s=%q\n' "$v" "${!v}"
  done
} | write_file "$REPO/install.conf" 600
[ "$RUN_MODE" = user ] && [ "$DRY" = 0 ] && [ "$(id -u)" = 0 ] && chown "$SVC_USER:$SVC_USER" "$REPO/install.conf"

# ---------- nginx and HTTPS ----------

nginx_site() {
  # Websocket upgrade map with a name of its own, so it never clashes with another site's.
  local var="ork_${INSTANCE//-/_}_connection"
  cat <<EOF
# Managed by Ork install.sh (instance $INSTANCE): removed by uninstall.sh
map \$http_upgrade \$$var {
    default upgrade;
    ''      close;
}

server {
    listen 80;
    listen [::]:80;
    server_name $DOMAIN;

    server_tokens off;
    # uploads of any size are streamed to Ork
    client_max_body_size 0;
    proxy_request_buffering off;

    access_log /var/log/nginx/${INSTANCE}.access.log;
    error_log  /var/log/nginx/${INSTANCE}.error.log;

    location / {
        proxy_pass         http://127.0.0.1:$PORT;
        proxy_http_version 1.1;
        proxy_set_header   Host              \$host;
        proxy_set_header   X-Real-IP         \$remote_addr;
        proxy_set_header   X-Forwarded-For   \$proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto \$scheme;
        proxy_set_header   X-Forwarded-Host  \$host;
        # the chat terminal is a websocket
        proxy_set_header   Upgrade           \$http_upgrade;
        proxy_set_header   Connection        \$$var;
        # long terminal sessions and big uploads
        proxy_read_timeout  3600s;
        proxy_send_timeout  3600s;
        proxy_buffering     off;
    }
}
EOF
}

# True when DOMAIN resolves to one of this host's addresses (needed for Let's Encrypt).
domain_points_here() {
  local resolved local_ips ip
  resolved="$(getent ahosts "$DOMAIN" 2>/dev/null | awk '{print $1}' | sort -u)"
  [ -n "$resolved" ] || return 1
  local_ips="$(ip -o addr show scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1)"
  local_ips+=$'\n'"$(curl -s -m 5 -4 https://ifconfig.me 2>/dev/null || true)"
  local_ips+=$'\n'"$(curl -s -m 5 -6 https://ifconfig.me 2>/dev/null || true)"
  for ip in $resolved; do
    grep -qxF "$ip" <<<"$local_ips" && return 0
  done
  return 1
}

if [ -n "$DOMAIN" ] && [ "$NO_NGINX" = 0 ] && [ "$REFRESH" = 0 ]; then
  if [ -d /etc/nginx/sites-available ]; then
    SITE="/etc/nginx/sites-available/${INSTANCE}.conf"
    LINK="/etc/nginx/sites-enabled/${INSTANCE}.conf"
  else
    SITE="/etc/nginx/conf.d/${INSTANCE}.conf"
    LINK=""
  fi
  if [ -f "$SITE" ] && ! grep -q "Managed by Ork install.sh (instance $INSTANCE)" "$SITE"; then
    die "$SITE exists and was not written by this script: not touching it"
  fi
  if [ -f "$SITE" ] && grep -q "listen 443" "$SITE"; then
    # certbot already added HTTPS to our site: keep it as it is
    say "nginx site $SITE already has HTTPS: leaving it unchanged"
  else
    say "Writing nginx site $SITE for $DOMAIN"
    nginx_site | write_file "$SITE" 644
    [ -n "$LINK" ] && run ln -sf "$SITE" "$LINK"
    if [ "$DRY" = 0 ]; then
      if ! nginx -t 2>/tmp/ork-nginx-test.$$; then
        cat /tmp/ork-nginx-test.$$ >&2
        rm -f "$SITE" ${LINK:+"$LINK"} /tmp/ork-nginx-test.$$
        die "nginx rejected the new site: removed it, nginx left unchanged"
      fi
      rm -f /tmp/ork-nginx-test.$$
      systemctl reload nginx
    fi
  fi
  certbot_cmd=(certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos --redirect)
  if [ -n "$EMAIL" ]; then certbot_cmd+=(--email "$EMAIL"); else certbot_cmd+=(--register-unsafely-without-email); fi
  # With several ACME accounts on the host certbot asks which one to use: take the first.
  acct_dir=/etc/letsencrypt/accounts/acme-v02.api.letsencrypt.org/directory
  if [ -d "$acct_dir" ] && [ "$(find "$acct_dir" -mindepth 1 -maxdepth 1 -type d | wc -l)" -gt 1 ]; then
    certbot_cmd+=(--account "$(find "$acct_dir" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort | head -1)")
  fi
  if [ -f "$SITE" ] && grep -q "listen 443" "$SITE"; then
    :
  elif [ "$DRY" = 1 ]; then
    printf '   [dry-run] %s (if %s points to this host)\n' "${certbot_cmd[*]}" "$DOMAIN"
  elif domain_points_here; then
    say "Requesting a Let's Encrypt certificate for $DOMAIN"
    "${certbot_cmd[@]}" || warn "certbot failed: Ork is reachable over plain HTTP until you run: ${certbot_cmd[*]}"
  else
    warn "$DOMAIN does not point to this host yet: once the DNS is set, run: ${certbot_cmd[*]}"
  fi
fi

# ---------- start ----------

if [ "$RUN_MODE" = user ]; then LOGS_CMD="journalctl --user-unit=$INSTANCE.service -f"; else LOGS_CMD="journalctl -u $INSTANCE -f"; fi
if [ "$REFRESH" = 1 ] && [ "$RUN_MODE" = user ]; then
  # update.sh as Ork's user: restart; the start check below sees whether the new code runs
  :
fi

say "Starting $INSTANCE"
run ork_systemctl daemon-reload
run ork_systemctl enable "$INSTANCE" --quiet
run ork_systemctl restart "$INSTANCE"

if [ "$DRY" = 0 ]; then
  ok=0
  for _ in $(seq 1 30); do
    if [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/")" = 200 ]; then ok=1; break; fi
    sleep 1
  done
  [ "$ok" = 1 ] || die "Ork does not answer on port $PORT: see $LOGS_CMD"
fi
# After an upgrade the knowledgebase service must load the new code too.
run ork_systemctl try-restart "${INSTANCE}-kb"

# ---------- summary ----------

echo
say "Ork '$INSTANCE' is running"
cat <<EOF
   Address      $PUBLIC_URL   (locally http://127.0.0.1:$PORT)
   User         $ADMIN
EOF
[ -n "$GENERATED_PW" ] && echo "   Password     $GENERATED_PW   (shown only now: change it in Settings → Security)"
cat <<EOF
   Logs         $LOGS_CMD
   Data         $REPO (ork.db, uploads/, knowledgebase/, logs/)
   Vault key    $KEY_DIR/vault.key (keep a copy: without it the saved keys cannot be read)
EOF
if [ "$RUN_MODE" = user ]; then
cat <<EOF
   Users        $SVC_USER runs Ork; $HARNESS_USER runs the chats and apps (HOME $HARNESS_HOME);
                $SEAT_USER runs the chats of pool seats (HOME $SEAT_HOME)
EOF
else
cat <<EOF
   Runs as      root (--run-as-root): the chats and their agents have root on this machine
EOF
fi
if [ "$NO_WEB_UI" = 1 ]; then
cat <<EOF

   Headless (--no-web-ui): no web UI; the HTTP API is at $PUBLIC_URL/api/ (GET /api/info).
   Next steps
   - Connect with ork-cli (an Ork terminal client) to $PUBLIC_URL.
   - Install a coding agent from ork-cli (/settings/harnesses), then log in to it from a project's chat.
   - Update to new releases with: sudo ./update.sh (Ork checks for them and logs when one is out)
EOF
else
cat <<EOF

   Next steps
   - Install a coding agent (Claude Code, Codex, opencode, pi…) from Settings → Services → Harnesses,
     then log in to it from the first project's chat.
   - The knowledgebase service ${INSTANCE}-kb is installed by Ork at its first start;
     its web pages are at $PUBLIC_URL/kb/.
   - Update to new releases from Settings → Updates, or with: sudo ./update.sh
EOF
fi
