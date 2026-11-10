import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
import { test } from 'node:test'
import ts from 'typescript'
import { apiProxy, isDirectLocal, protectedTunnelApi, publicDemoHost } from '../../scripts/vite-api-proxy.mjs'

function base(origin, configured, dev = true) {
  const source = readFileSync(new URL('../../src/config/api.ts', import.meta.url), 'utf8')
    .replaceAll('import.meta.env', 'env')
  const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
  const sandbox = { exports: {}, URL, env: { DEV: dev, VITE_API_BASE_URL: configured }, window: { location: new URL(origin) } }
  vm.runInNewContext(compiled, sandbox)
  return sandbox.exports.API_BASE_URL
}

test('API base defaults to same-origin /api locally and on the tunnel', () => {
  assert.equal(base('http://localhost:5173'), 'http://localhost:5173/api')
  assert.equal(base(`https://${publicDemoHost}`), `https://${publicDemoHost}/api`)
})
test('stale localhost override cannot direct an external phone to itself', () => {
  assert.equal(base(`https://${publicDemoHost}`, 'http://127.0.0.1:8000'), `https://${publicDemoHost}/api`)
})
test('explicit local/test backend and production configuration retain their meaning', () => {
  assert.equal(base('http://localhost:5173', 'http://127.0.0.1:8123/'), 'http://127.0.0.1:8123')
  assert.equal(base('https://demo.example', '/api', false), 'https://demo.example/api')
  assert.throws(() => base('https://demo.example', undefined, false), /must be configured/)
})
test('only /api is rewritten; SPA /support and /tickets are not proxy prefixes', () => {
  assert.equal(apiProxy().changeOrigin, false)
  assert.equal(apiProxy().rewrite('/api/support/tickets'), '/support/tickets')
  assert.equal(apiProxy().rewrite('/api/tickets/49'), '/tickets/49')
})
test('forwarded requests do not qualify as direct localhost', () => {
  assert.equal(isDirectLocal({ headers: { host: 'localhost:5173' } }), true)
  assert.equal(isDirectLocal({ headers: { host: publicDemoHost } }), false)
  assert.equal(isDirectLocal({ headers: { host: 'localhost:5173', 'x-forwarded-for': '203.0.113.1' } }), false)
})
test('public proxy requires verified backend auth, fails closed, and keeps frontend routes independent', async () => {
  let middleware
  protectedTunnelApi().configureServer({ middlewares: { use(fn) { middleware = fn } } })
  const previous = globalThis.fetch
  try {
    for (const [state, allowed] of [
      [{ access_required: false, local_no_auth: true, email_mode: 'demo' }, false],
      [{ access_required: true, local_no_auth: false, email_mode: 'demo' }, true],
      [{ access_required: true, local_no_auth: false, email_mode: 'live' }, false],
      [{}, false],
      [null, false],
    ]) {
      globalThis.fetch = async () => { if (!state) throw Error('offline'); return { ok: true, json: async () => state } }
      let next = false
      const response = { setHeader() {}, end() {} }
      await middleware({ url: '/api/tickets', headers: { host: publicDemoHost } }, response, () => { next = true })
      assert.equal(next, allowed)
      if (!allowed) assert.equal(response.statusCode, 403)
    }
    globalThis.fetch = () => { throw Error('frontend route must not consult backend') }
    let next = false
    await middleware({ url: '/support', headers: { host: publicDemoHost } }, {}, () => { next = true })
    assert.equal(next, true)
  } finally { globalThis.fetch = previous }
})
