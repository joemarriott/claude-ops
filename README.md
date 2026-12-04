# claude-ops

One home for everything Claude should know on **every** machine it runs on, so nothing has to be
taught twice and nothing is lost when a machine goes down.

| Folder | What it holds | Who changes it |
|---|---|---|
| `rules/` | Standing rules that apply in every project (`standing-rules.md`) | By pull request; see the merging rule in the standing rules |
| `approvals/` | The approve-once ledger: one file per thing the owner has approved | Any session, when the owner says it in that session |
| `machines/` | The compute map: which machine is for what, what is exclusive, what never runs there | Owner merges |
| `settings/` | The Claude Code user-settings template (auto mode, trusted lab, session-start sync) | Owner merges |
| `decisions/` | How the decisions inbox works. The decisions themselves are this repo's issues labelled `decide` | Owner merges |
| `projects/` | The registry of every project: repository, loop, queue, where owner-waiting work is written, whether it files to the inbox | Any session, in the same change that alters the fact |
| `memory/` | Shared notes, one file per note, grouped by project | Any session |
| `scripts/` | `claude_ops.py`: install, sync, record an approval, show status | Owner merges |

## Install on a machine (once per machine and Windows user)

Needs git and Python 3.8 or later. Clone the repo anywhere, then:

    python scripts/claude_ops.py install           # shows what would change, changes nothing
    python scripts/claude_ops.py install --apply   # makes the changes

`install` does three things in that user's `~/.claude`:

1. adds one import line to `CLAUDE.md`, so `rules/standing-rules.md`, the approvals index and the
   compute map load in every session;
2. merges `settings/user-settings.template.json` into `settings.json` (a dated backup is written
   first; your existing entries are kept, and nothing of yours is removed);
3. adds a session-start step that pulls this repo, so each session starts with the current rules.

Run it again after the template changes. `python scripts/claude_ops.py status` shows whether the
machine is installed and up to date.

**Run the install yourself.** It changes Claude's own permission settings, which Claude should
not do on its own say-so.

## How a rule gets here

- **You approve something** ("ok to install ffmpeg"): the session runs
  `python scripts/claude_ops.py approve --what ffmpeg --kind install --words "<your words>"`.
  That writes `approvals/install-ffmpeg.md`, commits and pushes it. From then on it applies on
  every machine in the compute map.
- **You set a standing rule** ("from now on ..."): the session opens a pull request against
  `rules/standing-rules.md`. You merge it.
- **Claude learns something worth keeping**: one new file under `memory/<project>/`.

## Limits to know about

- GitHub does not enforce branch rules on a private repo of a free personal account, so "owner
  merges" for `rules/`, `settings/`, `machines/` and `scripts/` is a convention the rules state,
  not something GitHub blocks.
- Sessions in the cloud (claude.ai/code) do not read `~/.claude`. They see these rules only when
  this repo is attached to the session.
- Nothing here has been run on AI-DEV, AI-MUSIC01 or the Linux workers yet. `tests/` covers the
  script against a scratch home folder only.

## Supervisor (one per machine that runs loops)

`scripts/ops_machine.py supervise` keeps the loops in `machines/loops.json` healthy and visible: it copies each loop's
prompts from `origin/main`, posts the machine's state to the issue `[status] <MACHINE>` in this repo, and starts one
Claude run with `prompts/supervisor.md` that unblocks stuck loops, applies what needs no owner, files what does, and
carries out `ops` requests from the owner's chat sessions (issues labelled `ops`). It replaces
`scripts/Update-LoopPrompts.ps1`. The owner registers it once per machine:

```powershell
$py = (Get-Command python).Source
$a = New-ScheduledTaskAction -Execute $py -Argument "`"$env:USERPROFILE\claude-ops\scripts\ops_machine.py`" supervise" -WorkingDirectory "$env:USERPROFILE\claude-ops"
$t = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 30)
Register-ScheduledTask -TaskName 'ClaudeOps-Supervisor' -Action $a -Trigger $t | Out-Null
```

A file named `PAUSED` in `%LOCALAPPDATA%\claude-ops` stops it. Logs are in the same folder.
