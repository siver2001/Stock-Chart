import { searchSymbols, fetchKLines, fetchHistory, fetchLatest } from '../api/stockApi'
import { getPricePrecision, isCryptoSymbol } from '../utils/marketMeta'
import { readIdbKlineCache, writeIdbKlineCache } from '../utils/klineDb'

const BINANCE_WS_INTERVALS = new Set([
  '1m', '3m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '8h', '12h', '1d', '3d', '1w', '1M',
])

function toBinanceWsInterval(interval = '1D') {
  const s = String(interval || '1D').trim()
  if (s.endsWith('M') && !s.endsWith('m')) return s === '1M' ? '1M' : null
  const lower = s.toLowerCase()
  return BINANCE_WS_INTERVALS.has(lower) ? lower : null
}

function mapPeriodToInterval(period) {
  if (!period) return '1D'
  const { multiplier = 1, timespan = 'day' } = period
  if (timespan === 'minute') return `${multiplier}m`
  if (timespan === 'hour') return `${multiplier}H`
  if (timespan === 'day') return multiplier > 1 ? `${multiplier}D` : '1D'
  if (timespan === 'week') return multiplier > 1 ? `${multiplier}W` : '1W'
  if (timespan === 'month') return multiplier > 1 ? `${multiplier}M` : '1M'
  return '1D'
}

const SESSION_KEY_LIST = 'vn_kline_sess_keys'
const SESSION_KEY_PREFIX = 'vn_kline_sess_'
const MAX_SESSION_CHARTS = 5

function readSessionKlineCache(key, ttlMs) {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY_PREFIX + key)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (parsed && Array.isArray(parsed.bars) && parsed.bars.length > 0 && Date.now() - parsed.timestamp < ttlMs) {
      return parsed
    }
  } catch {}
  return null
}

function writeSessionKlineCache(key, bars, origin) {
  try {
    if (!Array.isArray(bars) || bars.length === 0) return
    let keys = []
    try {
      const rawKeys = sessionStorage.getItem(SESSION_KEY_LIST)
      if (rawKeys) keys = JSON.parse(rawKeys) || []
    } catch {}
    keys = keys.filter((k) => k !== key)
    keys.push(key)
    while (keys.length > MAX_SESSION_CHARTS) {
      const oldest = keys.shift()
      sessionStorage.removeItem(SESSION_KEY_PREFIX + oldest)
    }
    sessionStorage.setItem(SESSION_KEY_LIST, JSON.stringify(keys))
    sessionStorage.setItem(
      SESSION_KEY_PREFIX + key,
      JSON.stringify({ timestamp: Date.now(), bars, origin })
    )
  } catch {}
}

export class VNStockDatafeed {
  constructor(onDataOriginChange) {
    this.onDataOriginChange = onDataOriginChange
    this._subscribers = new Map()
    // In-memory cache: key -> { timestamp, bars, origin }
    this._cache = new Map()
    // In-flight deduplication: key -> Promise
    this._inflight = new Map()
  }

  getCacheKey(symbol, period) {
    const interval = mapPeriodToInterval(period)
    const ticker = (symbol?.ticker || symbol || 'VNINDEX').toUpperCase()
    return `${ticker}_${interval}`
  }

  getCachedData(symbol, period) {
    const key = this.getCacheKey(symbol, period)
    const isDaily = key.endsWith('1D') || key.endsWith('1W') || key.endsWith('1M')
    const ttl = isDaily ? 180000 : 30000 // 3 min for daily, 30s for intraday
    const item = this._cache.get(key)
    if (item && Date.now() - item.timestamp < ttl) {
      return item.bars
    }
    const sessItem = readSessionKlineCache(key, ttl)
    if (sessItem) {
      this._cache.set(key, sessItem)
      return sessItem.bars
    }
    return null
  }

  async searchSymbols(search = '') {
    const list = await searchSymbols(search)
    return list.map((item) => {
      return {
        ticker: item.ticker,
        name: item.name || item.ticker,
        shortName: item.shortName || item.ticker,
        exchange: item.exchange || 'HOSE',
        market: item.market || 'stocks',
        priceCurrency: item.priceCurrency || 'VND',
        type: item.type || 'STOCK',
        pricePrecision: getPricePrecision(item.ticker),
        volumePrecision: 0,
      }
    })
  }

