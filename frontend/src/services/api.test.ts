import { afterEach, expect, it, vi } from 'vitest'
import { verifyPhysicalHardware } from './api'

afterEach(() => vi.unstubAllGlobals())

it('shows FastAPI field-level 422 messages', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 422,
    json: async () => ({ detail: [
      { loc: ['body', 'current_evidence'], msg: 'String should have at least 8 characters' },
      { loc: ['body', 'electrical_protection_description'], msg: 'Description is required' },
    ] }) }))
  await expect(verifyPhysicalHardware({} as never)).rejects.toThrow('current_evidence: String should have at least 8 characters; electrical_protection_description: Description is required')
})
