/**
 * Persistent storage & smart Vietnamese name suggestion engine
 * for User-Saved Strategy Templates (Screener & Backtest Dock).
 */

const SCREENER_TEMPLATES_KEY = 'vn_saved_screener_templates_v1'
const BACKTEST_TEMPLATES_KEY = 'vn_saved_backtest_templates_v1'
const SCREENER_LAST_SESSION_KEY = 'vn_screener_last_session_v1'

const SHORT_IND_LABELS = {
  SUPERTREND: 'SuperTrend',
  SQUEEZE_MOMENTUM: 'Squeeze',
  WAVETREND: 'WaveTrend',
  CM_MACD_MTF: 'MACD MTF',
  ADX_DI: 'ADX/DI',
  WEIS_WAVE: 'Weis Wave',
  ALPHA_TREND: 'AlphaTrend',
  HULL_SUITE: 'Hull Suite',
  UT_BOT: 'UT Bot',
  HALF_TREND: 'HalfTrend',
  SSL_CHANNEL: 'SSL Channel',
  CONNORS_RSI: 'Connors RSI',
  QQE_MOD: 'QQE Mod',
  WAE: 'WAE',
  ZSCORE: 'Z-Score',
  AD_LINE: 'A/D Line',
  CHAIKIN_OSC: 'Chaikin Osc',
  WILLIAMS_VIX_FIX: 'VixFix',
  STOCH_RSI: 'StochRSI',
  FORCE_INDEX: 'Force Index',
  ELDER_RAY: 'Elder-Ray',
  LINREG_SLOPE: 'LinReg',
  MASS_INDEX: 'Mass Index',
  AC_OSC: 'AC Osc',
  ICHIMOKU: 'Ichimoku',
  KELTNER: 'Keltner',
  DONCHIAN: 'Donchian',
  ALLIGATOR: 'Alligator',
  MCGINLEY: 'McGinley',
  WR: 'Williams %R',
}

const PULLBACK_SET = new Set(['WR', 'CCI', 'CONNORS_RSI', 'ZSCORE', 'STOCH_RSI', 'RSI', 'WILLIAMS_VIX_FIX'])
const FLOW_SET = new Set(['OBV', 'CMF', 'AD_LINE', 'MFI', 'CHAIKIN_OSC', 'KVO', 'WEIS_WAVE', 'EOM'])
const TREND_SET = new Set(['SUPERTREND', 'ALPHA_TREND', 'HULL_SUITE', 'UT_BOT', 'HALF_TREND', 'ICHIMOKU', 'SSL_CHANNEL', 'ALLIGATOR', 'DONCHIAN', 'KELTNER'])

const UNIVERSE_SHORT = {
  VN_MARKET: 'Toàn VN',
  WATCHLIST: 'Watchlist',
  VN_ALL: 'Toàn sàn VN',
  HOSE: 'Toàn sàn HOSE',
  HNX: 'Toàn sàn HNX',
  VN100: 'VN100',
  VN_MARKET: 'Rổ VN Chuẩn',
  VN30: 'VN30',
  HNX30: 'HNX30',
  BANKING: 'Ngân hàng',
  SECURITIES: 'Chứng khoán',
  REAL_ESTATE: 'BĐS',
  TECH_ENERGY: 'CNTT/Dầu khí',
  CRYPTO: 'Crypto Top 50',
  CRYPTO_TOP50: 'Crypto Top 50',
  CRYPTO_TOP100: 'Crypto Top 100',
  CRYPTO_ALL_LIQUID: 'Crypto >$5M',
  US_STOCKS: 'Top Mỹ',
  US_ALL: 'Top Mỹ',
  US_TECH: 'Nasdaq Tech',
  US_BLUECHIP: 'Mỹ Blue-chip',
  US_ETF: 'ETF Mỹ',
  FOREX: 'Forex 45 cặp',
  FOREX_ALL: 'Forex 45 cặp',
  FOREX_28: 'Forex 28 cặp',
  FOREX_MAJORS: 'Forex Majors',
  FOREX_EXOTICS: 'Forex Exotic',
  COMMODITIES: 'Hàng hóa',
  COMMODITIES_ALL: 'Hàng hóa',
  COMMODITIES_METALS_ENERGY: 'Kim loại & Dầu',
  COMMODITIES_AGRI: 'Nông sản',
}

