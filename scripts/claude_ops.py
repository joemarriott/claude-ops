#!/usr/bin/env python3
"""claude-ops helper: install on a machine, sync, record an approval, show status.

    python scripts/claude_ops.py install            show what would change in ~/.claude (changes nothing)
    python scripts/claude_ops.py install --apply    make the changes (a dated backup of settings.json is kept)
    python scripts/claude_ops.py sync [--quiet]     pull this repo (run at session start; never fails a session)
    python scripts/claude_ops.py approve --what ffmpeg --kind install --words "the owner's words"
    python scripts/claude_ops.py status             is this machine installed and up to date?
    python scripts/claude_ops.py decide ...         file a design decision for the owner (see decisions/README.md)
    python scripts/claude_ops.py decisions          list decisions waiting (--answered: answered, not yet applied)
    python scripts/claude_ops.py applied --number N --where "PR 12"   mark an answered decision as applied
    python scripts/claude_ops.py idea --project hyptnetik --words "the owner's idea, in his words"   file an idea
    python scripts/claude_ops.py ideas [--project P] [--full]         list ideas no project has taken in yet
    python scripts/claude_ops.py took --number N --where "roadmap item or PR"   close an idea once it is in the project's queue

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
IMPORTS = ["rules/standing-rules.md", "machines/compute-map.md", "projects/README.md"]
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


# ---------------------------------------------------------------- decisions inbox

PROJECTS = ("hyptnetik", "ai-gateway", "composer", "general")


def repo_slug():
    """owner/name of this repo, from its origin remote (or CLAUDE_OPS_REPO)."""
    override = os.environ.get("CLAUDE_OPS_REPO")
    if override:
        return override
    code, out = git("remote", "get-url", "origin")
    found = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", out.strip()) if code == 0 else None
    return found.group(1) if found else None


def api(method, path, payload=None):
    """Call the GitHub REST API through the GitHub CLI (works on the lab machines and in cloud
    sessions alike). Returns (data, error); never raises. Only issue endpoints of this repo are used."""
    args = ["gh", "api", "-X", method, path]
    if payload is not None:
        args += ["--input", "-"]
    try:
        done = subprocess.run(args, input=json.dumps(payload) if payload is not None else None,
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as err:
        return None, str(err)
    if done.returncode != 0:
        return None, one_line(done.stderr or done.stdout)[:300] or "gh api failed"
    try:
        return json.loads(done.stdout or "null"), None
    except ValueError:
        return None, "GitHub returned something that is not JSON"


def one_line(text):
    return " ".join((text or "").split())


def answer_of(issue):
    """The latest comment whose first line starts 'Answer:', or None."""
    for comment in reversed(issue.get("comments_list") or []):
        first = (comment.get("body") or "").strip().splitlines()[:1]
        if first and first[0].lower().startswith("answer:"):
            return first[0][len("answer:"):].strip()
    return None


def label_names(issue):
    return [l.get("name") for l in issue.get("labels") or [] if isinstance(l, dict)]


def with_comments(slug, issue):
    """Attach the issue's comments (one extra call, only when it has any)."""
    issue["comments_list"] = []
    if issue.get("comments"):
        data, err = api("GET", "repos/%s/issues/%s/comments?per_page=100" % (slug, issue.get("number")))
        if data is None:
            return err
        issue["comments_list"] = data
    return None


def fetch_decisions(slug, project=None):
    """Open issues labelled `decide` (and the project's label), each with its comments."""
    # GitHub's issue list can lag a few seconds behind a create or close, so a decision filed twice
    # within seconds may not be caught as a duplicate, and a just-closed one may still be listed.
    wanted = {"decide"} | ({"project:" + project} if project else set())
    found, page = [], 1
    while True:
        data, err = api("GET", "repos/%s/issues?state=open&per_page=100&page=%d" % (slug, page))
        if data is None:
            return None, err
        found += [i for i in data if "pull_request" not in i and wanted <= set(label_names(i))]
        if len(data) < 100:
            break
        page += 1
    for issue in found:
        err = with_comments(slug, issue)
        if err:
            return None, err
    return found, None


