import csv
from io import StringIO

import pytest
from fastapi.testclient import TestClient
from test_reviews import setup_case, submit

from app import reporting, retrieval, review_rules
from app.main import app


@pytest.mark.parametrize("payload", ["=1+1", "  +12", "@abc", "\t-test", "－123", "\n=7"])
def test_literal_cells(payload):
    assert reporting.safe_cell(payload) == "'" + payload


def test_review_statistics_and_export(database, monkeypatch):
    monkeypatch.setattr(retrieval, "make_index", lambda *_: lambda _: [])
    monkeypatch.setattr(
        review_rules, "semantic_judge", lambda *_: review_rules.result("no_evidence", "无")
    )
    with TestClient(app) as client:
        project, body, _ = setup_case(client)
        route = project + "/reviews"
        path = route + "/" + submit(client, route, body).json()["id"]
        task = client.get(path + "/report").json()
        assert task["risk_counts"] == dict(high=2, medium=1, low=0)
        assert sum(sum(c.values()) for c in task["category_counts"].values()) == 3
        assert task["category_counts"]["mandatory"]["no_evidence"] == 1
        item = client.get(path + "/checks").json()["items"][0]
        comment = "=123,测试\n<script>test</script>"
        response = client.post(
            path + "/checks/" + item["id"] + "/decisions",
            json=dict(action="confirm", expected_revision=0, comment=comment),
        )
        assert response.status_code == 201
        export = path + "/report/export"
        html = client.get(export).text
        for term in [
            "风险分布",
            "六类检查统计",
            "未单列",
            "未选择",
            "返回概览",
            "段落",
            "&lt;script&gt;",
            "@page",
        ]:
            assert term in html
        assert "<script>" not in html
        res = client.get(export + "?format=csv")
        assert res.headers["content-type"].startswith("text/csv")
        assert res.headers["cache-control"] == "no-store"
        assert res.content.startswith(b"\xef\xbb\xbf")
        rows = list(csv.DictReader(StringIO(res.content.decode("utf-8-sig"))))
        assert len(rows) == 3
        first = next(x for x in rows if x["检查项编号"] == item["id"])
        assert first["意见"] == "'" + comment and first["最新人工处理"] == "确认结论"
        assert "V1" in first["本轮证据位置"] and not first["上轮结论"]
        assert client.get(export + "?format=exe").status_code == 422
