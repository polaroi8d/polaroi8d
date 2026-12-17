---
name: pr-review
description: Deep review of a GitHub pull request from its URL - finds logic bugs, unhandled edge cases, error-handling gaps, simplifications and architecture/spec mismatches against the linked Linear ticket, verifies every finding, drafts exact inline comments with code proposals, and after approval posts them as a PENDING GitHub review at the exact lines. Use when the user gives a GitHub PR link and asks to review it, or types /pr-review <url>.
argument-hint: <github-pr-url>
---

# PR review

Review one GitHub PR for **architecture and logic**, not style. Every finding must be about behaviour: a wrong result, a crash, a missed requirement, lost data, or code that is clearly more complex than it needs to be. Never comment on formatting, naming or lint-level issues.

Nothing is posted to GitHub until the user approves the drafts in chat. When posting, create a **PENDING** review (no `event`). The user submits it in the GitHub UI.

## 0. Input

`$ARGUMENTS` must hold a URL like `https://github.com/<owner>/<repo>/pull/<n>`. If it is missing or malformed, ask for it and stop.

Scripts live in `~/.claude/skills/pr-review/scripts/`. Below, `$S` means that directory.

## 1. Fetch

```bash
bash $S/fetch_pr.sh "<url>"
```

This prints `WORKDIR=/tmp/pr-review/<owner>-<repo>-<n>` and writes these files there:

| File | Content |
|---|---|
| `pr.json` | metadata (title, body, author, branches, head SHA, isCrossRepository, files) |
| `pr.diff` | full unified diff |
| `existing_comments.json` | review comments + conversation comments already on the PR |
| `linear_ids.txt` | candidate Linear IDs (from title, body, branch, comments) |
| `src/` | checkout of the PR head (git worktree or clone) |

If the script fails (auth, 404), report the error and stop.

## 2. Context

1. Read `pr.json`, `existing_comments.json` and skim `pr.diff` to get the size and the files touched. Ignore generated files: lockfiles, `*.snap`, `dist/`, `*.gen.*`, migrations output, vendored code.
2. **Linear.** For each ID in `linear_ids.txt`, call the Linear MCP `get_issue` and `list_comments`. Ignore IDs that do not resolve. Pull out: the problem statement, the acceptance criteria (make a numbered list; if none are written, derive them from the description and mark them *derived*), and any decisions in the comments. If there is no ticket, say so in the summary and derive the intent from the PR title and body.
3. **Codebase conventions.** Read `src/CLAUDE.md`, `src/AGENTS.md` and `src/CONTRIBUTING.md` if they exist.

## 3. Cheap checks (optional, timeboxed)

**Skip this step** if `isCrossRepository` is true (fork PR) or the author is not a repo collaborator. Never run install scripts from untrusted code. Write down that it was skipped and why.

Otherwise, in `src/`, detect and run **at most** these commands, each with `timeout 300`:

- `mise run check` if `mise.toml` defines it; otherwise
- the dependency install from the lockfile, frozen (`pnpm i --frozen-lockfile`, `npm ci`, `uv sync --frozen`, `go mod download`), then
- typecheck (`tsc --noEmit` / `pnpm typecheck`, `go vet ./...`, `mypy`/`pyright` if configured), then
- the tests that cover the touched files only (e.g. `vitest related <files>`, `go test ./<touched pkgs>/...`, `pytest <touched test files>`).

Save the output to `$WORKDIR/checks.txt`. A failing check is evidence, not a finding by itself. Use it to back up findings in step 4. If anything cannot run, write down the reason and continue.

## 4. Lenses (parallel subagents)

Launch **5 `general-purpose` subagents in one message**, one per lens in `references/lenses.md`:

1. `correctness`: logic errors, null dereferences, races, off-by-one
2. `edge-cases`: inputs and states that are not handled
3. `error-handling`: swallowed, unchecked or mis-handled failures, plus a 1-10 score
4. `simplification`: simpler code that gives the same result
5. `architecture-spec`: does the PR do what the ticket asks, and does it fit the system

Each prompt has three parts:
- The lens text from `references/lenses.md`, copied word for word.
- The shared preamble and output schema from the top of `references/lenses.md`.
- The context: WORKDIR path, the PR title and body, the Linear ticket summary and numbered acceptance criteria, the conventions, the `checks.txt` summary, and the existing PR comments (so they do not duplicate them).

