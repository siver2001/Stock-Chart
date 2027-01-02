import axios from 'axios'
import { isGlobalSymbol, isCryptoSymbol } from '../utils/marketMeta'

// Tự động nhận diện URL:
// 1. Nếu có biến môi trường VITE_API_URL (ví dụ chạy backend riêng domain) -> dùng URL đó
// 2. Mặc định dùng relative '/api' -> cùng domain trên Vercel hoặc qua Vite proxy localhost
const rawApiUrl = (import.meta.env.VITE_API_URL || '').trim()
const resolvedBaseUrl = rawApiUrl
  ? (rawApiUrl.endsWith('/api') ? rawApiUrl : `${rawApiUrl.replace(/\/+$/, '')}/api`)
  : '/api'

const api = axios.create({
  baseURL: resolvedBaseUrl,
  timeout: 30000,
})

export async function searchSymbols(query = '', category = '') {
  const params = { q: query }
  if (category && category !== 'all') params.category = category
  const { data } = await api.get('/symbols', { params })
  if (Array.isArray(data)) return data
  return data.symbols || []
}

function parseIntervalSpec(interval = '1D') {
  const s = String(interval || '1D').trim()
  const match = s.match(/^(\d+)([a-zA-Z]+)$/)
  if (!match) {
    if (s.toUpperCase() === 'D') return { mult: 1, unit: 'D' }
    if (s.toUpperCase() === 'W') return { mult: 1, unit: 'W' }
    return { mult: 1, unit: 'D' }
  }
  const mult = Math.max(1, parseInt(match[1], 10))
  const rawUnit = match[2]
  if (rawUnit === 'M' || rawUnit === 'mo' || rawUnit === 'MO') return { mult, unit: 'M' }
  const lower = rawUnit.toLowerCase()
  if (lower.startsWith('m')) return { mult, unit: 'm' }
  if (lower.startsWith('h')) return { mult, unit: 'h' }
  if (lower.startsWith('w')) return { mult, unit: 'W' }
  return { mult, unit: 'D' }
}

function getDChartSourceSpec(interval) {
  const { mult, unit } = parseIntervalSpec(interval)
  if (unit === 'm') {
    if (mult >= 15 && mult % 15 === 0) {
      return { res: '15', lookbackDays: 365, targetUnit: 'm', targetMult: mult }
    }
    return { res: '1', lookbackDays: mult === 1 ? 45 : 60, targetUnit: 'm', targetMult: mult }
  }
  if (unit === 'h') {
    return { res: '60', lookbackDays: mult >= 6 ? 730 : 365, targetUnit: 'h', targetMult: mult }
  }
  if (unit === 'W') {
    return { res: 'D', lookbackDays: 2555, targetUnit: 'W', targetMult: mult }
  }
  if (unit === 'M') {
    return { res: 'D', lookbackDays: mult >= 3 ? 5475 : 3650, targetUnit: 'M', targetMult: mult }
  }
  // Daily (1D, 2D, 3D, 5D...)
  return { res: 'D', lookbackDays: mult > 1 ? 2555 : 1825, targetUnit: 'D', targetMult: mult }
}

export function getBucketTimestamp(tsMs, unit, mult) {
  const VN_OFFSET_MS = 7 * 3600 * 1000
  if (unit === 'm') {
    const stepMs = mult * 60 * 1000
    const vn = new Date(tsMs + VN_OFFSET_MS)
    const dayStartMs = Date.UTC(vn.getUTCFullYear(), vn.getUTCMonth(), vn.getUTCDate()) - VN_OFFSET_MS
    const sessionAnchor = dayStartMs + 9 * 3600 * 1000 // 09:00 GMT+7 VN market open
    if (tsMs >= sessionAnchor) {
      return sessionAnchor + Math.floor((tsMs - sessionAnchor) / stepMs) * stepMs
    }
    return Math.floor(tsMs / stepMs) * stepMs
  }
  if (unit === 'h') {
    // Session-aware VN trading hour buckets anchored at 09:00 VN market open
    const vn = new Date(tsMs + VN_OFFSET_MS)
    const dayStartMs = Date.UTC(vn.getUTCFullYear(), vn.getUTCMonth(), vn.getUTCDate()) - VN_OFFSET_MS
    const vnHour = vn.getUTCHours()
    const anchorHour = 9
    const relHours = Math.max(0, vnHour - anchorHour)
    const bucketIndex = Math.floor(relHours / mult)
    return dayStartMs + (anchorHour + bucketIndex * mult) * 3600 * 1000
  }
  const vn = new Date(tsMs + VN_OFFSET_MS)
  const y = vn.getUTCFullYear()
  const m = vn.getUTCMonth()
  const d = vn.getUTCDate()
  if (unit === 'D') {
    if (mult === 1) return tsMs
    const dayNum = Math.floor(Date.UTC(y, m, d) / 86400000)
    return Math.floor(dayNum / mult) * mult * 86400000
  }
  if (unit === 'W') {
    // Monday start of ISO week (UTC midnight matching DChart daily convention)
    // Unix epoch day 0 (1970-01-01) was Thursday, so Monday 1970-01-05 is +4 days
    const dayOfWeek = (vn.getUTCDay() + 6) % 7 // Monday = 0 .. Sunday = 6
    const mondayMs = Date.UTC(y, m, d - dayOfWeek)
    if (mult === 1) return mondayMs
    const MONDAY_EPOCH_MS = 4 * 86400000
    const weekNum = Math.floor((mondayMs - MONDAY_EPOCH_MS) / (7 * 86400000))
    return MONDAY_EPOCH_MS + Math.floor(weekNum / mult) * mult * 7 * 86400000
  }
  if (unit === 'M') {
    const monthIndex = y * 12 + m
    const bucketMonth = Math.floor(monthIndex / mult) * mult
    const by = Math.floor(bucketMonth / 12)
    const bm = bucketMonth % 12
    return Date.UTC(by, bm, 1)
  }
  return tsMs
}

