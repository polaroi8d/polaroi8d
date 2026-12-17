#!/usr/bin/env python3
"""Validate or post a PR review draft.

  review.py validate <workdir>/draft.json   # check every inline comment lands on a commentable diff line
  review.py post     <workdir>/draft.json   # validate, then create a PENDING review on GitHub

The workdir (draft.json's directory) must contain pr.diff and src/ from fetch_pr.sh.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
SUGGESTION = re.compile(r"```suggestion[^\n]*\n(.*?)```", re.S)


def parse_diff(text):
    """Return {path: {"RIGHT": {line: hunk_id}, "LEFT": {line: hunk_id}}}."""
    files, cur, hunk = {}, None, 0
    old = new = 0
    header, old_path = False, None
    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            cur, header, old_path = None, True, None
            continue
        if header and raw.startswith("--- "):
            p = raw[4:].strip()
            old_path = None if p == "/dev/null" else (p[2:] if p.startswith("a/") else p)
            continue
        if header and raw.startswith("+++ "):
            p = raw[4:].strip()
            key = old_path if p == "/dev/null" else (p[2:] if p.startswith("b/") else p)
            cur = files.setdefault(key, {"RIGHT": {}, "LEFT": {}})
            continue
        m = HUNK.match(raw)
        if m:
            old, new = int(m.group(1)), int(m.group(2))
            hunk += 1
            header = False
            continue
        if header or cur is None or raw.startswith("\\"):
            continue
        if raw.startswith("+"):
            cur["RIGHT"][new] = hunk; new += 1
        elif raw.startswith("-"):
            cur["LEFT"][old] = hunk; old += 1
        elif raw.startswith(" ") or raw == "":
            cur["RIGHT"][new] = hunk; cur["LEFT"][old] = hunk
            new += 1; old += 1
    return files


def validate(draft, workdir):
    files = parse_diff((workdir / "pr.diff").read_text(errors="replace"))
    errors, seen = [], set()
    for k in ("owner", "repo", "number", "commit_id", "body"):
        if not draft.get(k):
            errors.append(f"draft: missing '{k}'")
    for c in draft.get("comments", []):
        cid = c.get("id", "?")
        rng = f"{c['start_line']}-" if c.get("start_line") is not None else ""
        tag = f"#{cid} {c.get('path')}:{rng}{c.get('line')}"
        if cid in seen:
            errors.append(f"{tag}: duplicate id")
        seen.add(cid)
        side = c.get("side", "RIGHT")
        f = files.get(c.get("path"))
        if f is None:
            errors.append(f"{tag}: path not in diff (move to summary body)"); continue
        if not c.get("body", "").strip():
            errors.append(f"{tag}: empty body")
        line, start = c.get("line"), c.get("start_line")
        if line not in f[side]:
            errors.append(f"{tag}: line {line} ({side}) is not inside a diff hunk (pick a changed line or move to summary)"); continue
        if start is not None:
            if start >= line:
                errors.append(f"{tag}: start_line must be < line")
            elif f[side].get(start) != f[side][line]:
                errors.append(f"{tag}: start_line {start} and line {line} are not in the same hunk")
        sug = SUGGESTION.findall(c.get("body", ""))
        if sug:
            if side != "RIGHT":
                errors.append(f"{tag}: suggestion blocks only work on RIGHT side"); continue
            src = (workdir / "src" / c["path"])
            lines = src.read_text(errors="replace").splitlines() if src.exists() else []
            lo = start or line
            print(f"--- {tag} suggestion replaces these original lines:")
            for n in range(lo, line + 1):
                print(f"  {n:>5} | {lines[n - 1] if n - 1 < len(lines) else '<EOF>'}")
            print("  with:")
            for s in sug[0].rstrip("\n").split("\n"):
                print(f"        | {s}")
    if errors:
        print("INVALID:")
        for e in errors:
            print("  - " + e)
        return False
    print(f"OK: {len(draft.get('comments', []))} inline comment(s) valid")
    return True


def gh(*args, input=None):
    r = subprocess.run(["gh", *args], input=input, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"gh {' '.join(args[:2])} failed: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout


def post(draft, workdir):
    if not validate(draft, workdir):
        sys.exit("Fix the draft before posting.")
    R, n = f"{draft['owner']}/{draft['repo']}", draft["number"]
    head = json.loads(gh("api", f"repos/{R}/pulls/{n}"))["head"]["sha"]
    if head != draft["commit_id"]:
        sys.exit(f"PR head moved: reviewed {draft['commit_id'][:10]}, now {head[:10]}. Re-run the review or confirm posting against the old commit.")
    me = gh("api", "user", "--jq", ".login").strip()
    pending = gh("api", "--paginate", f"repos/{R}/pulls/{n}/reviews",
                 "--jq", f'.[] | select(.state=="PENDING" and .user.login=="{me}") | .html_url').strip()
    if pending:
        sys.exit(f"You already have a pending review on this PR: {pending}\nSubmit or delete it first (GitHub allows one).")
    comments = []
    for c in draft.get("comments", []):
        side = c.get("side", "RIGHT")
        out = {"path": c["path"], "line": c["line"], "side": side, "body": c["body"]}
        if c.get("start_line") is not None:
            out.update(start_line=c["start_line"], start_side=side)
        comments.append(out)
    payload = {"commit_id": draft["commit_id"], "body": draft["body"], "comments": comments}  # no "event" => PENDING
    res = json.loads(gh("api", "--method", "POST", f"repos/{R}/pulls/{n}/reviews", "--input", "-",
                        input=json.dumps(payload)))
    print(f"PENDING review created ({len(comments)} inline comment(s)): {res.get('html_url')}")


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("validate", "post"):
        sys.exit(__doc__)
    path = Path(sys.argv[2]).resolve()
    draft = json.loads(path.read_text())
    if sys.argv[1] == "validate":
        sys.exit(0 if validate(draft, path.parent) else 1)
    post(draft, path.parent)


if __name__ == "__main__":
    main()
