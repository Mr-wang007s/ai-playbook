"""Render a review plan and execution pack from JSON, or check an existing pack."""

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
OVERVIEW_LISTS = ("scope", "non_goals", "decisions", "flow", "interfaces", "risks", "validation")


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


def validate_units(units, ids, readonly):
    require(isinstance(units, list) and all(
        isinstance(group, list) and 1 <= len(group) <= 3 for group in units),
        "units: expected groups of 1-3 cards")
    require([card for group in units for card in group] == ids,
            "units: cover each card exactly once in roadmap order")
    for group in units:
        require(len(group) == 1 or readonly.isdisjoint(group),
                "units: keep read-only acceptance separate")


def validate_scope(paths, label):
    require(len(paths) == len(set(paths)), f"{label}: duplicate scope path")
    for name in paths:
        require(name == name.strip()
                and not any(p.lower() in ("", ".", "..", ".git", ".playbook") for p in name.split("/"))
                and not re.search(r"[\\:*?\[\]{}\x00-\x1f]", name),
                f"{label}: expected exact repository-relative file, got {name!r}")


def validate(plan):
    fields(plan, {"task", "base", "goal", "overview", "cards"}, {"rules", "contracts", "units"}, "plan")
    require(text(plan["task"]) and SLUG.fullmatch(plan["task"]), "invalid task name")
    require(text(plan["base"]) and re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", plan["base"]),
            "expected full Git base SHA")
    require(text(plan["goal"]) and len(plan["goal"].splitlines()) == 1, "expected one-line goal")
    overview = plan["overview"]
    fields(overview, {"context", *OVERVIEW_LISTS}, set(), "overview")
    require(text(overview["context"]), "overview: missing context")
    for key in OVERVIEW_LISTS:
        strings(overview[key], f"overview.{key}")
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
        require(len(card["goal"].splitlines()) == 1, f"{label}: expected one-line goal")
        for key in ("read", "decisions", "steps", "scope", "verify", "use"):
            strings(card.get(key, []), f"{label}.{key}", key in ("scope", "verify", "use"))
        require(all("\n" not in cmd and "\r" not in cmd for cmd in card["verify"]),
                f"{label}: each verification command must fit on one line")
        validate_scope(card["scope"], label)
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


def render_overview(plan):
    overview = plan["overview"]
    roadmap = bullets(f"[{number(i)}](tasks/{number(i)}.md) {card['goal']}"
                      for i, card in enumerate(plan["cards"]))
    return template("plan.md", task=plan["task"], goal=plan["goal"], base=plan["base"],
                    entry="[START.md](START.md)", context=overview["context"], roadmap=roadmap,
                    **{key: bullets(overview[key]) for key in OVERVIEW_LISTS})


