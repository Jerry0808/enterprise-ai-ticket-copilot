const target = 'http://127.0.0.1:8000'
export const publicDemoHost = 'relish-overreach-voting.ngrok-free.dev'

export function isDirectLocal(request) {
  let hostname
  try { hostname = new URL(`http://${request.headers.host}`).hostname } catch { return false }
  return ['127.0.0.1', 'localhost', '[::1]'].includes(hostname)
    && !request.headers['x-forwarded-for'] && !request.headers['x-forwarded-host'] && !request.headers.forwarded
}

export function protectedTunnelApi() {
  return {
    name: 'protected-tunnel-api',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        if (!/^\/api(?:\/|$)/.test(req.url ?? '')) return next()
        if (isDirectLocal(req)) return next()
        try {
          const health = await fetch(`${target}/health`, { signal: AbortSignal.timeout(3000) })
          const state = await health.json()
          if (health.ok && state.access_required === true && state.local_no_auth === false && state.email_mode === 'demo') return next()
        } catch { /* No verified protection: never expose management data. */ }
        res.statusCode = 403
        res.setHeader('Content-Type', 'application/json')
        res.setHeader('Cache-Control', 'no-store')
        res.end(JSON.stringify({ detail: 'Public API requires protected demo mode; local no-auth cannot be tunneled.' }))
      })
    },
  }
}

export function apiProxy() {
  return {
    target,
    changeOrigin: false,
    rewrite: path => path.replace(/^\/api(?=\/|$)/, '') || '/',
    configure(proxy) {
      proxy.on('proxyRes', (response, request) => {
        if (request.headers.host === publicDemoHost && response.headers['set-cookie']) {
          response.headers['set-cookie'] = response.headers['set-cookie'].map(cookie =>
            /;\s*secure(?:;|$)/i.test(cookie) ? cookie : `${cookie}; Secure`)
        }
      })
    },
  }
}
