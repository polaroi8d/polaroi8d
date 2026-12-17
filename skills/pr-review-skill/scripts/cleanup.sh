#!/usr/bin/env bash
# Usage: cleanup.sh <workdir>  — removes the PR checkout (worktree or clone) and the workdir.
set -euo pipefail
wd="${1:?usage: cleanup.sh <workdir>}"
case "$wd" in /tmp/pr-review/?*) ;; *) echo "ERROR: refusing to clean $wd" >&2; exit 1 ;; esac
if [[ -f "$wd/src/.git" ]]; then
  common=$(git -C "$wd/src" rev-parse --path-format=absolute --git-common-dir)
  git --git-dir="$common" worktree remove --force "$wd/src" || true
  git --git-dir="$common" worktree prune || true
fi
rm -rf "$wd"
echo "removed $wd"
