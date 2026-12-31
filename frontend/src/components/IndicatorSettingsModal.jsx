import React, { useState, useEffect } from 'react'
import { X, Settings, RotateCcw, Check, Plus, Trash2, Info, Sliders } from 'lucide-react'
import { volumeOverlayConfig } from '../indicators/volumeOverlay'
import { AVAILABLE_INDICATORS } from '../data/indicatorsCatalog'
import { makeBackdropCloseProps } from '../utils/modalBackdrop'

// Màu sắc mặc định cho các đường MA/EMA
const DEFAULT_LINE_COLORS = ['#f59e0b', '#3b82f6', '#ec4899', '#8b5cf6', '#10b981', '#06b6d4']

// Thông số mặc định đầy đủ cho TOÀN BỘ 69 chỉ báo (khôi phục "Mặc định" hoạt động cho mọi chỉ báo!)
const DEFAULT_CALC_PARAMS = {
  MA: [10, 20, 50, 100],
  EMA: [12, 26, 50],
  SMA: [12, 2],
  BBI: [3, 6, 12, 24],
  BOLL: [20, 2],
  SAR: [2, 2, 20],
  MACD: [12, 26, 9],
  CM_MACD_MTF: [12, 26, 9],
  KDJ: [9, 3, 3],
  RSI: [14],
  RSI2: [2, 5, 70],
  BIAS: [6, 12, 24],
  BRAR: [26],
  CCI: [20],
  DMI: [14, 6],
  ADX_DI: [14, 20],
  ADX_DI_BO: [14, 20],
  CR: [26, 10, 20, 40, 60],
  PSY: [12, 6],
  DMA: [10, 50, 10],
  TRIX: [12, 9],
  OBV: [30],
  VR: [26, 6],
  WR: [14],
  MTM: [12, 6],
  EMV: [14, 9],
  ROC: [12, 6],
  AO: [5, 34],
  PVT: [],
  AVP: [],
  VOL: [],
  VOLUME_PROFILE: [36, 70],
  WEIS_WAVE: [2, 0],
  SUPERTREND: [10, 3.0],
  ICHIMOKU: [9, 26, 52],
  VWAP: [1, 2],
  MFI: [14],
  SQUEEZE_MOMENTUM: [20, 2.0, 1.5],
  WAVETREND: [10, 21],
  STOCH_RSI: [3, 3, 14, 14],
  WILLIAMS_VIX_FIX: [22, 20, 2, 50],
  STC: [10, 23, 50],
  CMF: [20],
  TSI: [25, 13, 13],
  UO: [7, 14, 28],
  ELDER_RAY: [13],
  CMO: [14],
  FORCE_INDEX: [13],
  CHOP: [14],
  VORTEX: [14],
  RVI: [10],
  ATR: [14],
  AC_OSC: [5, 34, 5],
  AD_LINE: [20],
  ALLIGATOR: [13, 8, 5],
  ALPHA_TREND: [1, 14],
  AROON: [14],
  BOP: [14],
  CHAIKIN_OSC: [3, 10],
  CONNORS_RSI: [3, 2, 100],
  COPPOCK: [10, 14, 11],
  DEMA: [20, 50],
  DONCHIAN: [20],
  DPO: [20],
  EOM: [14],
  FISHER: [9],
  HALF_TREND: [2, 2],
  HULL_SUITE: [55],
  KELTNER: [20, 2, 10],
  KVO: [34, 55, 13],
  LINREG_SLOPE: [20, 5],
  MASS_INDEX: [9, 25],
  MCGINLEY: [14],
  PMO: [35, 20, 10],
  PPO: [12, 26, 9],
  QQE_MOD: [6, 5, 3],
  RMI: [14, 5],
  SMI: [10, 3, 3],
  SSL_CHANNEL: [10],
  TEMA: [20, 50],
  UT_BOT: [1, 10],
  WAE: [150, 20, 40, 20, 2],
  ZLMA: [20],
  ZSCORE: [20],
}

