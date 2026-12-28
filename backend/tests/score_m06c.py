"""Offline scoring only. No DB/model access and no mutation of predictions."""

import csv
import hashlib
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path

SAMPLES = Path(__file__).resolve().parents[2] / "samples/synthetic/M06C"


def align(case, labels, task):
    items = list(task["items"])
    for label in labels:
        matches = [
            i
            for i in items
            if (i["category"], i["subject"]) == (label["category"], label["subject"])
        ]
        if len(matches) > 1:
            raise ValueError("Nonunique prediction, review alignment before scoring")
        item = matches[0] if matches else {}
        if item:
            items.remove(item)
        actual = item.get("outcome", "missing")
        if task["status"] != "completed" and actual == "missing":
            actual = "incomplete"
        evidence = item.get("evidence", [])
        refs = sorted(e["ref"] for e in evidence)
        yield dict(
            case=case,
            category=label["category"],
            subject=label["subject"],
            expected=label["expected"],
            actual=actual,
            expected_refs=" ".join(sorted(label["refs"])),
            actual_refs=" ".join(refs),
            exact_refs=(sorted(label["refs"]) == refs and all(e["valid"] for e in evidence))
            if label["refs"]
            else None,
            expected_gap=label.get("gap"),
            actual_gap=item.get("gap"),
        )
    for item in items:
        yield dict(
            case=case,
            category=item["category"],
            subject=item["subject"],
            expected="extra",
            actual=item["outcome"],
            expected_refs="",
            actual_refs=" ".join(e["ref"] for e in item["evidence"]),
            exact_refs=None,
            expected_gap=None,
            actual_gap=item.get("gap"),
        )


def rate(n, d):
    return round(n / d, 5) if d else None


def metrics(rows):
    fixed = [r for r in rows if r["expected"] != "extra"]
    correct = sum(r["expected"] == r["actual"] for r in fixed)
    tp = sum(r["expected"] == r["actual"] == "deviation" for r in rows)
    fp = sum(r["actual"] == "deviation" for r in rows) - tp
    fn = sum(r["expected"] == "deviation" for r in fixed) - tp
    negatives = sum(r["expected"] != "deviation" for r in fixed)
    false_alerts = sum(r["expected"] != "deviation" and r["actual"] == "deviation" for r in fixed)
    refs = [r["exact_refs"] for r in fixed if r["exact_refs"] is not None]
    gaps = [r for r in fixed if r["expected_gap"] is not None]
    return dict(
        n=len(fixed),
        correct=correct,
        accuracy=rate(correct, len(fixed)),
        extra=len(rows) - len(fixed),
        tp=tp,
        fp=fp,
        fn=fn,
        precision=rate(tp, tp + fp),
        recall=rate(tp, tp + fn),
        f1=rate(2 * tp, 2 * tp + fp + fn),
        fpr=rate(false_alerts, negatives),
        fnr=rate(fn, fn + tp),
        refs_correct=sum(refs),
        refs_total=len(refs),
        gap_correct=sum(r["expected_gap"] == r["actual_gap"] for r in gaps),
        gap_total=len(gaps),
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def score(path):
    run = json.loads(path.read_text(encoding="utf8"))
    reference = SAMPLES / "labels.json"
    labels = json.loads(reference.read_text(encoding="utf8"))
    if run["inputs"] != digest(SAMPLES / "inputs.json") or labels.keys() != run["cases"].keys():
        raise ValueError("Input or case set mismatch")
    rows = [r for key in labels for r in align(key, labels[key], run["cases"][key])]
    cases = list(run["cases"].values())
    times = [c["seconds"] for c in cases if c["status"] == "completed"]
    evidence = [e for c in cases for i in c["items"] for e in i["evidence"]]
    summary = dict(
        predictions=digest(path),
        labels=digest(reference),
        scorer=digest(Path(__file__)),
        statuses=Counter(c["status"] for c in cases),
        overall=metrics(rows),
        by_category={
            k: metrics([r for r in rows if r["category"] == k])
            for k in sorted({r["category"] for r in rows})
        },
        matrix={
            k: Counter(r["actual"] for r in rows if r["expected"] == k)
            for k in sorted({r["expected"] for r in rows})
        },
        verified=sum(e["valid"] for e in evidence),
        citations=len(evidence),
        timing=dict(
            n=len(times),
            mean=statistics.mean(times),
            median=statistics.median(times),
            p95=sorted(times)[math.ceil(0.95 * len(times)) - 1],
        )
        if times
        else None,
    )
    with path.with_suffix(".csv").open("x", newline="", encoding="utf-8-sig") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    with path.with_suffix(".metrics.json").open("x", encoding="utf8") as out:
        json.dump(summary, out, indent=2, ensure_ascii=False)
    print(summary["overall"], summary["timing"])


if __name__ == "__main__":
    score(Path(sys.argv[1]))
