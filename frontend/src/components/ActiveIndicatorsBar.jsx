import React, { useState, useEffect, useCallback, useMemo, useRef } from 'react'
import { Eye, EyeOff, X, Settings2, ChevronDown, ChevronUp } from 'lucide-react'

// Friendly indicator names matching TradingView in Vietnam
const INDICATOR_TITLES = {
  VOL: 'Khối lượng',
  MA: 'MA',
  EMA: 'EMA',
  BOLL: 'Bollinger Bands',
  MACD: 'MACD',
  RSI: 'RSI',
  KDJ: 'KDJ',
  ICHIMOKU: 'Mây Ichimoku',
  VWAP: 'VWAP',
  SUPERTREND: 'SuperTrend',
  WEIS_WAVE: 'Weis Wave',
  CM_MACD_MTF: 'CM MACD MTF',
  SQUEEZE_MOMENTUM: 'Squeeze Momentum',
  WAVETREND: 'WaveTrend',
  ADX_DI: 'ADX / DI',
  MFI: 'MFI',
  SAR: 'SAR',
  BBI: 'BBI',
  ATR: 'ATR',
  OBV: 'OBV',
  VOLUME_PROFILE: 'Volume Profile',
  STOCH_RSI: 'StochRSI',
  WILLIAMS_VIX_FIX: 'CM VixFix',
  STC: 'Schaff Trend Cycle',
  CMF: 'Chaikin Money Flow',
  TSI: 'True Strength Index',
  UO: 'Ultimate Osc',
  ELDER_RAY: 'Elder-Ray',
  CMO: 'CMO',
  FORCE_INDEX: 'Force Index',
  CHOP: 'Choppiness Index',
  VORTEX: 'Vortex',
  RVI: 'RVI',
  CCI: 'CCI',
  WR: 'Williams %R',
  AO: 'Awesome Osc',
  ROC: 'ROC',
  TRIX: 'TRIX',
  HULL_SUITE: 'Hull Suite',
  UT_BOT: 'UT Bot',
  HALF_TREND: 'HalfTrend',
  ALPHA_TREND: 'AlphaTrend',
  KELTNER: 'Keltner Ch.',
  DONCHIAN: 'Donchian Ch.',
  SSL_CHANNEL: 'SSL Channel',
  TEMA: 'TEMA',
  DEMA: 'DEMA',
  ZLMA: 'ZLMA',
  MCGINLEY: 'McGinley',
  ALLIGATOR: 'Alligator',
  QQE_MOD: 'QQE Mod',
  WAE: 'Waddah Attar',
  FISHER: 'Fisher',
  COPPOCK: 'Coppock',
  CHAIKIN_OSC: 'Chaikin Osc',
  KVO: 'Klinger Vol',
  PPO: 'PPO',
  DPO: 'DPO',
  AROON: 'Aroon',
  BOP: 'Balance Power',
  MASS_INDEX: 'Mass Index',
  EOM: 'Ease of Move',
  CONNORS_RSI: 'Connors RSI',
  SMI: 'Stoch Mom (SMI)',
  RMI: 'RMI',
  AC_OSC: 'Accelerator (AC)',
  PMO: 'DecisionPt PMO',
  LINREG_SLOPE: 'LinReg Slope',
  ZSCORE: 'Z-Score',
  AD_LINE: 'A/D Line',
}

function getIndicatorTitle(name) {
  return INDICATOR_TITLES[name] || name
}

function formatBigVal(num) {
  if (num == null || isNaN(num)) return null
  const abs = Math.abs(num)
  if (abs >= 1e9) return (num / 1e9).toFixed(2) + 'B'
  if (abs >= 1e6) return (num / 1e6).toFixed(2) + 'M'
  if (abs >= 1e3) return (num / 1e3).toFixed(1) + 'K'
  if (Number.isInteger(num)) return String(num)
  return num.toFixed(2)
}

function formatNumber(num, precision = 2) {
  if (num == null || isNaN(num)) return null
  return Number(num).toFixed(precision)
}

