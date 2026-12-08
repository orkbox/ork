#!/usr/bin/env bash
# Remove an Ork installation made with install.sh.
#
#   sudo ./uninstall.sh [--instance NAME] [--purge] [--yes]
#
# Stops and removes the services of the installation (Ork, its knowledgebase, the open chats)
# and the nginx site written by install.sh. The data (database, projects, knowledgebase) is
# kept unless --purge is given. The code folder itself is never removed.
#
#   --instance NAME   installation to remove (default: ork)
#   --purge           also delete the data, the vault key and a HOME kept inside the data folder
#   --yes             do not ask for confirmation
set -euo pipefail

INSTANCE="ork"
PURGE=0
YES=0

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --instance) INSTANCE="${2:?}"; shift 2 ;;
    --purge) PURGE=1; shift ;;
    --yes|-y) YES=1; shift ;;
    -h|--help) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) die "unknown option: $1" ;;
  esac
done

[ "$(id -u)" = 0 ] || die "run as root (sudo ./uninstall.sh …)"
[[ "$INSTANCE" =~ ^[a-z][a-z0-9-]{0,30}$ ]] || die "invalid --instance"

UNIT_FILE="/etc/systemd/system/${INSTANCE}.service"
KB_UNIT_FILE="/etc/systemd/system/${INSTANCE}-kb.service"
KEY_DIR="/etc/${INSTANCE}"
SVC_USER="$INSTANCE"
HARNESS_USER="${INSTANCE}-harness"
SEAT_USER="${INSTANCE}-seat"
USER_MODE=0
# User mode (install.sh without --run-as-root): Ork's units are user units of $SVC_USER.
if [ ! -f "$UNIT_FILE" ] && id "$SVC_USER" >/dev/null 2>&1; then
  SVC_HOME="$(getent passwd "$SVC_USER" | cut -d: -f6)"
  if [ -f "$SVC_HOME/.config/systemd/user/${INSTANCE}.service" ]; then
    USER_MODE=1
    UNIT_FILE="$SVC_HOME/.config/systemd/user/${INSTANCE}.service"
    KB_UNIT_FILE="$SVC_HOME/.config/systemd/user/${INSTANCE}-kb.service"
  fi
fi
HARNESS_HOME=""
id "$HARNESS_USER" >/dev/null 2>&1 && HARNESS_HOME="$(getent passwd "$HARNESS_USER" | cut -d: -f6)"

# Read the folders from the unit before it is removed.
unit_env() { sed -n "s/^Environment=\"\{0,1\}$1=\([^\"]*\)\"\{0,1\}$/\1/p" "$UNIT_FILE" | head -1; }
CODE_DIR=""; ORK_HOME=""; HOME_DIR=""
if [ -f "$UNIT_FILE" ]; then
  CODE_DIR="$(sed -n 's/^WorkingDirectory=//p' "$UNIT_FILE" | head -1)"
  ORK_HOME="$(unit_env ORK_HOME)"; ORK_HOME="${ORK_HOME:-$CODE_DIR}"
  HOME_DIR="$(unit_env HOME)"
  grep -q "server.py" "$UNIT_FILE" || die "$UNIT_FILE does not look like an Ork unit: not touching it"
else
  warn "$UNIT_FILE not found: removing what is left of '$INSTANCE'"
fi

