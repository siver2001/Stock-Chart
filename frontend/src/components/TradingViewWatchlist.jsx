import React, { useState, useEffect, useRef, useMemo, useCallback } from 'react'
import { createPortal } from 'react-dom'
import {
  Plus,
  Trash2,
  X,
  ListFilter,
  TrendingUp,
  TrendingDown,
  Bookmark,
  Check,
  ChevronDown,
  ChevronRight,
  Globe,
  Layers,
  Maximize2,
  Minimize2,
  MoreHorizontal,
  ArrowUp,
  ArrowDown,
  RotateCcw,
  Sliders,
  FolderPlus,
  GripVertical,
  AlertCircle,
  Eye,
  ExternalLink,
  StickyNote,
} from 'lucide-react'
import { fetchQuotes, searchSymbols, isBrowserDirectGlobalSymbol } from '../api/stockApi'
import {
  isGlobalSymbol,
  isCryptoSymbol,
  getSymbolMeta,
  getPricePrecision,
  formatMarketPrice,
  formatDisplaySymbol,
  getSymbolLogoSpec,
  WATCHLIST_MARKET_FILTERS,
  getSymbolMarketGroup,
  getSymbolCountryTag,
} from '../utils/marketMeta'
import {
  syncWatchlistCloud,
  fetchWatchlistCloud,
  subscribeRealtimeSync,
  broadcastWatchlistSync,
} from '../services/cloudStorage'
import { isCloudEnabled } from '../lib/supabase'

export const PRESET_WATCHLISTS = {
  DEFAULT: {
    id: 'DEFAULT',
    name: 'Danh sách theo dõi',
    symbols: ['CEC', 'SSI', 'VCE', 'VIX', 'CTG', 'MBS', 'VTP', 'KDH', 'BID', 'BCM', 'CII', 'CMC', 'CTS', 'SHS', 'VPB', 'TPB', 'VDS'],
  },
  VN30: {
    id: 'VN30',
    name: 'VN30 Index',
    symbols: ['ACB', 'BCM', 'BID', 'BVH', 'CTG', 'FPT', 'GAS', 'GVR', 'HDB', 'HPG', 'MBB', 'MSN', 'MWG', 'PLX', 'POW', 'SAB', 'SHB', 'SSB', 'SSI', 'STB', 'TCB', 'TPB', 'VHM', 'VIB', 'VIC', 'VJC', 'VNM', 'VPB', 'VRE'],
  },
  SECURITIES: {
    id: 'SECURITIES',
    name: 'Ngành Chứng khoán',
    symbols: ['SSI', 'VIX', 'VND', 'HCM', 'VCI', 'MBS', 'SHS', 'CTS', 'FTS', 'BSI', 'AGR', 'VDS'],
  },
  BANKING: {
    id: 'BANKING',
    name: 'Ngành Ngân hàng',
    symbols: ['VCB', 'BID', 'CTG', 'TCB', 'MBB', 'ACB', 'VPB', 'HDB', 'STB', 'TPB', 'VIB', 'SHB', 'LPB'],
  },
  REAL_ESTATE: {
    id: 'REAL_ESTATE',
    name: 'Ngành Bất động sản',
    symbols: ['VHM', 'VIC', 'VRE', 'NVL', 'PDR', 'DIG', 'DXG', 'KDH', 'NLG', 'CEO', 'BCM'],
  },
  STEEL: {
    id: 'STEEL',
    name: 'Ngành Thép',
    symbols: ['HPG', 'HSG', 'NKG', 'VGS', 'TLH'],
  },
}

const STORAGE_KEY = 'vn_stock_watchlist'
const FLAGS_STORAGE_KEY = 'vn_watchlist_flags'
const COLUMNS_STORAGE_KEY = 'vn_watchlist_columns'
const EXPANDED_STORAGE_KEY = 'vn_watchlist_expanded'
const ACTIVE_LIST_KEY = 'vn_watchlist_active_preset'
const WIDTH_STORAGE_KEY = 'vn_watchlist_custom_width'
const QUOTES_STORAGE_KEY = 'vn_watchlist_quotes_cache'
const GROUP_BY_MARKET_KEY = 'vn_watchlist_group_by_market'
const NOTES_STORAGE_KEY = 'vn_symbol_notes'

export const FLAG_COLORS = [
  { id: 'red', name: 'Đỏ (Cắt lỗ / Chú ý)', hex: '#f23645' },
  { id: 'blue', name: 'Xanh dương (Trụ / Bluechip)', hex: '#2962ff' },
  { id: 'green', name: 'Xanh lá (Điểm mua / Tăng)', hex: '#089981' },
  { id: 'yellow', name: 'Vàng (Theo dõi tín hiệu)', hex: '#e3b341' },
  { id: 'purple', name: 'Tím (Tiềm năng / Siêu cổ)', hex: '#a855f7' },
  { id: 'orange', name: 'Cam (Biến động / Lướt)', hex: '#f97316' },
]

export const STOCK_BRANDS = {
  SSI: { bg: '#c4161c', text: '#ffffff', label: 'SSI' },
  CEC: { bg: '#0284c7', text: '#ffffff', label: 'CEC' },
  VCE: { bg: '#089981', text: '#ffffff', label: 'VCE' },
  VIX: { bg: '#2962ff', text: '#ffffff', label: 'VIX' },
  CTG: { bg: '#0066b3', text: '#ffffff', label: 'CTG' },
  MBS: { bg: '#b91c1c', text: '#ffffff', label: '★' },
  VTP: { bg: '#e11d48', text: '#ffffff', label: 'V' },
  KDH: { bg: '#15803d', text: '#ffffff', label: 'K' },
  BID: { bg: '#1e3a8a', text: '#ffffff', label: 'BID' },
  BCM: { bg: '#ea580c', text: '#ffffff', label: '⌂' },
  CII: { bg: '#0284c7', text: '#ffffff', label: 'CII' },
  CMC: { bg: '#7c3aed', text: '#ffffff', label: 'CMC' },
  CTS: { bg: '#0284c7', text: '#ffffff', label: 'CTS' },
  SHS: { bg: '#ea580c', text: '#ffffff', label: 'SHS' },
  VPB: { bg: '#059669', text: '#ffffff', label: 'VPB' },
  TPB: { bg: '#7c3aed', text: '#ffffff', label: 'TPB' },
  VDS: { bg: '#dc2626', text: '#ffffff', label: 'VDS' },
  VCB: { bg: '#047857', text: '#ffffff', label: 'VCB' },
  FPT: { bg: '#f97316', text: '#ffffff', label: 'FPT' },
  HPG: { bg: '#0369a1', text: '#ffffff', label: 'HPG' },
  TCB: { bg: '#dc2626', text: '#ffffff', label: 'TCB' },
  MWG: { bg: '#ca8a04', text: '#ffffff', label: 'MWG' },
  VHM: { bg: '#b45309', text: '#ffffff', label: 'VHM' },
  VIC: { bg: '#b91c1c', text: '#ffffff', label: 'VIC' },
  VND: { bg: '#f59e0b', text: '#ffffff', label: 'VND' },
  MBB: { bg: '#1d4ed8', text: '#ffffff', label: 'MBB' },
  ACB: { bg: '#0284c7', text: '#ffffff', label: 'ACB' },
  STB: { bg: '#0369a1', text: '#ffffff', label: 'STB' },
  GAS: { bg: '#0284c7', text: '#ffffff', label: 'GAS' },
  DGC: { bg: '#047857', text: '#ffffff', label: 'DGC' },
  PVD: { bg: '#0369a1', text: '#ffffff', label: 'PVD' },
  NVL: { bg: '#b45309', text: '#ffffff', label: 'NVL' },
  PDR: { bg: '#b91c1c', text: '#ffffff', label: 'PDR' },
  DIG: { bg: '#0284c7', text: '#ffffff', label: 'DIG' },
  DXG: { bg: '#059669', text: '#ffffff', label: 'DXG' },
  VNINDEX: { bg: '#2962ff', text: '#ffffff', label: 'VN' },
  VN30: { bg: '#a855f7', text: '#ffffff', label: '30' },
}

export function getStockBrand(sym = '') {
  if (STOCK_BRANDS[sym]) {
    const b = STOCK_BRANDS[sym]
    return {
      bg: b.bg,
      text: b.text,
      label: b.label,
      bgColor: b.bg,
      color: b.text,
      initials: b.label,
      name: sym,
    }
  }
  let hash = 0
  for (let i = 0; i < sym.length; i++) {
    hash = sym.charCodeAt(i) + ((hash << 5) - hash)
  }
  const hue = Math.abs(hash) % 360
  const bg = `hsl(${hue}, 65%, 42%)`
  return {
    bg,
    text: '#ffffff',
    label: sym.slice(0, 3),
    bgColor: bg,
    color: '#ffffff',
    initials: sym.slice(0, 3),
    name: sym,
  }
}

// Module-level failed URL memory so fallback CDNs resolve instantly without re-fetching 404s
const FAILED_LOGO_URLS = new Set()

function pickNextValidUrlIndex(urls = [], startIdx = 0) {
  for (let i = startIdx; i < urls.length; i++) {
    if (urls[i] && !FAILED_LOGO_URLS.has(urls[i])) return i
  }
  return -1
}

function LogoCircle({
  urls = [],
  label = '',
  bg = '#1e222d',
  fg = '#ffffff',
  fullBleed = false,
  className = '',
  style = undefined,
  title = '',
}) {
  const urlsKey = urls.join('|')
  const [urlIdx, setUrlIdx] = useState(() => pickNextValidUrlIndex(urls, 0))

  useEffect(() => {
    setUrlIdx(pickNextValidUrlIndex(urls, 0))
  }, [urlsKey])

  const activeUrl = urlIdx >= 0 && urlIdx < urls.length ? urls[urlIdx] : ''

  if (activeUrl) {
    return (
      <div
        className={`${className} has-img ${fullBleed ? 'full-bleed' : ''}`}
        style={style}
        title={title}
      >
        <img
          src={activeUrl}
          alt={label}
          className="tv-wl-logo-img"
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          draggable={false}
          onError={() => {
            FAILED_LOGO_URLS.add(activeUrl)
            setUrlIdx(pickNextValidUrlIndex(urls, urlIdx + 1))
          }}
        />
      </div>
    )
  }

  return (
    <div
      className={className}
      style={{ ...(style || {}), backgroundColor: bg, color: fg }}
      title={title}
    >
      <span>{label}</span>
    </div>
  )
}

