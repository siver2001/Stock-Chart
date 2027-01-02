import React, { useEffect, useRef, useState, useCallback, useMemo, lazy, Suspense } from 'react'
import { init, dispose } from 'klinecharts'
import { registerAllCustomIndicators } from './indicators'
import { VNStockDatafeed } from './datafeed/vnDatafeed'
import { getBucketTimestamp } from './api/stockApi'
import { getPricePrecision, formatMarketPrice, isGlobalSymbol, isCryptoSymbol } from './utils/marketMeta'
import {
  loadAlerts,
  saveAlerts,
  playAlertChime,
  sendDesktopNotification,
  evaluateAlertsAgainstQuotes,
} from './utils/alertsEngine'

import TradingViewHeader from './components/TradingViewHeader'
import DrawingToolbar, { ALL_DRAWING_TOOLS_MAP } from './components/DrawingToolbar'
import FloatingFavoriteToolbar from './components/FloatingFavoriteToolbar'
import TradingViewWatchlist from './components/TradingViewWatchlist'
import ActiveIndicatorsBar from './components/ActiveIndicatorsBar'
import SelectedOverlayToolbar from './components/SelectedOverlayToolbar'
import RealtimeMarketBar from './components/RealtimeMarketBar'
import MobileBottomNav from './components/MobileBottomNav'
import { MobileChartTopBar, MobileChartActionStrip } from './components/MobileChartBar'
import MobileDrawingSheet from './components/MobileDrawingSheet'
import MobileMoreTab from './components/MobileMoreTab'
import AppUpdateBanner from './components/AppUpdateBanner'
import { useMobileViewport } from './hooks/useMobileViewport'
import { useAppUpdater } from './hooks/useAppUpdater'
import { volumeOverlayConfig } from './indicators/volumeOverlay'
import { AVAILABLE_INDICATORS } from './data/indicatorsCatalog'

// Lazy-loaded heavy modals, docks & multi-chart panes for fast initial load
const SymbolSearchModal = lazy(() => import('./components/SymbolSearchModal'))
const IndicatorsModal = lazy(() => import('./components/IndicatorsModal'))
const BottomBacktestDock = lazy(() => import('./components/BottomBacktestDock'))
const IndicatorSettingsModal = lazy(() => import('./components/IndicatorSettingsModal'))
const CloudSyncModal = lazy(() => import('./components/CloudSyncModal'))
const ScreenerModal = lazy(() => import('./components/ScreenerModal'))
const AlertsModal = lazy(() => import('./components/AlertsModal'))
const BarReplayToolbar = lazy(() => import('./components/BarReplayToolbar'))
const SecondaryChartPane = lazy(() => import('./components/SecondaryChartPane'))
const BotWorkspace = lazy(() => import('./components/BotWorkspace'))

import {
  syncDrawingsCloud,
  fetchDrawingsCloud,
  deleteDrawingsCloud,
  syncChartSettingsCloud,
  fetchChartSettingsCloud,
  syncWatchlistCloud,
  subscribeRealtimeSync,
  reconnectRealtimeSync,
  broadcastDrawingSync,
  broadcastWatchlistSync,
  broadcastSettingsSync,
} from './services/cloudStorage'
import { isCloudEnabled } from './lib/supabase'

export const STORAGE_KEYS = {
  THEME: 'vn_theme',
  LAST_SYMBOL: 'vn_last_symbol',
  LAST_PERIOD: 'vn_last_period',
  CHART_TYPE: 'vn_chart_type',
  SHOW_WATCHLIST: 'vn_show_watchlist',
  ACTIVE_INDICATORS: 'vn_active_indicators',
  HIDDEN_INDICATORS: 'vn_hidden_indicators',
  INDICATOR_PARAMS: 'vn_indicator_calc_params',
}

/**
 * Tự động căn chỉnh thang đo (Auto-Scale / Auto-Fit) chuẩn 100% TradingView
 * - Reset cờ autoCalcTickFlag cho toàn bộ panes (Candle pane & Indicator sub-panes)
 * - Tự động tính toán lại min/max giá chính xác theo mã cổ phiếu mới
 * - Giữ zoom chuẩn 9px và lề phải 60px
 */
export const resetChartScale = (chart, resetHorizontal = true) => {
  if (!chart) return
  try {
    const panes = typeof chart.getAllDrawPanes === 'function' ? chart.getAllDrawPanes() : (chart._drawPanes || [])
    panes.forEach((pane) => {
      try {
        const axis = pane?.getAxisComponent?.()
        if (axis && typeof axis.setAutoCalcTickFlag === 'function') {
          axis.setAutoCalcTickFlag(true)
        }
      } catch {}
    })

    if (typeof chart.adjustPaneViewport === 'function') {
      chart.adjustPaneViewport(true, true, true, true, true)
    }

    if (resetHorizontal) {
      chart.setBarSpace?.(9)
      chart.setOffsetRightDistance?.(60)
      chart.scrollToRealTime?.()
    }
  } catch (err) {
    console.warn('resetChartScale error:', err)
  }
}

/**
 * Cập nhật cây nến live vào KlineCharts an toàn:
 * - Mã VN: căn nến theo 09:00 GMT+7 và chặn nến cuối tuần.
 * - Mã Quốc tế / Crypto: giữ nguyên timestamp UTC từ sàn (không làm lệch nến 4h/1h),
 *   và Crypto cho phép tạo nến mới bình thường vào Thứ 7 / Chủ Nhật (24/7).
 */
const applyLiveBarToChart = (chart, bar, period, symbol = '') => {
  if (!chart || !bar || !bar.timestamp) return
  try {
    const dataList = chart._chartStore?.getDataList?.() || []
    const lastBar = dataList[dataList.length - 1]
    if (!lastBar) {
      chart.updateData(bar)
      return
    }

    const timespan = period?.timespan || 'day'
    const multiplier = Math.max(1, Number(period?.multiplier) || 1)
    const unitMap = { minute: 'm', hour: 'h', day: 'D', week: 'W', month: 'M' }
    const bucketUnit = unitMap[timespan] || 'D'
    const ts = Number(bar.timestamp)
    const lastTs = Number(lastBar.timestamp)
    const isGlobal = isGlobalSymbol(symbol)
    const isCrypto = isCryptoSymbol(symbol)

    let bucketTs = ts
    if (!isGlobal) {
      bucketTs = getBucketTimestamp(ts, bucketUnit, multiplier)
    } else if (timespan === 'day') {
      const d = new Date(ts)
      bucketTs = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate())
    }

    let nextBar = { ...bar, timestamp: bucketTs }

    if (timespan === 'day' || timespan === 'week' || timespan === 'month') {
      let isClosedWeekend = false
      if (!isCrypto) {
        const refDate = isGlobal ? new Date(ts) : new Date(ts + 7 * 3600 * 1000)
        isClosedWeekend = refDate.getUTCDay() === 0 || refDate.getUTCDay() === 6
      }
      if (bucketTs <= lastTs || isClosedWeekend) {
        const isMultiDayAgg = timespan === 'week' || timespan === 'month'
        nextBar = {
          ...bar,
          timestamp: lastBar.timestamp,
          open: lastBar.open ?? bar.open,
          high: Math.max(Number(lastBar.high || bar.close), Number(bar.high || bar.close)),
          low: Math.min(Number(lastBar.low || bar.close), Number(bar.low || bar.close)),
          ...(isMultiDayAgg ? { volume: Math.max(Number(lastBar.volume || 0), Number(bar.volume || 0)) } : {}),
        }
      }
    } else if (bucketTs <= lastTs) {
      nextBar = {
        ...bar,
        timestamp: lastBar.timestamp,
        open: lastBar.open ?? bar.open,
        high: Math.max(Number(lastBar.high || bar.close), Number(bar.high || bar.close)),
        low: Math.min(Number(lastBar.low || bar.close), Number(bar.low || bar.close)),
      }
    }

    chart.updateData(nextBar)
  } catch {
    chart.updateData(bar)
  }
}

const getThemeStyles = (theme, chartType = 'candle_solid') => {
  const isDark = theme === 'dark'
  return {
    grid: {
      horizontal: { color: isDark ? '#1f2937' : '#f0f3f6', style: 'dash' },
      vertical: { color: isDark ? '#1f2937' : '#f0f3f6', style: 'dash' },
    },
    separator: {
      size: 2,
      color: isDark ? '#2a2e39' : '#e0e3eb',
      fill: true,
      activeBackgroundColor: isDark ? 'rgba(41, 98, 255, 0.45)' : 'rgba(37, 99, 235, 0.35)',
    },
    candle: {
      type: chartType,
      bar: {
        upColor: chartType === 'candle_stroke' ? 'transparent' : '#089981',
        downColor: '#f23645',
        noChangeColor: '#888888',
        upBorderColor: '#089981',
        downBorderColor: '#f23645',
        noChangeBorderColor: '#888888',
        upWickColor: '#089981',
        downWickColor: '#f23645',
        noChangeWickColor: '#888888',
      },
      area: {
        lineSize: 2,
        lineColor: '#2962ff',
        value: 'close',
        smooth: true,
        backgroundColor: [
          { offset: 0, color: isDark ? 'rgba(41, 98, 255, 0.4)' : 'rgba(41, 98, 255, 0.25)' },
          { offset: 1, color: isDark ? 'rgba(41, 98, 255, 0.02)' : 'rgba(41, 98, 255, 0.01)' },
        ],
        point: {
          show: true,
          color: '#2962ff',
          radius: 3,
          rippleColor: 'rgba(41, 98, 255, 0.3)',
          rippleRadius: 6,
          animation: true,
          animationDuration: 1000,
        },
      },
      priceMark: {
        show: true,
        high: {
          show: true,
          color: '#089981',
          textOffset: 5,
          textSize: 10,
        },
        low: {
          show: true,
          color: '#f23645',
          textOffset: 5,
          textSize: 10,
        },
        last: {
          show: true,
          upColor: '#089981',
          downColor: '#f23645',
          noChangeColor: '#888888',
          line: {
            show: true,
            style: 'dash',
            dashedValue: [4, 4],
            size: 1,
          },
          text: {
            show: true,
            style: 'fill',
            color: '#ffffff',
            size: 11,
            paddingLeft: 4,
            paddingTop: 3,
            paddingRight: 4,
            paddingBottom: 3,
            borderRadius: 2,
          },
        },
      },
    },
    xAxis: {
      show: true,
      size: 'auto',
      axisLine: { show: true, color: isDark ? '#374151' : '#d1d5db', size: 1 },
      tickLine: { show: true, size: 1, length: 3, color: isDark ? '#374151' : '#d1d5db' },
      tickText: { show: true, color: isDark ? '#9ca3af' : '#6b7280', size: 11, family: 'Inter, sans-serif' },
    },
    yAxis: {
      show: true,
      size: 'auto',
      position: 'right',
      inside: false,
      axisLine: { show: true, color: isDark ? '#374151' : '#d1d5db', size: 1 },
      tickLine: { show: true, size: 1, length: 3, color: isDark ? '#374151' : '#d1d5db' },
      tickText: { show: true, color: isDark ? '#9ca3af' : '#6b7280', size: 11, family: 'Inter, sans-serif' },
    },
    crosshair: {
      horizontal: {
        line: { color: isDark ? '#6b7280' : '#9ca3af', style: 'dash' },
        text: { backgroundColor: isDark ? '#374151' : '#4b5563', color: '#ffffff' },
      },
      vertical: {
        line: { color: isDark ? '#6b7280' : '#9ca3af', style: 'dash' },
        text: { backgroundColor: isDark ? '#374151' : '#4b5563', color: '#ffffff' },
      },
    },
    indicator: {
      tooltip: {
        showRule: 'none', // HTML ActiveIndicatorsBar renders cleanly without canvas duplicate overlap
      },
      ohlc: {
        upColor: '#089981',
        downColor: '#f23645',
        noChangeColor: '#888888',
      },
      lastValueMark: {
        show: true,
        text: {
          show: true,
          style: 'fill',
          color: '#ffffff',
          size: 11,
          paddingLeft: 4,
          paddingTop: 3,
          paddingRight: 4,
          paddingBottom: 3,
          borderRadius: 2,
        },
      },
      bars: [
        {
          style: 'fill',
          borderStyle: 'solid',
          borderSize: 1,
          borderDashedValue: [2, 2],
          upColor: 'rgba(8, 153, 129, 0.75)',
          downColor: 'rgba(242, 54, 69, 0.75)',
          noChangeColor: 'rgba(136, 136, 136, 0.75)',
          upBorderColor: '#089981',
          downBorderColor: '#f23645',
          noChangeBorderColor: '#888888',
        },
      ],
      lines: [
        { color: '#f59e0b', size: 1.5 },
        { color: '#3b82f6', size: 1.5 },
        { color: '#ec4899', size: 1.5 },
        { color: '#8b5cf6', size: 1.5 },
        { color: '#10b981', size: 1.5 },
        { color: '#06b6d4', size: 1.5 },
      ],
    },
  }
}

