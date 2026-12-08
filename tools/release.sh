#!/usr/bin/env bash
# Make a release: write VERSION, commit it, tag vX.Y.Z (annotated). Push is up to you:
#   tools/release.sh 0.2.0 && git push origin main v0.2.0
# Installations see the new tag at their next check and offer the update.
set -euo pipefail
v="${1:?usage: tools/release.sh X.Y.Z}"
v="${v#v}"
[[ "$v" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "version must be X.Y.Z" >&2; exit 1; }
cd "$(dirname "$0")/.."
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "commit or discard local changes first" >&2; exit 1; }
git rev-parse -q --verify "refs/tags/v$v" >/dev/null && { echo "v$v already exists" >&2; exit 1; }
if [ "$(cat VERSION 2>/dev/null)" != "$v" ]; then   # already set: tag the current commit
  echo "$v" > VERSION
  git add VERSION
  git commit -q -m "Release v$v"
fi
git tag -a "v$v" -m "Ork $v"
echo "Tagged v$v. Publish it with: git push origin HEAD v$v"
