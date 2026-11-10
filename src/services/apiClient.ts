// Basic credentials exist only during login; the backend issues an HttpOnly session.
import { API_BASE_URL } from '../config/api'

let authorization = ''
export function setDemoCredential(username: string, password: string) {
  const bytes = new TextEncoder().encode(`${username}:${password}`)
  authorization = `Basic ${btoa(String.fromCharCode(...bytes))}`
}
export function clearDemoCredential() { authorization = '' }
export function authenticatedFetch(input: RequestInfo | URL, init?: RequestInit) {
  const url = new URL(input instanceof Request ? input.url : String(input), window.location.origin)
  const headers = new Headers(init?.headers)
  // Never attach a demo password to static assets or third-party URLs.
  if (authorization && url.origin === new URL(API_BASE_URL).origin) headers.set('Authorization', authorization)
  return window.fetch(input, { ...init, headers, signal: init?.signal ?? AbortSignal.timeout(15000),
    credentials: url.origin === new URL(API_BASE_URL).origin ? 'include' : 'omit' })
}
