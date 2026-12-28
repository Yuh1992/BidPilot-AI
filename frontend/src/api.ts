export const kinds = {
  tender: '招标文件',
  commercial: '商务册',
  technical: '技术册',
  attachment: '附件',
}
export const statuses = {
  parsing: '解析中',
  ready: '已解析',
  partial: '部分解析',
  failed: '解析失败',
}
export type Kind = keyof typeof kinds
export interface Project {
  id: string
  name: string
}
export interface Version {
  version_id: string
  version_no: number
  original_name: string
  byte_size: number
  parse_status: keyof typeof statuses
  block_count: number
  gaps: { reason: string; page?: number }[]
}
export interface Book {
  id: string
  label: string
  kind: Kind
  versions: Version[]
}
export interface Block {
  id: string
  content: string
  ordinal: number
  locator: {
    page?: number
    paragraph?: number
    table?: number
    row?: number
    column?: number
    cell_paragraph?: number
    section_path?: string[]
  }
}
interface Page<T> {
  items: T[]
  total: number
}

type Row = Record<string, unknown>
export function row(x: unknown): x is Row {
  return typeof x === 'object' && x !== null
}
function hasId(x: unknown): x is Row & { id: string } {
  return row(x) && typeof x.id === 'string'
}
function isProject(x: unknown): x is Project {
  return hasId(x) && typeof x.name === 'string'
}
function isVersion(x: unknown): x is Version {
  return (
    row(x) &&
    typeof x.version_id === 'string' &&
    typeof x.version_no === 'number' &&
    typeof x.original_name === 'string' &&
    typeof x.byte_size === 'number' &&
    typeof x.parse_status === 'string' &&
    Object.prototype.hasOwnProperty.call(statuses, x.parse_status) &&
    typeof x.block_count === 'number' &&
    Array.isArray(x.gaps) &&
    x.gaps.every((g) => row(g) && typeof g.reason === 'string')
  )
}
function isBook(x: unknown): x is Book {
  return (
    hasId(x) &&
    typeof x.label === 'string' &&
    typeof x.kind === 'string' &&
    Object.prototype.hasOwnProperty.call(kinds, x.kind) &&
    Array.isArray(x.versions) &&
    x.versions.length > 0 &&
    x.versions.every(isVersion)
  )
}
function isBlock(x: unknown): x is Block {
  return (
    hasId(x) && typeof x.content === 'string' && typeof x.ordinal === 'number' && row(x.locator)
  )
}
export async function request(
  path: string,
  body?: FormData | string,
  key?: string,
): Promise<unknown> {
  const res = await fetch('/api/projects' + path, {
    method: body ? 'POST' : 'GET',
    body,
    headers:
      typeof body === 'string'
        ? { 'Content-Type': 'application/json', ...(key ? { 'Idempotency-Key': key } : {}) }
        : {},
    signal: AbortSignal.timeout(body ? 120000 : 12000),
    cache: 'no-store',
  })
  const payload: unknown = await res.json().catch(() => null)
  if (!res.ok) {
    const detail = row(payload) ? payload.detail : null
    throw new Error(
      row(detail) && typeof detail.message === 'string'
        ? detail.message
        : res.status === 422
          ? '请检查表单内容'
          : '服务暂不可用，请检查后端连接',
    )
  }
  return payload
}
function fail(): never {
  throw new Error('服务响应格式异常')
}
async function page<T>(path: string, check: (item: unknown) => item is T): Promise<Page<T>> {
  const data = await request(path)
  if (
    !row(data) ||
    !Array.isArray(data.items) ||
    !data.items.every(check) ||
    typeof data.total !== 'number'
  )
    fail()
  return { items: data.items, total: data.total }
}
export async function list<T extends { id: string }>(
  path: string,
  check: (item: unknown) => item is T,
) {
  const rows = new Map<string, T>()
  for (let i = 1; ; i++) {
    const result = await page(path + '?page_size=100&page=' + i, check)
    result.items.forEach((x) => rows.set(x.id, x))
    if (i * 100 >= result.total) return Array.from(rows.values())
  }
}
export const projects = () => list('', isProject)
export const books = (id: string) => list('/' + id + '/documents', isBook)
export const blocks = (id: string, vid: string, n: number) =>
  page('/' + id + '/versions/' + vid + '/blocks?page_size=40&page=' + n, isBlock)
export async function originalBlock(pid: string, vid: string, id: string) {
  const result = await page(
    '/' + pid + '/versions/' + vid + '/blocks?block_id=' + encodeURIComponent(id),
    isBlock,
  )
  const found = result.items.find((b) => b.id === id)
  if (!found) throw new Error('未找到该版本的原文块。')
  return found
}
export async function create(name: string) {
  const p = await request('', JSON.stringify({ name }))
  if (!isProject(p)) fail()
  return p
}
export async function upload(id: string, form: FormData, book?: string) {
  const data = await request('/' + id + '/documents' + (book ? '/' + book + '/versions' : ''), form)
  if (!row(data) || typeof data.document_id !== 'string' || typeof data.version_id !== 'string')
    fail()
  return {
    book: data.document_id,
    version: data.version_id,
    duplicate: data.parse_status !== 'parsing',
  }
}
export function position(loc: Block['locator']) {
  if (loc.page) return '第 ' + loc.page + ' 页'
  if (loc.table)
    return (
      '表 ' +
      loc.table +
      ' · 行 ' +
      loc.row +
      ' 列 ' +
      loc.column +
      (loc.cell_paragraph && loc.cell_paragraph > 1 ? ' · 段 ' + loc.cell_paragraph : '')
    )
  return '段落 ' + loc.paragraph
}
