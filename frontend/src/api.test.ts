import { afterEach, expect, it, vi } from 'vitest'
import { blocks, books, position } from './api'

afterEach(() => {
  vi.unstubAllGlobals()
})

it('keeps the selected version in the text request', async () => {
  const request = vi.fn().mockResolvedValueOnce(Response.json({ items: [], total: 0 }))
  vi.stubGlobal('fetch', request)
  await blocks('p', 'v1', 2)
  expect(request).toHaveBeenCalledWith(
    '/api/projects/p/versions/v1/blocks?page_size=40&page=2',
    expect.any(Object),
  )
})
it('rejects missing version history', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValueOnce(
      Response.json({
        items: [{ id: 'd', label: '技术册', kind: 'technical', versions: [] }],
        total: 1,
      }),
    ),
  )
  await expect(books('p')).rejects.toThrow('格式异常')
})
it('distinguishes paragraphs, pages and table cells', () => {
  expect(position({ page: 4 })).toBe('第 4 页')
  expect(position({ paragraph: 2 })).toBe('段落 2')
  expect(position({ table: 1, row: 3, column: 2 })).toBe('表 1 · 行 3 列 2')
})
