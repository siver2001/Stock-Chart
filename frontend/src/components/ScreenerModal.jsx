import React, { useState, useMemo, useEffect } from 'react'
import {
  X,
  Radar,
  Play,
  Sparkles,
  ExternalLink,
  ShieldCheck,
  Plus,
  Check,
  Sliders,
  Search,
  TrendingUp,
  Zap,
  Award,
  BookmarkPlus,
  Star,
  Wand2,
  ChevronDown,
  ChevronUp,
  Pencil,
  Trash2,
  Filter,
  RotateCcw,
  RefreshCw,
} from 'lucide-react'
import { runSignalScreener, fetchMarketRegime } from '../api/stockApi'
import { formatMarketPrice } from '../utils/marketMeta'
import { StockLogo } from './TradingViewWatchlist'
import { AVAILABLE_INDICATORS } from '../data/indicatorsCatalog'
import { TvSelect, TvTimeframePicker } from './TvSelect'
import { makeBackdropCloseProps } from '../utils/modalBackdrop'
import {
  loadSavedScreenerTemplates,
  saveScreenerTemplate,
  deleteScreenerTemplate,
  renameScreenerTemplate,
  clearAllScreenerTemplates,
  loadLastScreenerSession,
  saveLastScreenerSession,
  clearLastScreenerSession,
  generateStrategyNameSuggestions,
  formatShortIndicatorName,
} from '../utils/strategyPresetsStorage'

const NON_TRADABLE = new Set(['VOL', 'VOLUME_PROFILE', 'ADX_DI_BO', 'MACD'])

const ALL_SCREENER_INDICATORS = AVAILABLE_INDICATORS.filter((ind) => !NON_TRADABLE.has(ind.name))
const OVERLAY_IND_COUNT = ALL_SCREENER_INDICATORS.filter((i) => i.isOverlay).length
const SUB_IND_COUNT = ALL_SCREENER_INDICATORS.length - OVERLAY_IND_COUNT

const SCREENER_TIMEFRAME_GROUPS = [
  {
    label: 'Phút (Intraday)',
    items: ['1m', '5m', '15m', '30m', '45m'],
  },
  {
    label: 'Giờ (Swing ngắn)',
    items: ['1h', '2h', '3h', '4h', '6h', '8h', '12h'],
  },
  {
    label: 'Ngày / Tuần / Tháng',
    items: ['1D', '2D', '3D', '1W', '1M'],
  },
]

const MTF_QUICK_TIMEFRAMES = ['5m', '15m', '30m', '1h', '2h', '3h', '4h', '6h', '12h', '1D', '1W', '1M']
const MTF_QUICK_COMBOS = [
  { label: '15m + 1h', list: ['15m', '1h'] },
  { label: '1h + 4h', list: ['1h', '4h'] },
  { label: '4h + 1D', list: ['4h', '1D'] },
  { label: '1h + 4h + 1D', list: ['1h', '4h', '1D'] },
  { label: '1D + 1W', list: ['1D', '1W'] },
]

const MARKET_SUB_UNIVERSES = {
  VN: {
    prefix: 'Sàn / Nhóm VN:',
    items: [
      { id: 'VN_ALL', label: 'Toàn thị trường VN (Động)' },
      { id: 'HOSE', label: 'Toàn sàn HOSE (~400 mã)' },
      { id: 'HNX', label: 'Toàn sàn HNX (~300 mã)' },
      { id: 'VN100', label: 'Rổ VN100 (Live)' },
      { id: 'VN_MARKET', label: 'Rổ Chuẩn VN (152 nhanh)' },
      { id: 'VN30', label: 'VN30' },
      { id: 'HNX30', label: 'HNX30' },
      { id: 'BANKING', label: 'Ngân hàng' },
      { id: 'SECURITIES', label: 'Chứng khoán' },
      { id: 'REAL_ESTATE', label: 'Bất động sản' },
      { id: 'TECH_ENERGY', label: 'CNTT & Dầu khí' },
    ],
  },
  CRYPTO: {
    prefix: 'Rổ Crypto:',
    items: [
      { id: 'CRYPTO_TOP15', label: 'Top 15 Thanh khoản sâu (Bot)' },
      { id: 'CRYPTO_TOP50', label: 'Top 50 Vol 24h (Động)' },
      { id: 'CRYPTO_TOP100', label: 'Top 100 Vol 24h (Động)' },
      { id: 'CRYPTO_ALL_LIQUID', label: 'Toàn bộ USDT > $5M (160)' },
    ],
  },
  US_STOCKS: {
    prefix: 'Rổ Mỹ:',
    items: [
      { id: 'US_EXNESS_104', label: 'Cổ phiếu Mỹ Exness (104 mã · Bot V3.4)' },
      { id: 'US_ALL', label: 'Toàn bộ Top Mỹ (120 mã · gồm ETF)' },
      { id: 'US_TECH', label: 'Nasdaq & Công nghệ (50)' },
      { id: 'US_BLUECHIP', label: 'Blue-chip & Tài chính (55)' },
      { id: 'US_ETF', label: 'Quỹ ETF Mỹ (15)' },
    ],
  },
  FOREX: {
    prefix: 'Rổ Forex & Vàng:',
    items: [
      { id: 'GOLD_METALS', label: 'Vàng & Bạc (XAUUSD · XAGUSD · Bot)' },
      { id: 'FOREX_ALL', label: 'Tất cả Forex (45 cặp)' },
      { id: 'FOREX_28', label: '28 cặp Major & Cross chuẩn' },
      { id: 'FOREX_MAJORS', label: '7 cặp Chính (Majors)' },
      { id: 'FOREX_EXOTICS', label: 'Exotic · Châu Á · Vàng/Bạc' },
    ],
  },
  COMMODITIES: {
    prefix: 'Hàng hóa:',
    items: [
      { id: 'COMMODITIES_ALL', label: 'Tất cả Hàng hóa & HĐTL (22)' },
      { id: 'COMMODITIES_METALS_ENERGY', label: 'Kim loại & Năng lượng (10)' },
      { id: 'COMMODITIES_AGRI', label: 'Nông sản thế giới (7)' },
    ],
  },
}

const UNIVERSE_TO_GROUP = {}
Object.entries(MARKET_SUB_UNIVERSES).forEach(([grp, cfg]) => {
  cfg.items.forEach((it) => {
    UNIVERSE_TO_GROUP[it.id] = grp
  })
})
// Legacy aliases from older saved localStorage sessions
UNIVERSE_TO_GROUP.CRYPTO = 'CRYPTO'
UNIVERSE_TO_GROUP.US_STOCKS = 'US_STOCKS'
UNIVERSE_TO_GROUP.FOREX = 'FOREX'
UNIVERSE_TO_GROUP.COMMODITIES = 'COMMODITIES'
UNIVERSE_TO_GROUP.WATCHLIST = 'WATCHLIST'

const GLOBAL_MARKET_GROUPS = new Set(['CRYPTO', 'US_STOCKS', 'FOREX', 'COMMODITIES'])

const MARKET_PILLS = [
  { id: 'VN', label: 'Cổ phiếu VN', badge: 'Toàn sàn', defaultUniverse: 'VN_ALL' },
  { id: 'CRYPTO', label: 'Crypto', badge: 'Top 50–160', defaultUniverse: 'CRYPTO_TOP50' },
  { id: 'US_STOCKS', label: 'Cổ phiếu Mỹ', badge: '120 mã', defaultUniverse: 'US_ALL' },
  { id: 'FOREX', label: 'Forex', badge: '45 cặp', defaultUniverse: 'FOREX_ALL' },
  { id: 'COMMODITIES', label: 'Hàng hóa', badge: '22 mã', defaultUniverse: 'COMMODITIES_ALL' },
  { id: 'WATCHLIST', label: 'Watchlist', badge: null, defaultUniverse: 'WATCHLIST' },
]

function normalizeLegacyUniverse(u) {
  if (!u) return 'VN_ALL'
  if (u === 'CRYPTO') return 'CRYPTO_TOP50'
  if (u === 'US_STOCKS') return 'US_ALL'
  if (u === 'FOREX') return 'FOREX_ALL'
  if (u === 'COMMODITIES') return 'COMMODITIES_ALL'
  return u
}

