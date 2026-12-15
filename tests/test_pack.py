import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "skills/pb-plan"
PACK = SKILL / "scripts/pack.py"
DISPATCH = SKILL.parent / "pb-code/scripts/dispatch.py"
EXAMPLES = re.findall(r"```json\n(.*?)```",
                      (SKILL / "references/examples.md").read_text(encoding="utf-8"), re.S)


class PackFixture(unittest.TestCase):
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


class DispatchFixture(PackFixture):
    def setUp(self):
        super().setUp()
        self.multi["cards"][0]["verify"] = []
        self.multi["cards"][1]["verify"] = ["git status --short"]
        self.multi["cards"].append({**self.multi["cards"][1], "scope": [], "verify": []})
        self.pack({**self.multi, "units": [["C01", "C02"], ["C03"]]})
        self.root = self.out / "fix-cache"
        self.progress = self.root / "progress.json"
        self.state = json.loads(self.progress.read_text())

    def dispatch(self, *args, error=None, report=None):
        result = subprocess.run([sys.executable, "-B", DISPATCH, self.root / "START.md", *args],
                                cwd=self.repo, text=True, capture_output=True,
                                input=json.dumps(report) if report is not None else "")
        self.assertEqual(result.returncode, int(error is not None), result.stderr)
        if error:
            self.assertIn(error, result.stderr)
            self.assertEqual(result.stdout, "")
        else:
            return json.loads(result.stdout)

    def update(self, **fields):
        self.state.update(fields)
        self.progress.write_text(json.dumps(self.state), encoding="utf-8")


class ManagedDispatchTests(DispatchFixture):
    proof = {"AC1": "input unchanged", "AC2": "distinct keys"}

    def finish(self, card, **fields):
        return self.dispatch("--finish", card, report={"status": "PASS", "proof": self.proof, **fields})

    def implement_first(self):
        self.assertEqual(self.dispatch("--begin", "C01")["status"], "RUNNING")
        src = self.repo / "src"
        src.mkdir()
        (src / "key.ts").write_text("first", encoding="utf-8")
        self.assertEqual(self.finish("C01")["next"], "C02")

    def test_serial_units_block_and_restart_without_repeating_writes(self):
        self.assertEqual(self.dispatch()["cards"], ["C01", "C02"])
        self.implement_first()
        self.assertEqual(self.dispatch()["cards"], ["C02"])
        self.dispatch("--begin", "C02")
        self.dispatch("--begin", "C02", error="RUNNING")
        store = self.repo / "src/store.ts"
        store.write_text("second", encoding="utf-8")
        blocked = {"status": "BLOCKED", "blocker": "waiting for permission"}
        self.dispatch("--finish", "C02", report=blocked)
        self.dispatch("--after", "C01,C02", error="BLOCKED")
        pending = self.dispatch()
        self.assertEqual((pending["status"], pending["cards"]), ("BLOCKED", ["C02"]))
        resumed = self.dispatch("--begin", "C02")
        self.assertEqual(resumed["partial"], {"blocker": "waiting for permission", "changed": ["src/store.ts"]})
        code = subprocess.run(["git", "status", "--short"], cwd=self.repo, capture_output=True).returncode
        self.finish("C02", exits=[code], handoff="artifact v2")
        receipt = json.loads((self.root / "receipts/C02.json").read_text())
        self.assertEqual(receipt["changed"], ["src/store.ts"])
        self.assertEqual(self.dispatch("--after", "C02")["cards"], ["C03"])
        self.assertEqual(self.dispatch("--begin", "C03")["handoff"], "artifact v2")
        self.finish("C03")
        self.assertEqual(self.dispatch("--after", "C03")["status"], "PASS")
        self.assertEqual(self.dispatch()["status"], "PASS")
        (self.root / "receipts/C01.json").unlink()
        self.dispatch(error="C01.json")

    def test_no_change_missing_proof_and_unverified_commands_never_advance(self):
        self.dispatch("--begin", "C02", error="not the current")
        self.dispatch("--begin", "C01")
        result = {"status": "PASS", "proof": self.proof}
        self.dispatch("--finish", "C01", report=result, error="no effective change")
        self.dispatch("--finish", "C01", report={"status": "PASS"}, error="missing acceptance")
        self.assertFalse((self.root / "receipts/C01.json").exists())
        (self.repo / "src").mkdir()
        (self.repo / "src/key.ts").write_text("first", encoding="utf-8")
        self.finish("C01")
        self.dispatch("--begin", "C02")
        (self.repo / "src/store.ts").write_text("second", encoding="utf-8")
        for codes, error in (([], "zero exit"), ([1], "zero exit"), ([False], "invalid command"),
                             ([0, 0], "invalid command")):
            self.dispatch("--finish", "C02", report={**result, "exits": codes}, error=error)
        self.assertEqual(json.loads(self.progress.read_text())["current"], "C02")

    def test_delta_scope_includes_edits_to_existing_dirty_files_and_readonly_cards(self):
        self.implement_first()
        self.dispatch("--begin", "C02")
        key = self.repo / "src/key.ts"
        key.write_text("out of scope", encoding="utf-8")
        result = {"status": "PASS", "proof": self.proof, "exits": [0]}
        self.dispatch("--finish", "C02", report=result, error="outside card scope")
        key.write_text("first", encoding="utf-8")
        (self.repo / "src/store.ts").write_text("second", encoding="utf-8")
        self.finish("C02", exits=[0])
        self.dispatch("--begin", "C03")
        key.write_text("changed by read-only card", encoding="utf-8")
        self.dispatch("--finish", "C03", report={"status": "PASS", "proof": self.proof},
                      error="outside card scope")

    def test_unexpected_worktree_or_incomplete_history_stops_dispatch(self):
        self.implement_first()
        (self.repo / "src/key.ts").write_text("modified outside the worker", encoding="utf-8")
        self.dispatch("--begin", "C02", error="snapshot drift")
        self.update(current=None, lastPassed="C03", status="PASS")
        self.dispatch(error="C02.json")

    def test_altered_verification_and_duplicate_finish_are_rejected(self):
        self.implement_first()
        self.dispatch("--finish", "C01", report={}, error="not the current")
        self.dispatch("--begin", "C02")
        (self.repo / "src/store.ts").write_text("second", encoding="utf-8")
        self.finish("C02", exits=[0])
        path = self.root / "receipts/C02.json"
        record = json.loads(path.read_text())
        record["verify"][0]["exit"] = False
        path.write_text(json.dumps(record), encoding="utf-8")
        self.dispatch(error="zero exit")