// TradingView-grade Multi-Market Symbol Logo (Crypto Pairs, Forex Flags, Metals, US/Global/VN Stocks, Indices)
export const StockLogo = React.memo(function StockLogo({ symbol = '', size = 'normal', className = '' }) {
  const cleanSym = (symbol || '').trim().toUpperCase()
  if (!cleanSym) return null

  const spec = getSymbolLogoSpec(cleanSym)
  const brand = getStockBrand(spec?.baseLabel || cleanSym)
  const isNumericSize = typeof size === 'number' && Number.isFinite(size) && size > 0
  const sizeClass = isNumericSize ? '' : size
  const fallbackBg = spec?.bg || brand.bg || '#1e222d'
  const fallbackFg = spec?.text || brand.text || '#ffffff'
  const label = spec?.baseLabel || brand.label || cleanSym.slice(0, 3)
  const tooltip = `${cleanSym} · ${spec?.exchange || 'HOSE'}`

  // Dual overlapping TradingView pair emblem (Crypto pairs like AAVE/USDT, BTC/USD & Forex/Gold like XAU/USD, EUR/USD)
  if (spec?.kind === 'pair') {
    const pairStyle = isNumericSize
      ? { width: `${Math.round(size * 1.18)}px`, height: `${size}px` }
      : undefined
    const baseStyle = isNumericSize
      ? { width: `${Math.round(size * 0.78)}px`, height: `${Math.round(size * 0.78)}px`, fontSize: `${Math.max(6, Math.round(size * 0.3))}px` }
      : undefined
    const quoteStyle = isNumericSize
      ? { width: `${Math.round(size * 0.64)}px`, height: `${Math.round(size * 0.64)}px`, fontSize: `${Math.max(5, Math.round(size * 0.24))}px` }
      : undefined

    return (
      <div
        className={`tv-wl-logo-pair ${sizeClass} ${className}`}
        style={pairStyle}
        title={tooltip}
      >
        <LogoCircle
          urls={spec.quoteUrls}
          label={spec.quoteLabel}
          bg="#26a17b"
          fg="#ffffff"
          fullBleed
          className="tv-wl-logo-pair-quote"
          style={quoteStyle}
        />
        <LogoCircle
          urls={spec.baseUrls}
          label={label}
          bg={fallbackBg}
          fg={fallbackFg}
          fullBleed
          className="tv-wl-logo-pair-base"
          style={baseStyle}
        />
      </div>
    )
  }

  const singleStyle = isNumericSize
    ? { width: `${size}px`, height: `${size}px`, fontSize: `${Math.max(7, Math.round(size * 0.36))}px` }
    : undefined

  return (
    <LogoCircle
      urls={spec?.baseUrls || []}
      label={label}
      bg={fallbackBg}
      fg={fallbackFg}
      fullBleed={Boolean(spec?.fullBleed)}
      className={`tv-wl-logo-avatar ${sizeClass} ${className}`}
      style={singleStyle}
      title={tooltip}
    />
  )
})

const WatchlistRow = React.memo(function WatchlistRow({
  sym,
  idx,
  isActive,
  allowDrag,
  isDragging,
  isDragOver,
  flagHex,
  flagName,
  showFlags,
  showLogo,
  isCompact,
  showOriginBadge,
  showLastPriceCol,
  showChangeCol,
  showPctCol,
  showVolCol,
  changeClass,
  dotClass,
  formattedPrice,
  formattedChange,
  formattedPct,
  formattedVol,
  flashClass,
  originCode,
  originTitle,
  onSelectSymbol,
  onToggleColorPicker,
  onRemove,
  onDragStart,
  onDragOver,
  onDragLeave,
  onDrop,
  onDragEnd,
}) {
  return (
    <div
      id={`tv-wl-row-${sym}`}
      className={`tv-wl-row ${isActive ? 'active' : ''} ${isDragging ? 'dragging' : ''} ${isDragOver ? 'drag-over' : ''}`}
      draggable={allowDrag}
      onDragStart={allowDrag ? (e) => onDragStart(e, idx) : undefined}
      onDragOver={allowDrag ? (e) => onDragOver(e, idx) : undefined}
      onDragLeave={allowDrag ? onDragLeave : undefined}
      onDrop={allowDrag ? (e) => onDrop(e, idx) : undefined}
      onDragEnd={allowDrag ? onDragEnd : undefined}
      onClick={() => onSelectSymbol(sym)}
    >
      {allowDrag && (
        <span className="tv-wl-drag-grip" title="Nắm giữ để kéo thả đổi vị trí">
          <GripVertical size={12} />
        </span>
      )}

      <div className="tv-wl-col-symbol">
        {showFlags && (
          <div
            className="tv-wl-ribbon-wrap"
            draggable={false}
            onMouseDown={(e) => e.stopPropagation()}
            onClick={(e) => onToggleColorPicker(sym, e)}
            title={flagHex ? `Đang gắn nhãn ${flagName}` : `Gắn nhãn màu cho ${sym}`}
          >
            <Bookmark
              size={13}
              className={`tv-wl-ribbon ${flagHex ? 'has-flag' : ''}`}
              fill={flagHex || 'currentColor'}
              color={flagHex || 'currentColor'}
              strokeWidth={1.5}
            />
          </div>
        )}

        {showLogo && <StockLogo symbol={sym} />}

        <span className="tv-wl-ticker-name" title={sym}>
          {formatDisplaySymbol(sym)}
        </span>

        {showOriginBadge && (
          <span
            className={`tv-wl-origin-badge origin-${(originCode || 'vn').toLowerCase()}`}
            title={originTitle}
          >
            {originCode}
          </span>
        )}

        {!isCompact && (
          <span className={`tv-wl-market-dot ${dotClass}`} title="Trạng thái phiên giao dịch" />
        )}
      </div>

      {showLastPriceCol && (
        <div className={`tv-wl-col-last ${flashClass}`}>
          <span>{formattedPrice}</span>
        </div>
      )}

      {showChangeCol && (
        <div className={`tv-wl-col-change ${changeClass}`}>
          <span>{formattedChange}</span>
        </div>
      )}

      {showPctCol && (
        <div className={`tv-wl-col-pct ${changeClass}`}>
          <span>{formattedPct}</span>
        </div>
      )}

      {showVolCol && (
        <div className="tv-wl-col-vol">
          <span>{formattedVol}</span>
        </div>
      )}

      <button
        type="button"
        className="tv-wl-row-delete-btn"
        onClick={(e) => onRemove(sym, e)}
        title={`Xóa ${sym} khỏi danh sách`}
      >
        <Trash2 size={12} />
      </button>
    </div>
  )
})

// Helper to verify if Vietnam stock market is currently in open trading hours
export function isVietnamMarketOpen() {
  const now = new Date()
  const utc = now.getTime() + now.getTimezoneOffset() * 60000
  const vnTime = new Date(utc + 3600000 * 7)
  const day = vnTime.getDay()
  if (day === 0 || day === 6) return false // Weekend
  const mins = vnTime.getHours() * 60 + vnTime.getMinutes()
  return (mins >= 540 && mins <= 690) || (mins >= 780 && mins <= 900)
}

