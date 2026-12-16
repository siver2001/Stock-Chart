import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const now = new Date()
const pad = (n) => String(n).padStart(2, '0')
const buildStamp = `${now.getUTCFullYear()}${pad(now.getUTCMonth() + 1)}${pad(now.getUTCDate())}-${pad(now.getUTCHours())}${pad(now.getUTCMinutes())}${pad(now.getUTCSeconds())}`
const gitSha = (process.env.VERCEL_GIT_COMMIT_SHA || process.env.GITHUB_SHA || '').slice(0, 7)
const APP_BUILD_ID = gitSha ? `${gitSha}-${buildStamp}` : buildStamp
const APP_BUILT_AT = now.toISOString()

function emitVersionJsonPlugin() {
  return {
    name: 'emit-version-json',
    generateBundle() {
      this.emitFile({
        type: 'asset',
        fileName: 'version.json',
        source: JSON.stringify(
          {
            buildId: APP_BUILD_ID,
            builtAt: APP_BUILT_AT,
          },
          null,
          2
        ),
      })
    },
  }
}

export default defineConfig({
  plugins: [react(), emitVersionJsonPlugin()],
  define: {
    __APP_BUILD_ID__: JSON.stringify(APP_BUILD_ID),
    __APP_BUILT_AT__: JSON.stringify(APP_BUILT_AT),
  },
  build: {
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules')) {
            if (id.includes('klinecharts')) return 'vendor-klinecharts'
            if (id.includes('@supabase')) return 'vendor-supabase'
            if (id.includes('lucide-react')) return 'vendor-icons'
            if (id.includes('react-dom') || id.includes('/react/')) return 'vendor-react'
            if (id.includes('axios')) return 'vendor-net'
          }
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