class DispatchTests(DispatchFixture):
    def setUp(self):
        super().setUp()
        # Packs generated before managed handoff had no protocol field.
        self.state.pop("protocol")
        self.update()
        (self.root / "WORKER.md").write_text("Use --save-snapshot to record the worktree.", encoding="utf-8")

    def receipt(self, card, following, status="PASS", snapshot=None):
        data = dict(card=card, next=following, head=self.multi["base"], status=status,
                    proof={"AC1": "observed input", "AC2": "observed output"},
                    verify={"mode": "static"}, snapshot=snapshot,
                    blocker=None if status == "PASS" else "permission")
        path = self.root / f"receipts/{card}.json"
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_next_only_returns_remaining_unit_and_requires_all_receipts(self):
        before = self.progress.read_bytes()
        first = self.dispatch()
        self.assertEqual(first["cards"], ["C01", "C02"])
        self.assertFalse(first["legacy"])
        self.assertEqual(before, self.progress.read_bytes())
        self.dispatch("--after", "C01,C02", error="did not advance")
        self.receipt("C01", "C02")
        self.dispatch(error="reconcile existing receipt")
        self.update(current="C02", lastPassed="C01")
        self.assertEqual(self.dispatch()["cards"], ["C02"])
        self.dispatch("--after", "C01,C02", error="did not advance")
        self.receipt("C02", "C03")
        self.update(current="C03", lastPassed="C02")
        self.receipt("C01", "C03")
        self.dispatch("--after", "C01,C02", error="invalid PASS receipt")
        self.receipt("C01", "C02")
        self.assertEqual(self.dispatch("--after", "C01,C02")["cards"], ["C03"])
        self.update(current=None, lastPassed="C03", status="PASS")
        self.dispatch("--after", "C03", error="C03.json")
        self.receipt("C03", None)
        self.assertEqual(self.dispatch("--after", "C03")["status"], "PASS")
        self.assertFalse((self.repo / "unexpected").exists())

    def test_stop_on_blocked_running_failure_or_invalid_units(self):
        for status in ("RUNNING", "FAIL"):
            self.update(status=status, blocker="permission")
            self.dispatch(error=status)
        self.receipt("C01", "C02")
        self.update(status="BLOCKED", lastPassed="C01", current="C02", blocker="permission")
        self.receipt("C02", "C02", status="BLOCKED")
        self.dispatch("--after", "C01,C02", error="BLOCKED")
        stopped = self.dispatch()
        self.assertEqual(stopped["status"], "BLOCKED")
        self.assertEqual(stopped["blocker"], "permission")
        self.assertEqual(stopped["cards"], ["C02"])
        self.assertEqual(json.loads(self.progress.read_text()), self.state)
        (self.root / "units.json").write_text('[["C01"], ["C03", "C02"]]', encoding="utf-8")
        self.dispatch(error="units.json")

    def test_snapshots_and_legacy_handoff_detect_dirty_file_drift(self):
        path = self.repo / "新增 file.txt"
        path.write_text("original", encoding="utf-8")
        self.dispatch(error="snapshot drift")
        self.dispatch("--save-snapshot", "C01", error="not the running card")
        self.update(status="RUNNING")
        ref = self.dispatch("--save-snapshot", "C01")["snapshot"]
        self.assertTrue(ref.startswith("snapshots/"))
        self.assertEqual(ref, self.dispatch("--save-snapshot", "C01")["snapshot"])
        self.receipt("C01", "C02", snapshot=ref)
        self.update(status="PENDING", lastPassed="C01", current="C02", snapshot=ref)
        self.assertEqual(self.dispatch()["cards"], ["C02"])
        self.git("add", "--", path.name)
        self.dispatch(error="snapshot drift")
        self.git("rm", "--cached", "--", path.name)
        (self.root / "units.json").unlink()
        (self.root / "WORKER.md").unlink()
        self.dispatch(error="units.json")
        (self.root / "START.md").write_text("legacy", encoding="utf-8")
        inline = json.loads((self.root / ref).read_text())
        self.update(snapshot=inline)
        self.receipt("C01", "C02", snapshot=inline)
        self.assertTrue(self.dispatch()["legacy"])
        path.write_text("changed", encoding="utf-8")
        self.dispatch(error="snapshot drift")