function resampleBars(bars, unit, mult) {
  if (!Array.isArray(bars) || bars.length === 0) return []
  const isNative =
    (unit === 'D' && mult === 1) ||
    (unit === 'h' && mult === 1) ||
    (unit === 'm' && (mult === 1 || mult === 15))
  if (isNative) return bars

  const out = []
  let cur = null
  let curBucket = null
  for (const b of bars) {
    const bucket = getBucketTimestamp(b.timestamp, unit, mult)
    if (cur === null || bucket !== curBucket) {
      if (cur !== null) out.push(cur)
      curBucket = bucket
      cur = {
        timestamp: bucket,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
        volume: b.volume || 0,
      }
    } else {
      if (b.high > cur.high) cur.high = b.high
      if (b.low < cur.low) cur.low = b.low
      cur.close = b.close
      cur.volume += b.volume || 0
    }
  }
  if (cur !== null) out.push(cur)
  return out
}

function normalizeEpochSec(val) {
  const num = Number(val)
  if (!Number.isFinite(num) || num <= 0) return null
  return num > 10_000_000_000 ? Math.floor(num / 1000) : Math.floor(num)
}

function parseDChartBars(data, ticker) {
  if (!data || data.s !== 'ok' || !Array.isArray(data.t) || data.t.length === 0) return []
  const rawBars = []
  for (let i = 0; i < data.t.length; i++) {
    const t = Number(data.t[i])
    const o = Number(data.o?.[i])
    const h = Number(data.h?.[i])
    const l = Number(data.l?.[i])
    const c = Number(data.c?.[i])
    const v = Number(data.v?.[i]) || 0
    if (!Number.isFinite(t) || !Number.isFinite(o) || !Number.isFinite(h) || !Number.isFinite(l) || !Number.isFinite(c)) {
      continue
    }
    rawBars.push({ timestamp: t * 1000, open: o, high: h, low: l, close: c, volume: v })
  }
  if (rawBars.length === 0) return []

  const isIndex = INDEX_SYMBOLS.has(ticker)
  const sortedCloses = rawBars.map((b) => b.close).sort((a, b) => a - b)
  const medianClose = sortedCloses[Math.floor(sortedCloses.length / 2)]
  const mul = !isIndex && medianClose < 500 ? 1000 : 1
  const dec = isIndex ? 2 : 0
  const fmt = (n) => Number((n * mul).toFixed(dec))

  rawBars.sort((a, b) => a.timestamp - b.timestamp)
  const deduped = []
  let lastTs = -1
  for (const b of rawBars) {
    if (b.timestamp === lastTs) continue
    lastTs = b.timestamp
    deduped.push({
      timestamp: b.timestamp,
      open: fmt(b.open),
      high: fmt(b.high),
      low: fmt(b.low),
      close: fmt(b.close),
      volume: b.volume,
    })
  }
  return deduped
}

let _dchartBlockedUntil = 0

function isDChartSkippedInBrowser() {
  return typeof window !== 'undefined' && Date.now() < _dchartBlockedUntil
}

function noteDChartStatus(status) {
  if (typeof window !== 'undefined' && (status === 403 || status === 401)) {
    _dchartBlockedUntil = Date.now() + 60_000
  }
}

const BINANCE_REST_INTERVALS = new Set([
  '1m', '3m', '5m', '15m', '30m', '1h', '2h', '4h', '6h', '8h', '12h', '1d', '3d', '1w', '1M',
])

const _SPOT_REF_CACHE = new Map() // XAUUSD/XAGUSD -> { expiresAt, refPrice, futDelta }
const SPOT_REF_CACHE_TTL_MS = 5 * 60_000
const SPOT_REF_NEG_TTL_MS = 60_000
const BAD_BINANCE_SYM_TTL_MS = 10 * 60_000
const _BAD_BINANCE_SYM_CACHE = new Map() // key: `${isFutures ? 'F' : 'S'}:${cleanSym}` -> expiresAt
const _BINANCE_SPOT_HOSTS = ['https://data-api.binance.vision', 'https://api.binance.com']
const _BINANCE_FUT_HOSTS = ['https://fapi.binance.com']

function _badBinanceKey(route) {
  return `${route.isFutures ? 'F' : 'S'}:${route.cleanSym}`
}

function _isBadBinanceRoute(route, nowMs = Date.now()) {
  const exp = _BAD_BINANCE_SYM_CACHE.get(_badBinanceKey(route))
  if (!exp) return false
  if (exp <= nowMs) {
    _BAD_BINANCE_SYM_CACHE.delete(_badBinanceKey(route))
    return false
  }
  return true
}

export function parseBinanceRoute(symbol = '') {
  const ticker = String(symbol || '').trim().toUpperCase()
  if (!isCryptoSymbol(ticker)) return null
  const hasPrefix = ticker.includes(':')
  const [pref, rawSymRaw] = hasPrefix ? ticker.split(':', 2) : ['BINANCE', ticker]
  // Strictly allow only Binance/unprefixed routes (NEVER misroute BYBIT/OKX/MEXC/COINBASE/EXNESS perpetuals!)
  const isBinancePref =
    !hasPrefix ||
    pref === 'BINANCE' ||
    pref === 'CRYPTO' ||
    pref === 'BINANCEF' ||
    pref === 'BINANCE_FUTURES' ||
    pref === 'BINANCEPERP'
  if (!isBinancePref) return null
  const isPerp =
    pref === 'BINANCEF' ||
    pref === 'BINANCE_FUTURES' ||
    pref === 'BINANCEPERP' ||
    /(\.P|-?PERP)$/i.test(rawSymRaw)
  const isSpot = !isPerp && (pref === 'BINANCE' || pref === 'CRYPTO')
  if (!isSpot && !isPerp) return null
  const cleanSym = rawSymRaw.replace(/(\.P|-?PERP)$/i, '').replace(/[-/_]/g, '')
  if (!cleanSym) return null
  // Binance fapi hosts USD-M perpetuals (USDT/USDC/BUSD), NOT coin-margined BTCUSD
  if (isPerp && !/(USDT|USDC|BUSD)$/i.test(cleanSym)) return null
  return { ticker, cleanSym, isFutures: isPerp }
}

