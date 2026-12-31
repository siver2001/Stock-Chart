import React, { useState, useEffect, useRef } from 'react'
import {
  Search,
  CandlestickChart,
  Sun,
  Moon,
  Camera,
  ListFilter,
  TrendingUp,
  ChevronDown,
  Layers,
  Sparkles,
  Clock,
  Star,
  Plus,
  Cloud,
  Radar,
  Bell,
  Rewind,
  LayoutGrid,
  Bot,
} from 'lucide-react'
import { StockLogo } from './TradingViewWatchlist'
import { formatDisplaySymbol, getSymbolMeta } from '../utils/marketMeta'

export const ALL_TIMEFRAME_GROUPS = [
  {
    group: '⏱️ PHÚT (MINUTES)',
    periods: [
      { multiplier: 1, timespan: 'minute', text: '1m' },
      { multiplier: 3, timespan: 'minute', text: '3m' },
      { multiplier: 5, timespan: 'minute', text: '5m' },
      { multiplier: 10, timespan: 'minute', text: '10m' },
      { multiplier: 15, timespan: 'minute', text: '15m' },
      { multiplier: 30, timespan: 'minute', text: '30m' },
      { multiplier: 45, timespan: 'minute', text: '45m' },
    ],
  },
  {
    group: '🕒 GIỜ (HOURS)',
    periods: [
      { multiplier: 1, timespan: 'hour', text: '1h' },
      { multiplier: 2, timespan: 'hour', text: '2h' },
      { multiplier: 3, timespan: 'hour', text: '3h' },
      { multiplier: 4, timespan: 'hour', text: '4h' },
      { multiplier: 6, timespan: 'hour', text: '6h' },
      { multiplier: 8, timespan: 'hour', text: '8h' },
      { multiplier: 12, timespan: 'hour', text: '12h' },
    ],
  },
  {
    group: '📅 NGÀY (DAILY)',
    periods: [
      { multiplier: 1, timespan: 'day', text: '1D' },
      { multiplier: 2, timespan: 'day', text: '2D' },
      { multiplier: 3, timespan: 'day', text: '3D' },
      { multiplier: 5, timespan: 'day', text: '5D' },
    ],
  },
  {
    group: '📆 TUẦN (WEEKLY)',
    periods: [
      { multiplier: 1, timespan: 'week', text: '1W' },
      { multiplier: 2, timespan: 'week', text: '2W' },
    ],
  },
  {
    group: '🗓️ THÁNG & NĂM (MONTHLY)',
    periods: [
      { multiplier: 1, timespan: 'month', text: '1M' },
      { multiplier: 3, timespan: 'month', text: '3M' },
      { multiplier: 6, timespan: 'month', text: '6M' },
      { multiplier: 12, timespan: 'month', text: '12M' },
    ],
  },
]

// Flatten all default periods
export const ALL_PERIODS_FLAT = ALL_TIMEFRAME_GROUPS.flatMap((g) => g.periods)

const FAV_STORAGE_KEY = 'vn_fav_periods'
const DEFAULT_FAVORITES = ['15m', '1h', '2h', '3h', '4h', '1D', '1W', '1M']

