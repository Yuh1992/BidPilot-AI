from score_m06c import align, metrics


def test_missing_extra_and_abstention():
    labels = [
        dict(category="mandatory", subject=k, expected=v, refs=["A1"])
        for k, v in [("a", "deviation"), ("b", "pass"), ("c", "deviation"), ("d", "no_evidence")]
    ]
    items = [
        dict(category="mandatory", subject=k, outcome=v, evidence=[dict(ref="A1", valid=k != "b")])
        for k, v in [("a", "needs_review"), ("b", "pass"), ("e", "deviation"), ("d", "no_evidence")]
    ]
    rows = list(align("test", labels, dict(status="completed", items=items)))
    m = metrics(rows)
    assert [m[k] for k in ("n", "correct", "extra", "fp", "fn", "refs_correct")] == [
        4,
        2,
        1,
        1,
        2,
        2,
    ]
    assert m["recall"] == 0 and m["precision"] == 0 and m["accuracy"] == 0.5


def test_failure_never_counts_as_correct():
    labels = [dict(category="mandatory", subject="a", expected="pass", refs=[])]
    rows = list(align("test", labels, dict(status="failed", items=[])))
    assert rows[0]["actual"] == "incomplete"
    m = metrics(rows)
    assert m["correct"] == 0 and m["precision"] is None and m["recall"] is None