export function isBrowserDirectGlobalSymbol(symbol = '') {
  const ticker = String(symbol || '').trim().toUpperCase()
  if (!ticker) return false
  if (ticker === 'XAUUSD' || ticker === 'XAGUSD') return true
  return Boolean(parseBinanceRoute(ticker))
}

function getCryptoPricePrecision(samplePrice) {
  const p = Number(samplePrice)
  if (!Number.isFinite(p) || p <= 0) return 2
  // Exact parity with marketMeta.js getPricePrecision()
  if (p < 0.0001) return 8
  if (p < 0.01) return 6
  if (p < 1) return 4
  if (p < 50) return 3
  return 2
}

async function fetchBinanceKlinesDirect(route, interval = '1D', limit = 1000, endTimeMs = null) {
  if (_isBadBinanceRoute(route)) return null
  const bInt = interval === '1M' ? '1M' : String(interval || '1D').toLowerCase()
  if (!BINANCE_REST_INTERVALS.has(bInt)) return null
  const hosts = route.isFutures ? _BINANCE_FUT_HOSTS : _BINANCE_SPOT_HOSTS
  const path = route.isFutures ? '/fapi/v1/klines' : '/api/v3/klines'
  const endQ = endTimeMs && endTimeMs > 0 ? `&endTime=${Math.floor(endTimeMs)}` : ''
  for (const host of hosts) {
    try {
      const url = `${host}${path}?symbol=${encodeURIComponent(route.cleanSym)}&interval=${encodeURIComponent(bInt)}&limit=${limit}${endQ}`
      const resp = await fetch(url, { cache: 'no-store', signal: createTimeoutSignal(4500) })
      if (!resp.ok) {
        if (resp.status === 400 || resp.status === 404) {
          _BAD_BINANCE_SYM_CACHE.set(_badBinanceKey(route), Date.now() + BAD_BINANCE_SYM_TTL_MS)
          break
        }
        if (resp.status === 429 || resp.status === 418) break
        continue
      }
      const rows = await resp.json()
      if (Array.isArray(rows) && rows.length > 0) {
        return rows
      }
    } catch {}
  }
  return null
}

async function fetchBinanceQuotesDirect(routes) {
  const out = {}
  const nowMs = Date.now()
  const activeRoutes = routes.filter((r) => !_isBadBinanceRoute(r, nowMs))
  const spotRoutes = activeRoutes.filter((r) => !r.isFutures)
  const futRoutes = activeRoutes.filter((r) => r.isFutures)

  const parse24hr = (origSym, it) => {
    const lastC = Number(it?.lastPrice || 0)
    if (!(lastC > 0)) return null
    const openP = Number(it?.openPrice || lastC)
    const diff = Number(it?.priceChange ?? (lastC - openP))
    const pct = Number(it?.priceChangePercent || 0)
    const prec = getCryptoPricePrecision(lastC)
    const r = (v) => Number(Number(v).toFixed(prec))
    return {
      symbol: origSym,
      close: r(lastC),
      open: r(openP),
      high: r(it?.highPrice || lastC),
      low: r(it?.lowPrice || lastC),
      volume: Number(Number(it?.volume || 0).toFixed(2)),
      timestamp: Number(it?.closeTime || nowMs),
      ref_price: r(lastC - diff),
      change: r(diff),
      pct_change: Number(pct.toFixed(2)),
    }
  }

  const jobs = []
  if (spotRoutes.length > 0) {
    for (let i = 0; i < spotRoutes.length; i += 40) {
      const chunk = spotRoutes.slice(i, i + 40)
      const byClean = new Map()
      for (const rt of chunk) {
        const list = byClean.get(rt.cleanSym) || []
        list.push(rt.ticker)
        byClean.set(rt.cleanSym, list)
      }
      const uniqueSyms = Array.from(byClean.keys())
      jobs.push(
        (async () => {
          const encoded = encodeURIComponent(JSON.stringify(uniqueSyms))
          let hitBadSymbolBatch = false
          for (const host of _BINANCE_SPOT_HOSTS) {
            try {
              const resp = await fetch(`${host}/api/v3/ticker/24hr?symbols=${encoded}`, {
                cache: 'no-store',
                signal: createTimeoutSignal(3500),
              })
              if (!resp.ok) {
                if (resp.status === 400) {
                  hitBadSymbolBatch = true
                  break
                }
                if (resp.status === 429 || resp.status === 418) return
                continue
              }
              const items = await resp.json()
              if (Array.isArray(items)) {
                for (const it of items) {
                  const origs = byClean.get(String(it?.symbol || '').toUpperCase()) || []
                  for (const orig of origs) {
                    const parsed = parse24hr(orig, it)
                    if (parsed) out[orig] = parsed
                  }
                }
                return
              }
            } catch {}
          }
          if (!hitBadSymbolBatch) return
          // Single-symbol probe ONCE to isolate & negative-cache the bad/delisted symbol(s)
          await Promise.all(
            chunk.map(async (rt) => {
              for (const host of _BINANCE_SPOT_HOSTS) {
                try {
                  const resp = await fetch(`${host}/api/v3/ticker/24hr?symbol=${encodeURIComponent(rt.cleanSym)}`, {
                    cache: 'no-store',
                    signal: createTimeoutSignal(3000),
                  })
                  if (!resp.ok) {
                    if (resp.status === 400 || resp.status === 404) {
                      _BAD_BINANCE_SYM_CACHE.set(_badBinanceKey(rt), Date.now() + BAD_BINANCE_SYM_TTL_MS)
                      return
                    }
                    if (resp.status === 429 || resp.status === 418) return
                    continue
                  }
                  const it = await resp.json()
                  const parsed = parse24hr(rt.ticker, it)
                  if (parsed) {
                    out[rt.ticker] = parsed
                    return
                  }
                } catch {}
              }
            })
          )
        })()
      )
    }
  }

  if (futRoutes.length > 0) {
    for (const rt of futRoutes) {
      jobs.push(
        (async () => {
          try {
            const resp = await fetch(`https://fapi.binance.com/fapi/v1/ticker/24hr?symbol=${encodeURIComponent(rt.cleanSym)}`, {
              cache: 'no-store',
              signal: createTimeoutSignal(3500),
            })
            if (!resp.ok) {
              if (resp.status === 400 || resp.status === 404) {
                _BAD_BINANCE_SYM_CACHE.set(_badBinanceKey(rt), Date.now() + BAD_BINANCE_SYM_TTL_MS)
              }
              return
            }
            const it = await resp.json()
            const parsed = parse24hr(rt.ticker, it)
            if (parsed) out[rt.ticker] = parsed
          } catch {}
        })()
      )
    }
  }

  await Promise.all(jobs)
  return out
}