  async getHistoryKLineData(symbol, period, from, to, options = {}) {
    const { isPrefetch = false, forceNetwork = false } = options
    const interval = mapPeriodToInterval(period)
    const ticker = (symbol?.ticker || symbol || 'VNINDEX').toUpperCase()
    const key = `${ticker}_${interval}`

    // 1. Instant cache hit check (memory -> sessionStorage -> IndexedDB with SWR refresh)
    if (!from && !to && !forceNetwork) {
      const cached = this.getCachedData(symbol, period)
      if (cached && cached.length > 0) {
        if (!isPrefetch && this.onDataOriginChange) {
          const item = this._cache.get(key)
          this.onDataOriginChange(item?.origin || 'cache', ticker)
        }
        return cached
      }
      // Try persistent IndexedDB cache (survives page reloads, up to 100 charts)
      const isDaily = key.endsWith('1D') || key.endsWith('1W') || key.endsWith('1M')
      const idbTtl = isDaily ? 12 * 3600 * 1000 : 10 * 60 * 1000
      const idbRow = await readIdbKlineCache(key, idbTtl)
      if (idbRow && idbRow.bars && idbRow.bars.length > 0) {
        this._cache.set(key, { timestamp: idbRow.timestamp, bars: idbRow.bars, origin: idbRow.origin || 'idb-cache' })
        if (!isPrefetch && this.onDataOriginChange) {
          this.onDataOriginChange(idbRow.origin || 'idb-cache', ticker)
        }
        // Stale-While-Revalidate: if older than fresh TTL, silently refresh in background
        const freshTtl = isDaily ? 180000 : 30000
        if (!isPrefetch && Date.now() - idbRow.timestamp > freshTtl) {
          this.getHistoryKLineData(symbol, period, undefined, undefined, { isPrefetch: true, forceNetwork: true }).catch(() => {})
        }
        return idbRow.bars
      }
    }

    // 2. In-flight request deduplication: nếu đang fetch dở cho cùng mã & khung, dùng lại promise
    if (!from && !to && this._inflight.has(key)) {
      return this._inflight.get(key)
    }

    const fetchPromise = (async () => {
      try {
        let bars = null
        let origin = 'VND / vnstock'

        try {
          const historyBars = await fetchHistory({
            symbol: ticker,
            interval,
            from,
            to,
          })

          if (historyBars && historyBars.length > 0) {
            bars = historyBars.map((bar) => ({
              timestamp: Number(bar.timestamp),
              open: Number(bar.open),
              high: Number(bar.high),
              low: Number(bar.low),
              close: Number(bar.close),
              volume: Number(bar.volume),
            }))
          }
        } catch {
          // Fallback to fetchKLines
        }

        if ((!bars || bars.length === 0) && !from && !to) {
          const minsVal = interval.endsWith('m') ? parseInt(interval, 10) || 1 : 0
          const defaultLookbackDays = interval.endsWith('m')
            ? (minsVal >= 15 && minsVal % 15 === 0 ? 365 : 60)
            : interval.endsWith('H') || interval.endsWith('h')
            ? 365
            : interval.endsWith('W') || interval.endsWith('M')
            ? 3650
            : 1825
          const endMs = to || Date.now()
          const startMs = from || endMs - defaultLookbackDays * 86400000
          const startDate = new Date(startMs).toISOString().slice(0, 10)
          const endDate = new Date(endMs).toISOString().slice(0, 10)

          const res = await fetchKLines({
            symbol: ticker,
            interval,
            startDate,
            endDate,
          })

          origin = res.data_origin || 'unknown'
          bars = (res.data || []).map((bar) => ({
            timestamp: Number(bar.timestamp),
            open: Number(bar.open),
            high: Number(bar.high),
            low: Number(bar.low),
            close: Number(bar.close),
            volume: Number(bar.volume),
          }))
        }

        if (!isPrefetch && this.onDataOriginChange) {
          this.onDataOriginChange(origin, ticker)
        }

        if (bars && bars.length > 0 && !from && !to) {
          this._cache.set(key, {
            timestamp: Date.now(),
            bars,
            origin,
          })
          writeSessionKlineCache(key, bars, origin)
          writeIdbKlineCache(key, bars, origin)
        }

        return bars || []
      } finally {
        this._inflight.delete(key)
      }
    })()

    if (!from && !to) {
      this._inflight.set(key, fetchPromise)
    }

    return fetchPromise
  }

