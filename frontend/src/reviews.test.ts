import { evidenceGroups, type Evidence } from './reviews'
import { it, expect, vi, afterEach } from 'vitest'
import { start, isReview, decide, detail, isScoring } from './reviews'
afterEach(() => {
  vi.unstubAllGlobals()
})
it('distinguishes an unknown gap from zero', () => {
  const fields = { observed: 3, target: 5, gap: null, duplicates: ['A1'], missing: [] }
  expect(isScoring(fields)).toBe(true)
  expect(isScoring({ ...fields, gap: 0 })).toBe(true)
  expect(isScoring({ ...fields, gap: -1 })).toBe(false)
  expect(isScoring({ ...fields, missing: [null] })).toBe(false)
})
it('keeps cross-book evidence in separate version columns', () => {
  const row: Evidence = {
    start_offset: 0,
    end_offset: 2,
    block_id: '1',
    label: '商务册',
    original_name: 'x.docx',
    version_id: 'v1',
    version_no: 1,
    locator: { paragraph: 2 },
    side: 'bid',
    quote: '原文',
  }
  const evidence = [row, { ...row, label: '技术册', version_id: 'v2' }]
  expect(evidenceGroups({ category: 'consistency', evidence }).map((g) => g.title)).toEqual([
    '商务册',
    '技术册',
  ])
  expect(evidenceGroups({ category: 'text_quality', evidence: [row] })).toHaveLength(1)
})
it('rejects an incomplete review payload', () => {
  expect(isReview({ status: 'completed' })).toBe(false)
})
it('sends exact versions and a stable key', async () => {
  const send = vi
    .fn()
    .mockImplementation(async () =>
      Response.json({ detail: { message: '版本冲突' } }, { status: 409 }),
    )
  vi.stubGlobal('fetch', send)
  const body = {
    tender_version_id: 'a',
    bid_version_ids: ['b', 'd'],
    categories: ['mandatory'],
    accept_partial: false,
  }
  await expect(start('p', body, 'one')).rejects.toThrow('版本冲突')
  expect(send).toHaveBeenCalledWith(
    '/api/projects/p/reviews',
    expect.objectContaining({
      headers: expect.objectContaining({ 'Idempotency-Key': 'one' }),
      body: JSON.stringify(body),
    }),
  )
  await expect(start('p', body, 'two', undefined, 'r')).rejects.toThrow('版本冲突')
  expect(send).toHaveBeenLastCalledWith(
    '/api/projects/p/reviews/r/rechecks',
    expect.objectContaining({
      body: JSON.stringify({
        tender_version_id: 'a',
        bid_version_ids: ['b', 'd'],
        accept_partial: false,
      }),
    }),
  )
})
it('uses the loaded revision for append-only feedback', async () => {
  const d = {
    action: 'confirm',
    revision: 1,
    actor_id: 'local',
    comment: '已核对',
    created_at: 'now',
  }
  const send = vi
    .fn()
    .mockResolvedValueOnce(
      Response.json({
        id: 'c',
        review_id: 'r',
        category: 'mandatory',
        outcome: 'deviation',
        severity: 'high',
        reason: '不足',
        subject: '质保',
        change: null,
        previous_check_id: null,
        scoring: null,
        evidence: [],
        decisions: [d],
      }),
    )
    .mockResolvedValueOnce(Response.json({ ...d, revision: 2 }))
  vi.stubGlobal('fetch', send)
  const item = await detail('p', 'r', 'c')
  expect((await decide('p', item, 'confirm', '已核对')).revision).toBe(2)
  expect(send).toHaveBeenLastCalledWith(
    '/api/projects/p/reviews/r/checks/c/decisions',
    expect.objectContaining({
      body: JSON.stringify({ action: 'confirm', comment: '已核对', expected_revision: 1 }),
    }),
  )
})