def render(plan):
    uses = validate(plan)
    contracts = plan.get("contracts", {})
    # Short decisions stay on the card. Only long, shared contracts need another read.
    shared = {k for k, count in uses.items() if count > 1 and len(contracts[k]) > 240}
    files = {f"contracts/{k}.md": contracts[k].strip() + "\n" for k in shared}
    files["PLAN.md"] = render_overview(plan)
    files["START.md"] = template("start.md", task=plan["task"], base=plan["base"],
                                 review="[PLAN.md](PLAN.md)", worker="[WORKER.md](WORKER.md)",
                                 goal=plan["goal"], rules=bullets(plan.get("rules", [])))
    cards = plan["cards"]
    ids = [number(i) for i in range(len(cards))]
    units = plan.get("units", [[label] for label in ids])
    validate_units(units, ids, {label for label, card in zip(ids, cards) if not card["scope"]})
    files["units.json"] = json.dumps(units) + "\n"
    files["WORKER.md"] = template("worker.md")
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
    progress = {"protocol": 2, "task": plan["task"], "base": plan["base"], "head": plan["base"],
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
        (staged / "snapshots").mkdir()
        for name, content in files.items():
            path = staged / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        staged.rename(folder)
    return folder / "START.md"


def check_pack(folder, retired):
    """Check the handoff after in-place edits. Never execute commands or update progress."""
    state = json.loads((folder / "progress.json").read_text(encoding="utf-8"),
                       object_pairs_hook=unique_object)
    require(isinstance(state, dict) and {"current", "lastPassed", "status"} <= state.keys(),
            "invalid progress.json")
    review = (folder / "PLAN.md").read_text(encoding="utf-8")
    start = (folder / "START.md").read_text(encoding="utf-8")
    require("[START.md](START.md)" in review and "[PLAN.md](PLAN.md)" in start,
            "missing PLAN.md / START.md handoff link")
    rows = re.findall(r"^- \[(C\d{2,})\]\(tasks/\1\.md\) (.+)$", review, re.M)
    ids = [label for label, _ in rows]
    actual = {path.stem for path in (folder / "tasks").glob("*.md")}
    require(len(ids) >= 2 and len(set(ids)) == len(ids) and set(ids) == actual,
            "PLAN.md roadmap and task files differ")
    current = state["current"]
    require((state["lastPassed"], current) in zip([None] + ids, ids + [None])
            and (current is None) == (state["status"] == "PASS"),
            "roadmap conflicts with progress.json")
    first_pending = ids.index(current) if current else len(ids)
    active = {"START.md": start}
    readonly = set()
    for i, (label, goal) in enumerate(rows):
        card = (folder / "tasks" / f"{label}.md").read_text(encoding="utf-8")
        require(card.startswith(f"## {label} · 1. 目标：{goal}\n"),
                f"{label}: goal differs from PLAN.md")
        following = ids[i + 1] if i + 1 < len(ids) else "null"
        require(re.findall(r"^仅 PASS 后的下一卡：`([^`]+)`", card, re.M) == [following],
                f"{label}: expected next {following}")
        if "\n只读，禁止改业务文件。\n" in card:
            readonly.add(label)
        if i < first_pending:
            continue
        active[label] = card
        scope = re.search(r"^### 4\. [^\n]+\n(.+?)\n\n### 5\. ", card, re.M | re.S)
        require(scope, f"{label}: missing scope")
        if scope[1] != "只读，禁止改业务文件。":
            lines = scope[1].splitlines()
            require(all(line.startswith("- ") for line in lines), f"{label}: invalid scope")
            validate_scope([line[2:] for line in lines], label)
        for ref in re.findall(r"^- 必读契约：(.*)$", card, re.M):
            match = re.fullmatch(r"\[([a-z0-9_-]+)\]\(\.\./contracts/\1\.md\)", ref)
            require(match, f"{label}: invalid contract link: {ref}")
            path = folder / "contracts" / f"{match[1]}.md"
            active[path.name] = path.read_text(encoding="utf-8")
            require(text(active[path.name]), f"{label}: empty contract {path.name}")
    units_path = folder / "units.json"
    worker = folder / "WORKER.md"
    if units_path.exists() or worker.exists() or "[WORKER.md](WORKER.md)" in start:
        validate_units(json.loads(units_path.read_text(encoding="utf-8")), ids, readonly)
        active["WORKER.md"] = worker.read_text(encoding="utf-8")
        require(text(active["WORKER.md"]), "empty WORKER.md")
        require(("--begin" in active["WORKER.md"]) == (state.get("protocol") == 2),
                "WORKER.md and progress protocol differ")
    for token in retired:
        hits = [name for name, body in active.items() if token in body]
        require(not hits, f"retired text {token!r} in {', '.join(hits)}")
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--out-dir", type=Path, help="external parent directory instead of .playbook")
    mode.add_argument("--check", type=Path, metavar="PACK", help="read-only handoff consistency check")
    parser.add_argument("--retired", action="append", default=[], metavar="TEXT",
                        help="with --check, reject obsolete literal text in pending instructions")
    args = parser.parse_args()
    try:
        if args.check is not None:
            count = check_pack(args.check, args.retired)
            print(f"交接结构一致（{count} 张卡），未验证业务语义或执行结果。")
            return 0
        require(not args.retired, "--retired requires --check")
        plan = json.load(sys.stdin, object_pairs_hook=unique_object)
        entry = publish(plan, args.out_dir)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 1
    print(f'{plan["goal"]}（{len(plan["cards"])} 张卡）')
    print(f"评审总方案：{entry.with_name('PLAN.md')}")
    print(f'确认后在新会话输入：/pb-code "{entry}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