// Single Indicator Legend Row Item (TradingView muted/chìm style)
function IndicatorLegendRow({
  indicator,
  isHidden,
  onOpenSettings,
  onToggleVisibility,
  onRemoveIndicator,
  chartInstance,
  crosshairData,
  latestBar,
  settingsUpdateTick = 0,
}) {
  const pid = indicator.paneId || 'candle_pane'
  const indInstance = chartInstance?.getIndicatorByPaneId?.(pid, indicator.name)
  let paramLabel = ''
  if (indInstance?.calcParams && indInstance.calcParams.length > 0) {
    paramLabel = `${indInstance.calcParams.join(', ')}`
  }

  const title = getIndicatorTitle(indicator.name)

  // Compute live values
  const values = useMemo(() => {
    if (isHidden || !chartInstance || !indInstance) return []

    try {
      // 1. Special formatting for Volume (VOL)
      if (indicator.name === 'VOL') {
        const bar = crosshairData?.kLineData || latestBar
        const volVal = bar?.volume
        const isUp = bar ? (bar.close >= bar.open) : true
        const volFormatted = formatBigVal(volVal)

        const vals = []
        if (volFormatted) {
          vals.push({
            title: '',
            value: volFormatted,
            color: isUp ? '#089981' : '#f23645',
          })
        }

        const res = indInstance.result
        if (res && res.length > 0) {
          const idx = typeof crosshairData?.dataIndex === 'number' && crosshairData.dataIndex >= 0
            ? crosshairData.dataIndex
            : (res.length - 1)
          const row = res[idx]
          if (row && row.ma1 != null) {
            vals.push({
              title: 'MA: ',
              value: formatBigVal(row.ma1),
              color: '#f59e0b',
            })
          }
        }
        return vals
      }

      // 2. Generic indicators (MA, EMA, MACD, RSI, BOLL, etc.)
      const res = indInstance.result
      if (!res || res.length === 0) return []
      const idx = typeof crosshairData?.dataIndex === 'number' && crosshairData.dataIndex >= 0
        ? crosshairData.dataIndex
        : (res.length - 1)
      const row = res[idx]
      if (!row) return []

      const figures = indInstance.figures || []
      const defaultLineColors = ['#f59e0b', '#3b82f6', '#ec4899', '#8b5cf6', '#10b981', '#06b6d4']
      let lineColors = defaultLineColors
      try {
        const styles = chartInstance.getStyles?.()?.indicator
        if (styles?.lines) {
          lineColors = styles.lines.map((l) => l.color).filter(Boolean)
        }
      } catch {}

      const prec = indInstance.precision ?? 2
      const fmtVal = (v) => {
        if (indInstance.shouldFormatBigNumber) {
          const av = Math.abs(v)
          if (av >= 1e9) return `${(v / 1e9).toFixed(2)}B`
          if (av >= 1e6) return `${(v / 1e6).toFixed(2)}M`
          if (av >= 1e3) return `${(v / 1e3).toFixed(1)}K`
        }
        return formatNumber(v, prec)
      }

      const vals = []
      figures.forEach((fig, fIdx) => {
        const val = row[fig.key]
        if (val != null && !isNaN(val)) {
          let color = lineColors[fIdx % lineColors.length]
          // Special case for MACD histogram (CM_MACD_MTF uses 'hist'; classic MACD uses 'macd')
          if (fig.key === 'hist' || (indicator.name === 'MACD' && fig.key === 'macd')) {
            color = val >= 0 ? '#089981' : '#f23645'
          }
          const cleanTitle = (fig.title || '').replace(/:\s*$/, '')
          vals.push({
            title: cleanTitle ? `${cleanTitle}: ` : '',
            value: fmtVal(val),
            color,
          })
        }
      })

      return vals
    } catch {
      return []
    }
  }, [isHidden, chartInstance, indInstance, indicator.name, crosshairData, latestBar, settingsUpdateTick])

  return (
    <div
      className={`tv-ind-legend-row ${isHidden ? 'is-hidden' : ''}`}
      title={`${title} ${paramLabel ? `(${paramLabel})` : ''} - Bấm để cài đặt`}
    >
      {/* Title & Parameters */}
      <div
        className="tv-ind-legend-label"
        onClick={() => onOpenSettings && onOpenSettings(indicator)}
      >
        <span className="tv-ind-legend-name">{title}</span>
        {paramLabel && <span className="tv-ind-legend-params">{paramLabel}</span>}
      </div>

      {/* Action buttons (Eye, Settings, X) - Muted & smoothly reveal on hover */}
      <div className="tv-ind-legend-actions">
        {/* Toggle Hide/Show */}
        <button
          type="button"
          className={`tv-ind-legend-btn ${isHidden ? 'is-off' : ''}`}
          onClick={(e) => {
            e.stopPropagation()
            onToggleVisibility(indicator.name)
          }}
          title={isHidden ? `Hiện ${indicator.name}` : `Ẩn ${indicator.name}`}
        >
          {isHidden ? <EyeOff size={13} /> : <Eye size={13} />}
        </button>

        {/* Settings (Gear) */}
        <button
          type="button"
          className="tv-ind-legend-btn"
          onClick={(e) => {
            e.stopPropagation()
            onOpenSettings && onOpenSettings(indicator)
          }}
          title={`Cài đặt thông số ${indicator.name}`}
        >
          <Settings2 size={13} />
        </button>

        {/* Remove (X) */}
        <button
          type="button"
          className="tv-ind-legend-btn tv-ind-btn-remove"
          onClick={(e) => {
            e.stopPropagation()
            onRemoveIndicator(indicator.name)
          }}
          title={`Xóa ${indicator.name} khỏi biểu đồ`}
        >
          <X size={13} />
        </button>
      </div>

      {/* Real-time Indicator Values with distinct colors */}
      {!isHidden && values && values.length > 0 && (
        <div className="tv-ind-legend-values">
          {values.map((v, i) => (
            <span key={i} className="tv-ind-legend-val" style={{ color: v.color }}>
              {v.title}{v.value}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

export default function ActiveIndicatorsBar({
  activeIndicators = [],
  onRemoveIndicator,
  onToggleVisibility,
  onToggleAllVisibility,
  hiddenIndicators = [],
  onOpenSettings,
  chartInstance,
  latestBar,
  settingsUpdateTick = 0,
  isMobile = false,
  isDrawingsHidden = false,
  onToggleHideDrawings,
  drawingsCount = 0,
}) {
  // Crosshair state for live synchronization
  const [crosshairData, setCrosshairData] = useState(null)
  const [mobileExpanded, setMobileExpanded] = useState(false)

  useEffect(() => {
    // On mobile, floating pills don't render per-tick crosshair numbers -> skip subscribing to keep 60-120fps silky smooth!
    if (!chartInstance || isMobile) return

    let rafId = null
    let pendingParam = null
    const handleCrosshair = (param) => {
      pendingParam = param || null
      if (rafId !== null) return
      rafId = requestAnimationFrame(() => {
        rafId = null
        setCrosshairData(pendingParam)
      })
    }

    try {
      chartInstance.subscribeAction('onCrosshairChange', handleCrosshair)
    } catch {}

    return () => {
      if (rafId !== null) cancelAnimationFrame(rafId)
      try {
        chartInstance.unsubscribeAction('onCrosshairChange', handleCrosshair)
      } catch {}
    }
  }, [chartInstance, isMobile])

  // Track real top coordinate & height of each sub-pane in KlineCharts
  const [paneTops, setPaneTops] = useState({})
  const [paneHeights, setPaneHeights] = useState({})
  const [draggingPaneId, setDraggingPaneId] = useState(null)
  const prevTopsRef = useRef({})
  const prevHeightsRef = useRef({})

  const updatePanePositions = useCallback(() => {
    if (!chartInstance) return

    const tops = {}
    const heights = {}
    let changed = false

    activeIndicators.forEach((ind) => {
      const pid = ind.paneId
      if (!pid || pid === 'candle_pane') return

      let topVal = null
      let heightVal = null

      // 1. Try official chartInstance.getSize(pid)
      try {
        const size = chartInstance.getSize?.(pid)
        if (size && typeof size.top === 'number' && size.top >= 0) {
          topVal = size.top
          if (typeof size.height === 'number' && size.height > 0) heightVal = size.height
        }
      } catch {}

      // 2. Try chartInstance.getDom(pid)
      if (topVal == null) {
        try {
          const dom = chartInstance.getDom?.(pid)
          if (dom && typeof dom.offsetTop === 'number' && dom.offsetTop >= 0) {
            topVal = dom.offsetTop
            if (typeof dom.offsetHeight === 'number' && dom.offsetHeight > 0) heightVal = dom.offsetHeight
          }
        } catch {}
      }

      // 3. Fallback to _drawPanes internal inspection
      if ((topVal == null || heightVal == null) && Array.isArray(chartInstance._drawPanes)) {
        try {
          const p = chartInstance._drawPanes.find((pane) => pane.getId?.() === pid)
          const b = p?.getBounding?.()
          if (b) {
            if (topVal == null && typeof b.top === 'number' && b.top >= 0) topVal = b.top
            if (heightVal == null && typeof b.height === 'number' && b.height > 0) heightVal = b.height
          }
        } catch {}
      }

      if (topVal != null) {
        tops[pid] = topVal
        if (prevTopsRef.current[pid] !== topVal) changed = true
      }
      if (heightVal != null) {
        heights[pid] = heightVal
        if (prevHeightsRef.current[pid] !== heightVal) changed = true
      }
    })

    if (changed || Object.keys(tops).length !== Object.keys(prevTopsRef.current).length) {
      prevTopsRef.current = tops
      prevHeightsRef.current = heights
      setPaneTops(tops)
      setPaneHeights(heights)
    }
  }, [chartInstance, activeIndicators])

  const getCurrentPaneHeight = useCallback(
    (paneId) => {
      if (!chartInstance) return paneHeights[paneId] || 80
      try {
        const sz = chartInstance.getSize?.(paneId)
        if (sz && typeof sz.height === 'number' && sz.height > 0) return sz.height
      } catch {}
      try {
        const p = chartInstance._drawPanes?.find?.((pane) => pane.getId?.() === paneId)
        const b = p?.getBounding?.()
        if (b && typeof b.height === 'number' && b.height > 0) return b.height
      } catch {}
      return paneHeights[paneId] || 80
    },
    [chartInstance, paneHeights]
  )

  const resizeSubPane = useCallback(
    (paneId, targetHeight) => {
      if (!chartInstance || !paneId) return
      let maxH = 320
      try {
        const rootDom = chartInstance.getDom?.()
        const totalH = rootDom?.clientHeight || window.innerHeight * 0.65
        maxH = Math.max(120, Math.round(totalH * 0.62))
      } catch {}
      const clamped = Math.max(28, Math.min(maxH, Math.round(targetHeight)))
      try {
        chartInstance.setPaneOptions({ id: paneId, height: clamped, minHeight: 28 })
      } catch {}
      requestAnimationFrame(() => updatePanePositions())
    },
    [chartInstance, updatePanePositions]
  )

  const handleToggleCollapseSubPane = useCallback(
    (paneId) => {
      const curH = getCurrentPaneHeight(paneId)
      const nextH = curH <= 44 ? 84 : 30
      resizeSubPane(paneId, nextH)
    },
    [getCurrentPaneHeight, resizeSubPane]
  )

  const handleStartDragSubPane = useCallback(
    (e, paneId) => {
      if (!chartInstance) return
      e.preventDefault()
      e.stopPropagation()

      const targetEl = e.currentTarget
      const pointerId = e.pointerId
      try {
        targetEl?.setPointerCapture?.(pointerId)
      } catch {}

      const startX = e.clientX
      const startY = e.clientY
      const startHeight = getCurrentPaneHeight(paneId)
      const isCssRotated = document.body.classList.contains('is-css-landscape')
      setDraggingPaneId(paneId)

      const onMove = (ev) => {
        if (ev.pointerId !== pointerId) return
        ev.preventDefault()
        // Normal mode: dragging down (+dy) shrinks sub-pane & expands candle chart above it.
        // CSS 90° CW rotated landscape: visual down is screen -X (startX - ev.clientX).
        const dy = isCssRotated ? startX - ev.clientX : ev.clientY - startY
        resizeSubPane(paneId, startHeight - dy)
      }

      const onEnd = (ev) => {
        if (ev && ev.pointerId !== pointerId) return
        setDraggingPaneId(null)
        try {
          targetEl?.releasePointerCapture?.(pointerId)
        } catch {}
        window.removeEventListener('pointermove', onMove)
        window.removeEventListener('pointerup', onEnd)
        window.removeEventListener('pointercancel', onEnd)
        setTimeout(() => updatePanePositions(), 40)
      }

      window.addEventListener('pointermove', onMove, { passive: false })
      window.addEventListener('pointerup', onEnd)
      window.addEventListener('pointercancel', onEnd)
    },
    [chartInstance, getCurrentPaneHeight, resizeSubPane, updatePanePositions]
  )

  useEffect(() => {
    updatePanePositions()
    const t1 = setTimeout(updatePanePositions, 50)
    const t2 = setTimeout(updatePanePositions, 200)
    const t3 = setTimeout(updatePanePositions, 500)

    const handleWindowResize = () => updatePanePositions()
    const handleMouseUp = () => updatePanePositions()

    window.addEventListener('resize', handleWindowResize)
    document.addEventListener('mouseup', handleMouseUp)
    document.addEventListener('pointerup', handleMouseUp)

    let ro = null
    try {
      const dom = chartInstance?.getDom?.()
      if (typeof ResizeObserver !== 'undefined' && dom) {
        ro = new ResizeObserver(() => updatePanePositions())
        ro.observe(dom)
      }
    } catch {}

    return () => {
      clearTimeout(t1)
      clearTimeout(t2)
      clearTimeout(t3)
      if (ro) ro.disconnect()
      window.removeEventListener('resize', handleWindowResize)
      document.removeEventListener('mouseup', handleMouseUp)
      document.removeEventListener('pointerup', handleMouseUp)
    }
  }, [updatePanePositions, activeIndicators, hiddenIndicators, chartInstance])

  // Group indicators:
  // - Overlays: isOverlay or paneId === 'candle_pane' OR indicators whose subpane is hidden / not currently mounted
  // - SubPanes: indicators that are active, not hidden, and whose subpane has a valid topPx
  const overlayIndicators = useMemo(() => {
    return activeIndicators.filter((ind) => {
      const isCandlePane = ind.isOverlay || ind.paneId === 'candle_pane'
      const isHidden = hiddenIndicators.includes(ind.name)
      const hasSubpaneTop = ind.paneId && typeof paneTops[ind.paneId] === 'number'
      // If candle pane, or if hidden / waiting for subpane, keep in overlay list at top!
      return isCandlePane || isHidden || !hasSubpaneTop
    })
  }, [activeIndicators, hiddenIndicators, paneTops])

  const subPaneIndicators = useMemo(() => {
    return activeIndicators.filter((ind) => {
      const isCandlePane = ind.isOverlay || ind.paneId === 'candle_pane'
      const isHidden = hiddenIndicators.includes(ind.name)
      const hasSubpaneTop = ind.paneId && typeof paneTops[ind.paneId] === 'number'
      return !isCandlePane && !isHidden && hasSubpaneTop
    })
  }, [activeIndicators, hiddenIndicators, paneTops])

  // Group visible sub-pane indicators by paneId
  const subPanesMap = useMemo(() => {
    const map = {}
    subPaneIndicators.forEach((ind) => {
      const pid = ind.paneId
      if (!pid) return
      if (!map[pid]) map[pid] = []
      map[pid].push(ind)
    })
    return map
  }, [subPaneIndicators])

  if ((!activeIndicators || activeIndicators.length === 0) && !(isMobile && drawingsCount > 0)) return null

  if (isMobile) {
    const visibleCount = activeIndicators.filter((i) => !hiddenIndicators.includes(i.name)).length
    const allHidden = activeIndicators.length > 0 && visibleCount === 0
    return (
      <>
        {/* 1. Compact Main-Pane Quick Bar: Indicator Dropdown + 1-tap Hide All Indicators + 1-tap Hide Drawings */}
        <div className="tv-mob-ind-legend-wrap">
          <div className="tv-mob-ind-quick-row">
            {activeIndicators.length > 0 && (
              <>
                <button
                  type="button"
                  className={`tv-mob-ind-pill ${mobileExpanded ? 'open' : ''} ${allHidden ? 'all-hidden' : ''}`}
                  onClick={() => setMobileExpanded((v) => !v)}
                >
                  <span>fx {visibleCount}/{activeIndicators.length} chỉ báo</span>
                  <span>{mobileExpanded ? '▴' : '▾'}</span>
                </button>

                {onToggleAllVisibility && (
                  <button
                    type="button"
                    className={`tv-mob-ind-eye-btn ${allHidden ? 'is-off' : ''}`}
                    onClick={(e) => {
                      e.stopPropagation()
                      onToggleAllVisibility()
                    }}
                    title={allHidden ? 'Hiện tất cả chỉ báo' : 'Ẩn nhanh tất cả chỉ báo'}
                    aria-label={allHidden ? 'Hiện tất cả chỉ báo' : 'Ẩn tất cả chỉ báo'}
                  >
                    {allHidden ? <EyeOff size={13} /> : <Eye size={13} />}
                    <span>{allHidden ? 'Hiện' : 'Ẩn'}</span>
                  </button>
                )}
              </>
            )}

            {drawingsCount > 0 && onToggleHideDrawings && (
              <button
                type="button"
                className={`tv-mob-ind-eye-btn ${isDrawingsHidden ? 'is-off' : ''}`}
                onClick={(e) => {
                  e.stopPropagation()
                  onToggleHideDrawings()
                }}
                title={isDrawingsHidden ? 'Hiện tất cả nét vẽ' : 'Ẩn nhanh tất cả nét vẽ'}
                aria-label={isDrawingsHidden ? 'Hiện nét vẽ' : 'Ẩn nét vẽ'}
              >
                {isDrawingsHidden ? <EyeOff size={13} /> : <Eye size={13} />}
                <span>Nét vẽ ({drawingsCount})</span>
              </button>
            )}
          </div>

          {mobileExpanded && activeIndicators.length > 0 && (
            <>
              <div
                className="tv-mob-ind-backdrop"
                onClick={() => setMobileExpanded(false)}
              />
              <div className="tv-mob-ind-dropdown">
                <div className="tv-mob-ind-drop-head">
                  <span>Chỉ báo đang dùng ({visibleCount}/{activeIndicators.length})</span>
                  {onToggleAllVisibility && (
                    <button
                      type="button"
                      className="tv-mob-ind-toggle-all"
                      onClick={() => onToggleAllVisibility()}
                    >
                      {allHidden ? <Eye size={12} /> : <EyeOff size={12} />}
                      <span>{allHidden ? 'Hiện hết' : 'Ẩn hết'}</span>
                    </button>
                  )}
                </div>
                {activeIndicators.map((ind) => {
                  const isHidden = hiddenIndicators.includes(ind.name)
                  const isOverlay = ind.isOverlay || ind.paneId === 'candle_pane'
                  return (
                    <div key={ind.name} className={`tv-mob-ind-item ${isHidden ? 'is-hidden' : ''}`}>
                      <div
                        className="tv-mob-ind-item-info"
                        onClick={() => {
                          setMobileExpanded(false)
                          onOpenSettings?.(ind)
                        }}
                      >
                        <span className="tv-mob-ind-item-name">{getIndicatorTitle(ind.name)}</span>
                        <span className="tv-mob-ind-item-sub">
                          {isOverlay ? 'Trên nến' : 'Khung phụ'}
                          {isHidden ? ' · Đang ẩn' : ''}
                        </span>
                      </div>
                      <div className="tv-mob-ind-item-acts">
                        <button
                          type="button"
                          className={`tv-mob-ind-act ${isHidden ? 'is-off' : ''}`}
                          onClick={() => onToggleVisibility?.(ind.name)}
                          aria-label={isHidden ? 'Hiện' : 'Ẩn'}
                          title={isHidden ? `Hiện ${ind.name}` : `Ẩn ${ind.name}`}
                        >
                          {isHidden ? <EyeOff size={15} /> : <Eye size={15} />}
                        </button>
                        <button
                          type="button"
                          className="tv-mob-ind-act"
                          onClick={() => {
                            setMobileExpanded(false)
                            onOpenSettings?.(ind)
                          }}
                          aria-label="Cài đặt"
                          title={`Cài đặt ${ind.name}`}
                        >
                          <Settings2 size={15} />
                        </button>
                        <button
                          type="button"
                          className="tv-mob-ind-act danger"
                          onClick={() => onRemoveIndicator?.(ind.name)}
                          aria-label="Xóa"
                          title={`Xóa ${ind.name}`}
                        >
                          <X size={15} />
                        </button>
                      </div>
                    </div>
                  )
                })}
              </div>
            </>
          )}
        </div>

        {/* 2. Per-Sub-Pane Touch Drag-Resize Handle + Mini Header Pill right on EACH Sub-Pane! */}
        {Object.entries(subPanesMap).map(([paneId, indicators]) => {
          const topPx = paneTops[paneId]
          if (typeof topPx !== 'number') return null
          const curH = paneHeights[paneId] ?? 80
          const isCollapsed = curH <= 44
          const isDragging = draggingPaneId === paneId
          return (
            <React.Fragment key={paneId}>
              {/* 24px Touch-Friendly Drag Divider Handle (drag up/down smoothly to resize sub-pane!) */}
              <div
                className={`tv-mob-subpane-drag-handle ${isDragging ? 'dragging' : ''}`}
                style={{ top: `${Math.max(0, topPx - 12)}px` }}
                onPointerDown={(e) => handleStartDragSubPane(e, paneId)}
                title="Kéo lên / xuống để thay đổi chiều cao khung chỉ báo phụ"
                aria-label="Kéo chỉnh chiều cao khung chỉ báo"
              >
                <span className="tv-mob-subpane-drag-pill" />
              </div>

              <div
                className="tv-mob-subpane-legend"
                style={{ top: `${topPx + 4}px` }}
              >
                {indicators.map((ind) => (
                  <div key={ind.name} className="tv-mob-subpane-chip">
                    <button
                      type="button"
                      className="tv-mob-subpane-name"
                      onClick={() => onOpenSettings?.(ind)}
                      title={`Cài đặt ${getIndicatorTitle(ind.name)}`}
                    >
                      {getIndicatorTitle(ind.name)}
                    </button>
                    <button
                      type="button"
                      className="tv-mob-subpane-btn"
                      onClick={() => handleToggleCollapseSubPane(paneId)}
                      aria-label={isCollapsed ? `Mở rộng ${ind.name}` : `Thu nhỏ ${ind.name}`}
                      title={isCollapsed ? `Mở rộng khung ${ind.name}` : `Thu nhỏ khung ${ind.name}`}
                    >
                      {isCollapsed ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                    </button>
                    <button
                      type="button"
                      className="tv-mob-subpane-btn"
                      onClick={() => onToggleVisibility?.(ind.name)}
                      aria-label={`Ẩn ${ind.name}`}
                      title={`Ẩn ${ind.name}`}
                    >
                      <Eye size={12} />
                    </button>
                    <button
                      type="button"
                      className="tv-mob-subpane-btn"
                      onClick={() => onOpenSettings?.(ind)}
                      aria-label={`Cài đặt ${ind.name}`}
                      title={`Cài đặt ${ind.name}`}
                    >
                      <Settings2 size={12} />
                    </button>
                    <button
                      type="button"
                      className="tv-mob-subpane-btn danger"
                      onClick={() => onRemoveIndicator?.(ind.name)}
                      aria-label={`Xóa ${ind.name}`}
                      title={`Xóa ${ind.name}`}
                    >
                      <X size={12} />
                    </button>
                  </div>
                ))}
              </div>
            </React.Fragment>
          )
        })}
      </>
    )
  }

  return (
    <>
      {/* 1. Main Candle Chart Overlays (Located cleanly on the main price chart) */}
      {overlayIndicators.length > 0 && (
        <div className="tv-overlay-indicators-legend">
          {overlayIndicators.map((ind) => (
            <IndicatorLegendRow
              key={ind.name}
              indicator={ind}
              isHidden={hiddenIndicators.includes(ind.name)}
              onOpenSettings={onOpenSettings}
              onToggleVisibility={onToggleVisibility}
              onRemoveIndicator={onRemoveIndicator}
              chartInstance={chartInstance}
              crosshairData={crosshairData}
              latestBar={latestBar}
              settingsUpdateTick={settingsUpdateTick}
            />
          ))}
        </div>
      )}

      {/* 2. Sub-Pane Indicators (Placed directly on top-left of EACH respective sub-pane) */}
      {Object.entries(subPanesMap).map(([paneId, indicators]) => {
        const topPx = paneTops[paneId]
        if (typeof topPx !== 'number') return null // NEVER fallback to bottom: 10px!

        return (
          <div
            key={paneId}
            className="tv-subpane-indicators-legend"
            style={{ top: `${topPx + 6}px` }}
          >
            {indicators.map((ind) => (
              <IndicatorLegendRow
                key={ind.name}
                indicator={ind}
                isHidden={hiddenIndicators.includes(ind.name)}
                onOpenSettings={onOpenSettings}
                onToggleVisibility={onToggleVisibility}
                onRemoveIndicator={onRemoveIndicator}
                chartInstance={chartInstance}
                crosshairData={crosshairData}
                latestBar={latestBar}
                settingsUpdateTick={settingsUpdateTick}
              />
            ))}
          </div>
        )
      })}
    </>
  )
}