echo "This removes the Ork installation '$INSTANCE':"
echo "  - services ${INSTANCE}, ${INSTANCE}-kb and the open chats"
echo "  - the nginx site written by install.sh, if any"
if [ "$PURGE" = 1 ]; then
  echo "  - DATA in ${ORK_HOME:-?}: ork.db, uploads/, seats/, pools/, knowledgebase/, logs/, prompts.local/, .ssh/, .ork-backup/"
  echo "  - the vault key folder $KEY_DIR"
  [ "$USER_MODE" = 1 ] && echo "  - the users $SVC_USER and $HARNESS_USER with their HOMEs (${SVC_HOME:-?}, ${HARNESS_HOME:-?}): harness logins included"
  case "$HOME_DIR" in "$ORK_HOME"/*) echo "  - HOME $HOME_DIR (it is inside the data folder)" ;; esac
else
  echo "  (data kept: use --purge to delete it)"
fi
if [ "$YES" != 1 ]; then
  read -r -p "Continue? [y/N] " answer
  [[ "$answer" =~ ^[Yy] ]] || { echo "Nothing done."; exit 0; }
fi

# ---------- services ----------

if [ "$USER_MODE" = 1 ]; then
  for u in "$SVC_USER" "$HARNESS_USER"; do
    id "$u" >/dev/null 2>&1 || continue
    uid="$(id -u "$u")"
    say "Stopping the units and processes of $u (chats, apps, Ork)"
    runuser -u "$u" -- env XDG_RUNTIME_DIR="/run/user/$uid" systemctl --user disable --now \
      "$INSTANCE" "${INSTANCE}-kb" --quiet 2>/dev/null || true
    loginctl disable-linger "$u" 2>/dev/null || true
    loginctl terminate-user "$u" 2>/dev/null || true
    systemctl stop "user@$uid.service" 2>/dev/null || true
  done
  rm -f "/etc/sudoers.d/ork-${INSTANCE}"
  # the root helper of "run as root" projects (the binary goes with the last instance)
  rm -f "/etc/ork-root-chat/${INSTANCE}.conf" "/etc/ork-root-chat/${INSTANCE}.tmux.conf"
  ls /etc/ork-root-chat/*.conf >/dev/null 2>&1 || rm -rf /etc/ork-root-chat /usr/local/sbin/ork-root-chat
  command -v tmux >/dev/null && tmux -S "/run/${INSTANCE}-rootchat/tmux.sock" kill-server 2>/dev/null || true
  # pool seats: the seat user's processes, its helper and settings, the loopback firewall table
  if id "$SEAT_USER" >/dev/null 2>&1; then
    pkill -TERM -u "$SEAT_USER" 2>/dev/null || true
  fi
  rm -f "/etc/ork-seat-chat/${INSTANCE}.conf" "/etc/ork-seat-chat/${INSTANCE}.nft"
  ls /etc/ork-seat-chat/*.conf >/dev/null 2>&1 || rm -rf /etc/ork-seat-chat /usr/local/sbin/ork-seat-chat
  if [ -f "/etc/systemd/system/${INSTANCE}-seat-nft.service" ]; then
    systemctl disable --now "${INSTANCE}-seat-nft.service" --quiet 2>/dev/null || true
    rm -f "/etc/systemd/system/${INSTANCE}-seat-nft.service"
    systemctl daemon-reload
  fi
  command -v nft >/dev/null && nft delete table inet "ork_${INSTANCE//-/_}_seat" 2>/dev/null || true
  for f in /etc/cron.deny /etc/at.deny; do
    [ -f "$f" ] && sed -i "/^${SEAT_USER}\$/d" "$f"
  done
  # the backup share line written by install.sh --backup-mount
  mark="# ork-backup:${INSTANCE} (written by install.sh)"
  if grep -qxF "$mark" /etc/fstab 2>/dev/null; then
    say "Removing the backup share from /etc/fstab"
    umount "/mnt/${INSTANCE}-backup" 2>/dev/null || true
    cp -p /etc/fstab "/etc/fstab.ork-$(date +%Y%m%d%H%M%S)"
    sed -i "\|^${mark}\$|,+1d" /etc/fstab
    rmdir "/mnt/${INSTANCE}-backup" 2>/dev/null || true
    systemctl daemon-reload
  fi
fi

for unit in "$INSTANCE" "${INSTANCE}-kb"; do
  if systemctl list-unit-files --no-legend "${unit}.service" 2>/dev/null | grep -q .; then
    say "Stopping $unit"
    systemctl disable --now "$unit" --quiet 2>/dev/null || true
  fi
done
rm -f "$UNIT_FILE" "$KB_UNIT_FILE"

# Transient units started by Ork: chats, tmux server, ssh agent, sync daemon, installs.
for pattern in "${INSTANCE}-chat-*" "${INSTANCE}-tmux-*" "${INSTANCE}-ssh-agent-*" \
               "${INSTANCE}-mutagen*" "${INSTANCE}-harness-*"; do
  systemctl list-units --all --plain --no-legend "$pattern" 2>/dev/null | awk '{print $1}' | while read -r u; do
    [ -n "$u" ] || continue
    say "Stopping $u"
    systemctl stop "$u" 2>/dev/null || true
  done
done
command -v tmux >/dev/null && tmux -L "$INSTANCE" kill-server 2>/dev/null || true
systemctl daemon-reload
systemctl reset-failed 2>/dev/null || true

# ---------- nginx ----------

MARK="Managed by Ork install.sh (instance $INSTANCE)"
removed=0
for f in "/etc/nginx/sites-available/${INSTANCE}.conf" "/etc/nginx/conf.d/${INSTANCE}.conf"; do
  if [ -f "$f" ] && grep -qF "$MARK" "$f"; then
    say "Removing nginx site $f"
    rm -f "$f" "/etc/nginx/sites-enabled/${INSTANCE}.conf"
    removed=1
  fi
done
if [ "$removed" = 1 ] && command -v nginx >/dev/null; then
  if nginx -t 2>/dev/null; then
    systemctl reload nginx
  else
    warn "nginx -t fails after removing the site: check the nginx configuration"
  fi
  echo "   (the Let's Encrypt certificate is left in place: certbot delete --cert-name <domain> removes it)"
fi

# ---------- data ----------

if [ "$PURGE" = 1 ]; then
  if [ -n "$ORK_HOME" ] && [ -d "$ORK_HOME" ]; then
    say "Deleting the data in $ORK_HOME"
    for item in ork.db ork.db-journal ork.db-wal ork.db-shm uploads seats pools knowledgebase logs prompts.local .ssh .ork-backup run install.conf; do
      rm -rf "${ORK_HOME:?}/$item"
    done
  fi
  case "$HOME_DIR" in
    "$ORK_HOME"/*) say "Deleting HOME $HOME_DIR"; rm -rf "${HOME_DIR:?}" ;;
    "") ;;
    *) [ "$USER_MODE" = 1 ] || echo "   HOME $HOME_DIR is outside the data folder: kept" ;;
  esac
  if [ -d "$KEY_DIR" ]; then
    say "Deleting $KEY_DIR"
    rm -rf "${KEY_DIR:?}"
  fi
  if [ "$USER_MODE" = 1 ]; then
    # Ork's user first: it is a member of the harness user's group, which userdel would keep
    for u in "$SVC_USER" "$HARNESS_USER" "$SEAT_USER"; do
      if id "$u" >/dev/null 2>&1; then
        say "Deleting user $u and its HOME"
        pkill -KILL -u "$u" 2>/dev/null || true
        userdel -r "$u" 2>/dev/null || userdel "$u" 2>/dev/null || warn "userdel $u failed"
      fi
    done
    for g in "$SVC_USER" "$HARNESS_USER" "$SEAT_USER"; do
      getent group "$g" >/dev/null && groupdel "$g" 2>/dev/null || true
    done
  fi
elif [ "$USER_MODE" = 1 ]; then
  echo "   (users $SVC_USER, $HARNESS_USER and $SEAT_USER kept with their HOMEs: --purge deletes them)"
fi

say "Ork '$INSTANCE' removed${CODE_DIR:+ (the code in $CODE_DIR is still there)}"
