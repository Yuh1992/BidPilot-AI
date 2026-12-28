from io import BytesIO

import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_reviews import setup_case, submit

from app import retrieval, review_rules, scoring
from app.main import app


@pytest.mark.parametrize(
    ("condition", "target"),
    [
        ("不同合同编号，每项得2分，最高5分。", 3),
        ("按合同编号每个计0.5分；上限为三分。", 6),
        ("按合同编号每两项得1分，最高5分。", None),
        ("每项得1分，最高5分。", None),
        ("按不同合同编号，3项得2分，5项及以上得4分。", 5),
        ("按合同编号，3项得3分，5项得2分。", None),
        ("按合同编号，3项得2分，5项得4分，最高6分。", None),
        ("合同号每个得2分，最高6分，另加1分。", None),
    ],
)
def test_arithmetic(condition, target):
    assert scoring.target_count(condition) == target


@pytest.mark.parametrize(
    ("response", "expected", "missing"),
    [
        ("白班负责人为模拟甲，电话 010-00000000", "no_evidence", 2),
        ("夜间值守人员为模拟甲", "needs_review", 1),
        ("夜间值守电话 010-00000000", "needs_review", 1),
        ("未安排夜间值守人员，电话 010-00000000", "needs_review", 2),
        ("夜间值守人员为模拟甲，电话 010-00000000", "pass", 0),
    ],
)
def test_fields(response, expected, missing):
    result = scoring.night_staff({}, [{"content": response}])
    assert result["outcome"] == expected
    assert len(result["scoring"]["missing"]) == missing


def test_table_scope():
    def cell(version, content, column=2):
        return dict(content=content, locator=dict(table=1, column=column), version_id=version)

    rows = [
        cell(1, "合同编号"),
        cell(1, "AB-01"),
        cell(1, "ＡＢ-０１"),
        cell(1, "XX-02", 1),
        cell(2, "XX-03"),
        cell(2, "合同编号"),
        cell(2, "ab-01"),
        cell(2, "AB-02"),
    ]
    req = {"threshold": 3, "category": "top_score"}
    result = scoring.contracts(req, rows)
    assert result["scoring"] == dict(observed=2, target=3, gap=1, duplicates=["AB-01"], missing=[])
    assert len(result["bids"]) == 4
    assert scoring.contracts(req, rows + [cell(2, "待补")])["outcome"] == "needs_review"
    assert scoring.contracts(req, [])["outcome"] == "no_evidence"


def revised(client, project, document_id, lines):
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    stream = BytesIO()
    doc.save(stream)
    response = client.post(
        project + "/documents/" + document_id + "/versions",
        files={"file": ("revised.docx", stream.getvalue())},
    )
    return response.json()["version_id"]


def test_scoring_rounds(database, monkeypatch):
    monkeypatch.setattr(retrieval, "make_index", lambda *_: lambda _: [])
    monkeypatch.setattr(
        review_rules, "semantic_judge", lambda *_: review_rules.result("no_evidence", "无")
    )
    with TestClient(app) as client:
        project, body, tech = setup_case(client)
        route = project + "/reviews"
        body["categories"] = ["visibility", "top_score"]
        first = route + "/" + submit(client, route, body).json()["id"]
        initial = client.get(first + "/checks").json()["items"]
        assert len(initial) == 2
        tier, night = initial
        assert tier["scoring"] == dict(
            observed=3, target=5, gap=2, duplicates=["HP-03"], missing=[]
        )
        assert tier["outcome"] == "deviation" and night["outcome"] == "no_evidence"
        assert night["scoring"]["missing"] == ["夜间值守人员", "联系方式"]
        detail = client.get(first + "/checks/" + tier["id"]).json()
        assert [e["locator"]["row"] for e in detail["evidence"][1:]] == [2, 3, 4, 5]
        assert "HP-03" in client.get(first + "/report/export").text
        for category, n in [("visibility", 2), ("top_score", 1)]:
            job = submit(client, route, {**body, "categories": [category]}).json()
            only = client.get(route + "/" + job["id"] + "/checks?category=" + category).json()
            assert only["total"] == n
        commercial = database.scalar(
            text("SELECT document_id FROM app.document_versions WHERE id=:v"),
            {"v": body["bid_version_ids"][0]},
        )
        new_b = revised(client, project, str(commercial), [f"合同编号：Z-{i}" for i in range(6)])
        new_d = revised(client, project, tech, ["夜间值守人员为模拟甲，电话 010-00000000。"])
        data = dict(tender_version_id=body["tender_version_id"], bid_version_ids=[new_b, new_d])
        second = route + "/" + submit(client, first + "/rechecks", data).json()["id"]
        assert client.get(second + "/report").json()["changes"]["resolved"] == 2
        result = client.get(second + "/checks").json()["items"]
        assert result[0]["scoring"]["gap"] == 0 and result[0]["scoring"]["observed"] == 6
        assert client.get(first + "/checks").json()["items"] == initial
        database.execute(
            text("""
        UPDATE app.document_versions SET parse_status='partial',gaps='[{"reason":"missing"}]'
        WHERE id=:v"""),
            {"v": new_b},
        )
        third = submit(client, first + "/rechecks", {**data, "accept_partial": True}).json()
        items = client.get(route + "/" + third["id"] + "/checks").json()["items"]
        assert all(i["outcome"] == "incomplete" and i["scoring"] is None for i in items)
