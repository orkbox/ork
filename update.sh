#!/usr/bin/env bash
# Update Ork to the latest release, with the options install.sh saved in install.conf.
#
#   sudo ./update.sh            update to the newest release (asks first)
#   sudo ./update.sh --check    only show the installed and the newest release
#   sudo ./update.sh --to vX.Y.Z  a given release (also older: a downgrade)
#
# Releases are git tags vX.Y.Z. The folder is moved to the tag, install.sh runs again
# (without touching system packages), and Ork must answer afterwards; otherwise the previous
# version is put back. Chats keep running during the restart.
#
# When Ork runs without root (user mode) this script runs as Ork's user (sudo is not needed:
# run as root it switches to that user) and only refreshes Ork's units. A release that needs
# root again (new users, sudoers rules…) is refused with: run sudo ./install.sh.
#
# Options:
#   --check           show the versions, change nothing
#   --to TAG          release to install (default: the newest)
#   --yes             no question
#   -h, --help        this text
set -euo pipefail

# Everything is in main(): bash reads the whole function before running it, so the checkout
# below can replace this file while it runs.
main() {
  local REPO CONF CHECK=0 TO="" YES=0 ARGS=("$@")
  REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  CONF="$REPO/install.conf"

  while [ $# -gt 0 ]; do
    case "$1" in
      --check) CHECK=1; shift ;;
      --to) TO="${2:?}"; shift 2 ;;
      --yes|-y) YES=1; shift ;;
      -h|--help) sed -n '2,/^set -e/{/^#/p}' "$0" | sed 's/^# \{0,1\}//'; return 0 ;;
      *) warn "unknown option: $1"; return 1 ;;
    esac
  done

  [ -f "$CONF" ] || die "$CONF is missing: run install.sh once, it saves its options there"
  [ -d "$REPO/.git" ] || die "$REPO is not a git clone"
  local MODE
  MODE="$(sed -n 's/^RUN_MODE=//p' "$CONF" | head -1)"
  if [ "${MODE:-root}" = user ]; then
    local svc
    svc="$(sed -n 's/^INSTANCE=//p' "$CONF" | head -1)"
    if [ "$(id -u)" = 0 ]; then      # run as root by hand: continue as Ork's user
      exec runuser -u "$svc" -- env HOME="$(getent passwd "$svc" | cut -d: -f6)" \
        XDG_RUNTIME_DIR="/run/user/$(id -u "$svc")" "$REPO/update.sh" "${ARGS[@]}"
    fi
    [ "$(id -un)" = "$svc" ] || die "run as $svc or root"
  else
    [ "$(id -u)" = 0 ] || die "run as root (sudo $0)"
  fi
  # shellcheck source=/dev/null
  . "$CONF"
  : "${INSTANCE:?install.conf without INSTANCE}"
  cd "$REPO"

  local current latest target
  current="$(cat VERSION 2>/dev/null || echo "")"
  say "Looking for releases"
  git_remote fetch --quiet --tags --force origin || die "cannot read the repository (git fetch failed)"
  latest="$(git tag -l 'v*' | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1 || true)"
  echo "   Installed    ${current:-unknown}"
  echo "   Newest       ${latest:-none}"
  [ "$CHECK" = 1 ] && return 0

  # From here the output also goes to logs/update.log (one run per file), for Settings → Updates.
  mkdir -p "$REPO/logs"
  exec > >(tee "$REPO/logs/update.log") 2>&1
  TEE_PID=$!
  # Let tee finish before the script ends: systemd stops the whole unit when it exits.
  trap 'exec >&- 2>&-; wait "$TEE_PID" 2>/dev/null || true' EXIT

  target="${TO:-$latest}"
  [ -n "$target" ] || die "the repository has no releases (tags vX.Y.Z)"
  git rev-parse -q --verify "refs/tags/$target" >/dev/null || die "no release $target"
  if [ -z "$TO" ] && [ -n "$current" ]; then
    if [ "v${current#v}" = "$target" ]; then say "Already at $target"; return 0; fi
    if [ "$(printf '%s\n%s\n' "v${current#v}" "$target" | sort -V | tail -1)" != "$target" ]; then
      say "Installed ${current} is newer than the newest release $target: nothing to do"; return 0
    fi
  fi
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    die "$REPO has local changes (git status): commit or discard them first"
  fi
  if [ "$YES" != 1 ]; then
    read -r -p "Update Ork '$INSTANCE' from ${current:-unknown} to $target? Ork restarts, chats keep running. [y/N] " a
    [[ "$a" =~ ^[yY] ]] || { say "Nothing changed"; return 0; }
  fi

  local prev args
  prev="$(git rev-parse HEAD)"
  if [ "${RUN_MODE:-root}" = user ]; then
    args=(--refresh)                 # Ork's units with the saved options, as Ork's user
  else
    args=(--instance "$INSTANCE" --port "$PORT" --kb-port "$KB_PORT" --home "$HOME_DIR"
          --admin "$ADMIN" --no-packages --yes --run-as-root)
    [ -n "${DOMAIN:-}" ] && args+=(--domain "$DOMAIN")
    [ -n "${EMAIL:-}" ] && args+=(--email "$EMAIL")
    [ "${NO_NGINX:-0}" = 1 ] && args+=(--no-nginx)
    [ "${NO_WEB_UI:-0}" = 1 ] && args+=(--no-web-ui)
    [ -n "${UPDATE_CREDENTIAL:-}" ] && args+=(--update-credential "$UPDATE_CREDENTIAL")
  fi

  last "running" "$current" "${target#v}" ""
  say "Updating to $target"
  git -c advice.detachedHead=false checkout -q "refs/tags/$target"
  if [ "${RUN_MODE:-root}" = user ]; then
    local need
    need="$(sed -n 's/^BOOTSTRAP_VERSION=//p' "$REPO/install.sh" | head -1)"
    if [ "${need:-1}" -gt "${BOOTSTRAP_VERSION:-1}" ]; then
      git -c advice.detachedHead=false checkout -q "$prev"
      last "failed" "$current" "${target#v}" "this release needs root once: run sudo ./install.sh after git checkout $target"
      die "$target needs root once (new system setup): run: git checkout $target && sudo ./install.sh"
    fi
  fi
  if "$REPO/install.sh" "${args[@]}"; then
    last "ok" "$current" "${target#v}" ""
    say "Ork '$INSTANCE' updated to $target"
    return 0
  fi

  warn "the update failed: going back to ${current:-the previous version} ($prev)"
  git -c advice.detachedHead=false checkout -q "$prev"
  if "$REPO/install.sh" "${args[@]}"; then
    last "rolled_back" "$current" "${target#v}" "install.sh failed with $target; previous version restored"
  else
    last "failed" "$current" "${target#v}" "install.sh failed, also after going back to $prev"
  fi
  return 1
}

say()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

# git with the vault entry install.conf names (UPDATE_CREDENTIAL), for a private repository
git_remote() {
  if [ -z "${UPDATE_CREDENTIAL:-}" ]; then GIT_TERMINAL_PROMPT=0 git "$@"; return; fi
  local token
  token="$(ORK_INSTANCE="$INSTANCE" ORK_HOME="$REPO" ORK_VAULT_KEY="/etc/$INSTANCE/vault.key" \
           python3 "$REPO/vault.py" --admin get "$UPDATE_CREDENTIAL")" || die "vault entry $UPDATE_CREDENTIAL not readable"
  ORK_GIT_TOKEN="$token" GIT_TERMINAL_PROMPT=0 git -c credential.helper= \
    -c 'credential.helper=!f() { echo username=oauth2; echo "password=$ORK_GIT_TOKEN"; }; f' "$@"
}

# last STATE FROM TO MESSAGE: result for Ork's Settings → Updates (logs/update-last.json)
last() {
  local msg="${4//\"/\'}"
  printf '{"state": "%s", "from": "%s", "to": "%s", "at": %s, "message": "%s"}\n' \
    "$1" "$2" "$3" "$(date +%s)" "$msg" > "$REPO/logs/update-last.json"
}

main "$@"
exit $?
