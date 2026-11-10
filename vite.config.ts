import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { protectedTunnelApi, apiProxy, publicDemoHost } from './scripts/vite-api-proxy.mjs'

export default defineConfig({
  plugins: [react(), protectedTunnelApi()],
  // A tunnel must not turn a local no-auth demo into a public management API.
  // Preserve Host/Origin and require the existing backend login gate remotely.
  // No model/database calls are made by this readiness check.
  // Keep the public hostname explicit (never allowedHosts: true).
  // This is a dev-server proxy, not a production hosting configuration.
  server: {
    // A tunnel always targets 5173; do not silently move to another port.
    port: 5173,
    strictPort: true,
    allowedHosts: [
      publicDemoHost
    ],
    proxy: {
      '^/api(?:/|$)': apiProxy()
    }
  }
})
