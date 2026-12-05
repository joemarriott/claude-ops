# Project registry

Every project the owner has, and how its work reaches him. A session answering "decisions",
"status" or "what am I missing" checks **every row**, not only the inbox: a project that files
nothing looks finished when it is not. A row marked "not onboarded" means nobody has looked at it;
"not wired yet" means it was looked at on the date given but files nothing to the inbox on its own.

**Status always includes a "Waiting for a GPU" line** (owner, 2026-12-05: "why do I even have to
ask you that?"). Count the open work that needs the GPU on TixlDev (Hyptnetik draft PRs needing a
render or look check, queue rows "waits on 5070 Ti check", renders), say how many, name the
top three, and say whether TixlDev is idle. Never wait to be asked. If the count cannot be
checked, say so on that line.

| Project (names he uses) | Repository | Unattended loop | Queue | Where owner-waiting work is written | Files to the inbox? |
|---|---|---|---|---|---|
| hyptnetik | `HyptNetik/hyptnetik` | AI-DEV, hourly (`C:\HyptAutopilot`; checkout `C:\ClaudeWork\projects\hyptnetik\gen6`). GPU work waits for TixlDev | Roadmap project `HyptNetik/projects/2` | Draft PRs waiting on look checks; old `Decide <n>` items on the roadmap | Yes: decisions, look-check requests, ideas |
| composer, show catalogue | `HyptNetik/show-catalogue` | AI-DEV, every 30 minutes (`C:\ComposerAutopilot`; checkout `C:\ClaudeWork\projects\composer`) | Roadmap project 2, Area "Catalogue & media" | `HANDOFF.md`: "Questions for the owner", "Waiting on the owner" | Yes: decisions. Ideas: not yet |
| ai-gateway, aidlp | `infinitron-com/ai-gateway` | None running that files anything. Its rules deny Claude raw `gh api` there: read it with git | `docs/work-queue.md` | Queue rows owned by `JOE` or `DECIDE`; `docs/decisions/` cards; `docs/e2e-results.md` | No. A chat files for it (first one: inbox issue 18) |
| status, Infinitron Monitor | `infinitron-com/status` | None | No queue file found; `AGENTS.md` holds the rules | Nothing found waiting (checked 2026-12-03: no open pull requests or issues, deploy on main green) | No. Not wired yet |
| offload | `infinitron-com/offload-mcp` | None | None found | Nothing found waiting (checked 2026-12-03: no open pull requests or issues, all checks on main green) | No. Not wired yet |
| usage report | `infinitron-com/usage-report` | None | None found | Nothing found waiting (checked 2026-12-03: no open pull requests or issues, all checks on main green) | No. Not wired yet |
| chat archive | `infinitron-com/claude-archive-job` | None | None found | Nothing found waiting (checked 2026-12-03: no open pull requests or issues, all checks on main green) | No. Not wired yet |
| Wealth Navigator | `infinitron-com/wealthnavigator` | None; worked from chats, last commit 2026-12-03 | `HANDOFF.md` ("Next" lines); issue 4 (a feature idea from November) | `HANDOFF.md`: checking the To review page on the real data, and GitHub billing if CI minutes are wanted. Personal financial data: never copy figures out of this repo | No. Not wired yet |
| Infinitron website | `infinitron-com/infinitron-site` | None; last change 2026-10-28 | None found | Nothing found waiting (checked 2026-12-03: no open pull requests or issues, build on main green) | No. Not wired yet |
| weekly audio | Local git repository `C:\Users\claude\work\weekly-audio` on AI-MUSIC01 (branch `weekly-mix-shows-2026-11`, uncommitted work seen 2026-12-04; GitHub remote not checked) | No loop. claude-ops installed for user `claude` on 2026-12-04 | Unknown | Unknown | No |
| claude-ops (this repo) | `joemarriott/claude-ops` | None | Its own issues and pull requests | Open pull requests that touch `settings/` | It is the inbox |

## The sweep (what "everything waiting on me" means)

1. The inbox: open issues labelled `decide` (waiting, or answered and not yet applied) and `idea`.
2. For each onboarded project, the place in the fifth column, compared with the inbox. Anything
   there with no matching inbox issue is reported as "waiting on you, not in the inbox".
3. Open pull requests only the owner merges (standing rules, "Merging pull requests").
4. Each "not onboarded" project, by name, as not checked.
5. Ask, do not only list: every item found in steps 2-3 that is a choice becomes a question in the
   same "decisions" round (see `decisions/README.md`, "Asking the owner"). A bare list is a gap.

## Loop prompts stay current on their own

`machines/loops.json` lists each unattended loop, its checkout and where its prompts are installed.
`scripts/Update-LoopPrompts.ps1` copies each prompt from `origin/main` of the loop's repository into place
when it differs, and never writes an empty or unreadable one. The scheduled task
`ClaudeOps-Update-LoopPrompts` runs it; the owner registers that task once per machine. A new loop, or a
moved checkout, means a new entry in `loops.json`.

## Keeping this true

- The standing rules apply to every project the owner has or starts, listed here or not. A project
  missing from this table is a gap to fix, not a project the rules skip.

- A new project, a new loop, a moved checkout or a changed queue: update the row in the same
  change.
- Onboarding a project means: its worker files decisions and ideas to the inbox, its row says so,
  and the unknowns in its row are filled in.