The subagents read `pr.diff` and the full files under `src/`, including callers and callees outside the diff. Each one returns JSON findings.

## 5. Verify (parallel subagents)

Gather all findings. **Deduplicate**: when two findings share the same file, overlapping lines and the same root cause, merge them and keep the strongest evidence.

Then launch verifier subagents in one message, each covering one batch of up to ~6 findings, with the prompt in `references/verify.md`. Each verifier tries to **disprove** each finding against the real code. It may run a quick command or a throwaway test in `src/` when step 3 was allowed. It returns `CONFIRMED`, `PLAUSIBLE` or `REJECTED`, plus corrected severity and lines, and it checks that the proposed fix applies.

Drop `REJECTED` findings. Keep `PLAUSIBLE` ones only if severity is Blocker or Major, and phrase them as a question ("Can X be null here? If so ...").

## 6. Place findings

Severity: **Blocker** (wrong behaviour, data loss, security issue, or a missed acceptance criterion on the main path), **Major** (a real bug on a reachable path that is less central, or a missing error path that hides failures), **Minor** (an edge case that is unlikely in practice, a simplification, a hardening step), **Nit** (drop it).

- **Inline comments** = every kept finding (Blocker, Major, Minor and a useful Nit) that can be anchored to a line in the diff. If the finding is about lines outside the diff, anchor it on the nearest changed line it is about (e.g. a helper's export line for its leftover copies).
- **Summary body** = short: a 2-3 sentence verdict, findings that cannot be anchored to any diff line (e.g. a stale doc not in the diff), and one line of checks run.

Write `$WORKDIR/draft.json` (schema in `references/posting.md`), then validate it:

```bash
python3 $S/review.py validate $WORKDIR/draft.json
```

The validator checks that every inline comment lands on a line GitHub accepts (inside a diff hunk, on the right side) and prints the original lines that each `suggestion` block replaces. If a comment is invalid, move it to the nearest valid changed line it is about, or move it into the summary body. Then fix the draft and validate again until it passes. Read the printed original lines and make sure each suggestion is a correct, full replacement for exactly those lines, with the same indentation.

## 7. Present the drafts in chat

Show, in this order:

1. A one-paragraph verdict: what the PR does, whether it meets the ticket, and the top risk.
2. **Inline comments**, numbered `#1..#n`, each one:
   - `#n · <Severity> · <lens> · path:line[-line]` (verdict PLAUSIBLE marked `(?)`)
   - the comment body **exactly** as it will be posted, including any ```suggestion or code block
3. **Review summary body**, exactly as it will be posted.
4. The prompt: *Reply `post all`, `post 1,3,5`, `drop 2`, `edit 4: <change>`, or `cancel`.*

Then **stop and wait**. Apply edits and show the changed items again if they are not trivial. Post only after an explicit `post`.

## 8. Post

Write the approved subset to `draft.json` and run:

```bash
python3 $S/review.py post $WORKDIR/draft.json
```

The script refuses to post when the PR head moved since the review (it reports the new SHA; tell the user and ask whether to re-run) or when the user already has a pending review on this PR (GitHub allows only one; ask them to submit or delete it first). On success it prints the review URL. Give that URL to the user and remind them that the review is **pending** until they submit it in GitHub.

## 9. Clean up

```bash
bash $S/cleanup.sh $WORKDIR
```

Run this after posting or after `cancel`. Keep the workdir if the user wants to iterate.

## Rules

- Every finding names a concrete trigger: an input, state or sequence and what happens. "Might be an issue" is not a finding.
- Every Blocker and Major finding has an exact fix: a ```suggestion block when the fix only replaces the commented lines, otherwise a short code block showing the change (and which file or function it goes in).
- A lens that finds nothing says so explicitly. The summary says so too (e.g. "Correctness: no logic errors found"; "Simplification: already near-optimal").
- Do not repeat issues already raised in `existing_comments.json`. You may add "+1, and also ..." only when you have new evidence.
- **Brief comments.** An inline comment is 1-3 sentences plus the fix: the claim, the trigger, the effect. No headings, no background the code already shows.
- **No severity label in posted text.** Never write Blocker/Major/Minor/Nit (or the lens name) in a comment body or the summary body. Severity is only for ranking and for the chat listing in step 7.
- Comment tone: direct, specific and collegial. No praise filler and no hedging when the finding is CONFIRMED.
