# Spec: "Decisions waiting" check as a Power Automate flow

Status: spec with build steps below (2026-12-05). The owner or claude@infinitron.com creates the flow; Claude does not
(owner, 2026-12-04, answer to claude-ops #80, move F). It replaces the cloud scheduled task
"Decisions waiting check", which runs on the most expensive model for a read-only count.

## What the flow does

Twice a day (12:17 and 20:17, local time, as the task does now):

1. **HTTP GET** `https://api.github.com/search/issues?q=repo:joemarriott/claude-ops+is:issue+is:open+label:decide+-label:answered`
   (server-side filter: returns only unanswered decisions; checked 2026-12-05, 200 unauthenticated;
   the count is `total_count` and the titles are `items[].title`)
   Headers: `Accept: application/vnd.github+json`, `User-Agent: decisions-check`.
   No sign-in is needed while the repo is public.
2. **Count the waiting ones.** With the search query above the filter is done by GitHub: the count
   is `total_count`. (`is:issue` already excludes pull requests.) If a decision is ever answered
   without the label `answered`, it would still be counted: the supervisor applies the label.
3. **Condition:** only when the count is above zero, send an email to the owner:
   Office 365 Outlook **Send an email (V2)** to jm@infinitron.com, subject "N decisions waiting",
   body the first three titles. (Not "Send me a mobile notification": the Power Automate mobile
   app was deprecated on 2026-08-31 and gets no push; see
   https://learn.microsoft.com/en-us/power-platform/important-changes-coming. A Teams "Post message
   in a chat or channel" action works too.) Say nothing when the count is zero.
4. Optional: if the call fails (non-200), send one email "decisions check failed", not one per retry.

## Build steps (about 15 minutes, sign in as the owner or claude@infinitron.com)

1. make.powerautomate.com > **Create** > **Scheduled cloud flow**. Name: `Decisions waiting check`.
   Starting: today. Repeat every **1 day**; Create. Open the trigger card (Recurrence) > **Show
   advanced options**: Time zone = the owner's; At these hours `12,20`; At these minutes `17`.
2. **+ New step** > search **HTTP** > **HTTP**. It is a premium connector: if the tenant licence
   does not include it, stop and ask the owner (spending is always asked). Method **GET**; URI
   `https://api.github.com/search/issues?q=repo:joemarriott/claude-ops+is:issue+is:open+label:decide+-label:answered`;
   Headers: `Accept` = `application/vnd.github+json`, `User-Agent` = `decisions-check`.
3. **+ New step** > **Parse JSON**. Content = Body of the HTTP step. Schema: click **Generate from
   sample**, paste `{"total_count":1,"items":[{"title":"x","html_url":"y"}]}`, Done.
4. **+ New step** > **Condition**: `total_count` (from Parse JSON) **is greater than** `0`.
5. Before the Condition, add **Select** (From `items` of Parse JSON, Map `title` = `item()?['title']`).
   In **If yes**: **Office 365 Outlook > Send an email (V2)**. To `jm@infinitron.com`; Subject
   `total_count` then " decisions waiting"; Body the expression `join(take(body('Select'),3), ', ')`.
   Leave **If no** empty.
6. Failure email: **+** under the Condition > **Configure run after** on a new **Send an email
   (V2)** step ("decisions check failed") set to run only **has failed** / **has timed out**
   for the HTTP step.
7. **Save**, then **Test** > **Manually** > Run. Then do the acceptance test below.

## Notes

- If claude-ops is made private, the GET needs a **read-only token** (fine-grained, repository
  `joemarriott/claude-ops`, permission Issues: read) kept in the flow's secure connection
  settings, sent as `Authorization: Bearer <token>`. Never put it in a repo or a chat.
- Unauthenticated calls allow 60 requests an hour per IP, far more than twice a day needs.
- After the flow is running, disable the cloud task "Decisions waiting check" (owner's call).

## Acceptance

With one open `decide` issue lacking `answered`, a manual run sends the notification. With
all answered, a manual run sends nothing.
