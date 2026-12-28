import { afterEach, expect, it, vi } from 'vitest'
import { apiAvailable } from './health'

afterEach(() => {
  vi.unstubAllGlobals()
})

it('accepts only a successful API liveness response', async () => {
  const request = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ status: 'ok' }))
    .mockResolvedValueOnce(Response.json({ status: 'ok' }, { status: 503 }))
    .mockResolvedValueOnce(new Response('<html></html>'))
    .mockResolvedValueOnce(Response.json({ status: 'unknown' }))
    .mockRejectedValueOnce(new Error('offline'))
  vi.stubGlobal('fetch', request)
  expect(await apiAvailable()).toBe(true)
  expect(request).toHaveBeenCalledWith('/api/health', expect.any(Object))
  for (let i = 0; i < 4; i++) expect(await apiAvailable()).toBe(false)
})
