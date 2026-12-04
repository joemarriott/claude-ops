#!/usr/bin/env python3
"""Keeps a lab machine's unattended loops healthy and visible without the owner pasting commands.

    python ops_machine.py update-prompts [--whatif]   copy each loop's prompts from origin/main of its repo
    python ops_machine.py heartbeat [--print]         post this machine's state to the claude-ops issue "[status] <MACHINE>"
    python ops_machine.py supervise                   update-prompts, heartbeat, then ONE Claude run with
                                                      prompts/supervisor.md, then heartbeat again

Started by the scheduled task ClaudeOps-Supervisor, which the owner registers once per machine.
Loops are listed in machines/loops.json; only entries for this computer are touched.

Rules this file keeps:
- It never writes an empty or very short prompt, and never touches a repository's working files.
- It changes no scheduled task, account, key, firewall or Claude permission setting.
- A file named PAUSED in the state folder stops `supervise` until it is deleted.
- The Claude run uses the same permission mode as the other loops (auto); the deny rules of the
  user settings and of each repository still apply to it.
Standard library only. ASCII only.
"""
import argparse
import datetime
import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import claude_ops  # noqa: E402  (api, repo_slug)

LOOPS = REPO / "machines" / "loops.json"
PROMPT = REPO / "prompts" / "supervisor.md"
MIN_PROMPT = 200
BODY_LIMIT = 55000


def machine():
    return (os.environ.get("COMPUTERNAME") or socket.gethostname() or "").split(".")[0].upper()


def state_dir():
    base = os.environ.get("CLAUDE_OPS_STATE") or os.path.join(
        os.environ.get("LOCALAPPDATA") or str(Path.home()), "claude-ops")
    path = Path(base)
    path.mkdir(parents=True, exist_ok=True)
    return path


