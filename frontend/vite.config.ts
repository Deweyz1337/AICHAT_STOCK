import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

/** When true, proxy Chat routes → :8001 and other `/api` → :8000 (dual-process dogfood). */
const chatProxyEnabled =
  process.env.VITE_CHAT_PROXY === '1' || process.env.VITE_CHAT_PROXY === 'true'

const mainTarget = 'http://127.0.0.1:8000'
const chatTarget = process.env.VITE_CHAT_TARGET || 'http://127.0.0.1:8001'

type ProxyEntry = {
  target: string
  changeOrigin: boolean
  /** Disable idle timeout so long SSE answer streams stay open (dogfood only). */
  timeout?: number
  proxyTimeout?: number
}

const proxy: Record<string, ProxyEntry> = {}

// More-specific chat path must be registered before the general `/api` rule.
if (chatProxyEnabled) {
  // Chat uses the shared API-session gate. In isolated R2 development the
  // main backend is intentionally absent, so bootstrap the cookie from the
  // Chat process before the more general `/api` proxy is registered.
  proxy['/api/v1/core/health'] = {
    target: chatTarget,
    changeOrigin: true,
  }
  proxy['/api/v2/ai/chat'] = {
    target: chatTarget,
    changeOrigin: true,
    // Long chat SSE: do not kill idle proxy sockets mid-stream (Vite dogfood only;
    // production still relies on nginx proxy_buffering off — not this config).
    timeout: 0,
    proxyTimeout: 0,
  }
}

proxy['/api'] = {
  target: mainTarget,
  changeOrigin: true,
}

proxy['/media'] = {
  target: mainTarget,
  changeOrigin: true,
}

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          'vendor-react': ['react', 'react-dom', 'react-router-dom'],
          'vendor-charts': ['lightweight-charts', 'recharts'],
          'vendor-radix': [
            '@radix-ui/react-accordion',
            '@radix-ui/react-alert-dialog',
            '@radix-ui/react-checkbox',
            '@radix-ui/react-collapsible',
            '@radix-ui/react-dialog',
            '@radix-ui/react-dropdown-menu',
            '@radix-ui/react-hover-card',
            '@radix-ui/react-label',
            '@radix-ui/react-menubar',
            '@radix-ui/react-navigation-menu',
            '@radix-ui/react-popover',
            '@radix-ui/react-progress',
            '@radix-ui/react-radio-group',
            '@radix-ui/react-scroll-area',
            '@radix-ui/react-select',
            '@radix-ui/react-separator',
            '@radix-ui/react-slider',
            '@radix-ui/react-slot',
            '@radix-ui/react-switch',
            '@radix-ui/react-tabs',
            '@radix-ui/react-toggle',
            '@radix-ui/react-toggle-group',
            '@radix-ui/react-tooltip',
          ],
          'vendor-data': ['@tanstack/react-query', '@tanstack/react-table', 'zustand', 'axios'],
        },
      },
    },
  },
  server: {
    proxy,
  },
})
