import React, { useState, useMemo } from 'react'
import {
  X,
  Radar,
  Play,
  Sparkles,
  ExternalLink,
  Filter,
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
} from 'lucide-react'
import { runSignalScreener } from '../api/stockApi'
import { formatMarketPrice } from '../utils/marketMeta'
import { AVAILABLE_INDICATORS } from './IndicatorsModal'
import {
  loadSavedScreenerTemplates,
  saveScreenerTemplate,
  deleteScreenerTemplate,
  generateStrategyNameSuggestions,
} from '../utils/strategyPresetsStorage'

const NON_TRADABLE = new Set(['VOL', 'VOLUME_PROFILE', 'ADX_DI_BO', 'MACD'])

const ALL_SCREENER_INDICATORS = AVAILABLE_INDICATORS.filter((ind) => !NON_TRADABLE.has(ind.name))
const OVERLAY_IND_COUNT = ALL_SCREENER_INDICATORS.filter((i) => i.isOverlay).length
const SUB_IND_COUNT = ALL_SCREENER_INDICATORS.length - OVERLAY_IND_COUNT

const UNIVERSES = [
  { id: 'VN_MARKET', label: 'Toàn thị trường VN (Chuẩn)' },
  { id: 'WATCHLIST', label: 'Watchlist của tôi' },
  { id: 'VN30', label: 'VN30' },
  { id: 'BANKING', label: 'Ngân hàng' },
  { id: 'SECURITIES', label: 'Chứng khoán' },
  { id: 'REAL_ESTATE', label: 'Bất động sản' },
  { id: 'TECH_ENERGY', label: 'CNTT & Dầu khí' },
  { id: 'CRYPTO', label: 'Crypto Top 20' },
  { id: 'US_STOCKS', label: 'Cổ phiếu Mỹ Top 20' },
]

const PRESET_SORT_OPTIONS = [
  { id: 'win_rate', label: 'Win Rate ↓' },
  { id: 'profit', label: 'Lợi nhuận / PF ↓' },
  { id: 'low_dd', label: 'An toàn (DD thấp)' },
  { id: 'balanced', label: 'Cân bằng (Điểm TB)' },
]

