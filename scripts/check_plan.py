"""Check scope or explicitly save a new worktree-local plan. Never runs plan commands."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def text(value):
    return isinstance(value, str) and bool(value.strip())


def validate(plan):
    if not isinstance(plan, dict) or not all(text(plan.get(k)) for k in ("task", "goal")):
        raise ValueError("task and goal must be non-empty strings")
    if plan.get("level") not in ("L1", "L2", "L3"):
        raise ValueError("expected level L1/L2/L3")
    if not text(plan.get("base")) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", plan["base"]):
        raise ValueError("base must be a full lowercase Git commit SHA")
    for key in ("scope", "changes", "verify", "risk"):
        items = plan.get(key)
        if not isinstance(items, list) or not all(map(text, items)):
            raise ValueError(f"{key} must be an array of non-empty strings")
        if not items and key in ("scope", "changes"):
            raise ValueError(f"empty {key}")
    for path in plan["scope"]:
        if (any(part in ("", ".", "..") for part in path.split("/"))
                or re.search(r"[\\:*?\[\]\x00-\x1f]", path)):
            raise ValueError(f"expected exact repository-relative file: {path!r}")
    ac = plan.get("acceptance")
    if not isinstance(ac, dict) or not ac or not all(
        re.fullmatch(r"AC[1-9]\d*", key) and text(value) for key, value in ac.items()
    ):
        raise ValueError("acceptance requires AC1, AC2, ... with non-empty outcomes")


def git(*args):
    return subprocess.check_output(["git", *args])


def task_path(task):
    if not re.fullmatch(r"[A-Z][A-Z0-9]{0,15}-[0-9]{1,8}", task):
        raise ValueError("expected task ID like CACHE-1")
    folder = git("rev-parse", "--git-path", "ai-playbook").rstrip(b"\n")
    return Path(os.fsdecode(folder)) / task / "plan.json"


def paths(*args):
    return {os.fsdecode(p) for p in git(*args).split(b"\0") if p}


def diff(*refs):
    # Both ends of a rename need permission, including the deleted source.
    return paths("diff", "--no-renames", "--name-only", "-z", *refs, "--")


def check(plan, mode):
    validate(plan)
    if git("rev-parse", "--show-prefix").strip():
        raise ValueError("run from the repository root")
    base = plan["base"]
    head = git("rev-parse", "HEAD").decode().strip()
    if base != head:
        if mode == "start":
            raise ValueError("HEAD differs from base; verify before resuming")
        git("merge-base", "--is-ancestor", base, head)

    untracked = paths("ls-files", "--others", "--exclude-standard", "-z")
    net = diff(base) | untracked
    # A later edit can hide an out-of-scope staged or committed change.
    seen = net | diff("--cached", "HEAD") | diff()
    if base != head:
        seen |= diff(base, head)
    outside = seen - set(plan["scope"])
    if outside:
        raise ValueError(f"outside scope: {sorted(outside)!r}")
    if mode == "start" and seen:
        raise ValueError("existing changes; isolate or verify before resuming")
    if mode == "final" and not net:
        raise ValueError("no net changes to review")
    return sorted(net)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("plan", type=Path, nargs="?")
    source.add_argument("--task", help="read a local plan by ID, e.g. CACHE-1")
    source.add_argument("--save", action="store_true", help="create a local plan from JSON on stdin")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--resume", dest="mode", action="store_const", const="resume")
    modes.add_argument("--final", dest="mode", action="store_const", const="final")
    parser.set_defaults(mode="start")
    args = parser.parse_args()
    if args.save and args.mode != "start":
        parser.error("--save is only for new plans")
    try:
        if args.save:
            plan = json.load(sys.stdin)
        else:
            path = task_path(args.task) if args.task is not None else args.plan
            plan = json.loads(path.read_text(encoding="utf-8"))
            if args.task and (not isinstance(plan, dict) or plan.get("task") != args.task):
                raise ValueError("task ID differs from saved plan")
        changed = check(plan, args.mode)
        if args.save:
            path = task_path(plan["task"])
            path.parent.mkdir(parents=True, exist_ok=False)
            with path.open("x", encoding="utf-8") as output:
                json.dump(plan, output, ensure_ascii=False, indent=2)
                output.write("\n")
            print(f'{path} -> /pb-code {plan["task"]}')
            return 0
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"scope": "OK", "changed": changed}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
