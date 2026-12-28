"""Self-contained, script-free report for the current and immediately preceding round."""

import csv
from datetime import datetime
from html import escape
from io import StringIO

from sqlalchemy import text

OUTCOMES = {
    "pass": "符合要求",
    "deviation": "发现偏差",
    "needs_review": "待人工确认",
    "no_evidence": "未找到证据",
    "incomplete": "未完成",
}
CHANGES = {
    "resolved": "已解决",
    "persistent": "仍存在",
    "pending": "待确认",
    "new": "新增",
    "unchanged": "无变化",
}
ACTIONS = {"confirm": "确认结论", "false_positive": "标为误报", "request_evidence": "要求补证"}
CATEGORIES = {
    "mandatory": "强制条款",
    "deviation": "负偏离",
    "visibility": "评分点可见性",
    "top_score": "最高分档",
    "consistency": "跨册一致性",
    "text_quality": "文字质量",
}


RISKS = {"high": "高风险", "medium": "中风险", "low": "低风险"}
COLORS = {
    "deviation": "#cf4d42",
    "needs_review": "#8559c5",
    "no_evidence": "#ce8515",
    "incomplete": "#718096",
    "pass": "#087e68",
}
CSS = """
@page{size:A4;margin:16mm}
*{box-sizing:border-box}
body{max-width:980px;margin:32px auto;padding:0 24px;color:#18324c;
font:14px/1.65 "Microsoft YaHei",sans-serif;overflow-wrap:anywhere}
header{border-top:5px solid #2358da;padding:18px 0;border-bottom:1px solid #cedbec}
header b,a{color:#2157bc}h1{font-size:26px;margin:8px 0}h2,h3{break-after:avoid}
h2{font-size:18px;border-bottom:1px solid #d3dfed;padding-bottom:6px;margin-top:24px}
h3{font-size:15px;color:#245492;margin:12px 0 4px}
p,blockquote{white-space:pre-wrap;margin:6px 0}
small{display:block;color:#526682;font-size:12px}strong{color:#a33225}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:8px 5px;border-bottom:1px solid #dbe5ef;text-align:left}
th{color:#345077;background:#eef4fb}tr,blockquote,.score{break-inside:avoid}
.num td:not(:first-child),.num th:not(:first-child){text-align:center}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}
.grid div{border:1px solid #dbe5ef;padding:10px 14px;border-radius:8px}
.grid b{font-size:24px;display:block}blockquote{border-left:3px solid #638cce;
padding:10px 14px;background:#f4f7fb;margin-bottom:12px}
section{border-left:1px solid #c7d5eb;padding-left:14px}
article:target{outline:2px solid #b3caff;outline-offset:5px}
@media(max-width:630px){body{padding:0 10px}.num{font-size:11px}.grid div,td,th{padding:4px}}
@media print{body{margin:0;padding:0;font-size:10pt}a{text-decoration:none;color:inherit}
nav{display:none}.grid,th{print-color-adjust:exact}article:first-of-type{break-before:page}}
"""


def location(e):
    loc = e.locator
    if loc.get("page"):
        pos = f"第 {loc['page']} 页"
    elif loc.get("table"):
        pos = (
            f"表 {loc['table']} · 行 {loc['row']} 列 {loc['column']}"
            f" · 段 {loc.get('cell_paragraph', 1)}"
        )
    else:
        pos = f"段落 {loc.get('paragraph', '—')}"
    side = "招标" if e.side == "tender" else "投标"
    return (
        f"{side} · {e.original_name} · V{e.version_no} · {pos}"
        f" · 第 {e.start_offset + 1}–{e.end_offset} 字"
    )


def safe_cell(value):
    s = "" if value is None else str(value)
    if s.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠")) or s.startswith(
        ("\t", "\r", "\n")
    ):
        return "'" + s
    return s


def checklist(name, task, rows, items, evidence, opinions):
    stream = StringIO(newline="")
    writer = csv.writer(stream, quoting=csv.QUOTE_ALL)
    writer.writerow(
        [
            "项目",
            "任务编号",
            "任务状态",
            "解析缺口数",
            "类别",
            "检查项",
            "风险等级",
            "上轮结论",
            "本轮结论",
            "变化",
            "判断依据",
            "整改建议",
            "数量差距",
            "本轮证据位置",
            "最新人工处理",
            "意见",
            "检查项编号",
        ]
    )
    for k in rows:
        old = items.get(k.previous_check_id)
        notes = opinions.get(k.id, [])
        values = [
            name,
            task.id,
            "部分完成" if task.status == "partial" else "已完成",
            len(task.gaps),
            CATEGORIES[k.category],
            k.subject,
            RISKS.get(k.severity, "未分级"),
            OUTCOMES[old.outcome] if old else "",
            OUTCOMES[k.outcome],
            CHANGES.get(k.change),
            k.reason,
            k.suggestion,
            (k.scoring or {}).get("gap"),
            "\n".join(location(e) for e in evidence.get(k.id, [])),
            ACTIONS[notes[-1].action] if notes else "",
            notes[-1].comment if notes else "",
            k.id,
        ]
        writer.writerow(map(safe_cell, values))
    return "\ufeff" + stream.getvalue()


