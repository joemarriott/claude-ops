"""Tests for scripts/claude_ops.py against a scratch Claude folder. Run: python -m unittest discover tests"""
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
spec = importlib.util.spec_from_file_location("claude_ops", str(REPO / "scripts" / "claude_ops.py"))
ops = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ops)


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = ops.main(list(argv))
    return code, out.getvalue()


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / ".claude"
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.home)

    def tearDown(self):
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.tmp.cleanup()

    def test_dry_run_changes_nothing(self):
        code, out = run("install")
        self.assertEqual(code, 0)
        self.assertIn("Nothing was changed", out)
        self.assertFalse(self.home.exists())

    def test_apply_then_second_run_is_a_no_op(self):
        code, _ = run("install", "--apply")
        self.assertEqual(code, 0)
        settings = json.loads((self.home / "settings.json").read_text())
        self.assertEqual(settings["permissions"]["defaultMode"], "auto")
        for name in ops.AUTO_LISTS:
            self.assertEqual(settings["autoMode"][name][0], "$defaults", name)
        commands = [h["command"] for g in settings["hooks"]["SessionStart"] for h in g["hooks"]]
        self.assertEqual(len(commands), 1)
        self.assertIn("claude_ops.py", commands[0])
        md = (self.home / "CLAUDE.md").read_text()
        self.assertEqual(md.count("standing-rules.md"), 1)
        before = (self.home / "settings.json").read_text()
        code, out = run("install", "--apply")
        self.assertIn("Nothing to change", out)
        self.assertEqual(before, (self.home / "settings.json").read_text())
        self.assertEqual(md, (self.home / "CLAUDE.md").read_text())
        self.assertEqual(run("status")[0], 0)

    def test_existing_settings_are_kept_and_backed_up(self):
        self.home.mkdir(parents=True)
        mine = {"permissions": {"defaultMode": "default", "deny": ["Bash(rm -rf *)"]},
                "autoMode": {"allow": ["My own rule"]},
                "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo hi"}]}]},
                "env": {"FOO": "1"}}
        (self.home / "settings.json").write_text(json.dumps(mine))
        (self.home / "CLAUDE.md").write_text("My own notes.\n")
        code, out = run("install", "--apply")
        self.assertEqual(code, 0)
        settings = json.loads((self.home / "settings.json").read_text())
        self.assertEqual(settings["permissions"]["defaultMode"], "default")   # yours is kept, and reported
        self.assertIn("KEEP permissions.defaultMode", out)
        self.assertEqual(settings["permissions"]["deny"], ["Bash(rm -rf *)"])
        self.assertEqual(settings["env"], {"FOO": "1"})
        self.assertEqual(settings["autoMode"]["allow"][0], "$defaults")
        self.assertIn("My own rule", settings["autoMode"]["allow"])
        self.assertEqual(len(settings["hooks"]["SessionStart"]), 2)
        self.assertTrue((self.home / "CLAUDE.md").read_text().startswith("My own notes.\n"))
        self.assertEqual(len(list(self.home.glob("settings.json.bak-*"))), 1)

    def test_broken_settings_file_is_left_alone(self):
        self.home.mkdir(parents=True)
        (self.home / "settings.json").write_text("{ not json")
        code, out = run("install", "--apply")
        self.assertEqual(code, 1)
        self.assertEqual((self.home / "settings.json").read_text(), "{ not json")
        self.assertFalse((self.home / "CLAUDE.md").exists())

    def test_import_paths_exist_and_escape_spaces(self):
        for rel in ops.IMPORTS:
            self.assertTrue((REPO / rel).is_file(), rel)
        old = ops.REPO
        try:
            ops.REPO = Path("/tmp/my ops")
            self.assertIn("@/tmp/my\\ ops/rules/standing-rules.md", ops.import_block())
        finally:
            ops.REPO = old