export default function IndicatorSettingsModal({
  isOpen,
  onClose,
  indicator,
  chartInstance,
  onApplySettings,
}) {
  const indName = indicator?.name || ''
  const paneId = indicator?.paneId || 'candle_pane'

  // Tab: 'inputs' | 'about'
  const [activeTab, setActiveTab] = useState('inputs')

  // Lấy thông tin chỉ báo hiện tại từ KlineCharts
  const currentIndInstance = indName ? chartInstance?.getIndicatorByPaneId?.(paneId, indName) : null

  // Khởi tạo state params
  const [calcParams, setCalcParams] = useState(() => {
    if (currentIndInstance?.calcParams && currentIndInstance.calcParams.length > 0) {
      return [...currentIndInstance.calcParams]
    }
    try {
      const raw = localStorage.getItem('vn_indicator_calc_params')
      if (raw) {
        const pMap = JSON.parse(raw)
        if (pMap && pMap[indName] && Array.isArray(pMap[indName])) {
          return [...pMap[indName]]
        }
      }
    } catch {}
    return DEFAULT_CALC_PARAMS[indName] ? [...DEFAULT_CALC_PARAMS[indName]] : []
  })

  // State riêng cho Volume Overlay
  const [volHeightRatio, setVolHeightRatio] = useState(
    Math.round((volumeOverlayConfig.maxHeightRatio || 0.18) * 100)
  )
  const [volOpacity, setVolOpacity] = useState(
    Math.round((volumeOverlayConfig.opacity || 0.65) * 100)
  )

  useEffect(() => {
    if (!isOpen || !indicator) return
    if (currentIndInstance?.calcParams) {
      setCalcParams([...currentIndInstance.calcParams])
    }
    setVolHeightRatio(Math.round((volumeOverlayConfig.maxHeightRatio || 0.18) * 100))
    setVolOpacity(Math.round((volumeOverlayConfig.opacity || 0.65) * 100))
    setActiveTab('inputs')
  }, [isOpen, indicator, currentIndInstance])

  useEffect(() => {
    if (!isOpen) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  if (!isOpen || !indicator) return null

  const handleParamChange = (index, val) => {
    setCalcParams((prev) => {
      const next = [...prev]
      next[index] = val
      return next
    })
  }

  const handleAddParam = (defaultVal = 50) => {
    if (calcParams.length >= 6) return
    const lastVal = Number(calcParams[calcParams.length - 1]) || defaultVal
    setCalcParams([...calcParams, lastVal * 2])
  }

  const handleRemoveParam = (index) => {
    if (calcParams.length <= 1) return
    setCalcParams(calcParams.filter((_, i) => i !== index))
  }

  const handleResetDefault = () => {
    // Only reset draft inputs in modal — persist to localStorage only when user clicks "Áp dụng"
    if (indName === 'VOL') {
      setVolHeightRatio(18)
      setVolOpacity(65)
    } else if (DEFAULT_CALC_PARAMS[indName]) {
      setCalcParams([...DEFAULT_CALC_PARAMS[indName]])
    } else if (currentIndInstance?.calcParams) {
      setCalcParams([...currentIndInstance.calcParams])
    }
  }

  const handleApply = () => {
    if (indName === 'VOL') {
      const cfg = {
        maxHeightRatio: volHeightRatio / 100,
        opacity: volOpacity / 100,
      }
      volumeOverlayConfig.maxHeightRatio = cfg.maxHeightRatio
      volumeOverlayConfig.opacity = cfg.opacity
      try {
        const raw = localStorage.getItem('vn_indicator_calc_params')
        const pMap = raw ? JSON.parse(raw) : {}
        pMap['VOL'] = cfg
        localStorage.setItem('vn_indicator_calc_params', JSON.stringify(pMap))
      } catch {}

      if (chartInstance?._chartStore) {
        chartInstance.applyNewData(chartInstance._chartStore.getDataList())
      }
      onApplySettings?.()
    } else {
      const defArr = DEFAULT_CALC_PARAMS[indName] || []
      const validParams = calcParams.map((p, idx) => {
        const rawStr = String(p ?? '').trim()
        const fallback = defArr[idx] ?? 1
        const num = rawStr === '' ? fallback : Number(rawStr)
        // Preserve boolean 0 (showDistributionBelowZero = false) for WEIS_WAVE[1]
        if (indName === 'WEIS_WAVE' && idx === 1) {
          return num > 0 ? 1 : 0
        }
        if (!Number.isFinite(num) || num <= 0) return fallback
        return Number.isInteger(num) ? Math.max(1, Math.round(num)) : Number(num.toFixed(4))
      })
      try {
        const raw = localStorage.getItem('vn_indicator_calc_params')
        const pMap = raw ? JSON.parse(raw) : {}
        pMap[indName] = validParams
        localStorage.setItem('vn_indicator_calc_params', JSON.stringify(pMap))
      } catch {}

      if (chartInstance) {
        chartInstance.overrideIndicator(
          {
            name: indName,
            calcParams: validParams,
          },
          paneId,
          () => {
            if (onApplySettings) {
              onApplySettings(indName, validParams)
            }
          }
        )
      }
    }
    onClose()
  }

  const catalogMeta = AVAILABLE_INDICATORS.find((item) => item.name === indName)

  // Tên hiển thị đầy đủ
  const getIndicatorFullName = () => {
    switch (indName) {
      case 'MA': return 'Đường trung bình động (MA)'
      case 'EMA': return 'Đường trung bình hàm mũ (EMA)'
      case 'BOLL': return 'Dải băng Bollinger Bands'
      case 'RSI': return 'Chỉ số sức mạnh tương đối (RSI)'
      case 'MACD': return 'Chỉ báo xu hướng MACD'
      case 'VOL': return 'Khối lượng giao dịch (Volume chân nến)'
      case 'WEIS_WAVE': return 'Sóng tích lũy Weis Wave Volume'
      case 'SUPERTREND': return 'Chỉ báo xu hướng SuperTrend (Olivier Seban)'
      case 'VOLUME_PROFILE': return 'Vùng khối lượng kháng cự & hỗ trợ (Volume Profile)'
      case 'ICHIMOKU': return 'Hệ thống Mây Ichimoku Kinko Hyo'
      case 'VWAP': return 'Giá bình quân khối lượng (VWAP)'
      case 'MFI': return 'Chỉ số dòng tiền (Money Flow Index)'
      case 'OBV': return 'Chỉ số khối lượng cân bằng (OBV)'
      case 'SQUEEZE_MOMENTUM': return 'Squeeze Momentum Indicator [LazyBear] (Top 1 TV)'
      case 'WAVETREND': return 'WaveTrend Oscillator [LazyBear] (Top 3 TV)'
      case 'STOCH_RSI': return 'Stochastic RSI (StochRSI)'
      case 'WILLIAMS_VIX_FIX': return 'CM Williams Vix Fix (Bắt đáy Top 2 TV)'
      case 'STC': return 'Schaff Trend Cycle (STC)'
      case 'CMF': return 'Chaikin Money Flow (CMF - Dòng tiền)'
      case 'TSI': return 'True Strength Index (TSI)'
      case 'UO': return 'Ultimate Oscillator (UO)'
      case 'ELDER_RAY': return 'Elder-Ray Index (Bull & Bear Power)'
      case 'CMO': return 'Chande Momentum Oscillator (CMO)'
      case 'FORCE_INDEX': return "Elder's Force Index (EFI)"
      case 'CHOP': return 'Choppiness Index (CHOP)'
      case 'VORTEX': return 'Vortex Indicator (VI+ / VI-)'
      case 'RVI': return 'Relative Vigor Index (RVI)'
      case 'ATR': return 'Average True Range (ATR)'
      case 'CCI': return 'Commodity Channel Index (CCI)'
      case 'WR': return 'Williams %R'
      case 'AO': return 'Awesome Oscillator (AO)'
      case 'ROC': return 'Rate of Change (ROC)'
      case 'TRIX': return 'TRIX (Triple Exponential Average)'
      default: return catalogMeta?.title ? `${catalogMeta.title} (${indName})` : `Chỉ báo ${indName}`
    }
  }

  return (
    <div className="tv-modal-backdrop" {...makeBackdropCloseProps(onClose)}>
      <div className="tv-settings-modal" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="tv-settings-header">
          <div className="tv-settings-title">
            <Settings size={18} color="#2962ff" />
            <span>{getIndicatorFullName()}</span>
          </div>
          <button type="button" className="tv-modal-close-btn" onClick={onClose} title="Đóng">
            <X size={18} />
          </button>
        </div>

        {/* Tab Navigation */}
        <div className="tv-settings-tabs">
          <button
            type="button"
            className={`tv-settings-tab ${activeTab === 'inputs' ? 'active' : ''}`}
            onClick={() => setActiveTab('inputs')}
          >
            <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Sliders size={14} />
              Đầu vào (Inputs)
            </span>
          </button>
          <button
            type="button"
            className={`tv-settings-tab ${activeTab === 'about' ? 'active' : ''}`}
            onClick={() => setActiveTab('about')}
          >
            <span style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <Info size={14} />
              Hướng dẫn & Ý nghĩa
            </span>
          </button>
        </div>

        {/* Modal Body */}
        <div className="tv-settings-body">
          {activeTab === 'inputs' ? (
            <>
              {/* Cài đặt MA */}
              {indName === 'MA' && (
                <div>
                  <div className="tv-section-label">Gợi ý chu kỳ phiên phổ biến:</div>
                  <div className="tv-preset-chips">
                    <button
                      type="button"
                      className="tv-preset-chip"
                      onClick={() => setCalcParams([10, 20, 50, 100])}
                    >
                      Chuẩn: [10, 20, 50, 100]
                    </button>
                    <button
                      type="button"
                      className="tv-preset-chip"
                      onClick={() => setCalcParams([20, 50, 100, 200])}
                    >
                      Trend Dài: [20, 50, 100, 200]
                    </button>
                    <button
                      type="button"
                      className="tv-preset-chip"
                      onClick={() => setCalcParams([5, 10, 20, 50])}
                    >
                      Lướt sóng: [5, 10, 20, 50]
                    </button>
                    <button
                      type="button"
                      className="tv-preset-chip"
                      onClick={() => setCalcParams([9, 21, 50, 200])}
                    >
                      Fibonacci: [9, 21, 50, 200]
                    </button>
                  </div>

                  <div className="tv-section-label" style={{ marginTop: '12px' }}>
                    Danh sách các đường MA ({calcParams.length}/6 đường):
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    {calcParams.map((p, idx) => (
                      <div key={idx} className="tv-setting-row">
                        <div className="tv-setting-label-group">
                          <div
                            className="tv-color-indicator"
                            style={{
                              backgroundColor: DEFAULT_LINE_COLORS[idx % DEFAULT_LINE_COLORS.length],
                            }}
                          />
                          <div>
                            <div className="tv-setting-label">Đường MA {idx + 1}</div>
                            <div className="tv-setting-sublabel">
                              {p <= 20 ? 'Ngắn hạn' : p <= 50 ? 'Trung hạn' : 'Dài hạn'}
                            </div>
                          </div>
                        </div>

                        <div className="tv-setting-input-group">
                          <span className="tv-setting-unit">Chu kỳ:</span>
                          <input
                            type="number"
                            min="1"
                            max="1000"
                            className="tv-setting-input"
                            value={p}
                            onChange={(e) => handleParamChange(idx, e.target.value)}
                          />
                          {calcParams.length > 1 && (
                            <button
                              type="button"
                              className="tv-delete-btn"
                              onClick={() => handleRemoveParam(idx)}
                              title="Xóa đường này"
                            >
                              <Trash2 size={16} />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>

                  {calcParams.length < 6 && (
                    <button
                      type="button"
                      className="tv-add-btn"
                      onClick={() => handleAddParam(50)}
                    >
                      <Plus size={16} />
                      <span>Thêm đường MA mới</span>
                    </button>
                  )}
                </div>
              )}

              {/* Cài đặt EMA */}
              {indName === 'EMA' && (
                <div>
                  <div className="tv-section-label">Gợi ý chu kỳ EMA:</div>
                  <div className="tv-preset-chips">
                    <button
                      type="button"
                      className="tv-preset-chip"
                      onClick={() => setCalcParams([12, 26, 50])}
                    >
                      Mặc định: [12, 26, 50]
                    </button>
                    <button
                      type="button"
                      className="tv-preset-chip"
                      onClick={() => setCalcParams([9, 21, 55, 200])}
                    >
                      Sóng Elliot: [9, 21, 55, 200]
                    </button>
                    <button
                      type="button"
                      className="tv-preset-chip"
                      onClick={() => setCalcParams([5, 13, 34, 89])}
                    >
                      Fibonacci: [5, 13, 34, 89]
                    </button>
                  </div>

                  <div className="tv-section-label" style={{ marginTop: '12px' }}>
                    Danh sách các đường EMA ({calcParams.length}/6 đường):
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                    {calcParams.map((p, idx) => (
                      <div key={idx} className="tv-setting-row">
                        <div className="tv-setting-label-group">
                          <div
                            className="tv-color-indicator"
                            style={{
                              backgroundColor: DEFAULT_LINE_COLORS[idx % DEFAULT_LINE_COLORS.length],
                            }}
                          />
                          <div>
                            <div className="tv-setting-label">Đường EMA {idx + 1}</div>
                            <div className="tv-setting-sublabel">
                              {p <= 20 ? 'Phản ứng nhanh' : 'Bám xu hướng'}
                            </div>
                          </div>
                        </div>

                        <div className="tv-setting-input-group">
                          <span className="tv-setting-unit">Chu kỳ:</span>
                          <input
                            type="number"
                            min="1"
                            max="500"
                            className="tv-setting-input"
                            value={p}
                            onChange={(e) => handleParamChange(idx, e.target.value)}
                          />
                          {calcParams.length > 1 && (
                            <button
                              type="button"
                              className="tv-delete-btn"
                              onClick={() => handleRemoveParam(idx)}
                              title="Xóa đường này"
                            >
                              <Trash2 size={16} />
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>

                  {calcParams.length < 6 && (
                    <button
                      type="button"
                      className="tv-add-btn"
                      onClick={() => handleAddParam(50)}
                    >
                      <Plus size={16} />
                      <span>Thêm đường EMA mới</span>
                    </button>
                  )}
                </div>
              )}

              {/* Cài đặt BOLL */}
              {indName === 'BOLL' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  <div className="tv-section-label">Thông số Dải băng Bollinger:</div>
                  <div className="tv-setting-row">
                    <div>
                      <div className="tv-setting-label">Chu kỳ MA giữa (Period)</div>
                      <div className="tv-setting-sublabel">Số phiên tính đường trung bình trục chính</div>
                    </div>
                    <div className="tv-setting-input-group">
                      <input
                        type="number"
                        min="5"
                        max="200"
                        className="tv-setting-input"
                        value={calcParams[0] ?? ''}
                        onChange={(e) => handleParamChange(0, e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="tv-setting-row">
                    <div>
                      <div className="tv-setting-label">Hệ số độ lệch chuẩn (StdDev)</div>
                      <div className="tv-setting-sublabel">Độ rộng dải trên và dải dưới (chuẩn: 2.0)</div>
                    </div>
                    <div className="tv-setting-input-group">
                      <input
                        type="number"
                        step="0.1"
                        min="0.5"
                        max="10"
                        className="tv-setting-input"
                        value={calcParams[1] ?? ''}
                        onChange={(e) => handleParamChange(1, e.target.value)}
                      />
                    </div>
                  </div>
                </div>
              )}

              {/* Cài đặt RSI */}
              {indName === 'RSI' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  <div className="tv-section-label">Gợi ý chu kỳ RSI:</div>
                  <div className="tv-preset-chips">
                    <button
                      type="button"
                      className={`tv-preset-chip ${Number(calcParams[0]) === 7 ? 'active' : ''}`}
                      onClick={() => setCalcParams([7])}
                    >
                      7 (Nhạy cao)
                    </button>
                    <button
                      type="button"
                      className={`tv-preset-chip ${Number(calcParams[0]) === 14 ? 'active' : ''}`}
                      onClick={() => setCalcParams([14])}
                    >
                      14 (Chuẩn mực)
                    </button>
                    <button
                      type="button"
                      className={`tv-preset-chip ${Number(calcParams[0]) === 21 ? 'active' : ''}`}
                      onClick={() => setCalcParams([21])}
                    >
                      21 (Trung hạn)
                    </button>
                  </div>

                  <div className="tv-setting-row">
                    <div>
                      <div className="tv-setting-label">Chiều dài chu kỳ (Length)</div>
                      <div className="tv-setting-sublabel">Khung phiên tính quá mua (&gt;70) và quá bán (&lt;30)</div>
                    </div>
                    <div className="tv-setting-input-group">
                      <input
                        type="number"
                        min="2"
                        max="100"
                        className="tv-setting-input"
                        value={calcParams[0] ?? ''}
                        onChange={(e) => handleParamChange(0, e.target.value)}
                      />
                    </div>
                  </div>
                </div>
              )}

              {/* Cài đặt MACD */}
              {indName === 'MACD' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  <div className="tv-section-label">Gợi ý cấu hình MACD:</div>
                  <div className="tv-preset-chips">
                    <button
                      type="button"
                      className={`tv-preset-chip ${Number(calcParams[0]) === 12 && Number(calcParams[1]) === 26 && Number(calcParams[2]) === 9 ? 'active' : ''}`}
                      onClick={() => setCalcParams([12, 26, 9])}
                    >
                      12, 26, 9 (Tiêu chuẩn)
                    </button>
                    <button
                      type="button"
                      className={`tv-preset-chip ${Number(calcParams[0]) === 5 && Number(calcParams[1]) === 35 && Number(calcParams[2]) === 5 ? 'active' : ''}`}
                      onClick={() => setCalcParams([5, 35, 5])}
                    >
                      5, 35, 5 (Lướt sóng nhanh)
                    </button>
                    <button
                      type="button"
                      className={`tv-preset-chip ${Number(calcParams[0]) === 24 && Number(calcParams[1]) === 52 && Number(calcParams[2]) === 18 ? 'active' : ''}`}
                      onClick={() => setCalcParams([24, 52, 18])}
                    >
                      24, 52, 18 (Dài hạn)
                    </button>
                  </div>

                  <div className="tv-setting-row">
                    <div>
                      <div className="tv-setting-label">EMA Nhanh (Fast Length)</div>
                      <div className="tv-setting-sublabel">Chu kỳ đường trung bình nhanh</div>
                    </div>
                    <div className="tv-setting-input-group">
                      <input
                        type="number"
                        min="2"
                        max="100"
                        className="tv-setting-input"
                        value={calcParams[0] ?? ''}
                        onChange={(e) => handleParamChange(0, e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="tv-setting-row">
                    <div>
                      <div className="tv-setting-label">EMA Chậm (Slow Length)</div>
                      <div className="tv-setting-sublabel">Chu kỳ đường trung bình chậm</div>
                    </div>
                    <div className="tv-setting-input-group">
                      <input
                        type="number"
                        min="5"
                        max="200"
                        className="tv-setting-input"
                        value={calcParams[1] ?? ''}
                        onChange={(e) => handleParamChange(1, e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="tv-setting-row">
                    <div>
                      <div className="tv-setting-label">Đường Tín hiệu (Signal Length)</div>
                      <div className="tv-setting-sublabel">Đường trung bình làm mịn Signal Line</div>
                    </div>
                    <div className="tv-setting-input-group">
                      <input
                        type="number"
                        min="1"
                        max="50"
                        className="tv-setting-input"
                        value={calcParams[2] ?? ''}
                        onChange={(e) => handleParamChange(2, e.target.value)}
                      />
                    </div>
                  </div>
                </div>
              )}

              {/* Cài đặt VOL (Volume Overlay) */}
              {indName === 'VOL' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                  <div className="tv-section-label">Tùy biến hiển thị Volume chân nến:</div>

                  <div className="tv-slider-card">
                    <div className="tv-slider-header">
                      <div>
                        <div className="tv-setting-label">Chiều cao cột Volume:</div>
                        <div className="tv-setting-sublabel">Tỷ lệ so với chiều cao biểu đồ nến</div>
                      </div>
                      <span className="tv-slider-badge">{volHeightRatio}%</span>
                    </div>
                    <input
                      type="range"
                      min="10"
                      max="35"
                      step="1"
                      value={volHeightRatio}
                      onChange={(e) => setVolHeightRatio(Number(e.target.value))}
                      className="tv-slider-input"
                    />
                    <div className="tv-slider-ticks">
                      <span>10% (Gọn gàng)</span>
                      <span>18% (Chuẩn TradingView)</span>
                      <span>35% (Lớn)</span>
                    </div>
                  </div>

                  <div className="tv-slider-card">
                    <div className="tv-slider-header">
                      <div>
                        <div className="tv-setting-label">Độ đậm / Độ trong suốt:</div>
                        <div className="tv-setting-sublabel">Giúp nhìn xuyên thấu nến hoặc nổi bật cột vol</div>
                      </div>
                      <span className="tv-slider-badge">{volOpacity}%</span>
                    </div>
                    <input
                      type="range"
                      min="30"
                      max="100"
                      step="5"
                      value={volOpacity}
                      onChange={(e) => setVolOpacity(Number(e.target.value))}
                      className="tv-slider-input"
                    />
                    <div className="tv-slider-ticks">
                      <span>30% (Mờ nhẹ)</span>
                      <span>65% (Rõ nét cân đối)</span>
                      <span>100% (Đậm đặc)</span>
                    </div>
                  </div>
                </div>
              )}

              {/* Các chỉ báo khác */}
              {!['MA', 'EMA', 'BOLL', 'RSI', 'MACD', 'VOL'].includes(indName) && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                  <div className="tv-section-label">Tham số cấu hình ({indName}):</div>
                  {calcParams.map((p, idx) => (
                    <div key={idx} className="tv-setting-row">
                      <div className="tv-setting-label">Tham số {idx + 1}</div>
                      <div className="tv-setting-input-group">
                        <input
                          type="number"
                          step="any"
                          className="tv-setting-input"
                          value={p}
                          onChange={(e) => handleParamChange(idx, e.target.value)}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </>
          ) : (
            /* Tab Hướng dẫn & Ý nghĩa */
            <div className="tv-ind-about-wrap">
              <div className="tv-ind-about-box">
                <div className="tv-ind-about-title">
                  {getIndicatorFullName()}
                </div>
                {indName === 'MA' && (
                  <div>
                    Đường <strong>Moving Average (MA)</strong> làm mượt dữ liệu giá trong quá khứ để xác định xu hướng thị trường:
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li><strong>MA10 / MA20:</strong> Xác định xu hướng ngắn hạn, hỗ trợ lướt sóng.</li>
                      <li><strong>MA50:</strong> Ngưỡng hỗ trợ/kháng cự trung hạn rất quan trọng đối với cổ phiếu VN.</li>
                      <li><strong>MA100 / MA200:</strong> Xác định xu hướng dài hạn (Golden Cross / Death Cross).</li>
                    </ul>
                  </div>
                )}
                {indName === 'EMA' && (
                  <div>
                    <strong>Exponential Moving Average (EMA)</strong> đặt trọng số cao hơn vào các phiên gần nhất, phản ứng nhanh hơn MA thông thường và giảm độ trễ khi thị trường biến động mạnh.
                  </div>
                )}
                {indName === 'BOLL' && (
                  <div>
                    <strong>Bollinger Bands</strong> kết hợp dải trung bình động ở giữa và 2 dải biên độ lệch chuẩn:
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li>Khi dải thắt nút cổ chai: Báo hiệu sắp có biến động giá cực mạnh bùng nổ.</li>
                      <li>Giá chạm dải trên: Vùng kháng cự; Chạm dải dưới: Vùng hỗ trợ quá bán.</li>
                    </ul>
                  </div>
                )}
                {indName === 'RSI' && (
                  <div>
                    <strong>RSI (Chỉ số sức mạnh tương đối)</strong> đo lường tốc độ và sự thay đổi của biến động giá:
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li><strong>Trên 70:</strong> Vùng Quá mua (Overbought) - Cảnh báo khả năng đảo chiều giảm.</li>
                      <li><strong>Dưới 30:</strong> Vùng Quá bán (Oversold) - Cơ hội hồi phục bắt đáy.</li>
                    </ul>
                  </div>
                )}
                {indName === 'MACD' && (
                  <div>
                    <strong>MACD</strong> gồm đường MACD, đường Signal và Histogram:
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li>Đường MACD cắt lên trên Signal: Tín hiệu Mua (Bullish).</li>
                      <li>Đường MACD cắt xuống dưới Signal: Tín hiệu Bán (Bearish).</li>
                    </ul>
                  </div>
                )}
                {indName === 'VOL' && (
                  <div>
                    <strong>Khối lượng chân nến:</strong> Vẽ trực tiếp cột Volume ở 18% chân nến tương tự TradingView, cho phép đọc khối lượng kèm hành động giá Price Action trực quan mà không chiếm diện tích màn hình.
                  </div>
                )}
                {indName === 'SUPERTREND' && (
                  <div>
                    <strong>SuperTrend (Olivier Seban):</strong>
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li><strong>Dải Xanh (#089981) nằm dưới nến:</strong> Xu hướng TĂNG chủ đạo. Báo hiệu Mua và nắm giữ cổ phiếu.</li>
                      <li><strong>Dải Đỏ (#f23645) nằm trên nến:</strong> Xu hướng GIẢM chủ đạo. Báo hiệu Bán hoặc chốt lời / cắt lỗ.</li>
                    </ul>
                  </div>
                )}
                {indName === 'VOLUME_PROFILE' && (
                  <div>
                    <strong>Volume Profile (Kháng cự &amp; Hỗ trợ Volume):</strong>
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li><strong>Đường POC (Vàng nét đứt):</strong> Mức giá có khối lượng giao dịch lớn nhất (vùng hỗ trợ / kháng cự cực mạnh).</li>
                      <li><strong>Dải VAH - VAL:</strong> Vùng giá trị tập trung 70% khối lượng giao dịch của toàn bộ phiên quan sát.</li>
                    </ul>
                  </div>
                )}
                {indName === 'ICHIMOKU' && (
                  <div>
                    <strong>Mây Ichimoku Kinko Hyo:</strong>
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li><strong>Giá nằm trên Mây Kumo:</strong> Xu hướng Tăng mạnh (Bullish).</li>
                      <li><strong>Giá nằm dưới Mây Kumo:</strong> Xu hướng Giảm mạnh (Bearish).</li>
                      <li><strong>Đường Tenkan cắt lên Kijun:</strong> Điểm mua gia tăng tỷ trọng.</li>
                    </ul>
                  </div>
                )}
                {indName === 'VWAP' && (
                  <div>
                    <strong>VWAP (Volume Weighted Average Price):</strong> Giá bình quân gia quyền theo khối lượng. Giá trên VWAP thể hiện phe Mua kiểm soát; Giá dưới VWAP thể hiện phe Bán chiếm ưu thế.
                  </div>
                )}
                {indName === 'MFI' && (
                  <div>
                    <strong>MFI (Chỉ số dòng tiền):</strong> Kết hợp Giá và Khối lượng để phát hiện phân kỳ dòng tiền. MFI &gt; 80 là vùng Quá mua, MFI &lt; 20 là vùng Quá bán tích lũy.
                  </div>
                )}
                {indName === 'SQUEEZE_MOMENTUM' && (
                  <div>
                    <strong>Squeeze Momentum Indicator [LazyBear] (Top #1 TradingView):</strong>
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li><strong>Chấm Đỏ giữa trục 0:</strong> Trạng thái Nén chặt (Squeeze ON) - Bollinger Bands nằm trong Keltner Channels, cổ phiếu đang gom hàng nén biên độ.</li>
                      <li><strong>Chấm Xanh lá giữa trục 0:</strong> Trạng thái Bung nén (Squeeze FIRED) - Giải phóng năng lượng tích lũy, bắt đầu pha bùng nổ theo xu hướng.</li>
                      <li><strong>Cột Xanh ngọc (#00e676):</strong> Động lượng TĂNG mạnh mẽ.</li>
                      <li><strong>Cột Đỏ (#ff1744):</strong> Động lượng GIẢM mạnh mẽ.</li>
                    </ul>
                  </div>
                )}
                {indName === 'WAVETREND' && (
                  <div>
                    <strong>WaveTrend Oscillator [LazyBear] (Top #3 TradingView):</strong>
                    <ul style={{ paddingLeft: '20px', marginTop: '6px', listStyleType: 'disc' }}>
                      <li><strong>WT1 cắt lên WT2 tại vùng &lt; -50:</strong> Tín hiệu Mua đảo chiều chân sóng (Golden Cross Quá Bán).</li>
                      <li><strong>WT1 cắt xuống WT2 tại vùng &gt; +50:</strong> Tín hiệu Bán chốt lời vùng đỉnh (Death Cross Quá Mua).</li>
                    </ul>
                  </div>
                )}
                {!['MA', 'EMA', 'BOLL', 'RSI', 'MACD', 'VOL', 'SUPERTREND', 'VOLUME_PROFILE', 'ICHIMOKU', 'VWAP', 'MFI', 'SQUEEZE_MOMENTUM', 'WAVETREND'].includes(indName) && (
                  <div>
                    {catalogMeta?.description ? (
                      <>
                        <p style={{ margin: '0 0 8px' }}>{catalogMeta.description}</p>
                        {catalogMeta.author && (
                          <div style={{ fontSize: '12px', opacity: 0.85, marginBottom: '6px' }}>
                            Tác giả / Nguồn: <strong>{catalogMeta.author}</strong> · Vị trí:{' '}
                            <strong>{catalogMeta.isOverlay ? 'Trên biểu đồ nến' : 'Khung phụ'}</strong>
                          </div>
                        )}
                        {Array.isArray(catalogMeta.tags) && catalogMeta.tags.length > 0 && (
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '6px' }}>
                            {catalogMeta.tags.map((t) => (
                              <span key={t} className="tv-mini-tag">{t}</span>
                            ))}
                          </div>
                        )}
                      </>
                    ) : (
                      <p style={{ margin: 0 }}>
                        Chỉ báo kỹ thuật <strong>{indName}</strong>. Bạn có thể tinh chỉnh tham số tại tab <strong>Đầu vào (Inputs)</strong> hoặc nhấn <strong>Mặc định</strong> để khôi phục thông số chuẩn.
                      </p>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="tv-settings-footer">
          <button
            type="button"
            className="tv-btn-ghost"
            onClick={handleResetDefault}
            title="Khôi phục thông số chuẩn"
          >
            <RotateCcw size={14} />
            <span>Mặc định</span>
          </button>

          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <button
              type="button"
              className="tv-btn-outline"
              onClick={onClose}
            >
              Hủy
            </button>
            <button
              type="button"
              className="tv-btn-primary"
              onClick={handleApply}
            >
              <Check size={16} />
              <span>Áp dụng</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
