import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import retrieval, review_rules
from app.main import app


def upload(client, project, letter, kind):
    from app.db import ROOT

    f = next((ROOT / "samples" / "synthetic").glob(letter + "-*.docx"))
    response = client.post(
        project + "/documents",
        data={"label": kind, "kind": kind},
        files={"file": (f.name, f.read_bytes())},
    )
    assert response.status_code == 202
    return response.json()


def submit(client, route, body, key=None):
    response = client.post(route, json=body, headers={"Idempotency-Key": key or str(uuid4())})
    return response


def setup_case(client):
    project = "/api/projects/" + client.post("/api/projects", json={"name": "S01"}).json()["id"]
    a, b, c = [
        upload(client, project, *pair)
        for pair in [("A", "tender"), ("B", "commercial"), ("C", "technical")]
    ]
    body = {
        "tender_version_id": a["version_id"],
        "bid_version_ids": [b["version_id"], c["version_id"]],
        "categories": ["mandatory", "deviation"],
    }
    return project, body, c["document_id"]


def verify(client, route, body):
    response = submit(client, route, body, "first")
    assert response.status_code == 202, response.text
    path = route + "/" + response.json()["id"]
    task = client.get(path).json()
    print(task["status"], task["error_code"], task["outcomes"])
    assert task["status"] == "completed", task["error_code"]
    assert task["total_checks"] == task["processed_checks"] == 3
    assert client.get(path + "/requirements").json()["total"] == 3
    checks = client.get(path + "/checks").json()["items"]
    assert [r["outcome"] for r in checks] == ["deviation", "deviation", "no_evidence"]
    for item in checks:
        evidence = client.get(path + "/checks/" + item["id"]).json()["evidence"]
        assert evidence[0]["side"] == "tender"
        assert all(e["end_offset"] - e["start_offset"] == len(e["quote"]) for e in evidence)
        assert all(e["version_id"] in body["bid_version_ids"] for e in evidence[1:])
    assert len(client.get(path + "/checks/" + checks[1]["id"]).json()["evidence"]) == 3
    return path


@pytest.fixture
def fast_models(monkeypatch):
    monkeypatch.setattr(retrieval, "make_index", lambda pid, blocks: lambda query: blocks)
    monkeypatch.setattr(
        review_rules,
        "semantic_judge",
        lambda req, candidates: review_rules.result("no_evidence", "未找到证据"),
    )


def verify_recheck(client, project, body, tech):
    from app.db import ROOT

    route = project + "/reviews"
    first = verify(client, route, body)
    original = client.get(first + "/checks").json()["items"]
    check = first + "/checks/" + original[0]["id"]
    opinion = {"action": "confirm", "comment": "<script>审查</script>", "expected_revision": 0}
    for action, n in zip(["confirm", "false_positive", "request_evidence"], range(3), strict=True):
        payload = {**opinion, "action": action, "expected_revision": n}
        result = client.post(check + "/decisions", json=payload)
        assert result.status_code == 201 and result.json()["revision"] == n + 1
        assert client.post(check + "/decisions", json=payload).status_code == 409
    assert client.post(check + "/decisions", json={**opinion, "comment": "  "}).status_code == 422
    assert (
        client.post(check + "/decisions", json={**opinion, "actor_id": "fake"}).status_code == 422
    )
    detail = client.get(check).json()
    assert len(detail["decisions"]) == 3 and detail["outcome"] == "deviation"
    f = next((ROOT / "samples" / "synthetic").glob("D-*.docx"))
    vid = client.post(
        project + "/documents/" + tech + "/versions", files={"file": (f.name, f.read_bytes())}
    ).json()["version_id"]
    data = {
        "tender_version_id": body["tender_version_id"],
        "bid_version_ids": [body["bid_version_ids"][0], vid],
    }
    endpoint = first + "/rechecks"
    assert submit(client, endpoint, body).status_code == 422
    assert submit(client, endpoint, {**data, "tender_version_id": vid}).status_code == 409
    assert (
        submit(
            client, endpoint, {**data, "bid_version_ids": [*body["bid_version_ids"], vid]}
        ).status_code
        == 422
    )
    response = submit(client, endpoint, data, "second")
    assert response.status_code == 202
    second = route + "/" + response.json()["id"]
    assert submit(client, endpoint, data, "second").status_code == 200
    assert submit(client, endpoint, data, "first").status_code == 409
    report = client.get(second + "/report").json()
    assert report["status"] == "completed", report["error_code"]
    assert report["changes"] == dict(resolved=1, persistent=1, pending=1, new=0, unchanged=0)
    assert report["baseline_id"] == report["requirements_source_id"] == first.split("/")[-1]
    assert client.get(first + "/requirements").json() == client.get(second + "/requirements").json()
    for old, change in zip(original, ["resolved", "persistent", "pending"], strict=True):
        result = client.get(second + "/checks?change=" + change).json()
        assert result["total"] == 1
        item = result["items"][0]
        assert item["previous_check_id"] == old["id"]
        new = client.get(second + "/checks/" + item["id"]).json()
        assert new["decisions"] == []
        assert all(
            e["version_id"] in data["bid_version_ids"]
            for e in new["evidence"]
            if e["side"] == "bid"
        )
        if change == "resolved":
            assert new["outcome"] == "pass" and new["evidence"][-1]["version_id"] == vid
    assert client.get(check).json() == detail
    export = client.get(second + "/report/export")
    assert "attachment" in export.headers["Content-Disposition"]
    assert "&lt;script&gt;" in export.text and "<script>" not in export.text
    assert "已解决" in export.text and f.name in export.text
    return second, data