def cmd_decide(args):
    slug = repo_slug()
    if not slug:
        print("Cannot tell which GitHub repo this clone belongs to (no origin remote).")
        return 1
    title = one_line(args.title)
    options = [one_line(o) for o in args.option if one_line(o)]
    if not title or not one_line(args.context) or not one_line(args.recommend):
        print("--title, --context and --recommend are all needed. Nothing was filed.")
        return 1
    if not 2 <= len(options) <= 4:
        print("Give two to four --option entries (got %d). Nothing was filed." % len(options))
        return 1
    existing, err = fetch_decisions(slug, args.project)
    if existing is None:
        print("Could not read the inbox (%s). Nothing was filed." % err)
        return 1
    full_title = "[%s] %s" % (args.project, title)
    for issue in existing:
        if one_line(issue.get("title")).lower() == full_title.lower():
            print("Already waiting as #%s: %s" % (issue.get("number"), full_title))
            return 0
    body = ["Project: %s" % args.project,
            "Blocks: %s" % (one_line(args.blocks) or "nothing named"),
            "Filed by: Claude on %s, %s" % (platform.node() or "unknown machine", datetime.date.today().isoformat()),
            "", "Context: %s" % one_line(args.context), "", "Options:"]
    body += ["- %s" % o for o in options]
    body += ["", "Recommendation: %s" % one_line(args.recommend),
             "Default if no answer: %s" % (one_line(args.default) or "none; this waits for the owner")]
    created, err = api("POST", "repos/%s/issues" % slug,
                       {"title": full_title, "body": "\n".join(body) + "\n",
                        "labels": ["decide", "project:" + args.project]})
    if created is None:
        print("Could not file the decision: %s" % err)
        return 1
    print("Filed: #%s %s" % (created.get("number"), created.get("html_url", "")))
    print("Now mark the item as waiting in the project queue and take the next item.")
    return 0


def cmd_decisions(args):
    slug = repo_slug()
    if not slug:
        print("Cannot tell which GitHub repo this clone belongs to (no origin remote).")
        return 1
    issues, err = fetch_decisions(slug, args.project)
    if issues is None:
        print("Could not read the inbox: %s" % err)
        return 1
    rows = []
    for issue in sorted(issues, key=lambda i: i.get("number", 0)):
        answer = answer_of(issue)
        if args.all or (answer is not None) == bool(args.answered):
            rows.append((issue, answer))
    kind = "open" if args.all else ("answered, waiting to be applied" if args.answered else "waiting for the owner")
    print("%d decision%s %s%s." % (len(rows), "" if len(rows) == 1 else "s", kind,
                                   " for " + args.project if args.project else ""))
    for issue, answer in rows:
        print("#%s %s" % (issue.get("number"), one_line(issue.get("title"))))
        if answer is not None:
            print("    Answer: %s" % answer)
        if args.full:
            for line in (issue.get("body") or "").splitlines():
                print("    | " + line)
    orphans = orphan_ideas(issues)
    if orphans and not args.project:
        print("")
        print("WARNING: %d idea%s with no project label, so no worker will take %s in. Add `project:<name>` "
              "(file ideas with the `idea` command, not raw gh): %s" % (
                  len(orphans), "" if len(orphans) == 1 else "s", "it" if len(orphans) == 1 else "them",
                  ", ".join("#%s" % o.get("number") for o in orphans)))
    return 0


def cmd_applied(args):
    slug = repo_slug()
    where = one_line(args.where)
    if not slug or not where:
        print("--where must say where the answer was applied (a PR or commit). Nothing was changed.")
        return 1
    issue, err = api("GET", "repos/%s/issues/%d" % (slug, args.number))
    if issue is None:
        print("Could not read issue #%s: %s" % (args.number, err))
        return 1
    if "decide" not in label_names(issue):
        print("Issue #%s is not a decision (no `decide` label). Nothing was changed." % args.number)
        return 1
    err = with_comments(slug, issue)
    if err:
        print("Could not read the comments of #%s: %s" % (args.number, err))
        return 1
    if answer_of(issue) is None:
        print("Issue #%s has no Answer yet, so it cannot be applied. Nothing was changed." % args.number)
        return 1
    if issue.get("state") == "closed":
        print("Issue #%s is already closed." % args.number)
        return 0
    _done, err = api("POST", "repos/%s/issues/%d/comments" % (slug, args.number), {"body": "Applied in %s." % where})
    if err is None:
        _done, err = api("PATCH", "repos/%s/issues/%d" % (slug, args.number), {"state": "closed"})
    if err is not None:
        print("Could not close issue #%s: %s" % (args.number, err))
        return 1
    print("Closed #%s as applied in %s." % (args.number, where))
    return 0


# ---------------------------------------------------------------- ideas (intake)

def fetch_labelled(slug, label, project=None):
    """Open issues carrying `label` (and the project's label). Returns (issues, error)."""
    wanted = {label} | ({"project:" + project} if project else set())
    found, page = [], 1
    while True:
        data, err = api("GET", "repos/%s/issues?state=open&per_page=100&page=%d" % (slug, page))
        if data is None:
            return None, err
        found += [i for i in data if "pull_request" not in i and wanted <= set(label_names(i))]
        if len(data) < 100:
            break
        page += 1
    return found, None