def summary(task, baseline):
    parts = ['<h2>风险分布</h2><div class="grid">']
    for risk, label in RISKS.items():
        count = task.risk_counts[risk]
        diff = (
            f"上轮 {baseline.risk_counts[risk]} · 变化 {count - baseline.risk_counts[risk]:+d}"
            if baseline
            else ""
        )
        parts.append(f"<div>{label}<b>{count}</b><small>{diff}</small></div>")
    parts.append(
        "</div><small>按系统分级统计，包含已分级的缺证项。人工意见单列，未分级不代表通过。</small>"
    )
    parts.append(
        '<h2>六类检查统计</h2><table class="num"><thead><tr><th>检查类别</th><th>总计</th>'
    )
    for key, label in OUTCOMES.items():
        parts.append(f'<th style="color:{COLORS[key]}">{label}</th>')
    parts.append("</tr></thead><tbody>")
    for key, label in CATEGORIES.items():
        counts = task.category_counts[key]
        n = sum(counts.values())
        parts.append(f"<tr><td>{label}</td>")
        if n:
            parts.append(f"<td>{n}</td>")
            parts.extend(f"<td>{counts[k]}</td>" for k in OUTCOMES)
        else:
            state = "未单列" if key in task.categories else "未选择"
            parts.append(f'<td colspan="6">{state}</td>')
        parts.append("</tr>")
    parts.append(f"<tr><th>合计</th><th>{task.total_checks or 0}</th>")
    parts.extend(f"<th>{task.outcomes[k]}</th>" for k in OUTCOMES)
    parts.append("</tr></tbody></table><small>未单列的要求可能合并检查，或未能抽取。</small>")
    if baseline:
        parts.append(
            "<h2>整改前后对比</h2><table><tr><th>结论</th><th>上轮</th><th>本轮</th><th>净变化</th></tr>"
        )
        for key, label in OUTCOMES.items():
            a, b = baseline.outcomes[key], task.outcomes[key]
            parts.append(f"<tr><td>{label}</td><td>{a}</td><td>{b}</td><td>{b - a:+d}</td></tr>")
        parts.append(
            "</table><p>" + "　".join(f"{CHANGES[k]} {v}" for k, v in task.changes.items()) + "</p>"
        )
    return "".join(parts)