def run(args, cwd=None, timeout=120, stdin=None):
    """Run a command. Returns (exit code, stdout text, stderr text); never raises."""
    try:
        done = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as err:
        return 1, "", str(err)
    return (done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace"))


def my_loops(path=None, name=None):
    try:
        loops = json.loads(Path(path or LOOPS).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        print("cannot read loops file: %s" % err)
        return []
    me = (name or machine()).upper()
    return [loop for loop in loops if str(loop.get("machine", "")).upper() == me]


def wanted_prompt(repo, source):
    """The prompt as it is on origin/main, with Windows line ends; None when it cannot be read."""
    code, out, _ = run(["git", "-C", repo, "show", "origin/main:%s" % source])
    if code != 0 or not out.strip():
        return None
    return "\r\n".join(out.replace("\r\n", "\n").rstrip("\n").split("\n")) + "\r\n"


def installed(target):
    try:
        return Path(target).read_bytes().decode("utf-8", "replace")
    except OSError:
        return ""


def prompt_states(loop, fetch=True):
    """One (target, state, detail) per prompt: current, differs, unreadable, short, no-folder, no-repo."""
    repo = str(loop.get("repo", ""))
    prompts = loop.get("prompts") or []
    if not (Path(repo) / ".git").exists():
        return [(str(p.get("target", "")), "no-repo", repo) for p in prompts]
    if fetch:
        run(["git", "-C", repo, "fetch", "-q", "origin"], timeout=180)
    result = []
    for p in prompts:
        target, source = str(p.get("target", "")), str(p.get("source", ""))
        new = wanted_prompt(repo, source)
        if new is None:
            result.append((target, "unreadable", source))
        elif len(new) < MIN_PROMPT:
            result.append((target, "short", "%d characters" % len(new)))
        elif not Path(target).parent.is_dir():
            result.append((target, "no-folder", str(Path(target).parent)))
        elif new == installed(target):
            result.append((target, "current", ""))
        else:
            result.append((target, "differs", new))
    return result


def cmd_update_prompts(args):
    loops = my_loops(args.config)
    if not loops:
        print("no loops listed for %s" % machine())
        return 0
    for loop in loops:
        for target, state, detail in prompt_states(loop):
            if state == "current":
                continue
            if state != "differs":
                print("keep %s (%s: %s)" % (target, state, detail))
                continue
            old = len(installed(target))
            if args.whatif:
                print("would update %s (%d -> %d characters)" % (target, old, len(detail)))
                continue
            tmp = Path(target + ".new")
            tmp.write_bytes(detail.encode("utf-8"))
            os.replace(str(tmp), target)
            print("updated %s (%d -> %d characters)" % (target, old, len(detail)))
    return 0


def tail(path, lines):
    try:
        text = Path(path).read_bytes().decode("utf-8", "replace")
    except OSError:
        return None
    return "\n".join(text.replace("\r\n", "\n").rstrip("\n").split("\n")[-lines:])


def scheduled_tasks():
    """Scheduled tasks outside \\Microsoft\\ with their last and next run; [] when it cannot be read."""
    script = ("Get-ScheduledTask | Where-Object { $_.TaskPath -notlike '\\Microsoft\\*' } | ForEach-Object { "
              "$i = $_ | Get-ScheduledTaskInfo; [pscustomobject]@{ name = $_.TaskName; state = [string]$_.State; "
              "last = $i.LastRunTime.ToString('s'); result = $i.LastTaskResult; "
              "next = $(if ($i.NextRunTime) { $i.NextRunTime.ToString('s') } else { '' }) } } | ConvertTo-Json -Compress")
    code, out, _ = run(["powershell", "-NoProfile", "-Command", script], timeout=90)
    if code != 0 or not out.strip():
        return []
    try:
        data = json.loads(out)
    except ValueError:
        return []
    return data if isinstance(data, list) else [data]


def loop_report(loop):
    lines = ["### Loop: %s" % loop.get("name", "?")]
    folder = None
    for target, state, detail in prompt_states(loop):
        folder = folder or Path(target).parent
        note = "" if state in ("current", "differs") else " (%s)" % detail
        lines.append("- prompt `%s`: %s%s" % (Path(target).name, "NOT CURRENT" if state == "differs" else state, note))
    if folder is not None:
        if (folder / "PAUSED").exists():
            lines.append("- **PAUSED file present**: %s" % (tail(folder / "PAUSED", 2) or "").replace("\n", " "))
        logs = sorted((folder / "logs").glob("*.log"), key=lambda f: f.name)[-6:] if (folder / "logs").is_dir() else []
        for log in logs:
            last = (tail(log, 1) or "").strip()[:160]
            lines.append("- log `%s`: %s" % (log.name, last or "(running or empty)"))
    state = tail(Path(str(loop.get("repo", ""))) / ".temp" / "autopilot" / "state.md", 14)
    if state:
        lines += ["", "Last state entries:", "```", state[:3000], "```"]
    return lines


def build_report(loops=None, now=None):
    now = now or datetime.datetime.now().astimezone()
    lines = ["Written by `ops_machine.py heartbeat` on %s at %s. Machine-made; replaced on every run."
             % (machine(), now.strftime("%Y-%m-%d %H:%M %z")), ""]
    tasks = scheduled_tasks()
    if tasks:
        lines += ["### Scheduled tasks", "| Task | State | Last run | Result | Next run |", "|---|---|---|---|---|"]
        for t in tasks:
            lines.append("| %s | %s | %s | %s | %s |" % (t.get("name"), t.get("state"), t.get("last"),
                                                        t.get("result"), t.get("next")))
        lines.append("")
    code, out, _ = run(["net", "use"], timeout=30)
    if code == 0:
        drives = [l.strip() for l in out.splitlines() if "\\\\" in l]
        lines += ["### Network drives (as seen by a scheduled run)"] + ["- `%s`" % d for d in drives or ["none"]] + [""]
    for loop in (my_loops() if loops is None else loops):
        lines += loop_report(loop) + [""]
    sup = tail(state_dir() / "supervisor-last.txt", 30)
    if sup:
        lines += ["### Last supervisor run", "```", sup[:4000], "```"]
    return "\n".join(lines)[:BODY_LIMIT]


def post_report(body):
    """Create or replace the body of the open issue "[status] <MACHINE>" (label status)."""
    slug = claude_ops.repo_slug()
    if not slug:
        return "cannot tell which GitHub repository this clone is"
    title = "[status] %s" % machine()
    issues, err = claude_ops.api("GET", "repos/%s/issues?state=open&labels=status&per_page=100" % slug)
    if err:
        return err
    for issue in issues or []:
        if issue.get("title") == title and "pull_request" not in issue:
            _, err = claude_ops.api("PATCH", "repos/%s/issues/%s" % (slug, issue["number"]), {"body": body})
            return err
    _, err = claude_ops.api("POST", "repos/%s/issues" % slug, {"title": title, "body": body, "labels": ["status"]})
    return err


def cmd_heartbeat(args):
    body = build_report()
    if args.print:
        print(body)
        return 0
    err = post_report(body)
    print("heartbeat: %s" % (err or "posted"))
    return 0


def runs_today(folder, today):
    return len(list(Path(folder).glob("supervisor-%s-*.log" % today)))


def cmd_supervise(args):
    folder = state_dir()
    if (folder / "PAUSED").exists():
        print("PAUSED file present in %s; nothing done" % folder)
        return 0
    lock = folder / "supervisor.lock"
    try:
        age = (datetime.datetime.now().timestamp() - lock.stat().st_mtime) / 60
        if age < args.lock_minutes:
            print("another supervisor run is going (lock %d minutes old)" % age)
            return 0
        lock.unlink()
    except OSError:
        pass
    try:
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
    except OSError:
        print("another supervisor run took the lock")
        return 0
    try:
        claude_ops.git("pull", "-q", "--ff-only")
        cmd_update_prompts(argparse.Namespace(config=None, whatif=False))
        print("heartbeat: %s" % (post_report(build_report()) or "posted"))
        now = datetime.datetime.now()
        today = now.strftime("%Y%m%d")
        if runs_today(folder, today) >= args.daily_cap:
            print("daily cap of %d supervisor runs reached; no Claude run" % args.daily_cap)
            return 0
        try:
            prompt = PROMPT.read_text(encoding="utf-8")
        except OSError as err:
            print("no supervisor prompt: %s" % err)
            return 0
        if len(prompt) < MIN_PROMPT:
            print("supervisor prompt too short; no Claude run")
            return 0
        prompt += ("\n\nThis machine: %s. State folder: %s. claude-ops clone: %s.\n\nCurrent machine report:\n\n%s\n"
                   % (machine(), folder, REPO, build_report()))
        log = folder / ("supervisor-%s-%s.log" % (today, now.strftime("%H%M%S")))
        exe = shutil.which(args.claude) or args.claude
        head = ["cmd", "/c", exe] if exe.lower().endswith((".cmd", ".bat")) else [exe]
        code, out, err = run(head + ["-p", "--permission-mode", "auto", "--model", args.model,
                                     "--effort", args.effort], cwd=str(REPO), timeout=args.minutes * 60,
                             stdin=prompt.encode("utf-8"))
        log.write_text(out + ("\n--- stderr ---\n" + err if err.strip() else "") + "\nexit code: %s\n" % code,
                       encoding="utf-8")
        (folder / "supervisor-last.txt").write_text(
            "%s exit code %s\n%s" % (now.strftime("%Y-%m-%d %H:%M"), code, out[-3500:]), encoding="utf-8")
        for old in sorted(folder.glob("supervisor-*.log"))[:-60]:
            old.unlink()
        print("supervisor run finished, exit code %s" % code)
        print("heartbeat: %s" % (post_report(build_report()) or "posted"))
        return 0
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("update-prompts")
    p.add_argument("--config")
    p.add_argument("--whatif", action="store_true")
    p.set_defaults(func=cmd_update_prompts)
    p = sub.add_parser("heartbeat")
    p.add_argument("--print", action="store_true")
    p.set_defaults(func=cmd_heartbeat)
    p = sub.add_parser("supervise")
    p.add_argument("--daily-cap", type=int, default=16)
    p.add_argument("--lock-minutes", type=int, default=90)
    p.add_argument("--minutes", type=int, default=50)
    p.add_argument("--model", default="sonnet")
    p.add_argument("--effort", default="medium")
    p.add_argument("--claude", default="claude")
    p.set_defaults(func=cmd_supervise)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
