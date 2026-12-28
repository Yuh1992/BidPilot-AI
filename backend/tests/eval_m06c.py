"""Opt-in post-competition benchmark. Predictions never read reference labels."""

import hashlib
import io
import json
import os
import platform
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

import httpx
import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import db, retrieval, review_rules
from app.main import app

SOURCE = db.ROOT / "samples/synthetic/M06C/inputs.json"
KINDS = {"tender": "A", "commercial": "B", "technical": "C"}
CATEGORIES = ["mandatory", "deviation", "visibility", "top_score", "consistency", "text_quality"]


def sha(data):
    return hashlib.sha256(data).hexdigest()


def document(paragraphs):
    doc = Document()
    for line in paragraphs:
        doc.add_paragraph(line)
    raw, out = io.BytesIO(), io.BytesIO()
    doc.save(raw)
    # Normalize ZIP entry timestamps to make the three input versions reproducible.
    with ZipFile(raw) as z, ZipFile(out, "w") as dest:
        for entry in z.infolist():
            entry.date_time = (2026, 1, 1, 0, 0, 0)
            dest.writestr(entry, z.read(entry), compress_type=ZIP_DEFLATED)
    return out.getvalue()


def get(response):
    response.raise_for_status()
    return response.json()


def run_case(client, case, inputs, record):
    project = "/api/projects/" + get(client.post("/api/projects", json={"name": case}))["id"]
    versions = record["versions"] = {}
    for kind, letter in KINDS.items():
        content = document(inputs[kind])
        result = get(
            client.post(
                project + "/documents",
                data={"label": letter, "kind": kind},
                files={"file": (case + letter + ".docx", content)},
            )
        )
        versions[letter] = {"id": result["version_id"], "sha256": sha(content)}
    route = project + "/reviews"
    selection = {
        "categories": CATEGORIES,
        "tender_version_id": versions["A"]["id"],
        "bid_version_ids": [versions[k]["id"] for k in "BC"],
    }
    start = time.perf_counter()
    task = get(client.post(route, json=selection, headers={"Idempotency-Key": str(uuid4())}))
    record["seconds"] = round(time.perf_counter() - start, 4)
    path = route + "/" + task["id"]
    task = get(client.get(path))
    record.update({k: task[k] for k in ("id", "status", "error_code", "config", "total_checks")})
    checks = get(client.get(path + "/checks"))
    if len(checks["items"]) != checks["total"]:
        raise ValueError("pagination")
    for item in checks["items"]:
        detail = get(client.get(path + "/checks/" + item["id"]))
        ev = []
        for e in detail["evidence"]:
            label = e["label"]
            pos = e["locator"]["paragraph"]
            kind = next(k for k, v in KINDS.items() if v == label)
            start, end = e["start_offset"], e["end_offset"]
            valid = (
                versions[label]["id"] == e["version_id"]
                and e["version_no"] == 1
                and (e["side"] == "tender") == (label == "A")
                and 1 <= pos <= len(inputs[kind])
                and 0 <= start < end
                and inputs[kind][pos - 1][start:end] == e["quote"]
                and end - start == len(e["quote"])
            )
            ev.append({"ref": label + str(pos), "span": [start, end], "valid": valid})
        record["items"].append(
            dict(
                category=item["category"],
                subject=item["subject"],
                outcome=item["outcome"],
                gap=(item["scoring"] or {}).get("gap"),
                evidence=ev,
            )
        )


@pytest.mark.skipif(os.getenv("BIDPILOT_EVAL") != "1", reason="explicit M06-C evaluation only")
def test_collect(database):
    assert os.getenv("BIDPILOT_MODEL_TEST") == "1"
    root = db.ROOT / "docs/evaluation"
    root.mkdir(parents=True, exist_ok=True)
    now = datetime.now().astimezone()
    target = root / now.strftime("run-%Y%m%d-%H%M%S.json")
    with httpx.Client(trust_env=False, base_url="http://127.0.0.1:11434") as api:
        model = next(
            m for m in get(api.get("/api/tags"))["models"] if m["name"] == review_rules.QWEN
        )
        ollama = get(api.get("/api/version"))["version"]
    hub = Path(os.getenv("HF_HOME", "D:/huggingface_cache")) / "hub"
    revisions = {
        m: (hub / ("models--" + m.replace("/", "--")) / "refs/main").read_text().strip()
        for m in (retrieval.MODEL, retrieval.RERANK)
    }
    sources = [*sorted((db.ROOT / "backend/app").glob("*.py")), Path(__file__)]
    run = dict(
        start=now.isoformat(),
        python=platform.python_version(),
        ollama=ollama,
        digest=model["digest"],
        revisions=revisions,
        inputs=sha(SOURCE.read_bytes()),
        code={p.name: sha(p.read_bytes()) for p in sources},
        schema=database.scalar(text("SELECT version_num FROM app.alembic_version")),
        cases={},
    )
    with TestClient(app) as client:
        for case, inputs in json.loads(SOURCE.read_text(encoding="utf8")).items():
            record = run["cases"][case] = {"items": []}
            try:
                with database.begin_nested():
                    run_case(client, case, inputs, record)
            except Exception as exc:
                record.update(status="failed", error_code=type(exc).__name__)
            print(
                case, record["status"], record.get("seconds"), record.get("error_code"), flush=True
            )
    run["end"] = datetime.now().astimezone().isoformat()
    with target.open("x", encoding="utf8") as out:
        json.dump(run, out, ensure_ascii=False, indent=2)
    assert all(c["status"] == "completed" for c in run["cases"].values())
