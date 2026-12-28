export const pages = {
  desk: {
    title: '项目工作台',
    icon: 'grid',
    intro: '集中管理招标文件、投标分册和修订版本',
    guide: '创建项目，分别上传招标文件和投标分册。修订同一册时使用「上传新版本」。',
  },
  hub: {
    title: '质检中心',
    icon: 'scan',
    intro: '配置检查范围，跟踪每轮质检进度',
    guide: '选定一份招标文件和至少一份投标分册，勾选检查类别。任务开始后可离开页面。',
  },
  report: {
    title: '风险报告',
    icon: 'report',
    intro: '按风险筛选检查项，核对原文并记录意见',
    guide: '选择已生成报告的任务，检查风险依据。点击文件名下载对应版本，意见按次保存。',
  },
  recheck: {
    title: '整改复核',
    icon: 'compare',
    intro: '对照修订前后的原文，追踪整改结果',
    guide: '选择已有报告作为基线，替换修订分册后再次审查。更换招标文件或检查类别需要新建首审。',
  },
} as const
export type View = keyof typeof pages
export function highlight(content: string, quote: string, start: number, end: number) {
  const chars = Array.from(content)
  if (start < 0 || end > chars.length || start >= end || chars.slice(start, end).join('') !== quote)
    throw new Error('引用与原文位置不一致，请下载原件核对。')
  return { before: chars.slice(0, start).join(''), quote, after: chars.slice(end).join('') }
}

import type { Check, Review, Change, Outcome } from './reviews'
export function matchChecks(
  checks: Check[],
  f: {
    query: string
    risk: string
    group: string
    change?: Change | undefined
    filter: Outcome | 'all'
  },
) {
  const term = f.query.trim().toLowerCase()
  return checks.filter(
    (c) =>
      (!f.risk || c.severity === f.risk) &&
      (!f.group || f.group === c.category) &&
      (!f.change || f.change === c.change) &&
      (f.filter === 'all' || f.filter === c.outcome) &&
      (!term || (c.subject + ' ' + c.reason).toLowerCase().includes(term)),
  )
}
export function versionChanges(before: Review['inputs'], after: Review['inputs']) {
  const ids = new Set([...before, ...after].map((i) => i.document_id))
  return Array.from(ids, (id) => {
    const a = before.find((i) => i.document_id === id),
      b = after.find((i) => i.document_id === id)
    return {
      id,
      label: b?.label ?? a?.label,
      before: a ? 'V' + a.version_no : '—',
      after: b ? 'V' + b.version_no : '—',
      status: !a ? '新增' : !b ? '移除' : a.version_id === b.version_id ? '沿用' : '替换',
    }
  })
}