def cmd_idea(args):
    slug = repo_slug()
    words = one_line(args.words)
    if not slug or not words:
        print("--words must hold the owner's idea in his own words. Nothing was filed.")
        return 1
    title = one_line(args.title) or (words if len(words) <= 90 else words[:87] + "...")
    body = ["Project: %s" % args.project,
            "Filed by: Claude on %s, %s" % (platform.node() or "unknown machine", datetime.date.today().isoformat()),
            "", "Owner's words:", "> %s" % words]
    if one_line(args.note):
        body += ["", "Note from the session that filed it (not the owner's words): %s" % one_line(args.note)]
    created, err = api("POST", "repos/%s/issues" % slug,
                       {"title": "[%s] Idea: %s" % (args.project, title), "body": "\n".join(body) + "\n",
                        "labels": ["idea", "project:" + args.project]})
    if created is None:
        print("Could not file the idea: %s" % err)
        return 1
    print("Filed: #%s %s" % (created.get("number"), created.get("html_url", "")))
    return 0


def orphan_ideas(issues):
    """Idea issues with no `project:` label: no project's intake would ever take them."""
    return [i for i in issues if not any(n.startswith("project:") for n in label_names(i))]


def cmd_ideas(args):
    slug = repo_slug()
    if not slug:
        print("Cannot tell which GitHub repo this clone belongs to (no origin remote).")
        return 1
    issues, err = fetch_labelled(slug, "idea", args.project)
    if issues is None:
        print("Could not read the ideas: %s" % err)
        return 1
    print("%d idea%s not yet taken into a project queue%s." % (len(issues), "" if len(issues) == 1 else "s",
                                                             " for " + args.project if args.project else ""))
    for issue in sorted(issues, key=lambda i: i.get("number", 0)):
        print("#%s %s" % (issue.get("number"), one_line(issue.get("title"))))
        if args.full:
            for line in (issue.get("body") or "").splitlines():
                print("    | " + line)
    return 0


def cmd_took(args):
    slug = repo_slug()
    where = one_line(args.where)
    if not slug or not where:
        print("--where must name the roadmap item or pull request the idea became. Nothing was changed.")
        return 1
    issue, err = api("GET", "repos/%s/issues/%d" % (slug, args.number))
    if issue is None:
        print("Could not read issue #%s: %s" % (args.number, err))
        return 1
    if "idea" not in label_names(issue):
        print("Issue #%s is not an idea (no `idea` label). Nothing was changed." % args.number)
        return 1
    if issue.get("state") == "closed":
        print("Issue #%s is already closed." % args.number)
        return 0
    _done, err = api("POST", "repos/%s/issues/%d/comments" % (slug, args.number), {"body": "Taken into the queue as %s." % where})
    if err is None:
        _done, err = api("PATCH", "repos/%s/issues/%d" % (slug, args.number), {"state": "closed"})
    if err is not None:
        print("Could not close issue #%s: %s" % (args.number, err))
        return 1
    print("Closed #%s: taken into the queue as %s." % (args.number, where))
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
    p_decide = sub.add_parser("decide", help="file a design decision for the owner")
    p_decide.add_argument("--project", required=True, choices=PROJECTS)
    p_decide.add_argument("--title", required=True, help="the question, one sentence")
    p_decide.add_argument("--context", required=True)
    p_decide.add_argument("--option", action="append", default=[], help="repeat: 2 to 4 options")
    p_decide.add_argument("--recommend", required=True)
    p_decide.add_argument("--blocks", default="")
    p_decide.add_argument("--default", default="")
    p_list = sub.add_parser("decisions", help="list decisions in the inbox")
    p_list.add_argument("--project", choices=PROJECTS)
    p_list.add_argument("--answered", action="store_true", help="answered but not yet applied")
    p_list.add_argument("--all", action="store_true", help="every open decision")
    p_list.add_argument("--full", action="store_true", help="include each issue's text")
    p_applied = sub.add_parser("applied", help="close an answered decision once it is applied")
    p_applied.add_argument("--number", required=True, type=int)
    p_applied.add_argument("--where", required=True)
    p_idea = sub.add_parser("idea", help="file an idea from the owner for a project")
    p_idea.add_argument("--project", required=True, choices=PROJECTS)
    p_idea.add_argument("--words", required=True, help="the owner's own words")
    p_idea.add_argument("--title", default="")
    p_idea.add_argument("--note", default="")
    p_ideas = sub.add_parser("ideas", help="list ideas not yet taken into a project queue")
    p_ideas.add_argument("--project", choices=PROJECTS)
    p_ideas.add_argument("--full", action="store_true")
    p_took = sub.add_parser("took", help="close an idea once it is in the project's queue")
    p_took.add_argument("--number", required=True, type=int)
    p_took.add_argument("--where", required=True)
    args = parser.parse_args(argv)
    handler = {"install": cmd_install, "sync": cmd_sync, "approve": cmd_approve, "status": cmd_status,
               "decide": cmd_decide, "decisions": cmd_decisions, "applied": cmd_applied,
               "idea": cmd_idea, "ideas": cmd_ideas, "took": cmd_took}.get(args.command)
    if not handler:
        parser.print_help()
        return 1
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())
