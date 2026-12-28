"""Evidence checks for visible scoring criteria. No prediction of awarded points."""

import re
import unicodedata
from collections import Counter
from math import ceil

from app import review_rules

CATEGORIES = {"visibility", "top_score"}
NUM = r"(?:\d{1,6}(?:\.\d{1,3})?|[一二三四五六七八九十两]+)"
POINTS = re.compile(
    rf"(?:得|计|加|最高|满分|上限|封顶|可获)\s*(?:得分?|为|计|可得)?\s*({NUM})\s*分(?!钟)"
)
CAP = re.compile(rf"(?:最高|满分|上限|封顶)\s*(?:得分?|为|计|可得)?\s*({NUM})\s*分")
RATE = re.compile(
    rf"每\s*(?:提供|增加|新增|有)?\s*[一1]?\s*[项个份例宗条]\s*"
    rf"[^。；，]{{0,18}}?(?:得|计|加)\s*({NUM})\s*分"
)
TIER = re.compile(
    rf"(?<![\d.])({NUM})\s*[项个份例宗条](?:及以上|以上)?"
    rf"(?:有效)?(?:同类)?(?:项目|业绩|案例|合同)?(?:及以上|以上)?\s*(?:得|计)\s*({NUM})\s*分"
)
NIGHT = re.compile(r"(?:夜间|夜班|夜晚|晚班)(?:应急|现场)?(?:值守|值班|驻场)|夜班(?:人员|负责人)")
CONTACT = re.compile(r"(?<!\d)(?:1[3-9]\d{9}|0\d{2,3}[- ]?\d{7,8})(?!\d)|[\w.+-]+@[\w.-]+\.\w+")
PERSON = re.compile(
    r"(?:人员|负责人|姓名|值班员|值守人(?!员)|值班人(?!员)|值守(?!人员|负责人)|值班(?!人员|负责人))"
    r"[为是：:\s]*([\u4e00-\u9fff·]{2,12})"
)
HEADER = re.compile(r"^(?:项目)?合同(?:编号|号)$")
CODE = r"[a-zA-Z0-9][a-zA-Z0-9._/()\-]{0,63}"
INLINE = re.compile(rf"合同(?:编号|号)[：:\s]+({CODE})(?=$|[，。、；;\s])")


def target_count(condition):
    """Only a single unambiguous per-contract rule supports arithmetic."""
    if not re.search("合同(?:编号|号)", condition) or re.search(
        r"扣分|基础分|起评|不得分|不计分|不含|以内|以下|少于|超过|每满|[0-9]\s*[-~至]\s*[0-9]",
        condition,
    ):
        return None
    rates = RATE.findall(condition)
    caps = CAP.findall(condition)
    tiers = TIER.findall(condition)
    if not rates and len(tiers) >= 2 and len(caps) <= 1:
        if len(POINTS.findall(condition)) != len(tiers) + len(caps):
            return None
        steps = [(review_rules.number(n), review_rules.number(points)) for n, points in tiers]
        if any(not n or int(n) != n or not points for n, points in steps):
            return None
        steps.sort()
        if any(
            n <= prev or score <= lower
            for (prev, lower), (n, score) in zip(steps, steps[1:], strict=False)
        ):
            return None
        if caps and review_rules.number(caps[0]) != steps[-1][1]:
            return None
        return int(steps[-1][0])
    if (
        len(rates) != 1
        or len(caps) != 1
        or len(POINTS.findall(condition)) != 2
        or re.search(r"每\s*(?:[2-9二三四五六七八九十]|[1-9]\d)|扣分|基础分|起评|不得分", condition)
    ):
        return None
    rate = review_rules.number(rates[0])
    cap = review_rules.number(caps[0])
    if not rate or not cap:
        return None
    return ceil(cap / rate)


def requirements(blocks, categories):
    if not CATEGORIES.intersection(categories):
        return
    for block in blocks:
        for part in re.finditer(r"[^\n]+", block["content"]):
            raw = part[0]
            # Keep context and its per-case tariff together, split adjacent numbered criteria.
            for match in re.finditer(
                r".+?(?:[。；;](?=\s*(?:\d+[.、]|(?:单独列明|提供夜间|夜间值守)))|$)", raw
            ):
                text = match[0].strip()
                if not POINTS.search(text):
                    continue
                tier = bool(CAP.search(text) or RATE.search(text) or len(TIER.findall(text)) >= 2)
                category = "top_score" if tier and "top_score" in categories else "visibility"
                if category not in categories:
                    continue
                start = part.start() + match.start() + len(match[0]) - len(match[0].lstrip())
                target = target_count(text) if category == "top_score" else None
                if "合同编号" in text or "合同号" in text:
                    subject = "合同业绩"
                elif NIGHT.search(text):
                    subject = "夜间值守"
                else:
                    subject = re.sub(r"^\d+[.、]\s*", "", text)[:30]
                yield dict(
                    subject=subject,
                    condition=text,
                    category=category,
                    mandatory=False,
                    threshold=target,
                    operator=">=" if target else None,
                    unit="项" if target else None,
                    consequence=None,
                    source_block_id=block["id"],
                    quote_start=start,
                    quote_end=start + len(text),
                    requirement_key=f"{block['id']}:{start}:{category}",
                )


