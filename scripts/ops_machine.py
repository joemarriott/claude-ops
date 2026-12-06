#!/usr/bin/env python3
"""Keeps a lab machine's unattended loops healthy and visible without the owner pasting commands.

    python ops_machine.py update-prompts [--whatif]   copy each loop's prompts from origin/main of its repo
    python ops_machine.py heartbeat [--print]         post this machine's state to the claude-ops issue "[status] <MACHINE>"
                                                      and each loop's roadmap queue to "[queue] <owner> project <n>"
    python ops_machine.py supervise                   update-prompts, heartbeat, a no-model gate (ops requests, newly answered
                                                      decisions, open PRs, failed loop logs, report due, 6 h heartbeat), then
                                                      ONE Claude run with prompts/supervisor.md only if the gate opens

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


def overnight_tally(loops, now=None):
    """Per loop: runs started in the last 22:00-08:00 window and how each ended, counted from log files (#99)."""
    now = now or datetime.datetime.now().astimezone()
    end = now.replace(hour=8, minute=0, second=0, microsecond=0)
    if now < end:
        end -= datetime.timedelta(days=1)
    start = end - datetime.timedelta(hours=10)
    rows = []
    for loop in loops:
        folder = None
        for target, _state, _detail in prompt_states(loop, fetch=False):
            folder = Path(target).parent
            break
        logs = (folder / "logs") if folder else None
        if not logs or not logs.is_dir():
            continue
        runs = ok = bad = 0
        for log in logs.glob("*.log"):
            when = datetime.datetime.fromtimestamp(log.stat().st_mtime).astimezone()
            if not start <= when < end:
                continue
            last = (tail(log, 1) or "").strip().lower()
            if not last.startswith("exit code"):
                continue
            runs += 1
            if last.endswith(": 0"):
                ok += 1
            else:
                bad += 1
        rows.append("| %s | %d | %d | %d |" % (loop.get("name", "?"), runs, ok, bad))
    if not rows:
        return []
    return ["### Overnight (%s 22:00 to %s 08:00), from log files" % (start.strftime("%m-%d"), end.strftime("%m-%d")),
            "| Loop | Runs finished | Exit 0 | Failed |", "|---|---|---|---|"] + rows + [
            "Skip reasons and items done are in each loop's state entries above.", ""]


def approved_not_built(path=None):
    """Lines of the 'Approved, not built' table from machines/approved-not-built.md (empty if none)."""
    path = Path(path) if path else Path(__file__).resolve().parent.parent / "machines" / "approved-not-built.md"
    try:
        rows = [l.rstrip() for l in path.read_text(encoding="utf-8").splitlines() if l.startswith("|")]
    except OSError:
        return []
    return ["### Approved, not built"] + rows + [""] if len(rows) > 2 else []


def tixldev_state():
    """One line from Get-TixlDevState.ps1 (WinRM read-only probe), or None when it cannot run."""
    script = Path(__file__).with_name("Get-TixlDevState.ps1")
    code, out, err = run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], timeout=90)
    line = (out or "").strip().splitlines()
    return line[-1] if code == 0 and line else None


def gpu_waiting(draft_prs, items, tixldev=None):
    """The 'Waiting for a GPU' lines: draft PRs (they wait on a look check or render) and project items whose
    'waiting on' field names the GPU or the 5070 Ti. Either argument None means that source could not be read."""
    lines = ["### Waiting for a GPU"]
    if draft_prs is None and items is None:
        return lines + ["- count unknown: neither draft pull requests nor the queue could be read on this machine", ""]
    waits = [f for f in (items or []) if any(k in field(f, "waitingon", "waiting on").lower() for k in ("gpu", "5070"))]
    drafts = draft_prs or []
    top = ["#%s %s" % (d.get("number"), str(d.get("title"))[:80]) for d in drafts[:3]] +           [field(w, "title")[:80] for w in waits[:3]]
    lines.append("- **%d** draft pull requests and **%d** queue items wait on a GPU look check or render%s"
                 % (len(drafts), len(waits), "" if draft_prs is not None and items is not None else " (one source unreadable)"))
    lines += ["- top three: " + ("; ".join(top[:3]) if top else "none")]
    lines += ["- TixlDev idle?: " + (tixldev or "not checked from here (probe could not run; see claude-ops #107)"), ""]
    return lines


def draft_prs(repo):
    """Open draft pull requests via REST (`gh pr list` uses GraphQL, whose hourly limit the loops exhaust)."""
    code, out, _ = run(["gh", "api", "repos/{owner}/{repo}/pulls?state=open&per_page=100", "--paginate",
                        "--jq", ".[] | select(.draft) | {number, title}"], cwd=repo, timeout=60)
    if code != 0:
        return None
    try:
        return [json.loads(l) for l in out.splitlines() if l.strip()]
    except ValueError:
        return None


