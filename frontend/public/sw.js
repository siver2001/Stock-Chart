const CACHE_NAME = 'vn-stock-pro-static-v5'
const STATIC_ASSETS = ['/', '/manifest.webmanifest?v=3', '/icons/icon-192.png?v=2', '/icons/icon-512.png?v=2', '/wasm/vn_backtest_wasm.wasm']

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS)).catch(() => {})
  )
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  )
  self.clients.claim()
})

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting()
  }
})

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)

  // Always network-only for API calls, live version check, & external market data
  if (
    url.pathname.startsWith('/api/') ||
    url.pathname === '/version.json' ||
    url.origin !== self.location.origin
  ) {
    return
  }

  // Cache-first for Vite content-hashed static assets, icons, and Rust WASM engine
  if (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icons/') || url.pathname.startsWith('/wasm/')) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached
        return fetch(req).then((res) => {
          if (res && res.status === 200) {
            const copy = res.clone()
            caches.open(CACHE_NAME).then((c) => c.put(req, copy)).catch(() => {})
          }
          return res
        })
      })
    )
    return
  }

  // Network-first for HTML navigation so Vercel deploys & OTA updates always load fresh
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req, { cache: 'no-cache' }).catch(() => caches.match('/'))
    )
  }
})