def contract_rows(blocks):
    """A column is scoped to a version and table. Ignore unrelated numbers."""
    columns = set()
    for block in blocks:
        loc = block["locator"]
        key = (block["version_id"], loc.get("table"), loc.get("column"))
        raw = block["content"].strip()
        normalized = unicodedata.normalize("NFKC", raw)
        if loc.get("table") and HEADER.fullmatch(re.sub(r"\s+", "", normalized)):
            columns.add(key)
        elif key in columns:
            yield block, raw, normalized
        else:
            for match in INLINE.finditer(raw):
                yield block, match[0], match[1]


def contracts(req, blocks):
    counts = Counter()
    evidence = []
    uncertain = False
    for block, quote, value in contract_rows(blocks):
        evidence.append((block, quote))
        code = value.upper()
        if not re.fullmatch(CODE, code) or not re.search(r"\d", code):
            uncertain = True
            continue
        counts[code] += 1
    found = len(counts)
    duplicates = [k for k, n in counts.items() if n > 1]
    target = int(req["threshold"]) if req["threshold"] else None
    gap = max(0, target - found) if target and found and not uncertain else None
    summary = dict(observed=found, target=target, gap=gap, duplicates=duplicates, missing=[])
    reason = f"识别 {sum(counts.values())} 条合同编号，去重后 {found} 项。"
    if duplicates:
        reason += "重复编号 " + "、".join(duplicates) + "。"
    if not evidence:
        outcome = "no_evidence"
        summary["missing"] = ["合同编号清单"]
        reason = "未找到可识别的合同编号清单，无法核对业绩数量。"
    elif uncertain or (req["category"] == "top_score" and not target):
        outcome = "needs_review"
        reason += "存在不明确的编号或计分条件，需人工核对。"
    elif target:
        outcome = "deviation" if gap else "pass"
        reason += f"满档需 {target} 项，按编号数量尚差 {gap} 项。"
    else:
        outcome = "pass"
    reason += "合同有效性和同类属性须另行核实。"
    return {**review_rules.result(outcome, reason, evidence), "scoring": summary}


def night_staff(req, blocks):
    evidence = []
    missing = ["夜间值守人员", "联系方式"]
    complete = False
    for block in blocks:
        for raw in re.split(r"[。；;\n]", block["content"]):
            text = raw.strip()
            if not NIGHT.search(text):
                continue
            evidence.append((block, text))
            if re.search(
                "暂无|不安排|未提供|不提供|无夜|待定|另行|拟安排|白班|日间|未安排|不设|未设|不含|仅限",
                text,
            ):
                continue
            tail = text[NIGHT.search(text).start() :]
            name = PERSON.search(tail)
            person = bool(
                name
                and not re.search(
                    "人员|负责|联系|电话|安排|待补|未知|值班|值守|提供|姓名|暂无|未定|待通知|未填|另附|不详",
                    name[1],
                )
            )
            contact = bool(CONTACT.search(tail))
            absent = [
                label
                for label, ok in zip(["夜间值守人员", "联系方式"], [person, contact], strict=True)
                if not ok
            ]
            if len(absent) < len(missing):
                missing = absent
            if not absent:
                complete = True
    if not evidence:
        outcome, reason = "no_evidence", "未找到夜间值守人员及联系方式的对应响应。"
    elif complete and len(evidence) == 1:
        outcome, reason = "pass", "同一处夜间值守响应列出了人员和联系方式，请核对真实性。"
    else:
        outcome = "needs_review"
        reason = (
            "未能在同一处确认完整响应，请核对人员和联系方式。"
            if missing
            else "存在多处夜间值守表述，请核对一致性。"
        )
    return {**review_rules.result(outcome, reason, evidence), "scoring": {"missing": missing}}


def judge(req, blocks, search):
    if req["subject"] == "合同业绩":
        return contracts(req, blocks)
    if req["category"] == "top_score":
        answer = review_rules.semantic_judge(req, search(req["condition"]))
        return review_rules.result(
            "needs_review", "无法可靠换算满档条件，请人工核对。", answer["bids"]
        )
    if req["subject"] == "夜间值守" and re.search("联系方式|电话|手机", req["condition"]):
        return night_staff(req, blocks)
    answer = review_rules.semantic_judge(req, search(req["condition"]))
    if answer["outcome"] in ("pass", "deviation"):
        answer = review_rules.result(
            "needs_review", "已定位候选响应，请逐项核对评分条件。", answer["bids"]
        )
    return answer
