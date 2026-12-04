#!/usr/bin/env python3
"""claude-ops helper: install on a machine, sync, record an approval, show status.

    python scripts/claude_ops.py install            show what would change in ~/.claude (changes nothing)
    python scripts/claude_ops.py install --apply    make the changes (a dated backup of settings.json is kept)
    python scripts/claude_ops.py sync [--quiet]     pull this repo (run at session start; never fails a session)
    python scripts/claude_ops.py approve --what ffmpeg --kind install --words "the owner's words"
    python scripts/claude_ops.py status             is this machine installed and up to date?

Standard library only. Python 3.8+. Works on Windows and Linux.
"""
import argparse
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TEMPLATE = REPO / "settings" / "user-settings.template.json"
IMPORTS = ["rules/standing-rules.md", "machines/compute-map.md"]
MARK_BEGIN = "<!-- claude-ops: begin (managed by claude_ops.py install; do not edit between the markers) -->"
MARK_END = "<!-- claude-ops: end -->"
HOOK_TAG = "claude_ops.py"
KINDS = ("install", "tool", "action")
AUTO_LISTS = ("environment", "allow", "soft_deny", "hard_deny")


def claude_home():
    """~/.claude, or CLAUDE_CONFIG_DIR when that is set (also used by the tests)."""
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(override) if override else Path.home() / ".claude"


def git(*args, timeout=60):
    """Run git in the repo. Returns (exit code, combined output); never raises."""
    try:
        done = subprocess.run(["git", "-C", str(REPO)] + list(args), capture_output=True,
                              text=True, timeout=timeout)
        return done.returncode, (done.stdout + done.stderr).strip()
    except (OSError, subprocess.SubprocessError) as err:
        return 1, str(err)


# ---------------------------------------------------------------- settings merge

def merge(mine, template, path=""):
    """Merge template into mine. Returns (result, list of human-readable changes).

    Dicts merge key by key. Lists get the template's missing entries appended (nothing of
    yours is removed or reordered). A scalar you already set is kept and reported, never
    overwritten.
    """
    changes = []
    if isinstance(template, dict):
        result = dict(mine) if isinstance(mine, dict) else {}
        if mine is not None and not isinstance(mine, dict):
            changes.append("REPLACE %s: was not an object" % path)
        for key, value in template.items():
            sub = (path + "." + key) if path else key
            if key in result:
                result[key], more = merge(result[key], value, sub)
                changes += more
            else:
                result[key] = value
                changes.append("ADD %s" % sub)
        return result, changes
    if isinstance(template, list):
        if not isinstance(mine, list):
            return list(template), ["SET %s (%d entries)" % (path, len(template))]
        result = list(mine)
        for item in template:
            if item not in result:
                if item == "$defaults":
                    result.insert(0, item)
                else:
                    result.append(item)
                changes.append("ADD to %s: %s" % (path, short(item)))
        return result, changes
    if mine != template:
        changes.append("KEEP %s = %r (template has %r; change it by hand if you want the template's)"
                       % (path, mine, template))
    return mine, changes


def short(value, width=90):
    text = value if isinstance(value, str) else json.dumps(value)
    return text if len(text) <= width else text[:width - 3] + "..."


def hook_command():
    return '"%s" "%s" sync --quiet' % (Path(sys.executable).as_posix(), (REPO / "scripts" / "claude_ops.py").as_posix())


def add_hook(settings):
    """Add the session-start sync step unless one that calls claude_ops.py is already there."""
    hooks = settings.setdefault("hooks", {})
    start = hooks.setdefault("SessionStart", [])
    for group in start:
        for hook in (group.get("hooks") or []) if isinstance(group, dict) else []:
            if HOOK_TAG in str(hook.get("command", "")):
                if hook.get("command") != hook_command():
                    hook["command"] = hook_command()
                    return ["UPDATE hooks.SessionStart: sync command now points at this clone"]
                return []
    start.append({"hooks": [{"type": "command", "command": hook_command(), "timeout": 30}]})
    return ["ADD hooks.SessionStart: pull claude-ops at the start of each session"]