export default function TradingViewHeader({
  activeSymbol,
  activePeriod,
  onPeriodChange,
  chartType,
  onChartTypeChange,
  theme,
  onToggleTheme,
  onOpenSymbolSearch,
  onOpenIndicators,
  activeIndicatorsCount,
  onApplyPreset,
  showWatchlist,
  onToggleWatchlist,
  showBacktest,
  onToggleBacktest,
  onOpenBotWorkspace,
  onScreenshot,
  drawingsCount = 0,
  cloudSyncStatus = 'local',
  onOpenCloudSync,
  onOpenScreener,
  onOpenAlerts,
  activeAlertsCount = 0,
  isReplayActive = false,
  onToggleReplay,
  chartLayout = '1',
  onChangeChartLayout,
}) {
  const [openMenu, setOpenMenu] = useState(null) // null | 'period' | 'chartType' | 'preset' | 'layout'
  const headerRef = useRef(null)
  const showPeriodDropdown = openMenu === 'period'
  const showChartTypeDropdown = openMenu === 'chartType'
  const showPresetDropdown = openMenu === 'preset'
  const showLayoutDropdown = openMenu === 'layout'

  useEffect(() => {
    if (!openMenu) return
    const onDocMouseDown = (e) => {
      if (headerRef.current && !headerRef.current.contains(e.target)) {
        setOpenMenu(null)
      }
    }
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setOpenMenu(null)
    }
    document.addEventListener('mousedown', onDocMouseDown)
    window.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onDocMouseDown)
      window.removeEventListener('keydown', onKeyDown)
    }
  }, [openMenu])

  // Starred / Pinned favorite timeframes
  const [favPeriodTexts, setFavPeriodTexts] = useState(() => {
    try {
      const saved = localStorage.getItem(FAV_STORAGE_KEY)
      if (saved) return JSON.parse(saved)
    } catch {}
    return DEFAULT_FAVORITES
  })

  // Custom timeframe form
  const [customNum, setCustomNum] = useState('10')
  const [customUnit, setCustomUnit] = useState('minute')

  useEffect(() => {
    try {
      localStorage.setItem(FAV_STORAGE_KEY, JSON.stringify(favPeriodTexts))
    } catch {}
  }, [favPeriodTexts])

  const toggleFavorite = (text, e) => {
    e.stopPropagation()
    setFavPeriodTexts((prev) =>
      prev.includes(text) ? prev.filter((t) => t !== text) : [...prev, text]
    )
  }

  // Get period object from text (preserve case sensitivity for 'm' minute vs 'M' month)
  const findPeriodObj = (text) => {
    const raw = String(text || '').trim()
    const exactMatch = ALL_PERIODS_FLAT.find((p) => p.text === raw)
    if (exactMatch) return exactMatch
    const lower = raw.toLowerCase()
    const digits = parseInt(lower.replace(/\D/g, ''), 10) || 1
    if (raw.endsWith('M') || lower.endsWith('mo')) {
      return (
        ALL_PERIODS_FLAT.find((p) => p.timespan === 'month' && p.multiplier === digits) || {
          multiplier: digits,
          timespan: 'month',
          text: `${digits}M`,
        }
      )
    }
    if (lower.endsWith('m')) {
      return (
        ALL_PERIODS_FLAT.find((p) => p.timespan === 'minute' && p.multiplier === digits) || {
          multiplier: digits,
          timespan: 'minute',
          text: `${digits}m`,
        }
      )
    }
    if (lower.endsWith('h')) {
      return (
        ALL_PERIODS_FLAT.find((p) => p.timespan === 'hour' && p.multiplier === digits) || {
          multiplier: digits,
          timespan: 'hour',
          text: `${digits}h`,
        }
      )
    }
    if (lower.endsWith('w')) {
      return (
        ALL_PERIODS_FLAT.find((p) => p.timespan === 'week' && p.multiplier === digits) || {
          multiplier: digits,
          timespan: 'week',
          text: `${digits}W`,
        }
      )
    }
    if (lower.endsWith('d')) {
      return (
        ALL_PERIODS_FLAT.find((p) => p.timespan === 'day' && p.multiplier === digits) || {
          multiplier: digits,
          timespan: 'day',
          text: `${digits}D`,
        }
      )
    }
    return { multiplier: 1, timespan: 'day', text: raw }
  }

  const handleAddCustom = (e) => {
    e.preventDefault()
    const num = parseInt(customNum, 10)
    if (!num || num <= 0) return
    let text = ''
    if (customUnit === 'minute') text = `${num}m`
    else if (customUnit === 'hour') text = `${num}h`
    else if (customUnit === 'day') text = `${num}D`
    else if (customUnit === 'month') text = `${num}M`

    const newObj = { multiplier: num, timespan: customUnit, text }
    onPeriodChange(newObj)
    if (!favPeriodTexts.includes(text)) {
      setFavPeriodTexts((prev) => [...prev, text])
    }
    setOpenMenu(null)
  }

  const chartTypes = [
    { id: 'candle_solid', label: 'Nến Nhật (Candles)' },
    { id: 'candle_stroke', label: 'Nến rỗng (Hollow Candles)' },
    { id: 'ohlc', label: 'Thanh giá (Bars OHLC)' },
    { id: 'area', label: 'Vùng giá (Area)' },
  ]

  const presets = [
    {
      id: 'default',
      label: 'Cơ bản (Nến + Volume + MA)',
      indicators: ['MA', 'VOL'],
    },
    {
      id: 'custom3',
      label: '🇻🇳 Bộ 3 chỉ báo Custom VN (MACD MTF + ADX DI + Weis Wave)',
      indicators: ['MA', 'VOL', 'CM_MACD_MTF', 'ADX_DI', 'WEIS_WAVE'],
    },
    {
      id: 'trend',
      label: '📈 Xu hướng & Động lượng (EMA + RSI + MACD)',
      indicators: ['VOL', 'EMA', 'RSI', 'MACD'],
    },
    {
      id: 'boll',
      label: '📊 Dải Bollinger Bands + Weis Wave',
      indicators: ['MA', 'VOL', 'BOLL', 'WEIS_WAVE'],
    },
  ]

  const isPeriodActive = (p) =>
    p.timespan === activePeriod?.timespan && Number(p.multiplier) === Number(activePeriod?.multiplier)

  // Topbar favorite objects
  const topbarPeriods = favPeriodTexts.map(findPeriodObj)
  const isCurrentInTopbar = topbarPeriods.some((p) => isPeriodActive(p))

  return (
    <header ref={headerRef} className="tv-header">
      {/* Left: Brand & Symbol */}
      <div className="tv-header-left">
        <div className="tv-brand">
          <TrendingUp size={18} className="tv-brand-icon" />
          <span className="tv-brand-text">VN Stock Pro</span>
        </div>

        <div className="tv-divider" />

        {/* Symbol Search Trigger Button */}
        <button
          type="button"
          className="tv-symbol-btn"
          onClick={onOpenSymbolSearch}
          title="Tìm kiếm mã chứng khoán (Ctrl+K)"
        >
          <Search size={14} className="tv-icon-dim" />
          <StockLogo symbol={activeSymbol} size="mini" />
          <span className="tv-symbol-ticker" title={activeSymbol}>
            {formatDisplaySymbol(activeSymbol)}
          </span>
          <span className="tv-symbol-exchange">{getSymbolMeta(activeSymbol).exchange}</span>
          <ChevronDown size={13} className="tv-icon-dim" />
        </button>

        <div className="tv-divider" />

        {/* Dynamic Timeframe Selector with Star Favorites (TradingView Style) */}
        <div className="tv-period-group">
          {topbarPeriods.map((p) => (
            <button
              type="button"
              key={p.text}
              className={`tv-period-btn ${isPeriodActive(p) ? 'active' : ''}`}
              onClick={() => onPeriodChange(p)}
              title={`Khung thời gian ${p.text}`}
            >
              {p.text}
            </button>
          ))}

          {/* If current active period is not in starred, show it as active button */}
          {!isCurrentInTopbar && (
            <button
              type="button"
              className="tv-period-btn active"
              onClick={() => onPeriodChange(activePeriod)}
            >
              {activePeriod.text}
            </button>
          )}

          {/* Timeframe Dropdown (All Groups + Star to Pin + Custom Interval) */}
          <div className="tv-dropdown-wrap">
            <button
              type="button"
              className={`tv-period-btn tv-dropdown-arrow-btn ${showPeriodDropdown ? 'open' : ''}`}
              onClick={() => setOpenMenu((m) => (m === 'period' ? null : 'period'))}
              title="Mở tất cả khung thời gian (Phút, Giờ, Ngày, Tuần, Tháng, Tùy chỉnh...)"
            >
              <Clock size={13} style={{ marginRight: 2 }} />
              <ChevronDown size={11} />
            </button>

            {showPeriodDropdown && (
              <div
                className="tv-dropdown-menu tv-period-menu-large"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="tv-period-menu-scroll">
                  {ALL_TIMEFRAME_GROUPS.map((grp) => (
                    <div key={grp.group} className="tv-timeframe-section">
                      <div className="tv-timeframe-header">{grp.group}</div>
                      <div className="tv-timeframe-grid">
                        {grp.periods.map((p) => {
                          const isFav = favPeriodTexts.includes(p.text)
                          const isActive = isPeriodActive(p)
                          return (
                            <div
                              key={p.text}
                              className={`tv-tf-card ${isActive ? 'active' : ''}`}
                              onClick={() => {
                                onPeriodChange(p)
                                setOpenMenu(null)
                              }}
                            >
                              <span className="tv-tf-name">{p.text}</span>
                              <button
                                type="button"
                                className={`tv-tf-star-btn ${isFav ? 'starred' : ''}`}
                                onClick={(e) => toggleFavorite(p.text, e)}
                                title={isFav ? 'Bỏ ghim khỏi thanh trên' : 'Ghim vào thanh trên (Yêu thích)'}
                              >
                                <Star
                                  size={11}
                                  fill={isFav ? '#e3b341' : 'none'}
                                  color={isFav ? '#e3b341' : '#787b86'}
                                />
                              </button>
                            </div>
                          )
                        })}
                      </div>
                    </div>
                  ))}
                </div>

                {/* Custom Timeframe Form */}
                <div className="tv-timeframe-custom-bar">
                  <div className="tv-custom-tf-title">Tùy chỉnh khung thời gian:</div>
                  <form onSubmit={handleAddCustom} className="tv-custom-tf-form">
                    <input
                      type="number"
                      min="1"
                      max="360"
                      value={customNum}
                      onChange={(e) => setCustomNum(e.target.value)}
                      className="tv-custom-tf-input"
                    />
                    <select
                      value={customUnit}
                      onChange={(e) => setCustomUnit(e.target.value)}
                      className="tv-custom-tf-select"
                    >
                      <option value="minute">Phút</option>
                      <option value="hour">Giờ</option>
                      <option value="day">Ngày</option>
                      <option value="month">Tháng</option>
                    </select>
                    <button type="submit" className="tv-custom-tf-submit" title="Thêm khung thời gian">
                      <Plus size={12} />
                      <span>Thêm</span>
                    </button>
                  </form>
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="tv-divider" />

        {/* Chart Type Selector */}
        <div className="tv-dropdown-wrap">
          <button
            type="button"
            className="tv-tool-btn"
            onClick={() => setOpenMenu((m) => (m === 'chartType' ? null : 'chartType'))}
            title="Kiểu biểu đồ (Nến, Thanh, Đường, Vùng)"
          >
            <CandlestickChart size={16} />
            <ChevronDown size={11} className="tv-icon-dim" />
          </button>
          {showChartTypeDropdown && (
            <div className="tv-dropdown-menu" onClick={() => setOpenMenu(null)}>
              {chartTypes.map((t) => (
                <button
                  type="button"
                  key={t.id}
                  className={`tv-dropdown-item ${chartType === t.id ? 'active' : ''}`}
                  onClick={() => onChartTypeChange(t.id)}
                >
                  {t.label}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="tv-divider" />

        {/* Indicators fx Modal Button */}
        <button
          type="button"
          className="tv-fx-btn"
          onClick={onOpenIndicators}
          title="Mở bảng chỉ báo kỹ thuật & chiến lược (Indicators)"
        >
          <span className="tv-fx-icon">fx</span>
          <span className="tv-fx-label">Chỉ báo</span>
          {activeIndicatorsCount > 0 && (
            <span className="tv-badge-count">{activeIndicatorsCount}</span>
          )}
        </button>

        {/* Presets Dropdown */}
        <div className="tv-dropdown-wrap">
          <button
            type="button"
            className="tv-tool-btn"
            onClick={() => setOpenMenu((m) => (m === 'preset' ? null : 'preset'))}
            title="Bộ mẫu chỉ báo (Presets)"
          >
            <Layers size={14} />
            <span style={{ fontSize: 12 }}>Mẫu</span>
            <ChevronDown size={11} className="tv-icon-dim" />
          </button>
          {showPresetDropdown && (
            <div className="tv-dropdown-menu tv-preset-menu" onClick={() => setOpenMenu(null)}>
              <div className="tv-dropdown-header">Bộ mẫu chỉ báo khuyên dùng</div>
              {presets.map((pr) => (
                <button
                  type="button"
                  key={pr.id}
                  className="tv-dropdown-item tv-preset-item"
                  onClick={() => onApplyPreset(pr.indicators)}
                >
                  <Sparkles size={13} color="#2962ff" />
                  <span>{pr.label}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="tv-divider" />

        {/* Signal Screener (67 Indicators) */}
        <button
          type="button"
          className="tv-tool-btn"
          onClick={onOpenScreener}
          title="Quét tín hiệu 67 chỉ báo + Backtest trên Watchlist / Thị trường (Alt+S)"
        >
          <Radar size={14} color="#38bdf8" />
          <span style={{ fontSize: 12 }}>Lọc mã</span>
        </button>

        {/* Dedicated 2-Way Auto-Trading Bot Workspace (High-priority placement — always visible!) */}
        <button
          type="button"
          className="tv-header-btn tv-bot-trigger"
          onClick={onOpenBotWorkspace}
          title="Mở giao diện riêng Bot Trade 2 Chiều (Bảo mật 2FA, Đa tài khoản, Paper-Trade, Telegram 24/7 & Binance)"
        >
          <Bot size={15} color="#38bdf8" />
          <span>Bot Trade</span>
        </button>

        {/* Price Alerts */}
        <button
          type="button"
          className={`tv-tool-btn ${activeAlertsCount > 0 ? 'has-alerts' : ''}`}
          onClick={onOpenAlerts}
          title="Cảnh báo giá & biến động (Alt+A)"
        >
          <Bell size={14} color={activeAlertsCount > 0 ? '#f59e0b' : undefined} />
          <span className="tv-header-hide-md" style={{ fontSize: 12 }}>Cảnh báo</span>
          {activeAlertsCount > 0 && <span className="tv-badge-count warn">{activeAlertsCount}</span>}
        </button>

        {/* Bar Replay */}
        <button
          type="button"
          className={`tv-tool-btn ${isReplayActive ? 'active' : ''}`}
          onClick={onToggleReplay}
          title="Chế độ Xem lại thị trường (Bar Replay & Luyện trade giả lập)"
        >
          <Rewind size={14} color={isReplayActive ? '#2962ff' : undefined} />
          <span className="tv-header-hide-md" style={{ fontSize: 12 }}>Replay</span>
        </button>
      </div>

      {/* Right Controls */}
      <div className="tv-header-right">
        {/* Auto-saved Drawings Indicator / Cloud Sync Status */}
        <div
          className={`tv-drawings-save-status ${cloudSyncStatus === 'saving' ? 'is-saving' : ''}`}
          onClick={onOpenCloudSync}
          style={{ cursor: 'pointer' }}
          title={
            cloudSyncStatus === 'synced'
              ? `Đã đồng bộ hóa Cloud an toàn (Supabase) - ${drawingsCount} nét vẽ của mã ${activeSymbol}. Bấm để xem thông tin đồng bộ đa thiết bị.`
              : cloudSyncStatus === 'saving'
              ? 'Đang đồng bộ nét vẽ lên Supabase Cloud...'
              : `Đã lưu cục bộ trình duyệt (${drawingsCount} nét vẽ). Bấm để mở bảng đồng bộ Cloud.`
          }
        >
          {cloudSyncStatus === 'synced' ? (
            <Cloud size={14} color="#089981" />
          ) : cloudSyncStatus === 'saving' ? (
            <Cloud size={14} color="#2962ff" className="tv-cloud-pulse" />
          ) : (
            <Cloud size={14} color="#787b86" />
          )}
          <span className="tv-header-hide-md">
            {cloudSyncStatus === 'synced'
              ? drawingsCount > 0
                ? `Cloud ✓ (${drawingsCount})`
                : 'Cloud Sync ✓'
              : cloudSyncStatus === 'saving'
              ? 'Đang lưu Cloud...'
              : drawingsCount > 0
              ? `Đã lưu (${drawingsCount})`
              : 'Lưu cục bộ'}
          </span>
        </div>

        <div className="tv-divider" />

        {/* Multi-Chart Layout Selector (1 / 2 / 4) */}
        <div className="tv-dropdown-wrap">
          <button
            type="button"
            className={`tv-icon-btn ${chartLayout !== '1' ? 'active' : ''}`}
            onClick={() => setOpenMenu((m) => (m === 'layout' ? null : 'layout'))}
            title="Bố cục Đa biểu đồ (1 / 2 / 4 khung)"
          >
            <LayoutGrid size={16} />
          </button>
          {showLayoutDropdown && (
            <div className="tv-dropdown-menu tv-layout-menu" onClick={() => setOpenMenu(null)}>
              <div className="tv-dropdown-header">Bố cục Biểu đồ</div>
              {[
                { id: '1', label: '1 Biểu đồ (Mặc định)' },
                { id: '2v', label: '2 Khung Trái / Phải' },
                { id: '2h', label: '2 Khung Trên / Dưới' },
                { id: '4', label: '4 Khung (Lưới 2 × 2)' },
              ].map((ly) => (
                <button
                  key={ly.id}
                  type="button"
                  className={`tv-dropdown-item ${chartLayout === ly.id ? 'active' : ''}`}
                  onClick={() => onChangeChartLayout?.(ly.id)}
                >
                  <span>{ly.label}</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Screenshot Camera */}
        <button
          type="button"
          className="tv-icon-btn"
          onClick={onScreenshot}
          title="Chụp ảnh biểu đồ (Screenshot)"
        >
          <Camera size={16} />
        </button>

        {/* Theme Toggle */}
        <button
          type="button"
          className="tv-icon-btn"
          onClick={onToggleTheme}
          title={theme === 'dark' ? 'Chuyển sang giao diện Sáng' : 'Chuyển sang giao diện Tối'}
        >
          {theme === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
        </button>

        <div className="tv-divider" />

        {/* Watchlist Toggle */}
        <button
          type="button"
          className={`tv-header-btn tv-watchlist-trigger ${showWatchlist ? 'active' : ''}`}
          onClick={onToggleWatchlist}
          title="Bật/Tắt thanh Watchlist theo dõi mã chứng khoán"
        >
          <ListFilter size={15} />
          <span>Watchlist</span>
        </button>

        {/* Strategy Tester (Backtest Engine) */}
        <button
          type="button"
          className={`tv-header-btn tv-backtest-trigger ${showBacktest ? 'active' : ''}`}
          onClick={onToggleBacktest}
          title="Mở / Đóng bảng kiểm thử chiến lược Backtest Engine"
        >
          <Sparkles size={14} color="#e3b341" />
          <span>Backtest</span>
        </button>
      </div>
    </header>
  )
}
