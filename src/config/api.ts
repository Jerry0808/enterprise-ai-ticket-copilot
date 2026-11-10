const DEVELOPMENT_API_BASE_URL = '/api'

function resolveApiBaseUrl(): string {
  const configuredUrl = import.meta.env.VITE_API_BASE_URL?.trim()
  const baseUrl =
    configuredUrl ||
    (import.meta.env.DEV ? DEVELOPMENT_API_BASE_URL : '')

  const normalizedBaseUrl = baseUrl.replace(/\/+$/, '')

  if (!normalizedBaseUrl) {
    throw new Error(
      'VITE_API_BASE_URL must be configured for production builds.'
    )
  }

  // SSR/static component tests have no browser location and make no API calls.
  if (typeof window === 'undefined') return normalizedBaseUrl
  const resolved = new URL(normalizedBaseUrl, window.location.origin)
  const loopback = (hostname: string) => ['127.0.0.1', 'localhost', '[::1]'].includes(hostname)
  // A desktop-only override must never send a phone to its own localhost.
  if (import.meta.env.DEV && !loopback(window.location.hostname) && loopback(resolved.hostname)) {
    return `${window.location.origin}/api`
  }
  return resolved.href.replace(/\/+$/, '')
}

export const API_BASE_URL = resolveApiBaseUrl()
