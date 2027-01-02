import React, { useEffect, useRef, useState } from 'react'
import { init, dispose } from 'klinecharts'
import { Link2, Unlink2 } from 'lucide-react'
import { VNStockDatafeed } from '../datafeed/vnDatafeed'
import { getPricePrecision } from '../utils/marketMeta'

const TF_OPTIONS = [
  { text: '15m', multiplier: 15, timespan: 'minute' },
  { text: '1h', multiplier: 1, timespan: 'hour' },
  { text: '4h', multiplier: 4, timespan: 'hour' },
  { text: '1D', multiplier: 1, timespan: 'day' },
  { text: '1W', multiplier: 1, timespan: 'week' },
  { text: '1M', multiplier: 1, timespan: 'month' },
]

export default function SecondaryChartPane({
  paneId,
  mainSymbol,
  defaultPeriodText = '1h',
  theme = 'dark',
  chartType = 'candle_solid',
}) {
  const containerRef = useRef(null)
  const chartRef = useRef(null)
  const datafeedRef = useRef(null)

  const [syncWithMain, setSyncWithMain] = useState(true)
  const [localSymbol, setLocalSymbol] = useState(mainSymbol || 'VNINDEX')
  const [inputSymbol, setInputSymbol] = useState(mainSymbol || 'VNINDEX')
  const [periodText, setPeriodText] = useState(defaultPeriodText)
  const [loading, setLoading] = useState(false)

  const activeSym = syncWithMain ? mainSymbol : localSymbol

  useEffect(() => {
    if (syncWithMain && mainSymbol) {
      setLocalSymbol(mainSymbol)
      setInputSymbol(mainSymbol)
    }
  }, [syncWithMain, mainSymbol])

  // Init KLineChart instance
  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const isDark = theme === 'dark'
    const chart = init(el, {
      styles: {
        grid: {
          horizontal: { color: isDark ? '#1f2937' : '#f0f3f6', style: 'dash' },
          vertical: { color: isDark ? '#1f2937' : '#f0f3f6', style: 'dash' },
        },
        candle: {
          type: chartType,
          bar: {
            upColor: '#089981',
            downColor: '#f23645',
            upBorderColor: '#089981',
            downBorderColor: '#f23645',
            upWickColor: '#089981',
            downWickColor: '#f23645',
          },
        },
        xAxis: {
          axisLine: { color: isDark ? '#374151' : '#d1d5db' },
          tickText: { color: isDark ? '#9ca3af' : '#6b7280', size: 10 },
        },
        yAxis: {
          axisLine: { color: isDark ? '#374151' : '#d1d5db' },
          tickText: { color: isDark ? '#9ca3af' : '#6b7280', size: 10 },
        },
      },
    })
    chartRef.current = chart
    chart.setTimezone?.('Asia/Ho_Chi_Minh')
    datafeedRef.current = new VNStockDatafeed()
    chart.createIndicator('VOL', true, { id: 'candle_pane' })
    chart.createIndicator('MA', true, { id: 'candle_pane' })

    const ro = new ResizeObserver(() => {
      try {
        chart.resize()
      } catch {}
    })
    ro.observe(el)

    return () => {
      ro.disconnect()
      datafeedRef.current?.unsubscribeAll()
      try {
        dispose(el)
      } catch {}
      chartRef.current = null
    }
  }, [paneId])

  // Theme / chartType update
  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    const isDark = theme === 'dark'
    chart.setStyles({
      grid: {
        horizontal: { color: isDark ? '#1f2937' : '#f0f3f6', style: 'dash' },
        vertical: { color: isDark ? '#1f2937' : '#f0f3f6', style: 'dash' },
      },
      candle: { type: chartType },
      xAxis: {
        axisLine: { color: isDark ? '#374151' : '#d1d5db' },
        tickText: { color: isDark ? '#9ca3af' : '#6b7280' },
      },
      yAxis: {
        axisLine: { color: isDark ? '#374151' : '#d1d5db' },
        tickText: { color: isDark ? '#9ca3af' : '#6b7280' },
      },
    })
  }, [theme, chartType])

  // Load bars & subscribe live updates whenever symbol or period changes
  useEffect(() => {
    let cancelled = false
    const chart = chartRef.current
    const df = datafeedRef.current
    if (!chart || !df || !activeSym) return

    const pObj = TF_OPTIONS.find((p) => p.text === periodText) || TF_OPTIONS[3]
    setLoading(true)
    const applyPaneBars = (bars, isSwr = false) => {
      if (cancelled || !chartRef.current) return
      if (isSwr && Array.isArray(bars) && bars.length > 0) {
        const cur = chartRef.current.getDataList?.() || chartRef.current._chartStore?.getDataList?.() || []
        const curLast = cur[cur.length - 1]
        const freshLast = bars[bars.length - 1]
        if (curLast && freshLast && Number(curLast.timestamp) > Number(freshLast.timestamp)) return
        if (
          curLast &&
          cur.length === bars.length &&
          curLast.timestamp === freshLast.timestamp &&
          curLast.close === freshLast.close &&
          curLast.volume === freshLast.volume
        ) {
          return
        }
      }
      if (!isSwr) {
        const panes = typeof chartRef.current.getAllDrawPanes === 'function'
          ? chartRef.current.getAllDrawPanes()
          : (chartRef.current._drawPanes || [])
        panes.forEach((p) => {
          try { p?.getAxisComponent?.()?.setAutoCalcTickFlag(true) } catch {}
        })
      }
      if (Array.isArray(bars) && bars.length > 0) {
        const sample = bars[bars.length - 1]?.close
        const prec = getPricePrecision(activeSym, sample)
        chartRef.current.setPriceVolumePrecision(prec, 0)
        chartRef.current.applyNewData(bars)
        if (!isSwr) {
          try { chartRef.current.adjustPaneViewport?.(true, true, true, true, true) } catch {}
        }
      } else if (!isSwr) {
        chartRef.current.applyNewData([])
      }
    }
    df.getHistoryKLineData(activeSym, pObj, undefined, undefined, {
      onFreshBars: (freshBars) => applyPaneBars(freshBars, true),
    })
      .then((bars) => {
        if (cancelled || !chartRef.current) return
        applyPaneBars(bars, false)
        df.subscribe(activeSym, pObj, (bar) => {
          if (cancelled || !chartRef.current || !bar) return
          try {
            const cur = chartRef.current._chartStore?.getDataList?.() || []
            const last = cur[cur.length - 1]
            if (last && Number(bar.timestamp) >= Number(last.timestamp)) {
              chartRef.current.updateData(bar)
            }
          } catch {}
        })
      })
      .catch(() => {
        if (!cancelled && chartRef.current) {
          try { chartRef.current.applyNewData([]) } catch {}
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
      df.unsubscribe(activeSym, pObj)
    }
  }, [activeSym, periodText])

  return (
    <div className="tv-multi-pane">
      <div className="tv-multi-pane-bar">
        <form
          className="tv-multi-sym-form"
          onSubmit={(e) => {
            e.preventDefault()
            const clean = inputSymbol.trim().toUpperCase()
            if (clean) {
              setSyncWithMain(false)
              setLocalSymbol(clean)
            }
          }}
        >
          <input
            type="text"
            className="tv-multi-sym-input"
            value={inputSymbol}
            onChange={(e) => setInputSymbol(e.target.value.toUpperCase())}
            title="Nhập mã rồi Enter để xem mã riêng trên khung này"
          />
        </form>

        <button
          type="button"
          className={`tv-multi-sync-btn ${syncWithMain ? 'active' : ''}`}
          onClick={() => setSyncWithMain((v) => !v)}
          title={syncWithMain ? 'Đang đồng bộ mã với biểu đồ chính (Bấm để tách độc lập)' : 'Đang xem mã độc lập (Bấm để đồng bộ với biểu đồ chính)'}
        >
          {syncWithMain ? <Link2 size={12} /> : <Unlink2 size={12} />}
        </button>

        <div className="tv-multi-tf-group">
          {TF_OPTIONS.map((tf) => (
            <button
              key={tf.text}
              type="button"
              className={`tv-multi-tf-btn ${periodText === tf.text ? 'active' : ''}`}
              onClick={() => setPeriodText(tf.text)}
            >
              {tf.text}
            </button>
          ))}
        </div>

        {loading && <span className="tv-multi-loading">Đang tải...</span>}
      </div>
      <div ref={containerRef} className="tv-multi-pane-canvas" />
    </div>
  )
}
