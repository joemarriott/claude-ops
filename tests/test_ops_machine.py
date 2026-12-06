"""Tests for scripts/ops_machine.py with a scratch repository and loop folder. Run: python -m unittest discover tests"""
import argparse
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("ops_machine", str(REPO / "scripts" / "ops_machine.py"))
om = importlib.util.module_from_spec(spec)
spec.loader.exec_module(om)

LONG = "You are one unattended worker run.\n" + ("Do exactly one item, then stop. " * 20) + "\n"


def sh(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class MachineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        os.environ["CLAUDE_OPS_STATE"] = str(root / "state")
        os.environ["COMPUTERNAME"] = "TESTBOX"
        self.origin = root / "origin"
        self.origin.mkdir()
        sh("git", "init", "-q", "-b", "main", cwd=self.origin)
        sh("git", "config", "user.email", "t@example.com", cwd=self.origin)
        sh("git", "config", "user.name", "t", cwd=self.origin)
        (self.origin / "Worker.prompt.md").write_text(LONG, encoding="utf-8")
        (self.origin / "Tiny.prompt.md").write_text("short\n", encoding="utf-8")
        sh("git", "add", "-A", cwd=self.origin)
        sh("git", "commit", "-q", "-m", "one", cwd=self.origin)
        self.clone = root / "clone"
        sh("git", "clone", "-q", str(self.origin), str(self.clone), cwd=root)
        self.loopdir = root / "loop"
        self.loopdir.mkdir()
        self.config = root / "loops.json"
        self.loops = [
            {"name": "alpha", "machine": "testbox", "repo": str(self.clone), "prompts": [
                {"source": "Worker.prompt.md", "target": str(self.loopdir / "Worker.prompt.md")},
                {"source": "Tiny.prompt.md", "target": str(self.loopdir / "Tiny.prompt.md")},
                {"source": "Missing.prompt.md", "target": str(self.loopdir / "Missing.prompt.md")}]},
            {"name": "beta", "machine": "testbox", "repo": str(root / "nowhere"), "prompts": [
                {"source": "Worker.prompt.md", "target": str(self.loopdir / "Beta.prompt.md")}]},
            {"name": "other", "machine": "ELSEWHERE", "repo": str(self.clone), "prompts": [
                {"source": "Worker.prompt.md", "target": str(self.loopdir / "Other.prompt.md")}]}]
        self.config.write_text(json.dumps(self.loops), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def update(self, whatif=False):
        out = io.StringIO()
        with redirect_stdout(out):
            om.cmd_update_prompts(argparse.Namespace(config=str(self.config), whatif=whatif))
        return out.getvalue()

    def test_each_loop_is_its_own_entry_and_other_machines_are_left_alone(self):
        mine = om.my_loops(str(self.config))
        self.assertEqual([l["name"] for l in mine], ["alpha", "beta"])

    def test_whatif_changes_nothing(self):
        out = self.update(whatif=True)
        self.assertIn("would update", out)
        self.assertFalse((self.loopdir / "Worker.prompt.md").exists())

    def test_update_writes_good_prompt_and_keeps_short_missing_and_no_repo(self):
        (self.loopdir / "Tiny.prompt.md").write_text("installed tiny stays", encoding="utf-8")
        out = self.update()
        text = (self.loopdir / "Worker.prompt.md").read_bytes().decode("utf-8")
        self.assertEqual(text, LONG.replace("\n", "\r\n"))
        self.assertEqual((self.loopdir / "Tiny.prompt.md").read_text(encoding="utf-8"), "installed tiny stays")
        self.assertFalse((self.loopdir / "Missing.prompt.md").exists())
        self.assertFalse((self.loopdir / "Beta.prompt.md").exists())
        self.assertFalse((self.loopdir / "Other.prompt.md").exists())
        self.assertIn("short", out)
        self.assertIn("unreadable", out)
        self.assertIn("no-repo", out)
        self.assertEqual(self.update(), out.replace(
            [l for l in out.splitlines() if l.startswith("updated")][0] + "\n", ""))

    def test_new_commit_on_origin_reaches_the_installed_prompt(self):
        self.update()
        (self.origin / "Worker.prompt.md").write_text(LONG + "Step 9: new.\n", encoding="utf-8")
        sh("git", "commit", "-q", "-am", "two", cwd=self.origin)
        self.assertIn("updated", self.update())
        self.assertIn("Step 9: new.", (self.loopdir / "Worker.prompt.md").read_text(encoding="utf-8"))

    def test_report_shows_stale_prompt_paused_logs_and_state(self):
        (self.loopdir / "Worker.prompt.md").write_text("old prompt", encoding="utf-8")
        (self.loopdir / "PAUSED").write_text("Two worker runs in a row failed.", encoding="utf-8")
        (self.loopdir / "logs").mkdir()
        (self.loopdir / "logs" / "Worker-20261204-000000.log").write_text("did things\nexit code: 0\n", encoding="utf-8")
        state = self.clone / ".temp" / "autopilot"
        state.mkdir(parents=True)
        (state / "state.md").write_text("result: skipped (no change)\nnext: apply #8\n", encoding="utf-8")
        body = om.build_report(om.my_loops(str(self.config)))
        self.assertIn("NOT CURRENT", body)
        self.assertIn("PAUSED file present", body)
        self.assertIn("exit code: 0", body)
        self.assertIn("next: apply #8", body)
        self.assertIn("no-repo", body)
        self.assertLessEqual(len(body), om.BODY_LIMIT)

    def test_supervise_respects_paused_lock_and_cap_without_starting_claude(self):
        folder = om.state_dir()
        args = argparse.Namespace(daily_cap=0, lock_minutes=90, minutes=1, model="sonnet", effort="medium",
                                  claude="definitely-not-a-real-command")
        (folder / "PAUSED").write_text("stop", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            om.cmd_supervise(args)
        self.assertIn("PAUSED", out.getvalue())
        (folder / "PAUSED").unlink()
        (folder / "supervisor.lock").write_text("1", encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            om.cmd_supervise(args)
        self.assertIn("another supervisor run", out.getvalue())
        self.assertTrue((folder / "supervisor.lock").exists())

    def test_draft_prs_reads_rest_lines(self):
        calls = []
        def fake(cmd, **kw):
            calls.append(cmd)
            return 0, '{"number":1,"title":"a"}' + chr(10) + '{"number":2,"title":"b"}' + chr(10), ""
        old = om.run
        om.run = fake
        try:
            self.assertEqual([d["number"] for d in om.draft_prs("x")], [1, 2])
            self.assertEqual(calls[0][1], "api")
            om.run = lambda cmd, **kw: (1, "", "rate limit")
            self.assertIsNone(om.draft_prs("x"))
        finally:
            om.run = old

    def test_gpu_waiting_counts_drafts_and_gpu_items(self):
        drafts = [{"number": 1, "title": "Look A"}, {"number": 2, "title": "Look B"}]
        items = [{"title": "Render X", "waiting On": "5070 Ti check"}, {"title": "Other", "waiting On": "Decision"}]
        text = chr(10).join(om.gpu_waiting(drafts, items))
        self.assertIn("**2** draft pull requests and **1** queue items", text)
        self.assertIn("#1 Look A; #2 Look B; Render X", text)
        self.assertIn("count unknown", chr(10).join(om.gpu_waiting(None, None)))
        self.assertIn("TixlDev idle?: idle (x)", chr(10).join(om.gpu_waiting([], [], "idle (x)")))
        self.assertIn("probe could not run", chr(10).join(om.gpu_waiting([], [])))

    def test_queue_report_counts_takeable_and_waiting_items(self):
        items = [
            {"title": "Kick patch", "status": "Todo", "release": "Gen 6", "gen 6 phase": "2", "rank": 5, "area": "Show"},
            {"title": "More effects", "status": "Todo", "release": "Gen 7", "Area": "Effects"},
            {"title": "Look at camera", "status": "Todo", "release": "Gen 6", "waiting On": "Look check"},
            {"title": "Recompile", "status": "In Progress", "release": "Gen 7", "waitingOn": {"name": "Decision"}},
            {"title": "Old thing", "status": "Done", "release": "Gen 5"}]
        body = om.queue_report("HyptNetik", 2, items)
        self.assertIn("5 items, 4 open. Todo with nothing waiting (a worker can take them): 2. Waiting on something: 2. In progress: 1.", body)
        self.assertIn("| Gen 6 / 2 | 1 |", body)
        self.assertIn("| Gen 7 | 1 |", body)
        self.assertIn("| Look check | 1 |", body)
        self.assertIn("| Decision | 1 |", body)
        self.assertIn("[Gen 6 / 2, rank 5, Show] Kick patch", body)
        self.assertIn("waits on **Look check**: Look at camera", body)
        self.assertNotIn("Old thing", body)
        self.assertIn("could not be read", om.queue_report("HyptNetik", 2, None))

    def test_gate_is_quiet_only_when_nothing_changed(self):
        import datetime
        now = datetime.datetime(2026, 12, 4, 12, 0).astimezone()
        state = {"answered": [47, 49], "last_run": (now - datetime.timedelta(hours=1)).isoformat()}
        quiet = dict(ops_open=0, answered=[47, 49], open_prs=0, exit_codes={"a": "0"}, report_today=True)
        self.assertEqual(om.gate_reasons(now, state=state, **quiet), [])
        for change, text in (({"ops_open": 1}, "ops"), ({"answered": [47, 49, 80]}, "#80"),
                             ({"open_prs": 2}, "pull request"), ({"exit_codes": {"a": "1"}}, "failed")):
            why = om.gate_reasons(now, state=state, **dict(quiet, **change))
            self.assertTrue(any(text in w for w in why), (change, why))
        early = now.replace(hour=5)
        self.assertEqual(om.gate_reasons(early, state=state, **dict(quiet, report_today=False)), [])
        self.assertTrue(om.gate_reasons(now, state=state, **dict(quiet, report_today=False)))
        old = dict(state, last_run=(now - datetime.timedelta(hours=7)).isoformat())
        self.assertTrue(any("heartbeat" in w for w in om.gate_reasons(now, state=old, **quiet)))
        self.assertTrue(om.gate_reasons(now, state={}, **quiet))

    def test_latest_exit_codes_reads_newest_log(self):
        logs = self.loopdir / "logs"
        logs.mkdir()
        (logs / "Worker-1.log").write_text("x\nexit code: 1\n", encoding="utf-8")
        (logs / "Worker-2.log").write_text("x\nexit code: 0\n", encoding="utf-8")
        (logs / "music-import.log").write_text("running\n", encoding="utf-8")
        self.assertEqual(om.latest_exit_codes(self.loops[:1]), {"alpha": "0"})


class ApprovedNotBuiltTests(unittest.TestCase):
    def test_rows_are_shown(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.md"
            f.write_text("# x\n\n| Move | Waits on |\n|---|---|\n| F | owner |\n", encoding="utf-8")
            out = om.approved_not_built(f)
        self.assertEqual(out[0], "### Approved, not built")
        self.assertIn("| F | owner |", out)

    def test_header_only_or_missing_is_empty(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "a.md"
            f.write_text("| Move |\n|---|\n", encoding="utf-8")
            self.assertEqual(om.approved_not_built(f), [])
            self.assertEqual(om.approved_not_built(Path(d) / "none.md"), [])

    def test_repo_file_has_rows(self):
        self.assertGreater(len(om.approved_not_built()), 3)


    def test_overnight_tally_counts_logs_in_window(self):
        import datetime as dt
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name) / "loopdir"
        (root / "logs").mkdir(parents=True)
        target = root / "Worker.prompt.md"
        target.write_text("x", encoding="utf-8")
        now = dt.datetime(2026, 12, 5, 9, 0).astimezone()
        def mk(name, hour, day, last):
            f = root / "logs" / name
            f.write_text("start" + chr(10) + last + chr(10), encoding="utf-8")
            t = dt.datetime(2026, 12, day, hour, 0).timestamp()
            os.utime(f, (t, t))
        mk("a.log", 23, 4, "exit code: 0")
        mk("b.log", 3, 5, "exit code: 1")
        mk("c.log", 12, 4, "exit code: 0")   # outside the window
        loop = {"name": "t", "repo": str(root), "prompts": [{"source": "x", "target": str(target)}]}
        real = om.prompt_states
        om.prompt_states = lambda lp, fetch=True: [(str(target), "current", "")]
        try:
            text = chr(10).join(om.overnight_tally([loop], now))
        finally:
            om.prompt_states = real
        self.assertIn("| t | 2 | 1 | 1 |", text)
    def test_snapshot_lists_waiting_decisions_and_pr_counts(self):
        def fake(method, path, payload=None):
            if "labels=decide" in path:
                return [{"number": 7, "title": "A?", "html_url": "https://x/7", "labels": [{"name": "decide"}]},
                        {"number": 8, "title": "B?", "html_url": "https://x/8",
                         "labels": [{"name": "decide"}, {"name": "answered"}]}], None
            if "HyptNetik/hyptnetik" in path:
                return [{"draft": True}, {"draft": True}, {"draft": False}], None
            if "show-catalogue" in path:
                return None, "boom"
            return [], None
        os.environ["CLAUDE_OPS_REPO"] = "joemarriott/claude-ops"
        try:
            text = chr(10).join(om.snapshot_lines(fetch=fake))
        finally:
            os.environ.pop("CLAUDE_OPS_REPO")
        self.assertIn("Decisions waiting on the owner: 1", text)
        self.assertIn("#7 A? https://x/7", text)
        self.assertNotIn("#8", text)
        self.assertIn("| HyptNetik/hyptnetik | 3 | 2 |", text)
        self.assertIn("| HyptNetik/show-catalogue | unknown | unknown |", text)
        self.assertIn("| infinitron-com/ai-gateway | 0 | 0 |", text)

    def test_protocol_lines_copy_readme_and_missing_says_unknown(self):
        out = "\n".join(om.protocol_lines())
        self.assertIn("Decisions inbox", out)
        self.assertIn("unknown", "\n".join(om.protocol_lines(Path("/nonexistent/none.md"))))

    def test_snapshot_failure_says_unknown_not_zero(self):
        os.environ["CLAUDE_OPS_REPO"] = "joemarriott/claude-ops"
        try:
            text = chr(10).join(om.snapshot_lines(fetch=lambda *a, **k: (None, "down")))
        finally:
            os.environ.pop("CLAUDE_OPS_REPO")
        self.assertIn("unknown (the read failed)", text)


if __name__ == "__main__":
    unittest.main()


class WorkersStateTest(unittest.TestCase):
    def test_reports_busy_worker_and_unreachable_worker(self):
        calls = []

        def fake(args, cwd=None, timeout=120, stdin=None):
            calls.append(args)
            if "10.60.0.21" in args[-2]:
                return 0, "up 3 days\n64\n ELAPSED %CPU COMMAND\n 12:01 6300 dotnet\n 00:10 1.0 sshd\n", ""
            return 255, "", "ssh: connect to host 10.60.0.22 port 22: Connection timed out\n"

        real = om.run
        om.run = fake
        try:
            text = "\n".join(om.workers_state())
        finally:
            om.run = real
        self.assertIn("ai-hypt-c1", text)
        self.assertIn("dotnet", text)
        self.assertIn("not reachable from here", text)
        self.assertTrue(all("BatchMode=yes" in c for c in calls))

