# draft.json schema

```json
{
  "owner": "acme",
  "repo": "api",
  "number": 123,
  "commit_id": "<headRefOid from pr.json>",
  "body": "<review summary body, markdown>",
  "comments": [
    {
      "id": 1,
      "path": "src/orders/service.ts",
      "start_line": 41,
      "line": 44,
      "side": "RIGHT",
      "body": "**Major · correctness**: ...\n\n```suggestion\n...\n```"
    }
  ]
}
```

- `start_line` is optional. When present, it must be `< line` and in the same diff hunk on the same side.
- `side`: `RIGHT` = new file lines (added or context). `LEFT` = old file lines (deleted or context).
- `id` is the `#n` shown to the user. It is never sent to GitHub.

## Inline comment body template

Brief, and no severity or lens label: the body starts with the claim.

````markdown
<Claim + trigger + effect, 1-3 sentences. Cite other files as `path:line` when the reasoning depends on them.>

```suggestion
<exact replacement for start_line..line>
```
````

Use a plain fenced code block (with the language) instead of `suggestion` when the fix touches other lines or files. For PLAUSIBLE findings, open with a question instead of a claim.

## Summary body template

Short. Everything that can sit on a diff line goes inline instead.

```markdown
<2-3 sentence verdict: what the PR does, whether it meets the ticket, the top risk (point to the inline comment).>

<Only findings that cannot be anchored to any diff line, one line each with `path:line`.>

Checks: <command → result, one line>
```
