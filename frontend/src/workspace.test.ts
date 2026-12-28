import { it, expect } from 'vitest'
import { matchChecks, versionChanges, highlight } from './workspace'
import type { Check } from './reviews'
it('highlights exact Unicode offsets and refuses stale quotes', () => {
  expect(highlight('甲🎯甲乙', '甲', 2, 3)).toEqual({ before: '甲🎯', quote: '甲', after: '乙' })
  expect(() => highlight('甲乙', '甲', 1, 2)).toThrow()
})
it('compares logical books across version changes and omissions', () => {
  const make = (id: string, n = 1) => ({
    document_id: id,
    version_id: id + n,
    version_no: n,
    kind: 'technical',
    label: id,
  })
  const diff = versionChanges(
    [make('a'), make('b'), make('c')],
    [make('b', 2), make('a'), make('d')],
  )
  expect(diff.map((d) => d.status)).toEqual(['沿用', '替换', '移除', '新增'])
})
it('combines subject, evidence reason, severity, category and change filters', () => {
  const c: Check = {
    id: '1',
    review_id: 'r',
    subject: '交付',
    reason: '35 天',
    previous_check_id: null,
    category: 'mandatory',
    severity: 'high',
    change: 'persistent',
    outcome: 'deviation',
    scoring: null,
    suggestion: null,
  }
  const f = {
    query: ' 35 ',
    risk: 'high',
    group: 'mandatory',
    change: 'persistent',
    filter: 'all',
  } as const
  expect(matchChecks([c, { ...c, severity: null }], f)).toEqual([c])
  expect(matchChecks([c], { ...f, change: 'new' })).toEqual([])
  expect(matchChecks([c], { ...f, query: '交付', filter: 'pass' })).toEqual([])
})
