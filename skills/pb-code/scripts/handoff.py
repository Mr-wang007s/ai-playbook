"""Per-card checks for script-managed packs. Commands in a card are data only."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def write_json(path, obj):
    """Replace one file atomically. The receipt must be published before progress."""
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
        json.dump(obj, tmp, ensure_ascii=False, indent=2)
        tmp.write("\n")
    try:
        os.replace(tmp.name, path)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)


def fingerprint(path):
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return "deleted"
    if stat.S_ISLNK(mode):
        return "link:" + hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
    require(stat.S_ISREG(mode), f"unsupported change: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"{mode:o}:{digest.hexdigest()}"


def worktree(git):
    """Fingerprint just visible changes, including repeated edits to the same file."""
    require(not git("diff", "--cached", "--name-only", "-z"), "staged changes; inspect before continuing")
    tracked = git("diff", "--no-renames", "--name-only", "-z")
    others = git("ls-files", "--others", "--exclude-standard", "-z")
    paths = [os.fsdecode(name) for name in (tracked + others).split(b"\0") if name]
    return {name: fingerprint(Path(name)) for name in paths} or None


def requirements(body, card):
    scope = re.search(r"^### 4\. [^\n]+\n(.+?)\n\n### 5\. ", body, re.M | re.S)
    ac = re.search(r"^### 7\. [^\n]+\n(.+?)\n\n验证方法（先核实权限和适用性）：\n(.+?)\n\n### 8\. ",
                   body, re.M | re.S)
    require(scope and ac, f"{card}: missing scope or acceptance section")
    paths = [] if scope[1] == "只读，禁止改业务文件。" else scope[1].splitlines()
    require(all(p.startswith("- ") and p[2:] for p in paths), f"{card}: invalid scope")
    keys = re.findall(r"^- (AC[1-9][0-9]*)：", ac[1], re.M)
    require(keys and len(keys) == len(set(keys)), f"{card}: invalid acceptance criteria")
    lines = [] if ac[2] == "按上述 AC 逐项人工取证。" else ac[2].splitlines()
    require(all(re.fullmatch(r"- `.+`", line) for line in lines), f"{card}: invalid verify commands")
    return {"scope": {p[2:] for p in paths}, "ac": keys, "commands": [s[3:-1] for s in lines]}


def changed_files(before, after, rule, passing):
    before, after = before or {}, after or {}
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    outside = [p for p in changed if p not in rule["scope"]]
    require(not outside, f"outside card scope: {outside[:5]}")
    require(not passing or not rule["scope"] or changed, "write card has no effective change")
    return changed


def check_proof(rule, proof):
    require(isinstance(proof, dict) and set(proof) == set(rule["ac"]) and all(
        isinstance(v, str) and v.strip() for v in proof.values()), "missing acceptance evidence")


def verify_record(rule, exits):
    require(isinstance(exits, list) and len(exits) <= len(rule["commands"])
            and all(type(code) is int for code in exits), "invalid command exit codes")
    return [{"command": cmd, "exit": exits[i] if i < len(exits) else "NOT_RUN"}
            for i, cmd in enumerate(rule["commands"])] or {"mode": "manual"}


def check_verification(rule, record):
    if not rule["commands"]:
        require(record == {"mode": "manual"}, "expected manual verification")
        return
    require(isinstance(record, list) and len(record) == len(rule["commands"])
            and all(isinstance(row, dict) and row.get("command") == command
                    and type(row.get("exit")) is int and row["exit"] == 0
                    for row, command in zip(record, rule["commands"])),
            "each required command needs an actual zero exit code")


def report_result(state, rule, report, before, after, following):
    require(isinstance(report, dict) and report.keys() <= {
        "status", "proof", "exits", "blocker", "handoff", "attempts"}, "invalid result fields")
    status = report.get("status")
    require(status in ("PASS", "BLOCKED", "FAIL"), "expected PASS, BLOCKED or FAIL")
    passing = status == "PASS"
    blocker = report.get("blocker")
    require(blocker is None if passing else isinstance(blocker, str) and blocker.strip(),
            "provide a blocker only for BLOCKED or FAIL")
    proof = report.get("proof", {})
    verification = verify_record(rule, report.get("exits", []))
    if passing:
        check_proof(rule, proof)
        check_verification(rule, verification)
    changed = changed_files(before, after, rule, passing)
    attempts = report.get("attempts", state["attempts"])
    require(type(attempts) is int and state["attempts"] <= attempts <= 2, "invalid repair count")
    note = report.get("handoff", "")
    require(isinstance(note, str) and len(note) <= 240, "handoff must be at most 240 characters")
    return {"card": state["current"], "status": status, "head": state["head"], "changed": changed,
            "proof": proof, "verify": verification, "blocker": blocker,
            "handoff": note, "attempts": attempts, "next": following if passing else state["current"]}


def check_passed(receipt, rule, before, after):
    require(receipt.get("changed") == changed_files(before, after, rule, True), "changed paths differ")
    check_proof(rule, receipt.get("proof"))
    check_verification(rule, receipt.get("verify"))


def publish(folder, state, receipt, ref):
    card = state["current"]
    receipt["snapshot"] = ref
    write_json(folder / "receipts" / f"{card}.json", receipt)
    if receipt["status"] == "PASS":
        state.update(current=receipt["next"], lastPassed=card, attempts=0, blocker=None,
                     status="PENDING" if receipt["next"] else "PASS")
    else:
        state.update(status=receipt["status"], attempts=receipt["attempts"], blocker=receipt["blocker"])
    state["snapshot"] = ref
    write_json(folder / "progress.json", state)
    return {"card": card, "status": receipt["status"], "next": receipt["next"]}