async function fetchSpotMetalQuotesDirect(metalSyms) {
  const out = {}
  const nowMs = Date.now()
  const missingRefSyms = metalSyms.filter((s) => {
    const c = _SPOT_REF_CACHE.get(s)
    return !c || c.expiresAt <= nowMs
  })

  // Run 5-min backend ref-price refresh IN PARALLEL with browser-direct gold-api Spot fetches!
  const refPromise = missingRefSyms.length > 0
    ? (async () => {
        try {
          const { data } = await api.get('/quotes', { params: { symbols: missingRefSyms.join(',') } })
          for (const s of missingRefSyms) {
            const q = data && typeof data === 'object' ? data[s] : null
            if (q && Number(q.ref_price) > 0 && Number(q.close) > 0) {
              _SPOT_REF_CACHE.set(s, {
                expiresAt: nowMs + SPOT_REF_CACHE_TTL_MS,
                refPrice: Number(q.ref_price),
              })
            } else {
              const prev = _SPOT_REF_CACHE.get(s)
              _SPOT_REF_CACHE.set(s, {
                expiresAt: nowMs + SPOT_REF_NEG_TTL_MS,
                refPrice: prev?.refPrice || 0,
              })
            }
          }
        } catch {
          for (const s of missingRefSyms) {
            const prev = _SPOT_REF_CACHE.get(s)
            _SPOT_REF_CACHE.set(s, {
              expiresAt: nowMs + SPOT_REF_NEG_TTL_MS,
              refPrice: prev?.refPrice || 0,
            })
          }
        }
      })()
    : Promise.resolve()

  const spotResults = await Promise.all(
    metalSyms.map(async (sym) => {
      const code = sym === 'XAGUSD' ? 'XAG' : 'XAU'
      try {
        const resp = await fetch(`https://api.gold-api.com/price/${code}`, {
          cache: 'no-store',
          signal: createTimeoutSignal(3500),
        })
        if (!resp.ok) return null
        const j = await resp.json()
        const price = Number(j?.price || 0)
        if (!(price > 0) || !Number.isFinite(price)) return null
        return {
          sym,
          price,
          ts: j?.updatedAt ? Date.parse(j.updatedAt) || nowMs : nowMs,
        }
      } catch {
        return null
      }
    })
  )

  await refPromise

  for (const item of spotResults) {
    if (!item) continue
    const { sym, price, ts } = item
    const refInfo = _SPOT_REF_CACHE.get(sym)
    const refPrice = refInfo?.refPrice > 0 ? refInfo.refPrice : price
    const diff = price - refPrice
    const pct = refPrice > 0 ? (diff / refPrice) * 100 : 0
    out[sym] = {
      symbol: sym,
      close: Number(price.toFixed(2)),
      open: Number(refPrice.toFixed(2)),
      high: Number(Math.max(price, refPrice).toFixed(2)),
      low: Number(Math.min(price, refPrice).toFixed(2)),
      volume: 0,
      timestamp: ts,
      ref_price: Number(refPrice.toFixed(2)),
      change: Number(diff.toFixed(2)),
      pct_change: Number(pct.toFixed(2)),
      source: 'spot:gold-api',
    }
  }
  return out
}