export default function TradingViewWatchlist({
  activeSymbol,
  activePeriod,
  onSelectSymbol,
  onClose,
  latestBar,
  onOpenAddSymbolModal,
  onSymbolsChange,
  onQuotesUpdate,
  toggleSymbolRef,
  embeddedMobile = false,
}) {
  const isDailyPeriod =
    !activePeriod ||
    (activePeriod.timespan === 'day' && Number(activePeriod.multiplier || 1) === 1)
  const [activePresetId, setActivePresetId] = useState(() => {
    return localStorage.getItem(ACTIVE_LIST_KEY) || 'DEFAULT'
  })

  const [symbols, setSymbols] = useState(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEY)
      if (saved) return JSON.parse(saved)
    } catch {}
    return PRESET_WATCHLISTS.DEFAULT.symbols
  })

  const [symbolFlags, setSymbolFlags] = useState(() => {
    try {
      const saved = localStorage.getItem(FLAGS_STORAGE_KEY)
      if (saved) return JSON.parse(saved)
    } catch {}
    return {
      VCE: 'red', // Match red flag in user screenshot
    }
  })

  // Visible columns configuration
  const [visibleColumns, setVisibleColumns] = useState(() => {
    try {
      const saved = localStorage.getItem(COLUMNS_STORAGE_KEY)
      if (saved) return JSON.parse(saved)
    } catch {}
    return {
      lastPrice: true, // Lần cuối
      change: true,    // Th.đổi
      pctChange: true, // %ThĐổi
      volume: false,   // Khối lượng
      logo: true,      // Logo công ty
      flags: true,     // Cờ đánh dấu
    }
  })

  const [isExpanded, setIsExpanded] = useState(() => {
    return localStorage.getItem(EXPANDED_STORAGE_KEY) === 'true'
  })

  // Resizable drawer width state & handle (supports compact mode down to 165px)
  const [drawerWidth, setDrawerWidth] = useState(() => {
    try {
      const saved = localStorage.getItem(WIDTH_STORAGE_KEY)
      if (saved) {
        const num = Number(saved)
        if (num >= 165 && num <= 700) return num
      }
    } catch {}
    return isExpanded ? 440 : 330
  })
  const [isResizing, setIsResizing] = useState(false)
  const isResizingRef = useRef(false)
  const resizeCleanupRef = useRef(null)

  useEffect(() => () => {
    resizeCleanupRef.current?.()
  }, [])

  // Autocomplete and ticker validation states
  const [suggestions, setSuggestions] = useState([])
  const [showSuggestions, setShowSuggestions] = useState(false)
  const [isSearching, setIsSearching] = useState(false)
  const [addError, setAddError] = useState('')
  const allKnownSymbolsRef = useRef(new Set())
  const searchDebounceRef = useRef(null)
  const suggestionsRef = useRef(null)

  // Drag and drop reordering states
  const [draggedIndex, setDraggedIndex] = useState(null)
  const [dragOverIndex, setDragOverIndex] = useState(null)

  const [colorFilter, setColorFilter] = useState('ALL')
  const [marketFilter, setMarketFilter] = useState('ALL')
  const [symbolNotes, setSymbolNotes] = useState(() => {
    try {
      const saved = localStorage.getItem(NOTES_STORAGE_KEY)
      return saved ? JSON.parse(saved) : {}
    } catch {
      return {}
    }
  })
  const [showNoteEditor, setShowNoteEditor] = useState(false)
  const [groupByMarket, setGroupByMarket] = useState(() => {
    try {
      return localStorage.getItem(GROUP_BY_MARKET_KEY) === 'true'
    } catch {
      return false
    }
  })
  const [collapsedGroups, setCollapsedGroups] = useState({})
  const [showMarketMenu, setShowMarketMenu] = useState(false)
  const [marketMenuPos, setMarketMenuPos] = useState({ top: 0, left: 0 })
  const [showFlagMenu, setShowFlagMenu] = useState(false)
  const [flagMenuPos, setFlagMenuPos] = useState({ top: 0, left: 0 })
  const [activeColorPickerSym, setActiveColorPickerSym] = useState(null)
  const [colorPickerPos, setColorPickerPos] = useState({ top: 0, left: 0 })
  const [newTicker, setNewTicker] = useState('')
  const [showAddInput, setShowAddInput] = useState(false)
  const [showPresetDropdown, setShowPresetDropdown] = useState(false)
  const [showOptionsMenu, setShowOptionsMenu] = useState(false)
  const [quotes, setQuotes] = useState(() => {
    try {
      const saved = localStorage.getItem(QUOTES_STORAGE_KEY)
      if (saved) {
        const parsed = JSON.parse(saved)
        if (parsed && typeof parsed === 'object') return parsed
      }
    } catch {}
    return {}
  })
  const [flashes, setFlashes] = useState({})

  // Sorting: { column: 'symbol' | 'lastPrice' | 'change' | 'pctChange' | 'volume', direction: 'asc' | 'desc' | 'default' }
  const [sortConfig, setSortConfig] = useState({ column: 'default', direction: 'default' })

  const colorPickerRef = useRef(null)
  const marketMenuRef = useRef(null)
  const marketTriggerRef = useRef(null)
  const flagMenuRef = useRef(null)
  const flagTriggerRef = useRef(null)
  const presetDropdownRef = useRef(null)
  const optionsMenuRef = useRef(null)
  const addInputRef = useRef(null)

  // Persist settings
  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(symbols))
    } catch {}
  }, [symbols])

  useEffect(() => {
    try {
      localStorage.setItem(FLAGS_STORAGE_KEY, JSON.stringify(symbolFlags))
    } catch {}
  }, [symbolFlags])

  // Keep parent App synchronized with current watchlist symbols & expose toggle helper for SymbolSearchModal
  useEffect(() => {
    onSymbolsChange?.(symbols)
  }, [symbols, onSymbolsChange])

  useEffect(() => {
    if (!toggleSymbolRef) return
    toggleSymbolRef.current = (rawTicker, action = 'toggle') => {
      const ticker = String(rawTicker || '').trim().toUpperCase()
      if (!ticker) return
      setSymbols((prev) => {
        const exists = prev.some((s) => s.toUpperCase() === ticker)
        if (action === 'add') {
          return exists ? prev : [ticker, ...prev]
        }
        if (action === 'remove') {
          return prev.filter((s) => s.toUpperCase() !== ticker)
        }
        return exists ? prev.filter((s) => s.toUpperCase() !== ticker) : [ticker, ...prev]
      })
    }
    return () => {
      if (toggleSymbolRef) toggleSymbolRef.current = null
    }
  }, [toggleSymbolRef])

  useEffect(() => {
    try {
      localStorage.setItem(COLUMNS_STORAGE_KEY, JSON.stringify(visibleColumns))
    } catch {}
  }, [visibleColumns])

  useEffect(() => {
    try {
      localStorage.setItem(EXPANDED_STORAGE_KEY, String(isExpanded))
    } catch {}
  }, [isExpanded])

  useEffect(() => {
    try {
      localStorage.setItem(ACTIVE_LIST_KEY, activePresetId)
    } catch {}
  }, [activePresetId])

  useEffect(() => {
    try {
      localStorage.setItem(WIDTH_STORAGE_KEY, String(drawerWidth))
    } catch {}
  }, [drawerWidth])

  useEffect(() => {
    try {
      localStorage.setItem(GROUP_BY_MARKET_KEY, String(groupByMarket))
    } catch {}
  }, [groupByMarket])

  useEffect(() => {
    try {
      localStorage.setItem(NOTES_STORAGE_KEY, JSON.stringify(symbolNotes))
    } catch {}
  }, [symbolNotes])

  useEffect(() => {
    if (onQuotesUpdate && quotes && Object.keys(quotes).length > 0) {
      onQuotesUpdate(quotes)
    }
  }, [quotes, onQuotesUpdate])

  // Preload known symbols list for instant O(1) existence validation
  useEffect(() => {
    let isMounted = true
    searchSymbols('').then((list) => {
      if (isMounted && Array.isArray(list)) {
        const s = new Set(list.map((it) => (it.ticker || it.symbol || '').toUpperCase()))
        allKnownSymbolsRef.current = s
      }
    }).catch(() => {})
    return () => {
      isMounted = false
    }
  }, [])

  // Background Cloud Restore on mount & Realtime Broadcast Sync listener
  const hasLoadedCloudRef = useRef(false)
  const isFirstRenderRef = useRef(true)
  const lastWatchlistSnapshotRef = useRef('')
  const symbolsRef = useRef(symbols)
  symbolsRef.current = symbols
  const symbolFlagsRef = useRef(symbolFlags)
  symbolFlagsRef.current = symbolFlags

  const reloadFromCloud = useCallback(() => {
    if (!isCloudEnabled()) {
      hasLoadedCloudRef.current = true
      return
    }
    fetchWatchlistCloud().then((cloudData) => {
      if (!cloudData) {
        hasLoadedCloudRef.current = true
        return
      }
      const nextSyms = Array.isArray(cloudData.symbols) && cloudData.symbols.length > 0 ? cloudData.symbols : null
      const nextFlags = cloudData.flags && typeof cloudData.flags === 'object' ? cloudData.flags : null
      if (nextSyms || nextFlags) {
        lastWatchlistSnapshotRef.current = JSON.stringify({
          symbols: nextSyms || symbolsRef.current,
          flags: nextFlags || symbolFlagsRef.current,
        })
      }
      if (nextSyms) {
        setSymbols(nextSyms)
        try { localStorage.setItem(STORAGE_KEY, JSON.stringify(nextSyms)) } catch {}
      }
      if (nextFlags) {
        setSymbolFlags(nextFlags)
        try { localStorage.setItem(FLAGS_STORAGE_KEY, JSON.stringify(nextFlags)) } catch {}
      }
      hasLoadedCloudRef.current = true
    }).catch(() => {
      hasLoadedCloudRef.current = true
    })
  }, [])

  useEffect(() => {
    reloadFromCloud()

    const unsubRt = isCloudEnabled()
      ? subscribeRealtimeSync({
          onWatchlistSync: (payload) => {
            if (!payload) return
            const nextSyms = Array.isArray(payload.symbols) && payload.symbols.length > 0 ? payload.symbols : null
            const nextFlags = payload.flags && typeof payload.flags === 'object' ? payload.flags : null
            if (nextSyms || nextFlags) {
              lastWatchlistSnapshotRef.current = JSON.stringify({
                symbols: nextSyms || symbolsRef.current,
                flags: nextFlags || symbolFlagsRef.current,
              })
            }
            if (nextSyms) {
              setSymbols(nextSyms)
              try { localStorage.setItem(STORAGE_KEY, JSON.stringify(nextSyms)) } catch {}
            }
            if (nextFlags) {
              setSymbolFlags(nextFlags)
              try { localStorage.setItem(FLAGS_STORAGE_KEY, JSON.stringify(nextFlags)) } catch {}
            }
          },
        })
      : () => {}

    const handleSyncEvent = () => reloadFromCloud()
    window.addEventListener('vn_stock_reload_cloud_watchlist', handleSyncEvent)
    return () => {
      unsubRt()
      window.removeEventListener('vn_stock_reload_cloud_watchlist', handleSyncEvent)
    }
  }, [reloadFromCloud])

  // Debounced Cloud Sync + Instant Realtime Broadcast for Watchlist (only after initial load has completed)
  const watchlistCloudTimerRef = useRef(null)
  useEffect(() => {
    if (!isCloudEnabled()) return
    if (isFirstRenderRef.current) {
      isFirstRenderRef.current = false
      return
    }
    if (!hasLoadedCloudRef.current) return

    const currentSnapshot = JSON.stringify({ symbols, flags: symbolFlags })
    if (currentSnapshot === lastWatchlistSnapshotRef.current) {
      return
    }
    lastWatchlistSnapshotRef.current = currentSnapshot

    // Instant broadcast to other open machines (~0.1s)
    broadcastWatchlistSync(symbols, symbolFlags)

    if (watchlistCloudTimerRef.current) clearTimeout(watchlistCloudTimerRef.current)
    watchlistCloudTimerRef.current = setTimeout(() => {
      syncWatchlistCloud(symbols, symbolFlags)
    }, 1000)
    return () => {
      if (watchlistCloudTimerRef.current) clearTimeout(watchlistCloudTimerRef.current)
    }
  }, [symbols, symbolFlags])

  // Close menus when clicking outside
  useEffect(() => {
    const handleClickOutside = (e) => {
      if (
        colorPickerRef.current &&
        !colorPickerRef.current.contains(e.target) &&
        !e.target.closest?.('.tv-wl-ribbon-wrap')
      ) {
        setActiveColorPickerSym(null)
      }
      if (
        marketMenuRef.current &&
        !marketMenuRef.current.contains(e.target) &&
        !marketTriggerRef.current?.contains(e.target)
      ) {
        setShowMarketMenu(false)
      }
      if (
        flagMenuRef.current &&
        !flagMenuRef.current.contains(e.target) &&
        !flagTriggerRef.current?.contains(e.target)
      ) {
        setShowFlagMenu(false)
      }
      if (presetDropdownRef.current && !presetDropdownRef.current.contains(e.target)) {
        setShowPresetDropdown(false)
      }
      if (optionsMenuRef.current && !optionsMenuRef.current.contains(e.target)) {
        setShowOptionsMenu(false)
      }
      if (suggestionsRef.current && !suggestionsRef.current.contains(e.target)) {
        setShowSuggestions(false)
      }
    }
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        setActiveColorPickerSym(null)
        setShowMarketMenu(false)
        setShowFlagMenu(false)
      }
    }
    document.addEventListener('mousedown', handleClickOutside)
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      document.removeEventListener('mousedown', handleClickOutside)
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [])

  // Focus add input when opened
  useEffect(() => {
    if (showAddInput && addInputRef.current) {
      addInputRef.current.focus()
    }
  }, [showAddInput])

  // Persist cached quotes to localStorage (debounced so UI stays 60fps & next reload is 0ms instant)
  const quotesCacheTimerRef = useRef(null)
  useEffect(() => {
    if (!quotes || Object.keys(quotes).length === 0) return
    if (quotesCacheTimerRef.current) clearTimeout(quotesCacheTimerRef.current)
    quotesCacheTimerRef.current = setTimeout(() => {
      try {
        const compact = {}
        const allowed = new Set((symbols || []).map((s) => s.toUpperCase()))
        for (const [sym, q] of Object.entries(quotes)) {
          if (allowed.size > 0 && !allowed.has(sym.toUpperCase())) continue
          if (q && q.close != null) {
            compact[sym] = {
              symbol: q.symbol || sym,
              close: q.close,
              ref_price: q.ref_price,
              change: q.change,
              pct_change: q.pct_change,
              volume: q.volume,
              timestamp: q.timestamp,
            }
          }
        }
        localStorage.setItem(QUOTES_STORAGE_KEY, JSON.stringify(compact))
      } catch {}
    }, 450)
    return () => {
      if (quotesCacheTimerRef.current) clearTimeout(quotesCacheTimerRef.current)
    }
  }, [quotes, symbols])

  // Batch fetch quotes for watchlist symbols (progressive chunking + overlap guard)
  const quoteFetchSeqRef = useRef(0)
  const isFetchingQuotesRef = useRef(false)
  useEffect(() => {
    let isMounted = true

    const applyQuoteChunk = (data) => {
      if (!isMounted || !data || Object.keys(data).length === 0) return
      const marketOpen = isVietnamMarketOpen()
      setQuotes((prev) => {
        const nextFlashes = {}
        let hasFlash = false
        // Trigger flash animations during VN market hours for VN stocks, and 24/7 for global markets
        for (const [sym, q] of Object.entries(data)) {
          if (!marketOpen && !isGlobalSymbol(sym)) continue
          const oldQ = prev[sym]
          if (oldQ && oldQ.close != null && q.close != null && oldQ.close !== q.close) {
            if (q.close > oldQ.close) {
              nextFlashes[sym] = 'up'
              hasFlash = true
            } else if (q.close < oldQ.close) {
              nextFlashes[sym] = 'down'
              hasFlash = true
            }
          }
        }
        if (hasFlash) {
          setFlashes((f) => ({ ...f, ...nextFlashes }))
          setTimeout(() => {
            if (isMounted) {
              setFlashes((f) => {
                const cleaned = { ...f }
                Object.keys(nextFlashes).forEach((k) => delete cleaned[k])
                return cleaned
              })
            }
          }, 800)
        }
        return { ...prev, ...data }
      })
    }

    const loadQuotes = async (force = false) => {
      if (!symbols || symbols.length === 0) return
      if (!force && isFetchingQuotesRef.current) return
      isFetchingQuotesRef.current = true
      const seq = ++quoteFetchSeqRef.current
      // Split into first 60 (visible viewport priority) and remaining chunks
      const CHUNK_SIZE = 70
      const chunks = []
      for (let i = 0; i < symbols.length; i += CHUNK_SIZE) {
        chunks.push(symbols.slice(i, i + CHUNK_SIZE))
      }

      try {
        await Promise.all(
          chunks.map(async (chunk) => {
            try {
              const data = await fetchQuotes(chunk)
              if (isMounted && seq === quoteFetchSeqRef.current && data) {
                applyQuoteChunk(data)
              }
            } catch (err) {
              console.warn('Chunk quote fetch failed:', err)
            }
          })
        )
      } catch (err) {
        console.warn('Could not fetch quotes batch:', err)
      } finally {
        if (seq === quoteFetchSeqRef.current) {
          isFetchingQuotesRef.current = false
        }
      }
    }

    const vnSyms = symbols.filter((s) => !isGlobalSymbol(s))
    const directGlobalSyms = symbols.filter((s) => isGlobalSymbol(s) && isBrowserDirectGlobalSymbol(s))
    const backendGlobalSyms = symbols.filter((s) => isGlobalSymbol(s) && !isBrowserDirectGlobalSymbol(s))
    const fastOpenSyms = [...vnSyms, ...directGlobalSyms]

    loadQuotes(true)

    // Self-rescheduling timers dynamically re-evaluate isVietnamMarketOpen() on every tick:
    // - During VN session: poll VN + browser-direct Crypto/Spot Gold every 3s (0 extra Vercel CPU for US/Forex!)
    // - Outside VN session: gentle 25s sweep (direct & backend globals run on their own dedicated timers below)
    let mainTimer = null
    const scheduleMain = () => {
      if (!isMounted) return
      const vnOpenNow = isVietnamMarketOpen()
      mainTimer = setTimeout(async () => {
        if (!isMounted) return
        if (typeof document === 'undefined' || !document.hidden) {
          if (vnOpenNow) {
            if (fastOpenSyms.length > 0 && !isFetchingQuotesRef.current) {
              isFetchingQuotesRef.current = true
              const seq = ++quoteFetchSeqRef.current
              try {
                const CHUNK_SIZE = 70
                const chunks = []
                for (let i = 0; i < fastOpenSyms.length; i += CHUNK_SIZE) {
                  chunks.push(fastOpenSyms.slice(i, i + CHUNK_SIZE))
                }
                await Promise.all(
                  chunks.map(async (chunk) => {
                    try {
                      const data = await fetchQuotes(chunk)
                      if (isMounted && seq === quoteFetchSeqRef.current && data) applyQuoteChunk(data)
                    } catch {}
                  })
                )
              } finally {
                if (seq === quoteFetchSeqRef.current) isFetchingQuotesRef.current = false
              }
            }
          } else {
            await loadQuotes(false)
          }
        }
        scheduleMain()
      }, vnOpenNow ? 3000 : 25000)
    }
    scheduleMain()

    // Keep browser-direct 24/7 Crypto & Spot Gold crisp every 4s when VN session is closed (0 Vercel CPU!)
    let directTimer = null
    let directFetching = false
    const scheduleDirect = () => {
      if (!isMounted || directGlobalSyms.length === 0) return
      directTimer = setTimeout(async () => {
        if (!isMounted) return
        if (!isVietnamMarketOpen() && !directFetching && (typeof document === 'undefined' || !document.hidden)) {
          directFetching = true
          const seqAtStart = quoteFetchSeqRef.current
          try {
            const data = await fetchQuotes(directGlobalSyms)
            if (isMounted && seqAtStart === quoteFetchSeqRef.current && data) {
              applyQuoteChunk(data)
            }
          } catch {
            // silent ignore
          } finally {
            directFetching = false
          }
        }
        scheduleDirect()
      }, 4000)
    }
    scheduleDirect()

    // Poll backend-only global symbols (US Stocks, Forex, EXNESS:*, alt exchanges) every 12s ALWAYS (even during VN hours!)
    let globalTimer = null
    let globalFetching = false
    const scheduleGlobal = () => {
      if (!isMounted || backendGlobalSyms.length === 0) return
      globalTimer = setTimeout(async () => {
        if (!isMounted) return
        if (!globalFetching && (typeof document === 'undefined' || !document.hidden)) {
          globalFetching = true
          const seqAtStart = quoteFetchSeqRef.current
          try {
            const data = await fetchQuotes(backendGlobalSyms)
            if (isMounted && seqAtStart === quoteFetchSeqRef.current && data) {
              applyQuoteChunk(data)
            }
          } catch {
            // silent ignore
          } finally {
            globalFetching = false
          }
        }
        scheduleGlobal()
      }, 12000)
    }
    scheduleGlobal()

    const onVis = () => {
      if (!document.hidden && isMounted) loadQuotes(false)
    }
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', onVis)
    }

    return () => {
      isMounted = false
      isFetchingQuotesRef.current = false
      if (mainTimer) clearTimeout(mainTimer)
      if (directTimer) clearTimeout(directTimer)
      if (globalTimer) clearTimeout(globalTimer)
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', onVis)
      }
    }
  }, [symbols])

  // Instantly reflect activeSymbol realtime latestBar (STRICTLY matching symbol to prevent cross-stock bleeding!)
  useEffect(() => {
    if (
      activeSymbol &&
      latestBar &&
      latestBar.symbol &&
      latestBar.symbol.toUpperCase() === activeSymbol.toUpperCase() &&
      latestBar.close != null
    ) {
      setQuotes((prev) => {
        const existing = prev[activeSymbol]
        const actUpper = String(activeSymbol || '').trim().toUpperCase()
        const isSpotMetal = actUpper === 'XAUUSD' || actUpper === 'XAGUSD'
        // Preserve 24h rolling ref_price/volume for Crypto AND gold-api Spot for XAUUSD/XAGUSD (no COMEX basis flicker on click!)
        if (isSpotMetal && existing?.source === 'spot:gold-api') {
          return prev
        }
        const useChartRef = isDailyPeriod && !isCryptoSymbol(activeSymbol) && !isSpotMetal
        // If close price and relevant volume haven't changed, skip re-render to avoid any UI jitter
        if (
          existing &&
          existing.close === latestBar.close &&
          (!useChartRef || existing.volume === latestBar.volume)
        ) {
          return prev
        }
        const refPrice = useChartRef
          ? (latestBar.ref_price || existing?.ref_price || latestBar.open || latestBar.close)
          : (existing?.ref_price || latestBar.ref_price || latestBar.open || latestBar.close)
        const diff =
          useChartRef && latestBar.change != null
            ? latestBar.change
            : latestBar.close - refPrice
        const pct =
          useChartRef && latestBar.pct_change != null
            ? latestBar.pct_change
            : (refPrice ? (diff / refPrice) * 100 : 0)
        return {
          ...prev,
          [activeSymbol]: {
            ...existing,
            symbol: activeSymbol,
            close: latestBar.close,
            open: useChartRef ? latestBar.open : (existing?.open ?? latestBar.open),
            high: useChartRef ? latestBar.high : (existing?.high ?? latestBar.high),
            low: useChartRef ? latestBar.low : (existing?.low ?? latestBar.low),
            volume: useChartRef ? latestBar.volume : (existing?.volume ?? latestBar.volume),
            ref_price: refPrice,
            change: diff,
            pct_change: Number(pct.toFixed(2)),
            timestamp: latestBar.timestamp,
          },
        }
      })
    }
  }, [activeSymbol, latestBar, isDailyPeriod])

  // Drawer width resizing logic
  const handleResizeStart = (e) => {
    e.preventDefault()
    resizeCleanupRef.current?.()
    isResizingRef.current = true
    setIsResizing(true)
    const startX = e.clientX
    const startWidth = drawerWidth

    const onMouseMove = (moveEv) => {
      if (!isResizingRef.current) return
      // Moving mouse left increases width (since drawer is docked to the right edge)
      const delta = startX - moveEv.clientX
      const nextW = Math.max(165, Math.min(650, startWidth + delta))
      setDrawerWidth(nextW)
    }

    const cleanup = () => {
      isResizingRef.current = false
      setIsResizing(false)
      document.removeEventListener('mousemove', onMouseMove)
      document.removeEventListener('mouseup', cleanup)
      resizeCleanupRef.current = null
    }

    resizeCleanupRef.current = cleanup
    document.addEventListener('mousemove', onMouseMove)
    document.addEventListener('mouseup', cleanup)
  }

  const handleToggleExpand = () => {
    setIsExpanded((prev) => {
      const next = !prev
      const nextW = next ? 460 : 330
      setDrawerWidth(nextW)
      try {
        localStorage.setItem(WIDTH_STORAGE_KEY, String(nextW))
        localStorage.setItem(EXPANDED_STORAGE_KEY, String(next))
      } catch {}
      return next
    })
  }

  // Autocomplete and search input change
  const handleTickerInputChange = (e) => {
    const val = e.target.value.toUpperCase()
    setNewTicker(val)
    setAddError('')

    if (searchDebounceRef.current) clearTimeout(searchDebounceRef.current)

    if (!val.trim()) {
      setSuggestions([])
      setShowSuggestions(false)
      return
    }

    searchDebounceRef.current = setTimeout(async () => {
      try {
        setIsSearching(true)
        const list = await searchSymbols(val.trim())
        if (Array.isArray(list)) {
          const filtered = list.filter((item) => {
            const symCode = (item.ticker || item.symbol || '').toUpperCase()
            const symName = (item.name || '').toUpperCase()
            const query = val.trim()
            return symCode.includes(query) || symName.includes(query)
          })
          setSuggestions(filtered.slice(0, 8))
          setShowSuggestions(filtered.length > 0)
        }
      } catch {
        setSuggestions([])
      } finally {
        setIsSearching(false)
      }
    }, 100)
  }

  // Strict symbol validation: only add if ticker exists on market!
  const addValidatedTicker = async (targetTicker) => {
    const clean = (targetTicker || '').trim().toUpperCase()
    if (!clean) return

    let exists = allKnownSymbolsRef.current.has(clean)

    // Check against suggestions if not in preloaded catalog
    if (!exists) {
      const foundInSug = suggestions.find(
        (s) => (s.ticker || s.symbol || '').toUpperCase() === clean
      )
      if (foundInSug) {
        exists = true
        allKnownSymbolsRef.current.add(clean)
      }
    }

    // Verify online via search if still unknown
    if (!exists) {
      try {
        const results = await searchSymbols(clean)
        const exactMatch = results.find(
          (r) => (r.ticker || r.symbol || '').toUpperCase() === clean
        )
        if (exactMatch) {
          exists = true
          allKnownSymbolsRef.current.add(clean)
        }
      } catch {}
    }

    if (!exists) {
      setAddError(`Mã "${clean}" không tồn tại hoặc không hợp lệ!`)
      return
    }

    if (!symbols.includes(clean)) {
      setSymbols((prev) => [clean, ...prev])
    }

    // Keep add bar open until user manually closes it, clear input & refocus for fast continuous addition
    setNewTicker('')
    setSuggestions([])
    setShowSuggestions(false)
    setAddError('')
    addInputRef.current?.focus()
  }

  // Quick view chart directly from search or click
  const handleViewStock = (targetTicker) => {
    const sym = (targetTicker || '').trim().toUpperCase()
    if (!sym) return
    onSelectSymbol(sym)
    setShowSuggestions(false)
    setSuggestions([])
    setNewTicker('')
    setAddError('')
    setTimeout(() => {
      const rowEl = document.getElementById(`tv-wl-row-${sym}`)
      if (rowEl) {
        rowEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
      }
    }, 60)
  }

  const handleAdd = (e) => {
    e.preventDefault()
    const query = newTicker.trim().toUpperCase()
    if (!query) return

    // If the ticker already exists in watchlist, immediately view its chart!
    if (symbols.includes(query)) {
      handleViewStock(query)
      return
    }

    const exact = suggestions.find(
      (s) => (s.ticker || s.symbol || '').toUpperCase() === query
    )
    if (exact) {
      addValidatedTicker(exact.ticker || exact.symbol)
    } else {
      addValidatedTicker(query)
    }
  }

  const handleSelectSuggestion = (ticker) => {
    addValidatedTicker(ticker)
  }

  const handleCloseAddBar = () => {
    setShowAddInput(false)
    setNewTicker('')
    setSuggestions([])
    setShowSuggestions(false)
    setAddError('')
  }

  // Drag and Drop row reordering
  const handleDragStart = (e, index) => {
    setDraggedIndex(index)
    e.dataTransfer.effectAllowed = 'move'
    e.dataTransfer.setData('text/plain', String(index))
  }

  const handleDragOver = (e, index) => {
    e.preventDefault()
    e.dataTransfer.dropEffect = 'move'
    if (dragOverIndex !== index) {
      setDragOverIndex(index)
    }
  }

  const handleDragLeave = () => {
    // Keep drag hover stable
  }

  const handleDrop = (e, targetIndex) => {
    e.preventDefault()
    if (draggedIndex === null || draggedIndex === targetIndex) {
      setDraggedIndex(null)
      setDragOverIndex(null)
      return
    }

    const draggedSym = sortedSymbols[draggedIndex]
    const targetSym = sortedSymbols[targetIndex]

    if (!draggedSym || !targetSym || draggedSym === targetSym) {
      setDraggedIndex(null)
      setDragOverIndex(null)
      return
    }

    // Reset sort configuration to default so custom drag order is preserved
    if (sortConfig.column !== 'default') {
      setSortConfig({ column: 'default', direction: 'default' })
    }

    setSymbols((prevSymbols) => {
      const next = [...prevSymbols]
      const fromIdx = next.indexOf(draggedSym)
      const toIdx = next.indexOf(targetSym)
      if (fromIdx !== -1 && toIdx !== -1) {
        const [moved] = next.splice(fromIdx, 1)
        next.splice(toIdx, 0, moved)
      }
      return next
    })

    setDraggedIndex(null)
    setDragOverIndex(null)
  }

  const handleDragEnd = () => {
    setDraggedIndex(null)
    setDragOverIndex(null)
  }

  const handleRemove = (sym, e) => {
    e.stopPropagation()
    setSymbols(symbols.filter((s) => s !== sym))
    if (symbolFlags[sym]) {
      const nextFlags = { ...symbolFlags }
      delete nextFlags[sym]
      setSymbolFlags(nextFlags)
    }
  }

  const handleSetFlag = (sym, colorId) => {
    setSymbolFlags((prev) => {
      const next = { ...prev }
      if (!colorId) {
        delete next[sym]
      } else {
        next[sym] = colorId
      }
      return next
    })
    setActiveColorPickerSym(null)
  }

  const handleToggleColorPicker = (sym, e) => {
    e.stopPropagation()
    if (activeColorPickerSym === sym) {
      setActiveColorPickerSym(null)
      return
    }
    const rect = e.currentTarget.getBoundingClientRect()
    const popoverWidth = 178
    const popoverHeight = symbolFlags[sym] ? 104 : 74
    const left = Math.min(Math.max(8, rect.left), window.innerWidth - popoverWidth - 8)
    const spaceBelow = window.innerHeight - rect.bottom
    const top =
      spaceBelow < popoverHeight + 12
        ? Math.max(8, rect.top - popoverHeight - 6)
        : rect.bottom + 6
    setColorPickerPos({ top, left })
    setActiveColorPickerSym(sym)
  }

  const handleSelectPreset = (presetKey) => {
    const preset = PRESET_WATCHLISTS[presetKey]
    if (preset) {
      setActivePresetId(presetKey)
      setSymbols(preset.symbols)
      setShowPresetDropdown(false)
    }
  }

  const toggleSort = (col) => {
    setSortConfig((prev) => {
      if (prev.column !== col) {
        return { column: col, direction: 'desc' }
      }
      if (prev.direction === 'desc') {
        return { column: col, direction: 'asc' }
      }
      return { column: 'default', direction: 'default' }
    })
  }

  const toggleColumnVisibility = (colKey) => {
    setVisibleColumns((prev) => ({
      ...prev,
      [colKey]: !prev[colKey],
    }))
  }

  // Format helpers (multi-market precision aware: VN stocks, US stocks, Forex, Crypto, Indices)
  const formatPrice = (val, sym) => formatMarketPrice(val, sym)

  const formatChange = (val, sym) => {
    if (val == null || Number.isNaN(Number(val))) return '0'
    const numVal = Number(val)
    const refClose = quotes[sym]?.close
    const prec = getPricePrecision(sym, refClose ?? Math.abs(numVal))
    if (!isGlobalSymbol(sym)) {
      return numVal.toLocaleString('vi-VN', {
        minimumFractionDigits: prec,
        maximumFractionDigits: prec,
      })
    }
    return numVal.toLocaleString('en-US', {
      minimumFractionDigits: prec,
      maximumFractionDigits: prec,
    })
  }

  const formatVol = (v) => {
    if (v == null) return '--'
    if (v >= 1e6) return `${(v / 1e6).toFixed(2)} M`
    if (v >= 1e3) return `${(v / 1e3).toFixed(1)} K`
    return new Intl.NumberFormat('vi-VN').format(Math.round(v))
  }

  // Count symbols per market/country group for filter dropdown
  const marketCounts = useMemo(() => {
    const counts = { ALL: symbols.length, VN: 0, US: 0, INTL: 0, FOREX: 0, CRYPTO: 0, INDEX: 0, FUTURES: 0 }
    for (const sym of symbols) {
      const grp = getSymbolMarketGroup(sym)
      counts[grp] = (counts[grp] || 0) + 1
    }
    return counts
  }, [symbols])

  // Total flagged count for flag dropdown badge
  const totalFlaggedCount = useMemo(() => {
    let n = 0
    for (const sym of symbols) {
      if (symbolFlags[sym]) n++
    }
    return n
  }, [symbols, symbolFlags])

  const handleToggleMarketMenu = (e) => {
    e.stopPropagation()
    setShowFlagMenu(false)
    if (showMarketMenu) {
      setShowMarketMenu(false)
      return
    }
    const rect = e.currentTarget.getBoundingClientRect()
    const menuWidth = 236
    const left = Math.min(Math.max(8, rect.left), window.innerWidth - menuWidth - 8)
    const top = Math.min(rect.bottom + 5, window.innerHeight - 280)
    setMarketMenuPos({ top, left })
    setShowMarketMenu(true)
  }

  const handleToggleFlagMenu = (e) => {
    e.stopPropagation()
    setShowMarketMenu(false)
    if (showFlagMenu) {
      setShowFlagMenu(false)
      return
    }
    const rect = e.currentTarget.getBoundingClientRect()
    const menuWidth = 224
    const left = Math.min(Math.max(8, rect.right - menuWidth), window.innerWidth - menuWidth - 8)
    const top = Math.min(rect.bottom + 5, window.innerHeight - 260)
    setFlagMenuPos({ top, left })
    setShowFlagMenu(true)
  }

  const toggleGroupCollapse = (groupId) => {
    setCollapsedGroups((prev) => ({ ...prev, [groupId]: !prev[groupId] }))
  }

  // Filtered and Sorted Symbols (combines Market/Country filter + Color Flag filter)
  const filteredSymbols = useMemo(() => {
    return symbols.filter((sym) => {
      if (colorFilter !== 'ALL' && symbolFlags[sym] !== colorFilter) return false
      if (marketFilter !== 'ALL' && getSymbolMarketGroup(sym) !== marketFilter) return false
      return true
    })
  }, [symbols, colorFilter, marketFilter, symbolFlags])

  const sortedSymbols = useMemo(() => {
    if (sortConfig.column === 'default' || sortConfig.direction === 'default') {
      return filteredSymbols
    }
    const { column, direction } = sortConfig
    const multiplier = direction === 'asc' ? 1 : -1

    return [...filteredSymbols].sort((a, b) => {
      const qA = quotes[a]
      const qB = quotes[b]

      if (column === 'symbol') {
        return a.localeCompare(b) * multiplier
      }
      if (column === 'lastPrice') {
        const pA = qA?.close ?? 0
        const pB = qB?.close ?? 0
        return (pA - pB) * multiplier
      }
      if (column === 'change') {
        const cA = qA?.change ?? 0
        const cB = qB?.change ?? 0
        return (cA - cB) * multiplier
      }
      if (column === 'pctChange') {
        const pctA = qA?.pct_change ?? 0
        const pctB = qB?.pct_change ?? 0
        return (pctA - pctB) * multiplier
      }
      if (column === 'volume') {
        const vA = qA?.volume ?? 0
        const vB = qB?.volume ?? 0
        return (vA - vB) * multiplier
      }
      return 0
    })
  }, [filteredSymbols, quotes, sortConfig])

  // Optional Market Group sections when "Gom nhóm theo thị trường" is enabled
  const shouldGroupByMarket = groupByMarket && marketFilter === 'ALL'
  const groupedSections = useMemo(() => {
    if (!shouldGroupByMarket) return []
    const buckets = new Map()
    for (const sym of sortedSymbols) {
      const grp = getSymbolMarketGroup(sym)
      if (!buckets.has(grp)) buckets.set(grp, [])
      buckets.get(grp).push(sym)
    }
    const order = ['CRYPTO', 'US', 'INTL', 'FOREX', 'INDEX', 'FUTURES', 'VN']
    const sections = []
    for (const grpId of order) {
      const list = buckets.get(grpId)
      if (list && list.length > 0) {
        const meta = WATCHLIST_MARKET_FILTERS.find((m) => m.id === grpId) || { id: grpId, label: grpId, badge: grpId }
        sections.push({ id: grpId, label: meta.label, badge: meta.badge || grpId, symbols: list })
      }
    }
    return sections
  }, [shouldGroupByMarket, sortedSymbols])

  // Visual symbol order for ArrowDown / ArrowUp navigation (respects collapsed groups)
  const navigableSymbols = useMemo(() => {
    if (!shouldGroupByMarket) return sortedSymbols
    const flat = []
    for (const sec of groupedSections) {
      if (!collapsedGroups[sec.id]) {
        flat.push(...sec.symbols)
      }
    }
    return flat.length > 0 ? flat : sortedSymbols
  }, [shouldGroupByMarket, groupedSections, collapsedGroups, sortedSymbols])

  // Responsive column visibility when user drags Watchlist narrow (ignore desktop width on mobile)
  const isCompact = !embeddedMobile && drawerWidth <= 255
  const isMedium = !embeddedMobile && !isCompact && drawerWidth <= 300
  const showLastPriceCol = visibleColumns.lastPrice && !isCompact
  const showChangeCol = visibleColumns.change && !isCompact && !isMedium
  const showPctCol = isCompact ? true : visibleColumns.pctChange
  const showVolCol = visibleColumns.volume && !isCompact && !isMedium

  // Keyboard ArrowDown / ArrowUp navigation through currently visible Watchlist symbols (TradingView style)
  useEffect(() => {
    const handleArrowNav = (e) => {
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return
      if (e.ctrlKey || e.metaKey || e.altKey) return
      const tag = (e.target?.tagName || '').toUpperCase()
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable) return
      // Do not hijack arrow keys when any modal, bot workspace, or mobile sheet is open
      if (document.querySelector('.tv-modal-backdrop, .tv-bot-workspace, .tv-bot-modal-backdrop, .tv-mob-sheet-backdrop')) return
      if (!navigableSymbols || navigableSymbols.length === 0) return

      e.preventDefault()
      const currUpper = (activeSymbol || '').toUpperCase()
      const currIdx = navigableSymbols.findIndex((s) => s.toUpperCase() === currUpper)
      let nextIdx = 0
      if (e.key === 'ArrowDown') {
        nextIdx = currIdx < 0 ? 0 : (currIdx + 1) % navigableSymbols.length
      } else {
        nextIdx = currIdx < 0 ? navigableSymbols.length - 1 : (currIdx - 1 + navigableSymbols.length) % navigableSymbols.length
      }
      const nextSym = navigableSymbols[nextIdx]
      if (nextSym) {
        onSelectSymbol(nextSym)
        requestAnimationFrame(() => {
          const rowEl = document.getElementById(`tv-wl-row-${nextSym}`)
          if (rowEl) {
            rowEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
          }
        })
      }
    }

    window.addEventListener('keydown', handleArrowNav)
    return () => window.removeEventListener('keydown', handleArrowNav)
  }, [navigableSymbols, activeSymbol, onSelectSymbol])

  // Active Symbol Detail
  const activeQuote = quotes[activeSymbol]
  const isMatchingLatestBar = Boolean(
    latestBar &&
    latestBar.symbol &&
    latestBar.symbol.toUpperCase() === (activeSymbol || '').toUpperCase()
  )
  const activePriceChange = activeQuote
    ? activeQuote.pct_change
    : isMatchingLatestBar && (latestBar.ref_price || latestBar.open)
    ? ((latestBar.close - (latestBar.ref_price || latestBar.open)) / (latestBar.ref_price || latestBar.open)) * 100
    : 0
  const isActiveUp = activePriceChange >= 0

  const activePresetName = PRESET_WATCHLISTS[activePresetId]?.name || 'Danh sách theo dõi'
  const activeMarketObj = WATCHLIST_MARKET_FILTERS.find((m) => m.id === marketFilter) || WATCHLIST_MARKET_FILTERS[0]
  const activeFlagObj = FLAG_COLORS.find((c) => c.id === colorFilter) || null
  const hasAnyFilter = marketFilter !== 'ALL' || colorFilter !== 'ALL'

  const renderSymbolRow = (sym, idx, allowDrag = true) => {
    const isActive = sym.toUpperCase() === (activeSymbol || '').toUpperCase()
    const flagId = symbolFlags[sym]
    const flagColor = FLAG_COLORS.find((c) => c.id === flagId)
    const quote = quotes[sym]

    let price = quote?.close
    let change = quote?.change ?? 0
    let pctChange = quote?.pct_change ?? 0
    let volume = quote?.volume

    const symUpper = String(sym || '').trim().toUpperCase()
    const isSpotMetalRow = symUpper === 'XAUUSD' || symUpper === 'XAGUSD'
    if (
      isActive &&
      latestBar &&
      latestBar.symbol &&
      latestBar.symbol.toUpperCase() === symUpper &&
      latestBar.close != null &&
      !(isSpotMetalRow && quote?.source === 'spot:gold-api')
    ) {
      price = latestBar.close
      const useChartRef = isDailyPeriod && !isCryptoSymbol(sym) && !isSpotMetalRow
      const ref = useChartRef
        ? (latestBar.ref_price || quote?.ref_price || latestBar.open || latestBar.close)
        : (quote?.ref_price || latestBar.ref_price || latestBar.open || latestBar.close)
      change = useChartRef && latestBar.change != null ? latestBar.change : price - ref
      pctChange =
        useChartRef && latestBar.pct_change != null
          ? latestBar.pct_change
          : (ref ? (change / ref) * 100 : 0)
      if (useChartRef && latestBar.volume != null) volume = latestBar.volume
    }

    const isUp = change > 0
    const isDown = change < 0
    const changeClass = isUp ? 'up' : isDown ? 'down' : 'zero'
    const dotClass = isUp ? 'dot-up' : isDown ? 'dot-down' : 'dot-neutral'
    const formattedPrice = formatPrice(price, sym)
    const formattedChange = formatChange(change, sym)
    const formattedPct = `${Number(pctChange || 0).toFixed(2)}%`
    const formattedVol = formatVol(volume)
    const showOriginBadge = !isCompact && !shouldGroupByMarket
    const origin = showOriginBadge ? getSymbolCountryTag(sym) : null

    return (
      <WatchlistRow
        key={sym}
        sym={sym}
        idx={idx}
        isActive={isActive}
        allowDrag={allowDrag}
        isDragging={allowDrag && draggedIndex === idx}
        isDragOver={allowDrag && dragOverIndex === idx && draggedIndex !== idx}
        flagHex={flagColor?.hex || ''}
        flagName={flagColor?.name || ''}
        showFlags={visibleColumns.flags}
        showLogo={visibleColumns.logo}
        isCompact={isCompact}
        showOriginBadge={showOriginBadge}
        showLastPriceCol={showLastPriceCol}
        showChangeCol={showChangeCol}
        showPctCol={showPctCol}
        showVolCol={showVolCol}
        changeClass={changeClass}
        dotClass={dotClass}
        formattedPrice={formattedPrice}
        formattedChange={formattedChange}
        formattedPct={formattedPct}
        formattedVol={formattedVol}
        flashClass={flashes[sym] ? `tv-flash-${flashes[sym]}` : ''}
        originCode={origin?.code || ''}
        originTitle={origin?.title || ''}
        onSelectSymbol={onSelectSymbol}
        onToggleColorPicker={handleToggleColorPicker}
        onRemove={handleRemove}
        onDragStart={handleDragStart}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onDragEnd={handleDragEnd}
      />
    )
  }

  return (
    <aside
      className={`tv-watchlist-drawer ${isExpanded ? 'tv-wl-expanded' : ''} ${isCompact ? 'tv-wl-compact' : ''} ${isResizing ? 'resizing' : ''} ${embeddedMobile ? 'tv-wl-mobile-embedded' : ''}`}
      style={embeddedMobile ? undefined : { width: `${drawerWidth}px` }}
    >
      {/* Draggable border handle on the left edge to shrink or widen drawer */}
      {!embeddedMobile && (
        <div
          className={`tv-wl-resize-handle ${isResizing ? 'active' : ''}`}
          onMouseDown={handleResizeStart}
          title="Kéo sang trái/phải để thu hẹp hoặc mở rộng danh sách"
        />
      )}

      {/* 1. Header Toolbar (TradingView exact styling) */}
      <div className="tv-watchlist-header">
        {/* Watchlist Preset Selector */}
        <div className="tv-wl-title-wrap" ref={presetDropdownRef}>
          <button
            type="button"
            className="tv-wl-dropdown-trigger"
            onClick={() => setShowPresetDropdown(!showPresetDropdown)}
            title="Đổi danh sách theo dõi"
          >
            <span className="tv-wl-title-text">{activePresetName}</span>
            <ChevronDown size={14} className={`tv-wl-chevron ${showPresetDropdown ? 'open' : ''}`} />
          </button>

          {/* Preset Dropdown Menu */}
          {showPresetDropdown && (
            <div className="tv-wl-preset-dropdown">
              <div className="tv-wl-dropdown-header">Danh sách mẫu</div>
              {Object.values(PRESET_WATCHLISTS).map((preset) => (
                <button
                  key={preset.id}
                  type="button"
                  className={`tv-wl-preset-item ${activePresetId === preset.id ? 'active' : ''}`}
                  onClick={() => handleSelectPreset(preset.id)}
                >
                  <span>{preset.name}</span>
                  <span className="tv-wl-preset-count">{preset.symbols.length} mã</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Action Buttons: Add, Expand, Options, Close */}
        <div className="tv-wl-header-actions">
          {/* Add Symbol (Opens TradingView-style multi-market Symbol Search Modal) */}
          <button
            type="button"
            className={`tv-wl-header-btn ${showAddInput ? 'active' : ''}`}
            onClick={() => {
              if (onOpenAddSymbolModal) {
                onOpenAddSymbolModal()
              } else {
                setShowAddInput(!showAddInput)
              }
            }}
            title="Thêm mã mới (Cổ phiếu VN, Quốc tế, Forex, Crypto, Chỉ số...)"
          >
            <Plus size={15} />
          </button>

          {/* Expand / Minimize Width (Desktop sidebar only) */}
          {!embeddedMobile && (
            <button
              type="button"
              className={`tv-wl-header-btn ${isExpanded ? 'active' : ''}`}
              onClick={handleToggleExpand}
              title={isExpanded ? 'Thu gọn chiều rộng (330px)' : 'Mở rộng hiển thị đầy đủ các cột (460px)'}
            >
              {isExpanded ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
            </button>
          )}

          {/* Three dots (...) Options menu */}
          <div className="tv-wl-options-wrap" ref={optionsMenuRef}>
            <button
              type="button"
              className={`tv-wl-header-btn ${showOptionsMenu ? 'active' : ''}`}
              onClick={() => setShowOptionsMenu(!showOptionsMenu)}
              title="Cấu hình hiển thị các cột (Lần cuối, Th.đổi, %ThĐổi, Khối lượng...)"
            >
              <MoreHorizontal size={15} />
            </button>

            {/* Column Visibility Config Popover */}
            {showOptionsMenu && (
              <div className="tv-wl-options-popover">
                <div className="tv-wl-opt-header">Cột hiển thị</div>
                <label className="tv-wl-opt-item">
                  <input
                    type="checkbox"
                    checked={visibleColumns.lastPrice}
                    onChange={() => toggleColumnVisibility('lastPrice')}
                  />
                  <span>Lần cuối (Giá khớp)</span>
                </label>
                <label className="tv-wl-opt-item">
                  <input
                    type="checkbox"
                    checked={visibleColumns.change}
                    onChange={() => toggleColumnVisibility('change')}
                  />
                  <span>Th.đổi (Biến động giá)</span>
                </label>
                <label className="tv-wl-opt-item">
                  <input
                    type="checkbox"
                    checked={visibleColumns.pctChange}
                    onChange={() => toggleColumnVisibility('pctChange')}
                  />
                  <span>%ThĐổi (% Tăng/Giảm)</span>
                </label>
                <label className="tv-wl-opt-item">
                  <input
                    type="checkbox"
                    checked={visibleColumns.volume}
                    onChange={() => toggleColumnVisibility('volume')}
                  />
                  <span>Khối lượng (Volume)</span>
                </label>
                <div className="tv-wl-opt-divider" />
                <label className="tv-wl-opt-item">
                  <input
                    type="checkbox"
                    checked={visibleColumns.logo}
                    onChange={() => toggleColumnVisibility('logo')}
                  />
                  <span>Biểu tượng (Logo)</span>
                </label>
                <label className="tv-wl-opt-item">
                  <input
                    type="checkbox"
                    checked={visibleColumns.flags}
                    onChange={() => toggleColumnVisibility('flags')}
                  />
                  <span>Cờ màu phân loại</span>
                </label>
                <div className="tv-wl-opt-divider" />
                <button
                  type="button"
                  className="tv-wl-opt-action-btn"
                  onClick={() => {
                    setSymbols(PRESET_WATCHLISTS.DEFAULT.symbols)
                    setShowOptionsMenu(false)
                  }}
                >
                  <RotateCcw size={12} />
                  <span>Khôi phục mặc định</span>
                </button>
              </div>
            )}
          </div>

          {/* Close Watchlist (Desktop sidebar only) */}
          {!embeddedMobile && (
            <button
              type="button"
              className="tv-wl-header-btn"
              onClick={onClose}
              title="Đóng thanh theo dõi"
            >
              <X size={15} />
            </button>
          )}
        </div>
      </div>

      {/* 2. Unified Compact Filter Bar (Market Dropdown + Flag Dropdown + Group-by-Market Toggle) */}
      <div className="tv-wl-filter-toolbar">
        {/* Market Filter Dropdown Trigger */}
        <button
          ref={marketTriggerRef}
          type="button"
          className={`tv-wl-select-btn ${marketFilter !== 'ALL' ? 'active' : ''} ${showMarketMenu ? 'open' : ''}`}
          onClick={handleToggleMarketMenu}
          title={`Lọc theo thị trường: ${activeMarketObj.fullLabel || activeMarketObj.label}`}
        >
          {marketFilter === 'ALL' ? (
            <Globe size={12} className="tv-wl-select-icon" />
          ) : (
            <span className={`tv-wl-origin-badge origin-${(activeMarketObj.badge || 'vn').toLowerCase()}`}>
              {activeMarketObj.badge || activeMarketObj.shortLabel}
            </span>
          )}
          <span className="tv-wl-select-label">
            {isCompact ? activeMarketObj.shortLabel : activeMarketObj.label}
          </span>
          <span className="tv-wl-select-count">{marketCounts[marketFilter] ?? filteredSymbols.length}</span>
          <ChevronDown size={12} className={`tv-wl-select-caret ${showMarketMenu ? 'open' : ''}`} />
        </button>

        {/* Flag / Color Filter Dropdown Trigger */}
        <button
          ref={flagTriggerRef}
          type="button"
          className={`tv-wl-select-btn flag-btn ${colorFilter !== 'ALL' ? 'active' : ''} ${showFlagMenu ? 'open' : ''}`}
          style={
            activeFlagObj
              ? {
                  borderColor: `${activeFlagObj.hex}66`,
                  backgroundColor: `${activeFlagObj.hex}18`,
                  color: activeFlagObj.hex,
                }
              : undefined
          }
          onClick={handleToggleFlagMenu}
          title={activeFlagObj ? `Đang lọc nhãn: ${activeFlagObj.name}` : 'Lọc theo nhãn màu'}
        >
          {activeFlagObj ? (
            <span className="tv-wl-color-dot" style={{ backgroundColor: activeFlagObj.hex }} />
          ) : (
            <Bookmark size={11} className="tv-wl-select-icon" />
          )}
          {!isCompact && (
            <span className="tv-wl-select-label">
              {activeFlagObj ? activeFlagObj.name.split(' (')[0] : 'Nhãn'}
            </span>
          )}
          {totalFlaggedCount > 0 && colorFilter === 'ALL' && (
            <span className="tv-wl-select-count">{totalFlaggedCount}</span>
          )}
          <ChevronDown size={11} className={`tv-wl-select-caret ${showFlagMenu ? 'open' : ''}`} />
        </button>

        <div className="tv-wl-toolbar-spacer" />

        {/* Reset Filters Button (only when filtered) */}
        {hasAnyFilter && (
          <button
            type="button"
            className="tv-wl-tool-icon-btn clear-btn"
            onClick={() => {
              setMarketFilter('ALL')
              setColorFilter('ALL')
            }}
            title="Xóa bộ lọc (Hiện tất cả mã)"
          >
            <X size={12} />
          </button>
        )}

        {/* Group by Market Sections Toggle */}
        <button
          type="button"
          className={`tv-wl-tool-icon-btn ${groupByMarket ? 'active' : ''}`}
          onClick={() => {
            setGroupByMarket((prev) => !prev)
            if (marketFilter !== 'ALL') setMarketFilter('ALL')
          }}
          title={groupByMarket ? 'Đang gom nhóm theo thị trường (Bấm để xem dạng phẳng)' : 'Gom nhóm danh sách theo từng thị trường (VN, Mỹ, Forex, Crypto...)'}
        >
          <Layers size={13} />
        </button>
      </div>

      {/* 3. Inline Add Symbol Form with Autocomplete Suggestions */}
      {showAddInput && (
        <div className="tv-watchlist-add-container">
          <form onSubmit={handleAdd} className="tv-watchlist-add-form">
            <input
              ref={addInputRef}
              type="text"
              placeholder="Thêm mã (VD: VHM, HPG, SSI, FPT)..."
              value={newTicker}
              onChange={handleTickerInputChange}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  handleCloseAddBar()
                }
              }}
              className="tv-watchlist-input"
            />
            <button type="submit" className="tv-btn-add-ticker" title="Thêm mã vào danh sách [Enter]">
              <Plus size={14} />
            </button>
            <button
              type="button"
              className="tv-btn-close-add"
              onClick={handleCloseAddBar}
              title="Đóng thanh thêm mã (Esc)"
            >
              <X size={14} />
            </button>
          </form>

          {/* Error Message if invalid symbol */}
          {addError && (
            <div className="tv-wl-add-error">
              <AlertCircle size={12} />
              <span>{addError}</span>
            </div>
          )}

          {/* Autocomplete Suggestions Popover */}
          {showSuggestions && suggestions.length > 0 && (
            <div className="tv-wl-suggestions-popover" ref={suggestionsRef}>
              <div className="tv-wl-sug-header">Gợi ý mã cổ phiếu ({suggestions.length})</div>
              {suggestions.map((item) => {
                const itemTicker = (item.ticker || item.symbol || '').toUpperCase()
                const isAlreadyInWatchlist = symbols.includes(itemTicker)
                return (
                  <div
                    key={itemTicker}
                    className={`tv-wl-sug-item ${isAlreadyInWatchlist ? 'is-in-list' : ''}`}
                    onClick={() => {
                      if (isAlreadyInWatchlist) {
                        handleViewStock(itemTicker)
                      } else {
                        handleSelectSuggestion(itemTicker)
                      }
                    }}
                  >
                    <div className="tv-wl-sug-left">
                      <StockLogo symbol={itemTicker} size="mini" />
                      <span className="tv-wl-sug-ticker" title={itemTicker}>
                        {formatDisplaySymbol(itemTicker)}
                      </span>
                      <span className="tv-wl-sug-name">{item.name}</span>
                    </div>

                    <div className="tv-wl-sug-right">
                      <span className="tv-wl-sug-exchange">{item.exchange || 'HOSE'}</span>
                      {isAlreadyInWatchlist ? (
                        <div className="tv-wl-sug-actions">
                          <span className="tv-wl-sug-badge in-list" title="Mã này đã có trong danh sách theo dõi">
                            Đã có
                          </span>
                          <button
                            type="button"
                            className="tv-wl-sug-btn-view"
                            title={`Xem ngay biểu đồ ${itemTicker}`}
                            onClick={(e) => {
                              e.stopPropagation()
                              handleViewStock(itemTicker)
                            }}
                          >
                            <Eye size={12} />
                            <span>Xem</span>
                          </button>
                        </div>
                      ) : (
                        <div className="tv-wl-sug-actions">
                          <button
                            type="button"
                            className="tv-wl-sug-btn-add"
                            title={`Thêm ${itemTicker} vào danh sách`}
                            onClick={(e) => {
                              e.stopPropagation()
                              handleSelectSuggestion(itemTicker)
                            }}
                          >
                            <Plus size={12} />
                            <span>Thêm</span>
                          </button>
                          <button
                            type="button"
                            className="tv-wl-sug-btn-view"
                            title={`Xem ngay biểu đồ ${itemTicker}`}
                            onClick={(e) => {
                              e.stopPropagation()
                              handleViewStock(itemTicker)
                            }}
                          >
                            <Eye size={12} />
                            <span>Xem</span>
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </div>
      )}

      {/* 4. Table Column Headers Row (TradingView Style) */}
      <div className="tv-wl-table-header">
        {/* Symbol Column Header */}
        <div
          className="tv-wl-th tv-wl-th-symbol"
          onClick={() => toggleSort('symbol')}
          title="Sắp xếp theo mã giao dịch"
        >
          {visibleColumns.flags && <Bookmark size={11} className="tv-wl-th-ribbon-icon" />}
          <span>Mã giao dịch</span>
          {sortConfig.column === 'symbol' && (
            sortConfig.direction === 'asc' ? <ArrowUp size={11} /> : <ArrowDown size={11} />
          )}
        </div>

        {/* Last Price Column Header */}
        {showLastPriceCol && (
          <div
            className="tv-wl-th tv-wl-th-last"
            onClick={() => toggleSort('lastPrice')}
            title="Sắp xếp theo giá Lần cuối"
          >
            <span>Lần cuối</span>
            {sortConfig.column === 'lastPrice' && (
              sortConfig.direction === 'asc' ? <ArrowUp size={11} /> : <ArrowDown size={11} />
            )}
          </div>
        )}

        {/* Net Change Column Header */}
        {showChangeCol && (
          <div
            className="tv-wl-th tv-wl-th-change"
            onClick={() => toggleSort('change')}
            title="Sắp xếp theo mức Thay đổi tuyệt đối"
          >
            <span>Th.đổi</span>
            {sortConfig.column === 'change' && (
              sortConfig.direction === 'asc' ? <ArrowUp size={11} /> : <ArrowDown size={11} />
            )}
          </div>
        )}

        {/* % Change Column Header */}
        {showPctCol && (
          <div
            className="tv-wl-th tv-wl-th-pct"
            onClick={() => toggleSort('pctChange')}
            title="Sắp xếp theo % Thay đổi"
          >
            <span>%ThĐổi</span>
            {sortConfig.column === 'pctChange' && (
              sortConfig.direction === 'asc' ? <ArrowUp size={11} /> : <ArrowDown size={11} />
            )}
          </div>
        )}

        {/* Volume Column Header (Optional) */}
        {showVolCol && (
          <div
            className="tv-wl-th tv-wl-th-vol"
            onClick={() => toggleSort('volume')}
            title="Sắp xếp theo Khối lượng giao dịch"
          >
            <span>K.Lượng</span>
            {sortConfig.column === 'volume' && (
              sortConfig.direction === 'asc' ? <ArrowUp size={11} /> : <ArrowDown size={11} />
            )}
          </div>
        )}
      </div>

      {/* 5. Symbol Rows Table */}
      <div
        className="tv-watchlist-list"
        onScroll={() => {
          if (activeColorPickerSym) setActiveColorPickerSym(null)
        }}
      >
        {sortedSymbols.length === 0 ? (
          <div className="tv-wl-empty">
            <span>Không có mã nào khớp bộ lọc.</span>
            {hasAnyFilter && (
              <button
                type="button"
                className="tv-wl-empty-reset"
                onClick={() => {
                  setMarketFilter('ALL')
                  setColorFilter('ALL')
                }}
              >
                Hiện tất cả ({symbols.length})
              </button>
            )}
          </div>
        ) : shouldGroupByMarket ? (
          groupedSections.map((sec) => {
            const isCollapsed = Boolean(collapsedGroups[sec.id])
            return (
              <div key={sec.id} className="tv-wl-group-block">
                <button
                  type="button"
                  className={`tv-wl-group-header ${isCollapsed ? 'collapsed' : ''}`}
                  onClick={() => toggleGroupCollapse(sec.id)}
                >
                  {isCollapsed ? <ChevronRight size={12} /> : <ChevronDown size={12} />}
                  <span className={`tv-wl-origin-badge origin-${(sec.badge || 'vn').toLowerCase()}`}>
                    {sec.badge}
                  </span>
                  <span className="tv-wl-group-title">{sec.label}</span>
                  <span className="tv-wl-group-count">{sec.symbols.length}</span>
                </button>
                {!isCollapsed &&
                  sec.symbols.map((sym, idx) => renderSymbolRow(sym, idx, false))}
              </div>
            )
          })
        ) : (
          sortedSymbols.map((sym, idx) => renderSymbolRow(sym, idx, true))
        )}
      </div>

      {/* 6. Selected Stock Detail Card at Bottom */}
      {isMatchingLatestBar && latestBar && Number.isFinite(Number(latestBar.close)) && (
        <div className="tv-watchlist-detail-card">
          <div className="tv-detail-title-row">
            <div className="tv-detail-ticker-group">
              <StockLogo symbol={activeSymbol} size="card" />
              <div className="tv-detail-ticker-sub">
                <span className="tv-detail-ticker" title={activeSymbol}>
                  {formatDisplaySymbol(activeSymbol)}
                </span>
                <span className="tv-detail-tf">{activePeriod?.text || '1D'} · {getSymbolMeta(activeSymbol).exchange}</span>
              </div>
            </div>
            <span className={`tv-detail-change ${isActiveUp ? 'up' : 'down'}`}>
              {isActiveUp ? <TrendingUp size={14} /> : <TrendingDown size={14} />}
              {Number.isFinite(activePriceChange)
                ? `${isActiveUp ? '+' : ''}${activePriceChange.toFixed(2)}%`
                : '--'}
            </span>
          </div>

          <div className="tv-detail-grid">
            <div className="tv-detail-item">
              <span className="tv-detail-lbl">Giá đóng cửa</span>
              <span className="tv-detail-val">{formatPrice(latestBar.close, activeSymbol)}</span>
            </div>
            <div className="tv-detail-item">
              <span className="tv-detail-lbl">Giá mở cửa</span>
              <span className="tv-detail-val">{formatPrice(latestBar.open, activeSymbol)}</span>
            </div>
            <div className="tv-detail-item">
              <span className="tv-detail-lbl">Cao nhất (High)</span>
              <span className="tv-detail-val up">{formatPrice(latestBar.high, activeSymbol)}</span>
            </div>
            <div className="tv-detail-item">
              <span className="tv-detail-lbl">Thấp nhất (Low)</span>
              <span className="tv-detail-val down">{formatPrice(latestBar.low, activeSymbol)}</span>
            </div>
            <div className="tv-detail-item" style={{ gridColumn: 'span 2' }}>
              <span className="tv-detail-lbl">Khối lượng (Volume)</span>
              <span className="tv-detail-val">
                {Number.isFinite(Number(latestBar.volume))
                  ? isGlobalSymbol(activeSymbol)
                    ? formatVol(latestBar.volume)
                    : `${formatVol(latestBar.volume)} CP`
                  : '--'}
              </span>
            </div>
          </div>

          {/* Per-Symbol Analysis Note (auto-saved to localStorage) */}
          <div className="tv-wl-note-wrap">
            <button
              type="button"
              className={`tv-wl-note-toggle ${symbolNotes[activeSymbol] ? 'has-note' : ''}`}
              onClick={() => setShowNoteEditor((v) => !v)}
            >
              <StickyNote size={12} />
              <span>
                {symbolNotes[activeSymbol]
                  ? `Ghi chú ${activeSymbol} (đã lưu)`
                  : `Thêm ghi chú phân tích ${activeSymbol}...`}
              </span>
              <ChevronDown size={11} className={showNoteEditor ? 'rot' : ''} />
            </button>
            {showNoteEditor && (
              <textarea
                className="tv-wl-note-textarea"
                rows={3}
                placeholder={`Ghi chú vùng mua, cắt lỗ, mục tiêu cho ${activeSymbol}...`}
                value={symbolNotes[activeSymbol] || ''}
                onChange={(e) => {
                  const val = e.target.value
                  setSymbolNotes((prev) => {
                    const next = { ...prev }
                    if (val.trim()) next[activeSymbol] = val
                    else delete next[activeSymbol]
                    return next
                  })
                }}
              />
            )}
          </div>
        </div>
      )}

      {/* Portal-mounted Color Flag Picker Popover (never clipped by row or scroll overflow) */}
      {activeColorPickerSym &&
        createPortal(
          <div
            ref={colorPickerRef}
            className="tv-wl-color-popover"
            style={{ top: colorPickerPos.top, left: colorPickerPos.left }}
            onMouseDown={(e) => e.stopPropagation()}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="tv-popover-header">Gắn nhãn chú ý ({activeColorPickerSym})</div>
            <div className="tv-popover-palette">
              {FLAG_COLORS.map((c) => {
                const isSelected = symbolFlags[activeColorPickerSym] === c.id
                return (
                  <button
                    key={c.id}
                    type="button"
                    className={`tv-popover-color-dot ${isSelected ? 'active' : ''}`}
                    style={{ backgroundColor: c.hex }}
                    onClick={() => handleSetFlag(activeColorPickerSym, c.id)}
                    title={c.name}
                  >
                    {isSelected && <Check size={11} color="#ffffff" />}
                  </button>
                )
              })}
            </div>
            {symbolFlags[activeColorPickerSym] && (
              <button
                type="button"
                className="tv-popover-clear-btn"
                onClick={() => handleSetFlag(activeColorPickerSym, null)}
              >
                Xóa nhãn
              </button>
            )}
          </div>,
          document.body
        )}

      {/* Portal-mounted Market Filter Dropdown Menu (never clipped at any sidebar width) */}
      {showMarketMenu &&
        createPortal(
          <div
            ref={marketMenuRef}
            className="tv-wl-menu-portal"
            style={{ top: marketMenuPos.top, left: marketMenuPos.left, width: 236 }}
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="tv-wl-menu-head">Lọc theo thị trường</div>
            {WATCHLIST_MARKET_FILTERS.map((mf) => {
              const cnt = marketCounts[mf.id] || 0
              const isSelected = marketFilter === mf.id
              const isEmpty = mf.id !== 'ALL' && cnt === 0
              return (
                <button
                  key={mf.id}
                  type="button"
                  className={`tv-wl-menu-row ${isSelected ? 'active' : ''} ${isEmpty ? 'empty' : ''}`}
                  onClick={() => {
                    setMarketFilter(mf.id)
                    setShowMarketMenu(false)
                  }}
                >
                  <span className="tv-wl-menu-row-left">
                    {mf.id === 'ALL' ? (
                      <span className="tv-wl-menu-all-icon">
                        <Globe size={12} />
                      </span>
                    ) : (
                      <span className={`tv-wl-origin-badge origin-${(mf.badge || 'vn').toLowerCase()}`}>
                        {mf.badge}
                      </span>
                    )}
                    <span className="tv-wl-menu-row-label">{mf.fullLabel || mf.label}</span>
                  </span>
                  <span className="tv-wl-menu-row-right">
                    <span className="tv-wl-menu-cnt">{cnt}</span>
                    {isSelected && <Check size={13} className="tv-wl-menu-check" />}
                  </span>
                </button>
              )
            })}
          </div>,
          document.body
        )}

      {/* Portal-mounted Color Flag Filter Dropdown Menu */}
      {showFlagMenu &&
        createPortal(
          <div
            ref={flagMenuRef}
            className="tv-wl-menu-portal"
            style={{ top: flagMenuPos.top, left: flagMenuPos.left, width: 224 }}
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="tv-wl-menu-head">Lọc theo nhãn màu</div>
            <button
              type="button"
              className={`tv-wl-menu-row ${colorFilter === 'ALL' ? 'active' : ''}`}
              onClick={() => {
                setColorFilter('ALL')
                setShowFlagMenu(false)
              }}
            >
              <span className="tv-wl-menu-row-left">
                <span className="tv-wl-menu-all-icon">
                  <Bookmark size={12} />
                </span>
                <span className="tv-wl-menu-row-label">Tất cả nhãn</span>
              </span>
              <span className="tv-wl-menu-row-right">
                <span className="tv-wl-menu-cnt">{symbols.length}</span>
                {colorFilter === 'ALL' && <Check size={13} className="tv-wl-menu-check" />}
              </span>
            </button>
            <div className="tv-wl-menu-sep" />
            {FLAG_COLORS.map((c) => {
              const cnt = symbols.filter((s) => symbolFlags[s] === c.id).length
              const isSelected = colorFilter === c.id
              return (
                <button
                  key={c.id}
                  type="button"
                  className={`tv-wl-menu-row ${isSelected ? 'active' : ''} ${cnt === 0 ? 'empty' : ''}`}
                  onClick={() => {
                    setColorFilter(isSelected ? 'ALL' : c.id)
                    setShowFlagMenu(false)
                  }}
                >
                  <span className="tv-wl-menu-row-left">
                    <span className="tv-wl-color-dot lg" style={{ backgroundColor: c.hex }} />
                    <span className="tv-wl-menu-row-label">{c.name}</span>
                  </span>
                  <span className="tv-wl-menu-row-right">
                    <span className="tv-wl-menu-cnt">{cnt}</span>
                    {isSelected && <Check size={13} className="tv-wl-menu-check" />}
                  </span>
                </button>
              )
            })}
          </div>,
          document.body
        )}
    </aside>
  )
}