export default function App() {
  const chartElRef = useRef(null)
  const chartInstanceRef = useRef(null)
  const datafeedRef = useRef(null)

  const [theme, setTheme] = useState(() => localStorage.getItem(STORAGE_KEYS.THEME) || 'dark')
  const [activeSymbol, setActiveSymbol] = useState(() => localStorage.getItem(STORAGE_KEYS.LAST_SYMBOL) || 'VNINDEX')
  const [activePeriod, setActivePeriod] = useState(() => {
    try {
      const saved = localStorage.getItem(STORAGE_KEYS.LAST_PERIOD)
      if (saved) return JSON.parse(saved)
    } catch {}
    return { multiplier: 1, timespan: 'day', text: '1D' }
  })
  const activePeriodRef = useRef(activePeriod)
  activePeriodRef.current = activePeriod
  const [chartType, setChartType] = useState(() => localStorage.getItem(STORAGE_KEYS.CHART_TYPE) || 'candle_solid')

  // Modals & Drawers state
  const [isSymbolModalOpen, setIsSymbolModalOpen] = useState(false)
  const [symbolModalMode, setSymbolModalMode] = useState('chart')
  const [symbolSearchInitialQuery, setSymbolSearchInitialQuery] = useState('')
  const [watchlistSymbols, setWatchlistSymbols] = useState(() => {
    try {
      const raw = localStorage.getItem('vn_stock_watchlist')
      const parsed = raw ? JSON.parse(raw) : []
      return Array.isArray(parsed) ? parsed : []
    } catch {
      return []
    }
  })
  const watchlistToggleRef = useRef(null)
  const [isIndicatorsModalOpen, setIsIndicatorsModalOpen] = useState(false)
  const [isCloudSyncModalOpen, setIsCloudSyncModalOpen] = useState(false)
  const [isScreenerOpen, setIsScreenerOpen] = useState(false)
  const [isAlertsOpen, setIsAlertsOpen] = useState(false)
  const [alerts, setAlerts] = useState(() => loadAlerts())
  const alertsRef = useRef(alerts)
  alertsRef.current = alerts
  const [alertToasts, setAlertToasts] = useState([])
  const [showBacktestMarkers, setShowBacktestMarkers] = useState(false)
  const [activeScreenerSetup, setActiveScreenerSetup] = useState(null)
  const [chartLayout, setChartLayout] = useState('1') // '1', '2v', '2h', '4'

  // Bar Replay & Paper Trading state
  const [replayActive, setReplayActive] = useState(false)
  const [replayFullBars, setReplayFullBars] = useState([])
  const [replayIdx, setReplayIdx] = useState(0)
  const replayIdxRef = useRef(0)
  replayIdxRef.current = replayIdx
  const [replayPlaying, setReplayPlaying] = useState(false)
  const [replaySpeedMs, setReplaySpeedMs] = useState(650)
  const [paperPos, setPaperPos] = useState(null)
  const [paperRealizedPct, setPaperRealizedPct] = useState(0)
  const replayActiveRef = useRef(false)
  replayActiveRef.current = replayActive
  const [showWatchlist, setShowWatchlist] = useState(() => {
    const saved = localStorage.getItem(STORAGE_KEYS.SHOW_WATCHLIST)
    return saved !== null ? saved === 'true' : true
  })
  const [showBacktest, setShowBacktest] = useState(false)
  const [showBotWorkspace, setShowBotWorkspace] = useState(false)
  const [settingsIndicator, setSettingsIndicator] = useState(null)
  const [settingsUpdateTick, setSettingsUpdateTick] = useState(0)

  // Mobile App Shell state (TradingView Mobile 5-tab + Landscape Pro + Focus Mode + PWA Install)
  const { isMobile, isLandscapePhone, isStandalone, isIOS } = useMobileViewport()
  const appUpdater = useAppUpdater()
  const [mobileTab, setMobileTab] = useState('chart') // 'watchlist' | 'chart' | 'screener' | 'backtest' | 'more'
  const [isMobileDrawingOpen, setIsMobileDrawingOpen] = useState(false)
  const [mobileFocusMode, setMobileFocusMode] = useState(false)
  const [cssLandscape, setCssLandscape] = useState(false)
  const nativeLandscapeLockedRef = useRef(false)
  const [deferredInstallPrompt, setDeferredInstallPrompt] = useState(null)
  const effectiveLandscape = isLandscapePhone || cssLandscape

  useEffect(() => {
    document.body.classList.toggle('is-css-landscape', cssLandscape)
    document.body.classList.toggle('is-mobile-landscape', effectiveLandscape)
    return () => {
      document.body.classList.remove('is-css-landscape')
      document.body.classList.remove('is-mobile-landscape')
    }
  }, [cssLandscape, effectiveLandscape])

  // Sync nativeLandscapeLockedRef when user exits fullscreen via OS Back gesture / Escape
  useEffect(() => {
    const onFsChange = () => {
      if (!document.fullscreenElement && nativeLandscapeLockedRef.current) {
        nativeLandscapeLockedRef.current = false
        try {
          window.screen?.orientation?.unlock?.()
        } catch {}
      }
    }
    document.addEventListener('fullscreenchange', onFsChange)
    return () => document.removeEventListener('fullscreenchange', onFsChange)
  }, [])

  // Exit CSS landscape automatically if user physically rotates phone, leaves mobile breakpoint, or leaves Chart tab
  useEffect(() => {
    if (!isMobile && cssLandscape) setCssLandscape(false)
    if (isLandscapePhone && cssLandscape) setCssLandscape(false)
    if (mobileTab !== 'chart' && cssLandscape) setCssLandscape(false)
  }, [isMobile, isLandscapePhone, cssLandscape, mobileTab])

  const handleToggleLandscape = useCallback(async () => {
    // Turn OFF landscape if currently forced (either CSS 90° or native orientation lock)
    if (cssLandscape || nativeLandscapeLockedRef.current) {
      setCssLandscape(false)
      nativeLandscapeLockedRef.current = false
      try {
        window.screen?.orientation?.unlock?.()
      } catch {}
      try {
        if (document.fullscreenElement) await document.exitFullscreen()
      } catch {}
      return
    }

    // Turn ON landscape -> always switch to Chart view first
    setMobileTab('chart')

    // 1. Try native hardware fullscreen + orientation lock (works natively on unlocked Android Chrome/PWA)
    let lockedNative = false
    try {
      const rootEl = document.documentElement
      if (!document.fullscreenElement && rootEl?.requestFullscreen) {
        await rootEl.requestFullscreen()
      }
      if (window.screen?.orientation?.lock) {
        await window.screen.orientation.lock('landscape')
        await new Promise((r) => setTimeout(r, 120))
        if (window.innerWidth > window.innerHeight) {
          nativeLandscapeLockedRef.current = true
          lockedNative = true
        }
      }
    } catch {
      lockedNative = false
    }

    // 2. Fallback for iPhone Safari / iOS PWA / Portrait-Locked phones: smooth CSS 90° Landscape!
    if (!lockedNative) {
      setCssLandscape(true)
    }
  }, [cssLandscape])

  useEffect(() => {
    const onBeforeInstall = (e) => {
      e.preventDefault()
      setDeferredInstallPrompt(e)
    }
    window.addEventListener('beforeinstallprompt', onBeforeInstall)
    return () => window.removeEventListener('beforeinstallprompt', onBeforeInstall)
  }, [])

  const handleInstallPwa = useCallback(async () => {
    if (!deferredInstallPrompt) return
    try {
      deferredInstallPrompt.prompt()
      await deferredInstallPrompt.userChoice
    } catch {}
    setDeferredInstallPrompt(null)
  }, [deferredInstallPrompt])

  // Auto-resize KLineCharts whenever returning to mobile chart tab, rotating screen, or toggling Focus mode
  useEffect(() => {
    if (!isMobile || mobileTab === 'chart') {
      const t1 = requestAnimationFrame(() => chartInstanceRef.current?.resize?.())
      const t2 = setTimeout(() => chartInstanceRef.current?.resize?.(), 160)
      const t3 = setTimeout(() => chartInstanceRef.current?.resize?.(), 340)
      return () => {
        cancelAnimationFrame(t1)
        clearTimeout(t2)
        clearTimeout(t3)
      }
    }
  }, [isMobile, effectiveLandscape, mobileFocusMode, mobileTab])

  // Active indicators on chart: array of { name, paneId, isOverlay }
  const [activeIndicators, setActiveIndicators] = useState([])
  const activeIndicatorsRef = useRef(activeIndicators)
  activeIndicatorsRef.current = activeIndicators
  const [hiddenIndicators, setHiddenIndicators] = useState([])
  const [latestBar, setLatestBar] = useState(null)
  const [isChartLoading, setIsChartLoading] = useState(false)
  const switchRequestIdRef = useRef(0)

  // Selected Overlay (Drawing) & Active Drawing Tool
  const [activeDrawingTool, setActiveDrawingTool] = useState('crosshair')
  const [selectedOverlay, setSelectedOverlay] = useState(null)
  const selectedOverlayRef = useRef(null)
  selectedOverlayRef.current = selectedOverlay

  const inProgressOverlayIdRef = useRef(null)

  // Touch coordinate bridge for CSS 90° rotated landscape mode (iOS Safari / Portrait-locked fallback)
  useEffect(() => {
    if (!cssLandscape) return
    const el = chartElRef.current
    if (!el) return

    let lastY = 0
    let lastPinchDist = 0
    let activeTouchCount = 0

    const getDist = (t0, t1) => Math.hypot(t1.clientX - t0.clientX, t1.clientY - t0.clientY)

    const onTouchStart = (e) => {
      activeTouchCount = e.touches.length
      if (activeTouchCount === 1) {
        lastY = e.touches[0].clientY
      } else if (activeTouchCount >= 2) {
        lastPinchDist = getDist(e.touches[0], e.touches[1])
      }
    }

    const onTouchMove = (e) => {
      const chart = chartInstanceRef.current
      if (!chart) return
      // Let active drawing tools or taps pass through cleanly; intercept drag & pinch to remap 90° CW axes
      const overlayStore = chart._chartStore?.getOverlayStore?.()
      const isDrawing =
        Boolean(overlayStore?.getProgressInstanceInfo?.()) ||
        Boolean(inProgressOverlayIdRef.current) ||
        (activeDrawingTool && !['crosshair', 'dot', 'arrowCursor'].includes(activeDrawingTool))
      if (isDrawing) return

      if (e.touches.length === 1 && activeTouchCount === 1) {
        const curY = e.touches[0].clientY
        const dy = curY - lastY
        lastY = curY
        if (Math.abs(dy) > 0.5) {
          e.preventDefault()
          e.stopPropagation()
          try {
            chart.scrollByDistance(dy)
          } catch {}
        }
      } else if (e.touches.length >= 2) {
        const dist = getDist(e.touches[0], e.touches[1])
        if (lastPinchDist > 8 && dist > 8) {
          e.preventDefault()
          e.stopPropagation()
          const scaleDelta = (dist - lastPinchDist) / lastPinchDist
          const rect = el.getBoundingClientRect()
          const midX = (e.touches[0].clientX + e.touches[1].clientX) / 2
          const midY = (e.touches[0].clientY + e.touches[1].clientY) / 2
          // 90° CW rotation maps screen (midX, midY) -> local (midY - rect.top, rect.right - midX)
          const localX = Math.max(0, midY - rect.top)
          const localY = Math.max(0, rect.right - midX)
          try {
            chart.zoomAtCoordinate(scaleDelta * 1.4, { x: localX, y: localY })
          } catch {}
        }
        lastPinchDist = dist
      }
    }

    const onTouchEnd = (e) => {
      activeTouchCount = e.touches.length
      if (activeTouchCount === 1) {
        lastY = e.touches[0].clientY
      }
      if (activeTouchCount < 2) {
        lastPinchDist = 0
      }
    }

    el.addEventListener('touchstart', onTouchStart, { capture: true, passive: true })
    el.addEventListener('touchmove', onTouchMove, { capture: true, passive: false })
    el.addEventListener('touchend', onTouchEnd, { capture: true, passive: true })
    return () => {
      el.removeEventListener('touchstart', onTouchStart, { capture: true })
      el.removeEventListener('touchmove', onTouchMove, { capture: true })
      el.removeEventListener('touchend', onTouchEnd, { capture: true })
    }
  }, [cssLandscape, activeDrawingTool])

  // Starred / Favorite Drawing Tools (Persistent in localStorage)
  const [favorites, setFavorites] = useState(() => {
    try {
      const saved = localStorage.getItem('vn_favorite_drawing_tools')
      if (saved) return JSON.parse(saved)
    } catch {}
    return [
      'segment',
      'fibonacciLine',
      'fibExtension',
      'fibTimeZone',
      'elliottImpulse',
      'longPosition',
      'priceRange',
      'datePriceRange',
      'callout',
    ]
  })

  const [showFavoriteToolbar, setShowFavoriteToolbar] = useState(() => {
    const saved = localStorage.getItem('vn_show_favorite_toolbar')
    return saved !== null ? saved === 'true' : true
  })

  // Refs to keep cloud sync callbacks 100% fresh with zero stale closures
  const themeRef = useRef(theme)
  themeRef.current = theme
  const chartTypeRef = useRef(chartType)
  chartTypeRef.current = chartType
  const hiddenIndicatorsRef = useRef(hiddenIndicators)
  hiddenIndicatorsRef.current = hiddenIndicators
  const favoritesRef = useRef(favorites)
  favoritesRef.current = favorites
  const showFavoriteToolbarRef = useRef(showFavoriteToolbar)
  showFavoriteToolbarRef.current = showFavoriteToolbar
  const chartSettingsTimerRef = useRef(null)

  const readLocalFavUpdatedAt = () => {
    try {
      return Number(localStorage.getItem('vn_favorite_drawing_tools_updated_at') || 0)
    } catch {
      return 0
    }
  }

  const scheduleCloudSettingsSync = useCallback((overrides = {}, immediate = false) => {
    if (!isCloudEnabled()) return
    let pMap = {}
    try {
      const rawP = localStorage.getItem(STORAGE_KEYS.INDICATOR_PARAMS)
      if (rawP) pMap = JSON.parse(rawP) || {}
    } catch {}
    const indsToSave =
      overrides.activeIndicators ||
      (activeIndicatorsRef.current || []).map((i) => ({ name: i.name, isOverlay: i.isOverlay }))
    const hiddenToSave =
      overrides.hiddenIndicators !== undefined ? overrides.hiddenIndicators : hiddenIndicatorsRef.current
    const favToSave =
      Array.isArray(overrides.favoriteDrawingTools) ? overrides.favoriteDrawingTools : favoritesRef.current
    const favTsToSave = Number(overrides.favoriteDrawingToolsUpdatedAt || readLocalFavUpdatedAt() || 0)
    const showFavToSave =
      typeof overrides.showFavoriteToolbar === 'boolean'
        ? overrides.showFavoriteToolbar
        : showFavoriteToolbarRef.current

    const runSync = () => {
      syncChartSettingsCloud({
        theme: themeRef.current,
        chartType: chartTypeRef.current,
        activeIndicators: indsToSave,
        hiddenIndicators: hiddenToSave,
        indicatorParams: pMap,
        favoriteDrawingTools: favToSave,
        favoriteDrawingToolsUpdatedAt: favTsToSave,
        showFavoriteToolbar: showFavToSave,
      })
    }

    if (chartSettingsTimerRef.current) clearTimeout(chartSettingsTimerRef.current)
    if (immediate) {
      runSync()
    } else {
      chartSettingsTimerRef.current = setTimeout(runSync, 600)
    }
  }, [])

  const applyCloudFavoriteDrawingTools = useCallback((cloudSettings, pushIfLocalNewer = false) => {
    if (!cloudSettings) return
    const cloudFav = cloudSettings.favoriteDrawingTools
    const cloudTs = Number(cloudSettings.favoriteDrawingToolsUpdatedAt || 0)
    const localTs = readLocalFavUpdatedAt()

    if (Array.isArray(cloudFav)) {
      const shouldPull = localTs === 0 || cloudTs >= localTs
      if (shouldPull) {
        const nextJson = JSON.stringify(cloudFav)
        const prevJson = JSON.stringify(favoritesRef.current || [])
        if (prevJson !== nextJson) {
          setFavorites(cloudFav)
          favoritesRef.current = cloudFav
          try {
            localStorage.setItem('vn_favorite_drawing_tools', nextJson)
          } catch {}
        }
        if (cloudTs > 0) {
          try {
            localStorage.setItem('vn_favorite_drawing_tools_updated_at', String(cloudTs))
          } catch {}
        }
      } else if (pushIfLocalNewer) {
        scheduleCloudSettingsSync({
          favoriteDrawingTools: favoritesRef.current,
          favoriteDrawingToolsUpdatedAt: localTs,
          showFavoriteToolbar: showFavoriteToolbarRef.current,
        })
      }
    } else if (pushIfLocalNewer && localTs > 0) {
      scheduleCloudSettingsSync({
        favoriteDrawingTools: favoritesRef.current,
        favoriteDrawingToolsUpdatedAt: localTs,
        showFavoriteToolbar: showFavoriteToolbarRef.current,
      })
    }

    if (typeof cloudSettings.showFavoriteToolbar === 'boolean') {
      if (localTs === 0 || cloudTs >= localTs) {
        setShowFavoriteToolbar(cloudSettings.showFavoriteToolbar)
        showFavoriteToolbarRef.current = cloudSettings.showFavoriteToolbar
        try {
          localStorage.setItem('vn_show_favorite_toolbar', String(cloudSettings.showFavoriteToolbar))
        } catch {}
      } else if (pushIfLocalNewer && cloudSettings.showFavoriteToolbar !== showFavoriteToolbarRef.current) {
        scheduleCloudSettingsSync(
          {
            favoriteDrawingTools: favoritesRef.current,
            favoriteDrawingToolsUpdatedAt: localTs,
            showFavoriteToolbar: showFavoriteToolbarRef.current,
          },
          true
        )
      }
    }
  }, [scheduleCloudSettingsSync])

  // Auxiliary Drawing Modes: Continuous Drawing, Magnet Mode, Lock All, Hide All
  const [isContinuousDrawing, setIsContinuousDrawing] = useState(false)
  const isContinuousDrawingRef = useRef(false)
  isContinuousDrawingRef.current = isContinuousDrawing

  const [magnetMode, setMagnetMode] = useState(() => {
    return localStorage.getItem('vn_magnet_mode') || 'off'
  })

  const [isDrawingsLocked, setIsDrawingsLocked] = useState(false)
  const [isDrawingsHidden, setIsDrawingsHidden] = useState(false)

  // Handlers for Favorites & Auxiliary Modes (2-way Desktop <-> Mobile Cloud + Realtime Sync!)
  const handleToggleFavorite = useCallback((toolId) => {
    setFavorites((prev) => {
      const next = prev.includes(toolId) ? prev.filter((id) => id !== toolId) : [...prev, toolId]
      const ts = Date.now()
      favoritesRef.current = next
      try {
        localStorage.setItem('vn_favorite_drawing_tools', JSON.stringify(next))
        localStorage.setItem('vn_favorite_drawing_tools_updated_at', String(ts))
      } catch {}
      if (isCloudEnabled()) {
        // Broadcast favorites only (omitting activeIndicators so mobile chart NEVER flickers!)
        broadcastSettingsSync({
          favoriteDrawingTools: next,
          favoriteDrawingToolsUpdatedAt: ts,
          showFavoriteToolbar: showFavoriteToolbarRef.current,
        })
        scheduleCloudSettingsSync({
          favoriteDrawingTools: next,
          favoriteDrawingToolsUpdatedAt: ts,
          showFavoriteToolbar: showFavoriteToolbarRef.current,
        })
      }
      return next
    })
  }, [scheduleCloudSettingsSync])

  const handleSetFavoriteToolbarVisible = useCallback((nextVisible) => {
    const next = Boolean(nextVisible)
    const ts = Date.now()
    setShowFavoriteToolbar(next)
    showFavoriteToolbarRef.current = next
    try {
      localStorage.setItem('vn_show_favorite_toolbar', String(next))
      localStorage.setItem('vn_favorite_drawing_tools_updated_at', String(ts))
    } catch {}
    if (isCloudEnabled()) {
      broadcastSettingsSync({
        favoriteDrawingTools: favoritesRef.current,
        favoriteDrawingToolsUpdatedAt: ts,
        showFavoriteToolbar: next,
      })
      scheduleCloudSettingsSync(
        {
          favoriteDrawingTools: favoritesRef.current,
          favoriteDrawingToolsUpdatedAt: ts,
          showFavoriteToolbar: next,
        },
        true
      )
    }
  }, [scheduleCloudSettingsSync])

  const handleToggleFavoriteToolbar = useCallback(() => {
    handleSetFavoriteToolbarVisible(!showFavoriteToolbarRef.current)
  }, [handleSetFavoriteToolbarVisible])

  const handleToggleContinuousDrawing = useCallback(() => {
    setIsContinuousDrawing((prev) => !prev)
  }, [])

  const handleToggleMagnetMode = useCallback(() => {
    setMagnetMode((prev) => {
      const next = prev === 'off' ? 'weak' : prev === 'weak' ? 'strong' : 'off'
      try {
        localStorage.setItem('vn_magnet_mode', next)
      } catch {}
      return next
    })
  }, [])

  const handleSetMagnetMode = useCallback((mode) => {
    const next = mode === 'strong' ? 'strong' : mode === 'weak' ? 'weak' : 'off'
    setMagnetMode(next)
    try {
      localStorage.setItem('vn_magnet_mode', next)
    } catch {}
  }, [])

  const handleChartZoom = useCallback((action) => {
    const chart = chartInstanceRef.current
    if (!chart) return
    try {
      if (action === 'reset') {
        chart.setBarSpace?.(9)
        chart.scrollToRealTime?.()
        return
      }
      const dom = chartElRef.current
      const cx = dom ? dom.clientWidth * 0.5 : 400
      const cy = dom ? dom.clientHeight * 0.5 : 250
      if (action === 'in') {
        chart.zoomAtCoordinate?.(0.28, { x: cx, y: cy })
      } else if (action === 'out') {
        chart.zoomAtCoordinate?.(-0.22, { x: cx, y: cy })
      }
    } catch (e) {
      console.warn('Chart zoom error:', e)
    }
  }, [])

  // Persistent drawings state
  const [drawingsCount, setDrawingsCount] = useState(0)
  const [cloudSyncStatus, setCloudSyncStatus] = useState(() => (isCloudEnabled() ? 'synced' : 'local'))
  const cloudDebounceTimerRef = useRef(null)
  const broadcastDrawingTimerRef = useRef(null)
  const activeSymbolRef = useRef(activeSymbol)
  activeSymbolRef.current = activeSymbol

  // Save all completed drawings for a specific symbol to localStorage & Supabase Cloud (+ Realtime Broadcast)
  const saveDrawingsForSymbol = useCallback((symbol) => {
    const sym = symbol || activeSymbolRef.current
    if (!chartInstanceRef.current || !sym) return
    try {
      const overlayStore = chartInstanceRef.current._chartStore?.getOverlayStore?.()
      if (!overlayStore) return
      const instances = overlayStore.getInstances() || []

      const validOverlays = instances
        .filter(
          (inst) =>
            inst &&
            inst.name &&
            inst.points &&
            inst.points.length > 0 &&
            inst.id !== inProgressOverlayIdRef.current &&
            inst.groupId !== 'backtest_markers' &&
            inst.groupId !== 'alert_lines' &&
            inst.groupId !== 'screener_setup'
        )
        .map((inst) => ({
          id: inst.id,
          name: inst.name,
          groupId: inst.groupId,
          paneId: inst.paneId || 'candle_pane',
          points: inst.points.map((pt) => ({
            timestamp: pt.timestamp,
            dataIndex: pt.dataIndex,
            value: pt.value,
          })),
          styles: inst.styles || {},
          lock: Boolean(inst.lock),
          visible: inst.visible !== false,
          mode: inst.mode,
          extendData: inst.extendData,
        }))

      const storageKey = `vn_drawings_${sym.toUpperCase()}`
      const prevJson = localStorage.getItem(storageKey)
      const nextJson = JSON.stringify(validOverlays)
      localStorage.setItem(storageKey, nextJson)
      setDrawingsCount(validOverlays.length)

      // Skip network broadcast & DB write when switching untouched symbols
      if (prevJson === nextJson && prevJson !== null) {
        return
      }
      try {
        localStorage.setItem(`${storageKey}_updated_at`, String(Date.now()))
      } catch {}

      if (isCloudEnabled()) {
        // 1. Instant Realtime Broadcast to other open devices (~120ms debounce)
        if (broadcastDrawingTimerRef.current) {
          clearTimeout(broadcastDrawingTimerRef.current)
        }
        broadcastDrawingTimerRef.current = setTimeout(() => {
          broadcastDrawingSync(sym, validOverlays)
        }, 120)

        // 2. Durable PostgreSQL upsert (1.0s debounce)
        if (cloudDebounceTimerRef.current) {
          clearTimeout(cloudDebounceTimerRef.current)
        }
        setCloudSyncStatus('saving')
        cloudDebounceTimerRef.current = setTimeout(async () => {
          try {
            const res = await syncDrawingsCloud(sym, validOverlays)
            if (res && res.success) {
              setCloudSyncStatus('synced')
            } else {
              setCloudSyncStatus('local')
            }
          } catch {
            setCloudSyncStatus('local')
          }
        }, 1000)
      } else {
        setCloudSyncStatus('local')
      }
    } catch (err) {
      console.warn('Failed to save drawings:', err)
    }
  }, [])

  // Helper to remove ONLY user drawings while preserving alert_lines, screener_setup, and backtest_markers
  const removeUserDrawingsOnly = useCallback((chart) => {
    if (!chart) return
    try {
      const store = chart._chartStore?.getOverlayStore?.()
      const protectedGroups = new Set(['alert_lines', 'screener_setup', 'backtest_markers'])
      if (store && typeof store.getInstances === 'function') {
        const insts = store.getInstances() || []
        insts.forEach((inst) => {
          if (inst && inst.id && !protectedGroups.has(inst.groupId)) {
            try { chart.removeOverlay(inst.id) } catch {}
          }
        })
      } else {
        chart.removeOverlay({ groupId: 'user_drawings' })
      }
    } catch {
      try { chart.removeOverlay({ groupId: 'user_drawings' }) } catch {}
    }
  }, [])

  // Shared helper to render a list of saved/remote overlays onto the active chart
  const renderOverlaysOnChart = useCallback(
    (overlayList, targetSym) => {
      if (!chartInstanceRef.current || !Array.isArray(overlayList)) return
      const sym = targetSym || activeSymbolRef.current
      removeUserDrawingsOnly(chartInstanceRef.current)
      overlayList.forEach((item) => {
        if (!item.name || !item.points || item.points.length === 0) return
        chartInstanceRef.current.createOverlay(
          {
            id: item.id,
            name: item.name,
            groupId: item.groupId || 'user_drawings',
            points: item.points,
            styles: item.styles,
            lock: item.lock,
            visible: item.visible,
            mode: item.mode,
            extendData: item.extendData,
            onSelected: (event) => setSelectedOverlay(event.overlay),
            onDeselected: () => setSelectedOverlay(null),
            onRightClick: (event) => {
              if (event?.overlay?.id) {
                chartInstanceRef.current.removeOverlay(event.overlay.id)
                setTimeout(() => saveDrawingsForSymbol(sym), 60)
              }
              setSelectedOverlay(null)
              return true
            },
            onPressedMoveEnd: () => {
              setTimeout(() => saveDrawingsForSymbol(sym), 60)
            },
          },
          item.paneId || 'candle_pane'
        )
      })
      setDrawingsCount(overlayList.length)
      const allLocked = overlayList.length > 0 && overlayList.every((o) => Boolean(o.lock))
      const allHidden = overlayList.length > 0 && overlayList.every((o) => o.visible === false)
      isDrawingsLockedRef.current = allLocked
      setIsDrawingsLocked(allLocked)
      isDrawingsHiddenRef.current = allHidden
      setIsDrawingsHidden(allHidden)
    },
    [saveDrawingsForSymbol]
  )

  // Restore saved drawings for a symbol from localStorage & Supabase Cloud
  const restoreDrawingsForSymbol = useCallback(
    (symbol) => {
      const sym = symbol || activeSymbolRef.current
      if (!chartInstanceRef.current || !sym) return
      try {
        const storageKey = `vn_drawings_${sym.toUpperCase()}`
        const raw = localStorage.getItem(storageKey)
        let list = []
        if (raw) {
          try {
            list = JSON.parse(raw)
          } catch {}
        }

        // 1. Khôi phục tức thì từ localStorage (0ms độ trễ)
        if (Array.isArray(list) && list.length > 0) {
          renderOverlaysOnChart(list, sym)
        } else {
          setDrawingsCount(0)
          isDrawingsLockedRef.current = false
          setIsDrawingsLocked(false)
          isDrawingsHiddenRef.current = false
          setIsDrawingsHidden(false)
        }

        // 2. Kiểm tra ngầm trên Supabase Cloud
        if (isCloudEnabled()) {
          fetchDrawingsCloud(sym)
            .then((cloudData) => {
              if (cloudData && Array.isArray(cloudData.overlays)) {
                const cloudJson = JSON.stringify(cloudData.overlays)
                const localJson = JSON.stringify(list || [])
                let localUpdatedAt = 0
                try {
                  localUpdatedAt = Number(localStorage.getItem(`${storageKey}_updated_at`) || 0)
                } catch {}
                const cloudUpdatedAt = cloudData.updatedAt ? Date.parse(cloudData.updatedAt) : 0
                const cloudIsNewer = !localUpdatedAt || (Number.isFinite(cloudUpdatedAt) && cloudUpdatedAt > localUpdatedAt)
                if (cloudJson !== localJson && cloudIsNewer && (cloudData.overlays.length > 0 || (localUpdatedAt > 0 && cloudUpdatedAt > localUpdatedAt))) {
                  localStorage.setItem(storageKey, cloudJson)
                  if (Number.isFinite(cloudUpdatedAt) && cloudUpdatedAt > 0) {
                    localStorage.setItem(`${storageKey}_updated_at`, String(cloudUpdatedAt))
                  }
                  if (activeSymbolRef.current.toUpperCase() === sym.toUpperCase()) {
                    renderOverlaysOnChart(cloudData.overlays, sym)
                  }
                }
              }
              setCloudSyncStatus('synced')
            })
            .catch(() => {
              setCloudSyncStatus('local')
            })
        } else {
          setCloudSyncStatus('local')
        }
      } catch (err) {
        console.warn('Failed to restore drawings:', err)
        setDrawingsCount(0)
      }
    },
    [renderOverlaysOnChart]
  )

  // Cancel currently drawing overlay or deselect
  const cancelCurrentDrawing = useCallback(() => {
    if (!chartInstanceRef.current) return

    // 1. Remove in-progress overlay from KlineCharts internal store if currently drawing
    try {
      const overlayStore = chartInstanceRef.current._chartStore?.getOverlayStore?.()
      const progressInfo = overlayStore?.getProgressInstanceInfo?.()
      if (progressInfo?.instance?.id) {
        chartInstanceRef.current.removeOverlay(progressInfo.instance.id)
      }
    } catch (err) {
      console.warn('Error clearing progress overlay:', err)
    }

    // 2. Remove by tracked ID if still exists
    if (inProgressOverlayIdRef.current) {
      try {
        chartInstanceRef.current.removeOverlay(inProgressOverlayIdRef.current)
      } catch (e) {}
      inProgressOverlayIdRef.current = null
    }

    // 3. Reset state
    setSelectedOverlay(null)
    setActiveDrawingTool('crosshair')
  }, [])

  // Keyboard shortcut listener (Delete/Backspace to delete selected drawing, Escape to cancel drawing/deselect)
  useEffect(() => {
    const handleKeyDown = (e) => {
      const activeEl = document.activeElement
      const activeTag = (activeEl?.tagName || '').toUpperCase()
      if (activeTag === 'INPUT' || activeTag === 'TEXTAREA' || activeTag === 'SELECT' || activeEl?.isContentEditable) return
      if (document.querySelector('.tv-modal-backdrop, .tv-bot-workspace, .tv-bot-modal-backdrop, .tv-mob-sheet-backdrop')) return

      if (e.key === 'Delete' || e.key === 'Backspace') {
        if (selectedOverlayRef.current && chartInstanceRef.current) {
          chartInstanceRef.current.removeOverlay(selectedOverlayRef.current.id)
          setSelectedOverlay(null)
          setTimeout(() => {
            saveDrawingsForSymbol(activeSymbolRef.current)
          }, 60)
        }
      } else if (e.key === 'Escape') {
        // Pressing Escape cancels whatever tool is currently active/drawing or deselects
        cancelCurrentDrawing()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [cancelCurrentDrawing])

  // Right-click on chart cancels active drawing tool without drawing
  useEffect(() => {
    const el = chartElRef.current
    if (!el) return

    const handleContextMenu = (e) => {
      const overlayStore = chartInstanceRef.current?._chartStore?.getOverlayStore?.()
      const isDrawingInProgress =
        Boolean(overlayStore?.getProgressInstanceInfo?.()) || Boolean(inProgressOverlayIdRef.current)
      if (activeDrawingTool !== 'crosshair' || isDrawingInProgress) {
        e.preventDefault()
        cancelCurrentDrawing()
      }
    }

    el.addEventListener('contextmenu', handleContextMenu)
    return () => el.removeEventListener('contextmenu', handleContextMenu)
  }, [activeDrawingTool, cancelCurrentDrawing])

  // Mượt mà hóa thao tác kéo lên/kéo xuống & zoom trục giá Y như TradingView:
  // - Kéo dọc thước đo Y: Tốc độ co giãn nhạy, đồng đều cho cả nến và tất cả chỉ báo (không bị chậm ở đáy màn hình)
  // - Kéo dọc trực tiếp trên biểu đồ: Tự động mở khóa autoCalcTickFlag để pan dọc mượt mà
  // - Cuộn chuột trên thước đo giá Y (bên phải): Zoom co giãn thang đo giá mượt mà
  // - Double-click trên thước đo của chỉ báo nào: Reset căn chỉnh tự động cho chỉ báo đó; trên biểu đồ: reset tất cả
  useEffect(() => {
    const el = chartElRef.current
    if (!el) return

    let isPointerDown = false
    let startX = 0
    let startY = 0
    let hasUnlockedVertical = false
    const activeTouchPointers = new Set()

    // State cho việc kéo chuột co giãn trực tiếp trên thước đo Y
    let isYAxisDragging = false
    let yAxisDragStartY = 0
    let yAxisDragPane = null
    let yAxisInitialRange = null

    const handlePointerDown = (e) => {
      if (e.pointerType === 'touch') {
        activeTouchPointers.add(e.pointerId)
        // Multi-touch pinch-to-zoom: immediately yield 100% control to KLineCharts!
        if (activeTouchPointers.size > 1) {
          isPointerDown = false
          isYAxisDragging = false
          hasUnlockedVertical = false
          return
        }
      }
      if (e.button !== 0 && e.pointerType !== 'touch') return
      if (document.body.classList.contains('is-css-landscape')) return
      const chart = chartInstanceRef.current
      if (!chart) return

      const rect = el.getBoundingClientRect()
      const mouseX = e.clientX - rect.left
      const mouseY = e.clientY - rect.top
      const yAxisZone = e.pointerType === 'touch' || window.innerWidth < 768 ? 52 : 80
      const isOverYAxis = mouseX >= rect.width - yAxisZone

      if (isOverYAxis) {
        // Người dùng bấm trực tiếp vào thước đo giá Y (của nến hoặc chỉ báo)
        const panes = typeof chart.getAllDrawPanes === 'function' ? chart.getAllDrawPanes() : (chart._drawPanes || [])
        let targetPane = null
        for (const p of panes) {
          const b = p.getBounding ? p.getBounding() : null
          if (b && mouseY >= b.top && mouseY <= b.top + b.height) {
            targetPane = p
            break
          }
        }
        if (!targetPane) targetPane = chart._candlePane || panes[0]
        const axis = targetPane?.getAxisComponent?.()
        const r = axis?.getRange?.()

        if (axis && r && isFinite(r.from) && isFinite(r.to)) {
          isYAxisDragging = true
          yAxisDragStartY = e.clientY
          yAxisDragPane = targetPane
          yAxisInitialRange = { ...r }
          e.preventDefault()
        }
        return
      }

      isPointerDown = true
      startX = e.clientX
      startY = e.clientY
      hasUnlockedVertical = false
    }

    const handlePointerMove = (e) => {
      if (e.pointerType === 'touch' && activeTouchPointers.size > 1) return
      const chart = chartInstanceRef.current
      if (!chart) return

      // 1. Xử lý kéo co giãn trục Y mượt mà, phản hồi ngay lập tức chuẩn TradingView (Độc lập tọa độ màn hình)
      if (isYAxisDragging && yAxisDragPane && yAxisInitialRange) {
        e.preventDefault()
        const axis = yAxisDragPane.getAxisComponent?.()
        if (!axis) return

        const dy = e.clientY - yAxisDragStartY
        // Chuẩn TradingView 100%:
        // - Kéo chuột LÊN (dy < 0): Giãn biểu đồ theo chiều dọc (phóng to nến/chỉ báo cao hơn)
        // - Kéo chuột XUỐNG (dy > 0): Bóp biểu đồ theo chiều dọc (thu nhỏ/dẹt nến và chỉ báo lại)
        const factor = Math.exp(dy * 0.007)
        const mid = (yAxisInitialRange.from + yAxisInitialRange.to) / 2
        const half = ((yAxisInitialRange.to - yAxisInitialRange.from) * factor) / 2
        const newFrom = mid - half
        const newTo = mid + half

        axis.setRange({
          from: newFrom,
          to: newTo,
          range: newTo - newFrom,
          realFrom: axis.convertToRealValue(newFrom),
          realTo: axis.convertToRealValue(newTo),
          realRange: axis.convertToRealValue(newTo) - axis.convertToRealValue(newFrom),
        })

        if (typeof chart.adjustPaneViewport === 'function') {
          chart.adjustPaneViewport(false, true, true, true, true)
        }
        return
      }

      if (!isPointerDown) return

      // Không can thiệp nếu người dùng đang dùng công cụ vẽ
      const overlayStore = chart._chartStore?.getOverlayStore?.()
      const isDrawing =
        Boolean(overlayStore?.getProgressInstanceInfo?.()) ||
        Boolean(inProgressOverlayIdRef.current) ||
        (activeDrawingTool && activeDrawingTool !== 'crosshair')
      if (isDrawing) return

      const rect = el.getBoundingClientRect()
      const yAxisZone = e.pointerType === 'touch' || window.innerWidth < 768 ? 52 : 80
      const isInsideChartBody = startX < rect.right - yAxisZone // Không phải click trực tiếp trên Y-axis

      const dy = Math.abs(e.clientY - startY)
      const dx = Math.abs(e.clientX - startX)
      const isTouch = e.pointerType === 'touch'
      const verticalIntent = isTouch ? dy > 18 && dy >= dx * 1.15 : dy > 5 && dy >= dx * 0.4

      // Khi người dùng kéo lên/kéo xuống rõ ràng trên thân biểu đồ, mở khóa để KlineCharts pan tự do cả 2 trục X & Y
      if (isInsideChartBody && !hasUnlockedVertical && verticalIntent) {
        hasUnlockedVertical = true
        const panes = typeof chart.getAllDrawPanes === 'function' ? chart.getAllDrawPanes() : (chart._drawPanes || [])
        panes.forEach((pane) => {
          try {
            const axis = pane?.getAxisComponent?.()
            if (axis && typeof axis.setAutoCalcTickFlag === 'function') {
              axis.setAutoCalcTickFlag(false)
            }
          } catch {}
        })
      }
    }

    const handlePointerUp = (e) => {
      if (e?.pointerType === 'touch') {
        activeTouchPointers.delete(e.pointerId)
      }
      isPointerDown = false
      hasUnlockedVertical = false
      isYAxisDragging = false
      yAxisDragPane = null
      yAxisInitialRange = null
    }

    // Double-click: nếu double-click trên thước đo giá của chỉ báo nào thì reset riêng chỉ báo đó; còn lại reset tất cả
    const handleDblClick = (e) => {
      const chart = chartInstanceRef.current
      if (!chart) return

      const rect = el.getBoundingClientRect()
      const mouseX = e.clientX - rect.left
      const mouseY = e.clientY - rect.top
      const chartWidth = rect.width
      const isOverYAxis = mouseX >= chartWidth - 80

      if (isOverYAxis) {
        const panes = typeof chart.getAllDrawPanes === 'function' ? chart.getAllDrawPanes() : (chart._drawPanes || [])
        for (const p of panes) {
          const b = p.getBounding ? p.getBounding() : null
          if (b && mouseY >= b.top && mouseY <= b.top + b.height) {
            try {
              const axis = p.getAxisComponent?.()
              if (axis && typeof axis.setAutoCalcTickFlag === 'function') {
                axis.setAutoCalcTickFlag(true)
              }
            } catch {}
            break
          }
        }
        try {
          chart.adjustPaneViewport(false, true, true, true, true)
        } catch {}
      } else {
        resetChartScale(chart, false)
      }
    }

    // Cuộn chuột mượt mà trên thước đo giá Y hoặc Ctrl + Wheel
    const handleWheel = (e) => {
      const chart = chartInstanceRef.current
      if (!chart) return

      const rect = el.getBoundingClientRect()
      const mouseX = e.clientX - rect.left
      const mouseY = e.clientY - rect.top
      const chartWidth = rect.width
      const isOverYAxis = mouseX >= chartWidth - 80

      if (isOverYAxis || e.ctrlKey) {
        e.preventDefault()
        e.stopPropagation()

        const panes = typeof chart.getAllDrawPanes === 'function' ? chart.getAllDrawPanes() : (chart._drawPanes || [])
        let targetPane = null
        for (const p of panes) {
          const b = p.getBounding ? p.getBounding() : null
          if (b && mouseY >= b.top && mouseY <= b.top + b.height) {
            targetPane = p
            break
          }
        }
        if (!targetPane) {
          targetPane = chart._candlePane || panes[0]
        }
        if (!targetPane) return

        const yAxis = targetPane.getAxisComponent?.()
        if (!yAxis) return

        const zoomFactor = e.deltaY > 0 ? 1.10 : 0.90
        const range = yAxis.getRange?.()
        if (!range || !isFinite(range.from) || !isFinite(range.to)) return

        const mid = (range.from + range.to) / 2
        const half = ((range.to - range.from) * zoomFactor) / 2
        const newFrom = mid - half
        const newTo = mid + half

        yAxis.setRange({
          from: newFrom,
          to: newTo,
          range: newTo - newFrom,
          realFrom: yAxis.convertToRealValue(newFrom),
          realTo: yAxis.convertToRealValue(newTo),
          realRange: yAxis.convertToRealValue(newTo) - yAxis.convertToRealValue(newFrom),
        })

        if (typeof chart.adjustPaneViewport === 'function') {
          chart.adjustPaneViewport(false, true, true, true, true)
        }
      }
    }

    el.addEventListener('pointerdown', handlePointerDown)
    window.addEventListener('pointermove', handlePointerMove)
    window.addEventListener('pointerup', handlePointerUp)
    window.addEventListener('pointercancel', handlePointerUp)
    el.addEventListener('dblclick', handleDblClick)
    el.addEventListener('wheel', handleWheel, { passive: false })

    return () => {
      el.removeEventListener('pointerdown', handlePointerDown)
      window.removeEventListener('pointermove', handlePointerMove)
      window.removeEventListener('pointerup', handlePointerUp)
      window.removeEventListener('pointercancel', handlePointerUp)
      el.removeEventListener('dblclick', handleDblClick)
      el.removeEventListener('wheel', handleWheel)
    }
  }, [activeDrawingTool])

  // Sync theme class with body
  useEffect(() => {
    if (theme === 'light') {
      document.body.classList.add('theme-light')
    } else {
      document.body.classList.remove('theme-light')
    }
    localStorage.setItem('vn_theme', theme)
    if (chartInstanceRef.current) {
      chartInstanceRef.current.setStyles(getThemeStyles(theme, chartType))
    }
  }, [theme, chartType])

  // Save last symbol
  useEffect(() => {
    localStorage.setItem('vn_last_symbol', activeSymbol)
  }, [activeSymbol])

  // Initialize KlineCharts
  useEffect(() => {
    registerAllCustomIndicators()

    if (!chartElRef.current) return
    chartElRef.current.innerHTML = ''

    const chart = init(chartElRef.current)
    chartInstanceRef.current = chart
    window.__chart = chart

    chart.setPriceVolumePrecision(getPricePrecision(activeSymbol), 0)
    chart.setTimezone('Asia/Ho_Chi_Minh')
    chart.setStyles(getThemeStyles(theme, chartType))

    // Formatter for Timeline milestones (X-Axis) and Crosshair Hover Time
    chart.setCustomApi({
      formatDate: (dateTimeFormat, timestamp, format, type) => {
        const d = new Date(timestamp)
        const pad = (n) => String(n).padStart(2, '0')
        const day = pad(d.getDate())
        const month = pad(d.getMonth() + 1)
        const year = d.getFullYear()
        const hours = pad(d.getHours())
        const minutes = pad(d.getMinutes())
        const seconds = pad(d.getSeconds())

        if (type === 1) {
          // Crosshair tooltip: exact seconds
          return `${day}/${month}/${year} ${hours}:${minutes}:${seconds}`
        }
        if (type === 2) {
          // Bottom timeline milestones (X-Axis)
          const pSpan = activePeriodRef.current?.timespan
          const pText = activePeriodRef.current?.text?.toLowerCase() || '1d'
          const isIntraday = ['minute', 'hour'].includes(pSpan) || pText.endsWith('m') && !activePeriodRef.current?.text?.endsWith('M') || pText.endsWith('h')
          return isIntraday ? `${day}/${month} ${hours}:${minutes}` : `${day}/${month}/${year}`
        }
        return `${day}/${month}/${year} ${hours}:${minutes}`
      },
    })

    const datafeed = new VNStockDatafeed((origin, ticker) => {
      if (ticker && ticker === activeSymbolRef.current) setActiveSymbol(ticker)
    })
    datafeedRef.current = datafeed

    // Load older historical bars cleanly when scrolling left past the earliest loaded candle
    chart.setLoadDataCallback(async ({ type, data, callback }) => {
      if (type !== 'forward' || !data?.timestamp || !datafeedRef.current) {
        callback([], false)
        return
      }
      try {
        const period = activePeriodRef.current
        const span = period?.timespan || 'day'
        const mult = Math.max(1, Number(period?.multiplier) || 1)
        const chunkDays =
          span === 'minute'
            ? (mult >= 15 && mult % 15 === 0 ? 180 : 30)
            : span === 'hour'
            ? 365
            : span === 'month'
            ? 1825
            : 1095
        const toSec = Math.floor(Number(data.timestamp) / 1000) - 1
        const fromSec = Math.max(946684800, toSec - chunkDays * 86400) // >= year 2000
        if (toSec <= fromSec) {
          callback([], false)
          return
        }
        const olderBars = await datafeedRef.current.getHistoryKLineData(
          activeSymbolRef.current,
          period,
          fromSec,
          toSec
        )
        const filtered = (olderBars || []).filter((b) => Number(b.timestamp) < Number(data.timestamp))
        callback(filtered, filtered.length > 0)
      } catch {
        callback([], false)
      }
    })

    // Load initial data
    const loadData = async () => {
      const initReqId = switchRequestIdRef.current
      const applyBarsToInitChart = (freshBars, isSwr = false) => {
        if (initReqId !== switchRequestIdRef.current || replayActiveRef.current) return
        if (!Array.isArray(freshBars) || freshBars.length === 0) return
        if (isSwr) {
          const curList = chart.getDataList?.() || chart._chartStore?.getDataList?.() || []
          const curLast = curList[curList.length - 1]
          const freshLast = freshBars[freshBars.length - 1]
          if (curLast && freshLast && Number(curLast.timestamp) > Number(freshLast.timestamp)) return
          if (
            curLast &&
            curList.length === freshBars.length &&
            curLast.timestamp === freshLast.timestamp &&
            curLast.close === freshLast.close &&
            curLast.volume === freshLast.volume
          ) {
            return
          }
        }
        const last = freshBars[freshBars.length - 1]
        chart.setPriceVolumePrecision(getPricePrecision(activeSymbol, last?.close), 0)
        chart.applyNewData(freshBars, true, () => {
          if (initReqId !== switchRequestIdRef.current || replayActiveRef.current) return
          if (!isSwr) {
            resetChartScale(chart, true)
            restoreDrawingsForSymbol(activeSymbol)
          }
        })
        const prev = freshBars.length >= 2 ? freshBars[freshBars.length - 2] : null
        const ref = prev ? prev.close : last.open
        const diff = last.close - ref
        const pct = ref ? (diff / ref) * 100 : 0
        setLatestBar({
          symbol: activeSymbol,
          ...last,
          ref_price: ref,
          change: diff,
          pct_change: pct,
        })
      }
      const bars = await datafeed.getHistoryKLineData(activeSymbol, activePeriod, undefined, undefined, {
        onFreshBars: (freshBars) => {
          if (initReqId !== switchRequestIdRef.current || replayActiveRef.current) return
          applyBarsToInitChart(freshBars, true)
        },
      })
      if (initReqId !== switchRequestIdRef.current) return
      if (bars && bars.length > 0) {
        applyBarsToInitChart(bars, false)
      }

      // Restore saved indicators from localStorage (only what user kept active!)
      let savedInds = null
      try {
        const raw = localStorage.getItem(STORAGE_KEYS.ACTIVE_INDICATORS)
        if (raw !== null) {
          savedInds = JSON.parse(raw)
        }
      } catch {}

      // Default for brand new visitors: MA and VOL
      if (!Array.isArray(savedInds)) {
        savedInds = [
          { name: 'MA', isOverlay: true },
          { name: 'VOL', isOverlay: true },
        ]
      }

      let savedHidden = []
      try {
        const rawH = localStorage.getItem(STORAGE_KEYS.HIDDEN_INDICATORS)
        if (rawH) savedHidden = JSON.parse(rawH) || []
      } catch {}

      let savedParamsMap = {}
      try {
        const rawP = localStorage.getItem(STORAGE_KEYS.INDICATOR_PARAMS)
        if (rawP) savedParamsMap = JSON.parse(rawP) || {}
      } catch {}

      if (savedParamsMap['VOL']?.maxHeightRatio) {
        volumeOverlayConfig.maxHeightRatio = savedParamsMap['VOL'].maxHeightRatio
        volumeOverlayConfig.opacity = savedParamsMap['VOL'].opacity
      }

      const createdActive = []
      for (const item of savedInds) {
        const indName = typeof item === 'string' ? item : item?.name
        if (!indName) continue
        const meta = AVAILABLE_INDICATORS.find((i) => i.name === indName)
        const isOverlay = meta ? meta.isOverlay : (item?.isOverlay ?? true)
        const isHidden = savedHidden.includes(indName)

        if (!isHidden) {
          let paneId = null
          if (isOverlay) {
            paneId = chart.createIndicator(indName, true, { id: 'candle_pane' })
          } else {
            const paneHeight = indName === 'VOL' ? 95 : 105
            paneId = chart.createIndicator(indName, false, {
              height: paneHeight,
              dragEnabled: true,
              minHeight: 28,
              gap: { top: 0.12, bottom: 0.08 },
            })
          }
          if (paneId) {
            const customParams = savedParamsMap[indName]
            if (customParams && Array.isArray(customParams)) {
              try {
                chart.overrideIndicator({ name: indName, calcParams: customParams }, paneId)
              } catch (e) {
                console.warn(`Failed to override params for ${indName}:`, e)
              }
            }
            createdActive.push({ name: indName, paneId, isOverlay })
          }
        } else {
          createdActive.push({ name: indName, paneId: null, isOverlay })
        }
      }

      setActiveIndicators(createdActive)
      setHiddenIndicators(savedHidden)

      // Background check Supabase Cloud for updated indicators & favorite drawing tools across devices
      if (isCloudEnabled()) {
        fetchChartSettingsCloud()
          .then((cloudSettings) => {
            if (!cloudSettings || !chartRef.current || initReqId !== switchRequestIdRef.current) return
            applyCloudFavoriteDrawingTools(cloudSettings, true)
            const rawLocal = localStorage.getItem(STORAGE_KEYS.ACTIVE_INDICATORS)
            let hasValidLocal = false
            try {
              const parsed = rawLocal ? JSON.parse(rawLocal) : null
              hasValidLocal = Array.isArray(parsed) && parsed.length > 0 && typeof parsed[0] === 'object' && parsed[0]?.name
            } catch {}
            if (!hasValidLocal && Array.isArray(cloudSettings.activeIndicators) && cloudSettings.activeIndicators.length > 0) {
              applyCloudIndicators(
                cloudSettings.activeIndicators,
                cloudSettings.hiddenIndicators,
                cloudSettings.indicatorParams
              )
            }
          })
          .catch(() => {})
      }

      // Subscribe for live polling
      if (initReqId !== switchRequestIdRef.current) return
      datafeed.subscribe(activeSymbol, activePeriod, (bar) => {
        if (initReqId !== switchRequestIdRef.current) return
        applyLiveBarToChart(chart, bar, activePeriodRef.current, activeSymbol)
        setLatestBar((prev) => {
          const ref = bar.ref_price || prev?.ref_price || (bars.length >= 2 ? bars[bars.length - 2].close : bar.open)
          const diff = bar.close - ref
          const pct = ref ? (diff / ref) * 100 : 0
          return {
            symbol: activeSymbol,
            ...bar,
            ref_price: ref,
            change: diff,
            pct_change: pct,
          }
        })
      })
    }

    loadData()

    // Handle window & container resize (Watchlist drag-resize, Backtest Dock drag-resize, split layouts)
    let resizeRaf = null
    const handleResize = () => {
      if (resizeRaf) cancelAnimationFrame(resizeRaf)
      resizeRaf = requestAnimationFrame(() => {
        try {
          chart.resize()
        } catch {}
      })
    }
    window.addEventListener('resize', handleResize)
    let ro = null
    if (typeof ResizeObserver !== 'undefined' && chartElRef.current) {
      ro = new ResizeObserver(handleResize)
      ro.observe(chartElRef.current)
    }

    return () => {
      switchRequestIdRef.current += 1
      if (resizeRaf) cancelAnimationFrame(resizeRaf)
      if (ro) ro.disconnect()
      window.removeEventListener('resize', handleResize)
      if (datafeedRef.current) {
        datafeedRef.current.unsubscribeAll()
      }
      dispose(chartElRef.current)
    }
  }, [])

  // Resize chart when sidebars / bottom docks toggle
  useEffect(() => {
    const timer = setTimeout(() => {
      if (chartInstanceRef.current) {
        chartInstanceRef.current.resize()
      }
    }, 120)
    return () => clearTimeout(timer)
  }, [showWatchlist, showBacktest])

  // Switch Symbol (Chuyển mã cổ phiếu siêu tốc, mượt mà chuẩn TradingView 60fps)
  const handleSelectSymbol = useCallback(async (sym) => {
    const ticker = sym.toUpperCase()
    if (!chartInstanceRef.current || !datafeedRef.current) return
    if (ticker === activeSymbolRef.current) return

    // 0. Thoát đồng bộ Bar Replay & hủy nét vẽ đang dở trước khi tải mã mới
    if (replayActiveRef.current) {
      replayActiveRef.current = false
      setReplayPlaying(false)
      setReplayActive(false)
      setPaperPos(null)
    }
    cancelCurrentDrawing()

    const requestId = ++switchRequestIdRef.current

    // 1. Tự động lưu bản vẽ của mã cổ phiếu hiện tại
    saveDrawingsForSymbol(activeSymbolRef.current)

    // 2. Ngắt polling thời gian thực của mã cũ
    datafeedRef.current.unsubscribe(activeSymbolRef.current, activePeriodRef.current)

    // 3. Cập nhật state active symbol
    setActiveSymbol(ticker)
    activeSymbolRef.current = ticker

    // 4. Chuẩn bị định dạng giá & mở khóa tính toán tự động thang đo Y cho mã mới
    try {
      chartInstanceRef.current.setPriceVolumePrecision(getPricePrecision(ticker), 0)
      chartInstanceRef.current.removeOverlay()
      setSelectedOverlay(null)

      const panes = typeof chartInstanceRef.current.getAllDrawPanes === 'function'
        ? chartInstanceRef.current.getAllDrawPanes()
        : (chartInstanceRef.current._drawPanes || [])
      panes.forEach((p) => {
        try { p?.getAxisComponent?.()?.setAutoCalcTickFlag(true) } catch {}
      })
    } catch {}

    // 5. Nạp tức thì từ RAM Cache nếu đã có (0ms instant transition, không bao giờ nháy trắng)
    const cachedBars = datafeedRef.current.getCachedData(ticker, activePeriodRef.current)
    if (cachedBars && cachedBars.length > 0) {
      const last = cachedBars[cachedBars.length - 1]
      chartInstanceRef.current.setPriceVolumePrecision(getPricePrecision(ticker, last?.close), 0)
      chartInstanceRef.current.applyNewData(cachedBars, true, () => {
        if (requestId !== switchRequestIdRef.current) return
        resetChartScale(chartInstanceRef.current, true)
        restoreDrawingsForSymbol(ticker)
      })

      const prev = cachedBars.length >= 2 ? cachedBars[cachedBars.length - 2] : null
      const ref = prev ? prev.close : last.open
      const diff = last.close - ref
      const pct = ref ? (diff / ref) * 100 : 0
      setLatestBar({
        symbol: ticker,
        ...last,
        ref_price: ref,
        change: diff,
        pct_change: pct,
      })
    } else {
      // Clear latestBar immediately to prevent leaking old stock's bar during transition
      setLatestBar(null)
      setIsChartLoading(true)
    }

    // 6. Tải dữ liệu lịch sử chuẩn xác (tự đẩy nến mới lên biểu đồ nếu đang dùng cache IndexedDB!)
    try {
      const applySwitchedBars = (freshBars, isSwr = false) => {
        if (!Array.isArray(freshBars) || freshBars.length === 0 || !chartInstanceRef.current) return
        const curList = isSwr
          ? (chartInstanceRef.current.getDataList?.() || chartInstanceRef.current._chartStore?.getDataList?.() || cachedBars)
          : cachedBars
        const curLast = curList?.[curList.length - 1]
        const freshLast = freshBars[freshBars.length - 1]
        if (isSwr && curLast && freshLast && Number(curLast.timestamp) > Number(freshLast.timestamp)) return
        const needsRefresh =
          !curList ||
          curList.length !== freshBars.length ||
          !curLast ||
          curLast.timestamp !== freshLast.timestamp ||
          curLast.close !== freshLast.close ||
          curLast.volume !== freshLast.volume
        if (needsRefresh) {
          const last = freshBars[freshBars.length - 1]
          chartInstanceRef.current.setPriceVolumePrecision(getPricePrecision(ticker, last?.close), 0)
          chartInstanceRef.current.applyNewData(freshBars, true, () => {
            if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return
            if (!isSwr) {
              resetChartScale(chartInstanceRef.current, true)
              restoreDrawingsForSymbol(ticker)
            }
          })

          const prev = freshBars.length >= 2 ? freshBars[freshBars.length - 2] : null
          const ref = prev ? prev.close : last.open
          const diff = last.close - ref
          const pct = ref ? (diff / ref) * 100 : 0
          setLatestBar({
            symbol: ticker,
            ...last,
            ref_price: ref,
            change: diff,
            pct_change: pct,
          })
        }
      }
      const bars = await datafeedRef.current.getHistoryKLineData(ticker, activePeriodRef.current, undefined, undefined, {
        onFreshBars: (freshBars) => {
          if (requestId !== switchRequestIdRef.current || replayActiveRef.current || !chartInstanceRef.current) return
          applySwitchedBars(freshBars, true)
        },
      })
      if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return

      if (bars && bars.length > 0) {
        applySwitchedBars(bars, false)
      }
    } finally {
      if (requestId === switchRequestIdRef.current) {
        setIsChartLoading(false)
      }
    }

    if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return

    // 7. Kết nối polling thời gian thực cho mã mới
    datafeedRef.current.subscribe(ticker, activePeriodRef.current, (bar) => {
      if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return
      applyLiveBarToChart(chartInstanceRef.current, bar, activePeriodRef.current, ticker)
      setLatestBar((prev) => {
        const ref = bar.ref_price || prev?.ref_price || bar.open
        const diff = bar.close - ref
        const pct = ref ? (diff / ref) * 100 : 0
        return {
          symbol: ticker,
          ...bar,
          ref_price: ref,
          change: diff,
          pct_change: pct,
        }
      })
    })
  }, [saveDrawingsForSymbol, restoreDrawingsForSymbol, cancelCurrentDrawing])

  // Switch Period (Chuyển khung thời gian mượt mà, không khựng)
  const handlePeriodChange = useCallback(async (period) => {
    if (replayActiveRef.current) {
      replayActiveRef.current = false
      setReplayPlaying(false)
      setReplayActive(false)
      setPaperPos(null)
    }
    cancelCurrentDrawing()

    const prevPeriod = activePeriodRef.current
    setActivePeriod(period)
    activePeriodRef.current = period
    localStorage.setItem(STORAGE_KEYS.LAST_PERIOD, JSON.stringify(period))
    if (!chartInstanceRef.current || !datafeedRef.current) return

    const requestId = ++switchRequestIdRef.current

    saveDrawingsForSymbol(activeSymbolRef.current)
    datafeedRef.current.unsubscribe(activeSymbolRef.current, prevPeriod)

    try {
      // Preserve alert_lines, screener_setup, and backtest_markers across timeframe changes
      removeUserDrawingsOnly(chartInstanceRef.current)
      setSelectedOverlay(null)
      const panes = typeof chartInstanceRef.current.getAllDrawPanes === 'function'
        ? chartInstanceRef.current.getAllDrawPanes()
        : (chartInstanceRef.current._drawPanes || [])
      panes.forEach((p) => {
        try { p?.getAxisComponent?.()?.setAutoCalcTickFlag(true) } catch {}
      })
    } catch {}

    const cachedBars = datafeedRef.current.getCachedData(activeSymbolRef.current, period)
    if (cachedBars && cachedBars.length > 0) {
      chartInstanceRef.current.applyNewData(cachedBars, true, () => {
        if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return
        resetChartScale(chartInstanceRef.current, true)
        restoreDrawingsForSymbol(activeSymbolRef.current)
      })
      const last = cachedBars[cachedBars.length - 1]
      const prev = cachedBars.length >= 2 ? cachedBars[cachedBars.length - 2] : null
      const ref = prev ? prev.close : last.open
      const diff = last.close - ref
      const pct = ref ? (diff / ref) * 100 : 0
      setLatestBar({
        symbol: activeSymbolRef.current,
        ...last,
        ref_price: ref,
        change: diff,
        pct_change: pct,
      })
    } else {
      setIsChartLoading(true)
    }

    try {
      const bars = await datafeedRef.current.getHistoryKLineData(activeSymbolRef.current, period)
      if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return

      if (bars && bars.length > 0) {
        const cachedLast = cachedBars?.[cachedBars.length - 1]
        const freshLast = bars[bars.length - 1]
        const needsRefresh =
          !cachedBars ||
          cachedBars.length !== bars.length ||
          !cachedLast ||
          cachedLast.timestamp !== freshLast.timestamp ||
          cachedLast.close !== freshLast.close ||
          cachedLast.volume !== freshLast.volume
        if (needsRefresh) {
          chartInstanceRef.current.applyNewData(bars, true, () => {
            if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return
            resetChartScale(chartInstanceRef.current, true)
            restoreDrawingsForSymbol(activeSymbolRef.current)
          })
          const last = bars[bars.length - 1]
          const prev = bars.length >= 2 ? bars[bars.length - 2] : null
          const ref = prev ? prev.close : last.open
          const diff = last.close - ref
          const pct = ref ? (diff / ref) * 100 : 0
          setLatestBar({
            symbol: activeSymbolRef.current,
            ...last,
            ref_price: ref,
            change: diff,
            pct_change: pct,
          })
        }
      }
    } finally {
      if (requestId === switchRequestIdRef.current) {
        setIsChartLoading(false)
      }
    }

    if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return

    datafeedRef.current.subscribe(activeSymbolRef.current, period, (bar) => {
      if (requestId !== switchRequestIdRef.current || replayActiveRef.current) return
      applyLiveBarToChart(chartInstanceRef.current, bar, period, activeSymbolRef.current)
      setLatestBar((prev) => {
        const ref = bar.ref_price || prev?.ref_price || bar.open
        const diff = bar.close - ref
        const pct = ref ? (diff / ref) * 100 : 0
        return {
          symbol: activeSymbolRef.current,
          ...bar,
          ref_price: ref,
          change: diff,
          pct_change: pct,
        }
      })
    })
  }, [saveDrawingsForSymbol, restoreDrawingsForSymbol, cancelCurrentDrawing])

  // Background pre-cache watchlist symbols only on daily timeframe so switching intraday charts stays fast
  useEffect(() => {
    if (!datafeedRef.current) return
    if (activePeriod?.timespan !== 'day' || Number(activePeriod?.multiplier || 1) !== 1) return
    let symbolsToPreload = ['VNINDEX', 'VN30', 'FPT', 'HPG', 'VCB', 'SSI', 'MWG', 'TCB']
    try {
      const saved = localStorage.getItem('vn_stock_watchlist') || localStorage.getItem('vn_watchlist_symbols')
      if (saved) {
        const parsed = JSON.parse(saved)
        if (Array.isArray(parsed) && parsed.length > 0) {
          // Only pre-cache top 8 symbols so we don't congest network when watchlist has 100+ items
          symbolsToPreload = parsed.slice(0, 8)
        }
      }
    } catch {}

    const timer = setTimeout(() => {
      datafeedRef.current?.prefetchSymbols?.(symbolsToPreload, activePeriodRef.current)
    }, 3000)

    return () => clearTimeout(timer)
  }, [activePeriod])

  // Switch Chart Type (Candles, Hollow, Bars OHLC, Area)
  const handleChartTypeChange = (type) => {
    setChartType(type)
    localStorage.setItem(STORAGE_KEYS.CHART_TYPE, type)
    if (chartInstanceRef.current) {
      chartInstanceRef.current.setStyles(getThemeStyles(theme, type))
    }
  }

  // Persist Active & Hidden Indicators to localStorage & Supabase Cloud (+ Realtime Broadcast)
  const persistActiveIndicators = (indicators, hidden) => {
    try {
      const toSave = indicators.map((i) => ({ name: i.name, isOverlay: i.isOverlay }))
      localStorage.setItem(STORAGE_KEYS.ACTIVE_INDICATORS, JSON.stringify(toSave))
      if (hidden !== undefined) {
        localStorage.setItem(STORAGE_KEYS.HIDDEN_INDICATORS, JSON.stringify(hidden))
      }

      if (isCloudEnabled()) {
        let pMap = {}
        try {
          const rawP = localStorage.getItem(STORAGE_KEYS.INDICATOR_PARAMS)
          if (rawP) pMap = JSON.parse(rawP) || {}
        } catch {}
        const nextHidden = hidden !== undefined ? hidden : hiddenIndicators

        // Instant Realtime Broadcast to other open devices
        broadcastSettingsSync({
          activeIndicators: toSave,
          hiddenIndicators: nextHidden,
          indicatorParams: pMap,
          favoriteDrawingTools: favoritesRef.current,
          favoriteDrawingToolsUpdatedAt: readLocalFavUpdatedAt(),
          showFavoriteToolbar: showFavoriteToolbarRef.current,
        })

        scheduleCloudSettingsSync({
          activeIndicators: toSave,
          hiddenIndicators: nextHidden,
        })
      }
    } catch (e) {
      console.warn('Failed to persist active indicators:', e)
    }
  }

  // Khôi phục chỉ báo từ Supabase Cloud vào biểu đồ
  const applyCloudIndicators = useCallback((targetInds, targetHidden = [], targetParams = {}) => {
    if (!chartInstanceRef.current || !Array.isArray(targetInds)) return
    const chart = chartInstanceRef.current

    // 1. Gỡ sạch các indicator đang hiển thị (use ref to keep callback identity stable)
    ;(activeIndicatorsRef.current || []).forEach((i) => {
      if (i.paneId) {
        try { chart.removeIndicator(i.paneId, i.name) } catch {}
      }
    })

    // 2. Tạo mới theo danh sách từ Cloud (hỗ trợ cả string ["MA"] lẫn object [{ name: "MA" }])
    const created = []
    for (const item of targetInds) {
      const indName = typeof item === 'string' ? item : item?.name
      if (!indName) continue
      const meta = AVAILABLE_INDICATORS.find((i) => i.name === indName)
      const isOverlay = meta ? meta.isOverlay : (item?.isOverlay ?? true)
      const isHidden = Array.isArray(targetHidden) && targetHidden.includes(indName)

      if (!isHidden) {
        let paneId = null
        if (isOverlay) {
          paneId = chart.createIndicator(indName, true, { id: 'candle_pane' })
        } else {
          const paneHeight = indName === 'VOL' ? 95 : 105
          paneId = chart.createIndicator(indName, false, {
            height: paneHeight,
            dragEnabled: true,
            minHeight: 28,
            gap: { top: 0.12, bottom: 0.08 },
          })
        }
        if (paneId) {
          const customParams = targetParams[indName]
          if (customParams && Array.isArray(customParams)) {
            try {
              chart.overrideIndicator({ name: indName, calcParams: customParams }, paneId)
            } catch {}
          }
          created.push({ name: indName, paneId, isOverlay })
        }
      } else {
        created.push({ name: indName, paneId: null, isOverlay })
      }
    }

    setActiveIndicators(created)
    setHiddenIndicators(targetHidden || [])
    try {
      const normalizedToSave = created.map((i) => ({ name: i.name, isOverlay: i.isOverlay }))
      localStorage.setItem(STORAGE_KEYS.ACTIVE_INDICATORS, JSON.stringify(normalizedToSave))
      localStorage.setItem(STORAGE_KEYS.HIDDEN_INDICATORS, JSON.stringify(targetHidden || []))
      if (targetParams && Object.keys(targetParams).length > 0) {
        localStorage.setItem(STORAGE_KEYS.INDICATOR_PARAMS, JSON.stringify(targetParams))
      }
    } catch {}
  }, [])

  // Lắng nghe sự kiện đổi Sync Key hoặc ép đồng bộ để tải lại chỉ báo & công cụ vẽ yêu thích
  useEffect(() => {
    const handleReload = () => {
      if (!isCloudEnabled()) return
      fetchChartSettingsCloud().then((cloudSettings) => {
        if (!cloudSettings) return
        applyCloudFavoriteDrawingTools(cloudSettings, false)
        if (Array.isArray(cloudSettings.activeIndicators) && cloudSettings.activeIndicators.length > 0) {
          applyCloudIndicators(cloudSettings.activeIndicators, cloudSettings.hiddenIndicators, cloudSettings.indicatorParams)
        }
      })
    }
    window.addEventListener('vn_stock_reload_cloud_indicators', handleReload)
    return () => {
      window.removeEventListener('vn_stock_reload_cloud_indicators', handleReload)
    }
  }, [applyCloudIndicators, applyCloudFavoriteDrawingTools])

  // Real-time Cross-Device Sync Listener (Drawings & Indicators live across open machines!)
  useEffect(() => {
    if (!isCloudEnabled()) return
    const unsub = subscribeRealtimeSync({
      onDrawingSync: async (payload) => {
        const ticker = (payload?.symbol || '').toUpperCase()
        if (!ticker) return
        let overlayList = Array.isArray(payload.overlays) ? payload.overlays : null
        if (payload.fetchFromCloud || !overlayList) {
          const cloudData = await fetchDrawingsCloud(ticker)
          if (cloudData && Array.isArray(cloudData.overlays)) {
            overlayList = cloudData.overlays
          }
        }
        if (!Array.isArray(overlayList)) return
        const storageKey = `vn_drawings_${ticker}`
        const nextJson = JSON.stringify(overlayList)
        const prevJson = localStorage.getItem(storageKey)
        if (prevJson === nextJson) return
        localStorage.setItem(storageKey, nextJson)
        if (activeSymbolRef.current.toUpperCase() === ticker && chartInstanceRef.current) {
          if (!inProgressOverlayIdRef.current) {
            renderOverlaysOnChart(overlayList, ticker)
            setCloudSyncStatus('synced')
          }
        }
      },
      onSettingsSync: (payload) => {
        if (Array.isArray(payload?.activeIndicators)) {
          applyCloudIndicators(
            payload.activeIndicators,
            payload.hiddenIndicators || [],
            payload.indicatorParams || {}
          )
        }
        if (Array.isArray(payload?.favoriteDrawingTools) || typeof payload?.showFavoriteToolbar === 'boolean') {
          applyCloudFavoriteDrawingTools(payload, false)
        }
      },
    })

    const handleVisibility = () => {
      if (document.visibilityState === 'visible') {
        reconnectRealtimeSync()
        if (activeSymbolRef.current) {
          restoreDrawingsForSymbol(activeSymbolRef.current)
        }
        fetchChartSettingsCloud()
          .then((cloudSettings) => {
            if (cloudSettings) applyCloudFavoriteDrawingTools(cloudSettings, true)
          })
          .catch(() => {})
      }
    }
    document.addEventListener('visibilitychange', handleVisibility)

    return () => {
      unsub()
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  }, [renderOverlaysOnChart, restoreDrawingsForSymbol, applyCloudIndicators, applyCloudFavoriteDrawingTools])

  // Add / Remove Indicator
  const handleToggleIndicator = (indicatorName) => {
    if (!chartInstanceRef.current) return

    const existing = activeIndicators.find((i) => i.name === indicatorName)
    if (existing) {
      // Remove indicator (TURN OFF - Cái gì tắt rồi thì không lưu!)
      if (!hiddenIndicators.includes(indicatorName) && existing.paneId) {
        chartInstanceRef.current.removeIndicator(existing.paneId, existing.name)
      }
      const nextActive = activeIndicators.filter((i) => i.name !== indicatorName)
      const nextHidden = hiddenIndicators.filter((name) => name !== indicatorName)
      setActiveIndicators(nextActive)
      setHiddenIndicators(nextHidden)
      persistActiveIndicators(nextActive, nextHidden)
    } else {
      // Add indicator (TURN ON - Thêm chỉ báo thì lưu lại!)
      const meta = AVAILABLE_INDICATORS.find((i) => i.name === indicatorName)
      const isOverlay = meta ? meta.isOverlay : false
      let paneId = null

      if (isOverlay) {
        paneId = chartInstanceRef.current.createIndicator(indicatorName, true, {
          id: 'candle_pane',
        })
      } else {
        const paneHeight = isMobile
          ? (indicatorName === 'VOL' ? 66 : 80)
          : (indicatorName === 'VOL' ? 95 : 105)
        paneId = chartInstanceRef.current.createIndicator(indicatorName, false, {
          height: paneHeight,
          dragEnabled: true,
          minHeight: 28,
          gap: { top: 0.12, bottom: 0.08 },
        })
      }

      if (paneId) {
        // Áp dụng tham số tùy chỉnh đã lưu nếu có
        try {
          const rawP = localStorage.getItem(STORAGE_KEYS.INDICATOR_PARAMS)
          if (rawP) {
            const pMap = JSON.parse(rawP)
            if (pMap && pMap[indicatorName] && Array.isArray(pMap[indicatorName])) {
              chartInstanceRef.current.overrideIndicator(
                { name: indicatorName, calcParams: pMap[indicatorName] },
                paneId
              )
            }
          }
        } catch {}

        const nextActive = [...activeIndicators, { name: indicatorName, paneId, isOverlay }]
        setActiveIndicators(nextActive)
        persistActiveIndicators(nextActive)
      }
    }
  }

  // Remove indicator directly from active pills ([X] button)
  const handleRemoveIndicator = (indicatorName) => {
    if (!chartInstanceRef.current) return
    const existing = activeIndicators.find((i) => i.name === indicatorName)
    if (existing) {
      if (!hiddenIndicators.includes(indicatorName) && existing.paneId) {
        chartInstanceRef.current.removeIndicator(existing.paneId, existing.name)
      }
      const nextActive = activeIndicators.filter((i) => i.name !== indicatorName)
      const nextHidden = hiddenIndicators.filter((name) => name !== indicatorName)
      setActiveIndicators(nextActive)
      setHiddenIndicators(nextHidden)
      persistActiveIndicators(nextActive, nextHidden)
    }
  }

  // Toggle visibility of an indicator (Eye button on legend pill)
  const handleToggleVisibility = (indicatorName) => {
    if (!chartInstanceRef.current) return
    const isCurrentlyHidden = hiddenIndicators.includes(indicatorName)
    const existing = activeIndicators.find((i) => i.name === indicatorName)
    if (!existing) return

    if (isCurrentlyHidden) {
      // Re-create in KlineCharts and keep in activeIndicators
      const meta = AVAILABLE_INDICATORS.find((i) => i.name === indicatorName)
      const isOverlay = meta ? meta.isOverlay : existing.isOverlay
      let newPaneId = null
      if (isOverlay) {
        newPaneId = chartInstanceRef.current.createIndicator(indicatorName, true, { id: 'candle_pane' })
      } else {
        const paneHeight = indicatorName === 'VOL' ? 95 : 105
        newPaneId = chartInstanceRef.current.createIndicator(indicatorName, false, {
          height: paneHeight,
          dragEnabled: true,
          minHeight: 28,
          gap: { top: 0.12, bottom: 0.08 },
        })
      }

      // Áp dụng tham số đã lưu
      try {
        const rawP = localStorage.getItem(STORAGE_KEYS.INDICATOR_PARAMS)
        if (rawP && newPaneId) {
          const pMap = JSON.parse(rawP)
          if (pMap && pMap[indicatorName] && Array.isArray(pMap[indicatorName])) {
            chartInstanceRef.current.overrideIndicator(
              { name: indicatorName, calcParams: pMap[indicatorName] },
              newPaneId
            )
          }
        }
      } catch {}

      const nextActive = activeIndicators.map((ind) =>
        ind.name === indicatorName ? { ...ind, paneId: newPaneId || ind.paneId } : ind
      )
      const nextHidden = hiddenIndicators.filter((n) => n !== indicatorName)
      setActiveIndicators(nextActive)
      setHiddenIndicators(nextHidden)
      persistActiveIndicators(nextActive, nextHidden)
    } else {
      // Hide in KlineCharts, but KEEP pill in activeIndicators with isHidden flag!
      if (existing.paneId) {
        chartInstanceRef.current.removeIndicator(existing.paneId, existing.name)
      }
      const nextHidden = [...hiddenIndicators, indicatorName]
      setHiddenIndicators(nextHidden)
      persistActiveIndicators(activeIndicators, nextHidden)
    }
  }

  // 1-Tap Hide/Show ALL active indicators on chart (Mobile & Quick Focus)
  const handleToggleAllIndicatorsVisibility = () => {
    if (!chartInstanceRef.current || activeIndicators.length === 0) return
    const visibleCount = activeIndicators.filter((i) => !hiddenIndicators.includes(i.name)).length
    if (visibleCount > 0) {
      // Hide every currently visible indicator
      activeIndicators.forEach((ind) => {
        if (!hiddenIndicators.includes(ind.name) && ind.paneId) {
          try {
            chartInstanceRef.current.removeIndicator(ind.paneId, ind.name)
          } catch {}
        }
      })
      const allNames = activeIndicators.map((i) => i.name)
      setHiddenIndicators(allNames)
      persistActiveIndicators(activeIndicators, allNames)
    } else {
      // Restore all indicators cleanly with saved custom params
      let pMap = null
      try {
        const rawP = localStorage.getItem(STORAGE_KEYS.INDICATOR_PARAMS)
        if (rawP) pMap = JSON.parse(rawP)
      } catch {}
      const updated = activeIndicators.map((ind) => {
        const meta = AVAILABLE_INDICATORS.find((m) => m.name === ind.name)
        const isOverlay = meta ? meta.isOverlay : ind.isOverlay
        let newPaneId = null
        try {
          if (isOverlay) {
            newPaneId = chartInstanceRef.current.createIndicator(ind.name, true, { id: 'candle_pane' })
          } else {
            const paneHeight = isMobile
              ? (ind.name === 'VOL' ? 66 : 80)
              : (ind.name === 'VOL' ? 95 : 105)
            newPaneId = chartInstanceRef.current.createIndicator(ind.name, false, {
              height: paneHeight,
              dragEnabled: true,
              minHeight: 28,
              gap: { top: 0.12, bottom: 0.08 },
            })
          }
          if (newPaneId && pMap?.[ind.name] && Array.isArray(pMap[ind.name])) {
            chartInstanceRef.current.overrideIndicator(
              { name: ind.name, calcParams: pMap[ind.name] },
              newPaneId
            )
          }
        } catch {}
        return { ...ind, paneId: newPaneId || ind.paneId }
      })
      setActiveIndicators(updated)
      setHiddenIndicators([])
      persistActiveIndicators(updated, [])
    }
  }

  // Apply Presets
  const handleApplyPreset = (indicatorNames) => {
    if (!chartInstanceRef.current) return
    // Remove all current
    activeIndicators.forEach((i) => {
      if (i.paneId) {
        chartInstanceRef.current.removeIndicator(i.paneId, i.name)
      }
    })
    setActiveIndicators([])
    setHiddenIndicators([])

    // Add preset indicators
    const newActive = []
    indicatorNames.forEach((name) => {
      const meta = AVAILABLE_INDICATORS.find((i) => i.name === name)
      const isOverlay = meta ? meta.isOverlay : false
      let paneId = null
      if (isOverlay) {
        paneId = chartInstanceRef.current.createIndicator(name, true, { id: 'candle_pane' })
      } else {
        const h = name === 'VOL' ? 95 : 105
        paneId = chartInstanceRef.current.createIndicator(name, false, {
          height: h,
          dragEnabled: true,
          minHeight: 28,
          gap: { top: 0.12, bottom: 0.08 },
        })
      }
      if (paneId) {
        newActive.push({ name, paneId, isOverlay })
      }
    })
    setActiveIndicators(newActive)
    persistActiveIndicators(newActive, [])
  }

  const PROTECTED_OVERLAY_GROUPS = new Set(['alert_lines', 'screener_setup', 'backtest_markers'])
  const magnetModeRef = useRef(magnetMode)
  magnetModeRef.current = magnetMode
  const isDrawingsLockedRef = useRef(isDrawingsLocked)
  isDrawingsLockedRef.current = isDrawingsLocked
  const isDrawingsHiddenRef = useRef(isDrawingsHidden)
  isDrawingsHiddenRef.current = isDrawingsHidden
  const handleSelectSymbolRef = useRef(handleSelectSymbol)
  handleSelectSymbolRef.current = handleSelectSymbol

  const handleToggleLockDrawings = useCallback(() => {
    const next = !isDrawingsLockedRef.current
    isDrawingsLockedRef.current = next
    setIsDrawingsLocked(next)
    if (chartInstanceRef.current) {
      try {
        const overlayStore = chartInstanceRef.current._chartStore?.getOverlayStore?.()
        const instances = overlayStore?.getInstances() || []
        instances.forEach((inst) => {
          if (PROTECTED_OVERLAY_GROUPS.has(inst.groupId)) return
          chartInstanceRef.current.overrideOverlay({ id: inst.id, lock: next })
        })
        setTimeout(() => saveDrawingsForSymbol(activeSymbolRef.current), 60)
      } catch (e) {
        console.warn('Error toggling lock on overlays:', e)
      }
    }
  }, [saveDrawingsForSymbol])

  const handleToggleHideDrawings = useCallback(() => {
    const next = !isDrawingsHiddenRef.current
    isDrawingsHiddenRef.current = next
    setIsDrawingsHidden(next)
    if (chartInstanceRef.current) {
      try {
        const overlayStore = chartInstanceRef.current._chartStore?.getOverlayStore?.()
        const instances = overlayStore?.getInstances() || []
        instances.forEach((inst) => {
          if (PROTECTED_OVERLAY_GROUPS.has(inst.groupId)) return
          chartInstanceRef.current.overrideOverlay({ id: inst.id, visible: !next })
        })
        setTimeout(() => saveDrawingsForSymbol(activeSymbolRef.current), 60)
      } catch (e) {
        console.warn('Error toggling visibility on overlays:', e)
      }
    }
  }, [saveDrawingsForSymbol])

  const handleSelectOverlayRef = useRef(null)

  // Drawing Tools
  const handleSelectOverlay = (overlayName) => {
    if (!chartInstanceRef.current) return
    const isCursor = !overlayName || ['crosshair', 'dot', 'arrowCursor'].includes(overlayName)
    if (!isCursor) {
      // Hủy công cụ vẽ trước đó nếu có
      cancelCurrentDrawing()
      try {
        chartInstanceRef.current.setStyles?.({ crosshair: { show: true } })
      } catch {}

      const curMagnet = magnetModeRef.current
      const klineMode =
        curMagnet === 'strong'
          ? 'strong_magnet'
          : curMagnet === 'weak'
          ? 'weak_magnet'
          : 'normal'

      const createdId = chartInstanceRef.current.createOverlay({
        name: overlayName,
        groupId: 'user_drawings',
        mode: klineMode,
        modeSensitivity: 10,
        lock: isDrawingsLockedRef.current,
        visible: !isDrawingsHiddenRef.current,
        onDrawStart: (event) => {
          if (event?.overlay?.id) {
            inProgressOverlayIdRef.current = event.overlay.id
          }
        },
        onDrawing: (event) => {
          if (event?.overlay?.id) {
            inProgressOverlayIdRef.current = event.overlay.id
          }
        },
        onDrawEnd: (event) => {
          inProgressOverlayIdRef.current = null
          if (isContinuousDrawingRef.current) {
            // Khóa chế độ vẽ: tiếp tục giữ công cụ vẽ sẵn sàng cho nét tiếp theo (dùng ref tránh stale closure!)
            setTimeout(() => {
              handleSelectOverlayRef.current?.(overlayName)
            }, 60)
          } else {
            setActiveDrawingTool('crosshair')
          }
          if (event && event.overlay) {
            setSelectedOverlay(event.overlay)
          }
          setTimeout(() => {
            saveDrawingsForSymbol(activeSymbolRef.current)
          }, 60)
        },
        onPressedMoveEnd: () => {
          setTimeout(() => {
            saveDrawingsForSymbol(activeSymbolRef.current)
          }, 60)
        },
        onSelected: (event) => {
          setSelectedOverlay(event.overlay)
        },
        onDeselected: () => {
          setSelectedOverlay(null)
        },
        onRightClick: (event) => {
          if (event?.overlay?.id) {
            chartInstanceRef.current.removeOverlay(event.overlay.id)
            setTimeout(() => {
              saveDrawingsForSymbol(activeSymbolRef.current)
            }, 60)
          }
          setSelectedOverlay(null)
          return true
        },
      })

      if (typeof createdId === 'string') {
        inProgressOverlayIdRef.current = createdId
      }
      setActiveDrawingTool(overlayName)
    } else {
      cancelCurrentDrawing()
      const cursorKey = overlayName || 'crosshair'
      setActiveDrawingTool(cursorKey)
      try {
        chartInstanceRef.current.setStyles?.({
          crosshair: { show: cursorKey !== 'arrowCursor' },
        })
      } catch {}
    }
  }
  handleSelectOverlayRef.current = handleSelectOverlay

  const handleDeleteOverlay = (overlayId) => {
    if (!chartInstanceRef.current) return
    chartInstanceRef.current.removeOverlay(overlayId)
    setSelectedOverlay(null)
    setTimeout(() => {
      saveDrawingsForSymbol(activeSymbolRef.current)
    }, 60)
  }

  const handleUpdateOverlayStyle = (styles) => {
    if (!chartInstanceRef.current || !selectedOverlayRef.current) return
    chartInstanceRef.current.overrideOverlay({
      id: selectedOverlayRef.current.id,
      styles,
    })
    setSelectedOverlay((prev) => ({
      ...prev,
      styles: { ...prev?.styles, ...styles },
    }))
    setTimeout(() => {
      saveDrawingsForSymbol(activeSymbolRef.current)
    }, 60)
  }

  const handleToggleOverlayLock = () => {
    if (!chartInstanceRef.current || !selectedOverlayRef.current) return
    const nextLock = !selectedOverlayRef.current.lock
    chartInstanceRef.current.overrideOverlay({
      id: selectedOverlayRef.current.id,
      lock: nextLock,
    })
    setSelectedOverlay((prev) => (prev ? { ...prev, lock: nextLock } : null))
    setTimeout(() => {
      saveDrawingsForSymbol(activeSymbolRef.current)
    }, 60)
  }

  const handleClearOverlays = () => {
    if (chartInstanceRef.current) {
      const sym = activeSymbolRef.current.toUpperCase()
      removeUserDrawingsOnly(chartInstanceRef.current)
      setSelectedOverlay(null)
      localStorage.removeItem(`vn_drawings_${sym}`)
      deleteDrawingsCloud(sym)
      setDrawingsCount(0)
    }
  }

  // Screenshot / Camera (uses KLineCharts native compositor so multi-layer canvases never stack twice!)
  const handleScreenshot = () => {
    if (!chartInstanceRef.current) return
    try {
      const bgColor = theme === 'light' ? '#ffffff' : '#131722'
      let dataUrl = ''
      if (typeof chartInstanceRef.current.getConvertPictureUrl === 'function') {
        dataUrl = chartInstanceRef.current.getConvertPictureUrl(true, 'png', bgColor)
      }
      if (!dataUrl) {
        const firstCanvas = chartElRef.current?.querySelector('canvas')
        if (!firstCanvas) return
        dataUrl = firstCanvas.toDataURL('image/png')
      }
      const link = document.createElement('a')
      link.download = `VNStock_${activeSymbol}_${activePeriod.text}_${new Date().toISOString().slice(0, 10)}.png`
      link.href = dataUrl
      link.click()
    } catch {
      alert('Không thể lưu ảnh biểu đồ.')
    }
  }

  // --- PRO FEATURE 1: Adjacent Watchlist Prefetch (0ms ArrowDown switching) ---
  useEffect(() => {
    if (!datafeedRef.current || !watchlistSymbols || watchlistSymbols.length === 0) return
    const currUpper = (activeSymbol || '').toUpperCase()
    const idx = watchlistSymbols.findIndex((s) => s.toUpperCase() === currUpper)
    if (idx < 0) return
    const neighbors = []
    for (const offset of [1, 2, -1]) {
      const ni = (idx + offset + watchlistSymbols.length) % watchlistSymbols.length
      if (watchlistSymbols[ni]) neighbors.push(watchlistSymbols[ni])
    }
    if (neighbors.length > 0) {
      datafeedRef.current.prefetchSymbols(neighbors, activePeriod)
    }
  }, [activeSymbol, activePeriod, watchlistSymbols])

  // --- PRO FEATURE 2: Backtest Buy/Sell Markers directly on KLineChart ---
  const handleToggleBacktestMarkers = useCallback((trades = [], targetSym = '', enable = true) => {
    const chart = chartInstanceRef.current
    if (!chart) return
    try {
      chart.removeOverlay({ groupId: 'backtest_markers' })
    } catch {}
    if (!enable || !Array.isArray(trades) || trades.length === 0) {
      setShowBacktestMarkers(false)
      return
    }
    if (targetSym && targetSym.toUpperCase() !== activeSymbolRef.current.toUpperCase()) {
      setShowBacktestMarkers(false)
      return
    }
    trades.slice(-60).forEach((t) => {
      try {
        const isShort = String(t.side || 'LONG').toUpperCase() === 'SHORT'
        if (t.entry_time && t.entry_price) {
          chart.createOverlay(
            {
              name: 'simpleAnnotation',
              groupId: 'backtest_markers',
              lock: true,
              extendData: isShort ? `▼ SHORT` : `▲ LONG`,
              points: [{ timestamp: Number(t.entry_time), value: Number(t.entry_price) }],
              styles: {
                line: { color: isShort ? '#f23645' : '#089981', size: 1 },
                text: { backgroundColor: isShort ? '#f23645' : '#089981', color: '#ffffff', size: 10, paddingLeft: 4, paddingRight: 4 },
              },
            },
            'candle_pane'
          )
        }
        if (t.exit_time && t.exit_price) {
          const pnlTxt = `${t.pnl_pct >= 0 ? '+' : ''}${t.pnl_pct}%`
          chart.createOverlay(
            {
              name: 'simpleAnnotation',
              groupId: 'backtest_markers',
              lock: true,
              extendData: isShort ? `▲ COVER ${pnlTxt}` : `▼ CHỐT ${pnlTxt}`,
              points: [{ timestamp: Number(t.exit_time), value: Number(t.exit_price) }],
              styles: {
                line: { color: t.pnl_pct >= 0 ? '#2962ff' : '#f23645', size: 1 },
                text: {
                  backgroundColor: t.pnl_pct >= 0 ? '#2962ff' : '#f23645',
                  color: '#ffffff',
                  size: 10,
                  paddingLeft: 4,
                  paddingRight: 4,
                },
              },
            },
            'candle_pane'
          )
        }
      } catch {}
    })
    setShowBacktestMarkers(true)
  }, [])

  // Clear temporary backtest markers when switching symbol
  useEffect(() => {
    setShowBacktestMarkers(false)
    try {
      chartInstanceRef.current?.removeOverlay({ groupId: 'backtest_markers' })
    } catch {}
  }, [activeSymbol, activePeriod])

  // --- PRO FEATURE 2b: Auto-plot Screener Trade Setup (Entry Zone / SL / TP1 / TP2) + Prev/Next Navigator ---
  const pendingScreenerSymRef = useRef(null)

  const handleOpenFromScreener = useCallback(
    async (payload) => {
      if (!payload?.symbol) return
      const targetSym = String(payload.symbol).toUpperCase()
      const parseIntervalToPeriod = (iv) => {
        const raw = String(iv || '1D').trim()
        const digits = parseInt(raw.replace(/\D/g, ''), 10) || 1
        if (raw.endsWith('M')) return { multiplier: digits, timespan: 'month', text: `${digits}M` }
        const low = raw.toLowerCase()
        if (low.endsWith('w')) return { multiplier: digits, timespan: 'week', text: `${digits}W` }
        if (low.endsWith('d')) return { multiplier: digits, timespan: 'day', text: `${digits}D` }
        if (low.endsWith('h')) return { multiplier: digits, timespan: 'hour', text: `${digits}h` }
        if (low.endsWith('m')) return { multiplier: digits, timespan: 'minute', text: `${digits}m` }
        return { multiplier: 1, timespan: 'day', text: '1D' }
      }
      const nextPeriod = payload.interval ? parseIntervalToPeriod(payload.interval) : null
      pendingScreenerSymRef.current = targetSym
      setActiveScreenerSetup({ ...payload, symbol: targetSym })
      if (nextPeriod && activePeriodRef.current?.text !== nextPeriod.text) {
        await handlePeriodChange(nextPeriod)
      }
      if (targetSym !== String(activeSymbolRef.current || '').toUpperCase()) {
        await handleSelectSymbol(targetSym)
      }
    },
    [handlePeriodChange, handleSelectSymbol]
  )

  const handleStepScreenerResult = useCallback(
    (delta) => {
      if (!activeScreenerSetup?.scanResults?.length) return
      const list = activeScreenerSetup.scanResults
      const total = list.length
      if (total <= 1) return
      const curIdx = typeof activeScreenerSetup.scanIndex === 'number' ? activeScreenerSetup.scanIndex : 0
      const nextIdx = (curIdx + delta + total) % total
      const nextRow = list[nextIdx]
      if (!nextRow?.symbol) return
      handleOpenFromScreener({
        ...activeScreenerSetup,
        symbol: nextRow.symbol,
        trade_setup: nextRow.trade_setup,
        bt_win_rate_pct: nextRow.bt_win_rate_pct,
        bt_return_pct: nextRow.bt_return_pct,
        scanIndex: nextIdx,
      })
    },
    [activeScreenerSetup, handleOpenFromScreener]
  )

  const clearScreenerSetupOverlay = useCallback(() => {
    pendingScreenerSymRef.current = null
    setActiveScreenerSetup(null)
    try {
      chartInstanceRef.current?.removeOverlay({ groupId: 'screener_setup' })
    } catch {}
  }, [])

  // Clear setup automatically when user manually navigates to a different symbol
  useEffect(() => {
    const curSym = String(activeSymbol || '').toUpperCase()
    if (pendingScreenerSymRef.current && pendingScreenerSymRef.current === curSym) {
      pendingScreenerSymRef.current = null
      return
    }
    if (
      activeScreenerSetup?.symbol &&
      !pendingScreenerSymRef.current &&
      activeScreenerSetup.symbol.toUpperCase() !== curSym
    ) {
      clearScreenerSetupOverlay()
    }
  }, [activeSymbol, activeScreenerSetup, clearScreenerSetupOverlay])

  // Render Entry Zone, Stop Loss, TP1, TP2 directly on KLineChart whenever chart data is ready
  useEffect(() => {
    const chart = chartInstanceRef.current
    if (!chart) return
    try {
      chart.removeOverlay({ groupId: 'screener_setup' })
    } catch {}

    if (
      !activeScreenerSetup?.trade_setup ||
      isChartLoading ||
      activeScreenerSetup.symbol.toUpperCase() !== String(activeSymbol || '').toUpperCase()
    ) {
      return
    }

    const ts = activeScreenerSetup.trade_setup
    const sym = activeScreenerSetup.symbol
    const dataList = chart.getDataList?.() || []
    if (dataList.length === 0) return

    const lastBar = dataList[dataList.length - 1]
    const anchorBar = dataList[Math.max(0, dataList.length - 26)]
    const anchorTs = Number(anchorBar?.timestamp || lastBar?.timestamp)

    const eHi = Number(ts.entry_high)
    const eLo = Number(ts.entry_low)
    const slV = Number(ts.stop_loss)
    const tp1V = Number(ts.tp1)
    const tp2V = Number(ts.tp2)
    if (![eHi, eLo, slV, tp1V, tp2V].every((v) => Number.isFinite(v) && v > 0)) return

    const isShortSetup = String(ts.side || 'LONG').toUpperCase() === 'SHORT'
    try {
      chart.createOverlay(
        {
          name: 'screenerTradeSetup',
          groupId: 'screener_setup',
          lock: true,
          points: [
            { timestamp: anchorTs, value: eHi },
            { timestamp: anchorTs, value: eLo },
            { timestamp: anchorTs, value: slV },
            { timestamp: anchorTs, value: tp1V },
            { timestamp: anchorTs, value: tp2V },
          ],
          extendData: isShortSetup
            ? {
                entryLabel: `▼ SHORT ${formatMarketPrice(eLo, sym)}–${formatMarketPrice(eHi, sym)} (Vùng Bán khống)`,
                slLabel: `✕ SL SHORT (TRÊN) ${formatMarketPrice(slV, sym)} (+${ts.sl_pct}%)`,
                tp1Label: `★ TP1 SHORT ${formatMarketPrice(tp1V, sym)} (+${ts.tp1_pct}%)`,
                tp2Label: `🎯 TP2 SHORT ${formatMarketPrice(tp2V, sym)} (+${ts.tp2_pct}% · 1:${ts.rr_tp2})`,
              }
            : {
                entryLabel: `▲ MUA ${formatMarketPrice(eLo, sym)}–${formatMarketPrice(eHi, sym)} (${ts.status === 'BUY_ZONE' ? 'Vùng mua' : ts.status === 'SELL_ZONE' ? 'Cảnh báo Bán' : (ts.status_label || 'Chờ chỉnh')})`,
                slLabel: `✕ SL / CHẶN ${formatMarketPrice(slV, sym)}${ts.sl_pct != null ? ` (${Number(ts.sl_pct) >= 0 ? '-' : '+'}${Math.abs(Number(ts.sl_pct))}%)` : ''}`,
                tp1Label: `★ TP1 ${formatMarketPrice(tp1V, sym)}${ts.tp1_pct != null ? ` (+${ts.tp1_pct}%)` : ''}`,
                tp2Label: `🎯 TP2 ${formatMarketPrice(tp2V, sym)}${ts.tp2_pct != null ? ` (+${ts.tp2_pct}%${ts.rr_tp2 != null ? ` · 1:${ts.rr_tp2}` : ''})` : ''}`,
              },
        },
        'candle_pane'
      )
    } catch {}
  }, [activeScreenerSetup, activeSymbol, activePeriod, isChartLoading, latestBar?.timestamp])

  // --- PRO FEATURE 3: Price & % Alerts Engine + Alert Lines on Chart ---
  const triggerAlertEvaluation = useCallback((quotesMap) => {
    if (!alertsRef.current || alertsRef.current.length === 0) return
    const { triggered, nextAlerts, changed } = evaluateAlertsAgainstQuotes(alertsRef.current, quotesMap)
    if (!changed) return
    setAlerts(nextAlerts)
    saveAlerts(nextAlerts)
    if (triggered.length > 0) {
      playAlertChime()
      triggered.forEach((hit) => {
        const msg = `${hit.symbol} đạt điều kiện cảnh báo tại ${hit.triggeredPrice}${hit.note ? ` — ${hit.note}` : ''}`
        sendDesktopNotification(`Cảnh báo ${hit.symbol}`, msg)
        const toastId = `t_${Date.now()}_${Math.random()}`
        setAlertToasts((prev) => [...prev.slice(-3), { id: toastId, symbol: hit.symbol, msg }])
        setTimeout(() => {
          setAlertToasts((prev) => prev.filter((t) => t.id !== toastId))
        }, 9000)
      })
    }
  }, [])

  useEffect(() => {
    if (latestBar?.symbol && latestBar?.close != null) {
      triggerAlertEvaluation({ [latestBar.symbol.toUpperCase()]: latestBar })
    }
  }, [latestBar, triggerAlertEvaluation])

  // Render horizontal dashed alert lines on the active chart
  useEffect(() => {
    const chart = chartInstanceRef.current
    if (!chart) return
    try {
      chart.removeOverlay({ groupId: 'alert_lines' })
    } catch {}
    const symUpper = (activeSymbol || '').toUpperCase()
    const matching = alerts.filter(
      (a) => a.active && !a.triggeredAt && String(a.symbol || '').toUpperCase() === symUpper && a.condition.startsWith('price_')
    )
    matching.forEach((a) => {
      try {
        chart.createOverlay(
          {
            name: 'priceLine',
            groupId: 'alert_lines',
            lock: true,
            points: [{ value: Number(a.value) }],
            styles: {
              line: { color: '#f59e0b', style: 'dashed', dashedValue: [5, 4], size: 1 },
              text: { backgroundColor: '#f59e0b', color: '#111827', size: 10 },
            },
          },
          'candle_pane'
        )
      } catch {}
    })
  }, [alerts, activeSymbol, activePeriod])

  const handleAddAlert = useCallback((newAlert) => {
    setAlerts((prev) => {
      const next = [newAlert, ...prev]
      saveAlerts(next)
      return next
    })
  }, [])

  const handleDeleteAlert = useCallback((id) => {
    setAlerts((prev) => {
      const next = prev.filter((a) => a.id !== id)
      saveAlerts(next)
      return next
    })
  }, [])

  const handleResetAlert = useCallback((id) => {
    setAlerts((prev) => {
      const next = prev.map((a) => (a.id === id ? { ...a, active: true, triggeredAt: null } : a))
      saveAlerts(next)
      return next
    })
  }, [])

  // --- PRO FEATURE 4: Bar Replay & Paper Trading ---
  const handleToggleReplay = useCallback(() => {
    const chart = chartInstanceRef.current
    if (!chart) return
    if (replayActiveRef.current) {
      const reqId = ++switchRequestIdRef.current
      replayActiveRef.current = false
      setReplayPlaying(false)
      setReplayActive(false)
      setPaperPos(null)
      if (replayFullBars.length > 0) {
        chart.applyNewData(replayFullBars)
      }
      // Re-subscribe live WebSocket / polling stream cleanly upon exiting Bar Replay
      const symCur = activeSymbolRef.current
      const perCur = activePeriodRef.current
      if (datafeedRef.current && symCur && perCur) {
        datafeedRef.current.subscribe(symCur, perCur, (bar) => {
          if (reqId !== switchRequestIdRef.current || replayActiveRef.current) return
          applyLiveBarToChart(chartInstanceRef.current, bar, perCur, symCur)
          setLatestBar((prev) => {
            const ref = bar.ref_price || prev?.ref_price || bar.open
            const diff = bar.close - ref
            const pct = ref ? (diff / ref) * 100 : 0
            return {
              symbol: symCur,
              ...bar,
              ref_price: ref,
              change: diff,
              pct_change: pct,
            }
          })
        })
      }
      return
    }
    const allBars = chart._chartStore?.getDataList?.() || []
    if (!Array.isArray(allBars) || allBars.length < 40) {
      const tid = Date.now()
      setAlertToasts((prev) => [
        { id: tid, symbol: activeSymbolRef.current, msg: 'Cần tối thiểu 40 nến để mở chế độ Bar Replay.' },
        ...prev.slice(0, 2),
      ])
      setTimeout(() => {
        setAlertToasts((prev) => prev.filter((t) => t.id !== tid))
      }, 3500)
      return
    }
    ++switchRequestIdRef.current
    const startIdx = Math.max(30, allBars.length - Math.min(80, Math.floor(allBars.length * 0.35)))
    setReplayFullBars(allBars)
    replayIdxRef.current = startIdx
    setReplayIdx(startIdx)
    setReplayPlaying(false)
    setPaperPos(null)
    setPaperRealizedPct(0)
    replayActiveRef.current = true
    setReplayActive(true)
    datafeedRef.current?.unsubscribeAll()
    chart.applyNewData(allBars.slice(0, startIdx + 1))
  }, [replayFullBars])

  useEffect(() => {
    if (!replayActive || !replayPlaying) return
    const timer = setInterval(() => {
      const cur = replayIdxRef.current
      if (cur >= replayFullBars.length - 1) {
        setReplayPlaying(false)
        return
      }
      const next = cur + 1
      replayIdxRef.current = next
      setReplayIdx(next)
      const nextBar = replayFullBars[next]
      if (nextBar && chartInstanceRef.current) {
        chartInstanceRef.current.updateData(nextBar)
      }
    }, replaySpeedMs)
    return () => clearInterval(timer)
  }, [replayActive, replayPlaying, replaySpeedMs, replayFullBars])

  const handleReplaySeek = useCallback(
    (nextIdx) => {
      if (!chartInstanceRef.current || replayFullBars.length === 0) return
      const clamped = Math.max(20, Math.min(replayFullBars.length - 1, nextIdx))
      setReplayIdx(clamped)
      chartInstanceRef.current.applyNewData(replayFullBars.slice(0, clamped + 1))
    },
    [replayFullBars]
  )

  const handleReplayStepForward = useCallback(() => {
    if (replayIdx >= replayFullBars.length - 1) return
    const next = replayIdx + 1
    setReplayIdx(next)
    const nextBar = replayFullBars[next]
    if (nextBar && chartInstanceRef.current) {
      chartInstanceRef.current.updateData(nextBar)
    }
  }, [replayIdx, replayFullBars])

  const handleReplayStepBack = useCallback(() => {
    handleReplaySeek(replayIdx - 5)
  }, [replayIdx, handleReplaySeek])

  const handlePaperBuy = useCallback(() => {
    const curBar = replayFullBars[replayIdx]
    if (!curBar?.close) return
    setPaperPos({ entryPrice: Number(curBar.close), entryTime: curBar.timestamp })
  }, [replayFullBars, replayIdx])

  const handlePaperSell = useCallback(() => {
    const curBar = replayFullBars[replayIdx]
    if (!curBar?.close || !paperPos?.entryPrice) return
    const pct = ((Number(curBar.close) - paperPos.entryPrice) / paperPos.entryPrice) * 100
    setPaperRealizedPct((prev) => Number((prev + pct).toFixed(2)))
    setPaperPos(null)
  }, [replayFullBars, replayIdx, paperPos])

  // Exit replay cleanly if symbol/period changes
  useEffect(() => {
    if (replayActiveRef.current) {
      replayActiveRef.current = false
      setReplayPlaying(false)
      setReplayActive(false)
      setPaperPos(null)
    }
  }, [activeSymbol, activePeriod])

  // Resize main chart whenever Multi-Chart layout changes
  useEffect(() => {
    const t = setTimeout(() => {
      try {
        chartInstanceRef.current?.resize()
      } catch {}
    }, 60)
    return () => clearTimeout(t)
  }, [chartLayout, showWatchlist, showBacktest])

  // --- PRO FEATURE 5: TradingView Pro Hotkeys ---
  useEffect(() => {
    const onGlobalKey = (e) => {
      const tag = (e.target?.tagName || '').toUpperCase()
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target?.isContentEditable) return
      if (document.querySelector('.tv-modal-backdrop, .tv-bot-workspace, .tv-bot-modal-backdrop, .tv-mob-sheet-backdrop')) return

      if (e.altKey && !e.ctrlKey && !e.metaKey) {
        const k = e.key.toLowerCase()
        if (k === 'h') {
          e.preventDefault()
          handleSelectOverlayRef.current?.('horizontalStraightLine')
          return
        }
        if (k === 't') {
          e.preventDefault()
          handleSelectOverlayRef.current?.('rayLine')
          return
        }
        if (k === 'f') {
          e.preventDefault()
          handleSelectOverlayRef.current?.('fibonacciLine')
          return
        }
        if (k === 'v') {
          e.preventDefault()
          handleSelectOverlayRef.current?.('verticalStraightLine')
          return
        }
        if (k === 'c') {
          e.preventDefault()
          handleSelectOverlayRef.current?.('crossLine')
          return
        }
        if (k === 'm') {
          e.preventDefault()
          handleSelectOverlayRef.current?.('datePriceRange')
          return
        }
        if (k === 'a') {
          e.preventDefault()
          setIsAlertsOpen(true)
          return
        }
        if (k === 's') {
          e.preventDefault()
          setIsScreenerOpen(true)
          return
        }
      }
      // Spacebar -> Next watchlist symbol (skip when a button/link has focus or during Bar Replay)
      if (e.code === 'Space' && !e.ctrlKey && !e.metaKey && !e.altKey && watchlistSymbols.length > 0) {
        if (tag === 'BUTTON' || tag === 'A' || replayActiveRef.current) return
        e.preventDefault()
        const idx = watchlistSymbols.findIndex((s) => s.toUpperCase() === (activeSymbol || '').toUpperCase())
        const nextSym = watchlistSymbols[(idx + 1 + watchlistSymbols.length) % watchlistSymbols.length]
        if (nextSym) handleSelectSymbolRef.current?.(nextSym)
        return
      }
      // Typing plain letter A-Z opens Symbol Search immediately (TradingView style!)
      if (!e.ctrlKey && !e.metaKey && !e.altKey && /^[a-zA-Z]$/.test(e.key)) {
        e.preventDefault()
        setSymbolSearchInitialQuery(e.key.toUpperCase())
        setSymbolModalMode('chart')
        setIsSymbolModalOpen(true)
      }
    }
    window.addEventListener('keydown', onGlobalKey)
    return () => window.removeEventListener('keydown', onGlobalKey)
  }, [activeSymbol, watchlistSymbols])

  const activeAlertsCount = alerts.filter((a) => a.active && !a.triggeredAt).length

  const effectiveLatestBar = useMemo(() => {
    if (replayActive && replayFullBars.length > 0 && replayFullBars[replayIdx]) {
      const cur = replayFullBars[replayIdx]
      const prev = replayIdx > 0 ? replayFullBars[replayIdx - 1] : null
      const ref = prev ? prev.close : cur.open
      const diff = cur.close - ref
      const pct = ref ? (diff / ref) * 100 : 0
      return {
        symbol: activeSymbol,
        ...cur,
        ref_price: ref,
        change: diff,
        pct_change: pct,
        isReplay: true,
      }
    }
    return latestBar
  }, [replayActive, replayFullBars, replayIdx, activeSymbol, latestBar])

  const handleToggleWatchlistSymbol = useCallback((sym, action) => {
    if (watchlistToggleRef.current) {
      watchlistToggleRef.current(sym, action)
      return
    }
    try {
      const raw = localStorage.getItem('vn_stock_watchlist')
      const list = raw ? JSON.parse(raw) : []
      const ticker = String(sym || '').trim().toUpperCase()
      if (!ticker) return
      const exists = list.some((s) => String(s).toUpperCase() === ticker)
      const next =
        action === 'add'
          ? (exists ? list : [ticker, ...list])
          : action === 'remove'
          ? list.filter((s) => String(s).toUpperCase() !== ticker)
          : (exists ? list.filter((s) => String(s).toUpperCase() !== ticker) : [ticker, ...list])
      localStorage.setItem('vn_stock_watchlist', JSON.stringify(next))
      setWatchlistSymbols(next)
      if (isCloudEnabled()) {
        let flags = {}
        try {
          const rawF = localStorage.getItem('vn_watchlist_flags')
          if (rawF) flags = JSON.parse(rawF) || {}
        } catch {}
        broadcastWatchlistSync(next, flags)
        syncWatchlistCloud(next, flags)
      }
    } catch {}
  }, [])

  const handleMobileSelectSymbol = useCallback(
    (sym) => {
      handleSelectSymbol(sym)
      if (isMobile) setMobileTab('chart')
    },
    [handleSelectSymbol, isMobile]
  )

  const handleMobileOpenFromScreener = useCallback(
    async (payload) => {
      await handleOpenFromScreener(payload)
      if (isMobile) setMobileTab('chart')
    },
    [handleOpenFromScreener, isMobile]
  )

  return (
    <div
      className={`tv-app-root ${isMobile ? 'is-mobile' : ''} ${effectiveLandscape ? 'is-landscape-phone' : ''} ${cssLandscape ? 'is-css-landscape' : ''} ${mobileFocusMode ? 'is-focus-mode' : ''}`}
    >
      {/* Top Header: Desktop TradingView Header OR Mobile Compact Chart Top Bar */}
      {!isMobile ? (
        <TradingViewHeader
          activeSymbol={activeSymbol}
          activePeriod={activePeriod}
          onPeriodChange={handlePeriodChange}
          chartType={chartType}
          onChartTypeChange={handleChartTypeChange}
          theme={theme}
          onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
          onOpenSymbolSearch={() => {
            setSymbolSearchInitialQuery('')
            setSymbolModalMode('chart')
            setIsSymbolModalOpen(true)
          }}
          onOpenIndicators={() => setIsIndicatorsModalOpen(true)}
          activeIndicatorsCount={activeIndicators.length}
          onApplyPreset={handleApplyPreset}
          showWatchlist={showWatchlist}
          onToggleWatchlist={() => {
            setShowWatchlist((s) => {
              const next = !s
              localStorage.setItem(STORAGE_KEYS.SHOW_WATCHLIST, String(next))
              return next
            })
          }}
          showBacktest={showBacktest}
          onToggleBacktest={() => setShowBacktest((s) => !s)}
          onOpenBotWorkspace={() => setShowBotWorkspace(true)}
          onScreenshot={handleScreenshot}
          drawingsCount={drawingsCount}
          cloudSyncStatus={cloudSyncStatus}
          onOpenCloudSync={() => setIsCloudSyncModalOpen(true)}
          onOpenScreener={() => setIsScreenerOpen(true)}
          onOpenAlerts={() => setIsAlertsOpen(true)}
          activeAlertsCount={activeAlertsCount}
          isReplayActive={replayActive}
          onToggleReplay={handleToggleReplay}
          chartLayout={chartLayout}
          onChangeChartLayout={setChartLayout}
        />
      ) : (
        mobileTab === 'chart' && !mobileFocusMode && (
          <MobileChartTopBar
            activeSymbol={activeSymbol}
            latestBar={effectiveLatestBar}
            onOpenSymbolSearch={() => {
              setSymbolSearchInitialQuery('')
              setSymbolModalMode('chart')
              setIsSymbolModalOpen(true)
            }}
            onOpenAlerts={() => setIsAlertsOpen(true)}
            activeAlertsCount={activeAlertsCount}
            isLandscapePhone={isLandscapePhone}
            isRotatedLandscape={effectiveLandscape}
            onToggleLandscape={handleToggleLandscape}
            isFocusMode={mobileFocusMode}
            onToggleFocusMode={() => setMobileFocusMode((f) => !f)}
            onBackToTabs={() => {
              if (cssLandscape || nativeLandscapeLockedRef.current) {
                handleToggleLandscape()
              }
              setMobileTab('watchlist')
            }}
          />
        )
      )}

      {/* Alert Toast Notifications */}
      {alertToasts.length > 0 && (
        <div className="tv-alert-toast-stack">
          {alertToasts.map((t) => (
            <div key={t.id} className="tv-alert-toast" onClick={() => handleMobileSelectSymbol(t.symbol)}>
              <span className="tv-alert-toast-dot" />
              <span>{t.msg}</span>
            </div>
          ))}
        </div>
      )}

      {/* Main Workspace */}
      <div className="tv-main-workspace">
        {/* Left Drawing Toolbar (Desktop only; Mobile uses bottom Drawing Sheet) */}
        {!isMobile && (
          <DrawingToolbar
            activeTool={activeDrawingTool}
            onSelectTool={setActiveDrawingTool}
            onSelectOverlay={handleSelectOverlay}
            onClearOverlays={handleClearOverlays}
            onZoomChart={handleChartZoom}
            favorites={favorites}
            onToggleFavorite={handleToggleFavorite}
            showFavoriteToolbar={showFavoriteToolbar}
            onToggleFavoriteToolbar={handleToggleFavoriteToolbar}
            magnetMode={magnetMode}
            onToggleMagnetMode={handleToggleMagnetMode}
            onSetMagnetMode={handleSetMagnetMode}
            isContinuousDrawing={isContinuousDrawing}
            onToggleContinuousDrawing={handleToggleContinuousDrawing}
            isDrawingsLocked={isDrawingsLocked}
            onToggleLockDrawings={handleToggleLockDrawings}
            isDrawingsHidden={isDrawingsHidden}
            onToggleHideDrawings={handleToggleHideDrawings}
          />
        )}

        {/* Center: Chart Workspace (Kept mounted on Mobile for instant 0ms tab switching!) */}
        <div
          className="tv-chart-viewport"
          style={isMobile && mobileTab !== 'chart' ? { display: 'none' } : undefined}
        >
          <div className={`tv-multi-grid layout-${isMobile ? '1' : chartLayout}`}>
            <div className="tv-primary-chart-slot">
              {/* Floating Starred Favorites Toolbar (Desktop only) */}
              {!isMobile && (
                <FloatingFavoriteToolbar
                  activeTool={activeDrawingTool}
                  onSelectTool={setActiveDrawingTool}
                  onSelectOverlay={handleSelectOverlay}
                  favorites={favorites}
                  onToggleFavorite={handleToggleFavorite}
                  isOpen={showFavoriteToolbar}
                  onClose={() => handleSetFavoriteToolbarVisible(false)}
                  allToolsMap={ALL_DRAWING_TOOLS_MAP}
                />
              )}

              {/* Top Realtime Market & Live Ticking Clock Bar (Desktop only; Mobile shows price in TopBar) */}
              {!isMobile && (
                <RealtimeMarketBar
                  activeSymbol={activeSymbol}
                  activePeriod={activePeriod}
                  latestBar={effectiveLatestBar}
                />
              )}

              {/* Active indicators legend (Mobile: Quick Hide All + Dropdown + Per-Sub-Pane Eye/Gear/X!) */}
              <ActiveIndicatorsBar
                activeIndicators={activeIndicators}
                onRemoveIndicator={handleRemoveIndicator}
                onToggleVisibility={handleToggleVisibility}
                onToggleAllVisibility={handleToggleAllIndicatorsVisibility}
                hiddenIndicators={hiddenIndicators}
                onOpenSettings={(ind) => setSettingsIndicator(ind)}
                chartInstance={chartInstanceRef.current}
                latestBar={effectiveLatestBar}
                settingsUpdateTick={settingsUpdateTick}
                isMobile={isMobile}
                isDrawingsHidden={isDrawingsHidden}
                onToggleHideDrawings={handleToggleHideDrawings}
                drawingsCount={drawingsCount}
              />

              {/* Floating Restore Controls in Mobile Focus Mode (when top/bottom bars are hidden) */}
              {isMobile && mobileTab === 'chart' && mobileFocusMode && (
                <div className="tv-mob-focus-float">
                  <button
                    type="button"
                    className="tv-mob-focus-btn"
                    onClick={() => setMobileFocusMode(false)}
                    title="Hiện lại thanh công cụ"
                  >
                    Hiện thanh
                  </button>
                  <button
                    type="button"
                    className={`tv-mob-focus-btn ${effectiveLandscape ? 'active' : ''}`}
                    onClick={handleToggleLandscape}
                    title={effectiveLandscape ? 'Xoay dọc' : 'Xoay ngang'}
                  >
                    {effectiveLandscape ? 'Xoay dọc' : 'Xoay ngang'}
                  </button>
                </div>
              )}

              {/* Selected Overlay Toolbar (Mini popup with delete button) */}
              <SelectedOverlayToolbar
                selectedOverlay={selectedOverlay}
                onDeleteOverlay={handleDeleteOverlay}
                onUpdateStyle={handleUpdateOverlayStyle}
                onToggleLock={handleToggleOverlayLock}
                allToolsMap={ALL_DRAWING_TOOLS_MAP}
              />

              {/* Active Screener Trade Setup HUD Banner + Prev/Next Result Navigator */}
              {activeScreenerSetup?.trade_setup &&
                activeScreenerSetup.symbol.toUpperCase() === String(activeSymbol || '').toUpperCase() && (
                  <div className="tv-setup-hud-banner">
                    {Array.isArray(activeScreenerSetup.scanResults) && activeScreenerSetup.scanResults.length > 1 && (
                      <div className="tv-setup-hud-nav">
                        <button
                          type="button"
                          className="tv-setup-nav-btn"
                          onClick={() => handleStepScreenerResult(-1)}
                          title="Xem mã trước trong danh sách lọc"
                        >
                          ◀
                        </button>
                        <span className="tv-setup-nav-idx">
                          {(activeScreenerSetup.scanIndex ?? 0) + 1}/{activeScreenerSetup.scanResults.length}
                        </span>
                        <button
                          type="button"
                          className="tv-setup-nav-btn"
                          onClick={() => handleStepScreenerResult(1)}
                          title="Xem mã tiếp theo trong danh sách lọc (không cần lọc lại)"
                        >
                          ▶
                        </button>
                      </div>
                    )}
                    {(() => {
                      const ts = activeScreenerSetup.trade_setup
                      const isDangerBanner = ts.side === 'SHORT' || ts.status === 'SELL_ZONE'
                      const slNum = Number(ts.sl_pct)
                      const slDiff = ts.side === 'SHORT' ? slNum : -slNum
                      const slPctStr = Number.isFinite(slNum)
                        ? ` (${slDiff >= 0 ? '+' : ''}${Number(slDiff.toFixed(2))}%)`
                        : ''
                      const tp1Num = Number(ts.tp1_pct)
                      const tp1PctStr = Number.isFinite(tp1Num)
                        ? ` (${tp1Num >= 0 ? '+' : ''}${Number(tp1Num.toFixed(2))}%)`
                        : ''
                      const rrNum = Number(ts.rr_tp2)
                      const rrStr = Number.isFinite(rrNum) && rrNum > 0 ? ` (1:${Number(rrNum.toFixed(2))})` : ''
                      return (
                        <>
                          <span
                            className={`tv-setup-hud-status ${ts.status === 'BUY_ZONE' ? 'buy' : 'wait'}`}
                            style={
                              isDangerBanner
                                ? { background: 'rgba(242,54,69,0.2)', color: '#fb7185', borderColor: 'rgba(242,54,69,0.5)' }
                                : undefined
                            }
                          >
                            {ts.status_label}
                          </span>
                          <span className="tv-setup-hud-strat" title={ts.note}>
                            {activeScreenerSetup.strategyLabel}
                          </span>
                          <span className="tv-setup-hud-kv entry">
                            {ts.side === 'SHORT' ? 'SHORT:' : 'MUA:'}{' '}
                            <strong>{formatMarketPrice(ts.entry_low, activeSymbol)}–{formatMarketPrice(ts.entry_high, activeSymbol)}</strong>
                          </span>
                          <span className="tv-setup-hud-kv sl">
                            SL: <strong>{formatMarketPrice(ts.stop_loss, activeSymbol)}</strong>{slPctStr}
                          </span>
                          <span className="tv-setup-hud-kv tp">
                            TP1: <strong>{formatMarketPrice(ts.tp1, activeSymbol)}</strong>{tp1PctStr}
                          </span>
                          <span className="tv-setup-hud-kv tp">
                            TP2: <strong>{formatMarketPrice(ts.tp2, activeSymbol)}</strong>{rrStr}
                          </span>
                        </>
                      )
                    })()}
                    <button
                      type="button"
                      className="tv-setup-hud-list"
                      onClick={() => (isMobile ? setMobileTab('screener') : setIsScreenerOpen(true))}
                      title="Mở lại danh sách kết quả lọc (vẫn giữ nguyên, không cần quét lại)"
                    >
                      ☰ Danh sách
                    </button>
                    <button
                      type="button"
                      className="tv-setup-hud-close"
                      onClick={clearScreenerSetupOverlay}
                      title="Ẩn các đường điểm mua / SL / TP trên biểu đồ"
                    >
                      ✕ Ẩn
                    </button>
                  </div>
                )}

              {/* Active Drawing Tool Live Hint Pill (TradingView-style non-intrusive guidance) */}
              {activeDrawingTool &&
                !['crosshair', 'dot', 'arrowCursor'].includes(activeDrawingTool) && (
                  <div className="tv-draw-hint-pill">
                    <span className="tv-draw-hint-dot" />
                    <strong>{ALL_DRAWING_TOOLS_MAP[activeDrawingTool]?.name || activeDrawingTool}:</strong>
                    <span>
                      {[
                        'horizontalStraightLine',
                        'horizontalRayLine',
                        'verticalStraightLine',
                        'crossLine',
                        'priceLine',
                        'simpleAnnotation',
                        'priceNote',
                        'priceLabel',
                        'flagMark',
                        'signpost',
                        'arrowMarkerUp',
                        'arrowMarkerDown',
                        'anchoredVWAP',
                      ].includes(activeDrawingTool)
                        ? 'Nhấn 1 điểm trên biểu đồ để đặt'
                        : ['brush', 'highlighter'].includes(activeDrawingTool)
                        ? 'Nhấn từng điểm để vẽ nét · Nhấn đúp để kết thúc'
                        : [
                            'fibExtension',
                            'fibChannel',
                            'priceChannelLine',
                            'triangle',
                            'arc',
                            'trendBasedFibTime',
                          ].includes(activeDrawingTool)
                        ? 'Nhấn điểm 1 → kéo điểm 2 → nhấn điểm 3 để hoàn tất'
                        : [
                            'headAndShoulders',
                            'elliottImpulse',
                            'elliottCorrection',
                            'abcdPattern',
                            'xabcdPattern',
                            'cypherPattern',
                            'trianglePattern',
                            'elliottTriangle',
                            'elliottDoubleCombo',
                            'threeDrives',
                          ].includes(activeDrawingTool)
                        ? 'Nhấn từng đỉnh/đáy (đường dẫn hiện trực tiếp khi kéo)'
                        : 'Nhấn điểm đầu → di chuyển kéo đường → nhấn điểm cuối'}
                    </span>
                    <button
                      type="button"
                      className="tv-draw-hint-cancel"
                      onClick={() => cancelCurrentDrawing()}
                      title="Hủy công cụ vẽ (Esc)"
                    >
                      Esc · Hủy
                    </button>
                  </div>
                )}

              {/* Top Seamless Loading Bar */}
              {isChartLoading && <div className="tv-chart-top-loader" />}

              {/* KlineCharts Mount Element */}
              <div ref={chartElRef} className="tv-klinechart-dom" />

              {/* TradingView Floating Auto-Scale (Auto-Fit) Button */}
              <button
                className="tv-auto-scale-btn"
                title="Tự động căn chỉnh thang đo giá (Auto Scale) - Phím tắt: Double-click vào biểu đồ"
                onClick={() => resetChartScale(chartInstanceRef.current, true)}
              >
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7" />
                </svg>
                <span>Auto</span>
              </button>

              {/* Bar Replay Floating Toolbar */}
              {replayActive && (
                <Suspense fallback={null}>
                  <BarReplayToolbar
                    symbol={activeSymbol}
                    currentIndex={replayIdx}
                    totalBars={replayFullBars.length}
                    currentBar={replayFullBars[replayIdx]}
                    isPlaying={replayPlaying}
                    speedMs={replaySpeedMs}
                    onTogglePlay={() => setReplayPlaying((p) => !p)}
                    onStepForward={handleReplayStepForward}
                    onStepBack={handleReplayStepBack}
                    onSeekIndex={handleReplaySeek}
                    onChangeSpeed={setReplaySpeedMs}
                    onExit={handleToggleReplay}
                    paperPos={paperPos}
                    paperRealizedPct={paperRealizedPct}
                    onPaperBuy={handlePaperBuy}
                    onPaperSell={handlePaperSell}
                  />
                </Suspense>
              )}
            </div>

            {/* Secondary Multi-Chart Panes (2v, 2h, 4 — desktop only) */}
            {!isMobile && chartLayout !== '1' && (
              <Suspense fallback={null}>
                <SecondaryChartPane
                  paneId="pane_2"
                  mainSymbol={activeSymbol}
                  defaultPeriodText="1h"
                  theme={theme}
                  chartType={chartType}
                />
                {chartLayout === '4' && (
                  <>
                    <SecondaryChartPane
                      paneId="pane_3"
                      mainSymbol={activeSymbol}
                      defaultPeriodText="4h"
                      theme={theme}
                      chartType={chartType}
                    />
                    <SecondaryChartPane
                      paneId="pane_4"
                      mainSymbol={activeSymbol}
                      defaultPeriodText="1W"
                      theme={theme}
                      chartType={chartType}
                    />
                  </>
                )}
              </Suspense>
            )}
          </div>

          {/* Mobile Chart Bottom Action Strip (TradingView Mobile style) */}
          {isMobile && mobileTab === 'chart' && !mobileFocusMode && (
            <MobileChartActionStrip
              activePeriod={activePeriod}
              onPeriodChange={handlePeriodChange}
              activeIndicatorsCount={activeIndicators.length}
              onOpenIndicators={() => setIsIndicatorsModalOpen(true)}
              onOpenDrawingSheet={() => setIsMobileDrawingOpen(true)}
              activeDrawingTool={activeDrawingTool}
              magnetMode={magnetMode}
              onToggleMagnetMode={handleToggleMagnetMode}
              chartType={chartType}
              onChartTypeChange={handleChartTypeChange}
              theme={theme}
              onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
              isReplayActive={replayActive}
              onToggleReplay={handleToggleReplay}
              onScreenshot={handleScreenshot}
              onClearOverlays={handleClearOverlays}
              onOpenCloudSync={() => setIsCloudSyncModalOpen(true)}
              onAutoScale={() => resetChartScale(chartInstanceRef.current, true)}
              drawingsCount={drawingsCount}
              isRotatedLandscape={effectiveLandscape}
              onToggleLandscape={handleToggleLandscape}
              isFocusMode={mobileFocusMode}
              onToggleFocusMode={() => setMobileFocusMode((f) => !f)}
              allIndicatorsHidden={
                activeIndicators.length > 0 &&
                activeIndicators.every((i) => hiddenIndicators.includes(i.name))
              }
              onToggleAllIndicators={handleToggleAllIndicatorsVisibility}
              isDrawingsHidden={isDrawingsHidden}
              onToggleHideDrawings={handleToggleHideDrawings}
            />
          )}

          {/* Bottom Dock: Backtest Strategy Tester (Desktop Dock only; Mobile uses dedicated Tab 4) */}
          {!isMobile && showBacktest && (
            <Suspense fallback={null}>
              <BottomBacktestDock
                activeSymbol={activeSymbol}
                isOpen={showBacktest}
                onClose={() => setShowBacktest(false)}
                activeIndicators={activeIndicators}
                showChartMarkers={showBacktestMarkers}
                onToggleChartMarkers={handleToggleBacktestMarkers}
              />
            </Suspense>
          )}
        </div>

        {/* Mobile Tab 1: Fullscreen Watchlist */}
        {isMobile && mobileTab === 'watchlist' && (
          <div className="tv-mob-tab-page">
            <TradingViewWatchlist
              activeSymbol={activeSymbol}
              activePeriod={activePeriod}
              onSelectSymbol={handleMobileSelectSymbol}
              onClose={() => setMobileTab('chart')}
              latestBar={latestBar}
              onOpenAddSymbolModal={() => {
                setSymbolSearchInitialQuery('')
                setSymbolModalMode('watchlist')
                setIsSymbolModalOpen(true)
              }}
              onSymbolsChange={setWatchlistSymbols}
              onQuotesUpdate={triggerAlertEvaluation}
              toggleSymbolRef={watchlistToggleRef}
              embeddedMobile
            />
          </div>
        )}

        {/* Mobile Tab 3: Fullscreen Multi-Market Screener */}
        {isMobile && mobileTab === 'screener' && (
          <div className="tv-mob-tab-page">
            <Suspense fallback={<div className="tv-scr-empty">Đang tải Bộ lọc...</div>}>
              <ScreenerModal
                isOpen
                embeddedMobile
                onClose={() => setMobileTab('chart')}
                watchlistSymbols={watchlistSymbols}
                activeChartIndicators={activeIndicators}
                onSelectSymbol={handleMobileSelectSymbol}
                onApplyTradeSetup={handleMobileOpenFromScreener}
                onToggleWatchlist={handleToggleWatchlistSymbol}
              />
            </Suspense>
          </div>
        )}

        {/* Mobile Tab 4: Fullscreen Backtest Strategy Tester */}
        {isMobile && mobileTab === 'backtest' && (
          <div className="tv-mob-tab-page">
            <Suspense fallback={<div className="tv-scr-empty">Đang tải Backtest...</div>}>
              <BottomBacktestDock
                activeSymbol={activeSymbol}
                isOpen
                embeddedMobile
                onClose={() => setMobileTab('chart')}
                activeIndicators={activeIndicators}
                showChartMarkers={showBacktestMarkers}
                onToggleChartMarkers={(trades, sym, enable) => {
                  handleToggleBacktestMarkers(trades, sym, enable)
                  if (enable) setMobileTab('chart')
                }}
              />
            </Suspense>
          </div>
        )}

        {/* Mobile Tab 5: More / Alerts / Cloud / PWA Install */}
        {isMobile && mobileTab === 'more' && (
          <div className="tv-mob-tab-page">
            <MobileMoreTab
              activeSymbol={activeSymbol}
              activeAlertsCount={activeAlertsCount}
              drawingsCount={drawingsCount}
              activeIndicatorsCount={activeIndicators.length}
              cloudSyncStatus={cloudSyncStatus}
              theme={theme}
              onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
              onOpenAlerts={() => setIsAlertsOpen(true)}
              onOpenBotWorkspace={() => setShowBotWorkspace(true)}
              onOpenCloudSync={() => setIsCloudSyncModalOpen(true)}
              onOpenIndicators={() => setIsIndicatorsModalOpen(true)}
              onToggleReplay={handleToggleReplay}
              isReplayActive={replayActive}
              onScreenshot={handleScreenshot}
              onClearOverlays={handleClearOverlays}
              onGoToChart={() => setMobileTab('chart')}
              isStandalone={isStandalone}
              isIOS={isIOS}
              canInstallPwa={Boolean(deferredInstallPrompt)}
              onInstallPwa={handleInstallPwa}
              hasUpdate={appUpdater.hasUpdate}
              currentBuildId={appUpdater.currentBuildId}
              isCheckingUpdate={appUpdater.isChecking}
              isUpdatingApp={appUpdater.isUpdating}
              updateCheckMessage={appUpdater.checkMessage}
              onCheckForUpdate={appUpdater.checkForUpdate}
              onApplyUpdate={appUpdater.applyUpdate}
            />
          </div>
        )}

        {/* Right Sidebar: Watchlist (Desktop only) */}
        {!isMobile && showWatchlist && (
          <TradingViewWatchlist
            activeSymbol={activeSymbol}
            activePeriod={activePeriod}
            onSelectSymbol={handleSelectSymbol}
            onClose={() => {
              setShowWatchlist(false)
              localStorage.setItem(STORAGE_KEYS.SHOW_WATCHLIST, 'false')
            }}
            latestBar={latestBar}
            onOpenAddSymbolModal={() => {
              setSymbolSearchInitialQuery('')
              setSymbolModalMode('watchlist')
              setIsSymbolModalOpen(true)
            }}
            onSymbolsChange={setWatchlistSymbols}
            onQuotesUpdate={triggerAlertEvaluation}
            toggleSymbolRef={watchlistToggleRef}
          />
        )}
      </div>

      {/* Mobile Bottom 5-Tab Navigation Bar (Auto-hidden only on Chart tab in Landscape or Focus Mode!) */}
      {isMobile && !(mobileTab === 'chart' && (effectiveLandscape || mobileFocusMode)) && (
        <MobileBottomNav
          activeTab={mobileTab}
          onSelectTab={setMobileTab}
          alertsCount={activeAlertsCount}
          watchlistCount={watchlistSymbols.length}
          hasUpdate={appUpdater.hasUpdate}
        />
      )}

      {/* Over-The-Air (OTA) App Update Floating Banner (1-tap update without reinstalling!) */}
      <AppUpdateBanner
        isOpen={appUpdater.showBanner && !(isMobile && mobileTab === 'more')}
        isUpdating={appUpdater.isUpdating}
        onUpdate={appUpdater.applyUpdate}
        onDismiss={appUpdater.dismissUpdate}
        isMobile={isMobile}
      />

      {/* Mobile Drawing Tools Bottom Sheet */}
      {isMobile && (
        <MobileDrawingSheet
          isOpen={isMobileDrawingOpen}
          onClose={() => setIsMobileDrawingOpen(false)}
          activeTool={activeDrawingTool}
          onSelectOverlay={handleSelectOverlay}
          favorites={favorites}
          onToggleFavorite={handleToggleFavorite}
          magnetMode={magnetMode}
          onToggleMagnetMode={handleToggleMagnetMode}
          isContinuousDrawing={isContinuousDrawing}
          onToggleContinuousDrawing={handleToggleContinuousDrawing}
          isDrawingsLocked={isDrawingsLocked}
          onToggleLockDrawings={handleToggleLockDrawings}
          isDrawingsHidden={isDrawingsHidden}
          onToggleHideDrawings={handleToggleHideDrawings}
          onClearOverlays={handleClearOverlays}
        />
      )}

      {/* Lazy-Loaded Modals */}
      <Suspense fallback={null}>
        {isSymbolModalOpen && (
          <SymbolSearchModal
            isOpen={isSymbolModalOpen}
            onClose={() => {
              setIsSymbolModalOpen(false)
              setSymbolSearchInitialQuery('')
            }}
            onSelect={handleMobileSelectSymbol}
            currentSymbol={activeSymbol}
            mode={symbolModalMode}
            initialQuery={symbolSearchInitialQuery}
            watchlistSymbols={watchlistSymbols}
            onToggleWatchlist={handleToggleWatchlistSymbol}
          />
        )}

        {isIndicatorsModalOpen && (
          <IndicatorsModal
            isOpen={isIndicatorsModalOpen}
            onClose={() => setIsIndicatorsModalOpen(false)}
            activeIndicators={activeIndicators}
            onToggleIndicator={handleToggleIndicator}
          />
        )}

        {Boolean(settingsIndicator) && (
          <IndicatorSettingsModal
            isOpen={Boolean(settingsIndicator)}
            onClose={() => setSettingsIndicator(null)}
            indicator={settingsIndicator}
            chartInstance={chartInstanceRef.current}
            onApplySettings={() => {
              setSettingsUpdateTick((t) => t + 1)
              persistActiveIndicators(activeIndicators, hiddenIndicators)
            }}
          />
        )}

        {isCloudSyncModalOpen && (
          <CloudSyncModal
            isOpen={isCloudSyncModalOpen}
            onClose={() => setIsCloudSyncModalOpen(false)}
            activeSymbol={activeSymbol}
            drawingsCount={drawingsCount}
            activeIndicatorsCount={activeIndicators.length}
            onForceSync={() => {
              restoreDrawingsForSymbol(activeSymbolRef.current)
            }}
          />
        )}

        {!isMobile && isScreenerOpen && (
          <ScreenerModal
            isOpen={isScreenerOpen}
            onClose={() => setIsScreenerOpen(false)}
            watchlistSymbols={watchlistSymbols}
            activeChartIndicators={activeIndicators}
            onSelectSymbol={handleSelectSymbol}
            onApplyTradeSetup={handleOpenFromScreener}
            onToggleWatchlist={handleToggleWatchlistSymbol}
          />
        )}

        {isAlertsOpen && (
          <AlertsModal
            isOpen={isAlertsOpen}
            onClose={() => setIsAlertsOpen(false)}
            activeSymbol={activeSymbol}
            currentPrice={latestBar?.close}
            alerts={alerts}
            onAddAlert={handleAddAlert}
            onDeleteAlert={handleDeleteAlert}
            onResetAlert={handleResetAlert}
          />
        )}

        {showBotWorkspace && (
          <BotWorkspace
            isOpen={showBotWorkspace}
            onClose={() => setShowBotWorkspace(false)}
            isMobile={isMobile}
            onApplyTradeSetup={isMobile ? handleMobileOpenFromScreener : handleOpenFromScreener}
            onOpenChartSymbol={async (sym, tf) => {
              const raw = String(tf || '4h').trim()
              const digits = parseInt(raw.replace(/\D/g, ''), 10) || 1
              const low = raw.toLowerCase()
              let nextPeriod = { multiplier: 1, timespan: 'day', text: '1D' }
              if (raw.endsWith('M') && !raw.endsWith('min')) nextPeriod = { multiplier: digits, timespan: 'month', text: `${digits}M` }
              else if (low.endsWith('h')) nextPeriod = { multiplier: digits, timespan: 'hour', text: `${digits}h` }
              else if (low.endsWith('m')) nextPeriod = { multiplier: digits, timespan: 'minute', text: `${digits}m` }
              else if (low.endsWith('w')) nextPeriod = { multiplier: digits, timespan: 'week', text: `${digits}W` }
              else if (low.endsWith('d')) nextPeriod = { multiplier: digits, timespan: 'day', text: `${digits}D` }
              if (isMobile) setMobileTab('chart')
              if (activePeriodRef.current?.text !== nextPeriod.text) {
                await handlePeriodChange(nextPeriod)
              }
              await handleSelectSymbol(String(sym).toUpperCase())
            }}
          />
        )}
      </Suspense>
    </div>
  )
}