WORKERS = (("ai-hypt-c1", "10.60.0.21"), ("ai-hypt-c2", "10.60.0.22"))
WORKER_PROBE = "uptime -p; nproc; ps -eo etime,pcpu,comm --sort=-pcpu | head -4"


def workers_state(workers=WORKERS):
    """Read-only look at the Linux compile workers over SSH (key login as the user the loops use): uptime and the
    busiest processes by name only (never arguments, which could carry a token). A worker that cannot be reached
    says so; that is itself a finding."""
    lines = ["### Compile workers"]
    for name, host in workers:
        code, out, err = run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "StrictHostKeyChecking=accept-new",
                              "hypt@" + host, WORKER_PROBE], timeout=40)
        if code != 0:
            reason = ((err or out or "").strip().splitlines() or ["no output"])[-1][:120]
            lines.append("- `%s` (%s): **not reachable from here**: %s" % (name, host, reason))
            continue
        body = [l.strip() for l in (out or "").strip().splitlines() if l.strip()]
        lines.append("- `%s` (%s): %s" % (name, host, " | ".join(body[:2]) or "no output"))
        lines += ["  - busiest: " + "; ".join(" ".join(l.split()[:3]) for l in body[3:6]) if len(body) > 3 else "  - busiest: unknown"]
    return lines + [""]


SNAPSHOT_REPOS = ("joemarriott/claude-ops", "HyptNetik/hyptnetik", "HyptNetik/show-catalogue",
                  "infinitron-com/ai-gateway", "infinitron-com/offload-mcp")


def snapshot_lines(now=None, fetch=None):
    """One plain section at the TOP of the heartbeat for a reader that cannot call the GitHub API (Microsoft Copilot
    reads this page through a Power Automate copy). Read-only REST: decisions waiting (open, label `decide`, no
    `answered`) with links, and open and draft pull requests per repository. A read that fails says so, so a gap
    is never mistaken for zero."""
    fetch = fetch or claude_ops.api
    now = now or datetime.datetime.now().astimezone()
    lines = ["### Snapshot (read this first)", "Taken %s. Every number below was read live from GitHub at that time."
             % now.strftime("%Y-%m-%d %H:%M %z"), ""]
    slug = claude_ops.repo_slug()
    waiting = None
    if slug:
        data, err = fetch("GET", "repos/%s/issues?state=open&labels=decide&per_page=100" % slug)
        if err is None:
            waiting = [i for i in data or [] if "pull_request" not in i
                       and "answered" not in [l.get("name") for l in i.get("labels", [])]]
    if waiting is None:
        lines += ["**Decisions waiting on the owner:** unknown (the read failed)", ""]
    else:
        lines.append("**Decisions waiting on the owner: %d**" % len(waiting))
        lines += ["- #%s %s %s" % (i.get("number"), claude_ops.one_line(i.get("title"))[:140], i.get("html_url", ""))
                  for i in sorted(waiting, key=lambda i: i.get("number", 0))]
        lines.append("")
    lines += ["**Open pull requests**", "| Repository | Open | Drafts |", "|---|---|---|"]
    for repo in SNAPSHOT_REPOS:
        prs, err = fetch("GET", "repos/%s/pulls?state=open&per_page=100" % repo)
        if err is not None:
            lines.append("| %s | unknown | unknown |" % repo)
        else:
            lines.append("| %s | %d | %d |" % (repo, len(prs or []), len([p for p in prs or [] if p.get("draft")])))
    return lines + [""]


def protocol_lines(path=None):
    """The decision protocol (decisions/README.md) for a reader that cannot open the repo, placed right after the
    Snapshot. Read from this checkout; a missing file says so. The long standing rules are not copied: that
    reader only reports, it never works the queue."""
    path = Path(path) if path else Path(__file__).resolve().parent.parent / "decisions" / "README.md"
    try:
        text = path.read_text(encoding="utf-8").strip()
    except OSError:
        return ["### Decision protocol (reference)", "unknown (decisions/README.md could not be read)", ""]
    return ["### Decision protocol (reference, copied from decisions/README.md)", text, ""]


