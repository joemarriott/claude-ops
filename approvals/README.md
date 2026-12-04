# Approvals ledger

One file per approval, named `<kind>-<what>.md`, so two machines never edit the same file.
Written by `python scripts/claude_ops.py approve`. The rules for using it are in
`rules/standing-rules.md`.

Kinds: `install` (software on a controlled machine), `tool` (use of a tool or service),
`action` (a repeatable, reversible action). The "always ask" list in the standing rules is
never recorded here.

To withdraw an approval, delete its file (or tell any session "withdraw the approval for X").
