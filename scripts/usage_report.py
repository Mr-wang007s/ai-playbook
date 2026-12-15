"""Summarize manually exported per-task JSON lines without model/API calls."""

import json
import sys


def summarize(lines):
    totals = {}
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        row = json.loads(line)
        fields = ("gpt_in", "gpt_out", "flash_in", "flash_out", "retries")
        if (not isinstance(row, dict)
                or not all(isinstance(row.get(k), str) and row[k].strip() for k in ("strategy", "task"))
                or type(row.get("accepted")) is not bool
                or any(type(row.get(k)) is not int or row[k] < 0 for k in fields)):
            raise ValueError(f"invalid or incomplete task on line {number}")
        group = totals.setdefault(row["strategy"], {
            "runs": 0, "accepted": 0, "gpt": 0, "flash": 0, "retries": 0,
        })
        group["runs"] += 1
        group["accepted"] += int(row["accepted"])
        group["gpt"] += row["gpt_in"] + row["gpt_out"]
        group["flash"] += row["flash_in"] + row["flash_out"]
        group["retries"] += row["retries"]

    for group in totals.values():
        # Include failed attempts in the numerator; no delivery means no ratio.
        group["total"] = group["gpt"] + group["flash"]
        for key in ("gpt", "total"):
            group[key + "_per_accepted"] = (
                round(group[key] / group["accepted"], 1) if group["accepted"] else None
            )
    return totals


if __name__ == "__main__":
    try:
        print(json.dumps(summarize(sys.stdin), indent=2, ensure_ascii=False))
    except ValueError as error:
        sys.exit(str(error))