def build_report(loops=None, now=None, snapshot=None):
    now = now or datetime.datetime.now().astimezone()
    lines = ["Written by `ops_machine.py heartbeat` on %s at %s. Machine-made; replaced on every run."
             % (machine(), now.strftime("%Y-%m-%d %H:%M %z")), ""]
    lines += snapshot if snapshot is not None else (snapshot_lines(now) if loops is None else [])
    if loops is None:
        lines += protocol_lines()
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
    for loop in (my_loops() if loops is None else loops):
        if loop.get("name") == "hyptnetik" and loop.get("repo"):
            queue = loop.get("queue") or {}
            lines += gpu_waiting(draft_prs(loop["repo"]), project_items(queue.get("project_owner"), queue.get("project_number"))
                                 if queue.get("project_number") else None, tixldev_state())
    lines += overnight_tally(my_loops() if loops is None else loops, now)
    lines += workers_state()
    lines += approved_not_built()
    sup = tail(state_dir() / "supervisor-last.txt", 30)
    if sup:
        lines += ["### Last supervisor run", "```", sup[:4000], "```"]
    return "\n".join(lines)[:BODY_LIMIT]


def field(item, *names):
    """A project item's field by name, ignoring case and spaces (gh spells them several ways)."""
    wanted = {n.replace(" ", "").lower() for n in names}
    for key, value in item.items():
        if key.replace(" ", "").replace("_", "").lower() in wanted:
            if isinstance(value, dict):
                value = value.get("name") or value.get("title") or value.get("text") or ""
            return "" if value is None else str(value)
    return ""


def project_items(owner, number):
    """Items of a GitHub project through the GitHub CLI on this machine; None when it cannot be read."""
    code, out, _ = run(["gh", "project", "item-list", str(number), "--owner", owner, "--format", "json",
                        "--limit", "800"], timeout=180)
    if code != 0:
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    return data.get("items") if isinstance(data, dict) else data


def rank_of(item):
    try:
        return float(field(item, "rank") or 500)
    except ValueError:
        return 500.0


def queue_report(owner, number, items, now=None):
    """What a loop can take without the owner, and what waits on him, from a project's items."""
    now = now or datetime.datetime.now().astimezone()
    lines = ["Roadmap project %s of %s, written by `ops_machine.py` on %s at %s. Machine-made; replaced on every run."
             % (number, owner, machine(), now.strftime("%Y-%m-%d %H:%M %z")), ""]
    if items is None:
        return "\n".join(lines + ["The project could not be read on this machine (`gh project item-list` failed)."])
    rows = []
    for item in items:
        status = field(item, "status") or "(none)"
        group = " / ".join(x for x in (field(item, "release"), field(item, "gen6phase", "gen 6 phase", "phase")) if x)
        rows.append({"title": field(item, "title")[:110], "status": status, "group": group or "(no release)",
                     "area": field(item, "area") or "(no area)", "waiting": field(item, "waitingon", "waiting on"),
                     "rank": rank_of(item)})
    open_rows = [r for r in rows if r["status"].lower() not in ("done", "closed", "dropped")]
    todo = [r for r in open_rows if r["status"].lower() == "todo"]
    free = sorted((r for r in todo if not r["waiting"]), key=lambda r: (r["group"], r["rank"]))
    waiting = [r for r in open_rows if r["waiting"]]
    lines += ["**%d items, %d open. Todo with nothing waiting (a worker can take them): %d. Waiting on something: %d. In progress: %d.**"
              % (len(rows), len(open_rows), len(free), len(waiting),
                 len([r for r in open_rows if r["status"].lower() == "in progress"])), ""]

    def table(title, key, source):
        counts = {}
        for r in source:
            counts[r[key]] = counts.get(r[key], 0) + 1
        out = ["### %s" % title, "| | Count |", "|---|---|"]
        return out + ["| %s | %d |" % (k, v) for k, v in sorted(counts.items(), key=lambda kv: -kv[1])] + [""]

    lines += table("Takeable Todo items by release", "group", free)
    lines += table("Takeable Todo items by area", "area", free)
    lines += table("Open items that wait, by what they wait on", "waiting", waiting)
    lines += ["### Next takeable items (release, rank order; first 40)"]
    lines += ["- [%s, rank %g, %s] %s" % (r["group"], r["rank"], r["area"], r["title"]) for r in free[:40]] or ["- none"]
    lines += ["", "### Waiting items (first 40)"]
    lines += ["- [%s] waits on **%s**: %s" % (r["group"], r["waiting"], r["title"]) for r in waiting[:40]] or ["- none"]
    return "\n".join(lines)[:BODY_LIMIT]


def post_issue(title, body):
    """Create or replace the body of the open issue with this title (label status)."""
    slug = claude_ops.repo_slug()
    if not slug:
        return "cannot tell which GitHub repository this clone is"
    issues, err = claude_ops.api("GET", "repos/%s/issues?state=open&labels=status&per_page=100" % slug)
    if err:
        return err
    for issue in issues or []:
        if issue.get("title") == title and "pull_request" not in issue:
            _, err = claude_ops.api("PATCH", "repos/%s/issues/%s" % (slug, issue["number"]), {"body": body})
            return err
    _, err = claude_ops.api("POST", "repos/%s/issues" % slug, {"title": title, "body": body, "labels": ["status"]})
    return err


