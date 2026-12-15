"""Read-only contract and Git scope check. Never runs plan commands."""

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
    parser.add_argument("plan", type=Path)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--resume", dest="mode", action="store_const", const="resume")
    modes.add_argument("--final", dest="mode", action="store_const", const="final")
    parser.set_defaults(mode="start")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        changed = check(plan, args.mode)
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"scope": "OK", "changed": changed}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
