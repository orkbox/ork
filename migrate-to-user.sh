#!/usr/bin/env bash
# Move an installation that runs as root to the two-user model (Ork without root).
#
#   sudo ./migrate-to-user.sh [--instance NAME] [--yes]     migrate
#   sudo ./migrate-to-user.sh --rollback [--instance NAME]  put the root installation back
#
# What it does:
#   1. Saves what it changes in <folder>/.migrate-backup/<time>/ (units, install.conf, the
#      list of app units), for --rollback.
#   2. Stops Ork, its knowledgebase and the chats (they can be resumed afterwards).
#   3. Copies the harness logins and settings (Claude Code, pi, Codex, opencode, Grok, Hermes,
#      Ork's runtimes) from the old HOME into the harness user's HOME. The originals stay
#      (--move moves them instead: for a big HOME on a full disk; --rollback moves them back).
#   4. Runs install.sh in user mode with the saved options: users, permissions, sudoers rule,
#      user units, start.
#   5. Turns the project apps (system units written by appctl.py) into units of the harness
#      user and starts them.
# Not moved: remote hosts (not available without root yet). Projects that need root (docker,
# apt, sudo) will stop working: check them before migrating.
#
# Options:
#   --instance NAME   the installation (default: the one in install.conf, else "ork")
#   --rollback        undo the last migration of this folder
#   --move            move the harness data instead of copying it (same filesystem: instant;
#                     ~/.local/bin is always copied, it may hold the old user's own tools)
#   --keep-app NAME   leave this app as a root system unit (e.g. one that needs root's ssh keys);
#                     repeat for several
#   --yes             no question
#
# Run it from a shell on the host, not from an Ork chat: the chats are stopped.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTANCE="" ROLLBACK=0 YES=0 MOVE=0 KEEP=""
while [ $# -gt 0 ]; do
  case "$1" in
    --instance) INSTANCE="${2:?}"; shift 2 ;;
    --rollback) ROLLBACK=1; shift ;;
    --move) MOVE=1; shift ;;
    --keep-app) KEEP="$KEEP ${2%.service}.service"; shift 2 ;;
    --yes|-y) YES=1; shift ;;
    -h|--help) sed -n '2,/^set -e/{/^#/p}' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 1 ;;
  esac
done

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "run as root"
if [ -z "$INSTANCE" ] && [ -f "$REPO/install.conf" ]; then
  INSTANCE="$(sed -n 's/^INSTANCE=//p' "$REPO/install.conf" | head -1)"
fi
INSTANCE="${INSTANCE:-ork}"
SVC_USER="$INSTANCE"
HARNESS_USER="${INSTANCE}-harness"
SYS_UNIT="/etc/systemd/system/${INSTANCE}.service"
SYS_KB="/etc/systemd/system/${INSTANCE}-kb.service"
BK_ROOT="$REPO/.migrate-backup"

# Harness data in a HOME (relative paths), copied to the harness user's HOME.
HARNESS_PATHS=(.claude .claude.json .local/bin .local/share/claude .local/share/ork-runtimes .pi
               .codex .config/opencode .local/share/opencode .grok .hermes)