def import_block():
    lines = [MARK_BEGIN,
             "Standing rules, the compute map and the approvals ledger live in the claude-ops repo",
             "at %s. Approvals are one file each under approvals/ there; the list in force is" % REPO.as_posix(),
             "printed at session start. Check it before asking the owner whether something is allowed."]
    for rel in IMPORTS:
        lines.append("@" + (REPO / rel).as_posix().replace(" ", "\\ "))
    lines.append(MARK_END)
    return "\n".join(lines) + "\n"


def updated_claude_md(text):
    """Return (new text, change description or None)."""
    block = import_block()
    pattern = re.compile(re.escape(MARK_BEGIN) + r".*?" + re.escape(MARK_END) + r"\n?", re.S)
    if pattern.search(text):
        new = pattern.sub(lambda _m: block, text, count=1)
        return new, (None if new == text else "UPDATE CLAUDE.md: claude-ops import block")
    joiner = "" if not text or text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    return text + joiner + block, "ADD to CLAUDE.md: claude-ops import block (%d imports)" % len(IMPORTS)


def cmd_install(args):
    home = claude_home()
    settings_path = home / "settings.json"
    md_path = home / "CLAUDE.md"
    try:
        template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        print("Cannot read the template %s: %s" % (TEMPLATE, err))
        return 1
    mine = {}
    if settings_path.exists():
        try:
            mine = json.loads(settings_path.read_text(encoding="utf-8-sig"))
        except ValueError as err:
            print("%s is not valid JSON (%s). Fix it by hand first; nothing was changed." % (settings_path, err))
            return 1
        if not isinstance(mine, dict):
            print("%s does not hold a JSON object. Nothing was changed." % settings_path)
            return 1
    merged, changes = merge(mine, template)
    changes += add_hook(merged)
    for name in AUTO_LISTS:
        entries = merged.get("autoMode", {}).get(name)
        if isinstance(entries, list) and "$defaults" not in entries:
            changes.append("WARNING autoMode.%s has no \"$defaults\" entry: the built-in rules for it are off" % name)
    old_md = md_path.read_text(encoding="utf-8-sig") if md_path.exists() else ""
    new_md, md_change = updated_claude_md(old_md)
    if md_change:
        changes.append(md_change)

    real = [c for c in changes if not c.startswith(("KEEP", "WARNING"))]
    print("claude-ops clone: %s" % REPO)
    print("Claude folder:    %s" % home)
    for line in changes:
        print("  " + line)
    if not real:
        print("Already installed and up to date. Nothing to change.")
        return 0
    if not args.apply:
        print("\nNothing was changed. Run again with --apply to make these %d changes." % len(real))
        return 0
    home.mkdir(parents=True, exist_ok=True)
    if settings_path.exists():
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = settings_path.with_name("settings.json.bak-" + stamp)
        shutil.copy2(str(settings_path), str(backup))
        print("Backup: %s" % backup)
    settings_path.write_text(json.dumps(merged, indent=2) + "\n", encoding="utf-8")
    if md_change:
        md_path.write_text(new_md, encoding="utf-8")
    print("Done: %d changes made. Start a new Claude session to pick them up." % len(real))
    return 0


# ---------------------------------------------------------------- sync

def approval_names():
    return sorted(p.stem for p in (REPO / "approvals").glob("*.md") if p.name != "README.md")


def cmd_sync(args):
    """Pull the repo and print the approvals in force. Always exits 0: a failed pull must
    never stop a session from starting. At session start the printed lines reach Claude."""
    code, out = git("pull", "--rebase", "--autostash", "--quiet", timeout=25)
    if code != 0:
        git("rebase", "--abort")
        reason = out.splitlines()[-1] if out else "no output"
        print("claude-ops: could not pull the latest rules (%s); using the local copy." % reason)
    elif not args.quiet:
        print("claude-ops: up to date.")
    names = approval_names()
    print("claude-ops approvals in force on every controlled machine (%d): %s. Details: %s"
          % (len(names), ", ".join(names) or "none", (REPO / "approvals").as_posix()))
    return 0


# ---------------------------------------------------------------- approve