def render(c, pid, name, task, baseline, format="html"):
    args = {"pid": pid, "ids": [r.id for r in (task, baseline) if r]}
    rows = (
        c.execute(
            text("""
        SELECT k.*,coalesce(q.subject,k.retrieval_scope->>'subject') AS subject
        FROM app.checks k LEFT JOIN app.requirements q ON q.id=k.requirement_id
        LEFT JOIN app.blocks b ON b.id=q.source_block_id
        WHERE k.project_id=:pid AND k.review_id=ANY(:ids)
        ORDER BY b.ordinal,q.quote_start,k.check_key
    """),
            args,
        )
        .mappings()
        .all()
    )
    items = {k.id: k for k in rows}
    items_evidence = {}
    for e in c.execute(
        text("""
        SELECT e.check_id,e.quote,b.locator,v.original_name,v.version_no,e.side,
               e.start_offset,e.end_offset
        FROM app.evidence e JOIN app.checks k ON k.id=e.check_id
        JOIN app.blocks b ON b.id=e.block_id JOIN app.review_inputs i
          ON i.review_id=k.review_id AND i.version_id=b.version_id
        JOIN app.document_versions v ON v.id=i.version_id
        WHERE k.project_id=:pid AND k.review_id=ANY(:ids)
        ORDER BY e.side DESC,v.original_name,b.ordinal,e.start_offset
    """),
        args,
    ):
        items_evidence.setdefault(e.check_id, []).append(e)
    opinions = {}
    for d in c.execute(
        text("""
        SELECT d.* FROM app.decisions d JOIN app.checks k ON d.check_id=k.id
        WHERE k.project_id=:pid AND k.review_id=ANY(:ids) ORDER BY d.revision
    """),
        args,
    ):
        opinions.setdefault(d.check_id, []).append(d)
    rows = [k for k in rows if k.review_id == task.id]
    rows.sort(
        key=lambda k: {"high": 0, "medium": 1, "low": 2}.get(
            k.severity, 4 if k.outcome == "pass" else 3
        )
    )
    if format == "csv":
        return checklist(name, task, rows, items, items_evidence, opinions)
    parts = [
        """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy"
          content="default-src 'none'; style-src 'unsafe-inline'">
    <title>BidPilot · 投标质检报告</title><style>""",
        CSS,
        '</style></head><body><header id="top"><b>BidPilot　/　投标文件质检</b>',
    ]

    def line(tag, value):
        parts.append(f"<{tag}>{escape(str(value))}</{tag}>")

    line("h1", f"{name} · {'整改复核' if baseline else '首审'}报告")
    line(
        "small", f"生成时间 {datetime.now().astimezone().isoformat(timespec='seconds')} · {task.id}"
    )
    line("p", "仅覆盖已抽取条款和所选规则。原件、附件与未覆盖内容请在送审前人工核实。")
    if task.status == "partial":
        line("strong", "部分完成，请核对未完成项和解析缺口。")
    parts.extend(
        [
            "</header>",
            summary(task, baseline),
            "<h2>检查索引</h2><table><thead><tr>"
            "<th>检查项</th><th>等级</th><th>结论</th><th>变化</th><th>人工处理</th></tr></thead><tbody>",
        ]
    )
    for i, k in enumerate(rows, 1):
        notes = opinions.get(k.id, [])
        parts.append(f'<tr><td><a href="#item-{i}">{i:02} · {escape(k.subject)}</a></td>')
        for value in [
            RISKS.get(k.severity, "—"),
            OUTCOMES[k.outcome],
            CHANGES.get(k.change, "—"),
            ACTIONS[notes[-1].action] if notes else "未记录",
        ]:
            line("td", value)
        parts.append("</tr>")
    parts.append("</tbody></table>")
    line("h2", "审查范围与版本")
    for r, title in [(task, "本轮"), (baseline, "上一轮")]:
        if not r:
            continue
        line("h3", f"{title} · {r.id}")
        if r.status == "partial":
            line("strong", "部分完成，请人工补核。")
        for entry in r.inputs:
            line(
                "div",
                f"{entry['label']} · V{entry['version_no']}"
                f" · {entry['original_name']} · {entry['version_id']}",
            )
        for gap in r.gaps:
            line(
                "strong",
                f"{gap.get('version_id', '')} {gap.get('reason', '解析缺口')}"
                f" {gap.get('page', '')}",
            )
        line("small", "、".join(CATEGORIES[k] for k in r.categories))
        line("small", " · ".join(f"{key}={value}" for key, value in r.config.items()))
    for i, k in enumerate(rows, 1):
        parts.append(f'<article id="item-{i}">')
        line("h2", f"{i:02}　{k.subject} · {CATEGORIES[k.category]} {CHANGES.get(k.change, '')}")
        for title, x in [("本轮", k), ("上一轮", items.get(k.previous_check_id))]:
            if x is None:
                continue
            parts.append("<section>")
            line("h3", f"{title} · {OUTCOMES[x.outcome]} {RISKS.get(x.severity, '')}")
            line("p", x.reason)
            if x.category in ("visibility", "top_score"):
                line("small", "仅核对材料可见性与数量，不代表评委得分。")
                score = x.scoring or {}
                if score.get("observed") is not None:
                    line(
                        "p",
                        "　".join(
                            f"{label} {score[key] if score.get(key) is not None else '待核实'}"
                            for key, label in [
                                ("observed", "去重编号"),
                                ("target", "满档所需"),
                                ("gap", "数量差距"),
                            ]
                        ),
                    )
                for key, label in [("duplicates", "重复编号"), ("missing", "未核实字段")]:
                    if score.get(key):
                        line("p", label + " · " + "、".join(score[key]))
            if x.suggestion:
                line("p", "处理建议　" + x.suggestion)
            evidence = items_evidence.get(x.id, [])
            if not any(e.side == "bid" for e in evidence):
                line("small", "暂无可核验的投标原文引用。")
            for e in evidence:
                line("small", location(e))
                line("blockquote", e.quote)
            for d in opinions.get(x.id, []):
                line(
                    "p",
                    f"人工意见 #{d.revision} · {ACTIONS[d.action]} · {d.actor_id}"
                    f" · {d.created_at}\n{d.comment}",
                )
            parts.append("</section>")
        parts.append('<nav><a href="#top">返回概览 ↑</a></nav></article>')
    return "".join(parts) + "</body></html>"
