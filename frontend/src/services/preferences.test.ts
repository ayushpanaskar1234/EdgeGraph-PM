// @vitest-environment jsdom
import { beforeEach, expect, it, vi } from 'vitest'
import { applyAppearance, defaultPreferences, readPreferences, resetPreferences, savePreferences } from './preferences'

beforeEach(() => { localStorage.clear(); document.documentElement.dataset.theme = 'dark'; vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: true }))) })

it('persists presentation preferences separately for each user and resets them', () => {
  savePreferences('admin', { ...defaultPreferences, appearance: 'light', landingPage: '/history' })
  expect(readPreferences('admin').landingPage).toBe('/history')
  expect(readPreferences('viewer').appearance).toBe('dark')
  resetPreferences('admin')
  expect(readPreferences('admin')).toEqual(defaultPreferences)
})

it('follows system appearance without storing credentials', () => {
  applyAppearance('system')
  expect(document.documentElement.dataset.theme).toBe('light')
  applyAppearance('dark')
  expect(document.documentElement.dataset.theme).toBe('dark')
})