# app units of this installation: system units with appctl's "# ork-app:" header
app_units() {
  grep -l '^# ork-app: ' /etc/systemd/system/*.service 2>/dev/null | while read -r f; do
    python3 - "$f" "$INSTANCE" <<'EOF' && basename "$f"
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("# ork-app: "):
        m = json.loads(line[len("# ork-app: "):])
        ok = m.get("instance", "ork") == sys.argv[2] and m.get("ork") != "knowledgebase"
        sys.exit(0 if ok else 1)
sys.exit(1)
EOF
  done
  return 0
}

as_user() {   # as_user USER CMD…: with that user's systemd manager reachable
  local u="$1"; shift
  runuser -u "$u" -- env HOME="$(getent passwd "$u" | cut -d: -f6)" XDG_RUNTIME_DIR="/run/user/$(id -u "$u")" \
    DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u "$u")/bus" "$@"
}

# ---------------------------------------------------------------- rollback
if [ "$ROLLBACK" = 1 ]; then
  BK="$(ls -d "$BK_ROOT"/*/ 2>/dev/null | sort | tail -1)"
  [ -n "$BK" ] || die "no migration backup in $BK_ROOT"
  BK="${BK%/}"
  say "Putting back the root installation from $BK"
  [ "$YES" = 1 ] || { read -r -p "Ork '$INSTANCE' restarts as root. Continue? [y/N] " a; [[ "$a" =~ ^[yY] ]] || exit 0; }
  for u in "$SVC_USER" "$HARNESS_USER"; do
    id "$u" >/dev/null 2>&1 || continue
    as_user "$u" systemctl --user stop "$INSTANCE" "${INSTANCE}-kb" 2>/dev/null || true
    for a in $(cat "$BK/apps" 2>/dev/null); do
      as_user "$u" systemctl --user disable --now "$a" 2>/dev/null || true
      rm -f "$(getent passwd "$u" | cut -d: -f6)/.config/systemd/user/$a"
    done
    rm -f "$(getent passwd "$u" | cut -d: -f6)/.config/systemd/user/${INSTANCE}.service" \
          "$(getent passwd "$u" | cut -d: -f6)/.config/systemd/user/${INSTANCE}-kb.service"
    loginctl disable-linger "$u" 2>/dev/null || true
    loginctl terminate-user "$u" 2>/dev/null || true
  done
  rm -f "/etc/sudoers.d/ork-${INSTANCE}"
  mark="# ork-backup:${INSTANCE} (written by install.sh)"
  if grep -qxF "$mark" /etc/fstab 2>/dev/null; then
    cp -p /etc/fstab "/etc/fstab.ork-$(date +%Y%m%d%H%M%S)"
    sed -i "\|^${mark}\$|,+1d" /etc/fstab
    systemctl daemon-reload
  fi
  say "Ownership back to root"
  KEY_DIR="/etc/${INSTANCE}"
  chown -R -h root:root "$REPO" "$KEY_DIR"
  [ -f "$BK/home_dir" ] && [ -d "$(cat "$BK/home_dir")" ] && chown -R -h root:root "$(cat "$BK/home_dir")"
  find "$REPO/uploads" -type d -exec chmod g-s {} + 2>/dev/null || true
  [ -f "$BK/install.conf" ] && install -m 600 "$BK/install.conf" "$REPO/install.conf"
  if [ -f "$BK/moved" ]; then          # --move: the harness data goes back to the old HOME
    OLD_HOME="$(cat "$BK/home_dir")"
    H_HOME="$(getent passwd "$HARNESS_USER" | cut -d: -f6)"
    while read -r rel; do
      [ -n "$rel" ] && [ -e "$H_HOME/$rel" ] || continue
      mkdir -p "$(dirname "$OLD_HOME/$rel")"
      rm -rf "${OLD_HOME:?}/$rel"
      mv "$H_HOME/$rel" "$OLD_HOME/$rel"
      chown -R -h root:root "$OLD_HOME/$rel"
      find "$OLD_HOME/$rel" -type l 2>/dev/null | while read -r l; do
        t="$(readlink "$l")"; case "$t" in "$H_HOME"/*) ln -sfn "$OLD_HOME/${t#"$H_HOME"/}" "$l" ;; esac
      done
      printf '   moved back: %s\n' "$rel"
    done < "$BK/moved"
  fi
  for f in "$BK"/units/*.service; do
    [ -e "$f" ] && install -m 644 "$f" "/etc/systemd/system/$(basename "$f")"
  done
  systemctl daemon-reload
  systemctl enable --now "$INSTANCE" --quiet
  for a in $(cat "$BK/apps" 2>/dev/null); do
    st="$(awk -v a="$a" '$1 == a {print $2, $3}' "$BK/app-state" 2>/dev/null)"
    case "$st" in enabled*) systemctl enable "$a" --quiet || true ;; esac
    case "$st" in *" active") systemctl start "$a" || warn "app $a did not start" ;; esac
    [ -n "$st" ] || { systemctl enable --now "$a" --quiet || warn "app $a did not start"; }
  done
  [ -f "$SYS_KB" ] && systemctl enable --now "${INSTANCE}-kb" --quiet || true
  say "Ork '$INSTANCE' runs as root again. The users $SVC_USER and $HARNESS_USER are kept"
  echo "   (with what the chats saved in $(getent passwd "$HARNESS_USER" | cut -d: -f6 || echo '?')); remove them with userdel -r."
  exit 0
fi

# ---------------------------------------------------------------- migrate
[ -f "$SYS_UNIT" ] || die "$SYS_UNIT not found: '$INSTANCE' does not run as root (or is not installed)"
grep -q "WorkingDirectory=$REPO\$" "$SYS_UNIT" || die "$SYS_UNIT runs from another folder: run this script from that folder"
grep -q '^BOOTSTRAP_VERSION=' "$REPO/install.sh" || die "this code has no user mode: update it first"
unit_env() { sed -n "s/^Environment=\"\{0,1\}$1=\([^\"]*\)\"\{0,1\}$/\1/p" "$SYS_UNIT" | head -1; }
OLD_HOME="$(unit_env HOME)"; OLD_HOME="${OLD_HOME:-/root}"
PORT="$(unit_env ORK_PORT)"; PORT="${PORT:-8888}"
KB_PORT="$(unit_env ORK_KB_PORT)"; KB_PORT="${KB_PORT:-19700}"
NO_WEB_UI=0; [ -n "$(unit_env ORK_NO_WEB_UI)" ] && NO_WEB_UI=1
SVC_HOME="/var/lib/${INSTANCE}"
H_HOME="/var/lib/${HARNESS_USER}"
APPS=""
for a in $(app_units || true); do
  case " $KEEP " in *" $a "*) ;; *) APPS="$APPS $a" ;; esac
done
APPS="${APPS# }"

echo "Migrating Ork '$INSTANCE' ($REPO) to run without root:"
echo "  - Ork as $SVC_USER (HOME $SVC_HOME); chats, harnesses and apps as $HARNESS_USER (HOME $H_HOME)"
if [ "$MOVE" = 1 ]; then echo "  - harness logins MOVED from $OLD_HOME to $H_HOME (--rollback moves them back)"
else echo "  - harness logins copied from $OLD_HOME (the originals stay)"; fi
echo "  - running chats are closed (resume them afterwards)"
echo "  - apps moved to $HARNESS_USER: ${APPS:-none}"
[ -n "$KEEP" ] && echo "  - apps left as root:${KEEP}"
echo "  - undo with: sudo $REPO/migrate-to-user.sh --rollback"
if [ "$YES" != 1 ]; then
  read -r -p "Continue? [y/N] " a; [[ "$a" =~ ^[yY] ]] || { echo "Nothing done."; exit 0; }
fi

BK="$BK_ROOT/$(date +%Y%m%d-%H%M%S)"
say "Saving what changes in $BK"
mkdir -p "$BK/units"
chmod 700 "$BK_ROOT"
cp -p "$SYS_UNIT" "$BK/units/"
[ -f "$SYS_KB" ] && cp -p "$SYS_KB" "$BK/units/"
for a in $APPS; do
  cp -p "/etc/systemd/system/$a" "$BK/units/"
  # keep each app as it was: started or not, enabled at boot or not
  printf '%s %s %s\n' "$a" "$(systemctl is-enabled "$a" 2>/dev/null || true)" \
    "$(systemctl is-active "$a" 2>/dev/null || true)" >> "$BK/app-state"
done
echo "$APPS" | tr ' ' '\n' | grep . > "$BK/apps" || true
[ -f "$REPO/install.conf" ] && cp -p "$REPO/install.conf" "$BK/install.conf"
echo "$OLD_HOME" > "$BK/home_dir"

say "Stopping Ork, its knowledgebase, the chats and the apps"
systemctl stop "$INSTANCE" "${INSTANCE}-kb" 2>/dev/null || true
for a in $APPS; do systemctl stop "$a" || true; done
command -v tmux >/dev/null && tmux -L "$INSTANCE" kill-server 2>/dev/null || true
for pattern in "${INSTANCE}-chat-*" "${INSTANCE}-tmux-*" "${INSTANCE}-ssh-agent-*" "${INSTANCE}-mutagen*"; do
  systemctl list-units --all --plain --no-legend "$pattern" 2>/dev/null | awk '{print $1}' | \
    while read -r u; do [ -n "$u" ] && systemctl stop "$u" 2>/dev/null || true; done
done
systemctl disable "$INSTANCE" --quiet 2>/dev/null || true
systemctl disable "${INSTANCE}-kb" --quiet 2>/dev/null || true
rm -f "$SYS_UNIT" "$SYS_KB"
for a in $APPS; do systemctl disable "$a" --quiet 2>/dev/null || true; rm -f "/etc/systemd/system/$a"; done
systemctl daemon-reload

# the saved options, now for user mode
CONF="$REPO/install.conf"
if [ ! -f "$CONF" ]; then
  DOMAIN="$(grep -l "proxy_pass *http://127.0.0.1:$PORT;" /etc/nginx/sites-enabled/* 2>/dev/null | head -1 | \
            xargs -r sed -n 's/^ *server_name \([^; ]*\).*/\1/p' | head -1)"
  { echo "# Written by migrate-to-user.sh"; for v in INSTANCE PORT KB_PORT DOMAIN NO_WEB_UI; do printf '%s=%q\n' "$v" "${!v}"; done; } > "$CONF"