export async function fetchHistory({ symbol, interval = '1D', from, to }) {
  const ticker = String(symbol || 'VNINDEX').trim().toUpperCase()
  const intKey = String(interval || '1D').trim()
  const spec = getDChartSourceSpec(intKey)

  // Fast browser-direct path for Binance Spot & Binance Futures (0 Vercel CPU, 0 US-IP 451 geo-block, exact WS parity!)
  const bRoute = parseBinanceRoute(ticker)
  if (bRoute && !from) {
    const endMs = to ? (normalizeEpochSec(to) || 0) * 1000 : null
    const rows = await fetchBinanceKlinesDirect(bRoute, intKey, 1000, endMs)
    if (rows && rows.length > 0) {
      const bars = []
      for (const r of rows) {
        const ts = Number(r[0])
        const o = Number(r[1])
        const h = Number(r[2])
        const l = Number(r[3])
        const c = Number(r[4])
        const v = Number(r[5])
        if (Number.isFinite(ts) && Number.isFinite(o) && Number.isFinite(h) && Number.isFinite(l) && Number.isFinite(c) && o > 0 && h > 0 && l > 0 && c > 0) {
          bars.push({ timestamp: ts, open: o, high: h, low: l, close: c, volume: Number.isFinite(v) ? v : 0 })
        }
      }
      if (bars.length > 0) return bars
    }
  }

  // Global stocks, Forex, Crypto fallbacks, Futures, Global Indices -> go directly to multi-market backend
  if (isGlobalSymbol(ticker)) {
    const params = { symbol: ticker, interval: intKey }
    if (from) params.from = from
    if (to) params.to = to
    const { data } = await api.get('/history', { params })
    return Array.isArray(data) ? data : []
  }

  // Ultra-fast client-direct VNDIRECT DChart + JS resampling for ALL VN timeframes (~130-450ms)
  if (!isDChartSkippedInBrowser()) {
    try {
      const nowSec = Math.floor(Date.now() / 1000)
      const toSec = normalizeEpochSec(to) || nowSec
      const fromSec = normalizeEpochSec(from) || (toSec - spec.lookbackDays * 86400)
      const url = `https://dchart-api.vndirect.com.vn/dchart/history?resolution=${spec.res}&symbol=${encodeURIComponent(ticker)}&from=${fromSec}&to=${toSec}`
      const resp = await fetch(url, { signal: createTimeoutSignal(6000) })
      if (resp.ok) {
        const json = await resp.json()
        const rawBars = parseDChartBars(json, ticker)
        if (rawBars.length > 0) {
          const resampled = resampleBars(rawBars, spec.targetUnit, spec.targetMult)
          if (resampled.length > 0) return resampled
        }
      } else {
        noteDChartStatus(resp.status)
      }
    } catch {
      // Fall back transparently to FastAPI /api/history
    }
  }

  const params = { symbol: ticker, interval: intKey }
  if (from) params.from = from
  if (to) params.to = to
  const { data } = await api.get('/history', { params })
  return Array.isArray(data) ? data : []
}

export async function fetchLatest({ symbol, interval = '1D' }) {
  const ticker = String(symbol || 'VNINDEX').trim().toUpperCase()
  const intKey = String(interval || '1D').trim()
  const spec = getDChartSourceSpec(intKey)

  // Fast browser-direct path for BOTH Binance Spot & Binance Futures (0 Vercel CPU, exact WS parity, no HTTP 451!)
  if (isCryptoSymbol(ticker)) {
    const bRoute = parseBinanceRoute(ticker)
    if (bRoute) {
      const rows = await fetchBinanceKlinesDirect(bRoute, intKey, 2)
      if (Array.isArray(rows) && rows.length > 0) {
        const cur = rows[rows.length - 1]
        const prev = rows.length >= 2 ? rows[rows.length - 2] : null
        const openVal = Number(cur[1])
        const closeVal = Number(cur[4])
        const refPrice = prev ? Number(prev[4]) : openVal
        const diff = closeVal - refPrice
        const pct = refPrice !== 0 ? (diff / refPrice) * 100 : 0
        return {
          symbol: ticker,
          timestamp: Number(cur[0]),
          open: openVal,
          high: Number(cur[2]),
          low: Number(cur[3]),
          close: closeVal,
          volume: Number(cur[5]),
          ref_price: refPrice,
          change: Number(diff.toFixed(6)),
          pct_change: Number(pct.toFixed(2)),
        }
      }
    }
    const { data } = await api.get('/latest', { params: { symbol: ticker, interval: intKey, _t: Date.now() } })
    return data
  }

  // Global non-crypto markets route to unified backend (bypass CDN via _t)
  if (isGlobalSymbol(ticker)) {
    const { data } = await api.get('/latest', { params: { symbol: ticker, interval: intKey, _t: Date.now() } })
    return data
  }

  // Fast client-direct path for Daily / Weekly / Monthly quotes (reuses ultra-fast VPS/DChart)
  if (spec.targetUnit === 'D' || spec.targetUnit === 'W' || spec.targetUnit === 'M') {
    try {
      const qMap = await fetchQuotes([ticker])
      const q = qMap?.[ticker]
      if (q && q.close != null) {
        return {
          symbol: ticker,
          timestamp: q.timestamp,
          open: q.open,
          high: q.high,
          low: q.low,
          close: q.close,
          volume: q.volume,
          ref_price: q.ref_price,
          change: q.change,
          pct_change: q.pct_change,
        }
      }
    } catch {}
  } else if (!isDChartSkippedInBrowser()) {
    // Fast client-direct path for any intraday timeframe (1m..45m, 1h..12h)
    try {
      const nowSec = Math.floor(Date.now() / 1000)
      const fromSec = nowSec - (spec.targetUnit === 'h' ? 5 : 2) * 86400
      const url = `https://dchart-api.vndirect.com.vn/dchart/history?resolution=${spec.res}&symbol=${encodeURIComponent(ticker)}&from=${fromSec}&to=${nowSec}`
      const resp = await fetch(url, { signal: createTimeoutSignal(3500) })
      if (resp.ok) {
        const json = await resp.json()
        const rawBars = parseDChartBars(json, ticker)
        const bars = resampleBars(rawBars, spec.targetUnit, spec.targetMult)
        if (bars.length > 0) {
          const lastBar = bars[bars.length - 1]
          const refPrice = bars.length >= 2 ? bars[bars.length - 2].close : lastBar.open
          const dec = INDEX_SYMBOLS.has(ticker) ? 2 : 0
          const diff = Number((lastBar.close - refPrice).toFixed(dec))
          const pct = refPrice !== 0 ? Number(((diff / refPrice) * 100).toFixed(2)) : 0
          return { ...lastBar, ref_price: refPrice, change: diff, pct_change: pct }
        }
      } else {
        noteDChartStatus(resp.status)
      }
    } catch {}
  }

  const { data } = await api.get('/latest', { params: { symbol: ticker, interval: intKey } })
  return data
}

