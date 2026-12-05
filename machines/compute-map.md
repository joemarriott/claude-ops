# Compute map

Which machine is for what. Pick the first row that can run the job. "Unknown" means nobody has
written it down yet: check on the machine and fill it in by pull request.

## Routing, in order

1. **No GPU, no Windows needed** (Python suites, shader compiles, crawls of data, text work):
   Linux workers `ai-hypt-c1` / `ai-hypt-c2`.
2. **Needs Windows but no screen and no GPU** (PowerShell suites, .NET builds, signing):
   AI-DEV, in a background or SSH session. Do not take the desktop.
3. **Needs a Windows desktop** (screen control, an app that needs a display, RDP relay):
   AI-DEV's desktop session, held only for that step.
4. **Needs a real GPU**: TixlDev, under `gpu.lock`, only around the drawing step.
5. **Needs Ableton or DJ Studio**: AI-MUSIC01.

## Machines Claude controls

| Machine | What it is | Use it for | Exclusive resource | Never |
|---|---|---|---|---|
| `ai-hypt-c1` (`10.60.0.21`), `ai-hypt-c2` (`10.60.0.22`) | Debian compile workers, 64 threads each. RAM: unknown. User `hypt`. Have wine; no docker, no PostgreSQL, no `cifs-utils` (so no media share), and do not resolve `ai-nas` | Heavy non-GPU work: shader compiles, .NET builds and tests, preview renders | None known | Put credentials on them; disturb a running recompile; test-compile a real run's shader hashes |
| AI-DEV | Windows 11 VM, 8 logical CPUs, 24 GB RAM, no GPU (software renderer). `10.60.0.25`, user `claudeadmin` (admin) | Windows jobs without a GPU; the ai-gateway queue loop; hook-release signing; RDP relay to the client VM; the browser for Claude's scheduled browser tasks; the composer (show-catalogue) checkout at `C:\ClaudeWork\projects\composer` while TixlDev is down. Has ffmpeg (since 2026-12-03). The .NET 10 SDK is in `%LOCALAPPDATA%\Microsoft\dotnet`, not on `PATH`. `M:` is the media share | **The signed-in desktop session**: one job at a time. No lock exists yet (proposed: `desktop.lock`) | Run a long job in the desktop session that could run in the background or on a worker |
| AI-MUSIC01 | Windows 11 VM on the isolated AI VLAN. Ableton Live 12 Suite authorised for user `claude`, a **standard, non-admin** user. Checked 2026-12-04: claude-ops installed; git, gh (signed in), Python, ffmpeg and Claude Code present; .NET 10 SDK installed by the owner; OpenSSH server on; reaches the catalogue VM 10.60.0.23; media share mapped as `M:` by IP (`\\10.60.0.100\media`, share login `ai`; the name `ai-nas` has no DNS entry on this VLAN yet), Music lists 65 top-level folders, read-only; Mixed In Key Pro is installed with an empty collection | Music work. Role in other development: unknown | Ableton (one instance) | Expect to install software: the owner's account does installs here |
| TixlDev | Windows 11 VM with a share of the GTX 1080 Ti. **Back online 2026-12-04** (owner), restored from the 2026-11-25 backup after a host hardware failure in early December. Anything done on it after Nov 25 is gone: unpushed commits, new checkouts, installs, tokens, `gpu.lock` state. Treat it as unverified until a check passes (`machines/` row to be updated with the result) | Anything that must draw on a GPU; ran the Hyptnetik unattended loop | **The GPU**, under `C:\HyptWT\gpu.lock` | Hold the GPU lock during CPU-only steps |
| Cloud sessions (claude.ai/code) | Short-lived Linux container, no access to the lab network | Docs, reviews, Python tests that need nothing from the lab | None | Assume it can reach any lab machine |

## Targets, not compute

| Target | What it is | Rule |
|---|---|---|
| VM 142 (`10.60.0.20`) | The owner's ai-gateway test appliance | Only what `ai-gateway/CLAUDE.md` allows (`deploy.ps1 -UpdateCode`, `-Rollback`, throwaway test keys) |
| VM 143 (`10.62.0.10`) | ai-gateway client test VM | Reached over the RDP relay from AI-DEV |
| Catalogue VM (`10.60.0.23`) | Debian, PostgreSQL and the show-catalogue service on port 5080 | Only what `show-catalogue`'s `HANDOFF.md` and `AGENTS.md` allow; the owner approves what is sent to the live catalogue |
| Media share `ai-nas` (`10.60.0.100`) | The media tree. Address it as `\\10.60.0.100\media` (UNC): `M:` is a drive letter of the owner's interactive logon and a scheduled run may see it as Disconnected (found 2026-12-04, composer worker). The name `ai-nas` does not resolve on every machine. Some files may be cloud-only | Check before you open: opening a cloud-only file downloads it. The share account is the owner's and is never written into a repo |

