"""M01 acceptance. DB tests run in a rolled-back outer transaction."""

import pytest
from docx import Document
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import db
from app.main import app
from app.parsing import extract

SAMPLES = db.ROOT / "samples" / "synthetic"


def sample(letter):
    return next(SAMPLES.glob(f"{letter}-*.docx")).read_bytes()


def test_word_locations(tmp_path):
    path = tmp_path / "test.docx"
    doc = Document()
    doc.add_heading("第一章", level=1)
    doc.add_table(rows=1, cols=1).cell(0, 0).text = "案例"
    doc.add_paragraph("尾段")
    doc.save(path)
    blocks, gaps = extract(path)
    assert not gaps
    assert [b["content"] for b in blocks] == ["第一章", "案例", "尾段"]
    assert blocks[1]["locator"] == {
        "section_path": ["第一章"],
        "table": 1,
        "row": 1,
        "column": 1,
        "cell_paragraph": 1,
    }
    assert blocks[2]["locator"]["paragraph"] == 2


def test_pdf_text_and_blank(tmp_path):
    stream = b"BT /F1 12 Tf 20 150 Td (BidPilot) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 /MediaBox [0 0 200 200] >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 5 0 R /Resources << /Font << /F1 6 0 R >> >> >>",
        b"<< /Type /Page /Parent 2 0 R /Resources << >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = b"%PDF-1.4\n"
    offsets = b"0000000000 65535 f \n"
    for i, obj in enumerate(objects, 1):
        offsets += b"%010d 00000 n \n" % len(data)
        data += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    pos = len(data)
    data += (
        b"xref\n0 7\n"
        + offsets
        + b"trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % pos
    )
    path = tmp_path / "mixed.pdf"
    path.write_bytes(data)
    blocks, gaps = extract(path)
    assert blocks[0]["content"] == "BidPilot"
    assert blocks[0]["locator"]["page"] == 1
    assert len(blocks[0]["locator"]["bbox"]) == 4
    assert gaps[0]["page"] == 2


def new_project(client):
    response = client.post("/api/projects", json={"name": "  青屿园区  "})
    assert response.status_code == 201
    assert response.json()["name"] == "青屿园区"
    return "/api/projects/" + response.json()["id"]


def test_s01(database):
    with TestClient(app) as client:
        prefix = new_project(client)
        other = new_project(client)
        assert client.get(prefix).status_code == 200
        assert client.get("/api/projects?page_size=1").json()["total"] == 2
        docs = prefix + "/documents"
        versions = []
        for letter, kind in zip("ABC", ["tender", "commercial", "technical"], strict=True):
            r = client.post(
                docs,
                data={"kind": kind, "label": kind},
                files={"file": (letter + ".docx", sample(letter))},
            )
            assert r.status_code == 202, r.text
            versions.append(r.json())
        tech = versions[2]["document_id"]
        path = f"{docs}/{tech}/versions"
        new = client.post(path, files={"file": ("修订.docx", sample("D"))})
        assert new.status_code == 202 and new.json()["version_no"] == 2
        duplicate = client.post(path, files={"file": ("d.docx", sample("D"))})
        assert duplicate.status_code == 200
        assert duplicate.json()["version_id"] == new.json()["version_id"]
        assert len(list(db.STORAGE.iterdir())) == 4
        versions.append(new.json())
        report = client.get(docs).json()
        assert report["total"] == 3
        assert all(v["parse_status"] == "ready" for d in report["items"] for v in d["versions"])
        assert [
            v["version_no"] for d in report["items"] if d["id"] == tech for v in d["versions"]
        ] == [2, 1]
        for item, word in zip(versions, ["不少于三年", "HP-03", "两年", "36 个月"], strict=True):
            route = "/versions/" + item["version_id"]
            blocks = client.get(prefix + route + "/blocks").json()["items"]
            match = next(b for b in blocks if word in b["content"])
            if word == "HP-03":
                assert match["locator"]["column"] == 2
            assert client.get(prefix + route + "/blocks?block_id=" + match["id"]).json()[
                "items"
            ] == [match]
            for suffix in ["/blocks", "/file"]:
                assert client.get(other + route + suffix).status_code == 404
        assert client.get(prefix + route + "/file").content == sample("D")
        assert (
            client.post(
                other + f"/documents/{tech}/versions", files={"file": ("d.docx", sample("D"))}
            ).status_code
            == 404
        )
        with pytest.raises(IntegrityError), database.begin_nested():
            database.execute(
                text("""
               INSERT INTO app.blocks(project_id,version_id,ordinal,content,locator)
               VALUES (:p,:v,9000,'test','{}')
            """),
                {"p": other.split("/")[-1], "v": new.json()["version_id"]},
            )


def test_invalid_inputs(database):
    with TestClient(app) as client:
        assert client.post("/api/projects", json={"name": " "}).status_code == 422
        docs = new_project(client) + "/documents"
        fields = {"kind": "tender", "label": "标书"}
        for filename in ["file.docx", "file.pdf", "file.zip"]:
            response = client.post(docs, data=fields, files={"file": (filename, b"bad")})
            assert response.status_code == 415
        assert client.get(docs).json()["total"] == 0
        bad = client.post(docs, data=fields, files={"file": ("bad.pdf", b"%PDF-1.4\ninvalid")})
        assert bad.status_code == 202
        version = client.get(docs).json()["items"][0]["versions"][0]
        assert version["parse_status"] == "failed" and version["gaps"]
        assert (
            client.post(docs, data=fields, files={"file": ("a.docx", sample("A"))}).status_code
            == 409
        )
        assert len(list(db.STORAGE.iterdir())) == 1


def test_upload_limits_and_recovery(database, monkeypatch):
    from app import documents

    with TestClient(app) as client:
        route = new_project(client) + "/documents"
        fields = {"kind": "technical", "label": "技术册"}
        files = {"file": ("v1.docx", sample("C"))}
        with monkeypatch.context() as limit:
            limit.setattr(documents, "MAX_SIZE", 100)
            assert client.post(route, data=fields, files=files).status_code == 413
        with monkeypatch.context() as interrupted:
            interrupted.setattr(documents, "publish", lambda *_: None)
            old = client.post(route, data=fields, files=files).json()
        assert client.get(route).json()["items"][0]["versions"][0]["parse_status"] == "parsing"
        result = client.post(route + "/" + old["document_id"] + "/versions", files=files)
        assert result.status_code == 200 and result.json()["version_id"] == old["version_id"]
        versions = client.get(route).json()["items"][0]["versions"]
        assert len(versions) == 1 and versions[0]["parse_status"] == "ready"
