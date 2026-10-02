const DEVELOPMENT_API_BASE_URL = 'http://127.0.0.1:8000'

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

  return normalizedBaseUrl
}

export const API_BASE_URL = resolveApiBaseUrl()
