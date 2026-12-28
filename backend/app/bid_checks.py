"""Checks grounded in the chosen bid versions, independent of tender clauses."""

import re
import unicodedata
from collections import defaultdict
from hashlib import sha256
from itertools import combinations

from app.review_rules import anchors, duration, result, statements, uncertain

CATEGORIES = {"consistency", "text_quality"}
ID = re.compile(
    r"(?:项目|采购|招标)编号\s*[：:]?\s*([A-Za-z0-9Ａ-Ｚａ-ｚ０-９][A-Za-z0-9Ａ-Ｚａ-ｚ０-９_／/－-]*)"
)
NAME = re.compile(
    r"(?:项目名称\s*[:：]\s*([^\n，,。；;]{2,90})|^([^，,。；;\n]{2,80}项目)[\s，,]+项目编号)"
)
TERMS = {
    "交付期限": r"交付|交货",
    "质保期限": r"整机(?:免费)?(?:质保|保修)",
    "投标有效期": r"投标有效期",
}
TEMPLATE = re.compile(
    r"请(?:在此)?填写|待填写|待替换|此处插入|删除本行|[XＸx]{3,}|×{2,}|\{\{[^{}]+\}\}|\$\{[^{}]+\}"
)
# Restrict duplicate detection to business terms; ordinary reduplication is common in Chinese.
REPEAT = re.compile(
    r"(?=(验收|交付|质保|保修|投标|招标|合同|项目|服务|提供|提交|负责|采购|完成|按照|承诺|要求|人员|设备|时间|管理|保证|进行|签订|供应|安装|响应)(\1|[\u4e00-\u9fff]))"
)
TYPO = {
    "自已": "自己",
    "按装": "安装",
    "验受": "验收",
    "投标文见": "投标文件",
    "质保其间": "质保期间",
}


def normalize(value):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).upper()


def sentences(blocks):
    for b in blocks:
        for piece in re.split(r"[。；;！!？?\n]", b["content"]):
            if piece.strip():
                yield b, piece.strip()


def facts(blocks):
    fields = defaultdict(lambda: defaultdict(list))
    for b, quote in statements(blocks):
        doc = str(b["document_id"])
        for match in ID.finditer(quote):
            fields["项目编号"][doc].append((b, quote, normalize(match[1]), "编号"))
        for label, pattern in TERMS.items():
            if not re.search(pattern, quote):
                continue
            value = duration(quote)
            if not value:
                fields[label][doc].append((b, quote, None, None))
                continue
            n, unit = value
            context = (unit, anchors(quote), "免费" in quote)
            ambiguous = (
                uncertain(quote)
                or len(anchors(quote)) > 1
                or re.search("至少|不少于|不低于|不高于|不超过|至多|[≥≤]", quote)
            )
            fields[label][doc].append((b, quote, f"{n} {unit}", None if ambiguous else context))
    return fields


def compare(label, left, right):
    rows = left + right
    evidence = [(b, q) for b, q, _, _ in rows]
    if not left or not right:
        return result("no_evidence", f"缺少可对照的{label}，请核对两册原文。", evidence)
    context = {r[3] for r in rows}
    values = [{r[2] for r in group} for group in (left, right)]
    if None in context or len(context) != 1 or any(len(v) != 1 for v in values):
        return result("needs_review", f"{label}存在多种表述，或单位、起算条件无法对齐。", evidence)
    a, b = [next(iter(v)) for v in values]
    if a == b:
        return result("pass", f"两册{label}一致，均为 {a}。", evidence)
    return result("deviation", f"两册{label}不一致，分别为 {a} 和 {b}。", evidence)


def consistency(blocks):
    docs = sorted(
        {str(b["document_id"]) for b in blocks if b["kind"] in ("commercial", "technical")}
    )
    if len(docs) < 2:
        return
    fields = facts(blocks)
    for left, right in combinations(docs, 2):
        for label in ["项目编号", *TERMS]:
            a, b = fields[label][left], fields[label][right]
            if label != "项目编号" and not (a and b):
                continue
            key = f"pair:{left}:{right}:{label}"
            yield key, label + "一致性", compare(label, a, b)


def sentence_key(doc, quote):
    return f"text:{doc}:" + sha256(normalize(quote).encode()).hexdigest()


# “安桩” also occurs in foundation work. Only flag equipment installation contexts.
_INSTALL = re.compile(
    r"(?:设备|仪器|终端|机组|主机|控制柜|机柜|水泵|电机|传感器|服务器|系统|软件|摄像头)"
    r"(?:的|已|完成|进行)?(?P<word>安桩|安装装|安妆)(?=后|前|时|调试|完毕|完成|到位|及|并|工作|$)"
)
_FOUNDATION = re.compile(r"基坑|地基|桩基|打桩|桩位|基桩|桩身|桩施工|桩孔|护桩")