export function formatShortIndicatorName(code) {
  const up = String(code || '').toUpperCase()
  return SHORT_IND_LABELS[up] || up
}

/**
 * Generate 4 context-aware Vietnamese strategy name suggestions from current settings.
 */
export function generateStrategyNameSuggestions({
  indicators = [],
  useMa100 = false,
  exitMode = '',
  interval = '1D',
  universe = '',
  minWinRatePct = 0,
  stopLossPct = null,
  trailingStopPct = null,
} = {}) {
  const clean = (indicators || []).map((x) => String(x || '').toUpperCase()).filter(Boolean)
  const names = clean.map(formatShortIndicatorName)
  const coreCombo =
    names.length === 0
      ? 'Chiến lược tùy chỉnh'
      : names.length <= 3
      ? names.join(' + ')
      : `${names.slice(0, 2).join(' + ')} +${names.length - 2}`

  const hasPullback = clean.some((c) => PULLBACK_SET.has(c)) || exitMode === 'pullback_rebound'
  const hasFlow = clean.some((c) => FLOW_SET.has(c))
  const hasTrend = clean.some((c) => TREND_SET.has(c))

  let stylePrefix = 'Bộ lọc'
  if (hasPullback && hasFlow) stylePrefix = 'Dòng tiền bắt nhịp chỉnh'
  else if (hasPullback) stylePrefix = 'Săn Pullback'
  else if (hasTrend && hasFlow) stylePrefix = 'Bám sóng dòng tiền'
  else if (hasTrend) stylePrefix = 'Gồng sóng xu hướng'
  else if (hasFlow) stylePrefix = 'Tích lũy dòng tiền'

  const tags = []
  if (useMa100) tags.push('MA100')
  if (interval) tags.push(interval)

  const list = []
  // 1. Clean combo + timeframe/MA100
  list.push(tags.length > 0 ? `${coreCombo} (${tags.join(' · ')})` : coreCombo)

  // 2. Style-focused descriptive name
  if (minWinRatePct > 0) {
    list.push(`${stylePrefix} Win≥${minWinRatePct}% · ${names.slice(0, 2).join(' + ') || 'Pro'}`)
  } else if (trailingStopPct && Number(trailingStopPct) > 0) {
    list.push(`${stylePrefix} Trail ${trailingStopPct}% · ${names.slice(0, 2).join(' + ') || 'Pro'}`)
  } else if (stopLossPct && Number(stopLossPct) > 0) {
    list.push(`${stylePrefix} SL ${stopLossPct}% · ${names.slice(0, 2).join(' + ') || 'Pro'}`)
  } else {
    list.push(`${stylePrefix} · ${coreCombo}`)
  }

  // 3. Market / Universe specific suggestion
  if (universe && UNIVERSE_SHORT[universe]) {
    list.push(`Lọc ${UNIVERSE_SHORT[universe]} · ${names.slice(0, 2).join(' + ') || coreCombo}`)
  } else if (useMa100) {
    list.push(`Uptrend MA100 · ${coreCombo}`)
  } else {
    list.push(`Chiến lược ${coreCombo} ${interval || '1D'}`)
  }

  // 4. Short punchy nickname
  if (hasPullback) {
    list.push(`Bắt đáy an toàn (${names.slice(0, 2).join('+') || 'Custom'})`)
  } else if (hasTrend) {
    list.push(`Đánh sóng lớn (${names.slice(0, 2).join('+') || 'Custom'})`)
  } else {
    list.push(`Bộ chỉ báo tủ (${names.slice(0, 2).join('+') || 'Custom'})`)
  }

  // Deduplicate while preserving order
  return Array.from(new Set(list.map((s) => s.trim()).filter(Boolean))).slice(0, 4)
}

