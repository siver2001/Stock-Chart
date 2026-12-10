import React, { useState, useMemo } from 'react'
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
} from 'lucide-react'
import { runSignalScreener } from '../api/stockApi'
import { formatMarketPrice } from '../utils/marketMeta'
import { AVAILABLE_INDICATORS } from './IndicatorsModal'
import {
  loadSavedScreenerTemplates,
  saveScreenerTemplate,
  deleteScreenerTemplate,
  renameScreenerTemplate,
  generateStrategyNameSuggestions,
  formatShortIndicatorName,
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

// Clean, grouped presets without ugly low-% labels (ordered highest win-rate first in Pullback, highest PF first in Trend)
const STRATEGY_PRESETS = [
  // Group 1: High Win-Rate & Low Drawdown (Pullback in Uptrend)
  {
    id: 'pullback_alpha_crsi',
    group: 'PULLBACK',
    label: 'AlphaTrend + Connors RSI',
    tag: 'Thắng cao #1',
    desc: 'Bắt nhịp chỉnh ngắn hạn trong xu hướng tăng, sụt giảm thấp',
    color: '#22c55e',
    indicators: ['ALPHA_TREND', 'CONNORS_RSI'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'pullback_obv_crsi',
    group: 'PULLBACK',
    label: 'OBV + Connors RSI',
    tag: 'Bắt nhịp chỉnh',
    desc: 'Dòng tiền OBV giữ nhịp + Connors RSI quá bán',
    color: '#34d399',
    indicators: ['OBV', 'CONNORS_RSI'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'pullback_adl_wr',
    group: 'PULLBACK',
    label: 'A/D Line + Williams %R',
    tag: 'An toàn · Dòng tiền',
    desc: 'Tích lũy A/D Line dương kết hợp Williams %R vùng quá bán',
    color: '#10b981',
    indicators: ['AD_LINE', 'WR'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'pullback_adl_zscore',
    group: 'PULLBACK',
    label: 'A/D Line + Z-Score',
    tag: 'Rủi ro thấp nhất',
    desc: 'Định lượng độ lệch chuẩn Z-Score trong xu hướng tăng',
    color: '#2dd4bf',
    indicators: ['AD_LINE', 'ZSCORE'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
  },
  {
    id: 'pullback_hull_wr',
    group: 'PULLBACK',
    label: 'Hull Suite + Williams %R',
    tag: 'Chỉnh trong sóng',
    desc: 'Xu hướng Hull Suite mượt kết hợp điểm vào giá tốt WR',
    color: '#38bdf8',
    indicators: ['HULL_SUITE', 'WR'],
    defaultMa100: true,
    exitMode: 'pullback_rebound',
  },
  // Group 2: Trend Following & Big Wave Profit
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
    tag: 'Crypto / Cổ phiếu Mỹ',
    desc: 'Phản ứng nhanh theo biến động ATR + động lượng QQE',
    color: '#f59e0b',
    indicators: ['UT_BOT', 'QQE_MOD'],
    defaultMa100: false,
    exitMode: 'selected_bearish',
  },
]

const PULLBACK_PRESETS = STRATEGY_PRESETS.filter((p) => p.group === 'PULLBACK')
const TREND_PRESETS = STRATEGY_PRESETS.filter((p) => p.group === 'TREND')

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

  // Clean panel navigation: 'PRESETS' | 'CUSTOM' | 'SAVED'
  const [strategyTab, setStrategyTab] = useState('PRESETS')
  const [isConfigExpanded, setIsConfigExpanded] = useState(true)
  const [showAdvancedFilters, setShowAdvancedFilters] = useState(false)

  // Active scan parameters
  const [universe, setUniverse] = useState('VN_MARKET')
  const [selectedPresetId, setSelectedPresetId] = useState('pullback_alpha_crsi')
  const [customIndicators, setCustomIndicators] = useState(['ALPHA_TREND', 'CONNORS_RSI'])
  const [customSearch, setCustomSearch] = useState('')
  const [customCategory, setCustomCategory] = useState('ALL')

  const [interval, setInterval] = useState('1D')
  const [minMatchPct, setMinMatchPct] = useState(50)
  const [minLiqBn, setMinLiqBn] = useState(15)
  const [qualityOnly, setQualityOnly] = useState(true)
  const [useMa100Filter, setUseMa100Filter] = useState(true)
  const [minWinRatePct, setMinWinRatePct] = useState(50)
  const [profitableOnly, setProfitableOnly] = useState(false)
  const [freshOnly, setFreshOnly] = useState(false)
  const [sortBy, setSortBy] = useState('score')

  // Results state
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [data, setData] = useState(null)

  // Saved templates state
  const [savedTemplates, setSavedTemplates] = useState(() => loadSavedScreenerTemplates())
  const [activeSavedId, setActiveSavedId] = useState(null)
  const [isSavingTemplate, setIsSavingTemplate] = useState(false)
  const [templateNameDraft, setTemplateNameDraft] = useState('')
  const [renamingId, setRenamingId] = useState(null)
  const [renameDraft, setRenameDraft] = useState('')
  const [saveToast, setSaveToast] = useState('')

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
  const activePresetObj = STRATEGY_PRESETS.find((p) => p.id === selectedPresetId) || null
  const activeSavedObj = savedTemplates.find((t) => t.id === activeSavedId) || null

  const currentIndicators = (() => {
    if (selectedPresetId === 'chart' && chartTradable.length > 0) return chartTradable
    if (selectedPresetId === 'custom') return customIndicators.length > 0 ? customIndicators : ['ALPHA_TREND', 'CONNORS_RSI']
    if (activePresetObj) return activePresetObj.indicators
    return customIndicators.length > 0 ? customIndicators : ['ALPHA_TREND', 'CONNORS_RSI']
  })()

  const currentStrategyName = (() => {
    if (activeSavedObj) return activeSavedObj.name
    if (selectedPresetId === 'chart') return 'Bộ chỉ báo trên Chart'
    if (selectedPresetId === 'custom') return currentIndicators.map(formatShortIndicatorName).join(' + ')
    return activePresetObj?.label || currentIndicators.map(formatShortIndicatorName).join(' + ')
  })()

  const currentExitMode = activeSavedObj?.exitMode || activePresetObj?.exitMode || 'auto'

  const activeAdvancedCount =
    (useMa100Filter ? 1 : 0) +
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
    setTimeout(() => setSaveToast(''), 2600)
  }

  const handleSelectPreset = (p) => {
    setSelectedPresetId(p.id)
    setActiveSavedId(null)
    setCustomIndicators([...p.indicators])
    setUseMa100Filter(Boolean(p.defaultMa100))
    // Trend strategies have lower win-rate by design (higher R:R), so clear minWinRate filter automatically
    if (p.group === 'TREND' && minWinRatePct >= 50) {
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
        return prev.length > 1 ? prev.filter((x) => x !== code) : prev
      }
      if (prev.length >= 6) return [...prev.slice(1), code]
      return [...prev, code]
    })
  }

  const handleScan = async (overrideCfg = null) => {
    const uni = overrideCfg?.universe ?? universe
    const inds = overrideCfg?.indicators ?? currentIndicators
    const iv = overrideCfg?.interval ?? interval
    const ma100 = overrideCfg?.useMa100Filter ?? useMa100Filter
    const eMode = overrideCfg?.exitMode ?? currentExitMode
    const mMatch = overrideCfg?.minMatchPct ?? minMatchPct
    const mWr = overrideCfg?.minWinRatePct ?? minWinRatePct
    const pOnly = overrideCfg?.profitableOnly ?? profitableOnly
    const fOnly = overrideCfg?.freshOnly ?? freshOnly
    const sBy = overrideCfg?.sortBy ?? sortBy
    const mLiq = overrideCfg?.minLiqBn ?? minLiqBn
    const qOnly = overrideCfg?.qualityOnly ?? qualityOnly

    const isGlob = uni === 'CRYPTO' || uni === 'US_STOCKS'
    setLoading(true)
    setError(null)
    setIsSavingTemplate(false)
    setShowAdvancedFilters(false)
    try {
      const res = await runSignalScreener({
        symbols: uni === 'WATCHLIST' ? watchlistSymbols : [],
        universe: uni,
        indicators: inds,
        interval: iv,
        min_match_pct: Number(mMatch),
        min_liquidity_bn: isGlob ? 0 : Number(mLiq),
        min_price_vnd: isGlob || !qOnly ? 0 : 10000,
        min_avg_vol: isGlob || !qOnly ? 0 : 300000,
        quality_only: !isGlob && qOnly,
        include_backtest: true,
        use_ma100_filter: Boolean(ma100),
        exit_mode: eMode || 'auto',
        min_win_rate_pct: Number(mWr),
        profitable_only: Boolean(pOnly),
        fresh_only: Boolean(fOnly),
        sort_by: sBy,
      })
      setData(res)
      // Auto-collapse selector after scan so result table gets maximum screen space
      setIsConfigExpanded(false)
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Lỗi khi quét tín hiệu.')
    } finally {
      setLoading(false)
    }
  }

  const handleOpenSaveTemplate = () => {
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
      useMa100Filter,
      exitMode: currentExitMode,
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
    const inds = Array.isArray(tpl.indicators) && tpl.indicators.length > 0 ? [...tpl.indicators] : ['ALPHA_TREND', 'CONNORS_RSI']
    setCustomIndicators(inds)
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
    return {
      indicators: inds,
      universe: tpl.universe || universe,
      interval: tpl.interval || interval,
      useMa100Filter: typeof tpl.useMa100Filter === 'boolean' ? tpl.useMa100Filter : useMa100Filter,
      exitMode: tpl.exitMode || 'auto',
      minMatchPct: tpl.minMatchPct != null ? Number(tpl.minMatchPct) : minMatchPct,
      minWinRatePct: tpl.minWinRatePct != null ? Number(tpl.minWinRatePct) : minWinRatePct,
      profitableOnly: typeof tpl.profitableOnly === 'boolean' ? tpl.profitableOnly : profitableOnly,
      freshOnly: typeof tpl.freshOnly === 'boolean' ? tpl.freshOnly : freshOnly,
      sortBy: tpl.sortBy || sortBy,
      minLiqBn: tpl.minLiqBn != null ? Number(tpl.minLiqBn) : minLiqBn,
      qualityOnly: typeof tpl.qualityOnly === 'boolean' ? tpl.qualityOnly : qualityOnly,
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
  }

  const handleCommitRename = (id) => {
    if (renameDraft.trim()) {
      setSavedTemplates(renameScreenerTemplate(id, renameDraft.trim()))
      showToast(`Đã đổi tên thành "${renameDraft.trim()}"`)
    }
    setRenamingId(null)
    setRenameDraft('')
  }

  const openWithSetup = (r) => {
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
            <span className="tv-modal-title">Bộ lọc Tín hiệu Thông minh</span>
            <span className="tv-scr-hdr-pill">{ALL_SCREENER_INDICATORS.length} chỉ báo</span>
          </div>
          <button type="button" className="tv-modal-close" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        {/* Clean Single-Row Main Toolbar */}
        <div className="tv-scr-topbar">
          <div className="tv-scr-topbar-left">
            <select
              className="tv-scr-select primary"
              value={universe}
              onChange={(e) => setUniverse(e.target.value)}
              title="Nhóm cổ phiếu / Thị trường cần quét"
            >
              {UNIVERSES.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.label}
                  {u.id === 'WATCHLIST' ? ` (${watchlistSymbols.length})` : ''}
                </option>
              ))}
            </select>

            <select
              className="tv-scr-select"
              value={interval}
              onChange={(e) => setInterval(e.target.value)}
              title="Khung thời gian nến"
            >
              <option value="1D">Khung 1D</option>
              <option value="1W">Khung 1W</option>
              <option value="4h">Khung 4h</option>
              <option value="1h">Khung 1h</option>
            </select>

            {!isGlobalUniverse && (
              <select
                className="tv-scr-select"
                value={minLiqBn}
                onChange={(e) => setMinLiqBn(Number(e.target.value))}
                title="Thanh khoản trung bình 20 phiên"
              >
                <option value={15}>GTGD ≥ 15 tỷ</option>
                <option value={30}>GTGD ≥ 30 tỷ</option>
                <option value={50}>GTGD ≥ 50 tỷ</option>
                <option value={5}>GTGD ≥ 5 tỷ</option>
                <option value={0}>Mọi thanh khoản</option>
              </select>
            )}

            <select
              className="tv-scr-select"
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value)}
              title="Cách sắp xếp danh sách mã kết quả"
            >
              <option value="score">Xếp: Điểm tổng hợp</option>
              <option value="return">Xếp: Lợi nhuận cao</option>
              <option value="win_rate">Xếp: Tỷ lệ thắng cao</option>
              <option value="fresh">Xếp: Tín hiệu mới (*)</option>
              <option value="volume">Xếp: Đột biến Volume</option>
            </select>

            <button
              type="button"
              className={`tv-scr-tool-btn ${showAdvancedFilters ? 'active' : ''}`}
              onClick={() => {
                setShowAdvancedFilters((v) => !v)
                setIsSavingTemplate(false)
              }}
              title="Tùy chỉnh điều kiện lọc nâng cao (MA100, chống mã rác, tín hiệu mới...)"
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
              disabled={loading}
              onClick={() => handleScan()}
            >
              <Play size={13} />
              <span>{loading ? 'Đang quét...' : 'Quét ngay'}</span>
            </button>
          </div>
        </div>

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
                <label>
                  Khớp tín hiệu:
                  <select value={minMatchPct} onChange={(e) => setMinMatchPct(Number(e.target.value))}>
                    <option value={100}>100%</option>
                    <option value={80}>≥ 80%</option>
                    <option value={60}>≥ 60%</option>
                    <option value={50}>≥ 50%</option>
                  </select>
                </label>
                <label>
                  Lọc tỷ lệ thắng:
                  <select value={minWinRatePct} onChange={(e) => setMinWinRatePct(Number(e.target.value))}>
                    <option value={0}>Không giới hạn</option>
                    <option value={50}>≥ 50%</option>
                    <option value={60}>≥ 60%</option>
                    <option value={70}>≥ 70%</option>
                  </select>
                </label>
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
                {useMa100Filter ? ' · MA100↑' : ''}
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

        {/* Clean Collapsible Strategy Workspace (Only 1 Tab Shown at a Time!) */}
        {isConfigExpanded && (
          <div className="tv-scr-strategy-panel">
            {/* TAB 1: Curated Presets grouped cleanly */}
            {strategyTab === 'PRESETS' && (
              <div className="tv-scr-preset-groups">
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
                                indicators: p.indicators,
                                useMa100Filter: Boolean(p.defaultMa100),
                                exitMode: p.exitMode,
                                minWinRatePct: minWinRatePct === 0 ? 50 : minWinRatePct,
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
                                indicators: p.indicators,
                                useMa100Filter: Boolean(p.defaultMa100),
                                exitMode: p.exitMode,
                                minWinRatePct: 0,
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
                            handleScan({ indicators: chartTradable, exitMode: 'auto' })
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
                      placeholder="Tìm trong 66 chỉ báo hoặc tên tác giả (LazyBear, QuantNomad, Everget, InSilico...)..."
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

                {/* Currently Selected Indicators Strip */}
                <div className="tv-scr-cp-selected">
                  <span className="tv-scr-cp-sel-lbl">Đang phối ({customIndicators.length}/6):</span>
                  {customIndicators.map((code) => (
                    <span key={code} className="tv-scr-cp-sel-tag">
                      {formatShortIndicatorName(code)}
                      {customIndicators.length > 1 && (
                        <button type="button" onClick={() => toggleCustomIndicator(code)}>
                          ×
                        </button>
                      )}
                    </span>
                  ))}
                  <button
                    type="button"
                    className="tv-scr-cp-save-link"
                    onClick={handleOpenSaveTemplate}
                  >
                    <BookmarkPlus size={11} /> Lưu tổ hợp này thành mẫu
                  </button>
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
                )}
              </div>
            )}
          </div>
        )}

        {/* Results Table Body (Gets Maximum Height!) */}
        <div className="tv-scr-body">
          {error && <div className="tv-bt-error-banner">{error}</div>}

          {!data && !loading && (
            <div className="tv-scr-empty">
              <Radar size={34} style={{ opacity: 0.35, marginBottom: 8 }} />
              <div style={{ fontSize: 13, fontWeight: 600, color: '#d1d4dc' }}>
                Chọn 1 chiến lược phía trên rồi bấm <strong>Quét ngay</strong> (hoặc bấm nút ▶ trên từng thẻ)
              </div>
              <div style={{ fontSize: 11.5, color: '#787b86', marginTop: 4 }}>
                Tự động lọc tín hiệu thực, tính sẵn Vùng Mua / SL / TP &amp; bấm vào bất kỳ mã nào để vẽ thẳng lên biểu đồ.
              </div>
            </div>
          )}

          {loading && (
            <div className="tv-scr-empty">
              <div className="tv-scr-spinner" />
              <div style={{ fontSize: 13, color: '#d1d4dc', marginTop: 10 }}>
                Đang quét song song dữ liệu live &amp; tính điểm mua cho từng mã...
              </div>
            </div>
          )}

          {data && !loading && (
            <>
              <div className="tv-scr-summary">
                <span>
                  Đã quét <strong>{data.scanned_count}</strong> mã · Đạt chuẩn lọc:{' '}
                  <strong>{data.qualified_count ?? data.scanned_count}</strong> · Tìm thấy:{' '}
                  <strong style={{ color: '#089981' }}>{data.matched_count} mã</strong> ({data.interval}
                  {data.use_ma100_filter ? ' · MA100↑' : ''})
                </span>
                <span style={{ color: '#787b86', fontSize: 11 }}>
                  Bấm vào bất kỳ dòng nào để mở biểu đồ &amp; vẽ tự động Vùng Mua / SL / TP · Dấu{' '}
                  <strong style={{ color: '#f59e0b' }}>*</strong> = tín hiệu mới
                </span>
              </div>

              {data.results.length === 0 ? (
                <div className="tv-scr-empty">
                  Không có mã nào thỏa mãn đồng thời bộ lọc hiện tại. Hãy bấm <strong>Bộ lọc</strong> phía trên để nới điều kiện hoặc đổi chiến lược.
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
                                  <span className="tv-scr-bt-meta">{r.bt_trades ?? 0}L</span>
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
