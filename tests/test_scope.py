import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.check_plan import validate

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "skills/plan-runbook/references/runbook-template.md"
EXAMPLE = json.loads(TEMPLATE.read_text(encoding="utf-8").split("```json\n")[1].split("```")[0])


class ContractTests(unittest.TestCase):
    def test_documented_example(self):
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

    def check(self, *flags, error=None):
        run = subprocess.run(
            [sys.executable, ROOT / "scripts/check_plan.py", self.plan, *flags],
            cwd=self.root, capture_output=True, text=True,
        )
        self.assertEqual(run.returncode, int(error is not None), run.stderr)
        if error:
            self.assertIn(error, run.stderr)
        else:
            return json.loads(run.stdout)["changed"]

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