def test_recheck(database, fast_models, monkeypatch):
    with TestClient(app) as client:
        project, body, tech = setup_case(client)
        second, data = verify_recheck(client, project, body, tech)
        route = project + "/reviews/"

        def unavailable(*args):
            raise TimeoutError

        with monkeypatch.context() as patch:
            patch.setattr(review_rules, "semantic_judge", unavailable)
            third = submit(client, second + "/rechecks", data).json()
        path = route + third["id"]
        assert "部分完成" in client.get(path + "/report/export").text
        retry = submit(client, path + "/retry", None).json()
        assert retry["baseline_id"] == second.split("/")[-1]
        assert retry["mode"] == "recheck" and retry["retry_of_id"] == third["id"]
        assert client.get(route + retry["id"]).json()["changes"]["unchanged"] == 1
        for bids, change in [
            (body["bid_version_ids"], "new"),
            (body["bid_version_ids"][:1], "pending"),
        ]:
            task = submit(client, second + "/rechecks", {**data, "bid_version_ids": bids}).json()
            assert task["requirements_source_id"] == third["requirements_source_id"]
            result = client.get(route + task["id"] + "/checks").json()["items"][0]
            assert result["change"] == change
            if change == "pending":
                assert result["outcome"] == "no_evidence"

        removed = submit(
            client, second + "/rechecks", {**data, "bid_version_ids": data["bid_version_ids"][1:]}
        ).json()
        delivery = client.get(route + removed["id"] + "/checks").json()["items"][1]
        assert (delivery["outcome"], delivery["change"]) == ("needs_review", "pending")
        other = "/api/projects/" + client.post("/api/projects", json={"name": "other"}).json()["id"]
        foreign = second.replace(project, other)
        assert submit(client, foreign + "/rechecks", data).status_code == 404
        assert client.get(foreign + "/report/export").status_code == 404
        cid = client.get(second + "/checks").json()["items"][0]["id"]
        assert (
            client.post(
                foreign + "/checks/" + cid + "/decisions",
                json={"action": "confirm", "comment": "测试", "expected_revision": 0},
            ).status_code
            == 404
        )
        database.execute(
            text("""
           UPDATE app.document_versions SET parse_status='partial',gaps='[{"reason":"missing"}]'
           WHERE id=:vid
        """),
            {"vid": data["bid_version_ids"][1]},
        )
        partial = submit(client, second + "/rechecks", {**data, "accept_partial": True}).json()
        item = client.get(route + partial["id"] + "/checks").json()["items"][0]
        assert (item["outcome"], item["change"]) == ("incomplete", "pending")