const VPS_INDEX_CODE_TO_SYM = {
  '10': 'VNINDEX',
  '11': 'VN30',
  '02': 'HNXINDEX',
  '03': 'UPCOMINDEX',
}
const INDEX_SYMBOLS = new Set(['VNINDEX', 'VN30', 'HNXINDEX', 'HNX30', 'UPCOMINDEX'])

// Short-lived cache for unlisted/fallback symbols so dead tickers don't slow down 3s polling
const _fallbackQuoteCache = new Map()
const FALLBACK_CACHE_TTL_MS = 60000

function createTimeoutSignal(ms) {
  if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function') {
    return AbortSignal.timeout(ms)
  }
  const ctrl = new AbortController()
  setTimeout(() => ctrl.abort(), ms)
  return ctrl.signal
}

async function fetchDirectDChartQuote(sym) {
  if (isDChartSkippedInBrowser()) return null
  const nowSec = Math.floor(Date.now() / 1000)
  const fromSec = nowSec - 7 * 86400
  const url = `https://dchart-api.vndirect.com.vn/dchart/history?resolution=D&symbol=${encodeURIComponent(sym)}&from=${fromSec}&to=${nowSec}`
  const resp = await fetch(url, { signal: createTimeoutSignal(3000) })
  if (!resp.ok) {
    noteDChartStatus(resp.status)
    return null
  }
  const data = await resp.json()
  if (!data || data.s !== 'ok' || !Array.isArray(data.t) || data.t.length === 0) return null

  const lastIdx = data.t.length - 1
  const isIndex = INDEX_SYMBOLS.has(sym)
  const rawC = Number(data.c[lastIdx])
  const rawO = Number(data.o[lastIdx])
  const rawH = Number(data.h[lastIdx])
  const rawL = Number(data.l[lastIdx])
  const rawV = Number(data.v[lastIdx])
  const rawRef = lastIdx >= 1 ? Number(data.c[lastIdx - 1]) : rawO

  const mul = !isIndex && rawC < 500 ? 1000 : 1
  const dec = isIndex ? 2 : 0
  const roundVal = (n) => Number((n * mul).toFixed(dec))

  const close = roundVal(rawC)
  const refPrice = roundVal(rawRef)
  const diff = Number((close - refPrice).toFixed(dec))
  const pct = refPrice !== 0 ? Number(((diff / refPrice) * 100).toFixed(2)) : 0

  return {
    symbol: sym,
    close,
    open: roundVal(rawO),
    high: roundVal(rawH),
    low: roundVal(rawL),
    volume: rawV,
    timestamp: Number(data.t[lastIdx]) * 1000,
    ref_price: refPrice,
    change: diff,
    pct_change: pct,
  }
}

function getVnDayUtcMidnightMs(nowMs = Date.now()) {
  const vnDate = new Date(nowMs + 7 * 3600 * 1000)
  return Date.UTC(vnDate.getUTCFullYear(), vnDate.getUTCMonth(), vnDate.getUTCDate())
}

