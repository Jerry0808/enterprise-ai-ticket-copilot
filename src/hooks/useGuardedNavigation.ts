import { useEffect, useRef } from 'react'

const warning = '目前有尚未送出的人工修改，只保留於本次工作階段，重新整理或關閉分頁會遺失。要繼續離開此工單嗎？'
const currentPath = () => window.location.pathname + window.location.search

// Keep the existing History API router; guard both explicit navigation and Back/Forward.
export function useGuardedNavigation(activeDirty: boolean, anyDirty: boolean, onRouteChange: (path: string) => void) {
  const index = useRef(0)
  const restoring = useRef(false)
  const path = useRef(currentPath())
  useEffect(() => {
    window.history.replaceState({ ...window.history.state, copilotIndex: 0 }, '')
  }, [])
  useEffect(() => {
    const onPopState = (event: PopStateEvent) => {
      const managed = typeof event.state?.copilotIndex === 'number'
      const target = managed ? event.state.copilotIndex : 0
      if (restoring.current) { restoring.current = false; return }
      // In-page anchors (including the skip link) are not leaving a Ticket.
      if (currentPath() === path.current) return
      if (activeDirty && !window.confirm(warning)) {
        const distance = index.current - target
        if (managed && distance !== 0) {
          restoring.current = true
          window.history.go(distance)
        } else {
          // Older same-origin history may predate this router. Never go(0),
          // which would reload and discard the very edits being protected.
          window.history.pushState({ copilotIndex: index.current }, '', path.current)
        }
        return
      }
      index.current = target
      path.current = currentPath()
      onRouteChange(window.location.pathname)
    }
    window.addEventListener('popstate', onPopState)
    return () => window.removeEventListener('popstate', onPopState)
  }, [activeDirty, onRouteChange])
  useEffect(() => {
    if (!anyDirty) return
    const onBeforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault()
      event.returnValue = ''
    }
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [anyDirty])
  return (nextPath: string) => {
    if (currentPath() === nextPath) return true
    if (activeDirty && !window.confirm(warning)) return false
    index.current += 1
    window.history.pushState({ copilotIndex: index.current }, '', nextPath)
    path.current = nextPath
    onRouteChange(nextPath)
    return true
  }
}