def test_selection_and_history(database, fast_models):
    with TestClient(app) as client:
        project, body, tech = setup_case(client)
        route = project + "/reviews"
        path = verify(client, route, body)
        assert submit(client, route, body, "first").status_code == 200
        assert (
            submit(client, route, {**body, "categories": ["mandatory"]}, "first").status_code == 409
        )
        assert client.get(route).json()["total"] == 1
        other = "/api/projects/" + client.post("/api/projects", json={"name": "other"}).json()["id"]
        assert submit(client, other + "/reviews", body).status_code == 404
        assert client.get(path.replace(project, other)).status_code == 404
        assert submit(client, route, {**body, "categories": ["unknown"]}).status_code == 422
        assert (
            submit(
                client, route, {**body, "bid_version_ids": body["bid_version_ids"] * 2}
            ).status_code
            == 422
        )
        assert submit(client, path + "/retry", None).status_code == 409
        from app.db import ROOT

        f = next((ROOT / "samples" / "synthetic").glob("D-*.docx"))
        d = client.post(
            project + "/documents/" + tech + "/versions", files={"file": (f.name, f.read_bytes())}
        )
        vid = d.json()["version_id"]
        assert (
            submit(
                client, route, {**body, "bid_version_ids": [*body["bid_version_ids"], vid]}
            ).status_code
            == 422
        )
        assert vid not in client.get(path + "/report").json()["bid_version_ids"]
        new = submit(
            client, route, {**body, "bid_version_ids": [body["bid_version_ids"][0], vid]}
        ).json()
        report = client.get(route + "/" + new["id"] + "/report").json()
        assert report["outcomes"]["pass"] == 1
        assert client.get(project).json()["latest_review"]["id"] == new["id"]


@pytest.mark.skipif(os.getenv("BIDPILOT_MODEL_TEST") != "1", reason="local BGE and Ollama only")
def test_local_pipeline(database):
    with TestClient(app) as client:
        project, body, tech = setup_case(client)
        verify_recheck(client, project, body, tech)
        assert (
            database.scalar(
                text(
                    "SELECT count(*) FROM app.blocks WHERE project_id=:p AND embedding IS NOT NULL"
                ),
                {"p": project.split("/")[-1]},
            )
            > 0
        )


def test_failure_retry_and_unavailable_input(database, fast_models, monkeypatch):
    def unavailable(*args):
        raise TimeoutError

    with TestClient(app) as client:
        project, body, _ = setup_case(client)
        route = project + "/reviews"
        with monkeypatch.context() as patch:
            patch.setattr(review_rules, "semantic_judge", unavailable)
            initial = submit(client, route, body).json()
        path = route + "/" + initial["id"]
        partial = client.get(path + "/report").json()
        assert partial["status"] == "partial"
        assert partial["outcomes"]["incomplete"] == 1
        assert partial["outcomes"]["no_evidence"] == 0
        retried = submit(client, path + "/retry", None).json()
        assert retried["retry_of_id"] == initial["id"]
        assert retried["inputs"] == partial["inputs"]
        assert client.get(route + "/" + retried["id"]).json()["status"] == "completed"
        database.execute(
            text("""
            UPDATE app.document_versions SET parse_status='partial',
            gaps='[{"reason":"missing"}]' WHERE id=:id
        """),
            {"id": body["bid_version_ids"][0]},
        )
        assert submit(client, route, body).status_code == 409
        task = submit(client, route, {**body, "accept_partial": True}).json()
        result = client.get(route + "/" + task["id"]).json()
        assert result["status"] == "partial" and result["gaps"]
        assert result["outcomes"]["no_evidence"] == 0


def test_interrupted_and_empty(database, fast_models, monkeypatch):
    from app import workflow

    with TestClient(app) as client:
        project, body, _ = setup_case(client)
        route = project + "/reviews"
        with monkeypatch.context() as patch:
            patch.setattr(workflow, "run_review", lambda *_: None)
            staged = submit(client, route, body).json()
        path = route + "/" + staged["id"]
        assert client.get(path + "/report").status_code == 409
        database.execute(
            text("""
            UPDATE app.reviews SET created_at=now()-interval '1 day'
            WHERE id=:id
        """),
            {"id": staged["id"]},
        )
        assert client.get(path).json()["error_code"] == "INTERRUPTED"
        database.execute(
            text("""
            UPDATE app.blocks SET content='目录' WHERE version_id=:v
        """),
            {"v": body["tender_version_id"]},
        )
        empty = submit(client, route, body).json()
        result = client.get(route + "/" + empty["id"]).json()
        assert result["status"] == "failed" and result["error_code"] == "NO_REQUIREMENTS"


@pytest.mark.parametrize(
    ("bid", "expected"),
    [
        ("整机免费保修 36 个月", "pass"),
        ("整机免费质保两年，部件寿命五年", "needs_review"),
        ("整机免费质保不足三年", "needs_review"),
        ("整机免费质保两年", "deviation"),
    ],
)
def test_numeric_conditions(bid, expected):
    req = next(
        review_rules.extract_requirements(
            [{"id": "test", "content": "须提供至少三年整机免费质保。"}], ["mandatory"]
        )
    )
    assert review_rules.rule_judge(req, [{"content": bid}])["outcome"] == expected
