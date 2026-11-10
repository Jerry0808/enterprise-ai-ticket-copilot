import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { EntryPage } from './EntryPage'
import './styles.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode><EntryPage /></StrictMode>,
)
