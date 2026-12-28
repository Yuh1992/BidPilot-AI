import pytest

from app import bid_checks, review_rules


@pytest.mark.parametrize(
    "text,months",
    [
        ("壹年", 12),
        ("貳年", 24),
        ("叁年", 36),
        ("參拾陸个月", 36),
        ("拾贰个月", 12),
        ("贰拾肆个月", 24),
        ("玖拾玖个月", 99),
        ("两年", 24),
    ],
)
def test_capital_duration(text, months):
    assert review_rules.duration("质保" + text) == (months, "月")


@pytest.mark.parametrize("text", ["壹佰贰拾个月", "壹拾拾年", "壹2年", "贰年或叁年", "壹万零叁年"])
def test_do_not_read_suffix(text):
    assert review_rules.duration(text) is None


@pytest.mark.parametrize(
    "quote",
    [
        "提交交接表",
        "提交交通图",
        "提交交易凭证",
        "提交交货单",
        "地基安桩后复测",
        "现场安桩施工",
        "设备安桩后检查桩位",
        "设备安装完成",
    ],
)
def test_word_boundaries(quote):
    assert bid_checks.correction(quote) is None


@pytest.mark.parametrize(
    "quote,fixed",
    [
        ("设备安桩后启动", "设备安装后启动"),
        ("仪器安妆完成", "仪器安装完成"),
        ("提交交交接表", "提交交接表"),
        ("提交提交文件", "提交文件"),
    ],
)
def test_corrections(quote, fixed):
    assert bid_checks.correction(quote)[1] == fixed


def check(*quotes):
    req = next(
        review_rules.extract_requirements(
            [{"content": "供应商必须提供现场维修服务。", "id": "a"}], ["mandatory"]
        )
    )
    return review_rules.rule_judge(req, [{"content": q} for q in quotes])


@pytest.mark.parametrize(
    "quote",
    ["我司不提供现场维修服务", "本企业不能提供现场维修服务", "我方明确拒绝提供现场维修服务"],
)
def test_refusal_outside_retrieval(quote):
    answer = check(*(["普通条款"] * 10), quote)
    assert answer["outcome"] == "deviation"
    assert [q for _, q in answer["bids"]] == [quote]


@pytest.mark.parametrize(
    "quote",
    [
        "本公司不提供远程维修服务",
        "不得不提供现场维修服务",
        "本单位并非不提供现场维修服务",
        "若过保则不提供现场维修服务",
        "分包商不提供现场维修服务",
        "本公司不提供现场维修服务，但可另行协商",
        "不提供现场维修服务的投标无效",
    ],
)
def test_no_automatic_refusal(quote):
    assert check(quote) is None


def test_contradictory_service():
    answer = check("我司不提供现场维修服务", "本单位承诺提供现场维修服务")
    assert answer["outcome"] == "needs_review" and len(answer["bids"]) == 2
