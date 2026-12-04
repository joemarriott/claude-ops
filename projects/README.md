# Project registry

Every project the owner has, and how its work reaches him. A session answering "decisions",
"status" or "what am I missing" checks **every row**, not only the inbox: a project that files
nothing looks finished when it is not. A row marked "not onboarded" means nobody is watching it.

| Project (names he uses) | Repository | Unattended loop | Queue | Where owner-waiting work is written | Files to the inbox? |
|---|---|---|---|---|---|
| hyptnetik | `HyptNetik/hyptnetik` | AI-DEV, hourly (`C:\HyptAutopilot`; checkout `C:\ClaudeWork\projects\hyptnetik\gen6`). GPU work waits for TixlDev | Roadmap project `HyptNetik/projects/2` | Draft PRs waiting on look checks; old `Decide <n>` items on the roadmap | Yes: decisions, look-check requests, ideas |
| composer, show catalogue | `HyptNetik/show-catalogue` | AI-DEV, every 30 minutes (`C:\ComposerAutopilot`; checkout `C:\ClaudeWork\projects\composer`) | Roadmap project 2, Area "Catalogue & media" | `HANDOFF.md`: "Questions for the owner", "Waiting on the owner" | Yes: decisions. Ideas: not yet |
| ai-gateway, aidlp | `infinitron-com/ai-gateway` | None running that files anything. Its rules deny Claude raw `gh api` there: read it with git | `docs/work-queue.md` | Queue rows owned by `JOE` or `DECIDE`; `docs/decisions/` cards; `docs/e2e-results.md` | No. A chat files for it (first one: inbox issue 18) |
| status, Infinitron Monitor | `infinitron-com/status` | Not onboarded | Unknown | Unknown | No |
| offload | `infinitron-com/offload-mcp` | Not onboarded | Unknown | Unknown | No |
| usage report | `infinitron-com/usage-report` | Not onboarded | Unknown | Unknown | No |
| chat archive | `infinitron-com/claude-archive-job` | Not onboarded | Unknown | Unknown | No |
| Wealth Navigator | `infinitron-com/wealthnavigator` | Not onboarded | Unknown | Unknown | No |
| Infinitron website | `infinitron-com/infinitron-site` | Not onboarded | Unknown | Unknown | No |
| weekly audio | No repository known; work happens on AI-MUSIC01 | Not onboarded; AI-MUSIC01 has no claude-ops install | Unknown | Unknown | No |
| claude-ops (this repo) | `joemarriott/claude-ops` | None | Its own issues and pull requests | Open pull requests that touch `settings/` | It is the inbox |

## The sweep (what "everything waiting on me" means)

1. The inbox: open issues labelled `decide` (waiting, or answered and not yet applied) and `idea`.
2. For each onboarded project, the place in the fifth column, compared with the inbox. Anything
   there with no matching inbox issue is reported as "waiting on you, not in the inbox".
3. Open pull requests only the owner merges (standing rules, "Merging pull requests").
4. Each "not onboarded" project, by name, as not checked.

## Keeping this true

- The standing rules apply to every project the owner has or starts, listed here or not. A project
  missing from this table is a gap to fix, not a project the rules skip.

- A new project, a new loop, a moved checkout or a changed queue: update the row in the same
  change.
- Onboarding a project means: its worker files decisions and ideas to the inbox, its row says so,
  and the unknowns in its row are filled in.
