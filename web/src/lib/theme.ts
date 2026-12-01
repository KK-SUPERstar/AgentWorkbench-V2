export type ThemePref = 'dark' | 'light' | 'system'

export function resolveTheme(pref: ThemePref): 'dark' | 'light' {
  if (pref === 'dark' || pref === 'light') return pref
  if (typeof window !== 'undefined' && window.matchMedia) {
    return window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'
  }
  return 'dark'
}

export function applyAppearance(options: {
  theme: ThemePref
  density: string
  fontScale: number
  monoFontScale: number
}) {
  const root = document.documentElement
  root.dataset.theme = resolveTheme(options.theme)
  root.dataset.density = options.density
  root.style.setProperty('--font-scale', String(options.fontScale))
  root.style.setProperty('--mono-font-scale', String(options.monoFontScale))
}

export function watchSystemTheme(callback: () => void): () => void {
  if (typeof window === 'undefined' || !window.matchMedia) return () => undefined
  const media = window.matchMedia('(prefers-color-scheme: light)')
  const listener = () => callback()
  media.addEventListener('change', listener)
  return () => media.removeEventListener('change', listener)
}