class ApproveAndSyncTests(unittest.TestCase):
    """Runs approve and sync in a scratch copy of the repo with its own bare remote."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.remote = root / "remote.git"
        self.clone = root / "clone"
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        self.env = env
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.clone)], check=True)
        for rel in ("scripts/claude_ops.py", "approvals/README.md", "settings/user-settings.template.json"):
            target = self.clone / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((REPO / rel).read_bytes())
        for cmd in (["add", "-A"], ["commit", "-q", "-m", "init"], ["remote", "add", "origin", str(self.remote)],
                    ["push", "-q", "-u", "origin", "main"]):
            subprocess.run(["git", "-C", str(self.clone)] + cmd, check=True, env=env)

    def tearDown(self):
        self.tmp.cleanup()

    def script(self, *argv):
        done = subprocess.run([sys.executable, str(self.clone / "scripts" / "claude_ops.py")] + list(argv),
                              capture_output=True, text=True, env=self.env)
        return done.returncode, done.stdout + done.stderr

    def test_approve_writes_commits_and_pushes_once(self):
        code, out = self.script("approve", "--what", "FFmpeg 7", "--kind", "install", "--words", 'ok to "install" ffmpeg')
        self.assertEqual(code, 0, out)
        text = (self.clone / "approvals" / "install-ffmpeg-7.md").read_text()
        self.assertIn("Owner's words: \"ok to 'install' ffmpeg\"", text)
        log = subprocess.run(["git", "-C", str(self.remote), "log", "--oneline", "main"], capture_output=True, text=True).stdout
        self.assertIn("Approval: install FFmpeg 7", log)
        code, out = self.script("approve", "--what", "ffmpeg 7", "--words", "again")
        self.assertEqual(code, 0)
        self.assertIn("Already approved", out)

    def test_approve_needs_the_owners_words(self):
        code, out = self.script("approve", "--what", "git", "--words", "   ")
        self.assertEqual(code, 1)
        self.assertFalse((self.clone / "approvals" / "install-git.md").exists())

    def test_sync_lists_approvals_and_never_fails(self):
        self.script("approve", "--what", "ffmpeg", "--words", "yes")
        code, out = self.script("sync", "--quiet")
        self.assertEqual(code, 0)
        self.assertIn("install-ffmpeg", out)
        subprocess.run(["git", "-C", str(self.clone), "remote", "set-url", "origin", str(self.remote) + "-gone"], check=True)
        code, out = self.script("sync", "--quiet")
        self.assertEqual(code, 0)
        self.assertIn("could not pull", out)
        self.assertIn("install-ffmpeg", out)


class InboxHelperTests(unittest.TestCase):
    def test_answer_is_the_latest_answer_line(self):
        issue = {"comments_list": [{"body": "Answer: A"}, {"body": "thinking about it"},
                                   {"body": "answer: B, go with the simpler one\nmore text"}]}
        self.assertEqual(ops.answer_of(issue), "B, go with the simpler one")
        self.assertIsNone(ops.answer_of({"comments_list": [{"body": "I would Answer: A"}]}))
        self.assertIsNone(ops.answer_of({}))

    def test_repo_slug_from_override(self):
        os.environ["CLAUDE_OPS_REPO"] = "someone/else"
        try:
            self.assertEqual(ops.repo_slug(), "someone/else")
        finally:
            os.environ.pop("CLAUDE_OPS_REPO")

    def test_decide_refuses_bad_input_before_calling_github(self):
        os.environ["CLAUDE_OPS_REPO"] = "nobody/nothing"
        try:
            code, out = run("decide", "--project", "general", "--title", "Q?", "--context", "c",
                            "--recommend", "A", "--option", "A: only one")
            self.assertEqual(code, 1)
            self.assertIn("two to four", out)
        finally:
            os.environ.pop("CLAUDE_OPS_REPO")

    def test_ideas_without_a_project_label_are_orphans(self):
        issues = [{"number": 1, "labels": [{"name": "idea"}]},
                  {"number": 2, "labels": [{"name": "idea"}, {"name": "project:general"}]}]
        self.assertEqual([i["number"] for i in ops.orphan_ideas(issues)], [1])


if __name__ == "__main__":
    unittest.main()