// Clean, grouped presets featuring the live V3.4 Full-Stack Pro Bot Champions (TOP 1–4) right at the top
const STRATEGY_PRESETS = [
  // Group 0: Active Siêu Bộ Bot V3.4 Full-Stack Pro Champions (1:1 live Bot Engine signal scan!)
  {
    id: 'bot_gold_4h1d_keltner',
    botStrategyId: 'bot_gold_4h1d_keltner',
    group: 'BOT',
    label: '🏆 TOP 1 Bot V3.4 · Vàng & Bạc (Anti-Chase + DXY Shield)',
    tag: 'WR 67.7% · 2Y +673%',
    desc: 'Khớp 1:1 Bot V3.4 LIVE: 1W+1D Bull + 5CB≥4/5 + CHOP<58 + Anti-Chase≤2.5ATR + BullMR (RSI2<15+CRSI<22+IBS≤0.3) · SHORT BearMR (RSI2>88+IBS≥0.7) · Khiên DXY/TNX 0.6× · BE+PYR1× + Trail 5×@4R · x8 · R2.5%',
    color: '#f59e0b',
    indicators: ['BOLL', 'SAR', 'CM_MACD_MTF', 'WEIS_WAVE', 'TSI', 'CHOP', 'RSI2', 'CONNORS_RSI'],
    defaultMa100: false,
    defaultGoldenCross: false,
    defaultVniRegime: false,
    core5GateWindow: 0,
    defaultInterval: '4h',
    defaultUniverse: 'GOLD_METALS',
    defaultDirection: 'BOTH',
    defaultHtfFilter: '1D',
    defaultAtrSlMult: 2.0,
    defaultAtrTpMult: 0,
    defaultMinMatchPct: 67,
    exitMode: 'atr_only',
  },
  {
    id: 'bot_crypto_1d_supertrend',
    botStrategyId: 'bot_crypto_1d_supertrend',
    group: 'BOT',
    label: '🥈 TOP 2 Bot V3.4 · Crypto 2 Chiều (StepSL + Short TP4R)',
    tag: 'WR 63.1% · PF 4.01 · +129%/n',
    desc: 'Khớp 1:1 Bot V3.4 LIVE (6Y $1,520→$220.9k · 0 Liq): LONG ST+Vol≥1×+KER+Anti-Ext + Blue-Chip MR (RSI2<12, SL2.0×) · SHORT BearEMA20/ST↓ (SL2.0×, TP4R Maker + MFE60%@2.5R, PF 8.89) · Cắt lỗ bậc thang StepSL (+1R→-0.4R) · Fund3D≤0.03%',
    color: '#38bdf8',
    indicators: ['SUPERTREND', 'RSI2'],
    defaultMa100: false,
    defaultGoldenCross: false,
    defaultVniRegime: false,
    core5GateWindow: 0,
    defaultInterval: '1D',
    defaultUniverse: 'CRYPTO_TOP50',
    defaultDirection: 'BOTH',
    defaultHtfFilter: '1W',
    defaultAtrSlMult: 2.0,
    defaultAtrTpMult: 0,
    defaultMinMatchPct: 50,
    exitMode: 'supertrend',
  },
  {
    id: 'us_mega15_1d_rsi2',
    botStrategyId: 'us_mega15_1d_rsi2',
    group: 'BOT',
    label: '🥉 TOP 3 Bot V3.4 · Cổ phiếu Mỹ Exness (ADX≥22 · >High[-1])',
    tag: 'WR 69.7% · PF 2.55 · +43%/n',
    desc: 'Khớp 1:1 Bot V3.4 LIVE (6Y $771→$6.6k, DD -17.6%, lọc 15 ETF Exness): >EMA50 + GC + Đỉnh 52W + SPY↑ + Wilder ADX≥22 + ATR≤5% + RSI2<20 + CRSI<18 + CMF>0 · Thoát chuẩn Larry Williams Close > High[t-1] · x2 · R3%',
    color: '#10b981',
    indicators: ['CMF', 'RSI2', 'CONNORS_RSI', 'ADX_DI'],
    defaultMa100: false,
    defaultGoldenCross: true,
    defaultVniRegime: false,
    core5GateWindow: 0,
    defaultInterval: '1D',
    defaultUniverse: 'US_EXNESS_104',
    defaultDirection: 'LONG',
    defaultAtrSlMult: 2.5,
    defaultAtrTpMult: 0,
    defaultMinMatchPct: 100,
    exitMode: 'sma5_rebound',
  },
  {
    id: 'vn_sniper_1d',
    botStrategyId: 'vn_sniper_1d',
    group: 'BOT',
    label: '🏅 TOP 4 Bot V3.6 · Cổ phiếu VN Bắn Tỉa (BE@+5% + Chandelier 2.0×ATR)',
    tag: 'PF 3.68 · +13.1%/yr · DD -11%',
    desc: 'Khớp 1:1 Bot TOP 4 VN V3.6 (49 mã 6Y · T+2.5 · 0% Margin): VN-Index > MA50 + 5 chỉ báo ≥3/5 (20 phiên) + MA100 + OBV + Z≤-1.5 · Thoát Hòa vốn @+5% (+0.5%) + Chandelier Trail 2.0×ATR (bỏ trần TP +20%, SL -7%) · Tương quan ~0 với 3 trụ quốc tế!',
    color: '#22c55e',
    indicators: ['OBV', 'ZSCORE'],
    defaultMa100: true,
    defaultGoldenCross: false,
    defaultVniRegime: true,
    core5GateWindow: 20,
    defaultInterval: '1D',
    defaultUniverse: 'VN_ALL',
    defaultDirection: 'LONG',
    defaultHtfFilter: '',
    defaultAtrSlMult: 0,
    defaultAtrTpMult: 0,
    defaultMinMatchPct: 100,
    exitMode: 'chandelier_2atr',
  },
  // Group 1: High Win-Rate & Low Drawdown (Sniper VNI Regime, Golden Cross MA50>200, 2-Stage Core 5, Quant RSI2)
  {
    id: 'sniper_gc_vni_obv_zscore',
    group: 'PULLBACK',
    label: 'Siêu Bắn Tỉa: GC + VNI>MA50 + OBV + Z-Score',
    tag: 'Win 90% · PF 7.0',
    desc: 'Offer #1: Golden Cross (Giá>MA200 & MA50>200) + VN-Index > MA50 + dòng tiền OBV + Z-Score quá bán (SL đóng cửa 7%, Max DD 2.1%)',
    color: '#10b981',
    indicators: ['OBV', 'ZSCORE'],
    defaultMa100: false,
    defaultGoldenCross: true,
    defaultVniRegime: true,
    core5GateWindow: 0,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'sniper_vni_core5_obv_zscore',
    group: 'PULLBACK',
    label: 'Bắn Tỉa 5CB: VNI>MA50 + 5CB + OBV + Z-Score',
    tag: 'Win 88% · DD 2%',
    desc: 'Offer #1 (Giữ 5 chỉ báo): VN-Index > MA50 + 5 chỉ báo ≥4/5 (20p) + MA100 + OBV + Z-Score (SL đóng cửa 7%)',
    color: '#059669',
    indicators: ['OBV', 'ZSCORE'],
    defaultMa100: true,
    defaultGoldenCross: false,
    defaultVniRegime: true,
    core5GateWindow: 20,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'gc_core5_obv_zscore',
    group: 'PULLBACK',
    label: 'Golden Cross + 5CB(20p) + OBV + Z-Score',
    tag: 'Win 80% · PF 3.1',
    desc: 'Offer #2 (Giữ 5 chỉ báo): Golden Cross (MA50>200) + 5 chỉ báo ≥4/5 trong 20p + OBV + Z-Score (SL đóng cửa 7%, ổn định 2023–2026)',
    color: '#22c55e',
    indicators: ['OBV', 'ZSCORE'],
    defaultMa100: false,
    defaultGoldenCross: true,
    defaultVniRegime: false,
    core5GateWindow: 20,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'gc_obv_zscore',
    group: 'PULLBACK',
    label: 'Golden Cross + OBV + Z-Score',
    tag: 'Win 79% · Lãi cao',
    desc: 'Offer #2 (Toàn diện nhất): Golden Cross (Giá>MA200 & MA50>200) + OBV + Z-Score — PF 3.32, lãi +5.5%/mã (SL đóng cửa 7%)',
    color: '#14b8a6',
    indicators: ['OBV', 'ZSCORE'],
    defaultMa100: false,
    defaultGoldenCross: true,
    defaultVniRegime: false,
    core5GateWindow: 0,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'gc_cmf_rsi2',
    group: 'PULLBACK',
    label: 'Golden Cross + CMF + RSI(2) < 5',
    tag: 'Quant · DD 6%',
    desc: 'Offer #3 (Nhiều lệnh an toàn): Golden Cross + CMF dương + RSI(2) < 5, chốt nhanh khi giá hồi vượt SMA(5) — PF 1.60, Max DD chỉ 6.1%',
    color: '#34d399',
    indicators: ['CMF', 'RSI2'],
    defaultMa100: false,
    defaultGoldenCross: true,
    defaultVniRegime: false,
    core5GateWindow: 0,
    exitMode: 'sma5_rebound',
  },
  {
    id: 'hybrid_core5_cmf_wr',
    group: 'PULLBACK',
    label: '5 chỉ báo (20p) + CMF + WR',
    tag: 'Lọc kép · Cân bằng',
    desc: 'Lọc kép 2 tầng: 5 chỉ báo (≥4/5 trong 20p) + MA100 + dòng tiền CMF + Williams %R (đủ lệnh, lãi tốt, SL đóng cửa 7%)',
    color: '#2dd4bf',
    indicators: ['CMF', 'WR'],
    defaultMa100: true,
    defaultGoldenCross: false,
    defaultVniRegime: false,
    core5GateWindow: 20,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'pullback_adl_wr',
    group: 'PULLBACK',
    label: 'A/D Line + Williams %R',
    tag: 'An toàn · Dòng tiền',
    desc: 'Tích lũy A/D Line dương kết hợp Williams %R vùng quá bán, SL đóng cửa 7%',
    color: '#38bdf8',
    indicators: ['AD_LINE', 'WR'],
    defaultMa100: true,
    defaultGoldenCross: false,
    defaultVniRegime: false,
    core5GateWindow: 0,
    exitMode: 'pullback_rebound',
  },
  // Group 2: Trend Following & 2-Way Bot Presets (Crypto / Gold 4h+1D & VN Big Wave)
  {
    id: 'bot_crypto_4h1d_2way',
    group: 'TREND',
    label: '⚠️ Crypto 4h+1D Mean-Rev (Tham khảo)',
    tag: 'Biên mỏng · Kém TOP 2',
    desc: 'Bản thử nghiệm khung 4h (OBV + Z-Score ±1.5, phí/nhiễu cao hơn nhiều so với TOP 2 Bot V3.4 1D). Chỉ dùng để đối chiếu.',
    color: '#a855f7',
    indicators: ['OBV', 'ZSCORE'],
    defaultMa100: true,
    defaultGoldenCross: false,
    defaultVniRegime: false,
    core5GateWindow: 0,
    defaultInterval: '4h',
    defaultUniverse: 'CRYPTO_TOP15',
    defaultDirection: 'BOTH',
    defaultHtfFilter: '1D',
    defaultAtrSlMult: 2.5,
    defaultAtrTpMult: 0,
    defaultMinMatchPct: 100,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'user_5_bb_sar_macd_ww_tsi',
    group: 'TREND',
    label: '5 chỉ báo + SuperTrend (Gồng sóng)',
    tag: 'Thoát SuperTrend',
    desc: 'BB + SAR + CM MACD MTF + Weis Wave + TSI + SuperTrend + MA100 — thoát theo SuperTrend đảo chiều để hết bán non',
    color: '#2962ff',
    indicators: ['BOLL', 'SAR', 'CM_MACD_MTF', 'WEIS_WAVE', 'TSI', 'SUPERTREND'],
    defaultMa100: true,
    core5GateWindow: 0,
    defaultMinMatchPct: 67,
    exitMode: 'supertrend',
  },
  {
    id: 'supertrend_pure',
    group: 'TREND',
    label: 'SuperTrend ATR',
    tag: 'Gồng sóng #1',
    desc: 'Hiệu suất lợi nhuận cao nhất trên thị trường VN (PF vượt trội)',
    color: '#089981',
    indicators: ['SUPERTREND'],
    defaultMa100: false,
    exitMode: 'supertrend',
  },
  {
    id: 'ichimoku_pure',
    group: 'TREND',
    label: 'Mây Ichimoku Cloud',
    tag: 'Xu hướng chuẩn',
    desc: 'Giá vượt mây Kumo xác nhận sóng tăng trung hạn',
    color: '#60a5fa',
    indicators: ['ICHIMOKU'],
    defaultMa100: false,
    exitMode: 'selected_bearish',
  },
  {
    id: 'alphatrend_pure',
    group: 'TREND',
    label: 'AlphaTrend [Kivanc]',
    tag: 'Bám trend mượt',
    desc: 'Chỉ báo xu hướng cộng đồng nổi tiếng lọc nhiễu sideway',
    color: '#06b6d4',
    indicators: ['ALPHA_TREND'],
    defaultMa100: false,
    exitMode: 'selected_bearish',
  },
  {
    id: 'st_cmf_ma100',
    group: 'TREND',
    label: 'SuperTrend + CMF',
    tag: 'Trend + Dòng tiền',
    desc: 'Xác nhận đồng thời xu hướng SuperTrend và dòng tiền CMF dương',
    color: '#818cf8',
    indicators: ['SUPERTREND', 'CMF'],
    defaultMa100: true,
    exitMode: 'supertrend',
  },
  {
    id: 'hull_alpha',
    group: 'TREND',
    label: 'Hull Suite + AlphaTrend',
    tag: 'Đa xu hướng',
    desc: 'Kết hợp 2 chỉ báo xu hướng cộng đồng hàng đầu TradingView',
    color: '#fb923c',
    indicators: ['HULL_SUITE', 'ALPHA_TREND'],
    defaultMa100: true,
    exitMode: 'selected_bearish',
  },
  {
    id: 'ut_bot_qqe',
    group: 'TREND',
    label: 'UT Bot + QQE Mod',
    tag: 'Crypto / Forex / Mỹ',
    desc: 'Phản ứng nhanh theo biến động ATR + động lượng QQE',
    color: '#f59e0b',
    indicators: ['UT_BOT', 'QQE_MOD'],
    defaultMa100: false,
    exitMode: 'selected_bearish',
  },
]

const BOT_PRESETS = STRATEGY_PRESETS.filter((p) => p.group === 'BOT')
const PULLBACK_PRESETS = STRATEGY_PRESETS.filter((p) => p.group === 'PULLBACK')
const TREND_PRESETS = STRATEGY_PRESETS.filter((p) => p.group === 'TREND')

function formatScanTime(ts) {
  if (!ts) return ''
  try {
    const d = new Date(ts)
    const hh = String(d.getHours()).padStart(2, '0')
    const mm = String(d.getMinutes()).padStart(2, '0')
    const minsAgo = Math.max(0, Math.floor((Date.now() - ts) / 60000))
    return minsAgo < 1 ? `vừa xong (${hh}:${mm})` : `${hh}:${mm} (${minsAgo}p trước)`
  } catch {
    return ''
  }
}

