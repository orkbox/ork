#!/usr/bin/env bash
# The checks CI runs, runnable locally (pip install -r requirements-dev.txt first):
#   tools/test.sh            lint + unit tests (fast, no network, no root)
#   tools/test.sh lint       python compile, ruff, node --check of the browser scripts, shellcheck
#   tools/test.sh unit       pytest tests/unit
#   tools/test.sh e2e DIR    the end-to-end scripts (two Ork instances on loopback; needs tmux, git;
#                            ports 19840-19870; DIR = a short scratch folder)
set -euo pipefail
cd "$(dirname "$0")/.."
what="${1:-all}"

lint() {
  echo "== no agent notes or memory in the tree"
  if git ls-files | grep -iE '(^|/)(CLAUDE|AGENTS|GEMINI)\.md$|(^|/)\.(claude|codex|cursor)/|\.draft\.md$|(^|/)memory/'; then
    echo "agent notes/memory are tracked (above): remove them from git" >&2; exit 1
  fi
  echo "== python compile"
  git ls-files '*.py' | xargs python3 -m py_compile
  echo "== ruff"
  ruff check .
  if command -v node >/dev/null; then
    echo "== node --check"
    git ls-files 'assets/*.js' | while read -r f; do node --check "$f"; done
  else
    echo "(node not found: browser scripts not checked)"
  fi
  echo "== shellcheck"
  local scripts
  mapfile -t scripts < <(git ls-files '*.sh')
  shellcheck -S warning "${scripts[@]}" ork-root-chat ork-seat-chat
}

unit() {
  echo "== unit tests"
  python3 -m pytest tests/unit -q
}

e2e() {
  local dir="${1:?usage: tools/test.sh e2e SCRATCH_DIR}"
  mkdir -p "$dir"
  python3 tests/pools_e2e.py "$dir/p"
  python3 tests/pools_lifecycle_e2e.py "$dir/l"
  python3 tests/team_provision_e2e.py "$dir/t"
}

case "$what" in
  all) lint; unit ;;
  lint) lint ;;
  unit) unit ;;
  e2e) shift; e2e "$@" ;;
  *) echo "usage: tools/test.sh [all|lint|unit|e2e DIR]" >&2; exit 2 ;;
esac