def correction(quote):
    for match in REPEAT.finditer(quote):
        # The second character may belong to the next word, e.g. 项目 + 目标.
        if match[2] != match[1] and re.match(
            "交通|交易|交接|交货|交验|交叉|交警|交流|交互|交工|目标|目录|目前|标准|标识|标书|收款|收据|收费|收到|付款|付费|付清|同意|同时|同行|同类|"
            "保证|保障|保修|保险|人力|管理|时间|完成|要求|服务|文件|期间|定期|采购|安装|交付",
            quote[match.start(2) :],
        ):
            continue
        if match[2] in (match[1], match[1][-1]):
            return "重复字", quote[: match.start()] + match[1] + quote[match.end(2) :]
    installation = _INSTALL.search(quote)
    if installation and not _FOUNDATION.search(quote):
        start, end = installation.span("word")
        return "疑似错字", quote[:start] + "安装" + quote[end:]
    for old, new in TYPO.items():
        if old in quote:
            return "疑似错字", quote.replace(old, new)
    return None


def text_quality(blocks, tender, previous):
    names = {normalize(m[1] or m[2]): (b, q) for b, q in sentences(tender) if (m := NAME.search(q))}
    found = {}
    contexts = defaultdict(list)
    for b, q in sentences(blocks):
        doc = str(b["document_id"])
        contexts[sentence_key(doc, q)].append((b, q))
        if match := NAME.search(q):
            if len(names) == 1:
                key = f"name:{doc}"
                contexts[key].append((b, q))
                if normalize(match[1] or match[2]) not in names:
                    found[key] = (
                        "项目名称不一致",
                        "项目名称与招标文件不一致，请核实是否沿用了旧项目名称。",
                    )
        field = re.fullmatch(r"([^:：]{2,24})[:：]\s*(.+)", q)
        template = TEMPLATE.search(q)
        if field or template:
            anchor = normalize("field:" + field[1] if field else "sentence:" + TEMPLATE.sub("", q))
            key = f"template:{doc}:" + sha256(anchor.encode()).hexdigest()
            if template or (
                field and normalize(field[2]) not in {"无", "待定", "待补", "未填", "-", "/"}
            ):
                contexts[key].append((b, q))
            if template:
                found[key] = ("模板残留", "发现未替换的占位符或编辑提示，请核实并填写。")
        if fix := correction(q):
            label, corrected = fix
            key = sentence_key(doc, corrected)
            contexts[key].append((b, q))
            found[key] = (label, f"发现{label}，建议核对并改为“{corrected}”。")
    for key, (subject, reason) in found.items():
        answer = result("deviation", reason, contexts[key])
        if key.startswith("name:"):
            answer["tender"] = next(iter(names.values()))
        yield key, subject, answer
    for key, old in previous.items():
        if old.category != "text_quality" or key in found or key == "scan":
            continue
        matches = contexts.get(key, [])
        if len(matches) == 1:
            answer = result("pass", "同册已定位到对应修正内容。", matches)
            if key.startswith("name:"):
                answer["tender"] = next(iter(names.values()))
        else:
            answer = result(
                "needs_review", "无法唯一定位修正内容，请核对原句是否被删除或改写。", matches
            )
        yield key, old.subject, answer


def build(s, previous, covered):
    current = {}
    if "consistency" in s["categories"]:
        for key, subject, answer in consistency(s["bids"]):
            current[key] = ("consistency", subject, answer)
        if not current and not any(x.category == "consistency" for x in previous.values()):
            current["pair"] = (
                "consistency",
                "跨册范围",
                result("no_evidence", "至少需要两份商务或技术分册。"),
            )
    if "text_quality" in s["categories"]:
        for key, subject, answer in text_quality(s["bids"], s["tender"], previous):
            current[key] = ("text_quality", subject, answer)
        if "scan" in previous or not any(x[0] == "text_quality" for x in current.values()):
            current["scan"] = (
                "text_quality",
                "文字规则扫描",
                result("needs_review", "已扫描可读文本，未命中规则的内容仍需人工校对。"),
            )
    for key, old in previous.items():
        if key not in current:
            current[key] = (
                old.category,
                old.subject,
                result("no_evidence", "缺少原对照分册或字段，请人工复核。"),
            )
    for key, (category, subject, answer) in current.items():
        old = previous.get(key)
        change = None
        if s["baseline_id"] and not old:
            docs = {str(b["document_id"]) for b, _ in answer["bids"]}
            change = (
                "new"
                if docs and docs <= covered and not s["gaps"] and answer["outcome"] == "deviation"
                else "pending"
            )
        yield dict(
            requirement_key=key,
            category=category,
            subject=subject,
            mandatory=False,
            previous_id=old.id if old else None,
            previous=old.outcome if old else None,
            initial_change=change,
            answer=answer,
        )
