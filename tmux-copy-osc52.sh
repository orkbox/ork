#!/bin/bash
# Read the selection from stdin and emit an OSC 52 sequence to the system
# clipboard via xterm.js. We wrap the OSC 52 inside tmux's DCS passthrough
# (ESC P tmux ; ... ESC \) so tmux forwards the inner sequence to the
# parent terminal verbatim regardless of its set-clipboard setting.
#
# Requires: `set -g allow-passthrough on` in tmux.conf.
#
# Usage: tmux-copy-osc52.sh <pane-tty>
set -u
tty="${1:?missing pane tty}"
data=$(cat)
b64=$(printf '%s' "$data" | base64 -w0)
{
  echo "---- $(date -Iseconds) ----"
  echo "tty=$tty data_len=${#data} b64_len=${#b64}"
  echo "preview: ${data:0:80}"
} >> /tmp/ork-clipboard.log 2>&1
# DCS passthrough: ESC P tmux ; <inner with each ESC doubled> ESC \
# Inner is the OSC 52 sequence:  ESC ] 52 ; c ; <b64> ESC \
printf '\ePtmux;\e\e]52;c;%s\e\e\\\e\\' "$b64" > "$tty" 2>>/tmp/ork-clipboard.log
echo "write rc=$?" >> /tmp/ork-clipboard.log