## Reaching the Windows machines from a cloud chat (checked 2026-12-05)

A cloud chat (claude.ai/code) has no route onto the lab network. The only route that worked is a
Claude Code session on the machine itself, started through its "bridge" environment. Do these in
order at the start of a cloud ops chat, so the owner is not asked piecemeal:

1. **Put the chat in Auto mode** (the owner picks it in the app and approves the card on a trusted
   device). A side chat can only be started in auto if this chat is already in auto; otherwise it
   starts in default mode and stops at every PowerShell prompt, and nobody is at the machine.
2. **Find the machine's environment** with `list_environments`: `AI-DEV:...`, `TIXLDEV:...` and
   `AI-MUSIC01:...` appear once the Claude desktop app is open on them with Remote Control on.
   The "no-folder" one is the general-purpose entry. The two Linux workers have none: reach them
   through AI-DEV. The personal machines (5070 Ti, TOWER, SURFACE) are never used.
3. **Start a session there** with `create_session` (environment_id, a self-contained read-only or
   scoped prompt, `permission_mode: auto`). The first attempt is refused with an
   "elevated_session_untrusted_device" error that carries a code; calling
   `confirm_repository_trust` with that code sends the owner one card, answered once per chat.
4. **Standing allow on the machine**: a session on a machine uses that machine's own Claude
   settings. The owner pastes the permission block into `<user>\.claude\settings.json` there (never
   into `.credentials.json`, the sign-in file), and restarts the app. Sessions never edit their own
   permission settings.
5. Read the result with `get_session` and `list_events` (kinds `assistant`, `user`); a session
   that shows "Waiting on permission" is stuck on a prompt, not slow.

Not found to work from a cloud chat: `list_computer_folders` / `request_computer_folder` (the
folders showed `not_available`), WinRM or SSH (no route from the cloud).

## Starting work on TixlDev from AI-DEV (proven 2026-12-05, #107)

- Route: WinRM to `10.60.0.144` as `TixlDev\claude`, from AI-DEV as `claudeadmin`. The sign-in is the DPAPI file
  `C:\ClaudeOps\secrets\tixldev-claude.xml` (only `claudeadmin` on AI-DEV can read it; never print or copy it).
  `Import-Clixml` it and pass it as `-Credential`.
- Read-only state probe: `scripts/Get-TixlDevState.ps1` (gpu.lock, GPU utilisation). The machine report's
  "TixlDev idle?" line uses it.
- Headless Claude Code there: `Invoke-Command -ComputerName 10.60.0.144 -Credential $c -ScriptBlock { Set-Location C:\HyptWT; claude -p "<prompt>" }`.
  Hold `C:\HyptWT\gpu.lock` only around the drawing step. If the `/login` there expires, say so in `[status]`.
- Stills need a desktop, and WinRM is session 0 (owner approved #138, 2026-12-05). Task `ClaudeOps-RunLook` (user `claude`, runs in the open RDP session 7) runs `C:\ClaudeOps\look\Run-Look.ps1`: write `C:\ClaudeOps\lookequest.json` (`{"worktree":"C:\HyptWT\<wt>","script":"Scripts\Test-LookChecks.ps1","args":[]}`), `Start-ScheduledTask ClaudeOps-RunLook` over WinRM, read `last.log`. Hold `gpu.lock` around it. Proven 2026-12-05.
- Stills come back with `Copy-Item -FromSession`. The firewall on TixlDev is off (owner, 2026-12-05).
- GitHub on TixlDev: `gh` must be signed in as the `claude-hyptnetik` account (fine-grained PAT held by the owner, never stored in the repo or chat) with `gh auth setup-git`, or headless looks cannot push or comment. A restore from backup wipes it (it did on 2026-12-04, #129). Re-sign with `"<PAT>" | gh auth login -h github.com --with-token; gh auth setup-git`, run by the owner on TixlDev. Keep "GitHub CLI signed in" on the base-image checklist and check `gh auth status` after every restore.

## Off-limits

The owner's personal machines: the RTX 5070 Ti machine (where the live show runs), TOWER (the
1080 Ti host) and SURFACE (added 2026-12-05). Claude does not control or change anything on them,
and access given for the lab machines (AI-DEV, TixlDev, AI-MUSIC01, the two workers) never extends to them. A check that needs
the 5070 Ti becomes one batched request to the owner.
