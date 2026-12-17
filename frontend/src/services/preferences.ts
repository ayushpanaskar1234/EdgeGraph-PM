export type Appearance = 'dark' | 'light' | 'system'
export interface PersonalPreferences {
  appearance: Appearance
  sidebarCollapsed: boolean
  landingPage: '/' | '/monitoring' | '/signal-analysis' | '/diagnostics' | '/network' | '/history' | '/settings'
  chartRangeSeconds: number | null
  graphPlaybackSpeed: number
}
export const defaultPreferences: PersonalPreferences = { appearance: 'dark', sidebarCollapsed: false, landingPage: '/', chartRangeSeconds: null, graphPlaybackSpeed: 1 }
const key = (userId: string) => `edgegraph.preferences.${userId}`
export function readPreferences(userId: string): PersonalPreferences {
  try {
    const stored = JSON.parse(localStorage.getItem(key(userId)) ?? '{}') as Partial<PersonalPreferences>
    return { ...defaultPreferences,
      appearance: ['dark', 'light', 'system'].includes(stored.appearance ?? '') ? stored.appearance! : 'dark',
      sidebarCollapsed: typeof stored.sidebarCollapsed === 'boolean' ? stored.sidebarCollapsed : false,
      landingPage: ['/','/monitoring','/signal-analysis','/diagnostics','/network','/history','/settings'].includes(stored.landingPage ?? '') ? stored.landingPage! : '/',
      chartRangeSeconds: [null, 10, 30, 60].includes(stored.chartRangeSeconds ?? null) ? stored.chartRangeSeconds ?? null : null,
      graphPlaybackSpeed: [0.5, 1, 2, 5].includes(stored.graphPlaybackSpeed ?? 0) ? stored.graphPlaybackSpeed! : 1,
    }
  } catch { return { ...defaultPreferences } }
}
export function savePreferences(userId: string, value: PersonalPreferences) {
  localStorage.setItem(key(userId), JSON.stringify(value))
  window.dispatchEvent(new Event('edgegraph:preferences'))
}
export function resetPreferences(userId: string) {
  localStorage.removeItem(key(userId))
  window.dispatchEvent(new Event('edgegraph:preferences'))
}
export function applyAppearance(appearance: Appearance) {
  const light = appearance === 'light' || appearance === 'system' && typeof matchMedia === 'function' && matchMedia('(prefers-color-scheme: light)').matches
  document.documentElement.dataset.theme = light ? 'light' : 'dark'
  window.dispatchEvent(new Event('edgegraph:theme'))
}