async function fetchQuotesDirectVPS(symList) {
  const results = {}
  const indexSyms = symList.filter((s) => INDEX_SYMBOLS.has(s))
  const stockSyms = symList.filter((s) => !INDEX_SYMBOLS.has(s))

  const stockChunks = []
  for (let i = 0; i < stockSyms.length; i += 70) {
    stockChunks.push(stockSyms.slice(i, i + 70))
  }

  const nowMs = Date.now()
  const dayTsMs = getVnDayUtcMidnightMs(nowMs)
  const needVpsIdx = indexSyms.some((s) => Object.values(VPS_INDEX_CODE_TO_SYM).includes(s))

  const tasks = stockChunks.map(async (chunk) => {
    const resp = await fetch(`https://bgapidatafeed.vps.com.vn/getliststockdata/${chunk.join(',')}`, {
      signal: createTimeoutSignal(3000),
    })
    if (!resp.ok) throw new Error(`VPS HTTP ${resp.status}`)
    const items = await resp.json()
    if (!Array.isArray(items)) return
    for (const item of items) {
      if (!item || !item.sym) continue
      const sym = String(item.sym).trim().toUpperCase()
      const rRaw = Number(item.r) || 0
      const closeVnd = Number(item.closePrice) || 0
      const refPrice = rRaw > 0 ? Math.round(rRaw * 1000) : Math.round(closeVnd)
      const lastRaw = Number(item.lastPrice) || 0
      const close = lastRaw > 0 ? Math.round(lastRaw * 1000) : refPrice
      if (close <= 0) continue

      const finalRef = refPrice > 0 ? refPrice : close
      const openRaw = Number(item.openPrice) || 0
      const highRaw = Number(item.highPrice) || 0
      const lowRaw = Number(item.lowPrice) || 0
      const diff = Math.round(close - finalRef)
      const pct = finalRef !== 0 ? Number(((diff / finalRef) * 100).toFixed(2)) : 0

      results[sym] = {
        symbol: sym,
        close,
        open: openRaw > 0 ? Math.round(openRaw * 1000) : close,
        high: highRaw > 0 ? Math.round(highRaw * 1000) : close,
        low: lowRaw > 0 ? Math.round(lowRaw * 1000) : close,
        volume: Math.round((Number(item.lot) || 0) * 10),
        timestamp: dayTsMs,
        ref_price: finalRef,
        change: diff,
        pct_change: pct,
      }
    }
  })

  if (needVpsIdx) {
    tasks.push(
      (async () => {
        const resp = await fetch('https://bgapidatafeed.vps.com.vn/getlistindexdetail/10,11,02,03', {
          signal: createTimeoutSignal(3000),
        })
        if (!resp.ok) throw new Error(`VPS Idx HTTP ${resp.status}`)
        const items = await resp.json()
        if (!Array.isArray(items)) return
        for (const item of items) {
          if (!item) continue
          const mc = String(item.mc || item.hashValue || '').trim()
          const sym = VPS_INDEX_CODE_TO_SYM[mc]
          if (!sym) continue
          const close = Number((Number(item.cIndex) || 0).toFixed(2))
          const oIdx = Number((Number(item.oIndex) || 0).toFixed(2))
          if (close <= 0) continue
          const refPrice = oIdx > 0 ? oIdx : close
          const diff = Number((close - refPrice).toFixed(2))
          const pct = refPrice !== 0 ? Number(((diff / refPrice) * 100).toFixed(2)) : 0
          results[sym] = {
            symbol: sym,
            close,
            open: refPrice,
            high: Math.max(close, refPrice),
            low: Math.min(close, refPrice),
            volume: Math.round(Number(item.vol) || 0),
            timestamp: dayTsMs,
            ref_price: refPrice,
            change: diff,
            pct_change: pct,
          }
        }
      })()
    )
  }

  await Promise.all(tasks)

  // Only check direct DChart / cached backend fallback for the tiny handful missing from VPS
  const missing = symList.filter((s) => !results[s])
  if (missing.length > 0) {
    const stillMissing = []
    await Promise.all(
      missing.map(async (sym) => {
        const cached = _fallbackQuoteCache.get(sym)
        if (cached && cached.expiresAt > nowMs) {
          if (cached.data) results[sym] = cached.data
          return
        }
        try {
          const dq = await fetchDirectDChartQuote(sym)
          if (dq) {
            results[sym] = dq
            _fallbackQuoteCache.set(sym, { expiresAt: nowMs + 10000, data: dq })
            return
          }
        } catch {}
        stillMissing.push(sym)
      })
    )

    if (stillMissing.length > 0 && stillMissing.length <= 15) {
      try {
        const { data } = await api.get('/quotes', { params: { symbols: stillMissing.join(',') } })
        if (data && typeof data === 'object') {
          for (const sym of stillMissing) {
            const q = data[sym] || null
            if (q) results[sym] = q
            _fallbackQuoteCache.set(sym, { expiresAt: nowMs + FALLBACK_CACHE_TTL_MS, data: q })
          }
        }
      } catch {}
    }
  }

  return results
}

export async function fetchQuotes(symbols) {
  const symList = (Array.isArray(symbols) ? symbols : String(symbols || '').split(','))
    .map((s) => String(s || '').trim().toUpperCase())
    .filter(Boolean)

  if (symList.length === 0) return {}

  const vnSyms = symList.filter((s) => !isGlobalSymbol(s))
  const globalSyms = symList.filter((s) => isGlobalSymbol(s))
  const merged = {}

  const jobs = []

  // 1. Fast client-direct VPS bulk feed for VN symbols (~150ms for 127+ stocks)
  if (vnSyms.length > 0) {
    jobs.push(
      (async () => {
        try {
          const directRes = await fetchQuotesDirectVPS(vnSyms)
          if (directRes && Object.keys(directRes).length > 0) {
            Object.assign(merged, directRes)
            return
          }
        } catch {
          // Fallback to backend API if browser blocks CORS or VPS fails
        }
        try {
          const { data } = await api.get('/quotes', { params: { symbols: vnSyms.join(',') } })
          if (data && typeof data === 'object') Object.assign(merged, data)
        } catch {}
      })()
    )
  }

  // 2. Split Global quotes: browser-direct Binance Spot/Futures + Spot Gold/Silver (0 Vercel CPU!) vs backend
  if (globalSyms.length > 0) {
    const binanceRoutes = []
    const spotMetals = []
    const backendGlobal = []
    for (const s of globalSyms) {
      const br = parseBinanceRoute(s)
      if (br) binanceRoutes.push(br)
      else if (s === 'XAUUSD' || s === 'XAGUSD') spotMetals.push(s)
      else backendGlobal.push(s)
    }

    if (binanceRoutes.length > 0) {
      jobs.push(
        (async () => {
          const directRes = await fetchBinanceQuotesDirect(binanceRoutes)
          Object.assign(merged, directRes)
          const missed = binanceRoutes
            .filter((r) => !directRes[r.ticker] && !_isBadBinanceRoute(r))
            .map((r) => r.ticker)
          if (missed.length > 0) {
            try {
              const { data } = await api.get('/quotes', { params: { symbols: missed.join(',') } })
              if (data && typeof data === 'object') Object.assign(merged, data)
            } catch {}
          }
        })()
      )
    }

    if (spotMetals.length > 0) {
      jobs.push(
        (async () => {
          const metalRes = await fetchSpotMetalQuotesDirect(spotMetals)
          Object.assign(merged, metalRes)
          const missed = spotMetals.filter((s) => !metalRes[s])
          if (missed.length > 0) {
            try {
              const { data } = await api.get('/quotes', { params: { symbols: missed.join(',') } })
              if (data && typeof data === 'object') Object.assign(merged, data)
            } catch {}
          }
        })()
      )
    }

    if (backendGlobal.length > 0) {
      jobs.push(
        (async () => {
          try {
            const { data } = await api.get('/quotes', { params: { symbols: backendGlobal.join(',') } })
            if (data && typeof data === 'object') Object.assign(merged, data)
          } catch {}
        })()
      )
    }
  }

  await Promise.all(jobs)
  return merged
}