fi
python3 - "$CONF" "$SVC_HOME" "$H_HOME" <<'EOF'
import re, shlex, sys
path, svc_home, h_home = sys.argv[1:4]
lines = [l for l in open(path, encoding="utf-8").read().splitlines()
         if not re.match(r"^(RUN_MODE|HOME_DIR|HARNESS_HOME)=", l)]
lines += [f"RUN_MODE=user", f"HOME_DIR={shlex.quote(svc_home)}", f"HARNESS_HOME={shlex.quote(h_home)}"]
open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
EOF
chmod 600 "$CONF"
# shellcheck source=/dev/null
. "$CONF"

args=(--instance "$INSTANCE" --port "$PORT" --kb-port "$KB_PORT" --home "$SVC_HOME" --harness-home "$H_HOME"
      --no-packages --yes)
[ -n "${DOMAIN:-}" ] && args+=(--domain "$DOMAIN")
[ -n "${EMAIL:-}" ] && args+=(--email "$EMAIL")
[ -n "${ADMIN:-}" ] && args+=(--admin "$ADMIN")
[ "${NO_NGINX:-0}" = 1 ] && args+=(--no-nginx)
[ "${NO_WEB_UI:-0}" = 1 ] && args+=(--no-web-ui)
[ -n "${UPDATE_CREDENTIAL:-}" ] && args+=(--update-credential "$UPDATE_CREDENTIAL")

