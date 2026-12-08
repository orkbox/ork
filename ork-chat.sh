#!/bin/bash
# Launches the chat of one Ork project with the project's harness (Claude Code, …).
# tmux runs it (see start_terminal and ensure_session in server.py) as:
#   ork-chat.sh <slug> <project-dir> [<launch-file>]
#
# The launch file (run/chats/<slug>.env, written by Ork before every start) holds the
# configuration and the launch commands, so the chat side never reads Ork's database (in
# user mode it cannot: chats run as the harness user). Without it they are computed here.
#
# - The harness runs in its own systemd scope with a memory limit, so a runaway
#   process started from a chat (ffmpeg, a model…) is killed inside that scope
#   instead of exhausting the host.
# - The commands come from the project's harness adapter (harness.py shell).
# - It resumes the project's last conversation, unless the UI asked for a new
#   chat by creating .ork/next-chat-new.
set -u
slug="$1"
pdir="$2"
launch="${3:-}"
ORK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ORK_CHAT_NEW="" ORK_CHAT_RESUME="" ORK_CHAT_ERROR=""
# Paths and memory limits come from config.py (Settings → Prompts → variables; automatic = share of RAM).
# ORK_CHAT_MEMORY_HIGH / ORK_CHAT_MEMORY_MAX in the environment still win.
if [ -n "$launch" ] && [ -r "$launch" ]; then
  # shellcheck source=/dev/null
  . "$launch"
else
  eval "$(python3 "$ORK_DIR/config.py" shell)"
fi

cd "$pdir" || exit 1
umask 002      # project files stay writable by Ork (same group) in user mode

if [ -z "${ORK_CHAT_SCOPE:-}" ]; then
  # tmux (built with systemd) moves every new pane into a scope of its own, asynchronously:
  # wait for that move first, or it would pull the chat back out of its memory-limited scope.
  for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
    grep -q 'tmux-spawn-' /proc/self/cgroup 2>/dev/null && break
    sleep 0.05
  done
  # shellcheck disable=SC2086
  exec ${ORK_SCOPE_RUN:-systemd-run} --scope --quiet --collect \
    --unit="${ORK_INSTANCE}-chat-${slug}-$(date +%s)" \
    -p MemoryHigh="$ORK_CHAT_MEMORY_HIGH" -p MemoryMax="$ORK_CHAT_MEMORY_MAX" \
    -- env ORK_CHAT_SCOPE=1 "$0" "$@"
fi

if [ -z "$launch" ] || [ ! -r "$launch" ]; then
  eval "$(python3 "$ORK_DIR/harness.py" shell "$slug" "$pdir")"
fi
# No API keys are passed here: each harness keeps its own login (the user logs in from the chat).
# A remote endpoint may be offline (a PC that is off, a busy GPU): wait for it first.
if [ -n "${ORK_CHAT_PREFLIGHT:-}" ]; then
  python3 "$ORK_DIR/harness.py" wait "$slug" || exit 0
fi
if [ -n "$ORK_CHAT_ERROR" ] || [ -z "$ORK_CHAT_NEW" ]; then
  echo "Ork: cannot start the chat of '$slug': ${ORK_CHAT_ERROR:-no launch command}"
  echo "Change the project's harness in its settings. Press Enter to close."
  read -r _
  exit 1
fi

# A root chat ("run as root") uses root's own harness installs (never the harness user's: a
# binary planted there would run as root). When root has none yet, install it here with the
# adapter's own recipe (as for the harness user), then start; the user logs in once.
# A pool seat's chat (ORK_SEAT_CHAT) likewise runs as the seat user with its own HOME, harness
# install and login (it never uses the harness user's): installed here on its first start.
if [ -n "${ORK_ROOT_CHAT:-}" ] || [ -n "${ORK_SEAT_CHAT:-}" ]; then
  who="root"; [ -n "${ORK_SEAT_CHAT:-}" ] && who="the pool seat user ($(id -un))"
  first="$(eval "set -- $ORK_CHAT_NEW"; echo "${1:-}")"
  if ! command -v "$first" >/dev/null 2>&1; then
    hid="${ORK_CHAT_HARNESS:-}"
    echo "Ork: this chat runs as $who, which has no $hid installed yet: installing it…"
    if recipe="$(python3 "$ORK_DIR/harness.py" recipe "$hid" install)" \
        && bash -c "set -euo pipefail
$recipe"; then
      export PATH="$HOME/.local/bin:$PATH"
      if [ -z "${ORK_SEAT_CHAT:-}" ]; then
        eval "$(python3 "$ORK_DIR/harness.py" shell "$slug" "$pdir")"
      fi
      first="$(eval "set -- $ORK_CHAT_NEW"; echo "${1:-}")"
    fi
    if ! command -v "$first" >/dev/null 2>&1; then
      echo
      echo "Ork: could not install $hid for $who. Install it in this shell, then reopen the chat."
      exec bash -l
    fi
    echo "Installed. Starting the chat (log in once if it asks)…"
  fi
  if [ -n "${ORK_SEAT_CHAT:-}" ]; then
    echo "Ork: pool seat chat. It uses its own login: sign in once here, with a separate account or an"
    echo "API key with a spending limit (the seat agent can read its own login)."
  fi
fi

# Remember that this harness has had a chat here: from now on the launcher may resume.
mkdir -p "$pdir/.ork" && touch "$pdir/.ork/chat-started-${ORK_CHAT_HARNESS:-x}"
flag="$pdir/.ork/next-chat-new"
if [ -e "$flag" ]; then
  rm -f "$flag"
  eval "exec $ORK_CHAT_NEW"
fi
if [ -n "$ORK_CHAT_RESUME" ]; then
  start=$(date +%s)
  eval "$ORK_CHAT_RESUME"
  rc=$?
  # A resume that exits at once with an error had nothing to resume: start fresh.
  if [ "$rc" -ne 0 ] && [ $(( $(date +%s) - start )) -lt 15 ]; then
    eval "exec $ORK_CHAT_NEW"
  fi
  exit "$rc"
fi
eval "exec $ORK_CHAT_NEW"
