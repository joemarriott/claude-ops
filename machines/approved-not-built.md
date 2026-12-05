# Approved, not built

Moves the owner approved that wait on a person or a missing tool, with who takes the next step.
The machine report (`[status]`) and the morning `[report]` show this table, so an approved move
cannot sit unseen. Add a row the moment a move is approved as "spec only" or "owner does it";
delete it when it is built (owner, 2026-12-05, claude-ops #96).

| Move | Waits on | Next step | Minutes |
|---|---|---|---|
| F: decisions check as a Power Automate flow (#80) | Owner or claude@infinitron.com: nobody has built it; Claude has no Power Automate tool | Follow the click-by-click steps in `docs/decisions-check-flow.md` | 15 |
| E: script gates for the Hyptnetik, Composer and ai-gateway workers (#80, #82) | Claude, on the supervisor's #82 request | Gate script per loop, then the loop keeps its schedule until proven | n/a |
| G: delete the scheduled task "Facebook childcare search" (#80) | Its final run on 2026-12-05 at 07:36 Pacific; check last_run first. Shopping schedule question is closed (kept daily) | Claude in the cloud chat deletes trig_01Epan77Y4gxaVBePgFPZyjz after that run; leave trig_0131cEmqC83VhRqXHkwWhSWL alone | 2 |
| D25: Copilot question endpoint in offload-mcp (owner chose B, 2026-12-05) | Supervisor: fill the Answer line in ai-gateway `docs/decisions/D25-copilot-ask.md`; then a worker builds it in offload-mcp. Merging offload-mcp auto-deploys, so the deploy is asked first | Ops request, then a PR; ask before merge | n/a |
