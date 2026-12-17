# Lens prompts

Build each subagent prompt from three parts: **Shared preamble** + **one lens** + the context block from SKILL.md step 4.

---

## Shared preamble (put this in every lens prompt)

You are reviewing GitHub PR `<owner>/<repo>#<n>`. The diff is in `<WORKDIR>/pr.diff`. The full PR-head checkout is in `<WORKDIR>/src/`. This is read-only work: do not edit files in `src/`.

- Read the diff first. Then read the **whole** changed files and follow the calls in both directions: the callers of changed functions and the functions they call. Most real bugs sit where the new code meets code that did not change.
- Judge behaviour, not style. Ignore formatting, naming and lint.
- For every finding, give a concrete trigger: an input, state or sequence of events, then what happens now and what should happen.
- Line numbers refer to the **new** file (the PR head) unless the problem is a deleted line. In that case set `side: "LEFT"` and use the old line number.
- When the fix only replaces lines `start_line..line`, give `fix.kind = "suggestion"` and `fix.code` = the exact replacement text for those lines (full lines, real indentation). Otherwise use `fix.kind = "code"` and show the change, naming the file or function it goes in.
- Do not report anything already raised in the existing PR comments that are given below.
- If you find nothing for your lens, return an empty `findings` array and say so in `summary`.

Return **only** this JSON:

```json
{
  "lens": "<lens id>",
  "summary": "<1-3 sentences; say explicitly if nothing was found>",
  "score": null,
  "findings": [
    {
      "title": "<short claim>",
      "severity": "Blocker | Major | Minor | Nit",
      "path": "src/relative/path.ts",
      "start_line": 41,
      "line": 44,
      "side": "RIGHT",
      "trigger": "<concrete input/state/sequence>",
      "current": "<what happens now>",
      "expected": "<what should happen>",
      "why": "<the reasoning that proves it, citing other files/lines if relevant>",
      "fix": { "kind": "suggestion | code | none", "code": "<replacement or snippet>", "note": "<where it goes, if kind=code>" },
      "confidence": "high | medium | low"
    }
  ]
}
```

`start_line` is optional (single-line findings omit it). `path` is relative to the repo root, without the `src/` prefix.

---

## Lens: correctness

Review this diff for logic errors, null dereferences, race conditions and off-by-one errors **only**. Ignore formatting, naming conventions and style. For each bug found, show the exact line, explain why it is a bug and suggest a fix. If you find nothing, say so explicitly.

Also check: inverted or incomplete conditions, wrong operator or precedence, state mutated in the wrong order, stale closures or captured variables, async calls that are not awaited, shared mutable state across requests, transaction and lock scope, cache invalidation, and wrong assumptions about the ordering of returned data.

---

## Lens: edge-cases

Given this code, list every edge case it does not handle. Think about: empty inputs, nil/null/undefined values, boundary values (0, -1, MaxInt, empty string, very long strings, unicode), concurrent access and double-submit, network timeouts and partial failures, retries and idempotency, malformed data, and unexpected types. Also think about time zones and DST, pagination limits, large payloads, permission or tenant boundaries, and the first-run / empty-database state. For each edge case, show what would happen now and what should happen instead.

Report only edge cases that are **reachable** through real callers. Trace the path from an entry point (route, handler, job, UI event) to the code. Mark the severity by how likely it is and how much damage it does.

---

## Lens: error-handling

Audit the error handling in this code. Find: swallowed exceptions (catch blocks that do not re-throw or log), errors returned but never checked by callers, operations that can fail but have no error path, and places where errors are logged but execution continues incorrectly. Also find: errors that lose their cause or stack, user-facing messages that leak internals, missing cleanup on failure (open handles, half-written state, no rollback), and retries without backoff or limits.

Rate the overall error handling of the changed code **1-10** and explain the rating. Put the number in `score` and the explanation in `summary`.

---

## Lens: simplification

Look at this code and suggest a simpler implementation that gives the same result. Prioritize: fewer lines, less state, and built-in language or library features over custom code. Also prefer helpers that already exist in this repository (search `src/` for them). Show the simplified version next to the original: put the original in `why` and the simplified version in `fix.code`. Only suggest changes that are genuinely simpler. Do not trade one kind of complexity for another. If the code is already optimal, say so.

Severity is usually Minor. Use Major only when the complexity hides a bug or will clearly cause one, such as duplicated logic that has already diverged.

---

## Lens: architecture-spec

You get the Linear ticket and its numbered acceptance criteria (or criteria derived from the PR description).

1. **Spec fit.** For each criterion, decide: met / partially met / not met / cannot tell, and cite the code that shows it. A criterion that is not met on the main path is a Blocker. Also flag behaviour the PR adds that the ticket did not ask for, if it changes existing behaviour.
2. **Fit with the system.** Check that the change is in the right layer and module, that it respects existing boundaries and patterns (find the closest similar feature in `src/` and compare), that public contracts and API, DB schema and event changes are backward compatible, that migrations are safe on existing data, that every caller of a changed signature is updated, that feature flags and config are wired up, and that the new code paths are tested.
3. **Missing pieces.** Check for missing parts of the feature: a write without a read path, a create without update or delete, a UI without a loading or error state, a backend without authorization checks.

Put the per-criterion verdicts in `summary` as a checklist: `- [x] AC1 ...`, `- [ ] AC2 ... (why)`. Report a gap as a finding when it can be anchored to a line. Otherwise give it `path: null` and it goes into the summary body.