# Users first (install.sh creates them), so the harness data can be copied before Ork starts.
id "$HARNESS_USER" >/dev/null 2>&1 || { getent group "$HARNESS_USER" >/dev/null && \
  useradd --system --gid "$HARNESS_USER" --create-home --home-dir "$H_HOME" --shell /bin/bash "$HARNESS_USER" || \
  useradd --system --user-group --create-home --home-dir "$H_HOME" --shell /bin/bash "$HARNESS_USER"; }
say "$([ "$MOVE" = 1 ] && echo Moving || echo Copying) the harness logins and settings from $OLD_HOME to $H_HOME"
for rel in "${HARNESS_PATHS[@]}"; do
  if [ -e "$OLD_HOME/$rel" ]; then
    mkdir -p "$(dirname "$H_HOME/$rel")"
    if [ "$MOVE" = 1 ] && [ "$rel" != .local/bin ]; then
      rm -rf "${H_HOME:?}/$rel"
      mv "$OLD_HOME/$rel" "$H_HOME/$rel"
      echo "$rel" >> "$BK/moved"
    else
      cp -a "$OLD_HOME/$rel" "$(dirname "$H_HOME/$rel")/"
    fi
    printf '   %s\n' "$rel"
  fi
done
# absolute symlinks into the old HOME (Claude Code's ~/.local/bin/claude → …/versions/x)
find "$H_HOME" -type l 2>/dev/null | while read -r l; do
  t="$(readlink "$l")"
  case "$t" in "$OLD_HOME"/*) ln -sfn "$H_HOME/${t#"$OLD_HOME"/}" "$l" ;; esac
done
chown -R -h "$HARNESS_USER:$HARNESS_USER" "$H_HOME"
chmod 750 "$H_HOME"
# wrappers and configs that name the old HOME (e.g. ~/.local/bin/pi, Claude's settings)
grep -rlIF "$OLD_HOME/" "$H_HOME/.local/bin" "$H_HOME/.claude/settings.json" "$H_HOME/.claude.json" "$H_HOME/.pi" 2>/dev/null | \
  while read -r f; do sed -i "s#$OLD_HOME/#$H_HOME/#g" "$f"; done || true

say "Installing in user mode"
if ! "$REPO/install.sh" "${args[@]}"; then
  warn "install.sh failed: rolling back"
  "$REPO/migrate-to-user.sh" --rollback --yes --instance "$INSTANCE"
  exit 1
fi

if [ -n "$APPS" ]; then
  say "Moving the apps to $HARNESS_USER"
  UDIR="$H_HOME/.config/systemd/user"
  install -d -o "$HARNESS_USER" -g "$HARNESS_USER" "$H_HOME/.config" "$H_HOME/.config/systemd" "$UDIR"
  for a in $APPS; do
    python3 - "$BK/units/$a" "$UDIR/$a" "$OLD_HOME" "$H_HOME" "$REPO/uploads" <<'EOF'
import json, re, sys
src, dst, old_home, h_home, uploads = sys.argv[1:6]
text = open(src, encoding="utf-8").read()
meta = json.loads(next(l for l in text.splitlines() if l.startswith("# ork-app: "))[len("# ork-app: "):])
out = []
for line in text.splitlines():
    if re.match(r"^User=", line):
        continue                                   # a unit of the harness user's manager
    line = line.replace("WantedBy=multi-user.target", "WantedBy=default.target")
    if line.startswith(("Environment=HOME=", "Environment=PATH=")):
        line = line.replace(old_home, h_home)
    out.append(line)
    if line.startswith("WorkingDirectory=") and meta.get("project"):
        out.append(f"Environment=ORK_PROJECT_DIR={uploads}/{meta['project']}")
open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
EOF
    chown "$HARNESS_USER:$HARNESS_USER" "$UDIR/$a"
    as_user "$HARNESS_USER" systemctl --user daemon-reload
    st="$(awk -v a="$a" '$1 == a {print $2, $3}' "$BK/app-state")"
    ok=1
    case "$st" in enabled*) as_user "$HARNESS_USER" systemctl --user enable "$a" --quiet || ok=0 ;; esac
    case "$st" in *" active") as_user "$HARNESS_USER" systemctl --user start "$a" || ok=0 ;; esac
    if [ "$ok" = 1 ]; then
      printf '   %s: %s, %s (as before)\n' "$a" "$(as_user "$HARNESS_USER" systemctl --user is-enabled "$a" 2>&1)" \
        "$(as_user "$HARNESS_USER" systemctl --user is-active "$a" 2>&1)"
    else
      warn "app $a did not start: journalctl --user-unit=$a; logs in its project"
    fi
  done
fi

say "Ork '$INSTANCE' now runs as $SVC_USER; chats and apps as $HARNESS_USER"
echo "   Check Vault: entries must be assigned to the projects that use them."
echo "   Undo: sudo $REPO/migrate-to-user.sh --rollback"
