import { request, row, list, type Block } from './api'

export const labels = {
  deviation: '发现偏差',
  no_evidence: '未找到证据',
  needs_review: '待人工确认',
  incomplete: '未完成',
  pass: '符合要求',
}
export type Outcome = keyof typeof labels
export const states = {
  queued: '排队中',
  running: '审查中',
  completed: '已完成',
  partial: '部分完成',
  failed: '任务失败',
}
export const stages: Record<string, string> = {
  prepare: '准备文件',
  extract: '抽取条款',
  retrieve: '构建索引',
  check: '核对响应',
  summarize: '汇总报告',
  done: '审查结束',
}
export const errors: Record<string, string> = {
  NO_REQUIREMENTS: '未提取到所选类型的要求，请检查招标文件和检查范围。',
  INDEX_FAILED: '本地索引不可用，请检查 BGE 权重与数据库连接。',
  INCOMPLETE_CHECKS: '存在未完成的检查，请核对输入及本地模型服务。',
  INTERRUPTED: '任务执行中断，请重试。',
}
export interface Selection {
  tender_version_id: string
  bid_version_ids: string[]
  categories: string[]
  accept_partial: boolean
}
export const changes = {
  resolved: '已解决',
  persistent: '仍存在',
  pending: '待确认',
  new: '新增',
  unchanged: '无变化',
}
export type Change = keyof typeof changes
export const actions = {
  confirm: '确认结论',
  false_positive: '标为误报',
  request_evidence: '要求补证',
}
export type Action = keyof typeof actions
export interface Decision {
  action: Action
  comment: string
  revision: number
  actor_id: string
  created_at: string
}
export interface Detail extends Check {
  evidence: Evidence[]
  decisions: Decision[]
}
export const riskNames = { high: '高风险', medium: '中风险', low: '低风险' }
export type Risk = keyof typeof riskNames
export interface Review extends Selection {
  risk_counts: Record<Risk, number>
  category_counts: Record<string, Record<Outcome, number>>
  mode: 'initial' | 'recheck'
  baseline_id: string | null
  changes: Record<Change, number>
  id: string
  status: keyof typeof states
  stage: string
  created_at: string
  error_code: string | null
  inputs: {
    document_id: string
    label: string
    version_id: string
    version_no: number
    kind: string
  }[]
  gaps: { reason: string; version_id: string; page?: number }[]
  total_checks: number | null
  processed_checks: number
  outcomes: Record<Outcome, number>
}
export const categoryNames: Record<string, string> = {
  mandatory: '强制条款',
  deviation: '负偏离',
  visibility: '评分点可见性',
  top_score: '最高分档',
  consistency: '跨册一致性',
  text_quality: '文字质量',
}
export interface Scoring {
  observed: number | null
  target: number | null
  gap: number | null
  duplicates: string[]
  missing: string[]
}
export function isScoring(x: unknown): x is Scoring {
  return (
    row(x) &&
    [x.observed, x.target, x.gap].every(
      (v) => v === null || (typeof v === 'number' && Number.isSafeInteger(v) && v >= 0),
    ) &&
    [x.duplicates, x.missing].every(
      (v) => Array.isArray(v) && v.every((t) => typeof t === 'string'),
    )
  )
}
export interface Check {
  scoring: Scoring | null
  previous_check_id: string | null
  change: Change | null
  review_id: string
  id: string
  outcome: Outcome
  category: string
  subject: string
  reason: string
  suggestion: string | null
  severity: Risk | null
}
export interface Evidence {
  start_offset: number
  end_offset: number
  label: string
  block_id: string
  version_id: string
  version_no: number
  side: 'bid' | 'tender'
  quote: string
  original_name: string
  locator: Block['locator']
}
export function evidenceGroups(item: Pick<Detail, 'category' | 'evidence'>) {
  if (item.category === 'consistency') {
    const ids = [...new Set(item.evidence.map((e) => e.version_id))]
    return ids.map((id) => ({
      key: id,
      title: item.evidence.find((e) => e.version_id === id)?.label || '对照分册',
      rows: item.evidence.filter((e) => e.version_id === id),
    }))
  }
  const text = item.category === 'text_quality'
  const sides =
    text && !item.evidence.some((e) => e.side === 'tender') ? ['bid'] : ['tender', 'bid']
  return sides.map((side) => ({
    key: side,
    title: side === 'tender' ? '招标要求' : text ? '分册原文' : '投标响应',
    rows: item.evidence.filter((e) => e.side === side),
  }))
}
function countsFor(value: unknown, keys: object) {
  return row(value) && Object.keys(keys).every(k => {
    const count = value[k]
    return typeof count === 'number' && Number.isSafeInteger(count) && count >= 0
  })
}
export function isReview(x: unknown): x is Review {
  if (
    !row(x) ||
    typeof x.id !== 'string' ||
    typeof x.status !== 'string' ||
    !Object.prototype.hasOwnProperty.call(states, x.status) ||
    !row(x.outcomes)
  )
    return false
  const categories = x.category_counts
  if (!countsFor(x.risk_counts, riskNames) || !row(categories) ||
    !Object.keys(categoryNames).every(k => countsFor(categories[k], labels))) return false
  const delta = x.changes
  if (!row(delta) || !Object.keys(changes).every((k) => typeof delta[k] === 'number')) return false
  const counts = x.outcomes
  return (
    ((x.mode === 'initial' && x.baseline_id === null) ||
      (x.mode === 'recheck' && typeof x.baseline_id === 'string')) &&
    typeof x.tender_version_id === 'string' &&
    typeof x.created_at === 'string' &&
    typeof x.stage === 'string' &&
    Array.isArray(x.categories) &&
    Array.isArray(x.inputs) &&
    x.inputs.every(
      (i) =>
        row(i) &&
        typeof i.document_id === 'string' &&
        typeof i.version_no === 'number' &&
        typeof i.version_id === 'string' &&
        typeof i.label === 'string',
    ) &&
    Array.isArray(x.gaps) &&
    x.gaps.every((g) => row(g) && typeof g.reason === 'string') &&
    Object.keys(labels).every((k) => typeof counts[k] === 'number') &&
    typeof x.processed_checks === 'number' &&
    (x.total_checks === null || typeof x.total_checks === 'number')
  )
}
function isCheck(x: unknown): x is Check {
  return (
    row(x) &&
    typeof x.id === 'string' &&
    (x.scoring === null || isScoring(x.scoring)) &&
    (x.previous_check_id === null || typeof x.previous_check_id === 'string') &&
    (x.change === null ||
      (typeof x.change === 'string' && Object.prototype.hasOwnProperty.call(changes, x.change))) &&
    (x.severity === null || (typeof x.severity === 'string' &&
      Object.prototype.hasOwnProperty.call(riskNames, x.severity))) &&
    typeof x.review_id === 'string' &&
    typeof x.subject === 'string' &&
    typeof x.category === 'string' &&
    typeof x.reason === 'string' &&
    typeof x.outcome === 'string' &&
    Object.prototype.hasOwnProperty.call(labels, x.outcome)
  )
}
function isEvidence(x: unknown): x is Evidence {
  return (
    row(x) &&
    typeof x.label === 'string' &&
    typeof x.version_id === 'string' &&
    typeof x.block_id === 'string' &&
    typeof x.quote === 'string' &&
    typeof x.start_offset === 'number' &&
    typeof x.end_offset === 'number' &&
    (x.side === 'bid' || x.side === 'tender') &&
    row(x.locator)
  )
}
const path = (pid: string) => '/' + pid + '/reviews'
export const history = (pid: string) => list(path(pid), isReview)
export const checks = (pid: string, id: string) => list(path(pid) + '/' + id + '/checks', isCheck)
function isDecision(x: unknown): x is Decision {
  return (
    row(x) &&
    typeof x.revision === 'number' &&
    typeof x.actor_id === 'string' &&
    typeof x.created_at === 'string' &&
    typeof x.comment === 'string' &&
    typeof x.action === 'string' &&
    Object.prototype.hasOwnProperty.call(actions, x.action)
  )
}
export async function decide(pid: string, c: Detail, action: Action, comment: string) {
  const data = await request(
    path(pid) + '/' + c.review_id + '/checks/' + c.id + '/decisions',
    JSON.stringify({
      action,
      comment,
      expected_revision: c.decisions[c.decisions.length - 1]?.revision ?? 0,
    }),
  )
  if (!isDecision(data)) throw new Error('意见格式异常')
  return data
}
export async function detail(pid: string, id: string, cid: string) {
  const data = await request(path(pid) + '/' + id + '/checks/' + cid)
  if (
    !row(data) ||
    !isCheck(data) ||
    !Array.isArray(data.decisions) ||
    !data.decisions.every(isDecision) ||
    !Array.isArray(data.evidence) ||
    !data.evidence.every(isEvidence)
  )
    throw new Error('证据格式异常')
  return { ...data, evidence: data.evidence, decisions: data.decisions } satisfies Detail
}
export async function task(pid: string, id: string) {
  const data = await request(path(pid) + '/' + id)
  if (!isReview(data)) throw new Error('进度格式异常')
  return data
}
export async function start(
  pid: string,
  body: Selection,
  key: string,
  retry?: string,
  baseline?: string,
) {
  const input = baseline
    ? {
        tender_version_id: body.tender_version_id,
        bid_version_ids: body.bid_version_ids,
        accept_partial: body.accept_partial,
      }
    : body
  const data = await request(
    path(pid) + (retry ? '/' + retry + '/retry' : baseline ? '/' + baseline + '/rechecks' : ''),
    JSON.stringify(retry ? {} : input),
    key,
  )
  if (!isReview(data)) throw new Error('提交结果格式异常')
  return data
}
