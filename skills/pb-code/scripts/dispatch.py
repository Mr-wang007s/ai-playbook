"""Dispatch one bounded assignment. Only worker calls may write handoff records."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import handoff
from handoff import require


def unique(pairs):
    obj = dict(pairs)
    require(len(pairs) == len(obj), "duplicate JSON field")
    return obj


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def git(*args, data=None):
    return subprocess.check_output(["git", "--no-optional-locks", *args], input=data)


def snapshot():
    if not git("status", "--porcelain", "-uall"):
        return None

    def digest(*flags):
        diff = git("diff", *flags, "--binary")
        return git("hash-object", "--stdin", data=diff).decode().strip()

    names = git("ls-files", "--others", "--exclude-standard", "-z")
    paths = [os.fsdecode(p) for p in names.split(b"\0") if p]
    untracked = {}
    for start in range(0, len(paths), 128):
        batch = paths[start:start + 128]
        hashes = git("hash-object", "--", *batch).decode().splitlines()
        require(len(batch) == len(hashes), "incomplete untracked snapshot")
        untracked.update(zip(batch, hashes))
    return {"cached": digest("--cached"), "worktree": digest(), "untracked": untracked}


def save_snapshot(folder, value):
    if value is None:
        return None
    body = json.dumps(value, sort_keys=True).encode()
    directory = folder / "snapshots"
    require(not directory.is_symlink(), "invalid snapshots directory")
    directory.mkdir(exist_ok=True)
    path = directory / (hashlib.sha256(body).hexdigest() + ".json")
    try:
        with path.open("xb") as out:
            out.write(body)
    except FileExistsError:
        require(not path.is_symlink() and path.read_bytes() == body, "snapshot conflict")
    return path.relative_to(folder).as_posix()


def load_snapshot(folder, ref):
    if ref is None or isinstance(ref, dict):  # Older packs use inline snapshots.
        return ref
    require(isinstance(ref, str) and re.fullmatch(r"snapshots/[a-zA-Z0-9_-]+\.json", ref),
            "invalid snapshot path")
    path = folder / ref
    require(not path.parent.is_symlink() and not path.is_symlink(), "invalid snapshot link")
    if re.fullmatch(r"[0-9a-f]{64}", path.stem):
        require(hashlib.sha256(path.read_bytes()).hexdigest() == path.stem, "snapshot content changed")
    value = read(path)
    require(isinstance(value, dict), "invalid snapshot")
    return value


def schedule(folder, start, managed):
    """Follow the actual card chain, including cards inserted during revision."""
    cards = {p.stem: p for p in (folder / "tasks").glob("*.md")}
    order, readonly, criteria = [], set(), {}
    label = "C01"
    while label != "null":
        require(label in cards and label not in criteria, f"missing or repeated card {label}")
        body = cards[label].read_text(encoding="utf-8")
        require(body.startswith(f"## {label} · "), f"{label}: wrong card header")
        order.append(label)
        criteria[label] = (handoff.requirements(body, label) if managed else
                           re.findall(r"^- (AC[1-9][0-9]*)：", body, re.M))
        if "\n只读，禁止改业务文件。\n" in body:
            readonly.add(label)
        targets = re.findall(r"^仅 PASS 后的下一卡：`(C[0-9]{2,}|null)`", body, re.M)
        require(len(targets) == 1, f"{label}: invalid next")
        label = targets[0]
    require(set(order) == set(cards), "unreachable cards")
    units = folder / "units.json"
    worker = folder / "WORKER.md"
    if not managed and not units.exists() and not worker.exists() and "[WORKER.md](WORKER.md)" not in start:
        return order, [[c] for c in order], None
    groups = read(units)
    instructions = worker.read_text(encoding="utf-8")
    require(instructions.strip() and ("--begin" in instructions) == managed,
            "WORKER.md and progress protocol differ")
    if managed:
        review = (folder / "PLAN.md").read_text(encoding="utf-8")
        require(re.findall(r"^- \[(C\d{2,})\]\(tasks/\1\.md\) ", review, re.M) == order,
                "PLAN.md conflicts with card chain")
    require(isinstance(groups, list) and all(isinstance(g, list) and 1 <= len(g) <= 3 for g in groups)
            and [c for g in groups for c in g] == order
            and all(len(g) == 1 or readonly.isdisjoint(g) for g in groups),
            "units.json conflicts with card chain or acceptance boundaries")
    return order, groups, criteria


def remaining(groups, current):
    group = next(g for g in groups if current in g)
    return group[group.index(current):]


def passed(folder, card, following, head, criteria):
    receipt = read(folder / "receipts" / f"{card}.json")
    require(isinstance(receipt, dict) and receipt.get("card") == card
            and receipt.get("status") == "PASS" and receipt.get("head") == head
            and "next" in receipt and receipt["next"] == following
            and not receipt.get("blocker") and "snapshot" in receipt
            and receipt.get("proof") and receipt.get("verify"), f"{card}: invalid PASS receipt")
    if criteria is not None and isinstance(criteria[card], list):
        proof = receipt["proof"]
        require(criteria[card] and isinstance(proof, dict) and all(
            isinstance(proof.get(ac), str) and proof[ac].strip() for ac in criteria[card]),
            f"{card}: missing acceptance evidence")
    return receipt


def dispatch(folder, args):
    state = read(folder / "progress.json")
    require(isinstance(state, dict) and {"current", "status", "lastPassed", "snapshot"} <= state.keys()
            and state.get("task") == folder.name, "invalid progress.json or task")
    current, status = state["current"], state["status"]
    blocked = status == "BLOCKED"
    managed = state.get("protocol") == 2
    require(state.get("protocol", 1) in (1, 2), "unsupported pack protocol")
    if args.begin or args.finish:
        require(managed and current == (args.begin or args.finish), "not the current managed card")
    if args.finish:
        require(status == "RUNNING", "only a running card can finish")
    elif not args.save_snapshot:
        require(status in ("PENDING", "PASS") or (blocked and args.after is None),
                f"{current} {status}: {str(state.get('blocker') or 'inspect handoff')[:200]}")
    require(not git("rev-parse", "--show-prefix").strip(), "run from the repository root")
    head = git("rev-parse", "HEAD").decode().strip()
    require(head == state.get("head") == state.get("base"), "HEAD/base drift")
    if args.save_snapshot:
        require(not managed and status == "RUNNING" and args.save_snapshot == current, "not the running card")
        return {"snapshot": save_snapshot(folder, snapshot())}

    start = (folder / "START.md").read_text(encoding="utf-8")
    order, groups, criteria = schedule(folder, start, managed)
    require(current is None or current in order, "unknown current card")
    index = len(order) if current is None else order.index(current)
    previous = order[index - 1] if index else None
    require(previous == state["lastPassed"] and (current is None) == (status == "PASS"),
            "progress.json conflicts with card chain")
    require(bool(state.get("blocker")) == blocked, "inconsistent blocker")
    if args.after is not None:
        assigned = args.after.split(",")
        require(assigned[0] in order and remaining(groups, assigned[0]) == assigned
                and assigned == order[index - len(assigned):index], "unit did not advance as assigned")
    # Check the entire prefix even after a restart, without sending its contents to the model.
    expected_snapshot, baseline, note = None, None, ""
    for i in range(index):
        card = order[i]
        following = order[i + 1] if i + 1 < len(order) else None
        receipt = passed(folder, card, following, head, criteria)
        expected_snapshot = receipt["snapshot"]
        if managed:
            recorded = load_snapshot(folder, expected_snapshot)
            handoff.check_passed(receipt, criteria[card], baseline, recorded)
            baseline, note = recorded, receipt.get("handoff", "")
    if not blocked and not args.finish:
        require(expected_snapshot == state["snapshot"], "receipt and progress snapshot differ")
    partial = None
    if current:
        path = folder / "receipts" / f"{current}.json"
        if blocked or (args.finish and path.exists()):
            receipt = read(path)
            require(isinstance(receipt, dict) and receipt.get("card") == current
                    and receipt.get("status") == "BLOCKED" and receipt.get("next") == current
                    and receipt.get("head") == head and "snapshot" in receipt
                    and receipt["snapshot"] == state["snapshot"], f"{current}: reconcile existing receipt")
            if managed:
                partial = handoff.changed_files(baseline, load_snapshot(folder, state["snapshot"]),
                                                criteria[current], False)
                require(partial == receipt.get("changed"), f"{current}: blocked changes differ")
        else:
            require(not path.exists(), f"{current}: reconcile existing receipt")
        for later in order[index + 1:]:
            require(not (folder / "receipts" / f"{later}.json").exists(), f"{later}: unexpected future receipt")
    actual = handoff.worktree(git) if managed else snapshot()
    if args.finish:
        following = order[index + 1] if index + 1 < len(order) else None
        report = json.load(sys.stdin, object_pairs_hook=unique)
        receipt = handoff.report_result(state, criteria[current], report, baseline, actual, following)
        return handoff.publish(folder, state, receipt, save_snapshot(folder, actual))
    require(load_snapshot(folder, state["snapshot"]) == actual, "worktree snapshot drift")
    if current is None:
        return {"status": "PASS", "lastPassed": previous}
    if args.begin:
        result = {"status": "RUNNING", "card": current, "attempts": state["attempts"], "handoff": note}
        if blocked:
            result["partial"] = {"blocker": state["blocker"], "changed": partial}
        state.update(status="RUNNING", blocker=None)
        handoff.write_json(folder / "progress.json", state)
        return result
    result = {"status": "BLOCKED" if blocked else "READY", "pack": str(folder),
              "cards": remaining(groups, current), "legacy": criteria is None}
    if blocked:
        result["blocker"] = state["blocker"]
    return result


def run(args):
    folder = args.pack.resolve()
    if folder.is_file() and folder.name == "START.md":
        folder = folder.parent
    if not (args.begin or args.finish):
        return dispatch(folder, args)
    # Serialize short state transitions; RUNNING protects the card between calls.
    lock = folder / ".handoff.lock"
    lock.mkdir()
    try:
        return dispatch(folder, args)
    finally:
        lock.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path, help="pack directory or START.md")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--after", metavar="C01,C02", help="check the entire assignment before continuing")
    mode.add_argument("--begin", metavar="CARD", help="worker: claim a card before editing")
    mode.add_argument("--finish", metavar="CARD", help="worker: submit JSON evidence on stdin")
    mode.add_argument("--save-snapshot", metavar="CARD", help="worker only: persist a RUNNING snapshot")
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"STOP: {error}")


if __name__ == "__main__":
    main()