// Benchmark-backed 1D strategies across 68 liquid VN stocks (2Y, T+2.5 + fees/tax)
const STRATEGY_PRESETS = [
  {
    id: 'pullback_alpha_crsi',
    label: 'AlphaTrend + Connors RSI',
    color: '#22c55e',
    indicators: ['ALPHA_TREND', 'CONNORS_RSI'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
    benchWinRate: 60.6,
    benchPF: 1.00,
    benchAvgRet: 0.0,
    benchMaxDD: 13.8,
    benchTrades: 505,
  },
  {
    id: 'pullback_obv_crsi',
    label: 'OBV + Connors RSI',
    color: '#34d399',
    indicators: ['OBV', 'CONNORS_RSI'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
    benchWinRate: 56.8,
    benchPF: 0.86,
    benchAvgRet: -4.9,
    benchMaxDD: 21.0,
    benchTrades: 997,
  },
  {
    id: 'pullback_adl_wr',
    label: 'A/D Line + Williams %R',
    color: '#10b981',
    indicators: ['AD_LINE', 'WR'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
    benchWinRate: 50.6,
    benchPF: 0.86,
    benchAvgRet: -1.5,
    benchMaxDD: 11.1,
    benchTrades: 81,
  },
  {
    id: 'pullback_adl_zscore',
    label: 'A/D Line + Z-Score [QuantNomad]',
    color: '#2dd4bf',
    indicators: ['AD_LINE', 'ZSCORE'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
    benchWinRate: 50.0,
    benchPF: 0.99,
    benchAvgRet: -0.1,
    benchMaxDD: 9.7,
    benchTrades: 46,
  },
  {
    id: 'pullback_hull_wr',
    label: 'Hull Suite + Williams %R',
    color: '#38bdf8',
    indicators: ['HULL_SUITE', 'WR'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
    benchWinRate: 48.0,
    benchPF: 0.85,
    benchAvgRet: -2.7,
    benchMaxDD: 16.9,
    benchTrades: 248,
  },
  {
    id: 'supertrend_pure',
    label: 'SuperTrend ATR (Gồng sóng)',
    color: '#089981',
    indicators: ['SUPERTREND'],
    defaultMa100: false,
    exitMode: 'supertrend',
    benchWinRate: 33.5,
    benchPF: 1.37,
    benchAvgRet: 12.7,
    benchMaxDD: 26.1,
    benchTrades: 394,
  },
  {
    id: 'alphatrend_pure',
    label: 'AlphaTrend [KivancOzbilgic]',
    color: '#06b6d4',
    indicators: ['ALPHA_TREND'],
    defaultMa100: false,
    exitMode: 'selected_bearish',
    benchWinRate: 33.5,
    benchPF: 1.22,
    benchAvgRet: 8.7,
    benchMaxDD: 30.7,
    benchTrades: 499,
  },
  {
    id: 'ichimoku_pure',
    label: 'Mây Ichimoku Cloud',
    color: '#60a5fa',
    indicators: ['ICHIMOKU'],
    defaultMa100: false,
    exitMode: 'selected_bearish',
    benchWinRate: 31.6,
    benchPF: 1.27,
    benchAvgRet: 8.4,
    benchMaxDD: 26.2,
    benchTrades: 656,
  },
  {
    id: 'st_cmf_ma100',
    label: 'SuperTrend + CMF',
    color: '#818cf8',
    indicators: ['SUPERTREND', 'CMF'],
    defaultMa100: true,
    exitMode: 'supertrend',
    benchWinRate: 31.5,
    benchPF: 1.22,
    benchAvgRet: 6.4,
    benchMaxDD: 26.1,
    benchTrades: 375,
  },
  {
    id: 'hull_alpha',
    label: 'Hull Suite + AlphaTrend',
    color: '#fb923c',
    indicators: ['HULL_SUITE', 'ALPHA_TREND'],
    defaultMa100: true,
    exitMode: 'selected_bearish',
    benchWinRate: 29.8,
    benchPF: 1.10,
    benchAvgRet: 3.0,
    benchMaxDD: 26.7,
    benchTrades: 426,
  },
  {
    id: 'ut_bot_qqe',
    label: 'UT Bot + QQE Mod (Crypto/US)',
    color: '#f59e0b',
    indicators: ['UT_BOT', 'QQE_MOD'],
    defaultMa100: false,
    exitMode: 'selected_bearish',
    benchWinRate: 28.5,
    benchPF: 0.87,
    benchAvgRet: -6.5,
    benchMaxDD: 30.2,
    benchTrades: 1051,
  },
  {
    id: 'chart',
    label: 'Chỉ báo đang bật trên Chart',
    badge: 'Đang dùng',
    color: '#2962ff',
    indicators: [],
    defaultMa100: false,
    exitMode: 'auto',
    isUtility: true,
  },
  {
    id: 'custom',
    label: `Tự chọn (${ALL_SCREENER_INDICATORS.length} chỉ báo)`,
    badge: 'Tùy chỉnh',
    color: '#a855f7',
    indicators: [],
    defaultMa100: true,
    exitMode: 'auto',
    isUtility: true,
  },
]

function getPresetBadge(p, sortMode) {
  if (p.isUtility) return p.badge
  if (sortMode === 'profit') {
    const retTxt = `${p.benchAvgRet >= 0 ? '+' : ''}${p.benchAvgRet.toFixed(1)}%`
    return `PF ${p.benchPF.toFixed(2)} · ${retTxt}`
  }
  if (sortMode === 'low_dd') {
    return `DD ${p.benchMaxDD.toFixed(1)}% · Win ${p.benchWinRate.toFixed(0)}%`
  }
  if (sortMode === 'balanced') {
    return `Win ${p.benchWinRate.toFixed(0)}% · PF ${p.benchPF.toFixed(2)}`
  }
  // Default: win_rate
  return `Win ${p.benchWinRate.toFixed(1)}%`
}

export default function ScreenerModal({
  isOpen,
  onClose,
  watchlistSymbols = [],
  activeChartIndicators = [],
  onSelectSymbol,
  onApplyTradeSetup,
  onToggleWatchlist,
}) {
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

  const [universe, setUniverse] = useState('VN_MARKET')
  const [presetId, setPresetId] = useState('pullback_alpha_crsi')
  const [presetSortMode, setPresetSortMode] = useState('win_rate')
  const [customIndicators, setCustomIndicators] = useState(['ALPHA_TREND', 'CONNORS_RSI'])
  const [customSearch, setCustomSearch] = useState('')
  const [customCategory, setCustomCategory] = useState('ALL')

  const [interval, setInterval] = useState('1D')
  const [minMatchPct, setMinMatchPct] = useState(50)
  const [minLiqBn, setMinLiqBn] = useState(15)
  const [qualityOnly, setQualityOnly] = useState(true)

  // New Win-Rate & Signal Quality Controls
  const [useMa100Filter, setUseMa100Filter] = useState(true)
  const [minWinRatePct, setMinWinRatePct] = useState(50)
  const [profitableOnly, setProfitableOnly] = useState(false)
  const [freshOnly, setFreshOnly] = useState(false)
  const [sortBy, setSortBy] = useState('win_rate')

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [data, setData] = useState(null)

  // User-saved custom strategy templates
  const [savedTemplates, setSavedTemplates] = useState(() => loadSavedScreenerTemplates())
  const [activeSavedId, setActiveSavedId] = useState(null)
  const [isSavingTemplate, setIsSavingTemplate] = useState(false)
  const [templateNameDraft, setTemplateNameDraft] = useState('')
  const [saveToast, setSaveToast] = useState('')

  const sortedPresets = useMemo(() => {
    const core = STRATEGY_PRESETS.filter((p) => !p.isUtility)
    const utils = STRATEGY_PRESETS.filter((p) => p.isUtility)
    const copy = [...core]
    if (presetSortMode === 'profit') {
      copy.sort((a, b) => b.benchPF - a.benchPF || b.benchAvgRet - a.benchAvgRet)
    } else if (presetSortMode === 'low_dd') {
      copy.sort((a, b) => a.benchMaxDD - b.benchMaxDD || b.benchWinRate - a.benchWinRate)
    } else if (presetSortMode === 'balanced') {
      const score = (x) => x.benchPF * 30 + x.benchWinRate * 0.65 + x.benchAvgRet * 1.4 - x.benchMaxDD * 0.55
      copy.sort((a, b) => score(b) - score(a))
    } else {
      // Default: Win Rate descending, tie-break by PF
      copy.sort((a, b) => b.benchWinRate - a.benchWinRate || b.benchPF - a.benchPF)
    }
    return [...copy, ...utils]
  }, [presetSortMode])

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

  if (!isOpen) return null

  const isGlobalUniverse = universe === 'CRYPTO' || universe === 'US_STOCKS'
  const activePreset = STRATEGY_PRESETS.find((p) => p.id === presetId) || STRATEGY_PRESETS[0]

  const resolveIndicators = (pid) => {
    if (pid === 'custom') {
      return customIndicators.length > 0 ? customIndicators : ['OBV', 'WR']
    }
    if (pid === 'chart' && chartTradable.length > 0) {
      return chartTradable
    }
    const pObj = STRATEGY_PRESETS.find((p) => p.id === pid) || STRATEGY_PRESETS[0]
    return pObj.indicators.length > 0 ? pObj.indicators : ['AD_LINE', 'WR']
  }

  const resolvedIndicators = resolveIndicators(presetId)

  const handleSelectPreset = (p) => {
    setPresetId(p.id)
    setActiveSavedId(null)
    if (p.id !== 'custom') {
      setUseMa100Filter(Boolean(p.defaultMa100))
    }
  }

  const nameSuggestions = generateStrategyNameSuggestions({
    indicators: resolvedIndicators,
    useMa100: useMa100Filter,
    exitMode: activePreset?.exitMode || 'auto',
    interval,
    universe,
    minWinRatePct,
  })

  const handleOpenSaveTemplate = () => {
    const firstSuggested = nameSuggestions[0] || `Chiến lược ${resolvedIndicators.join(' + ')}`
    setTemplateNameDraft(firstSuggested)
    setIsSavingTemplate(true)
  }

  const handleConfirmSaveTemplate = () => {
    const name = templateNameDraft.trim() || nameSuggestions[0] || 'Mẫu chiến lược của tôi'
    const updated = saveScreenerTemplate({
      name,
      indicators: [...resolvedIndicators],
      universe,
      interval,
      useMa100Filter,
      exitMode: activePreset?.exitMode || 'auto',
      minMatchPct,
      minWinRatePct,
      profitableOnly,
      freshOnly,
      sortBy,
      minLiqBn,
      qualityOnly,
    })
    setSavedTemplates(updated)
    const savedObj = updated.find((t) => t.name.toLowerCase() === name.toLowerCase())
    if (savedObj) setActiveSavedId(savedObj.id)
    setIsSavingTemplate(false)
    setSaveToast(`Đã lưu mẫu "${name}"`)
    setTimeout(() => setSaveToast(''), 2600)
  }

  const handleLoadSavedTemplate = (tpl) => {
    if (!tpl) return
    setActiveSavedId(tpl.id)
    setPresetId('custom')
    if (Array.isArray(tpl.indicators) && tpl.indicators.length > 0) {
      setCustomIndicators([...tpl.indicators])
    }
    if (tpl.universe) setUniverse(tpl.universe)
    if (tpl.interval) setInterval(tpl.interval)
    if (typeof tpl.useMa100Filter === 'boolean') setUseMa100Filter(tpl.useMa100Filter)
    if (tpl.minMatchPct != null) setMinMatchPct(Number(tpl.minMatchPct))
    if (tpl.minWinRatePct != null) setMinWinRatePct(Number(tpl.minWinRatePct))
    if (typeof tpl.profitableOnly === 'boolean') setProfitableOnly(tpl.profitableOnly)
    if (typeof tpl.freshOnly === 'boolean') setFreshOnly(tpl.freshOnly)
    if (tpl.sortBy) setSortBy(tpl.sortBy)
    if (tpl.minLiqBn != null) setMinLiqBn(Number(tpl.minLiqBn))
    if (typeof tpl.qualityOnly === 'boolean') setQualityOnly(tpl.qualityOnly)
  }

  const handleDeleteSavedTemplate = (e, id) => {
    e.stopPropagation()
    const updated = deleteScreenerTemplate(id)
    setSavedTemplates(updated)
    if (activeSavedId === id) setActiveSavedId(null)
  }

  const toggleCustomIndicator = (code) => {
    setCustomIndicators((prev) => {
      if (prev.includes(code)) {
        return prev.length > 1 ? prev.filter((x) => x !== code) : prev
      }
      if (prev.length >= 6) return [...prev.slice(1), code]
      return [...prev, code]
    })
  }

  const handleScan = async (overridePresetId = null, overrideUniverse = null) => {
    const pid = overridePresetId || presetId
    const uni = overrideUniverse || universe
    const pObj = STRATEGY_PRESETS.find((p) => p.id === pid) || STRATEGY_PRESETS[0]
    const inds = resolveIndicators(pid)

    const isGlob = uni === 'CRYPTO' || uni === 'US_STOCKS'
    setLoading(true)
    setError(null)
    try {
      const res = await runSignalScreener({
        symbols: uni === 'WATCHLIST' ? watchlistSymbols : [],
        universe: uni,
        indicators: inds,
        interval,
        min_match_pct: Number(minMatchPct),
        min_liquidity_bn: isGlob ? 0 : Number(minLiqBn),
        min_price_vnd: isGlob || !qualityOnly ? 0 : 10000,
        min_avg_vol: isGlob || !qualityOnly ? 0 : 300000,
        quality_only: !isGlob && qualityOnly,
        include_backtest: true,
        use_ma100_filter: Boolean(useMa100Filter),
        exit_mode: pObj.exitMode || 'auto',
        min_win_rate_pct: Number(minWinRatePct),
        profitable_only: Boolean(profitableOnly),
        fresh_only: Boolean(freshOnly),
        sort_by: sortBy,
      })
      setData(res)
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Lỗi khi quét tín hiệu.')
    } finally {
      setLoading(false)
    }
  }

  const openWithSetup = (r) => {
    const stratLabel =
      presetId === 'custom'
        ? resolvedIndicators.join(' + ')
        : activePreset?.label || resolvedIndicators.join(' + ')
    if (onApplyTradeSetup && r.trade_setup) {
      onApplyTradeSetup({
        symbol: r.symbol,
        interval: data?.interval || interval,
        strategyLabel: stratLabel,
        indicators: data?.indicators || resolvedIndicators,
        useMa100: Boolean(data?.use_ma100_filter ?? useMa100Filter),
        trade_setup: r.trade_setup,
        bt_win_rate_pct: r.bt_win_rate_pct,
        bt_return_pct: r.bt_return_pct,
      })
    } else {
      onSelectSymbol?.(r.symbol)
    }
    onClose?.()
  }

  return (
    <div className="tv-modal-backdrop" onClick={onClose}>
      <div className="tv-modal-box tv-screener-modal" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="tv-modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Radar size={18} style={{ color: '#2962ff' }} />
            <span className="tv-modal-title">
              Bộ lọc Tín hiệu Pro ({ALL_SCREENER_INDICATORS.length} Chỉ báo + Lọc Win Rate &amp; MA100)
            </span>
          </div>
          <button type="button" className="tv-modal-close" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        {/* Filter Controls */}
        <div className="tv-scr-controls">
          {/* Universe Chips */}
          <div className="tv-scr-row">
            <span className="tv-scr-lbl">Nhóm mã:</span>
            <div className="tv-scr-chips">
              {UNIVERSES.map((u) => (
                <button
                  key={u.id}
                  type="button"
                  className={`tv-scr-chip ${universe === u.id ? 'active' : ''}`}
                  onClick={() => setUniverse(u.id)}
                >
                  {u.label}
                  {u.id === 'WATCHLIST' && ` (${watchlistSymbols.length})`}
                </button>
              ))}
            </div>
          </div>

          {/* Strategy Preset Chips + Sort Selector */}
          <div className="tv-scr-row tv-scr-preset-header-row">
            <span className="tv-scr-lbl">Bộ chỉ báo:</span>
            <div className="tv-scr-preset-sortbar">
              <span className="tv-scr-sort-hint">Xếp chiến lược theo:</span>
              {PRESET_SORT_OPTIONS.map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className={`tv-scr-sort-pill ${presetSortMode === opt.id ? 'active' : ''}`}
                  onClick={() => setPresetSortMode(opt.id)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="tv-scr-row">
            <span className="tv-scr-lbl" />
            <div className="tv-scr-chips">
              {sortedPresets.map((p) => {
                const disabled = p.id === 'chart' && chartTradable.length === 0
                const badgeText = getPresetBadge(p, presetSortMode)
                return (
                  <button
                    key={p.id}
                    type="button"
                    disabled={disabled}
                    className={`tv-scr-preset ${presetId === p.id ? 'active' : ''}`}
                    style={
                      presetId === p.id
                        ? { borderColor: p.color, backgroundColor: `${p.color}22`, color: '#f0f3fa' }
                        : undefined
                    }
                    onClick={() => handleSelectPreset(p)}
                    title={
                      p.id === 'chart'
                        ? chartTradable.length > 0
                          ? `Dùng ${chartTradable.join(', ')}`
                          : 'Chưa có chỉ báo tín hiệu nào trên biểu đồ'
                        : p.id === 'custom'
                        ? 'Tự do phối hợp 1–6 chỉ báo bất kỳ trong toàn bộ 66 chỉ báo TradingView'
                        : `${p.indicators.join(' + ')}${p.defaultMa100 ? ' + MA100' : ''} | Benchmark 68 mã VN (1D, 2Y): Win ${p.benchWinRate}% · PF ${p.benchPF} · Lãi TB ${p.benchAvgRet >= 0 ? '+' : ''}${p.benchAvgRet}% · Max DD ${p.benchMaxDD}% (${p.benchTrades} lệnh)`
                    }
                  >
                    {p.id === 'custom' ? (
                      <Sliders size={11} style={{ color: p.color }} />
                    ) : (
                      <Sparkles size={11} style={{ color: p.color }} />
                    )}
                    <span>{p.label}</span>
                    <span className="tv-scr-badge">{badgeText}</span>
                  </button>
                )
              })}
            </div>
          </div>

          {/* User-Saved Strategy Templates Row */}
          {savedTemplates.length > 0 && (
            <div className="tv-scr-row">
              <span className="tv-scr-lbl" style={{ color: '#fbbf24' }}>
                Mẫu đã lưu:
              </span>
              <div className="tv-scr-chips">
                {savedTemplates.map((tpl) => {
                  const isSelected = activeSavedId === tpl.id
                  return (
                    <div
                      key={tpl.id}
                      className={`tv-scr-saved-chip ${isSelected ? 'active' : ''}`}
                      onClick={() => handleLoadSavedTemplate(tpl)}
                      title={`${(tpl.indicators || []).join(' + ')}${tpl.useMa100Filter ? ' + MA100' : ''} · ${tpl.interval || '1D'} · Win≥${tpl.minWinRatePct || 0}%`}
                    >
                      <Star size={11} style={{ color: '#f59e0b', flexShrink: 0 }} />
                      <span>{tpl.name}</span>
                      <span className="tv-scr-badge">
                        {tpl.interval || '1D'}
                        {tpl.useMa100Filter ? ' · MA100' : ''}
                      </span>
                      <button
                        type="button"
                        className="tv-scr-saved-del"
                        onClick={(e) => handleDeleteSavedTemplate(e, tpl.id)}
                        title="Xóa mẫu đã lưu này"
                      >
                        ×
                      </button>
                    </div>
                  )
                })}
              </div>
            </div>
          )}

          {/* Custom 66-Indicator Picker Drawer */}
          {presetId === 'custom' && (
            <div className="tv-scr-custom-picker">
              <div className="tv-scr-cp-head">
                <div className="tv-scr-cp-search">
                  <Search size={12} />
                  <input
                    type="text"
                    value={customSearch}
                    onChange={(e) => setCustomSearch(e.target.value)}
                    placeholder="Tìm trong 66 chỉ báo hoặc tên tác giả (LazyBear, QuantNomad, Everget, InSilico...)..."
                  />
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
                <span className="tv-scr-cp-count">
                  Đã chọn: <strong>{customIndicators.length}/6</strong>
                </span>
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

          {/* Row 3: Win-Rate, Trend & Quality Controls */}
          <div className="tv-scr-actions-bar">
            <div className="tv-scr-mini-params">
              <label>
                Khung:
                <select value={interval} onChange={(e) => setInterval(e.target.value)}>
                  <option value="1D">1D (Ngày)</option>
                  <option value="1W">1W (Tuần)</option>
                  <option value="4h">4h</option>
                  <option value="1h">1h</option>
                </select>
              </label>

              <label>
                Khớp:
                <select value={minMatchPct} onChange={(e) => setMinMatchPct(Number(e.target.value))}>
                  <option value={100}>100% (Tuyệt đối)</option>
                  <option value={80}>≥ 80% (Chặt)</option>
                  <option value={60}>≥ 60% (Cân bằng)</option>
                  <option value={50}>≥ 50% (Rộng)</option>
                </select>
              </label>

              <label title="Chỉ giữ các mã có tỷ lệ thắng Backtest lịch sử đạt ngưỡng này trở lên">
                <Award size={12} color="#22c55e" />
                Win Rate:
                <select value={minWinRatePct} onChange={(e) => setMinWinRatePct(Number(e.target.value))}>
                  <option value={0}>Tất cả</option>
                  <option value={50}>≥ 50%</option>
                  <option value={60}>≥ 60% (Cao)</option>
                  <option value={70}>≥ 70% (Rất cao)</option>
                </select>
              </label>

              <label>
                Sắp xếp:
                <select value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
                  <option value="win_rate">Win Rate cao nhất</option>
                  <option value="return">Lợi nhuận Backtest</option>
                  <option value="score">Điểm tổng hợp</option>
                  <option value="fresh">Tín hiệu mới (*)</option>
                  <option value="volume">Đột biến Volume</option>
                </select>
              </label>

              {!isGlobalUniverse && (
                <label>
                  Thanh khoản:
                  <select value={minLiqBn} onChange={(e) => setMinLiqBn(Number(e.target.value))}>
                    <option value={5}>≥ 5 tỷ</option>
                    <option value={15}>≥ 15 tỷ (Chuẩn)</option>
                    <option value={30}>≥ 30 tỷ (Lớn)</option>
                    <option value={50}>≥ 50 tỷ (Trụ)</option>
                    <option value={0}>Không giới hạn</option>
                  </select>
                </label>
              )}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <button
                type="button"
                className={`tv-scr-save-btn ${isSavingTemplate ? 'active' : ''}`}
                onClick={() => (isSavingTemplate ? setIsSavingTemplate(false) : handleOpenSaveTemplate())}
                title="Lưu bộ chỉ báo & cài đặt lọc hiện tại thành mẫu chiến lược riêng"
              >
                <BookmarkPlus size={13} />
                <span>Lưu mẫu</span>
              </button>

              <button
                type="button"
                className="tv-bt-run-btn"
                disabled={loading}
                onClick={() => handleScan()}
              >
                <Play size={13} />
                <span>{loading ? 'Đang quét dữ liệu live...' : 'Quét ngay'}</span>
              </button>
            </div>
          </div>

          {/* Inline Save Strategy Template Panel with Smart Name Suggestions */}
          {isSavingTemplate && (
            <div className="tv-save-tpl-box">
              <div className="tv-save-tpl-top">
                <BookmarkPlus size={14} color="#f59e0b" />
                <span className="tv-save-tpl-title">Lưu mẫu chiến lược hiện tại:</span>
                <input
                  type="text"
                  className="tv-save-tpl-input"
                  value={templateNameDraft}
                  onChange={(e) => setTemplateNameDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') handleConfirmSaveTemplate()
                    if (e.key === 'Escape') setIsSavingTemplate(false)
                  }}
                  placeholder="Nhập tên mẫu chiến lược..."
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
                  <Wand2 size={11} /> Gợi ý tên:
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

          {saveToast && <div className="tv-save-tpl-toast">✓ {saveToast}</div>}

          {/* Row 4: Quick High-Win-Rate Toggle Switches */}
          <div className="tv-scr-toggles-row">
            <label
              className={`tv-scr-toggle-pill ${useMa100Filter ? 'on' : ''}`}
              title="Chỉ quét và backtest các cổ phiếu đang trong xu hướng tăng (Giá > MA100) — giúp tăng Win Rate +15% đến +25%"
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
              className={`tv-scr-toggle-pill ${freshOnly ? 'on' : ''}`}
              title="Chỉ giữ các mã vừa mới phát tín hiệu trong 1–2 phiên gần nhất (tránh mua đuổi)"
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
              title="Chỉ hiển thị những mã có tổng lợi nhuận Backtest lịch sử dương (> 0%)"
            >
              <input
                type="checkbox"
                checked={profitableOnly}
                onChange={(e) => setProfitableOnly(e.target.checked)}
              />
              <Award size={12} />
              <span>Chỉ mã Backtest có lãi</span>
            </label>

            {!isGlobalUniverse && (
              <label
                className={`tv-scr-toggle-pill ${qualityOnly ? 'on' : ''}`}
                title="Loại bỏ cổ phiếu penny dưới 10.000đ, thanh khoản yếu < 300k CP/phiên hoặc giao dịch gián đoạn"
              >
                <input
                  type="checkbox"
                  checked={qualityOnly}
                  onChange={(e) => setQualityOnly(e.target.checked)}
                />
                <ShieldCheck size={12} />
                <span>Loại mã rác (≥10k · KL ổn định)</span>
              </label>
            )}

            <span className="tv-scr-active-inds" style={{ marginLeft: 'auto' }}>
              <Filter size={11} /> {resolvedIndicators.join(' + ')}
              {useMa100Filter ? ' + MA100' : ''}
            </span>
          </div>
        </div>

        {/* Results Table */}
        <div className="tv-scr-body">
          {error && <div className="tv-bt-error-banner">{error}</div>}

          {!data && !loading && (
            <div className="tv-scr-empty">
              <Radar size={36} style={{ opacity: 0.35, marginBottom: 8 }} />
              <div style={{ fontSize: 13, fontWeight: 600, color: '#d1d4dc' }}>
                Chọn nhóm mã &amp; bộ chỉ báo Win Rate cao phía trên (hoặc tự phối trong 66 chỉ báo) rồi bấm{' '}
                <strong>Quét ngay</strong>
              </div>
              <div style={{ fontSize: 11.5, color: '#787b86', marginTop: 4 }}>
                Hệ thống tải dữ liệu live, lọc Uptrend MA100 + chống mã rác, và tự động kiểm chứng Backtest 18 tháng theo đúng luật T+2.5 &amp; chốt nhịp hồi.
              </div>
            </div>
          )}

          {loading && (
            <div className="tv-scr-empty">
              <div className="tv-scr-spinner" />
              <div style={{ fontSize: 13, color: '#d1d4dc', marginTop: 10 }}>
                Đang quét song song dữ liệu live &amp; kiểm chứng Win Rate Backtest...
              </div>
            </div>
          )}

          {data && !loading && (
            <>
              <div className="tv-scr-summary">
                <span>
                  Đã quét <strong>{data.scanned_count}</strong> mã · Đạt chuẩn lọc:{' '}
                  <strong>{data.qualified_count ?? data.scanned_count}</strong> · Khớp tín hiệu &amp; Win Rate:{' '}
                  <strong style={{ color: '#089981' }}>{data.matched_count}</strong> ({data.interval}
                  {data.use_ma100_filter ? ' · MA100↑' : ''}
                  {data.exit_mode === 'pullback_rebound' ? ' · Pullback Exit' : ''})
                </span>
                <span style={{ color: '#787b86', fontSize: 11 }}>
                  Dấu <strong style={{ color: '#f59e0b' }}>*</strong> = tín hiệu mới kích hoạt 1–2 phiên gần nhất
                </span>
              </div>

              {data.results.length === 0 ? (
                <div className="tv-scr-empty">
                  Không có mã nào thỏa mãn đồng thời mức khớp ≥ {minMatchPct}%
                  {minWinRatePct > 0 ? ` và Win Rate ≥ ${minWinRatePct}%` : ''}
                  {useMa100Filter ? ' trong Uptrend MA100' : ''}. Hãy thử giảm ngưỡng Win Rate, tắt "Chỉ tín hiệu mới" hoặc đổi bộ chỉ báo.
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
                        <th>Backtest (Lãi · Win · PF)</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.results.map((r) => {
                        const highWr = (r.bt_win_rate_pct ?? 0) >= 60
                        const ts = r.trade_setup
                        return (
                          <tr
                            key={r.symbol}
                            className="tv-scr-tr"
                            onClick={() => openWithSetup(r)}
                            title="Bấm để mở mã và tự động vẽ Vùng Mua / SL / TP lên biểu đồ"
                          >
                            <td>
                              <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                                <strong style={{ color: '#f0f3fa' }}>{r.symbol}</strong>
                                <span
                                  className={`tv-wl-origin-badge origin-${
                                    r.route === 'crypto' ? 'coin' : r.route === 'vn' ? 'vn' : 'us'
                                  }`}
                                >
                                  {r.route === 'crypto' ? 'COIN' : r.route === 'vn' ? 'VN' : 'US'}
                                </span>
                                {r.above_ma100 && (
                                  <span className="tv-scr-ma100-badge" title="Giá đang nằm trên MA100 (Uptrend)">
                                    MA100↑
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
                                  {r.matched_indicators.map((ind) => (
                                    <span
                                      key={ind}
                                      className={`tv-scr-ind-tag ${r.fresh_indicators.includes(ind) ? 'fresh' : ''}`}
                                    >
                                      {ind}
                                      {r.fresh_indicators.includes(ind) ? '*' : ''}
                                    </span>
                                  ))}
                                </span>
                              </div>
                            </td>
                            <td>
                              {ts ? (
                                <div className="tv-scr-setup-cell" title={ts.note}>
                                  <span className={`tv-scr-setup-tag ${ts.status === 'BUY_ZONE' ? 'buy' : 'wait'}`}>
                                    {ts.status === 'BUY_ZONE' ? 'Vùng mua' : 'Chờ chỉnh'}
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
                              {r.vol_ratio}x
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
                                  <span className={`tv-scr-wr-pill ${highWr ? 'high' : ''}`}>
                                    Win {r.bt_win_rate_pct}%
                                  </span>
                                  <span className="tv-scr-bt-meta">
                                    {r.bt_trades ?? 0}L
                                    {r.bt_profit_factor != null && r.bt_profit_factor > 0
                                      ? ` · PF ${r.bt_profit_factor >= 99 ? '∞' : r.bt_profit_factor}`
                                      : ''}
                                  </span>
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
                                    openWithSetup(r)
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
    </div>
  )
}