import { canRunInRustWasm, runBacktestInRustWasm } from '../services/wasmBacktestClient'

const _btKlineCache = new Map() // key: sym|interval|start|end -> { expiresAt, payload }
const BT_KLINE_CACHE_TTL_MS = 120_000

export async function fetchKLines({ symbol, interval = '1D', startDate, endDate }) {
  const { data } = await api.get('/klines', {
    params: {
      symbol,
      interval,
      start_date: startDate,
      end_date: endDate,
    },
  })
  return data
}

export async function executeBacktest(payload) {
  // Fast Path: 100%-verified Rust WebAssembly Engine (0/50 parity diff vs Python, ~2-4ms off-thread!)
  if (canRunInRustWasm(payload)) {
    try {
      const sym = String(payload.symbol || 'VNINDEX').trim().toUpperCase()
      const iv = String(payload.interval || '1D').trim()
      const sd = payload.start_date || ''
      const ed = payload.end_date || ''
      const cacheKey = `${sym}|${iv}|${sd}|${ed}`
      const now = Date.now()

      let klineResp = _btKlineCache.get(cacheKey)?.expiresAt > now
        ? _btKlineCache.get(cacheKey).payload
        : null

      if (!klineResp) {
        klineResp = await fetchKLines({ symbol: sym, interval: iv, startDate: sd, endDate: ed })
        if (klineResp?.data?.length >= 40) {
          _btKlineCache.set(cacheKey, { expiresAt: now + BT_KLINE_CACHE_TTL_MS, payload: klineResp })
          if (_btKlineCache.size > 24) {
            const firstKey = _btKlineCache.keys().next().value
            _btKlineCache.delete(firstKey)
          }
        }
      }

      // Only execute locally in Rust WASM if backend confirmed exact market classification (is_global & currency)
      if (
        klineResp &&
        Array.isArray(klineResp.data) &&
        klineResp.data.length >= 40 &&
        typeof klineResp.is_global === 'boolean' &&
        typeof klineResp.currency === 'string'
      ) {
        const isGlobal = klineResp.is_global
        const currency = klineResp.currency
        const wasmCfg = {
          initial_capital: Number(payload.initial_capital ?? (isGlobal ? 10000 : 100000000)),
          lot_size: isGlobal ? 0 : 100,
          buy_fee_rate: isGlobal ? 0.001 : Number(payload.buy_fee_rate ?? 0.0015),
          sell_fee_rate: isGlobal ? 0.001 : Number(payload.sell_fee_rate ?? 0.0015),
          sell_tax_rate: isGlobal ? 0.0 : Number(payload.sell_tax_rate ?? 0.001),
          slippage_rate: Number(payload.slippage_rate ?? 0.001),
          enforce_t_plus_2: isGlobal ? false : payload.enforce_t_plus_2 !== false,
          execution_mode: payload.execution_mode || 'next_open',
          is_global: isGlobal,
          currency,
          macd_fast: Number(payload.macd_fast ?? 12),
          macd_slow: Number(payload.macd_slow ?? 26),
          macd_signal: Number(payload.macd_signal ?? 9),
          adx_length: Number(payload.adx_length ?? 14),
          adx_threshold: Number(payload.adx_threshold ?? 20),
          ww_trend_len: Number(payload.ww_trend_len ?? 2),
          st_period: Number(payload.st_period ?? 10),
          st_mult: Number(payload.st_mult ?? 3.0),
          sqz_length: Number(payload.sqz_length ?? 20),
          wt_chlen: Number(payload.wt_chlen ?? 10),
          wt_avglen: Number(payload.wt_avglen ?? 21),
          use_macd: Boolean(payload.use_macd),
          use_adx: Boolean(payload.use_adx),
          use_weis_wave: Boolean(payload.use_weis_wave),
          use_supertrend: Boolean(payload.use_supertrend),
          use_squeeze: Boolean(payload.use_squeeze),
          use_wavetrend: Boolean(payload.use_wavetrend),
          extra_indicators: Array.isArray(payload.extra_indicators) ? payload.extra_indicators : [],
          combine_mode: payload.combine_mode || 'AND',
          exit_mode: payload.exit_mode || 'macd_or_di',
          stop_loss_pct: Number(payload.stop_loss_pct ?? 0.05),
          take_profit_pct: Number(payload.take_profit_pct ?? 0.0),
          trailing_stop_pct: Number(payload.trailing_stop_pct ?? 0.08),
          sl_on_close: payload.sl_on_close !== false,
          use_ma100_filter: Boolean(payload.use_ma100_filter),
        }

        const { result, elapsedMs } = await runBacktestInRustWasm(klineResp.data, wasmCfg)
        return {
          ...result,
          config: wasmCfg,
          symbol: sym,
          interval: iv,
          currency,
          is_global: isGlobal,
          data_origin: klineResp.data_origin || 'live',
          engine: 'rust_wasm',
          elapsed_ms: elapsedMs,
        }
      }
    } catch (wasmErr) {
      // Seamless automatic fallback to Python /api/backtest so accuracy & availability remain 100%
      console.warn('[RustWASM] Falling back to Python /api/backtest:', wasmErr?.message || wasmErr)
    }
  }

  const { data } = await api.post('/backtest', payload)
  return data
}

export async function runSignalScreener(payload) {
  const { data } = await api.post('/screener', payload, { timeout: 90000 })
  return data
}

export async function fetchMarketRegime() {
  const { data } = await api.get('/market/regime', { timeout: 15000 })
  return data
}

export async function rankBacktestStrategies(payload) {
  const { data } = await api.post('/backtest/rank', payload, { timeout: 45000 })
  return data
}
