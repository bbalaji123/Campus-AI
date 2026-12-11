import { createContext } from 'react'

export type ThemeMode = 'light' | 'dark'

export const ThemeModeContext = createContext<{
  mode: ThemeMode
  toggleMode: () => void
}>({
  mode: 'light',
  toggleMode: () => undefined,
})
