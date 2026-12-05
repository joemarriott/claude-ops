# Work routing: spec (decisions #135 A and #143 B)

Owner, 2026-12-05: build all three, and the AI-DEV supervisor owns the build. This is the plan; each part is its own pull request.

## Parts
1. **linux-ok hand-off** (no GPU, no Windows). A project PR or queue item labelled `linux-ok` is taken by a Linux worker (`ai-hypt-c1`/`c2`) through AI-DEV (workers have no GitHub sign-in and no credentials, per the compute map). AI-DEV runs the job over SSH as user `hypt`, collects the log, and comments on the PR. Done when: label query lists items, one item runs end to end, result commented.
2. **TixlDev pull loop**. A scheduled task on TixlDev (user `claude`) checks for open draft PRs labelled `needs-gpu`, takes `C:\HyptWT\gpu.lock`, runs the look, releases the lock, comments. The WinRM push from AI-DEV (proven, compute-map) stays as the fallback. Blocker to check first: `gh auth status` on TixlDev as `claude-hyptnetik` (a restore wipes it, #129).
3. **Microsoft for triggers only**: Power Automate does fixed-schedule emails and triggers (flow F, InstaMAT reminder per #97); no judgment work.

## Order
Part 1 first (no owner access needed), then 2 (needs the `gh` check on TixlDev), then 3 (owner or claude@infinitron.com builds the flow from `docs/decisions-check-flow.md`).

## Guard rails
Loop prompts and runners that live in project repos are changed by pull request in that project; the owner-only paths in the standing rules are not touched. GPU items still wait for `gpu.lock`.
