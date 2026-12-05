# Spec: "Decisions waiting" check as a Power Automate flow

Status: spec only. The owner or claude@infinitron.com creates the flow; Claude does not
(owner, 2026-12-04, answer to claude-ops #80, move F). It replaces the cloud scheduled task
"Decisions waiting check", which runs on the most expensive model for a read-only count.

## What the flow does

Twice a day (12:17 and 20:17, local time, as the task does now):

1. **HTTP GET** `https://api.github.com/repos/joemarriott/claude-ops/issues?state=open&labels=decide&per_page=100`
   Headers: `Accept: application/vnd.github+json`, `User-Agent: decisions-check`.
   No sign-in is needed while the repo is public.
2. **Count the waiting ones.** An issue is waiting when it does not have the label `answered`
   and has no comment starting `Answer:`. Cheapest correct test: keep issues whose label list
   lacks `answered`. If a label is ever missing, fetch each issue's comments
   (`GET .../issues/{number}/comments`) and look for a body starting `Answer:`.
   Pull requests also come back from this endpoint: skip items that have a `pull_request` field.
3. **Condition:** only when the count is above zero, send a push notification to the
   owner's phone (Power Automate mobile notification): "N decisions waiting" and the first
   three titles. Say nothing when the count is zero.
4. Optional: if the call fails (non-200), send one notification "decisions check failed", not one per retry.

## Notes

- If claude-ops is made private, the GET needs a **read-only token** (fine-grained, repository
  `joemarriott/claude-ops`, permission Issues: read) kept in the flow's secure connection
  settings, sent as `Authorization: Bearer <token>`. Never put it in a repo or a chat.
- Unauthenticated calls allow 60 requests an hour per IP, far more than twice a day needs.
- After the flow is running, disable the cloud task "Decisions waiting check" (owner's call).

## Acceptance

With one open `decide` issue lacking `answered`, a manual run sends the notification. With
all answered, a manual run sends nothing.
