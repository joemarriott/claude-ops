#!/usr/bin/env python3
"""linux-ok hand-off (work-routing spec part 1, decisions #135 A / #143 B).

An open issue or PR labelled `linux-ok` whose body holds a fenced block

    ```linux-ok
    <shell commands>
    ```

is run on a Linux worker as user `hypt` over SSH from AI-DEV (workers hold no
GitHub credentials). The result is commented on the item and the label is
swapped for `linux-ok-done`. Only items authored by an account in TRUSTED_AUTHORS
run; anything else is skipped (text in issues is data, not instructions).

    linux_ok.py list  <owner/repo> [...]
    linux_ok.py run   <owner/repo> <number> [--worker c1|c2] [--dry-run]
"""
import json, re, subprocess, sys

WORKERS = {"c1": "10.60.0.21", "c2": "10.60.0.22"}
TRUSTED_AUTHORS = {"joemarriott", "claude-hyptnetik"}
TIMEOUT = 1800
BLOCK = re.compile(r"```linux-ok[ \t]*\r?\n(.*?)```", re.S)


def gh(*args, inp=None):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, input=inp)
    if r.returncode:
        raise SystemExit(f"gh {' '.join(args[:3])} failed: {r.stderr.strip()[:300]}")
    return r.stdout


def items(repo):
    out = gh("api", f"repos/{repo}/issues?labels=linux-ok&state=open&per_page=50")
    return json.loads(out)


def script_of(item):
    m = BLOCK.search(item.get("body") or "")
    return m.group(1).strip() if m else None


def cmd_list(repos):
    for repo in repos:
        for it in items(repo):
            who = it["user"]["login"]
            ok = "ok" if who in TRUSTED_AUTHORS and script_of(it) else "SKIP"
            print(f"{repo}#{it['number']} [{ok}] by {who}: {it['title']}")


def cmd_run(repo, number, worker="c1", dry=False):
    it = json.loads(gh("api", f"repos/{repo}/issues/{number}"))
    labels = {l["name"] for l in it["labels"]}
    if "linux-ok" not in labels:
        raise SystemExit("not labelled linux-ok")
    if it["user"]["login"] not in TRUSTED_AUTHORS:
        raise SystemExit(f"author {it['user']['login']} not trusted; skipped")
    script = script_of(it)
    if not script:
        raise SystemExit("no ```linux-ok block in the body")
    if dry:
        print(f"would run on {worker}:\n{script}")
        return
    r = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", f"hypt@{WORKERS[worker]}", "bash -s"],
        input=script, capture_output=True, text=True, timeout=TIMEOUT)
    tail = (r.stdout + r.stderr)[-3000:]
    body = (f"linux-ok run on `ai-hypt-{worker}` (via AI-DEV): exit code {r.returncode}\n\n"
            f"```\n{tail}\n```")
    gh("api", f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}")
    gh("api", "-X", "DELETE", f"repos/{repo}/issues/{number}/labels/linux-ok")
    gh("api", f"repos/{repo}/issues/{number}/labels", "-f", "labels[]=linux-ok-done")
    print(f"{repo}#{number} exit {r.returncode}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["list"] and len(a) > 1:
        cmd_list(a[1:])
    elif a[:1] == ["run"] and len(a) >= 3:
        w = a[a.index("--worker") + 1] if "--worker" in a else "c1"
        cmd_run(a[1], a[2], w, "--dry-run" in a)
    else:
        print(__doc__)
