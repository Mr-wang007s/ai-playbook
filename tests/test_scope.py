import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.check_plan import validate

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = {
    "task": "CACHE-1", "base": "a" * 40, "goal": "Fix stale cache", "level": "L2",
    "scope": ["key"], "changes": ["Include item IDs in the cache key"],
    "acceptance": {"AC1": "Deleting an item invalidates the key"},
    "verify": ["make test"], "risk": ["Cache semantics"],
}


class ContractTests(unittest.TestCase):
    def test_legacy_example(self):
        validate(EXAMPLE)

    def test_bad_contracts(self):
        for key, value in [
            ("level", "L4"), ("base", "HEAD"), ("scope", []),
            ("scope", ["../x"]), ("scope", ["/tmp/x"]), ("scope", ["src/*"]),
            ("acceptance", {}), ("acceptance", {"AC1": ""}),
            ("risk", None), ("changes", []), ("verify", "make"),
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate({**EXAMPLE, key: value})


class ScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "repo"
        self.root.mkdir()
        self.git("init", "-q")
        self.write("key", "original")
        self.write("other", "original")
        self.git("add", "key", "other")
        self.commit()
        self.plan = self.root.parent / "plan.json"
        self.plan.write_text(json.dumps({
            **EXAMPLE, "base": self.git("rev-parse", "HEAD"),
            "scope": ["key", "新增 test"], "verify": ["touch unexpected"],
        }), encoding="utf-8")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def commit(self):
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "fixture")

    def write(self, name, content):
        (self.root / name).write_text(content, encoding="utf-8")

    def run_checker(self, *args, data=None, error=None, cwd=None):
        run = subprocess.run(
            [sys.executable, ROOT / "scripts/check_plan.py", *args],
            cwd=cwd or self.root, input=data, capture_output=True, text=True,
        )
        self.assertEqual(run.returncode, int(error is not None), run.stderr)
        if error:
            self.assertIn(error, run.stderr)
        return run.stdout

    def check(self, *flags, error=None):
        output = self.run_checker(self.plan, *flags, error=error)
        if not error:
            return json.loads(output)["changed"]

    def test_handoff_to_new_session_and_review(self):
        data = self.plan.read_text(encoding="utf-8")
        self.assertIn("CACHE-1/plan.json", self.run_checker("--save", data=data).replace("\\", "/"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.run_checker("--task", "CACHE-1")
        self.write("key", "updated")
        self.run_checker("--task", "CACHE-1", "--resume")
        folder = self.root / self.git("rev-parse", "--git-path", "ai-playbook/CACHE-1")
        (folder / "report.md").write_text("REVIEW_REQUIRED", encoding="utf-8")
        self.assertEqual(json.loads(self.run_checker("--task", "CACHE-1", "--final"))["changed"], ["key"])
        self.assertFalse((self.root / "unexpected").exists())

    def test_no_overwrite_or_fallback(self):
        data = self.plan.read_text(encoding="utf-8")
        self.run_checker("--save", data=data)
        self.run_checker("--save", data=data.replace("key", "bad"), error="BLOCKED")
        self.run_checker("--task", "../CACHE-1", error="expected task ID")
        self.run_checker("--task", "CACHE-2", error="BLOCKED")
        self.write("key", "updated")
        self.run_checker("--task", "CACHE-1", "--final")
        folder = self.root / self.git("rev-parse", "--git-path", "ai-playbook/CACHE-1")
        (folder / "plan.json").write_text(data.replace("CACHE-1", "CACHE-2"), encoding="utf-8")
        self.run_checker("--task", "CACHE-1", "--resume", error="task ID differs")

    def test_tasks_are_local_to_each_worktree(self):
        data = self.plan.read_text(encoding="utf-8")
        self.run_checker("--save", data=data)
        second = self.root.parent / "second tree"
        self.git("worktree", "add", "-q", "--detach", str(second), "HEAD")
        self.run_checker("--task", "CACHE-1", cwd=second, error="BLOCKED")
        self.run_checker("--save", data=data, cwd=second)
        self.run_checker("--task", "CACHE-1", cwd=second)

    def test_empty_is_not_a_review_and_commands_are_data(self):
        self.assertEqual(self.check(), [])
        self.check("--final", error="no net changes")
        self.assertFalse((self.root / "unexpected").exists())

    def test_resume_and_committed_change(self):
        self.write("key", "new")
        self.check(error="existing changes")
        self.assertEqual(self.check("--resume"), ["key"])
        self.git("add", "key")
        self.commit()
        self.check(error="HEAD differs")
        self.assertEqual(self.check("--final"), ["key"])
        self.write("新增 test", "coverage")
        self.assertEqual(self.check("--final"), ["key", "新增 test"])
        self.write("unrelated", "unexpected")
        self.check("--final", error="outside scope")

    def test_rename_requires_both_paths(self):
        self.git("mv", "other", "新增 test")
        self.check("--final", error="other")

    def test_staged_change_hidden_by_worktree(self):
        self.write("other", "staged")
        self.git("add", "other")
        self.write("other", "original")
        self.write("key", "new")
        self.check("--final", error="outside scope")

    def test_committed_change_hidden_by_worktree(self):
        self.write("other", "committed")
        self.git("add", "other")
        self.commit()
        self.write("other", "original")
        self.write("key", "new")
        self.check("--final", error="outside scope")