export default function ScreenerModal({
  isOpen,
  onClose,
  watchlistSymbols = [],
  activeChartIndicators = [],
  onSelectSymbol,
  onApplyTradeSetup,
  onToggleWatchlist,
  embeddedMobile = false,
}) {
  const initialSession = useMemo(() => loadLastScreenerSession(), [])

  const chartTradable = useMemo(() => {
    const out = []
    for (const item of activeChartIndicators || []) {
      const code = (typeof item === 'string' ? item : item?.name || '').toUpperCase()
      if (code && !NON_TRADABLE.has(code) && !out.includes(code)) out.push(code)
    }
    return out
  }, [activeChartIndicators])

  const wlSet = useMemo(
    () => new Set((watchlistSymbols || []).map((s) => String(s || '').toUpperCase())),
    [watchlistSymbols]
  )

  // Panel navigation: 'PRESETS' | 'CUSTOM' | 'SAVED'
  const [strategyTab, setStrategyTab] = useState('PRESETS')
  const [isConfigExpanded, setIsConfigExpanded] = useState(() => !initialSession?.data)
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false)

  // Active scan parameters (restored from last session automatically!)
  const [universe, setUniverse] = useState(() => normalizeLegacyUniverse(initialSession?.universe || 'VN_ALL'))
  const [lastSubByGroup, setLastSubByGroup] = useState(() => {
    const u = normalizeLegacyUniverse(initialSession?.universe || 'VN_ALL')
    const grp = UNIVERSE_TO_GROUP[u] || 'VN'
    return {
      VN: grp === 'VN' ? u : 'VN_ALL',
      CRYPTO: grp === 'CRYPTO' ? u : 'CRYPTO_TOP50',
      US_STOCKS: grp === 'US_STOCKS' ? u : 'US_ALL',
      FOREX: grp === 'FOREX' ? u : 'FOREX_ALL',
      COMMODITIES: grp === 'COMMODITIES' ? u : 'COMMODITIES_ALL',
    }
  })
  const [selectedPresetId, setSelectedPresetId] = useState(
    () => initialSession?.selectedPresetId || 'gc_core5_obv_zscore'
  )
  const [customIndicators, setCustomIndicators] = useState(
    () => initialSession?.customIndicators || ['OBV', 'ZSCORE']
  )
  const [customSearch, setCustomSearch] = useState('')
  const [customCategory, setCustomCategory] = useState('ALL')

  const [interval, setInterval] = useState(() => initialSession?.interval || '1D')
  const [confirmIntervals, setConfirmIntervals] = useState(() => initialSession?.confirmIntervals || [])
  const [showMtfPicker, setShowMtfPicker] = useState(false)
  const [minMatchPct, setMinMatchPct] = useState(() => initialSession?.minMatchPct ?? 100)
  const [minLiqBn, setMinLiqBn] = useState(() => initialSession?.minLiqBn ?? 15)
  const [qualityOnly, setQualityOnly] = useState(() => initialSession?.qualityOnly ?? true)
  const [useMa100Filter, setUseMa100Filter] = useState(() => initialSession?.useMa100Filter ?? false)
  const [useGoldenCross, setUseGoldenCross] = useState(() => initialSession?.useGoldenCross ?? true)
  const [useVniRegime, setUseVniRegime] = useState(() => initialSession?.useVniRegime ?? false)
  const [core5GateWindow, setCore5GateWindow] = useState(() => Number(initialSession?.core5GateWindow ?? 20))
  const [tradeDirection, setTradeDirection] = useState(() => initialSession?.tradeDirection || 'LONG')
  const [htfTrendFilter, setHtfTrendFilter] = useState(() => initialSession?.htfTrendFilter || '')
  const [atrSlMult, setAtrSlMult] = useState(() => Number(initialSession?.atrSlMult ?? 0))
  const [atrTpMult, setAtrTpMult] = useState(() => Number(initialSession?.atrTpMult ?? 0))
  const [marketRegime, setMarketRegime] = useState(() => initialSession?.data?.market_regime || null)
  const [minWinRatePct, setMinWinRatePct] = useState(() => initialSession?.minWinRatePct ?? 0)
  const [profitableOnly, setProfitableOnly] = useState(() => initialSession?.profitableOnly ?? false)
  const [freshOnly, setFreshOnly] = useState(() => initialSession?.freshOnly ?? false)
  const [sortBy, setSortBy] = useState(() => initialSession?.sortBy || 'score')

  // Results state (restored immediately so you never have to re-scan just to view another stock!)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [data, setData] = useState(() => initialSession?.data || null)
  const [scannedAt, setScannedAt] = useState(() => initialSession?.scannedAt || null)

  // Saved templates state
  const [savedTemplates, setSavedTemplates] = useState(() => loadSavedScreenerTemplates())
  const [activeSavedId, setActiveSavedId] = useState(() => initialSession?.activeSavedId || null)
  const [isSavingTemplate, setIsSavingTemplate] = useState(false)
  const [templateNameDraft, setTemplateNameDraft] = useState('')
  const [renamingId, setRenamingId] = useState(null)
  const [renameDraft, setRenameDraft] = useState('')
  const [confirmClearSaved, setConfirmClearSaved] = useState(false)
  const [saveToast, setSaveToast] = useState('')
  const toastTimerRef = useRef(null)

  useEffect(() => () => {
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current)
  }, [])

  useEffect(() => {
    if (!isOpen || embeddedMobile) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape' && !renamingId) onClose?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, embeddedMobile, renamingId, onClose])

  const filteredCustomIndicators = useMemo(() => {
    const q = customSearch.trim().toLowerCase()
    return ALL_SCREENER_INDICATORS.filter((ind) => {
      if (customCategory === 'OVERLAY' && !ind.isOverlay) return false
      if (customCategory === 'SUB' && ind.isOverlay) return false
      if (!q) return true
      return (
        ind.name.toLowerCase().includes(q) ||
        ind.title.toLowerCase().includes(q) ||
        (ind.author || '').toLowerCase().includes(q) ||
        (ind.tags || []).some((t) => t.toLowerCase().includes(q))
      )
    })
  }, [customSearch, customCategory])

  useEffect(() => {
    if (!isOpen && !embeddedMobile) return
    let cancelled = false
    fetchMarketRegime()
      .then((res) => {
        if (!cancelled && res && res.close != null) setMarketRegime(res)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [isOpen, embeddedMobile])

  if (!isOpen && !embeddedMobile) return null

  const activeMarketGroup = UNIVERSE_TO_GROUP[universe] || 'VN'
  const isGlobalUniverse = GLOBAL_MARKET_GROUPS.has(activeMarketGroup)
  const activeSubConfig = MARKET_SUB_UNIVERSES[activeMarketGroup] || null
  const activePresetObj = STRATEGY_PRESETS.find((p) => p.id === selectedPresetId) || null
  const activeSavedObj = savedTemplates.find((t) => t.id === activeSavedId) || null

  const currentIndicators = (() => {
    if (selectedPresetId === 'chart' && chartTradable.length > 0) return chartTradable
    if (selectedPresetId === 'custom') return customIndicators
    if (activePresetObj) return activePresetObj.indicators
    return customIndicators
  })()

  const currentStrategyName = (() => {
    if (activeSavedObj) return activeSavedObj.name
    if (selectedPresetId === 'chart') return 'Bộ chỉ báo trên Chart'
    if (selectedPresetId === 'custom') {
      return currentIndicators.length > 0
        ? currentIndicators.map(formatShortIndicatorName).join(' + ')
        : 'Chưa chọn chỉ báo'
    }
    return activePresetObj?.label || currentIndicators.map(formatShortIndicatorName).join(' + ')
  })()

  const currentExitMode = activeSavedObj?.exitMode || activePresetObj?.exitMode || 'auto'

  const activeAdvancedCount =
    (useMa100Filter ? 1 : 0) +
    (useGoldenCross ? 1 : 0) +
    (!isGlobalUniverse && useVniRegime ? 1 : 0) +
    (core5GateWindow > 0 ? 1 : 0) +
    (htfTrendFilter ? 1 : 0) +
    (tradeDirection !== 'LONG' ? 1 : 0) +
    (!isGlobalUniverse && qualityOnly ? 1 : 0) +
    (freshOnly ? 1 : 0) +
    (profitableOnly ? 1 : 0) +
    (minWinRatePct > 0 ? 1 : 0) +
    (minMatchPct > 50 ? 1 : 0)

  const nameSuggestions = generateStrategyNameSuggestions({
    indicators: currentIndicators,
    useMa100: useMa100Filter,
    exitMode: currentExitMode,
    interval,
    universe,
    minWinRatePct,
  })

  const showToast = (msg) => {
    setSaveToast(msg)
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current)
    toastTimerRef.current = setTimeout(() => setSaveToast(''), 2600)
  }

  const handleSelectMarketPill = (pill) => {
    const nextUni =
      pill.id === 'WATCHLIST'
        ? 'WATCHLIST'
        : lastSubByGroup[pill.id] || pill.defaultUniverse
    setUniverse(nextUni)
    // Global markets (Crypto/Forex/US/Commodities) work great with 2-Way (Long+Short) & no min-win-rate lock
    if (GLOBAL_MARKET_GROUPS.has(pill.id)) {
      if (minWinRatePct >= 50) setMinWinRatePct(0)
      if (tradeDirection === 'LONG') setTradeDirection('BOTH')
    } else if (pill.id === 'VN') {
      setTradeDirection('LONG')
    }
  }

  const handleSelectSubUniverse = (subId) => {
    const grp = UNIVERSE_TO_GROUP[subId] || activeMarketGroup
    setLastSubByGroup((prev) => ({ ...prev, [grp]: subId }))
    setUniverse(subId)
  }

  const handleSelectPreset = (p) => {
    setSelectedPresetId(p.id)
    setActiveSavedId(null)
    setCustomIndicators([...p.indicators])
    setUseMa100Filter(Boolean(p.defaultMa100))
    setUseGoldenCross(Boolean(p.defaultGoldenCross))
    setUseVniRegime(Boolean(p.defaultVniRegime))
    setCore5GateWindow(Number(p.core5GateWindow || 0))
    setHtfTrendFilter(p.defaultHtfFilter || '')
    setAtrSlMult(Number(p.defaultAtrSlMult || 0))
    setAtrTpMult(Number(p.defaultAtrTpMult || 0))
    if (p.defaultDirection) {
      setTradeDirection(p.defaultDirection)
    } else if (!isGlobalUniverse) {
      setTradeDirection('LONG')
    }
    if (p.defaultInterval) {
      setInterval(p.defaultInterval)
      setConfirmIntervals([])
    } else if (p.group === 'PULLBACK') {
      setInterval('1D')
      setConfirmIntervals([])
    }
    if (p.defaultUniverse) {
      setUniverse(p.defaultUniverse)
      const grp = UNIVERSE_TO_GROUP[p.defaultUniverse]
      if (grp && grp !== 'WATCHLIST') {
        setLastSubByGroup((prev) => ({ ...prev, [grp]: p.defaultUniverse }))
      }
    } else if (p.group === 'PULLBACK' && isGlobalUniverse) {
      const vnUni = lastSubByGroup.VN || 'VN_ALL'
      setUniverse(vnUni)
      setTradeDirection('LONG')
    }
    if (p.defaultMinMatchPct != null) {
      setMinMatchPct(p.defaultMinMatchPct)
    } else if (p.group === 'PULLBACK') {
      setMinMatchPct(100)
    }
    if ((p.group === 'TREND' || p.group === 'BOT') && minWinRatePct >= 50) {
      setMinWinRatePct(0)
    } else if (p.group === 'PULLBACK' && minWinRatePct === 0) {
      setMinWinRatePct(50)
    }
  }

  const handleSelectChartIndicators = () => {
    if (chartTradable.length === 0) return
    setSelectedPresetId('chart')
    setActiveSavedId(null)
    setCustomIndicators([...chartTradable])
  }

  const toggleCustomIndicator = (code) => {
    setSelectedPresetId('custom')
    setActiveSavedId(null)
    setCustomIndicators((prev) => {
      if (prev.includes(code)) {
        return prev.filter((x) => x !== code)
      }
      if (prev.length >= 6) return [...prev.slice(1), code]
      return [...prev, code]
    })
  }

  const handleClearCustomIndicators = () => {
    setSelectedPresetId('custom')
    setActiveSavedId(null)
    setCustomIndicators([])
  }

  const handleResetFilters = () => {
    setUseMa100Filter(false)
    setUseGoldenCross(false)
    setUseVniRegime(false)
    setCore5GateWindow(0)
    setTradeDirection(isGlobalUniverse ? 'BOTH' : 'LONG')
    setHtfTrendFilter('')
    setAtrSlMult(0)
    setAtrTpMult(0)
    setFreshOnly(false)
    setProfitableOnly(false)
    setQualityOnly(true)
    setMinMatchPct(50)
    setMinWinRatePct(0)
    setMinLiqBn(15)
    setSortBy('score')
    showToast('Đã đặt lại bộ lọc về mặc định')
  }

  const handleClearResults = () => {
    setData(null)
    setScannedAt(null)
    setError(null)
    clearLastScreenerSession()
    setIsConfigExpanded(true)
    showToast('Đã xóa kết quả lọc')
  }

  const allSelectedIntervals = [interval, ...confirmIntervals.filter((x) => x !== interval)].slice(0, 3)

  const handleChangePrimaryInterval = (nextIv) => {
    setInterval(nextIv)
    setConfirmIntervals((prev) => prev.filter((x) => x !== nextIv))
  }

  const toggleConfirmInterval = (iv) => {
    if (iv === interval) return
    setConfirmIntervals((prev) => {
      if (prev.includes(iv)) return prev.filter((x) => x !== iv)
      if (prev.length >= 2) return [prev[1], iv]
      return [...prev, iv]
    })
  }

  const applyMtfCombo = (list) => {
    if (!Array.isArray(list) || list.length === 0) return
    setInterval(list[0])
    setConfirmIntervals(list.slice(1, 3))
  }

  const handleScan = async (overrideCfg = null) => {
    const uni = overrideCfg?.universe ?? universe
    const inds = overrideCfg?.indicators ?? currentIndicators
    if (!inds || inds.length === 0) {
      setError('Vui lòng chọn ít nhất 1 chỉ báo trước khi quét.')
      return
    }
    const iv = overrideCfg?.interval ?? interval
    const cIvs = overrideCfg?.confirmIntervals ?? confirmIntervals
    const multiIvs = [iv, ...(cIvs || []).filter((x) => x !== iv)].slice(0, 3)
    const ma100 = overrideCfg?.useMa100Filter ?? useMa100Filter
    const gcFlag = overrideCfg?.useGoldenCross ?? useGoldenCross
    const vniFlag = overrideCfg?.useVniRegime ?? useVniRegime
    const c5Win = overrideCfg?.core5GateWindow ?? core5GateWindow
    const tDir = overrideCfg?.tradeDirection ?? tradeDirection
    const htfF = overrideCfg?.htfTrendFilter ?? htfTrendFilter
    const aSl = overrideCfg?.atrSlMult ?? atrSlMult
    const aTp = overrideCfg?.atrTpMult ?? atrTpMult
    const eMode = overrideCfg?.exitMode ?? currentExitMode
    const mMatch = overrideCfg?.minMatchPct ?? minMatchPct
    const mWr = overrideCfg?.minWinRatePct ?? minWinRatePct
    const pOnly = overrideCfg?.profitableOnly ?? profitableOnly
    const fOnly = overrideCfg?.freshOnly ?? freshOnly
    const sBy = overrideCfg?.sortBy ?? sortBy
    const mLiq = overrideCfg?.minLiqBn ?? minLiqBn
    const qOnly = overrideCfg?.qualityOnly ?? qualityOnly
    const effPresetId = overrideCfg?.selectedPresetId !== undefined ? overrideCfg.selectedPresetId : selectedPresetId
    const effSavedId = overrideCfg?.activeSavedId !== undefined ? overrideCfg.activeSavedId : activeSavedId
    const effPresetObj = !effSavedId ? STRATEGY_PRESETS.find((p) => p.id === effPresetId) : null
    const effSavedObj = effSavedId ? savedTemplates.find((t) => t.id === effSavedId) : null
    const botStratId = overrideCfg?.botStrategyId !== undefined
      ? overrideCfg.botStrategyId
      : (effSavedObj?.botStrategyId || effPresetObj?.botStrategyId || null)

    const isGlob = GLOBAL_MARKET_GROUPS.has(UNIVERSE_TO_GROUP[uni] || 'VN')
    setLoading(true)
    setError(null)
    setIsSavingTemplate(false)
    setShowAdvancedFilters(false)
    setShowMtfPicker(false)
    try {
      const res = await runSignalScreener({
        symbols: uni === 'WATCHLIST' ? watchlistSymbols : [],
        universe: uni,
        indicators: inds,
        interval: iv,
        intervals: multiIvs,
        min_match_pct: Number(mMatch),
        min_liquidity_bn: isGlob ? 0 : Number(mLiq),
        min_price_vnd: isGlob || !qOnly ? 0 : Number(mLiq) <= 5 ? 5000 : 10000,
        min_avg_vol: isGlob || !qOnly ? 0 : Number(mLiq) <= 5 ? 100000 : 200000,
        quality_only: !isGlob && qOnly,
        include_backtest: true,
        use_ma100_filter: Boolean(ma100),
        use_golden_cross: Boolean(gcFlag),
        use_vni_regime: !isGlob && Boolean(vniFlag),
        core5_gate_window: Number(c5Win || 0),
        trade_direction: isGlob ? (tDir || 'BOTH') : (tDir === 'SHORT' ? 'SHORT' : 'LONG'),
        htf_trend_filter: htfF || null,
        atr_sl_mult: Number(aSl || 0),
        atr_tp_mult: Number(aTp || 0),
        exit_mode: eMode || 'auto',
        min_win_rate_pct: Number(mWr),
        profitable_only: Boolean(pOnly),
        fresh_only: Boolean(fOnly),
        sort_by: sBy,
        bot_strategy_id: botStratId || null,
      })
      const now = Date.now()
      setData(res)
      if (res?.market_regime?.close != null) setMarketRegime(res.market_regime)
      setScannedAt(now)
      saveLastScreenerSession({
        data: res,
        scannedAt: now,
        universe: uni,
        selectedPresetId: overrideCfg?.selectedPresetId ?? selectedPresetId,
        activeSavedId: overrideCfg?.activeSavedId ?? activeSavedId,
        customIndicators: inds,
        interval: iv,
        confirmIntervals: multiIvs.slice(1),
        minMatchPct: mMatch,
        minLiqBn: mLiq,
        qualityOnly: qOnly,
        useMa100Filter: ma100,
        useGoldenCross: Boolean(gcFlag),
        useVniRegime: !isGlob && Boolean(vniFlag),
        core5GateWindow: Number(c5Win || 0),
        tradeDirection: tDir || 'LONG',
        htfTrendFilter: htfF || '',
        atrSlMult: Number(aSl || 0),
        atrTpMult: Number(aTp || 0),
        minWinRatePct: mWr,
        profitableOnly: pOnly,
        freshOnly: fOnly,
        sortBy: sBy,
      })
      setIsConfigExpanded(false)
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Lỗi khi quét tín hiệu.')
    } finally {
      setLoading(false)
    }
  }

  const handleOpenSaveTemplate = () => {
    if (currentIndicators.length === 0) {
      setError('Vui lòng chọn ít nhất 1 chỉ báo để lưu mẫu.')
      return
    }
    setTemplateNameDraft(nameSuggestions[0] || `Chiến lược ${currentIndicators.join(' + ')}`)
    setIsSavingTemplate(true)
    setShowAdvancedFilters(false)
  }

  const handleConfirmSaveTemplate = () => {
    const name = templateNameDraft.trim() || nameSuggestions[0] || 'Mẫu chiến lược của tôi'
    const updated = saveScreenerTemplate({
      name,
      indicators: [...currentIndicators],
      universe,
      interval,
      confirmIntervals: [...confirmIntervals],
      useMa100Filter,
      useGoldenCross,
      useVniRegime,
      core5GateWindow,
      tradeDirection,
      htfTrendFilter,
      atrSlMult,
      atrTpMult,
      exitMode: currentExitMode,
      minMatchPct,
      minWinRatePct,
      profitableOnly,
      freshOnly,
      sortBy,
      minLiqBn,
      qualityOnly,
      botStrategyId: activePresetObj?.botStrategyId || activeSavedObj?.botStrategyId || null,
    })
    setSavedTemplates(updated)
    const savedObj = updated.find((t) => t.name.toLowerCase() === name.toLowerCase())
    if (savedObj) {
      setActiveSavedId(savedObj.id)
      setSelectedPresetId('custom')
    }
    setIsSavingTemplate(false)
    showToast(`Đã lưu mẫu "${name}"`)
  }

  const applySavedTemplateState = (tpl) => {
    if (!tpl) return null
    setActiveSavedId(tpl.id)
    setSelectedPresetId('custom')
    const inds =
      Array.isArray(tpl.indicators) && tpl.indicators.length > 0 ? [...tpl.indicators] : ['ALPHA_TREND', 'CONNORS_RSI']
    setCustomIndicators(inds)
    if (tpl.universe) {
      const normUni = normalizeLegacyUniverse(tpl.universe)
      setUniverse(normUni)
      const grp = UNIVERSE_TO_GROUP[normUni]
      if (grp && grp !== 'WATCHLIST') {
        setLastSubByGroup((prev) => ({ ...prev, [grp]: normUni }))
      }
    }
    if (tpl.interval) setInterval(tpl.interval)
    setConfirmIntervals(Array.isArray(tpl.confirmIntervals) ? [...tpl.confirmIntervals] : [])
    if (typeof tpl.useMa100Filter === 'boolean') setUseMa100Filter(tpl.useMa100Filter)
    setUseGoldenCross(Boolean(tpl.useGoldenCross))
    setUseVniRegime(Boolean(tpl.useVniRegime))
    setCore5GateWindow(Number(tpl.core5GateWindow || 0))
    setTradeDirection(tpl.tradeDirection || 'LONG')
    setHtfTrendFilter(tpl.htfTrendFilter || '')
    setAtrSlMult(Number(tpl.atrSlMult || 0))
    setAtrTpMult(Number(tpl.atrTpMult || 0))
    if (tpl.minMatchPct != null) setMinMatchPct(Number(tpl.minMatchPct))
    if (tpl.minWinRatePct != null) setMinWinRatePct(Number(tpl.minWinRatePct))
    if (typeof tpl.profitableOnly === 'boolean') setProfitableOnly(tpl.profitableOnly)
    if (typeof tpl.freshOnly === 'boolean') setFreshOnly(tpl.freshOnly)
    if (tpl.sortBy) setSortBy(tpl.sortBy)
    if (tpl.minLiqBn != null) setMinLiqBn(Number(tpl.minLiqBn))
    if (typeof tpl.qualityOnly === 'boolean') setQualityOnly(tpl.qualityOnly)
    return {
      indicators: inds,
      universe: tpl.universe || universe,
      interval: tpl.interval || interval,
      confirmIntervals: Array.isArray(tpl.confirmIntervals) ? [...tpl.confirmIntervals] : [],
      useMa100Filter: typeof tpl.useMa100Filter === 'boolean' ? tpl.useMa100Filter : useMa100Filter,
      useGoldenCross: Boolean(tpl.useGoldenCross),
      useVniRegime: Boolean(tpl.useVniRegime),
      core5GateWindow: Number(tpl.core5GateWindow || 0),
      tradeDirection: tpl.tradeDirection || 'LONG',
      htfTrendFilter: tpl.htfTrendFilter || '',
      atrSlMult: Number(tpl.atrSlMult || 0),
      atrTpMult: Number(tpl.atrTpMult || 0),
      exitMode: tpl.exitMode || 'auto',
      minMatchPct: tpl.minMatchPct != null ? Number(tpl.minMatchPct) : minMatchPct,
      minWinRatePct: tpl.minWinRatePct != null ? Number(tpl.minWinRatePct) : minWinRatePct,
      profitableOnly: typeof tpl.profitableOnly === 'boolean' ? tpl.profitableOnly : profitableOnly,
      freshOnly: typeof tpl.freshOnly === 'boolean' ? tpl.freshOnly : freshOnly,
      sortBy: tpl.sortBy || sortBy,
      minLiqBn: tpl.minLiqBn != null ? Number(tpl.minLiqBn) : minLiqBn,
      qualityOnly: typeof tpl.qualityOnly === 'boolean' ? tpl.qualityOnly : qualityOnly,
      botStrategyId: tpl.botStrategyId || null,
      selectedPresetId: 'custom',
      activeSavedId: tpl.id,
    }
  }

  const handleLoadAndScanSaved = (tpl) => {
    const cfg = applySavedTemplateState(tpl)
    if (cfg) handleScan(cfg)
  }

  const handleDeleteSaved = (e, id) => {
    e.stopPropagation()
    const updated = deleteScreenerTemplate(id)
    setSavedTemplates(updated)
    if (activeSavedId === id) setActiveSavedId(null)
    showToast('Đã xóa mẫu chiến lược')
  }

  const handleClearAllSaved = () => {
    if (!confirmClearSaved) {
      setConfirmClearSaved(true)
      setTimeout(() => setConfirmClearSaved(false), 3500)
      return
    }
    setSavedTemplates(clearAllScreenerTemplates())
    setActiveSavedId(null)
    setConfirmClearSaved(false)
    showToast('Đã xóa toàn bộ mẫu đã lưu')
  }

  const handleCommitRename = (id) => {
    if (renameDraft.trim()) {
      setSavedTemplates(renameScreenerTemplate(id, renameDraft.trim()))
      showToast(`Đã đổi tên thành "${renameDraft.trim()}"`)
    }
    setRenamingId(null)
    setRenameDraft('')
  }

  const openWithSetup = (r, rowIndex = 0) => {
    const allResults = data?.results || [r]
    if (onApplyTradeSetup && r.trade_setup) {
      onApplyTradeSetup({
        symbol: r.symbol,
        interval: data?.interval || interval,
        strategyLabel: currentStrategyName,
        indicators: data?.indicators || currentIndicators,
        useMa100: Boolean(data?.use_ma100_filter ?? useMa100Filter),
        trade_setup: r.trade_setup,
        bt_win_rate_pct: r.bt_win_rate_pct,
        bt_return_pct: r.bt_return_pct,
        scanResults: allResults,
        scanIndex: rowIndex,
      })
    } else {
      onSelectSymbol?.(r.symbol)
    }
    onClose?.()
  }

  const getOriginBadge = (route) => {
    if (route === 'crypto') return { cls: 'origin-coin', txt: 'COIN' }
    if (route === 'vn') return { cls: 'origin-vn', txt: 'VN' }
    if (route === 'forex') return { cls: 'origin-fx', txt: 'FX' }
    if (route === 'futures') return { cls: 'origin-cmd', txt: 'HH' }
    return { cls: 'origin-us', txt: 'US' }
  }

  const WrapperTag = embeddedMobile ? 'div' : 'div'
  const outerClass = embeddedMobile ? 'tv-mob-embedded-page tv-scr-mobile-page' : 'tv-modal-backdrop'
  const innerClass = embeddedMobile ? 'tv-scr-mobile-inner' : 'tv-modal-box tv-screener-modal'

  return (
    <WrapperTag className={outerClass} {...(embeddedMobile ? {} : makeBackdropCloseProps(onClose))}>
      <div className={innerClass} onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="tv-modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0, flexWrap: 'wrap' }}>
            <Radar size={18} style={{ color: '#2962ff', flexShrink: 0 }} />
            <span className="tv-modal-title">Bộ lọc Tín hiệu Đa Thị Trường</span>
            <span className="tv-scr-hdr-pill">{ALL_SCREENER_INDICATORS.length} chỉ báo</span>
            {!isGlobalUniverse && marketRegime?.close != null && (
              <button
                type="button"
                onClick={() => setUseVniRegime((v) => !v)}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  padding: '3px 8px',
                  borderRadius: 999,
                  fontSize: 11,
                  fontWeight: 600,
                  cursor: 'pointer',
                  border: `1px solid ${marketRegime.is_bullish ? 'rgba(16,185,129,0.45)' : 'rgba(242,54,69,0.5)'}`,
                  background: marketRegime.is_bullish ? 'rgba(16,185,129,0.14)' : 'rgba(242,54,69,0.14)',
                  color: marketRegime.is_bullish ? '#34d399' : '#fb7185',
                }}
                title={`Đèn Pha Thị Trường VN-Index (${marketRegime.date || ''}): Đóng cửa ${marketRegime.close} vs MA50 ${marketRegime.ma50} (${marketRegime.diff_ma50_pct >= 0 ? '+' : ''}${marketRegime.diff_ma50_pct}%). Bấm để ${useVniRegime ? 'tắt' : 'bật'} khóa lọc theo pha VN-Index.`}
              >
                <span>{marketRegime.is_bullish ? '🟢' : '🔴'}</span>
                <span>
                  VNI {marketRegime.close} ({marketRegime.diff_ma50_pct >= 0 ? '+' : ''}{marketRegime.diff_ma50_pct}% MA50)
                </span>
                <span style={{ opacity: 0.85 }}>
                  · {marketRegime.is_bullish ? 'Thuận pha' : 'Phòng thủ'}
                </span>
              </button>
            )}
          </div>
          {!embeddedMobile && (
            <button type="button" className="tv-modal-close-btn" onClick={onClose}>
              <X size={18} />
            </button>
          )}
        </div>

        {/* Row 1: Clear Market Selector Pills (VN Stock / Crypto / US Stock / Forex / Commodities / Watchlist) */}
        <div className="tv-scr-market-bar">
          <span className="tv-scr-mkt-lbl">Thị trường:</span>
          <div className="tv-scr-mkt-pills">
            {MARKET_PILLS.map((m) => {
              const active = activeMarketGroup === m.id
              return (
                <button
                  key={m.id}
                  type="button"
                  className={`tv-scr-mkt-pill ${active ? 'active' : ''}`}
                  onClick={() => handleSelectMarketPill(m)}
                >
                  <span>{m.label}</span>
                  <span className="tv-scr-mkt-sub">
                    {m.id === 'WATCHLIST' ? `${watchlistSymbols.length} mã` : m.badge}
                  </span>
                </button>
              )
            })}
          </div>

          {activeSubConfig && (
            <div style={{ marginLeft: 'auto' }}>
              <TvSelect
                primary
                align="right"
                prefix={activeSubConfig.prefix}
                value={universe}
                options={activeSubConfig.items.map((u) => ({ value: u.id, label: u.label }))}
                onChange={(val) => handleSelectSubUniverse(val)}
                title={`Chọn phân nhóm chi tiết trong thị trường ${activeMarketGroup}`}
              />
            </div>
          )}
        </div>

        {/* Row 2: Compact Control Toolbar */}
        <div className="tv-scr-topbar">
          <div className="tv-scr-topbar-left">
            <TvTimeframePicker
              value={interval}
              groups={SCREENER_TIMEFRAME_GROUPS}
              onChange={(val) => handleChangePrimaryInterval(val)}
              title="Khung thời gian chính để quét & tính điểm mua"
            />

            <button
              type="button"
              className={`tv-scr-tool-btn ${showMtfPicker || confirmIntervals.length > 0 ? 'active' : ''}`}
              onClick={() => {
                setShowMtfPicker((v) => !v)
                setShowAdvancedFilters(false)
                setIsSavingTemplate(false)
              }}
              title="Lọc đồng thuận nhiều khung giờ cùng lúc (VD: 1h + 4h + 1D)"
            >
              <span>
                {confirmIntervals.length > 0
                  ? `Đa khung: ${allSelectedIntervals.join(' + ')}`
                  : '+ Đa khung'}
              </span>
            </button>

            {!isGlobalUniverse && (
              <TvSelect
                prefix="GTGD:"
                value={minLiqBn}
                options={[
                  { value: 15, label: '≥ 15 tỷ' },
                  { value: 30, label: '≥ 30 tỷ' },
                  { value: 50, label: '≥ 50 tỷ' },
                  { value: 5, label: '≥ 5 tỷ' },
                  { value: 0, label: 'Tất cả' },
                ]}
                onChange={(val) => setMinLiqBn(Number(val))}
                title="Thanh khoản trung bình 20 phiên"
              />
            )}

            {isGlobalUniverse && (
              <TvSelect
                prefix="Chiều:"
                value={tradeDirection}
                options={[
                  { value: 'BOTH', label: '2 chiều (L+S)' },
                  { value: 'LONG', label: 'Chỉ Long ↑' },
                  { value: 'SHORT', label: 'Chỉ Short ↓' },
                ]}
                onChange={(val) => setTradeDirection(val)}
                title="Chọn quét tín hiệu Tăng (Long), Giảm (Short), hoặc cả 2 chiều"
              />
            )}

            <TvSelect
              prefix="Xếp:"
              value={sortBy}
              options={[
                { value: 'score', label: 'Điểm tổng hợp' },
                { value: 'return', label: 'Lợi nhuận cao' },
                { value: 'win_rate', label: 'Tỷ lệ thắng cao' },
                { value: 'fresh', label: 'Tín hiệu mới (*)' },
                { value: 'volume', label: 'Đột biến Volume' },
              ]}
              onChange={(val) => setSortBy(val)}
              title="Cách sắp xếp danh sách mã kết quả"
            />

            <button
              type="button"
              className={`tv-scr-tool-btn ${showAdvancedFilters ? 'active' : ''}`}
              onClick={() => {
                setShowAdvancedFilters((v) => !v)
                setIsSavingTemplate(false)
              }}
              title="Điều kiện lọc nâng cao (MA100, chống mã rác, tín hiệu mới...)"
            >
              <Filter size={12} />
              <span>Bộ lọc</span>
              {activeAdvancedCount > 0 && <span className="tv-scr-count-dot">{activeAdvancedCount}</span>}
            </button>
          </div>

          <div className="tv-scr-topbar-right">
            <button
              type="button"
              className={`tv-scr-save-btn ${isSavingTemplate ? 'active' : ''}`}
              onClick={() => (isSavingTemplate ? setIsSavingTemplate(false) : handleOpenSaveTemplate())}
              title="Lưu chiến lược & điều kiện lọc hiện tại thành mẫu riêng"
            >
              <BookmarkPlus size={13} />
              <span>Lưu mẫu</span>
            </button>

            <button
              type="button"
              className="tv-bt-run-btn"
              disabled={loading || currentIndicators.length === 0}
              onClick={() => handleScan()}
            >
              <Play size={13} />
              <span>{loading ? 'Đang quét...' : 'Quét ngay'}</span>
            </button>
          </div>
        </div>

        {/* Multi-Timeframe Confirmation Picker Drawer */}
        {showMtfPicker && (
          <div className="tv-scr-adv-drawer">
            <div className="tv-scr-mtf-wrap">
              <div className="tv-scr-mtf-row">
                <span className="tv-scr-mtf-lbl">
                  Khung chính: <strong>{interval}</strong> · Chọn thêm khung xác nhận (tối đa 3 khung):
                </span>
                <div className="tv-scr-mtf-pills">
                  {MTF_QUICK_TIMEFRAMES.map((iv) => {
                    const isPrimary = iv === interval
                    const isPicked = confirmIntervals.includes(iv)
                    return (
                      <button
                        key={iv}
                        type="button"
                        className={`tv-scr-mtf-pill ${isPrimary ? 'primary' : isPicked ? 'active' : ''}`}
                        onClick={() => (isPrimary ? null : toggleConfirmInterval(iv))}
                        title={
                          isPrimary
                            ? `Khung chính hiện tại (${iv})`
                            : isPicked
                            ? `Bỏ khung xác nhận ${iv}`
                            : `Thêm khung ${iv} để lọc đồng thuận đa khung`
                        }
                      >
                        {isPrimary ? `★ ${iv}` : isPicked ? `✓ ${iv}` : iv}
                      </button>
                    )
                  })}
                </div>
              </div>
              <div className="tv-scr-mtf-row">
                <span className="tv-scr-mtf-lbl">Bộ khung nhanh:</span>
                <div className="tv-scr-mtf-pills">
                  {MTF_QUICK_COMBOS.map((c) => (
                    <button
                      key={c.label}
                      type="button"
                      className="tv-scr-mtf-combo"
                      onClick={() => applyMtfCombo(c.list)}
                    >
                      {c.label}
                    </button>
                  ))}
                  {confirmIntervals.length > 0 && (
                    <button
                      type="button"
                      className="tv-scr-danger-link"
                      onClick={() => setConfirmIntervals([])}
                    >
                      Chỉ dùng 1 khung ({interval})
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Collapsible Advanced Filters Drawer */}
        {showAdvancedFilters && (
          <div className="tv-scr-adv-drawer">
            <div className="tv-scr-toggles-row">
              <label
                className={`tv-scr-toggle-pill ${useMa100Filter ? 'on' : ''}`}
                title="Chỉ quét mã có giá nằm trên đường MA100 (xu hướng tăng)"
              >
                <input
                  type="checkbox"
                  checked={useMa100Filter}
                  onChange={(e) => setUseMa100Filter(e.target.checked)}
                />
                <TrendingUp size={12} />
                <span>Uptrend MA100</span>
              </label>

              <label
                className={`tv-scr-toggle-pill ${useGoldenCross ? 'on' : ''}`}
                title="Golden Cross chuẩn quỹ lớn: Giá > MA200 và MA50 > MA200 (tăng Win Rate lên 79–90%)"
              >
                <input
                  type="checkbox"
                  checked={useGoldenCross}
                  onChange={(e) => setUseGoldenCross(e.target.checked)}
                />
                <Award size={12} />
                <span>Golden Cross (MA50&gt;200)</span>
              </label>

              {!isGlobalUniverse && (
                <label
                  className={`tv-scr-toggle-pill ${useVniRegime ? 'on' : ''}`}
                  title="Lọc Pha Thị Trường: Chỉ cho tín hiệu mua cổ phiếu VN khi VN-Index > MA50 (Win Rate lên tới 90%, Max DD 2.1%)"
                >
                  <input
                    type="checkbox"
                    checked={useVniRegime}
                    onChange={(e) => setUseVniRegime(e.target.checked)}
                  />
                  <ShieldCheck size={12} />
                  <span>VN-Index &gt; MA50</span>
                </label>
              )}

              <label
                className={`tv-scr-toggle-pill ${core5GateWindow > 0 ? 'on' : ''}`}
                title="Lọc kép 2 tầng: Yêu cầu 5 chỉ báo (BB, SAR, MACD MTF, Weis Wave, TSI) đạt ≥4/5 trong 20 phiên gần nhất trước khi bắt điểm chỉnh"
              >
                <input
                  type="checkbox"
                  checked={core5GateWindow > 0}
                  onChange={(e) => setCore5GateWindow(e.target.checked ? 20 : 0)}
                />
                <Sparkles size={12} />
                <span>Lọc kép 5CB (20p)</span>
              </label>

              <label
                className={`tv-scr-toggle-pill ${freshOnly ? 'on' : ''}`}
                title="Chỉ hiện mã vừa bật tín hiệu trong 1–2 phiên gần nhất"
              >
                <input
                  type="checkbox"
                  checked={freshOnly}
                  onChange={(e) => setFreshOnly(e.target.checked)}
                />
                <Zap size={12} />
                <span>Chỉ tín hiệu mới (*)</span>
              </label>

              <label
                className={`tv-scr-toggle-pill ${profitableOnly ? 'on' : ''}`}
                title="Chỉ giữ các mã có lịch sử Backtest sinh lãi dương"
              >
                <input
                  type="checkbox"
                  checked={profitableOnly}
                  onChange={(e) => setProfitableOnly(e.target.checked)}
                />
                <Award size={12} />
                <span>Backtest có lãi</span>
              </label>

              {!isGlobalUniverse && (
                <label
                  className={`tv-scr-toggle-pill ${qualityOnly ? 'on' : ''}`}
                  title="Tự động bỏ cổ phiếu dưới 10.000đ hoặc thanh khoản yếu/gián đoạn"
                >
                  <input
                    type="checkbox"
                    checked={qualityOnly}
                    onChange={(e) => setQualityOnly(e.target.checked)}
                  />
                  <ShieldCheck size={12} />
                  <span>Loại mã rác (≥10k)</span>
                </label>
              )}

              <div className="tv-scr-adv-selects">
                <TvSelect
                  prefix="Khung lớn:"
                  value={htfTrendFilter}
                  options={[
                    { value: '', label: 'Tắt' },
                    { value: '1W', label: '1W (Crypto Bot V3.4)' },
                    { value: '1D', label: '1D (EMA50+ST)' },
                    { value: '4h', label: '4h (EMA50+ST)' },
                  ]}
                  onChange={(val) => setHtfTrendFilter(val)}
                  title="Lọc xu hướng khung lớn Zero-Lookahead (Long khi khung lớn Xanh, Short khi khung lớn Đỏ)"
                />
                <TvSelect
                  prefix="Khớp:"
                  value={minMatchPct}
                  options={[
                    { value: 100, label: '100%' },
                    { value: 80, label: '≥ 80%' },
                    { value: 60, label: '≥ 60%' },
                    { value: 50, label: '≥ 50%' },
                  ]}
                  onChange={(val) => setMinMatchPct(Number(val))}
                />
                <TvSelect
                  prefix="Tỷ lệ thắng:"
                  align="right"
                  value={minWinRatePct}
                  options={[
                    { value: 0, label: 'Không giới hạn' },
                    { value: 50, label: '≥ 50%' },
                    { value: 60, label: '≥ 60%' },
                    { value: 70, label: '≥ 70%' },
                  ]}
                  onChange={(val) => setMinWinRatePct(Number(val))}
                />
                <button
                  type="button"
                  className="tv-scr-reset-btn"
                  onClick={handleResetFilters}
                  title="Đặt lại tất cả điều kiện lọc về mặc định"
                >
                  <RotateCcw size={11} /> Đặt lại
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Inline Save Template Drawer */}
        {isSavingTemplate && (
          <div className="tv-save-tpl-box tv-save-tpl-bar">
            <div className="tv-save-tpl-top">
              <BookmarkPlus size={14} color="#f59e0b" />
              <span className="tv-save-tpl-title">Đặt tên mẫu chiến lược:</span>
              <input
                type="text"
                className="tv-save-tpl-input"
                value={templateNameDraft}
                onChange={(e) => setTemplateNameDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleConfirmSaveTemplate()
                  if (e.key === 'Escape') setIsSavingTemplate(false)
                }}
                placeholder="Nhập tên mẫu hoặc chọn gợi ý bên dưới..."
                autoFocus
              />
              <button type="button" className="tv-save-tpl-confirm" onClick={handleConfirmSaveTemplate}>
                <Check size={12} /> Lưu ngay
              </button>
              <button type="button" className="tv-save-tpl-cancel" onClick={() => setIsSavingTemplate(false)}>
                Hủy
              </button>
            </div>
            <div className="tv-save-tpl-sugg-row">
              <span className="tv-save-tpl-sugg-lbl">
                <Wand2 size={11} /> Gợi ý nhanh:
              </span>
              {nameSuggestions.map((sugg) => (
                <button
                  key={sugg}
                  type="button"
                  className={`tv-save-tpl-sugg-chip ${templateNameDraft === sugg ? 'active' : ''}`}
                  onClick={() => setTemplateNameDraft(sugg)}
                >
                  {sugg}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Strategy Tab Strip & Collapse Toggle */}
        <div className="tv-scr-tabs-bar">
          <div className="tv-scr-tabs">
            <button
              type="button"
              className={`tv-scr-tab ${strategyTab === 'PRESETS' && isConfigExpanded ? 'active' : ''}`}
              onClick={() => {
                setStrategyTab('PRESETS')
                setIsConfigExpanded(true)
              }}
            >
              <Sparkles size={12} />
              <span>Chiến lược đề xuất</span>
            </button>
            <button
              type="button"
              className={`tv-scr-tab ${strategyTab === 'CUSTOM' && isConfigExpanded ? 'active' : ''}`}
              onClick={() => {
                setStrategyTab('CUSTOM')
                setSelectedPresetId('custom')
                setActiveSavedId(null)
                setIsConfigExpanded(true)
              }}
            >
              <Sliders size={12} />
              <span>Tự chọn ({ALL_SCREENER_INDICATORS.length} chỉ báo)</span>
            </button>
            <button
              type="button"
              className={`tv-scr-tab ${strategyTab === 'SAVED' && isConfigExpanded ? 'active' : ''}`}
              onClick={() => {
                setStrategyTab('SAVED')
                setIsConfigExpanded(true)
              }}
            >
              <Star size={12} style={{ color: '#f59e0b' }} />
              <span>Mẫu đã lưu ({savedTemplates.length})</span>
            </button>
          </div>

          <div className="tv-scr-active-summary">
            {saveToast ? (
              <span className="tv-scr-inline-toast">✓ {saveToast}</span>
            ) : (
              <span className="tv-scr-cur-badge" title={`Chỉ báo đang chọn: ${currentIndicators.join(' + ')}`}>
                Đang chọn: <strong>{currentStrategyName}</strong>
                {useGoldenCross ? ' · GC↑' : useMa100Filter ? ' · MA100↑' : ''}
                {!isGlobalUniverse && useVniRegime ? ' · VNI>50' : ''}
                {htfTrendFilter ? ` · HTF ${htfTrendFilter}` : ''}
                {tradeDirection !== 'LONG' ? ` · ${tradeDirection === 'BOTH' ? '2 chiều L+S' : 'Short ↓'}` : ''}
                {core5GateWindow > 0 ? ` · 5CB(${core5GateWindow}p)` : ''}
              </span>
            )}
            <button
              type="button"
              className="tv-scr-collapse-btn"
              onClick={() => setIsConfigExpanded((v) => !v)}
              title={isConfigExpanded ? 'Thu gọn vùng chọn chiến lược để xem bảng kết quả rộng hơn' : 'Mở vùng chọn chiến lược'}
            >
              {isConfigExpanded ? (
                <>
                  <span>Thu gọn</span>
                  <ChevronUp size={13} />
                </>
              ) : (
                <>
                  <span>Đổi chiến lược</span>
                  <ChevronDown size={13} />
                </>
              )}
            </button>
          </div>
        </div>

        {/* Clean Collapsible Strategy Workspace */}
        {isConfigExpanded && (
          <div className="tv-scr-strategy-panel">
            {/* TAB 1: Curated Presets */}
            {strategyTab === 'PRESETS' && (
              <div className="tv-scr-preset-groups">
                <div className="tv-scr-pg-col bot-featured">
                  <div className="tv-scr-pg-title bot">
                    <Award size={12} /> Siêu Bộ Bot V3.4 Full-Stack Pro (TOP 1–4 · Quét 1:1 Lõi Bot LIVE)
                  </div>
                  <div className="tv-scr-pg-list bot-grid">
                    {BOT_PRESETS.map((p) => {
                      const active = selectedPresetId === p.id && !activeSavedId
                      return (
                        <div
                          key={p.id}
                          className={`tv-scr-pcard ${active ? 'active' : ''}`}
                          style={active ? { borderColor: p.color, backgroundColor: `${p.color}22` } : { borderColor: `${p.color}44` }}
                          onClick={() => handleSelectPreset(p)}
                          title={p.desc}
                        >
                          <div className="tv-scr-pcard-main">
                            <span className="tv-scr-pcard-dot" style={{ backgroundColor: p.color }} />
                            <span className="tv-scr-pcard-name">{p.label}</span>
                            <span className="tv-scr-pcard-tag">{p.tag}</span>
                          </div>
                          <button
                            type="button"
                            className="tv-scr-pcard-run"
                            title="Áp dụng & Quét trực tiếp bằng Động cơ Bot V3.4"
                            onClick={(e) => {
                              e.stopPropagation()
                              handleSelectPreset(p)
                              handleScan({
                                selectedPresetId: p.id,
                                botStrategyId: p.botStrategyId || p.id,
                                activeSavedId: null,
                                indicators: p.indicators,
                                universe: p.defaultUniverse ?? universe,
                                interval: p.defaultInterval ?? interval,
                                confirmIntervals: p.defaultInterval ? [] : confirmIntervals,
                                useMa100Filter: Boolean(p.defaultMa100),
                                useGoldenCross: Boolean(p.defaultGoldenCross),
                                useVniRegime: Boolean(p.defaultVniRegime),
                                core5GateWindow: Number(p.core5GateWindow || 0),
                                tradeDirection: p.defaultDirection || 'BOTH',
                                htfTrendFilter: p.defaultHtfFilter || '',
                                atrSlMult: Number(p.defaultAtrSlMult || 0),
                                atrTpMult: Number(p.defaultAtrTpMult || 0),
                                exitMode: p.exitMode,
                                minWinRatePct: 0,
                                ...(p.defaultMinMatchPct != null ? { minMatchPct: p.defaultMinMatchPct } : {}),
                              })
                            }}
                          >
                            <Play size={10} />
                          </button>
                        </div>
                      )
                    })}
                  </div>
                </div>

                <div className="tv-scr-pg-col">
                  <div className="tv-scr-pg-title pull">
                    <ShieldCheck size={12} /> Nhóm Tỷ lệ thắng cao &amp; An toàn (Pullback MA100)
                  </div>
                  <div className="tv-scr-pg-list">
                    {PULLBACK_PRESETS.map((p) => {
                      const active = selectedPresetId === p.id && !activeSavedId
                      return (
                        <div
                          key={p.id}
                          className={`tv-scr-pcard ${active ? 'active' : ''}`}
                          style={active ? { borderColor: p.color, backgroundColor: `${p.color}18` } : undefined}
                          onClick={() => handleSelectPreset(p)}
                          title={p.desc}
                        >
                          <div className="tv-scr-pcard-main">
                            <span className="tv-scr-pcard-dot" style={{ backgroundColor: p.color }} />
                            <span className="tv-scr-pcard-name">{p.label}</span>
                            <span className="tv-scr-pcard-tag">{p.tag}</span>
                          </div>
                          <button
                            type="button"
                            className="tv-scr-pcard-run"
                            title="Áp dụng & Quét ngay chiến lược này"
                            onClick={(e) => {
                              e.stopPropagation()
                              handleSelectPreset(p)
                              handleScan({
                                selectedPresetId: p.id,
                                activeSavedId: null,
                                indicators: p.indicators,
                                useMa100Filter: Boolean(p.defaultMa100),
                                useGoldenCross: Boolean(p.defaultGoldenCross),
                                useVniRegime: Boolean(p.defaultVniRegime),
                                core5GateWindow: Number(p.core5GateWindow || 0),
                                tradeDirection: p.defaultDirection || 'LONG',
                                htfTrendFilter: p.defaultHtfFilter || '',
                                atrSlMult: Number(p.defaultAtrSlMult || 0),
                                atrTpMult: Number(p.defaultAtrTpMult || 0),
                                exitMode: p.exitMode,
                                minMatchPct: p.defaultMinMatchPct ?? 100,
                                minWinRatePct: isGlobalUniverse ? 0 : minWinRatePct === 0 ? 50 : minWinRatePct,
                              })
                            }}
                          >
                            <Play size={10} />
                          </button>
                        </div>
                      )
                    })}
                  </div>
                </div>

                <div className="tv-scr-pg-col">
                  <div className="tv-scr-pg-title trend">
                    <TrendingUp size={12} /> Nhóm Gồng sóng lớn &amp; Xu hướng (Lợi nhuận cao)
                  </div>
                  <div className="tv-scr-pg-list">
                    {TREND_PRESETS.map((p) => {
                      const active = selectedPresetId === p.id && !activeSavedId
                      return (
                        <div
                          key={p.id}
                          className={`tv-scr-pcard ${active ? 'active' : ''}`}
                          style={active ? { borderColor: p.color, backgroundColor: `${p.color}18` } : undefined}
                          onClick={() => handleSelectPreset(p)}
                          title={p.desc}
                        >
                          <div className="tv-scr-pcard-main">
                            <span className="tv-scr-pcard-dot" style={{ backgroundColor: p.color }} />
                            <span className="tv-scr-pcard-name">{p.label}</span>
                            <span className="tv-scr-pcard-tag">{p.tag}</span>
                          </div>
                          <button
                            type="button"
                            className="tv-scr-pcard-run"
                            title="Áp dụng & Quét ngay chiến lược này"
                            onClick={(e) => {
                              e.stopPropagation()
                              handleSelectPreset(p)
                              handleScan({
                                selectedPresetId: p.id,
                                activeSavedId: null,
                                indicators: p.indicators,
                                universe: p.defaultUniverse ?? universe,
                                interval: p.defaultInterval ?? interval,
                                confirmIntervals: p.defaultInterval ? [] : confirmIntervals,
                                useMa100Filter: Boolean(p.defaultMa100),
                                useGoldenCross: Boolean(p.defaultGoldenCross),
                                useVniRegime: Boolean(p.defaultVniRegime),
                                core5GateWindow: Number(p.core5GateWindow || 0),
                                tradeDirection: p.defaultDirection || (isGlobalUniverse ? tradeDirection : 'LONG'),
                                htfTrendFilter: p.defaultHtfFilter || '',
                                atrSlMult: Number(p.defaultAtrSlMult || 0),
                                atrTpMult: Number(p.defaultAtrTpMult || 0),
                                exitMode: p.exitMode,
                                minWinRatePct: 0,
                                ...(p.defaultMinMatchPct != null ? { minMatchPct: p.defaultMinMatchPct } : {}),
                              })
                            }}
                          >
                            <Play size={10} />
                          </button>
                        </div>
                      )
                    })}
                    {chartTradable.length > 0 && (
                      <div
                        className={`tv-scr-pcard ${selectedPresetId === 'chart' ? 'active' : ''}`}
                        style={
                          selectedPresetId === 'chart'
                            ? { borderColor: '#2962ff', backgroundColor: 'rgba(41,98,255,0.16)' }
                            : undefined
                        }
                        onClick={handleSelectChartIndicators}
                        title={`Dùng trực tiếp các chỉ báo đang bật trên Chart: ${chartTradable.join(' + ')}`}
                      >
                        <div className="tv-scr-pcard-main">
                          <span className="tv-scr-pcard-dot" style={{ backgroundColor: '#2962ff' }} />
                          <span className="tv-scr-pcard-name">Theo chỉ báo đang bật trên Chart</span>
                          <span className="tv-scr-pcard-tag">{chartTradable.length} chỉ báo</span>
                        </div>
                        <button
                          type="button"
                          className="tv-scr-pcard-run"
                          title="Quét ngay theo chỉ báo trên Chart"
                          onClick={(e) => {
                            e.stopPropagation()
                            handleSelectChartIndicators()
                            handleScan({ selectedPresetId: 'chart', activeSavedId: null, indicators: chartTradable, exitMode: 'auto' })
                          }}
                        >
                          <Play size={10} />
                        </button>
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* TAB 2: Custom 66-Indicator Picker */}
            {strategyTab === 'CUSTOM' && (
              <div className="tv-scr-custom-picker">
                <div className="tv-scr-cp-head">
                  <div className="tv-scr-cp-search">
                    <Search size={12} />
                    <input
                      type="text"
                      value={customSearch}
                      onChange={(e) => setCustomSearch(e.target.value)}
                      placeholder={`Tìm trong ${ALL_SCREENER_INDICATORS.length} chỉ báo hoặc tên tác giả (LazyBear, QuantNomad, Everget, InSilico...)...`}
                    />
                    {customSearch && (
                      <button type="button" className="tv-scr-clear-x" onClick={() => setCustomSearch('')}>
                        ×
                      </button>
                    )}
                  </div>
                  <div className="tv-scr-cp-tabs">
                    {[
                      { id: 'ALL', label: `Tất cả (${ALL_SCREENER_INDICATORS.length})` },
                      { id: 'OVERLAY', label: `Trên nến (${OVERLAY_IND_COUNT})` },
                      { id: 'SUB', label: `Khung phụ (${SUB_IND_COUNT})` },
                    ].map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        className={`tv-scr-cp-tab ${customCategory === t.id ? 'active' : ''}`}
                        onClick={() => setCustomCategory(t.id)}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Currently Selected Indicators Strip + Clear All */}
                <div className="tv-scr-cp-selected">
                  <span className="tv-scr-cp-sel-lbl">Đang phối ({customIndicators.length}/6):</span>
                  {customIndicators.length === 0 ? (
                    <span style={{ fontSize: 11, color: '#787b86' }}>Bấm vào các chỉ báo bên dưới để chọn</span>
                  ) : (
                    customIndicators.map((code) => (
                      <span key={code} className="tv-scr-cp-sel-tag">
                        {formatShortIndicatorName(code)}
                        <button type="button" onClick={() => toggleCustomIndicator(code)} title="Gỡ chỉ báo này">
                          ×
                        </button>
                      </span>
                    ))
                  )}
                  <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 6 }}>
                    {customIndicators.length > 0 && (
                      <button
                        type="button"
                        className="tv-scr-danger-link"
                        onClick={handleClearCustomIndicators}
                        title="Xóa hết danh sách chỉ báo đang chọn"
                      >
                        <Trash2 size={11} /> Xóa hết
                      </button>
                    )}
                    <button
                      type="button"
                      className="tv-scr-cp-save-link"
                      onClick={handleOpenSaveTemplate}
                      disabled={customIndicators.length === 0}
                    >
                      <BookmarkPlus size={11} /> Lưu mẫu
                    </button>
                  </div>
                </div>

                <div className="tv-scr-cp-grid">
                  {filteredCustomIndicators.map((ind) => {
                    const selected = customIndicators.includes(ind.name)
                    return (
                      <button
                        key={ind.name}
                        type="button"
                        className={`tv-scr-cp-pill ${selected ? 'active' : ''}`}
                        onClick={() => toggleCustomIndicator(ind.name)}
                        title={`${ind.title} — ${ind.author || 'TradingView'}`}
                      >
                        {selected ? '✓ ' : '+ '}
                        {ind.name}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}

            {/* TAB 3: Dedicated Saved Templates Manager */}
            {strategyTab === 'SAVED' && (
              <div className="tv-scr-saved-panel">
                {savedTemplates.length === 0 ? (
                  <div className="tv-scr-saved-empty">
                    <Star size={20} color="#f59e0b" style={{ opacity: 0.6 }} />
                    <span>
                      Chưa có mẫu chiến lược nào được lưu. Hãy chọn chiến lược hoặc tự phối chỉ báo rồi bấm{' '}
                      <strong>Lưu mẫu</strong> ở góc trên.
                    </span>
                  </div>
                ) : (
                  <>
                    <div className="tv-scr-saved-head">
                      <span>Bạn có <strong>{savedTemplates.length}</strong> mẫu chiến lược đã lưu</span>
                      {savedTemplates.length >= 2 && (
                        <button
                          type="button"
                          className={`tv-scr-danger-link ${confirmClearSaved ? 'confirming' : ''}`}
                          onClick={handleClearAllSaved}
                        >
                          <Trash2 size={11} />
                          <span>{confirmClearSaved ? 'Bấm lần nữa để xóa tất cả!' : 'Xóa tất cả mẫu'}</span>
                        </button>
                      )}
                    </div>
                    <div className="tv-scr-saved-grid">
                      {savedTemplates.map((tpl) => {
                        const isSelected = activeSavedId === tpl.id
                        const isRenaming = renamingId === tpl.id
                        return (
                          <div key={tpl.id} className={`tv-scr-scard ${isSelected ? 'active' : ''}`}>
                            <div className="tv-scr-scard-top">
                              <Star size={12} color="#f59e0b" style={{ flexShrink: 0 }} />
                              {isRenaming ? (
                                <input
                                  type="text"
                                  className="tv-scr-scard-rename-input"
                                  value={renameDraft}
                                  onChange={(e) => setRenameDraft(e.target.value)}
                                  onKeyDown={(e) => {
                                    if (e.key === 'Enter') handleCommitRename(tpl.id)
                                    if (e.key === 'Escape') setRenamingId(null)
                                  }}
                                  onBlur={() => handleCommitRename(tpl.id)}
                                  autoFocus
                                />
                              ) : (
                                <span className="tv-scr-scard-name">{tpl.name}</span>
                              )}
                            </div>
                            <div className="tv-scr-scard-meta">
                              {(tpl.indicators || []).map(formatShortIndicatorName).join(' + ')}
                              {tpl.useMa100Filter ? ' · MA100↑' : ''} · {tpl.interval || '1D'}
                            </div>
                            <div className="tv-scr-scard-actions">
                              <button
                                type="button"
                                className="tv-scr-scard-btn run"
                                onClick={() => handleLoadAndScanSaved(tpl)}
                              >
                                <Play size={10} /> Quét ngay
                              </button>
                              <button
                                type="button"
                                className="tv-scr-scard-btn"
                                onClick={() => {
                                  applySavedTemplateState(tpl)
                                  showToast(`Đã nạp mẫu "${tpl.name}"`)
                                }}
                              >
                                Nạp mẫu
                              </button>
                              <button
                                type="button"
                                className="tv-scr-scard-icon"
                                title="Đổi tên mẫu"
                                onClick={() => {
                                  setRenamingId(tpl.id)
                                  setRenameDraft(tpl.name)
                                }}
                              >
                                <Pencil size={11} />
                              </button>
                              <button
                                type="button"
                                className="tv-scr-scard-icon danger"
                                title="Xóa mẫu này"
                                onClick={(e) => handleDeleteSaved(e, tpl.id)}
                              >
                                <Trash2 size={11} />
                              </button>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </>
                )}
              </div>
            )}
          </div>
        )}

        {/* Results Table Body */}
        <div className="tv-scr-body">
          {error && <div className="tv-bt-error-banner">{error}</div>}

          {!data && !loading && (
            <div className="tv-scr-empty">
              <Radar size={34} style={{ opacity: 0.35, marginBottom: 8 }} />
              <div className="tv-scr-empty-title">
                Chọn thị trường (VN / Crypto / Mỹ / Forex / Vàng-Dầu) &amp; chiến lược rồi bấm <strong>Quét ngay</strong>
              </div>
              <div className="tv-scr-empty-sub">
                Kết quả lọc sẽ được <strong>giữ nguyên tự động</strong> — khi xem Chart bạn có thể bấm ◀/▶ để lướt từng mã mà không cần lọc lại.
              </div>
            </div>
          )}

          {loading && (
            <div className="tv-scr-empty">
              <div className="tv-scr-spinner" />
              <div className="tv-scr-empty-title" style={{ marginTop: 10 }}>
                Đang quét song song dữ liệu live &amp; tính điểm mua cho từng mã...
              </div>
            </div>
          )}

          {data && !loading && (
            <>
              <div className="tv-scr-summary">
                <span>
                  Đã quét <strong>{data.scanned_count}</strong>
                  {data.universe_total && data.universe_total > data.scanned_count
                    ? `/${data.universe_total}`
                    : ''}{' '}
                  mã
                  {!isGlobalUniverse && data.qualified_count != null
                    ? ` (${data.qualified_count} đạt thanh khoản)`
                    : ''}{' '}
                  · Tìm thấy:{' '}
                  <strong style={{ color: '#089981' }}>{data.matched_count} mã</strong> ({data.interval}
                  {data.use_golden_cross ? ' · GC↑' : data.use_ma100_filter ? ' · MA100↑' : ''}
                  {data.use_vni_regime ? ' · VNI>50' : ''}
                  {data.core5_gate_window > 0 ? ` · 5CB(${data.core5_gate_window}p)` : ''})
                  {scannedAt && (
                    <span style={{ color: '#787b86', marginLeft: 8, fontSize: 11 }}>
                      · Lưu lúc {formatScanTime(scannedAt)}
                    </span>
                  )}
                </span>
                <div className="tv-scr-summary-right">
                  <span className="tv-scr-signal-legend" title="Giải thích màu sắc thẻ trong cột Khớp tín hiệu">
                    <span className="tv-scr-ind-tag fresh">Chỉ báo*</span>
                    <span>Mới bật 1–2 phiên</span>
                    <span className="tv-scr-legend-sep">·</span>
                    <span className="tv-scr-ind-tag">Chỉ báo</span>
                    <span>Đang duy trì tăng</span>
                  </span>
                  <button
                    type="button"
                    className="tv-scr-mini-action"
                    onClick={() => handleScan()}
                    title="Quét lại dữ liệu mới nhất"
                  >
                    <RefreshCw size={11} /> Làm mới
                  </button>
                  <button
                    type="button"
                    className="tv-scr-danger-link"
                    onClick={handleClearResults}
                    title="Xóa danh sách kết quả hiện tại"
                  >
                    <Trash2 size={11} /> Xóa kết quả
                  </button>
                </div>
              </div>

              {data.bot_strategy_id && (
                <div className="tv-scr-bot-banner">
                  <strong className="tv-scr-bot-banner-title">⚡ Đang quét 1:1 bằng Lõi Bot Trade V3.4 Full-Stack Pro</strong>
                  {data.bot_regime_summary && (
                    <span className="tv-scr-bot-banner-sub">· {data.bot_regime_summary}</span>
                  )}
                </div>
              )}

              {data.results.length === 0 ? (
                <div className="tv-scr-empty">
                  {data.regime_blocked ? (
                    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10, maxWidth: 460 }}>
                      <div className="tv-scr-regime-blocked-title">
                        🔴 VN-Index đang dưới MA50 ({data.market_regime?.close} vs MA50 {data.market_regime?.ma50}) — Chế độ Phòng thủ
                      </div>
                      <div className="tv-scr-empty-sub" style={{ lineHeight: 1.5 }}>
                        Bộ lọc Pha Thị Trường đã tự động chặn tín hiệu mua mới để bảo vệ vốn (chính quy tắc này giúp đẩy Win Rate lên 88%–90% và giảm Max DD xuống ~2%).
                      </div>
                      <button
                        type="button"
                        className="tv-scr-mini-action"
                        onClick={() => {
                          setUseVniRegime(false)
                          handleScan({ useVniRegime: false })
                        }}
                      >
                        Tắt khóa VN-Index &amp; Quét tiếp ngay
                      </button>
                    </div>
                  ) : data.bot_strategy_id ? (
                    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8, maxWidth: 520 }}>
                      <div className="tv-scr-bot-banner-title" style={{ fontSize: 13.5, fontWeight: 700 }}>
                        🛡️ Động cơ Bot V3.4 đã quét xong {data.scanned_count} mã — Hiện chưa có điểm vào chuẩn V3.4 trên nến đóng gần nhất
                      </div>
                      {data.bot_regime_summary && (
                        <div className="tv-scr-empty-title" style={{ fontWeight: 500 }}>{data.bot_regime_summary}</div>
                      )}
                      <div className="tv-scr-empty-sub" style={{ lineHeight: 1.5 }}>
                        Bot V3.4 lọc cực kỳ khắt khe (Anti-Chase, Volume≥1×, ADX≥22, ATR≤5%, Khiên vĩ mô &amp; HTF) nên bình quân chỉ nổ ~1–3 tín hiệu/tuần để giữ Win Rate cao &amp; Drawdown thấp. Khi đứng ngoài tức là thị trường chưa đạt điểm vào chuẩn!
                      </div>
                    </div>
                  ) : (
                    <>
                      Không có mã nào thỏa mãn bộ lọc hiện tại. Hãy bấm <strong>Bộ lọc</strong> phía trên để nới điều kiện hoặc đổi chiến lược.
                    </>
                  )}
                </div>
              ) : embeddedMobile ? (
                <div className="tv-scr-mob-cards">
                  {data.results.map((r, rowIdx) => {
                    const highWr = (r.bt_win_rate_pct ?? 0) >= 60
                    const ts = r.trade_setup
                    const orig = getOriginBadge(r.route)
                    const inWl = wlSet.has(r.symbol.toUpperCase())
                    return (
                      <div
                        key={r.symbol}
                        className="tv-scr-mob-card"
                        onClick={() => openWithSetup(r, rowIdx)}
                      >
                        <div className="tv-scr-mob-row1">
                          <div className="tv-scr-mob-sym-grp">
                            <strong className="tv-scr-mob-sym">{r.symbol}</strong>
                            <span className={`tv-wl-origin-badge ${orig.cls}`}>{orig.txt}</span>
                            {r.signal_side === 'SHORT' ? (
                              <span className="tv-scr-ma100-badge" style={{ color: '#fb7185', borderColor: 'rgba(242,54,69,0.5)', background: 'rgba(242,54,69,0.16)', fontWeight: 700 }}>
                                SHORT ↓
                              </span>
                            ) : data?.trade_direction === 'BOTH' ? (
                              <span className="tv-scr-ma100-badge" style={{ color: '#34d399', borderColor: 'rgba(16,185,129,0.5)', background: 'rgba(16,185,129,0.16)', fontWeight: 700 }}>
                                LONG ↑
                              </span>
                            ) : null}
                            {r.htf_trend && (
                              <span className="tv-scr-ma100-badge" style={{ color: r.htf_trend === 'UP' ? '#38bdf8' : '#fb923c', borderColor: 'rgba(56,189,248,0.4)' }}>
                                {data?.htf_trend_filter || 'HTF'}{r.htf_trend === 'UP' ? '↑' : '↓'}
                              </span>
                            )}
                            {r.golden_cross ? (
                              <span className="tv-scr-ma100-badge" style={{ color: '#facc15', borderColor: 'rgba(250,204,21,0.45)', background: 'rgba(250,204,21,0.12)' }}>
                                GC↑
                              </span>
                            ) : r.above_ma100 ? (
                              <span className="tv-scr-ma100-badge">MA100↑</span>
                            ) : null}
                            {r.core5_recent_max >= 4 && (
                              <span className="tv-scr-ma100-badge" style={{ color: '#38bdf8', borderColor: 'rgba(56,189,248,0.45)', background: 'rgba(56,189,248,0.12)' }}>
                                5CB {r.core5_recent_max}/5
                              </span>
                            )}
                          </div>
                          <div className="tv-scr-mob-px-grp">
                            <strong className="tv-scr-mob-px">{formatMarketPrice(r.close, r.symbol)}</strong>
                            <span className={`tv-scr-mob-chg ${r.pct_1d >= 0 ? 'up' : 'down'}`}>
                              {r.pct_1d >= 0 ? '+' : ''}
                              {r.pct_1d}%
                            </span>
                            {onToggleWatchlist && (
                              <button
                                type="button"
                                className={`tv-scr-wl-btn ${inWl ? 'in-wl' : ''}`}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  onToggleWatchlist(r.symbol, 'toggle')
                                }}
                                aria-label="Watchlist"
                              >
                                {inWl ? <Check size={12} /> : <Plus size={12} />}
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="tv-scr-mob-row2">
                          <span className={`tv-scr-score ${r.matched_count === r.total_indicators ? 'perfect' : ''}`}>
                            {r.matched_count}/{r.total_indicators}
                          </span>
                          <span className="tv-scr-inds-list">
                            {r.matched_indicators.map((ind) => {
                              const isFresh = r.fresh_indicators.includes(ind)
                              return (
                                <span key={ind} className={`tv-scr-ind-tag ${isFresh ? 'fresh' : ''}`}>
                                  {ind}
                                  {isFresh ? '*' : ''}
                                </span>
                              )
                            })}
                          </span>
                        </div>

                        {ts && (
                          <div className="tv-scr-mob-setup">
                            <span className={`tv-scr-setup-tag ${ts.status === 'BUY_ZONE' ? 'buy' : ts.status === 'SHORT_ZONE' ? 'short' : 'wait'}`}>
                              {ts.status === 'BUY_ZONE' ? 'Vùng mua' : ts.status === 'SHORT_ZONE' ? 'Vùng Short' : (ts.status_label || 'Chờ chỉnh')}
                            </span>
                            <span className="tv-scr-setup-entry">
                              {formatMarketPrice(ts.entry_low, r.symbol)}–{formatMarketPrice(ts.entry_high, r.symbol)}
                            </span>
                            <span className="tv-scr-setup-sl">SL {formatMarketPrice(ts.stop_loss, r.symbol)}</span>
                            <span className="tv-scr-setup-tp">TP {formatMarketPrice(ts.tp1, r.symbol)}</span>
                          </div>
                        )}

                        <div className="tv-scr-mob-row3">
                          <div className="tv-scr-mob-bt">
                            {r.bt_return_pct != null ? (
                              <>
                                <span className={r.bt_return_pct >= 0 ? 'up' : 'down'} style={{ fontWeight: 700 }}>
                                  BT {r.bt_return_pct >= 0 ? '+' : ''}
                                  {r.bt_return_pct}%
                                </span>
                                {r.bt_profit_factor != null && r.bt_profit_factor > 0 && (
                                  <span className={`tv-scr-wr-pill ${r.bt_profit_factor >= 1.2 ? 'high' : ''}`}>
                                    PF {r.bt_profit_factor >= 99 ? '∞' : r.bt_profit_factor}
                                  </span>
                                )}
                                {highWr && <span className="tv-scr-wr-pill high">Thắng {r.bt_win_rate_pct}%</span>}
                                {r.bt_trades != null && <span className="tv-scr-bt-meta">{r.bt_trades}L</span>}
                              </>
                            ) : (
                              <span style={{ color: '#787b86', fontSize: 11 }}>
                                Vol {r.vol_ratio > 0 ? `${r.vol_ratio}x` : '—'}
                              </span>
                            )}
                          </div>
                          <span className="tv-scr-open-btn">
                            <ExternalLink size={12} /> Xem Chart
                          </span>
                        </div>
                      </div>
                    )
                  })}
                </div>
              ) : (
                <div className="tv-scr-table-wrap">
                  <table className="tv-trades-table tv-scr-table">
                    <thead>
                      <tr>
                        <th>Mã</th>
                        <th>Giá</th>
                        <th>% 1D</th>
                        <th>% 5D</th>
                        <th>Khớp tín hiệu</th>
                        <th>Điểm mua gợi ý (MUA · SL · TP)</th>
                        <th>Vol / TB20</th>
                        <th>Kiểm chứng 18T</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.results.map((r, rowIdx) => {
                        const highWr = (r.bt_win_rate_pct ?? 0) >= 60
                        const ts = r.trade_setup
                        const orig = getOriginBadge(r.route)
                        return (
                          <tr
                            key={r.symbol}
                            className="tv-scr-tr"
                            onClick={() => openWithSetup(r, rowIdx)}
                            title="Bấm để mở biểu đồ, tự vẽ Vùng Mua / SL / TP & lướt ◀/▶ các mã đã lọc"
                          >
                            <td>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                                <StockLogo symbol={r.symbol} size="mini" />
                                <strong className="tv-scr-sym-ticker">{r.symbol}</strong>
                                <span className={`tv-wl-origin-badge ${orig.cls}`}>{orig.txt}</span>
                                {r.signal_side === 'SHORT' ? (
                                  <span
                                    className="tv-scr-ma100-badge"
                                    style={{ color: '#fb7185', borderColor: 'rgba(242,54,69,0.5)', background: 'rgba(242,54,69,0.16)', fontWeight: 700 }}
                                    title="Tín hiệu Bán khống (SHORT) thuận xu hướng giảm"
                                  >
                                    SHORT ↓
                                  </span>
                                ) : data?.trade_direction === 'BOTH' ? (
                                  <span
                                    className="tv-scr-ma100-badge"
                                    style={{ color: '#34d399', borderColor: 'rgba(16,185,129,0.5)', background: 'rgba(16,185,129,0.16)', fontWeight: 700 }}
                                    title="Tín hiệu Mua tăng (LONG) thuận xu hướng tăng"
                                  >
                                    LONG ↑
                                  </span>
                                ) : null}
                                {r.htf_trend && (
                                  <span
                                    className="tv-scr-ma100-badge"
                                    style={{ color: r.htf_trend === 'UP' ? '#38bdf8' : '#fb923c', borderColor: 'rgba(56,189,248,0.4)' }}
                                    title={`Xu hướng khung lớn ${data?.htf_trend_filter || 'HTF'}: ${r.htf_trend}`}
                                  >
                                    {data?.htf_trend_filter || 'HTF'}{r.htf_trend === 'UP' ? '↑' : '↓'}
                                  </span>
                                )}
                                {r.golden_cross ? (
                                  <span
                                    className="tv-scr-ma100-badge"
                                    style={{ color: '#facc15', borderColor: 'rgba(250,204,21,0.45)', background: 'rgba(250,204,21,0.12)' }}
                                    title="Golden Cross: Giá > MA200 và MA50 > MA200 (Uptrend dài hạn chuẩn quỹ)"
                                  >
                                    GC↑
                                  </span>
                                ) : r.above_ma100 ? (
                                  <span className="tv-scr-ma100-badge" title="Giá đang nằm trên MA100 (Uptrend)">
                                    MA100↑
                                  </span>
                                ) : null}
                                {r.core5_recent_max >= 4 && (
                                  <span
                                    className="tv-scr-ma100-badge"
                                    style={{ color: '#38bdf8', borderColor: 'rgba(56,189,248,0.45)', background: 'rgba(56,189,248,0.12)' }}
                                    title={`Tầng 1 Lọc kép: Bộ 5 chỉ báo (BB, SAR, MACD MTF, Weis Wave, TSI) đạt đỉnh ${r.core5_recent_max}/5 trong ${r.core5_gate_window || 20} phiên gần nhất`}
                                  >
                                    5CB {r.core5_recent_max}/5
                                  </span>
                                )}
                              </div>
                            </td>
                            <td>{formatMarketPrice(r.close, r.symbol)}</td>
                            <td className={r.pct_1d >= 0 ? 'up' : 'down'}>
                              {r.pct_1d >= 0 ? '+' : ''}
                              {r.pct_1d}%
                            </td>
                            <td className={r.pct_5d >= 0 ? 'up' : 'down'}>
                              {r.pct_5d >= 0 ? '+' : ''}
                              {r.pct_5d}%
                            </td>
                            <td>
                              <div className="tv-scr-match-cell">
                                <span className={`tv-scr-score ${r.matched_count === r.total_indicators ? 'perfect' : ''}`}>
                                  {r.matched_count}/{r.total_indicators}
                                </span>
                                <span className="tv-scr-inds-list">
                                  {r.matched_indicators.map((ind) => {
                                    const isFresh = r.fresh_indicators.includes(ind)
                                    return (
                                      <span
                                        key={ind}
                                        className={`tv-scr-ind-tag ${isFresh ? 'fresh' : ''}`}
                                        title={
                                          isFresh
                                            ? `${ind}: Tín hiệu MỚI BẬT trong 1–2 phiên gần nhất`
                                            : `${ind}: Đang duy trì tín hiệu Tăng / Mua từ các phiên trước`
                                        }
                                      >
                                        {ind}
                                        {isFresh ? '*' : ''}
                                      </span>
                                    )
                                  })}
                                  {Array.isArray(r.mtf_status) && r.mtf_status.length > 1 && (
                                    <span className="tv-scr-mtf-badges">
                                      {r.mtf_status.map((st) => (
                                        <span
                                          key={st.interval}
                                          className={`tv-scr-mtf-tag ${st.matched ? 'ok' : 'no'}`}
                                          title={`Khung ${st.interval}: ${st.matched ? 'Đồng thuận' : 'Chưa khớp'} (${st.match_pct}%)`}
                                        >
                                          {st.interval}
                                          {st.matched ? '✓' : '·'}
                                        </span>
                                      ))}
                                    </span>
                                  )}
                                </span>
                                {r.bot_reason && (
                                  <div
                                    style={{ fontSize: 10.5, color: '#9ca3af', marginTop: 3, lineHeight: 1.35 }}
                                    title={r.bot_reason}
                                  >
                                    {r.bot_reason}
                                  </div>
                                )}
                              </div>
                            </td>
                            <td>
                              {ts ? (
                                <div className="tv-scr-setup-cell" title={ts.note}>
                                  <span className={`tv-scr-setup-tag ${ts.status === 'BUY_ZONE' ? 'buy' : ts.status === 'SHORT_ZONE' ? 'short' : 'wait'}`}>
                                    {ts.status === 'BUY_ZONE' ? 'Vùng mua' : ts.status === 'SHORT_ZONE' ? 'Vùng Short' : (ts.status_label || 'Chờ chỉnh')}
                                  </span>
                                  <span className="tv-scr-setup-entry">
                                    {formatMarketPrice(ts.entry_low, r.symbol)}–{formatMarketPrice(ts.entry_high, r.symbol)}
                                  </span>
                                  <span className="tv-scr-setup-sl">
                                    SL {formatMarketPrice(ts.stop_loss, r.symbol)}
                                  </span>
                                  <span className="tv-scr-setup-tp">
                                    TP {formatMarketPrice(ts.tp1, r.symbol)} (1:{ts.rr_tp2})
                                  </span>
                                </div>
                              ) : (
                                <span style={{ color: '#787b86' }}>—</span>
                              )}
                            </td>
                            <td
                              style={{
                                color: r.vol_ratio >= 1.2 ? '#f59e0b' : undefined,
                                fontWeight: r.vol_ratio >= 1.2 ? 700 : 500,
                              }}
                            >
                              {r.vol_ratio > 0 ? `${r.vol_ratio}x` : '—'}
                              {r.avg_val_bn != null && (
                                <span style={{ color: '#787b86', fontSize: 10, marginLeft: 4 }}>
                                  ({r.avg_val_bn}B)
                                </span>
                              )}
                            </td>
                            <td>
                              {r.bt_return_pct != null ? (
                                <div className="tv-scr-bt-cell">
                                  <span className={r.bt_return_pct >= 0 ? 'up' : 'down'} style={{ fontWeight: 700 }}>
                                    {r.bt_return_pct >= 0 ? '+' : ''}
                                    {r.bt_return_pct}%
                                  </span>
                                  {r.bt_profit_factor != null && r.bt_profit_factor > 0 && (
                                    <span className={`tv-scr-wr-pill ${r.bt_profit_factor >= 1.2 ? 'high' : ''}`}>
                                      PF {r.bt_profit_factor >= 99 ? '∞' : r.bt_profit_factor}
                                    </span>
                                  )}
                                  {highWr && (
                                    <span className="tv-scr-wr-pill high" title="Tỷ lệ thắng lịch sử cao">
                                      Thắng {r.bt_win_rate_pct}%
                                    </span>
                                  )}
                                  {r.bt_trades != null && <span className="tv-scr-bt-meta">{r.bt_trades}L</span>}
                                </div>
                              ) : (
                                <span style={{ color: '#787b86' }}>—</span>
                              )}
                            </td>
                            <td>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                                {onToggleWatchlist && (
                                  <button
                                    type="button"
                                    className={`tv-scr-wl-btn ${wlSet.has(r.symbol.toUpperCase()) ? 'in-wl' : ''}`}
                                    onClick={(e) => {
                                      e.stopPropagation()
                                      onToggleWatchlist(r.symbol, 'toggle')
                                    }}
                                    title={
                                      wlSet.has(r.symbol.toUpperCase())
                                        ? 'Đã có trong Watchlist (Bấm để bỏ)'
                                        : 'Thêm vào Watchlist theo dõi'
                                    }
                                  >
                                    {wlSet.has(r.symbol.toUpperCase()) ? <Check size={11} /> : <Plus size={11} />}
                                  </button>
                                )}
                                <button
                                  type="button"
                                  className="tv-scr-open-btn"
                                  onClick={(e) => {
                                    e.stopPropagation()
                                    openWithSetup(r, rowIdx)
                                  }}
                                  title="Mở biểu đồ và vẽ trực tiếp Vùng Mua / Cắt Lỗ / Chốt Lời"
                                >
                                  <ExternalLink size={12} /> Vẽ Chart
                                </button>
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </WrapperTag>
  )
}
