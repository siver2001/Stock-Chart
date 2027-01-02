/**
 * Lightweight IndexedDB persistent cache for OHLCV chart bars (up to 100 charts across restarts).
 * Falls back silently to no-op if IndexedDB is unavailable.
 */

const DB_NAME = 'vn_stock_kline_cache_v1'
const STORE_NAME = 'charts'
const MAX_ENTRIES = 100

let dbPromise = null

function openDb() {
  if (typeof indexedDB === 'undefined') return Promise.resolve(null)
  if (dbPromise) return dbPromise
  dbPromise = new Promise((resolve) => {
    try {
      const req = indexedDB.open(DB_NAME, 1)
      req.onupgradeneeded = () => {
        const db = req.result
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          const store = db.createObjectStore(STORE_NAME, { keyPath: 'key' })
          store.createIndex('accessedAt', 'accessedAt', { unique: false })
        }
      }
      req.onsuccess = () => resolve(req.result)
      req.onerror = () => resolve(null)
    } catch {
      resolve(null)
    }
  })
  return dbPromise
}

export async function readIdbKlineCache(key, maxAgeMs) {
  try {
    const db = await openDb()
    if (!db) return null
    return await new Promise((resolve) => {
      const tx = db.transaction(STORE_NAME, 'readonly')
      const store = tx.objectStore(STORE_NAME)
      const req = store.get(key)
      req.onsuccess = () => {
        const row = req.result
        if (!row || !Array.isArray(row.bars) || row.bars.length === 0) {
          resolve(null)
          return
        }
        const now = Date.now()
        if (maxAgeMs && now - row.timestamp > maxAgeMs) {
          resolve(null)
          return
        }
        // Throttle LRU accessedAt writes to at most once per 60s to avoid write amplification on fast chart switching
        if (now - Number(row.accessedAt || 0) > 60_000) {
          try {
            const wtx = db.transaction(STORE_NAME, 'readwrite')
            wtx.onerror = () => {}
            wtx.objectStore(STORE_NAME).put({ ...row, accessedAt: now })
          } catch {}
        }
        resolve(row)
      }
      req.onerror = () => resolve(null)
    })
  } catch {
    return null
  }
}

export async function writeIdbKlineCache(key, bars, origin = 'live') {
  try {
    if (!Array.isArray(bars) || bars.length === 0) return
    const db = await openDb()
    if (!db) return
    const now = Date.now()
    const tx = db.transaction(STORE_NAME, 'readwrite')
    const store = tx.objectStore(STORE_NAME)
    store.put({
      key,
      timestamp: now,
      accessedAt: now,
      origin,
      bars,
    })

    // Prune oldest entries occasionally if exceeding MAX_ENTRIES
    const countReq = store.count()
    countReq.onsuccess = () => {
      const total = countReq.result || 0
      if (total > MAX_ENTRIES) {
        const toDelete = total - MAX_ENTRIES
        const idx = store.index('accessedAt')
        let deleted = 0
        idx.openCursor().onsuccess = (ev) => {
          const cursor = ev.target.result
          if (cursor && deleted < toDelete) {
            store.delete(cursor.primaryKey)
            deleted++
            cursor.continue()
          }
        }
      }
    }
  } catch {}
}
