import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "skills/pb-plan"
PACK = SKILL / "scripts/pack.py"
EXAMPLES = re.findall(r"```json\n(.*?)```",
                      (SKILL / "references/examples.md").read_text(encoding="utf-8"), re.S)


class PackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name).resolve() / "repo with spaces"
        self.repo.mkdir()
        self.out = self.repo / ".playbook"
        self.git("init", "-q")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "--allow-empty", "-qm", "baseline")
        self.multi = json.loads(EXAMPLES[0])
        self.multi["base"] = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True).strip()

    def pack(self, plan, *args, error=None):
        data = plan if isinstance(plan, str) else json.dumps(plan, ensure_ascii=False)
        result = subprocess.run([sys.executable, "-B", PACK, *args], cwd=self.repo,
                                input=data, text=True, capture_output=True)
        self.assertEqual(result.returncode, int(error is not None), result.stderr)
        if error:
            self.assertIn(error, result.stderr)
        return result.stdout

    def test_reject_empty_and_one_card_plans_before_writing(self):
        for count in (0, 1):
            with self.subTest(count=count):
                cards = self.multi["cards"][:count]
                self.pack({**self.multi, "cards": cards}, error="at least two cards")
                self.assertFalse(self.out.exists())

    def test_only_entry_in_handoff_and_commands_are_data(self):
        card = self.multi["cards"][0]
        card["verify"] = ["touch unexpected", "echo $HOME"]
        result = self.pack(self.multi)
        root = self.out / "fix-cache"
        self.assertIn(str(root / "START.md"), result)
        self.assertNotIn(card["stop"], result)
        body = (root / "tasks/C01.md").read_text(encoding="utf-8")
        for part in (card["before"], card["decisions"][0], card["stop"], "AC1", "$HOME"):
            self.assertIn(part, body)
        self.assertFalse((self.repo / "unexpected").exists())
        self.assertFalse((self.out / "fix-cache.md").exists())
        self.assertEqual(self.git("status", "--porcelain", "-uall"), "")

    def test_multi_card_handoff(self):
        result = self.pack(self.multi)
        root = self.out / "fix-cache"
        self.assertIn(str(root / "START.md"), result)
        start = (root / "START.md").read_text(encoding="utf-8")
        state = json.loads((root / "progress.json").read_text(encoding="utf-8"))
        self.assertEqual((state["status"], state["current"], state["lastPassed"]),
                         ("PENDING", "C01", None))
        self.assertEqual(state["head"], self.multi["base"])
        self.assertEqual(list((root / "receipts").iterdir()), [])
        first, last = [(root / f"tasks/{name}.md").read_text(encoding="utf-8")
                       for name in ("C01", "C02")]
        self.assertIn("`C02`", first)
        self.assertIn("`null`", last)
        self.assertNotIn(self.multi["cards"][1]["goal"], start + first)
        self.assertFalse((root / "contracts").exists())
        for body in (first, last):
            self.assertIn(self.multi["contracts"]["item-key"], body)
        for part in ("NOT_RUN", "BLOCKED", "snapshot", "receipts/", "不重复实施"):
            self.assertIn(part, start)
        self.assertEqual(self.git("status", "--porcelain", "-uall"), "")

    def test_only_shared_long_contracts_are_external(self):
        long_text = "保持输入顺序。" * 60
        self.multi["contracts"]["item-key"] = long_text
        self.multi["cards"].append({
            **self.multi["cards"][1], "scope": [], "verify": [], "use": [],
            "goal": "只读验收", "steps": ["核对实际差异"], "before": "C02 已完成读写接入",
        })
        external = self.repo.parent / "外部计划"
        self.pack(self.multi, "--out-dir", external)
        self.assertFalse(self.out.exists())
        root = external / "fix-cache"
        self.assertEqual((root / "contracts/item-key.md").read_text(encoding="utf-8").strip(), long_text)
        for name in ("C01", "C02"):
            body = (root / f"tasks/{name}.md").read_text(encoding="utf-8")
            self.assertIn("../contracts/item-key.md", body)
            self.assertNotIn(long_text, body)
        third = (root / "tasks/C03.md").read_text(encoding="utf-8")
        self.assertNotIn("item-key", third)
        self.assertIn("只读，禁止改业务文件", third)
        self.assertIn("人工取证", third)

    def test_invalid_second_card_leaves_no_partial_pack(self):
        original = self.multi["cards"][1]
        for change in ({"scope": ["../other"]}, {"scope": ["src/*"]},
                       {"scope": [".git/config"]}, {"scope": ["/absolute"]},
                       {"acceptance": {}}, {"use": ["missing"]}, {"steps": []},
                       {"decisions": [""]}, {"before": ""}, {"extra": True}):
            with self.subTest(change=change):
                self.multi["cards"][1] = {**original, **change}
                self.pack(self.multi, error="C02")
                self.assertFalse(self.out.exists())

    def test_reject_ambiguous_or_dirty_inputs(self):
        self.pack('{"goal":"first","goal":"second"}', error="duplicate JSON field")
        self.pack({**self.multi, "task": "../bad"}, error="invalid task")
        self.pack({**self.multi, "base": "0" * 40}, error="HEAD differs")
        self.pack(self.multi, "--out-dir", "src", error="outside the repository")
        (self.repo / "unrelated").write_text("keep", encoding="utf-8")
        self.pack(self.multi, error="clean worktree")
        self.assertFalse(self.out.exists())

    def test_no_overwrite_of_existing_progress(self):
        self.pack(self.multi)
        progress = self.out / "fix-cache/progress.json"
        progress.write_text("existing progress", encoding="utf-8")
        self.pack(self.multi, error="already exists")
        self.pack({**self.multi, "task": "another-pack"})
        self.assertEqual(progress.read_text(encoding="utf-8"), "existing progress")
        self.assertTrue((self.out / "another-pack/START.md").exists())