def post_queues(loops=None):
    """Post one "[queue] <owner> project <n>" issue per project named in this machine's loops."""
    seen, results = set(), []
    for loop in (my_loops() if loops is None else loops):
        queue = loop.get("queue") or {}
        key = (queue.get("project_owner"), queue.get("project_number"))
        if not all(key) or key in seen:
            continue
        seen.add(key)
        err = post_issue("[queue] %s project %s" % key, queue_report(key[0], key[1], project_items(*key)))
        results.append("queue %s/%s: %s" % (key[0], key[1], err or "posted"))
    return results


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
    for line in post_queues():
        print(line)
    return 0


def runs_today(folder, today):
    return len(list(Path(folder).glob("supervisor-%s-*.log" % today)))


GATE_HEARTBEAT_HOURS = 6
REPORT_AFTER = (6, 45)


def latest_exit_codes(loops):
    """{loop name: exit code of its newest log} for logs that end in 'exit code: N'."""
    found = {}
    for loop in loops:
        for prompt in loop.get("prompts", []):
            logs = Path(prompt["target"]).parent / "logs"
            files = sorted(logs.glob("*.log"), key=lambda f: f.name) if logs.is_dir() else []
            files = [f for f in files if not f.name.startswith("music-")]
            last = (tail(files[-1], 1) or "") if files else ""
            if last.strip().lower().startswith("exit code:"):
                found[loop.get("name", "?")] = last.split(":", 1)[1].strip()
            break
    return found


def gate_reasons(now, ops_open, answered, open_prs, exit_codes, report_today, state):
    """Reasons a Claude run is worth starting; [] means a quiet cycle. Pure: all inputs are passed in.
    state: {"answered": [numbers seen at the last Claude run], "last_run": ISO time or ""}."""
    why = []
    if ops_open:
        why.append("%d open ops request(s)" % ops_open)
    new = sorted(set(answered) - set(state.get("answered", [])))
    if new:
        why.append("newly answered decision(s): %s" % ", ".join("#%s" % n for n in new))
    if open_prs:
        why.append("%d open pull request(s)" % open_prs)
    bad = sorted(k for k, v in exit_codes.items() if v != "0")
    if bad:
        why.append("loop log with failed exit code: %s" % ", ".join(bad))
    if (now.hour, now.minute) >= REPORT_AFTER and not report_today:
        why.append("morning report not written yet")
    try:
        last = datetime.datetime.fromisoformat(state.get("last_run") or "")
    except ValueError:
        last = None
    if last is None or (now - last).total_seconds() > GATE_HEARTBEAT_HOURS * 3600:
        why.append("no Claude run in %d hours (heartbeat)" % GATE_HEARTBEAT_HOURS)
    return why


def gh_json(args):
    code, out, _ = run(["gh"] + args, timeout=60)
    if code != 0:
        return None
    try:
        return json.loads(out)
    except ValueError:
        return None


def gather_gate(loops, now):
    """Reads the live inputs for gate_reasons. A read that fails counts as 'something to look at'."""
    slug = claude_ops.repo_slug()
    ops = gh_json(["issue", "list", "--repo", slug, "--label", "ops", "--state", "open", "--json", "number"])
    ans = gh_json(["issue", "list", "--repo", slug, "--label", "answered", "--state", "open", "--json", "number"])
    prs = gh_json(["pr", "list", "--repo", slug, "--state", "open", "--json", "number"])
    title = "[report] %s" % now.strftime("%Y-%m-%d")
    rep = gh_json(["issue", "list", "--repo", slug, "--label", "status", "--state", "all", "--search",
                   title + " in:title", "--json", "title"])
    if ops is None or ans is None or prs is None or rep is None:
        return None
    return dict(ops_open=len(ops), answered=[i["number"] for i in ans], open_prs=len(prs),
                exit_codes=latest_exit_codes(loops), report_today=any(r["title"] == title for r in rep))


def load_gate_state(folder):
    try:
        return json.loads((folder / "gate-state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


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
        for line in post_queues():
            print(line)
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
    p.add_argument("--daily-cap", type=int, default=100)
    p.add_argument("--lock-minutes", type=int, default=45)
    p.add_argument("--minutes", type=int, default=40)
    p.add_argument("--model", default="sonnet")
    p.add_argument("--effort", default="medium")
    p.add_argument("--claude", default="claude")
    p.add_argument("--no-gate", action="store_true", help="start Claude even on a quiet cycle")
    p.set_defaults(func=cmd_supervise)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