function safeRead(key) {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function safeWrite(key, list) {
  try {
    localStorage.setItem(key, JSON.stringify(list))
  } catch {}
}

export function loadSavedScreenerTemplates() {
  return safeRead(SCREENER_TEMPLATES_KEY)
}

export function saveScreenerTemplate(template) {
  const list = loadSavedScreenerTemplates()
  const nameTrim = String(template?.name || '').trim()
  if (!nameTrim) return list
  const entry = {
    ...template,
    id: template.id || `scr_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    name: nameTrim,
    updatedAt: Date.now(),
  }
  // Overwrite if same name (case-insensitive) to keep list tidy
  const existIdx = list.findIndex((x) => String(x.name || '').toLowerCase() === nameTrim.toLowerCase())
  let next
  if (existIdx >= 0) {
    next = [...list]
    next[existIdx] = { ...entry, id: list[existIdx].id }
  } else {
    next = [entry, ...list].slice(0, 24)
  }
  safeWrite(SCREENER_TEMPLATES_KEY, next)
  return next
}

export function deleteScreenerTemplate(id) {
  const next = loadSavedScreenerTemplates().filter((x) => x.id !== id)
  safeWrite(SCREENER_TEMPLATES_KEY, next)
  return next
}

export function renameScreenerTemplate(id, newName) {
  const trimmed = String(newName || '').trim()
  if (!trimmed) return loadSavedScreenerTemplates()
  const next = loadSavedScreenerTemplates().map((x) =>
    x.id === id ? { ...x, name: trimmed, updatedAt: Date.now() } : x
  )
  safeWrite(SCREENER_TEMPLATES_KEY, next)
  return next
}

export function clearAllScreenerTemplates() {
  safeWrite(SCREENER_TEMPLATES_KEY, [])
  return []
}

export function loadLastScreenerSession() {
  try {
    const raw = localStorage.getItem(SCREENER_LAST_SESSION_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || !parsed.data || !Array.isArray(parsed.data.results)) return null
    // Expire automatically after 24 hours so stale sessions don't linger forever
    if (parsed.scannedAt && Date.now() - parsed.scannedAt > 24 * 60 * 60 * 1000) {
      localStorage.removeItem(SCREENER_LAST_SESSION_KEY)
      return null
    }
    return parsed
  } catch {
    return null
  }
}

export function saveLastScreenerSession(session) {
  try {
    if (!session || !session.data) return
    localStorage.setItem(
      SCREENER_LAST_SESSION_KEY,
      JSON.stringify({
        ...session,
        scannedAt: session.scannedAt || Date.now(),
      })
    )
  } catch {}
}

export function clearLastScreenerSession() {
  try {
    localStorage.removeItem(SCREENER_LAST_SESSION_KEY)
  } catch {}
}

export function loadSavedBacktestTemplates() {
  return safeRead(BACKTEST_TEMPLATES_KEY)
}

export function saveBacktestTemplate(template) {
  const list = loadSavedBacktestTemplates()
  const nameTrim = String(template?.name || '').trim()
  if (!nameTrim) return list
  const entry = {
    ...template,
    id: template.id || `bt_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
    name: nameTrim,
    updatedAt: Date.now(),
  }
  const existIdx = list.findIndex((x) => String(x.name || '').toLowerCase() === nameTrim.toLowerCase())
  let next
  if (existIdx >= 0) {
    next = [...list]
    next[existIdx] = { ...entry, id: list[existIdx].id }
  } else {
    next = [entry, ...list].slice(0, 24)
  }
  safeWrite(BACKTEST_TEMPLATES_KEY, next)
  return next
}

export function deleteBacktestTemplate(id) {
  const next = loadSavedBacktestTemplates().filter((x) => x.id !== id)
  safeWrite(BACKTEST_TEMPLATES_KEY, next)
  return next
}