  // Pre-fetch watchlist symbols in the background during idle time
  prefetchSymbols(symbols = [], period) {
    if (!Array.isArray(symbols) || symbols.length === 0) return

    let delay = 100
    for (const sym of symbols) {
      const ticker = (sym || '').toUpperCase().trim()
      if (!ticker) continue
      const key = this.getCacheKey(ticker, period)
      // Bỏ qua nếu đã có sẵn trong cache
      if (this._cache.has(key)) continue

      setTimeout(() => {
        // Chỉ nạp nếu vẫn chưa có
        if (!this._cache.has(key)) {
          this.getHistoryKLineData(ticker, period, undefined, undefined, { isPrefetch: true }).catch(() => {})
        }
      }, delay)

      delay += 120 // Giãn cách 120ms giữa mỗi request để không nghẽn mạng
    }
  }

  subscribe(symbol, period, callback) {
    const interval = mapPeriodToInterval(period)
    const ticker = (symbol?.ticker || symbol || 'VNINDEX').toUpperCase()
    const subKey = `${ticker}_${interval}`

    // Always clear ALL previous subscriptions so timers/sockets don't collide across symbols
    this.unsubscribeAll()

    const handle = { timer: null, ws: null, visHandler: null, closed: false }
    this._subscribers.set(subKey, handle)

    const pollOnce = async () => {
      if (handle.closed || (typeof document !== 'undefined' && document.hidden)) return
      try {
        const latest = await fetchLatest({ symbol: ticker, interval })
        if (latest && callback && this._subscribers.get(subKey) === handle && !handle.closed) {
          callback({
            symbol: ticker,
            timestamp: Number(latest.timestamp),
            open: Number(latest.open),
            high: Number(latest.high),
            low: Number(latest.low),
            close: Number(latest.close),
            volume: Number(latest.volume),
            ref_price: latest.ref_price ? Number(latest.ref_price) : undefined,
            change: latest.change != null ? Number(latest.change) : undefined,
            pct_change: latest.pct_change != null ? Number(latest.pct_change) : undefined,
          })
        }
      } catch {
        // silent polling ignore
      }
    }

    const startPolling = (ms = 2500) => {
      if (handle.timer || handle.closed) return
      handle.timer = setInterval(pollOnce, ms)
    }

    // Direct 0ms Binance WebSocket streaming for Crypto symbols
    const wsTf = isCryptoSymbol(ticker) ? toBinanceWsInterval(interval) : null
    if (wsTf && typeof WebSocket !== 'undefined') {
      try {
        const streamName = `${ticker.toLowerCase()}@kline_${wsTf}`
        const ws = new WebSocket(`wss://stream.binance.com:9443/ws/${streamName}`)
        handle.ws = ws
        ws.onmessage = (ev) => {
          if (handle.closed || this._subscribers.get(subKey) !== handle) return
          try {
            const msg = JSON.parse(ev.data)
            const k = msg?.k
            if (!k) return
            const closeVal = Number(k.c)
            const openVal = Number(k.o)
            const diff = closeVal - openVal
            const pct = openVal > 0 ? (diff / openVal) * 100 : 0
            callback?.({
              symbol: ticker,
              timestamp: Number(k.t),
              open: openVal,
              high: Number(k.h),
              low: Number(k.l),
              close: closeVal,
              volume: Number(k.v),
              ref_price: openVal,
              change: Number(diff.toFixed(4)),
              pct_change: Number(pct.toFixed(2)),
            })
          } catch {}
        }
        ws.onerror = () => {
          if (!handle.closed) startPolling(3000)
        }
        ws.onclose = () => {
          if (!handle.closed && this._subscribers.get(subKey) === handle) {
            startPolling(3000)
          }
        }
      } catch {
        startPolling(2500)
      }
    } else {
      startPolling(2500)
    }

    // Instant refresh when returning to a hidden browser tab
    if (typeof document !== 'undefined') {
      handle.visHandler = () => {
        if (!document.hidden && !handle.closed && !handle.ws) {
          pollOnce()
        }
      }
      document.addEventListener('visibilitychange', handle.visHandler)
    }
  }

  _disposeHandle(handle) {
    if (!handle) return
    handle.closed = true
    if (handle.timer) clearInterval(handle.timer)
    if (handle.ws) {
      try { handle.ws.close() } catch {}
    }
    if (handle.visHandler && typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', handle.visHandler)
    }
  }

  unsubscribe(symbol, period) {
    const interval = mapPeriodToInterval(period)
    const ticker = (symbol?.ticker || symbol || 'VNINDEX').toUpperCase()
    const subKey = `${ticker}_${interval}`
    if (this._subscribers.has(subKey)) {
      this._disposeHandle(this._subscribers.get(subKey))
      this._subscribers.delete(subKey)
    }
  }

  unsubscribeAll() {
    for (const handle of this._subscribers.values()) {
      this._disposeHandle(handle)
    }
    this._subscribers.clear()
  }
}
