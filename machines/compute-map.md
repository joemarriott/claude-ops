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

## Off-limits

The owner's personal machines: the RTX 5070 Ti machine (where the live show runs), TOWER (the
1080 Ti host) and SURFACE (added 2026-12-05). Claude does not control or change anything on them,
and access given for the lab machines (AI-DEV, TixlDev, AI-MUSIC01, the two workers) never extends to them. A check that needs
the 5070 Ti becomes one batched request to the owner.
