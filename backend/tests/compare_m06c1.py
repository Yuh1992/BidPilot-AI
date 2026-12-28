"""Validate matched M06-C runs and export paired decisions, including extra alerts."""

import csv
import json
import sys
from pathlib import Path

from score_m06c import align, digest, metrics

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "docs/evaluation/M06C1"


def compare(samples, earlier, later):
    frozen = json.loads((ARCHIVE / "frozen.json").read_text(encoding="utf8"))
    for name, expected in frozen.items():
        if digest(ROOT / name) != expected:
            raise ValueError(f"Frozen artifact changed: {name}")
    source = ROOT / "samples/synthetic" / samples
    labels = json.loads((source / "labels.json").read_text(encoding="utf8"))
    before, after = [json.loads(path.read_text(encoding="utf8")) for path in (earlier, later)]
    for key in ("schema", "inputs", "revisions", "digest", "ollama", "python", "code"):
        if key == "code":
            changes = {
                k
                for k in before[key].keys() | after[key].keys()
                if before[key].get(k) != after[key].get(k)
            }
            if changes != {"bid_checks.py", "review_rules.py"}:
                raise ValueError(f"Unexpected code changes: {changes}")
        elif before[key] != after[key]:
            raise ValueError(f"Unmatched {key}")
    if before["inputs"] != digest(source / "inputs.json"):
        raise ValueError("Wrong input set")
    paired = {}
    for phase, path, run in (("before", earlier, before), ("after", later, after)):
        stats = json.loads(path.with_suffix(".metrics.json").read_text(encoding="utf8"))
        if (
            stats["predictions"] != digest(path)
            or stats["labels"] != digest(source / "labels.json")
            or stats["scorer"] != digest(Path(__file__).with_name("score_m06c.py"))
            or list(labels) != list(run["cases"])
        ):
            raise ValueError("Unmatched predictions, labels, scorer or ordering")
        rows = []
        for case in labels:
            base = before["cases"][case]
            task = run["cases"][case]
            if task["status"] != "completed" or task["config"] != base["config"]:
                raise ValueError(f"Check task {case}")
            for key in "ABC":
                if task["versions"][key]["sha256"] != base["versions"][key]["sha256"]:
                    raise ValueError(f"Input changed: {case}{key}")
            for row in align(case, labels[case], task):
                rows.append(row)
                key = (case, row["category"], row["subject"])
                entry = paired.setdefault(
                    key,
                    {
                        k: row[k]
                        for k in ("case", "category", "subject", "expected", "expected_refs")
                    },
                )
                entry[phase] = row["actual"]
                entry[phase + "_refs"] = row["actual_refs"]
                entry[phase + "_seconds"] = task["seconds"]
        if metrics(rows) != stats["overall"]:
            raise ValueError("Metric mismatch")
    target = ARCHIVE / (earlier.stem + "-vs-" + later.stem + ".csv")
    columns = [
        "case",
        "category",
        "subject",
        "expected",
        "before",
        "after",
        "expected_refs",
        "before_refs",
        "after_refs",
        "before_seconds",
        "after_seconds",
    ]
    with target.open("x", encoding="utf-8-sig", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=columns)
        writer.writeheader()
        writer.writerows(paired.values())
    print(target.name)


if __name__ == "__main__":
    compare(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
