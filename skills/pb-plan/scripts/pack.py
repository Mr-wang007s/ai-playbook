"""Render a resumable multi-task execution pack from JSON on stdin."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
from string import Template
import subprocess
import sys
import tempfile


TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
SLUG = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"duplicate JSON field: {key}")
        obj[key] = value
    return obj


def text(value):
    return isinstance(value, str) and bool(value.strip())


def fields(obj, required, optional, label):
    require(isinstance(obj, dict), f"{label}: expected object")
    missing = required - obj.keys()
    extra = obj.keys() - required - optional
    require(not missing, f"{label}: missing {sorted(missing)}")
    require(not extra, f"{label}: unknown fields {sorted(extra)}")


def strings(items, label, allow_empty=False):
    require(isinstance(items, list) and (allow_empty or items) and all(map(text, items)),
            f"{label}: expected list of non-empty strings")


def number(i):
    return f"C{i + 1:02d}"


def validate(plan):
    fields(plan, {"task", "base", "goal", "cards"}, {"rules", "contracts"}, "plan")
    require(text(plan["task"]) and SLUG.fullmatch(plan["task"]), "invalid task name")
    require(text(plan["base"]) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", plan["base"]),
            "expected full Git base SHA")
    require(text(plan["goal"]), "missing goal")
    strings(plan.get("rules", []), "rules", True)
    contracts = plan.get("contracts", {})
    require(isinstance(contracts, dict) and all(
        SLUG.fullmatch(k) and k == k.lower() and text(v) for k, v in contracts.items()),
        "contracts must map lowercase slugs to text")
    require(isinstance(plan["cards"], list) and len(plan["cards"]) >= 2,
            "expected at least two cards; separate implementation and independent acceptance if needed")
    used = Counter()
    for i, card in enumerate(plan["cards"]):
        label = number(i)
        fields(card, {"goal", "before", "read", "scope", "decisions", "steps", "acceptance",
                      "verify", "stop"}, {"use"}, label)
        for key in ("goal", "before", "stop"):
            require(text(card[key]), f"{label}: empty {key}")
        for key in ("read", "decisions", "steps", "scope", "verify", "use"):
            strings(card.get(key, []), f"{label}.{key}", key in ("scope", "verify", "use"))
        for name in card["scope"]:
            require(not any(p.lower() in ("", ".", "..", ".git", ".playbook") for p in name.split("/"))
                    and not re.search(r"[\\:*?\[\]\x00-\x1f]", name),
                    f"{label}: expected exact repository-relative file, got {name!r}")
        refs = card.get("use", [])
        require(len(set(refs)) == len(refs) and set(refs) <= contracts.keys(),
                f"{label}: unknown or duplicate contract")
        used.update(refs)
        ac = card["acceptance"]
        require(isinstance(ac, dict) and ac and all(
            re.fullmatch(r"AC[1-9][0-9]*", k) and text(v) for k, v in ac.items()),
            f"{label}: expected AC1, AC2 ... with observable outcomes")
    require(used.keys() == contracts.keys(), "unused contract")
    return used


def template(name, **values):
    return Template((TEMPLATES / name).read_text(encoding="utf-8")).substitute(values)


def bullets(items):
    return "\n".join(f"- {item}" for item in items)


def render(plan):
    uses = validate(plan)
    contracts = plan.get("contracts", {})
    # Short decisions stay on the card. Only long, shared contracts need another read.
    shared = {k for k, count in uses.items() if count > 1 and len(contracts[k]) > 240}
    files = {f"contracts/{k}.md": contracts[k].strip() + "\n" for k in shared}
    files["START.md"] = template("start.md", task=plan["task"], base=plan["base"],
                                 goal=plan["goal"], rules=bullets(plan.get("rules", [])))
    cards = plan["cards"]
    for i, card in enumerate(cards):
        decisions = list(card["decisions"])
        for ref in card.get("use", []):
            if ref in shared:
                decisions.append(f"必读契约：[{ref}](../contracts/{ref}.md)")
            else:
                decisions.append(f"{ref}：{contracts[ref]}")
        files[f"tasks/{number(i)}.md"] = template(
            "task.md", id=number(i), goal=card["goal"], before=card["before"],
            read=bullets(card["read"]), scope=bullets(card["scope"]) or "只读，禁止改业务文件。",
            decisions=bullets(decisions),
            steps="\n".join(f"{n}. {step}" for n, step in enumerate(card["steps"], 1)),
            acceptance=bullets(f"{k}：{v}" for k, v in card["acceptance"].items()),
            verify=bullets(f"`{cmd}`" for cmd in card["verify"]) or "按上述 AC 逐项人工取证。",
            stop=card["stop"], next=number(i + 1) if i + 1 < len(cards) else "null",
        )
    progress = {"task": plan["task"], "base": plan["base"], "head": plan["base"],
                "current": number(0), "status": "PENDING", "lastPassed": None,
                "attempts": 0, "blocker": None, "snapshot": None}
    files["progress.json"] = json.dumps(progress, ensure_ascii=False, indent=2) + "\n"
    return files


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", *args]).strip()


def output_root(out_dir):
    repo = Path.cwd().resolve()
    if out_dir is not None:
        root = out_dir.expanduser().resolve()
        require(root != repo and repo not in root.parents, "--out-dir must be outside the repository")
        root.mkdir(parents=True, exist_ok=True)
        return root

    root = repo / ".playbook"
    require(not root.is_symlink(), "refusing symlinked .playbook")
    if not root.exists():
        root.mkdir()
        # Keep generated plans local without modifying the project's .gitignore.
        with (root / ".gitignore").open("x", encoding="utf-8") as output:
            output.write("*\n")
    return root


def publish(plan, out_dir):
    files = render(plan)
    require(not git("rev-parse", "--show-prefix"), "run from the repository root")
    require(git("rev-parse", "HEAD").decode() == plan["base"], "HEAD differs from base")
    require(not git("status", "--porcelain", "-uall"), "start from a clean worktree")
    root = output_root(out_dir)
    folder = root / plan["task"]
    require(not os.path.lexists(folder), "task already exists")
    if out_dir is None:
        result = subprocess.run(["git", "check-ignore", "-q", "--", str(folder.relative_to(Path.cwd()))])
        require(result.returncode == 0, "existing .playbook is not ignored; use an external --out-dir")

    # Publish only after every file is ready. This directory is on the same filesystem.
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staged = Path(tmp) / "pack"
        (staged / "receipts").mkdir(parents=True)
        for name, content in files.items():
            path = staged / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        staged.rename(folder)
    return folder / "START.md"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, help="external parent directory instead of .playbook")
    args = parser.parse_args()
    try:
        plan = json.load(sys.stdin, object_pairs_hook=unique_object)
        entry = publish(plan, args.out_dir)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 1
    print(f'{plan["goal"]}（{len(plan["cards"])} 张卡）')
    print(f"读取「{entry}」，按文件执行全部任务，遇到阻塞就停。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