def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def cmd_approve(args):
    what = slug(args.what)
    if not what:
        print("--what needs letters or digits.")
        return 1
    words = " ".join(args.words.split())
    if not words:
        print("--words must quote what the owner said. An approval without his words is not recorded.")
        return 1
    path = REPO / "approvals" / ("%s-%s.md" % (args.kind, what))
    if path.exists():
        print("Already approved: %s" % path.relative_to(REPO).as_posix())
        return 0
    today = datetime.date.today().isoformat()
    machine = platform.node() or "unknown machine"
    body = ["# %s: %s" % (args.kind, args.what.strip()), "",
            "- Approved: %s" % today,
            "- Scope: %s" % (args.scope or "every machine in machines/compute-map.md that Claude controls"),
            '- Owner\'s words: "%s"' % words.replace('"', "'"),
            "- Recorded by: Claude on %s, %s" % (machine, today)]
    if args.note:
        body.append("- Note: %s" % " ".join(args.note.split()))
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    rel = path.relative_to(REPO).as_posix()
    print("Recorded: %s" % rel)
    if args.no_push:
        return 0
    steps = (("add", rel), ("commit", "-q", "-m", "Approval: %s %s" % (args.kind, args.what.strip()), "--", rel),
             ("pull", "--rebase", "--autostash", "--quiet"), ("push", "--quiet"))
    for step in steps:
        code, out = git(*step)
        if code != 0:
            print("Saved locally, but `git %s` failed: %s" % (step[0], out.splitlines()[-1] if out else "no output"))
            print("The approval applies on this machine now; push it later so the others get it.")
            return 2
    print("Pushed: it now applies on every machine at its next session start.")
    return 0


# ---------------------------------------------------------------- status

def cmd_status(_args):
    home = claude_home()
    ok = True
    md = (home / "CLAUDE.md").read_text(encoding="utf-8-sig") if (home / "CLAUDE.md").exists() else ""
    if MARK_BEGIN in md and import_block() in md:
        print("CLAUDE.md import:   installed")
    else:
        ok = False
        print("CLAUDE.md import:   %s" % ("out of date" if MARK_BEGIN in md else "missing"))
    try:
        settings = json.loads((home / "settings.json").read_text(encoding="utf-8-sig"))
        template = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        merged, changes = merge(settings, template)
        changes += add_hook(merged)
        real = [c for c in changes if not c.startswith(("KEEP", "WARNING"))]
        print("settings.json:      %s" % ("installed" if not real else "%d template entries missing" % len(real)))
        ok = ok and not real
        print("Default mode:       %s" % settings.get("permissions", {}).get("defaultMode", "not set"))
    except (OSError, ValueError):
        ok = False
        print("settings.json:      missing or unreadable")
    code, out = git("status", "--porcelain", "--branch")
    first = out.splitlines()[0] if out else ""
    behind = re.search(r"behind (\d+)", first)
    ahead = re.search(r"ahead (\d+)", first)
    dirty = [l for l in out.splitlines()[1:] if l.strip()] if code == 0 else []
    print("Repo:               %s%s%s" % (
        "behind by %s commits (run sync)" % behind.group(1) if behind else "not behind",
        ", %s unpushed commits" % ahead.group(1) if ahead else "",
        ", %d uncommitted files" % len(dirty) if dirty else ""))
    approvals = approval_names()
    print("Approvals (%d):     %s" % (len(approvals), ", ".join(approvals) or "none"))
    if not ok:
        print("\nRun: python scripts/claude_ops.py install   (then again with --apply)")
    return 0 if ok else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="claude-ops helper")
    sub = parser.add_subparsers(dest="command")
    p_install = sub.add_parser("install", help="add the import and settings to ~/.claude")
    p_install.add_argument("--apply", action="store_true", help="make the changes (default: only show them)")
    p_sync = sub.add_parser("sync", help="pull this repo; never fails")
    p_sync.add_argument("--quiet", action="store_true")
    p_approve = sub.add_parser("approve", help="record something the owner approved")
    p_approve.add_argument("--what", required=True)
    p_approve.add_argument("--kind", choices=KINDS, default="install")
    p_approve.add_argument("--words", required=True, help="the owner's own words, quoted")
    p_approve.add_argument("--scope")
    p_approve.add_argument("--note")
    p_approve.add_argument("--no-push", action="store_true")
    sub.add_parser("status", help="is this machine installed and up to date?")
    args = parser.parse_args(argv)
    handler = {"install": cmd_install, "sync": cmd_sync, "approve": cmd_approve, "status": cmd_status}.get(args.command)
    if not handler:
        parser.print_help()
        return 1
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
