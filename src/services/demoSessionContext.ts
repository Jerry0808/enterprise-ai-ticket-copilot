import { createContext } from 'react'

export const DemoSessionContext = createContext<{
  logout: () => void
  busy: boolean
  error: string
} | null>(null)
