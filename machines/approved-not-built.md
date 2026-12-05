# Approved, not built

Moves the owner approved that wait on a person or a missing tool, with who takes the next step.
The machine report (`[status]`) and the morning `[report]` show this table, so an approved move
cannot sit unseen. Add a row the moment a move is approved as "spec only" or "owner does it";
delete it when it is built (owner, 2026-12-05, claude-ops #96).

| Move | Waits on | Next step | Minutes |
|---|---|---|---|
| F: decisions check as a Power Automate flow (#80) | Owner or claude@infinitron.com: nobody has built it; Claude has no Power Automate tool | Follow the click-by-click steps in `docs/decisions-check-flow.md` | 15 |
| E: script gates for the Hyptnetik, Composer and ai-gateway workers (#80, #82) | Claude, on the supervisor's #82 request | Gate script per loop, then the loop keeps its schedule until proven | n/a |
| G: Facebook task delete reminder (#80) | Owner: shopping schedule question still open | Answer the open question, then Claude removes the task | 2 |