class PackTests(PackFixture):
    def test_reject_empty_and_one_card_plans_before_writing(self):
        for count in (0, 1):
            with self.subTest(count=count):
                cards = self.multi["cards"][:count]
                self.pack({**self.multi, "cards": cards}, error="at least two cards")
                self.assertFalse(self.out.exists())

    def test_review_and_execution_links_in_handoff_and_commands_are_data(self):
        card = self.multi["cards"][0]
        card["verify"] = ["touch unexpected", "echo $HOME"]
        result = self.pack(self.multi)
        root = self.out / "fix-cache"
        self.assertIn(str(root / "PLAN.md"), result)
        self.assertIn(str(root / "START.md"), result)
        self.assertIn('/pb-code "', result)
        self.assertLess(result.index("PLAN.md"), result.index("START.md"))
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
        review = (root / "PLAN.md").read_text(encoding="utf-8")
        self.assertIn("[PLAN.md](PLAN.md)", start)
        self.assertIn("[START.md](START.md)", review)
        self.assertIn(self.multi["base"], review)
        for section in self.multi["overview"].values():
            points = section if isinstance(section, list) else [section]
            for point in points:
                self.assertIn(point, review)
        for index, card in enumerate(self.multi["cards"], 1):
            self.assertIn(f"[C{index:02}](tasks/C{index:02}.md) {card['goal']}", review)
            self.assertNotIn(card["verify"][0], review)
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
        self.assertNotIn(self.multi["overview"]["context"], start + first + last)
        self.assertFalse((root / "contracts").exists())
        for body in (first, last):
            self.assertIn(self.multi["contracts"]["item-key"], body)
        worker = (root / "WORKER.md").read_text(encoding="utf-8")
        for part in ("NOT_RUN", "BLOCKED", "snapshot", "receipts/", "不重复实施"):
            self.assertIn(part, start + worker)
        self.assertIn("WORKER.md", start)
        self.assertEqual(state["protocol"], 2)
        self.assertIn("--begin", worker)
        self.assertIn("--finish", worker)
        self.assertEqual(json.loads((root / "units.json").read_text()), [["C01"], ["C02"]])
        self.assertEqual(list((root / "snapshots").iterdir()), [])
        self.assertEqual(self.git("status", "--porcelain", "-uall"), "")

    def test_grouped_units_must_partition_in_order(self):
        for units in (None, [], [[]], [["C02", "C01"]], [["C01"]], [["C01"], ["C01", "C02"]]):
            with self.subTest(units=units):
                self.pack({**self.multi, "units": units}, error="units")
                self.assertFalse(self.out.exists())
        self.multi["cards"] *= 2
        self.pack({**self.multi, "units": [["C01", "C02", "C03", "C04"]]}, error="1-3")
        self.multi["cards"][-1] = {**self.multi["cards"][-1], "scope": []}
        self.pack({**self.multi, "units": [["C01", "C02"], ["C03", "C04"]]}, error="read-only")
        units = [["C01", "C02", "C03"], ["C04"]]
        self.pack({**self.multi, "units": units})
        root = self.out / "fix-cache"
        self.assertEqual(json.loads((root / "units.json").read_text()), units)
        self.pack("", "--check", root)
        (root / "WORKER.md").unlink()
        self.pack("", "--check", root, error="WORKER.md")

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
        self.pack("", "--check", root)

    def test_review_requires_real_sections_before_writing(self):
        for field, value in (("context", " "), ("flow", []), ("risks", "none"),
                             ("validation", [""]), ("extra", ["unknown"])):
            with self.subTest(field=field):
                overview = {**self.multi["overview"], field: value}
                self.pack({**self.multi, "overview": overview}, error="overview")
                self.assertFalse(self.out.exists())
        del self.multi["overview"]
        self.pack(self.multi, error="overview")
        self.assertFalse(self.out.exists())

    def test_check_detects_stale_pending_instructions_without_changing_progress(self):
        self.multi["cards"][0]["read"].append("src/retired/key.ts")
        self.multi["cards"][1]["verify"].append("touch unexpected")
        self.pack(self.multi)
        root = self.out / "fix-cache"
        progress = root / "progress.json"
        state = json.loads(progress.read_text(encoding="utf-8"))
        check = ("--check", root, "--retired", "src/retired/")
        self.pack("", *check, error="C01")
        state.update(lastPassed="C01", current="C02")
        progress.write_text(json.dumps(state), encoding="utf-8")
        self.pack("", *check)
        self.pack("", *check, "--retired", "touch unexpected", error="C02")
        self.assertFalse((self.repo / "unexpected").exists())
        self.assertEqual(json.loads(progress.read_text(encoding="utf-8")), state)

    def test_check_follows_inserted_card_order_not_filename_order(self):
        self.multi["cards"].append({**self.multi["cards"][0], "goal": "追加的中间验收"})
        self.pack(self.multi)
        root = self.out / "fix-cache"
        review = root / "PLAN.md"
        prefix, second, third = review.read_text(encoding="utf-8").rstrip().rsplit("\n", 2)
        review.write_text(f"{prefix}\n{third}\n{second}\n", encoding="utf-8")
        for label, old, new in (("C01", "C02", "C03"), ("C03", "null", "C02"),
                                ("C02", "C03", "null")):
            path = root / f"tasks/{label}.md"
            body = path.read_text(encoding="utf-8")
            path.write_text(body.replace(f"下一卡：`{old}`", f"下一卡：`{new}`"), encoding="utf-8")
        self.pack("", "--check", root, error="units")
        (root / "units.json").write_text('[["C01"], ["C03", "C02"]]', encoding="utf-8")
        self.pack("", "--check", root)
        progress = root / "progress.json"
        state = json.loads(progress.read_text(encoding="utf-8"))
        state.update(lastPassed="C01", current="C02")
        progress.write_text(json.dumps(state), encoding="utf-8")
        self.pack("", "--check", root, error="progress.json")

    def test_check_rejects_drift_between_review_tasks_and_contracts(self):
        self.multi["contracts"]["item-key"] = "old-contract " * 30
        self.pack(self.multi)
        root = self.out / "fix-cache"
        args = ("--check", root)
        self.pack("", *args, "--retired", "old-contract", error="item-key.md")
        card = root / "tasks/C01.md"
        body = card.read_text(encoding="utf-8")
        for old, new, error in (
            (self.multi["cards"][0]["goal"], "changed", "goal differs"),
            ("下一卡：`C02`", "下一卡：`null`", "expected next"),
            ("- src/key.ts\n", "- src/{key,store}.ts\n", "exact repository-relative"),
            ("../contracts/item-key.md", "../contracts/other.md", "invalid contract link"),
        ):
            with self.subTest(error=error):
                card.write_text(body.replace(old, new), encoding="utf-8")
                self.pack("", *args, error=error)
        card.write_text(body, encoding="utf-8")
        (root / "contracts/item-key.md").unlink()
        self.pack("", *args, error="item-key.md")

    def test_invalid_second_card_leaves_no_partial_pack(self):
        original = self.multi["cards"][1]
        for change in ({"scope": ["../other"]}, {"scope": ["src/*"]},
                       {"scope": ["src/{one,two}.ts"]}, {"scope": ["a", "a"]},
                       {"goal": "one\ntwo"}, {"verify": ["one\ntwo"]},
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
