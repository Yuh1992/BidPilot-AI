import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from test_reviews import setup_case, submit

from app import bid_checks, db, retrieval, review_rules
from app.main import app


def blocks(a, b):
    return [
        dict(document_id=str(i), kind=k, content=v)
        for i, (k, v) in enumerate([("commercial", a), ("technical", b)])
    ]


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("合同签订后30个工作日交付", "合同签订后30个自然日交付", "needs_review"),
        ("合同签订后30天交付", "合同生效后35天交付", "needs_review"),
        ("验收合格后整机质保3年", "验收合格后整机保修36个月", "pass"),
        ("合同签订后30天交付", "合同签订后35天交付", "deviation"),
    ],
)
def test_terms(a, b, expected):
    items = list(bid_checks.consistency(blocks(a, b)))
    assert items[0][2]["outcome"] == "no_evidence"
    assert items[1][2]["outcome"] == expected


def test_normal_word_boundaries():
    for text in ("项目目标", "投标标准", "合同同时生效", "质保保证金", "验收收据", "人人参与"):
        assert bid_checks.correction(text) is None
    assert bid_checks.correction("请提交提交材料") == ("重复字", "请提交材料")


def test_template_requires_same_field_and_document():
    key, subject, _ = next(bid_checks.text_quality(blocks("", "项目经理：XXX"), [], {}))
    previous = {key: SimpleNamespace(category="text_quality", subject=subject)}
    for new, state in [
        ("项目经理：模拟甲", "pass"),
        ("技术负责人：模拟乙", "needs_review"),
        ("项目经理：待定", "needs_review"),
    ]:
        item = next(bid_checks.text_quality(blocks("项目经理：模拟甲", new), [], previous))
        assert item[2]["outcome"] == state


def test_text_context():
    rows = blocks("人人参与。项目名称：旧项目。", "项目验收收后交接。请填写地址。设备按装。")
    items = list(bid_checks.text_quality(rows, [{"content": "项目名称：新项目"}], {}))
    assert {x[1] for x in items} == {"重复字", "疑似错字", "模板残留", "项目名称不一致"}
    key = next(x[0] for x in items if x[1] == "重复字")
    old = {key: SimpleNamespace(category="text_quality", subject="重复字")}
    for new in ["删除了原句", "项目验收后交接。项目验收后交接。"]:
        item = list(bid_checks.text_quality(blocks("项目验收后交接。", new), [], old))
        assert item[0][2]["outcome"] == "needs_review"


def check_round(client, path):
    report = client.get(path + "/report").json()
    assert report["status"] == "completed", client.get(path).json()["error_code"]
    assert report["total_checks"] == report["processed_checks"] == 8
    assert client.get(path + "/requirements").json()["total"] == 5
    checks = client.get(path + "/checks").json()["items"]
    assert len(checks) == 8
    items = {}
    for r in checks:
        detail = client.get(path + "/checks/" + r["id"]).json()
        ev = detail["evidence"]
        assert all(e["version_id"] in report["bid_version_ids"] for e in ev if e["side"] == "bid")
        if r["category"] in ("consistency", "text_quality"):
            assert r["requirement_id"] is None and all(e["side"] == "bid" for e in ev)
            assert len({e["version_id"] for e in ev}) == (
                2 if r["category"] == "consistency" else 1
            )
        items[r["subject"]] = detail
    return report, items


def joint(client):
    project, body, tech = setup_case(client)
    body["categories"] += ["visibility", "top_score", "consistency", "text_quality"]
    route = project + "/reviews/"
    first = route + submit(client, route[:-1], body).json()["id"]
    _, before = check_round(client, first)
    f = next((db.ROOT / "samples" / "synthetic").glob("D-*.docx"))
    vid = client.post(
        project + "/documents/" + tech + "/versions", files={"file": (f.name, f.read_bytes())}
    ).json()["version_id"]
    new = dict(
        tender_version_id=body["tender_version_id"],
        bid_version_ids=[body["bid_version_ids"][0], vid],
    )
    second = route + submit(client, first + "/rechecks", new).json()["id"]
    report, after = check_round(client, second)
    expected = {
        "质保": ("deviation", "pass", "resolved"),
        "交付": ("deviation", "deviation", "persistent"),
        "授权书": ("no_evidence", "no_evidence", "pending"),
        "合同业绩": ("deviation", "deviation", "persistent"),
        "夜间值守": ("no_evidence", "no_evidence", "pending"),
        "交付期限一致性": ("deviation", "deviation", "persistent"),
        "重复字": ("deviation", "pass", "resolved"),
        "项目编号一致性": ("pass", "deviation", "new"),
    }
    assert set(before) == set(after) == set(expected)
    for name, values in expected.items():
        a, b = before[name], after[name]
        assert (a["outcome"], b["outcome"], b["change"]) == values
        assert b["previous_check_id"] == a["id"]
    assert report["changes"] == dict(resolved=2, persistent=3, pending=2, new=1, unchanged=0)
    for state, n in report["changes"].items():
        assert client.get(second + "/checks?change=" + state).json()["total"] == n
    assert after["合同业绩"]["scoring"]["gap"] == 2
    assert "验收收后" in before["重复字"]["evidence"][0]["quote"]
    assert "验收后" in after["重复字"]["evidence"][0]["quote"]
    html = client.get(second + "/report/export").text
    for term in [
        "QY-001",
        "QY-010",
        "验收收后",
        "验收后",
        "35 个自然日",
        "28 个自然日",
        "跨册一致性",
        "文字质量",
    ]:
        assert term in html
    return first, new, route


def test_rule_only_and_new_text(database, monkeypatch):
    from test_scoring import revised

    monkeypatch.setattr(retrieval, "make_index", lambda *_: pytest.fail("unexpected index"))
    with TestClient(app) as client:
        project, body, tech = setup_case(client)
        body["categories"] = ["consistency", "text_quality"]
        route = project + "/reviews/"
        first = route + submit(client, route[:-1], body).json()["id"]
        assert client.get(first + "/requirements").json()["total"] == 0
        assert client.get(first + "/report").json()["total_checks"] == 3
        vid = revised(
            client,
            project,
            tech,
            [
                "项目编号 QY-001。合同签订后 35 个自然日内完成交付。",
                "项目验收后提交服务总结。设备按装。",
            ],
        )
        data = dict(
            tender_version_id=body["tender_version_id"],
            bid_version_ids=[body["bid_version_ids"][0], vid],
        )
        second = route + submit(client, first + "/rechecks", data).json()["id"]
        checks = client.get(second + "/checks").json()["items"]
        changes = {x["subject"]: x["change"] for x in checks}
        assert changes == {
            "项目编号一致性": "unchanged",
            "交付期限一致性": "resolved",
            "重复字": "resolved",
            "疑似错字": "new",
        }


def test_joint_and_removed_book(database, monkeypatch):
    monkeypatch.setattr(retrieval, "make_index", lambda *_: lambda _: [])
    monkeypatch.setattr(
        review_rules, "semantic_judge", lambda *_: review_rules.result("no_evidence", "无")
    )
    with TestClient(app) as client:
        first, new, route = joint(client)
        new["bid_version_ids"].pop()
        third = route + submit(client, first + "/rechecks", new).json()["id"]
        for category in ("consistency", "text_quality"):
            items = client.get(third + "/checks?category=" + category).json()["items"]
            assert items and all(x["change"] == "pending" for x in items)


@pytest.mark.skipif(os.getenv("BIDPILOT_MODEL_TEST") != "1", reason="local models only")
def test_s01_six_categories(database):
    with TestClient(app) as client:
        joint(client)
