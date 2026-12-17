#!/usr/bin/env bash
# Usage: fetch_pr.sh <github-pr-url>
# Fetches PR metadata, diff, existing comments and a PR-head checkout into /tmp/pr-review/<owner>-<repo>-<n>.
set -euo pipefail

url="${1:?usage: fetch_pr.sh <github-pr-url>}"
if [[ ! "$url" =~ github\.com/([^/]+)/([^/]+)/pull/([0-9]+) ]]; then
  echo "ERROR: not a GitHub PR URL: $url" >&2; exit 1
fi
owner="${BASH_REMATCH[1]}"; repo="${BASH_REMATCH[2]}"; num="${BASH_REMATCH[3]}"
R="$owner/$repo"
WORKDIR="/tmp/pr-review/${owner}-${repo}-${num}"
here="$(cd "$(dirname "$0")" && pwd)"
caller_dir="$PWD"

[[ -d "$WORKDIR" ]] && bash "$here/cleanup.sh" "$WORKDIR" >/dev/null
mkdir -p "$WORKDIR"
trap 'echo "ERROR: fetch failed; cleaning $WORKDIR" >&2; cd /; bash "$here/cleanup.sh" "$WORKDIR" >/dev/null 2>&1' ERR
cd "$WORKDIR"

gh pr view "$num" -R "$R" --json \
  number,url,title,body,author,state,isDraft,baseRefName,headRefName,headRefOid,baseRefOid,isCrossRepository,headRepositoryOwner,additions,deletions,changedFiles,files,labels,commits,closingIssuesReferences \
  > pr.json

head_sha=$(jq -r .headRefOid pr.json)
base_ref=$(jq -r .baseRefName pr.json)
author=$(jq -r .author.login pr.json)

# Existing discussion, so the review does not repeat it.
{
  gh api --paginate "repos/$R/pulls/$num/comments" --jq '.[] | {kind:"inline", user:.user.login, path, line, body}'
  gh api --paginate "repos/$R/issues/$num/comments" --jq '.[] | {kind:"conversation", user:.user.login, body}'
  gh api --paginate "repos/$R/pulls/$num/reviews" --jq '.[] | select(.body != "") | {kind:"review", user:.user.login, state, body}'
} | jq -s . > existing_comments.json

# Checkout: reuse a local clone of the same repo as a worktree when we are inside one, else a partial clone.
local_repo=""
if top=$(git -C "$caller_dir" rev-parse --show-toplevel 2>/dev/null); then
  remote=$(git -C "$top" remote -v | grep -iE "github\.com[:/]$owner/$repo(\.git)?[[:space:]]" | head -1 | awk '{print $1}' || true)
  if [[ -n "$remote" ]]; then local_repo="$top"; fi
fi

if [[ -n "$local_repo" ]]; then
  git -C "$local_repo" fetch -q "$remote" "pull/$num/head" "$base_ref"
  git -C "$local_repo" worktree add -q --detach "$WORKDIR/src" "$head_sha"
  echo "CHECKOUT=worktree of $local_repo"
else
  gh repo clone "$R" "$WORKDIR/src" -- -q --filter=blob:none --no-checkout
  git -C "$WORKDIR/src" fetch -q origin "pull/$num/head" "$base_ref"
  git -C "$WORKDIR/src" -c advice.detachedHead=false checkout -q "$head_sha"
  echo "CHECKOUT=clone"
fi

# Diff: GitHub's diff, falling back to a local merge-base diff for very large PRs.
if ! gh pr diff "$num" -R "$R" > pr.diff 2>/dev/null || [[ ! -s pr.diff ]]; then
  base_sha=$(jq -r .baseRefOid pr.json)
  git -C "$WORKDIR/src" diff "$(git -C "$WORKDIR/src" merge-base "$base_sha" "$head_sha")" "$head_sha" > pr.diff
  echo "DIFF=local (gh pr diff failed or was too large)"
fi

# Trust signals for running code.
is_fork=$(jq -r .isCrossRepository pr.json)
if gh api "repos/$R/collaborators/$author" --silent >/dev/null 2>&1; then collab=true; else collab=false; fi

# Candidate Linear IDs from title, body, branch and comments (Linear validates them later).
{
  jq -r '.title, .body, (.headRefName | ascii_upcase)' pr.json
  jq -r '.[].body' existing_comments.json
} | grep -oE '\b[A-Z][A-Z0-9]{1,9}-[0-9]+\b' \
  | grep -vE '^(UTF|SHA|ISO|RFC|CVE|HTTP|TLS|SSL|ES|ECMA|GPT)-' \
  | sort -u > linear_ids.txt || true

cat > meta.env <<EOF
WORKDIR=$WORKDIR
OWNER=$owner
REPO=$repo
NUMBER=$num
HEAD_SHA=$head_sha
IS_FORK=$is_fork
AUTHOR=$author
AUTHOR_IS_COLLABORATOR=$collab
EOF

echo "WORKDIR=$WORKDIR"
echo "PR=$(jq -r '"\(.title) (+\(.additions)/-\(.deletions), \(.changedFiles) files)"' pr.json)"
echo "IS_FORK=$is_fork AUTHOR_IS_COLLABORATOR=$collab"
echo "LINEAR_IDS=$(paste -sd, linear_ids.txt)"
