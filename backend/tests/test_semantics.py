import pytest

from app import bid_checks
from app import review_rules as rules


def requirements(text):
    return list(
        rules.extract_requirements([{"id": "t", "content": text}], ["mandatory", "deviation"])
    )


def test_parallel_clauses_preserve_offsets():
    text = "  合同签订后须在30个自然日内交付， 整机免费质保须不少于三年。"
    delivery, warranty = requirements(text)
    for req in [delivery, warranty]:
        assert text[req["quote_start"] : req["quote_end"]] == req["condition"]
    bids = [{"content": "合同签订后28个自然日内交付，整机免费保修24个月。"}]
    assert rules.rule_judge(delivery, bids)["outcome"] == "pass"
    assert rules.rule_judge(warranty, bids)["outcome"] == "deviation"


@pytest.mark.parametrize(
    "label", ["交付承诺", "一、交付期限：", "第六章 交货安排", "（二）交付时间"]
)
def test_heading_invariance(label):
    data = [
        dict(document_id="b", kind="commercial", content="合同签订后35个自然日内交付"),
        dict(document_id="i", kind="technical", content=label + "\n合同签订后35个自然日内交付"),
    ]
    check = list(bid_checks.consistency(data))[-1][2]
    assert check["outcome"] == "pass"
    assert len(check["bids"]) == 2
    req = requirements("合同签订后须在35个自然日内交付。")[0]
    assert rules.rule_judge(req, data)["outcome"] == "pass"
    data[-1]["content"] = label + "\n合同签订后28个自然日内交付"
    assert list(bid_checks.consistency(data))[-1][2]["outcome"] == "deviation"


@pytest.mark.parametrize(
    "bid",
    [
        "合同签订后30天内交付，但遇雨顺延",
        "合同签订后30天内交付，特殊情况除外",
        "合同生效后30天内交付",
        "合同签订后30天内交付。交付期限另议",
        "合同签订后30天内交付。合同签订后28天内交付",
        "若库存充足，合同签订后30天内交付",
    ],
)
def test_scope_uncertain(bid):
    req = requirements("合同签订后须在30天内交付。")[0]
    assert rules.rule_judge(req, [{"content": bid}])["outcome"] == "needs_review"


def test_explicit_breach_outside_top_k():
    req = requirements("合同签订后须在30天内交付。")[0]
    blocks = [{"content": f"合同签订后{n}天内交付"} for n in range(20, 26)] + [
        {"content": "合同签订后39天内交付"}
    ]
    answer = rules.rule_judge(req, blocks)
    assert answer["outcome"] == "deviation"
    assert len(answer["bids"]) == 7


def test_late_quote_and_negation():
    req = {"condition": "投标人须提供驻场支持", "subject": "驻场支持"}
    candidate = {"content": "不提供驻场支持。"}
    v = rules.Verdict(candidate=0, quote="提供驻场支持", reason="已响应", outcome="pass")
    answer = rules.verify_verdict(req, [candidate], [candidate["content"]], v)
    assert answer["outcome"] == "needs_review"
    assert answer["bids"][-1][1] == "不提供驻场支持"
    req = {"condition": "须附授权书", "subject": "授权书"}
    long = {"content": "目录。" * 300 + "已附制造商授权书。"}
    window = rules.candidate_window(req, long)
    assert len(window) == 640 and "已附制造商授权书" in window
    for q in ("授权书", "伪造授权书", "已附制造商授权书"):
        v.quote = q
        answer = rules.verify_verdict(req, [long], [window], v)
        assert answer["outcome"] == "needs_review"
        assert bool(answer["bids"]) == (q == "已附制造商授权书")


def test_exception_after_semicolon():
    req = requirements("须在合同签订后30天内交付。")[0]
    bid = "合同签订后28天内交付；但原料短缺时可顺延10天。"
    answer = rules.rule_judge(req, [{"content": bid}])
    assert answer["outcome"] == "needs_review"
    assert "顺延" in answer["bids"][0][1]


def test_conditional_requirement():
    req = requirements("若采购人发出通知，须在合同签订后30天内交付。")[0]
    assert rules.rule_judge(req, [{"content": "合同签订后28天内交付"}])["outcome"] == "needs_review"


def test_multiple_obligations():
    reqs = requirements("投标人须在合同签订后30天内交付，且整机免费质保不少于三年。")
    assert [(r["subject"], r["mandatory"]) for r in reqs] == [("交付", True), ("质保", True)]


@pytest.mark.parametrize("letter", ["H", "I"])
def test_s04_docx(letter):
    from app import db, parsing

    root = db.ROOT / "samples" / "synthetic"
    rows = []
    for key, kind in [("B", "commercial"), (letter, "technical")]:
        path = next(root.rglob(key + "-*.docx"))
        rows.extend(
            dict(document_id=key, kind=kind, content=q) for q, _ in parsing.word_blocks(path, [])
        )
    answer = next(
        item for _, label, item in bid_checks.consistency(rows) if label == "交付期限一致性"
    )
    assert answer["outcome"] == "pass"
    assert len(answer["bids"]) == 2
    assert {block["document_id"] for block, _ in answer["bids"]} == {"B", letter}
    assert all("35" in q for _, q in answer["bids"])


def test_qualitative_warranty_and_conflicting_scope():
    req = requirements("须提供上门保修服务。")[0]
    blocks = [{"content": "提供上门保修服务。"}]
    assert rules.rule_judge(req, blocks) is None
    verdict = rules.Verdict(candidate=0, quote="提供上门保修服务", reason="已响应", outcome="pass")
    windows = [blocks[0]["content"]]
    assert rules.verify_verdict(req, blocks, windows, verdict)["outcome"] == "pass"
    blocks.append({"content": "偏远地区不提供上门保修服务。"})
    windows.append(blocks[1]["content"])
    answer = rules.verify_verdict(req, blocks, windows, verdict)
    assert answer["outcome"] == "needs_review"
    assert len(answer["bids"]) == 2


def test_minimum_term():
    req = requirements("整机质保不得少于三年。")[0]
    assert rules.rule_judge(req, [{"content": "整机质保两年"}])["outcome"] == "deviation"
