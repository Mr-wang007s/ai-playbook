import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"


class PluginTests(unittest.TestCase):
    def test_manifests(self):
        folder = ROOT / ".claude-plugin"
        plugin = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
        market = json.loads((folder / "marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(plugin["name"], "ai-playbook")
        self.assertRegex(plugin["version"], r"^\d+\.\d+\.\d+$")
        self.assertIn((plugin["name"], "./"),
                      [(entry["name"], entry["source"]) for entry in market["plugins"]])

    def test_entry_points(self):
        required = {"pb-scan", "pb-plan", "pb-code", "pb-review", "pb-learn"}
        folders = {p.name for p in SKILLS.iterdir() if p.is_dir()}
        self.assertFalse(required - folders)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"/ai-playbook:([\w-]+)", readme)), folders)
        for name in folders:
            with self.subTest(skill=name):
                content = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
                header, delimiter, body = content.partition("\n---\n")
                self.assertTrue(delimiter and header.startswith("---\n") and body.strip())
                self.assertIn(f"name: {name}", header.splitlines())
                self.assertIn("disable-model-invocation: true", header.splitlines())
                self.assertRegex(header, r'(?m)^argument-hint: "[^"]+"$')
                self.assertRegex(header, r"(?m)^description: \S")
                # A size guard, not a model-specific token count.
                self.assertLessEqual(len(content.encode()), 3500, "move long examples to references/")

    def test_skill_handoffs_point_to_installed_commands(self):
        for path in SKILLS.glob("*/SKILL.md"):
            for name in re.findall(r"/(pb-[\w-]+)", path.read_text(encoding="utf-8")):
                self.assertTrue((SKILLS / name / "SKILL.md").is_file(), f"{path}: {name}")

    def test_local_references(self):
        for path in [ROOT / "README.md", *SKILLS.rglob("*.md")]:
            for ref in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                if not ref.startswith(("https://", "http://", "#")):
                    self.assertTrue((path.parent / ref.split("#")[0]).exists(), f"{path}: {ref}")
