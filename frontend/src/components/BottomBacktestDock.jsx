import React, { useState, useMemo, useRef, useEffect } from 'react'
import {
  Play,
  X,
  Minus,
  Maximize2,
  Minimize2,
  TrendingUp,
  Sliders,
  FileText,
  LineChart,
  CheckCircle2,
  Sparkles,
  Search,
  RotateCcw,
  Trophy,
  Download,
  MapPin,
  BookmarkPlus,
  Check,
  Wand2,
  Star,
} from 'lucide-react'
import { executeBacktest, rankBacktestStrategies } from '../api/stockApi'
import { isGlobalSymbol, isCryptoSymbol, getPricePrecision } from '../utils/marketMeta'
import {
  loadSavedBacktestTemplates,
  saveBacktestTemplate,
  deleteBacktestTemplate,
  generateStrategyNameSuggestions,
} from '../utils/strategyPresetsStorage'

function formatMoney(val, currency = 'VND') {
  const num = Number(val || 0)
  if (!Number.isFinite(num)) return currency === 'VND' ? '0 VND' : currency === 'USD' ? '$0.00' : `0.00 ${currency}`
  const neg = num < 0
  const abs = Math.abs(num)
  if (currency === 'VND') {
    return `${neg ? '-' : ''}${new Intl.NumberFormat('vi-VN').format(Math.round(abs))} VND`
  }
  const formatted = new Intl.NumberFormat('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(abs)
  return currency === 'USD' ? `${neg ? '-' : ''}$${formatted}` : `${neg ? '-' : ''}${formatted} ${currency}`
}

function formatTradePrice(val, symbol = '') {
  if (val == null) return '--'
  const num = Number(val)
  const prec = getPricePrecision(symbol, Math.abs(num))
  const locale = isGlobalSymbol(symbol) ? 'en-US' : 'vi-VN'
  return new Intl.NumberFormat(locale, {
    minimumFractionDigits: prec,
    maximumFractionDigits: prec,
  }).format(num)
}

function EquitySparkline({ curve, currency = 'VND' }) {
  const values = Array.isArray(curve)
    ? curve.map((c) => Number(c?.equity)).filter((v) => Number.isFinite(v))
    : []
  if (values.length < 2) return null
  const width = 820
  const height = 165
  const min = Math.min(...values)
  const max = Math.max(...values)
  const span = max - min

  const coords = values.map((v, idx) => {
    const x = (idx / (values.length - 1)) * width
    const y = span === 0 ? height / 2 : height - ((v - min) / span) * (height - 28) - 14
    return { x, y }
  })
  const points = coords.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')
  const areaPoints = `0,${height} ${points} ${width},${height}`

  const isProfit = values[values.length - 1] >= values[0]
  const stroke = isProfit ? '#089981' : '#f23645'
  const gradId = isProfit ? 'eqGradPos' : 'eqGradNeg'

  return (
    <div className="tv-equity-chart-box">
      <div className="tv-sparkline-title" style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
        <span>
          Đường cong vốn: <strong>{formatMoney(values[0], currency)}</strong> ➔{' '}
          <strong style={{ color: stroke }}>{formatMoney(values[values.length - 1], currency)}</strong>
        </span>
        <span style={{ fontSize: 11, color: '#787b86' }}>
          Đỉnh: {formatMoney(max, currency)} · Đáy: {formatMoney(min, currency)}
        </span>
      </div>
      <svg viewBox={`0 0 ${width} ${height}`} className="tv-equity-svg">
        <defs>
          <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={stroke} stopOpacity="0.28" />
            <stop offset="100%" stopColor={stroke} stopOpacity="0.02" />
          </linearGradient>
        </defs>
        <polygon fill={`url(#${gradId})`} points={areaPoints} />
        <polyline fill="none" stroke={stroke} strokeWidth="2.4" points={points} />
      </svg>
    </div>
  )
}

// 100% of all 66 tradable chart indicators grouped cleanly
export const BACKTEST_OVERLAY_INDICATORS = [
  { id: 'SUPERTREND', label: 'SuperTrend (ATR)', kind: 'core', field: 'use_supertrend' },
  { id: 'UT_BOT', label: 'UT Bot [QuantNomad]', kind: 'extra' },
  { id: 'HULL_SUITE', label: 'Hull Suite [InSilico]', kind: 'extra' },
  { id: 'ALPHA_TREND', label: 'AlphaTrend [Kivanc]', kind: 'extra' },
  { id: 'HALF_TREND', label: 'HalfTrend [Everget]', kind: 'extra' },
  { id: 'SSL_CHANNEL', label: 'SSL Channel', kind: 'extra' },
  { id: 'ICHIMOKU', label: 'Mây Ichimoku', kind: 'extra' },
  { id: 'KELTNER', label: 'Keltner Channels', kind: 'extra' },
  { id: 'KELTNER_BO', label: 'Keltner Breakout (2×ATR)', kind: 'extra' },
  { id: 'DONCHIAN', label: 'Donchian (Turtle)', kind: 'extra' },
  { id: 'VWAP', label: 'VWAP', kind: 'extra' },
  { id: 'MA', label: 'MA (20 / 50)', kind: 'extra' },
  { id: 'EMA', label: 'EMA (12 / 26)', kind: 'extra' },
  { id: 'TEMA', label: 'TEMA (20 / 50)', kind: 'extra' },
  { id: 'DEMA', label: 'DEMA (20 / 50)', kind: 'extra' },
  { id: 'ZLMA', label: 'Zero-Lag MA', kind: 'extra' },
  { id: 'MCGINLEY', label: 'McGinley Dynamic', kind: 'extra' },
  { id: 'ALLIGATOR', label: 'Williams Alligator', kind: 'extra' },
  { id: 'BOLL', label: 'Bollinger Bands', kind: 'extra' },
  { id: 'SAR', label: 'Parabolic SAR', kind: 'extra' },
]

export const BACKTEST_CORE_SUB_INDICATORS = [
  { id: 'SQUEEZE_MOMENTUM', label: 'Squeeze Mom (#1 TV)', kind: 'core', field: 'use_squeeze' },
  { id: 'WAVETREND', label: 'WaveTrend (#3 TV)', kind: 'core', field: 'use_wavetrend' },
  { id: 'CM_MACD_MTF', label: 'CM MACD MTF', kind: 'core', field: 'use_macd' },
  { id: 'ADX_DI', label: 'ADX & DI', kind: 'core', field: 'use_adx' },
  { id: 'WEIS_WAVE', label: 'Weis Wave Vol', kind: 'core', field: 'use_weis_wave' },
]

export const BACKTEST_EXTRA_INDICATORS = [
  { id: 'QQE_MOD', label: 'QQE Mod [Mihkel00]' },
  { id: 'WAE', label: 'Waddah Attar [LazyBear]' },
  { id: 'CONNORS_RSI', label: 'Connors RSI [Pullback]' },
  { id: 'RSI2', label: 'RSI(2) Quant [Connors]' },
  { id: 'ZSCORE', label: 'Z-Score [QuantNomad]' },
  { id: 'FISHER', label: 'Fisher Transform [Ehlers]' },
  { id: 'COPPOCK', label: 'Coppock Curve' },
  { id: 'CHAIKIN_OSC', label: 'Chaikin Osc' },
  { id: 'KVO', label: 'Klinger Vol (KVO)' },
  { id: 'PPO', label: 'PPO (12/26/9)' },
  { id: 'DPO', label: 'Detrended (DPO)' },
  { id: 'AROON', label: 'Aroon Up/Down' },
  { id: 'BOP', label: 'Balance of Power' },
  { id: 'MASS_INDEX', label: 'Mass Index' },
  { id: 'EOM', label: 'Ease of Movement' },
  { id: 'SMI', label: 'Stoch Mom (SMI)' },
  { id: 'RMI', label: 'Relative Mom (RMI)' },
  { id: 'AC_OSC', label: 'Accelerator (AC)' },
  { id: 'PMO', label: 'DecisionPoint PMO' },
  { id: 'LINREG_SLOPE', label: 'LinReg Slope' },
  { id: 'AD_LINE', label: 'A/D Line [Chaikin]' },
  { id: 'STOCH_RSI', label: 'StochRSI' },
  { id: 'WILLIAMS_VIX_FIX', label: 'CM VixFix (Bắt đáy)' },
  { id: 'STC', label: 'Schaff Trend Cycle' },
  { id: 'CMF', label: 'Chaikin Money Flow' },
  { id: 'TSI', label: 'True Strength Index' },
  { id: 'UO', label: 'Ultimate Osc' },
  { id: 'ELDER_RAY', label: 'Elder-Ray' },
  { id: 'CMO', label: 'Chande Mom (CMO)' },
  { id: 'FORCE_INDEX', label: 'Force Index (EFI)' },
  { id: 'CHOP', label: 'Choppiness (CHOP)' },
  { id: 'VORTEX', label: 'Vortex (VI+/VI-)' },
  { id: 'RVI', label: 'Relative Vigor (RVI)' },
  { id: 'ATR', label: 'ATR Volatility' },
  { id: 'CCI', label: 'CCI (20)' },
  { id: 'WR', label: 'Williams %R' },
  { id: 'AO', label: 'Awesome Osc (AO)' },
  { id: 'ROC', label: 'Rate of Change' },
  { id: 'TRIX', label: 'TRIX' },
  { id: 'RSI', label: 'RSI (14)' },
  { id: 'MFI', label: 'MFI (Dòng tiền)' },
  { id: 'OBV', label: 'OBV' },
  { id: 'KDJ', label: 'KDJ' },
]

const ALL_EXTRA_IDS = new Set([
  ...BACKTEST_EXTRA_INDICATORS.map((x) => x.id),
  ...BACKTEST_OVERLAY_INDICATORS.filter((x) => x.kind === 'extra').map((x) => x.id),
])

const STRATEGY_PRESETS = [
  {
    id: 'bot_gold_4h1d_keltner',
    title: '🏆 TOP 1 Bot V3.4 · Vàng & Bạc (5CB + CHOP<58 + Anti-Chase · 4h+1D)',
    tag: 'WR 67.7% · x8 · 2 Chiều',
    desc: 'Siêu bộ Bot V3.4 Vàng & Bạc: 5CB≥4/5 + CHOP<58 + Anti-Chase≤2.5ATR + BullMR/BearMR + Khiên DXY/TNX · 4h+1D · SL 2×ATR + BE/PYR1× + Trail 5×@4R',
    color: '#eab308',
    patch: {
      interval: '4h',
      use_macd: true,
      use_weis_wave: true,
      extra_indicators: ['BOLL', 'SAR', 'TSI', 'CHOP', 'RSI2', 'CONNORS_RSI'],
      combine_mode: 'MAJORITY',
      use_ma100_filter: false,
      use_golden_cross: false,
      use_vni_regime: false,
      core5_gate_window: 0,
      trade_direction: 'BOTH',
      htf_trend_filter: '1D',
      exit_mode: 'atr_only',
      stop_loss_pct: 0,
      take_profit_pct: 0,
      trailing_stop_pct: 0,
      atr_sl_mult: 2.0,
      atr_tp_mult: 0,
      leverage: 8,
      funding_rate_8h: 0.00005,
      sl_on_close: false,
    },
  },
  {
    id: 'bot_crypto_1d_supertrend',
    title: '🥈 TOP 2 Bot V3.4 · Crypto 1D 2 Chiều (ST + Vol≥1× + StepSL + TP4R)',
    tag: 'WR 63.1% · PF 4.01 · x2',
    desc: 'Siêu bộ Bot V3.4 Crypto Top-50: LONG SuperTrend + Vol≥1× + RSI2<12 MR · SHORT BearEMA20/ST↓ (SL 2×ATR, TP +4R + MFE 60%) · Cắt lỗ bậc thang StepSL (+1R→-0.4R)',
    color: '#38bdf8',
    patch: {
      interval: '1D',
      use_supertrend: true,
      extra_indicators: ['RSI2'],
      combine_mode: 'MAJORITY',
      use_ma100_filter: false,
      use_golden_cross: false,
      use_vni_regime: false,
      core5_gate_window: 0,
      trade_direction: 'BOTH',
      htf_trend_filter: '1W',
      exit_mode: 'supertrend',
      stop_loss_pct: 0,
      take_profit_pct: 0,
      trailing_stop_pct: 0,
      atr_sl_mult: 2.0,
      atr_tp_mult: 0,
      leverage: 2,
      funding_rate_8h: 0.0001,
      sl_on_close: false,
    },
  },
  {
    id: 'us_mega15_1d_rsi2',
    title: '🥉 TOP 3 Bot V3.4 · Cổ phiếu Mỹ 1D (ADX≥22 + RSI2<20 + CRSI<18 + CMF)',
    tag: 'WR 69.7% · PF 2.55 · x2',
    desc: 'Siêu bộ Bot V3.4 Cổ phiếu Mỹ Exness 104 mã: >EMA50 + Golden Cross + Wilder ADX≥22 + ATR≤5% + RSI2<20 + CRSI<18 + CMF>0 · Thoát chuẩn Larry Williams Close > High[-1]',
    color: '#10b981',
    patch: {
      interval: '1D',
      use_adx: true,
      adx_threshold: 22,
      extra_indicators: ['CMF', 'RSI2', 'CONNORS_RSI'],
      use_ma100_filter: false,
      use_golden_cross: true,
      use_vni_regime: false,
      core5_gate_window: 0,
      trade_direction: 'LONG',
      htf_trend_filter: '',
      exit_mode: 'sma5_rebound',
      stop_loss_pct: 0,
      take_profit_pct: 0,
      trailing_stop_pct: 0,
      atr_sl_mult: 2.5,
      atr_tp_mult: 0,
      leverage: 2,
      funding_rate_8h: 0.00006,
      sl_on_close: false,
    },
  },
  {
    id: 'vn_sniper_1d',
    title: '🏅 TOP 4 Bot V3.6 · Cổ phiếu VN Bắn Tỉa (BE@+5% + Chandelier 2.0×ATR)',
    tag: 'PF 3.68 · +13.1%/yr · T+2.5',
    desc: 'Chuẩn V3.6 trên 49 mã VN thanh khoản (6Y · 0% Margin): VNI>MA50 + 5CB(20p)≥3 + MA100 + OBV + Z≤-1.5 · Thoát Hòa vốn @+5% (+0.5%) + Chandelier Trail 2.0×ATR (bỏ trần TP +20%, SL đóng cửa -7%) — PF IS 3.68 / OOS 3.67!',
    color: '#22c55e',
    patch: {
      interval: '1D',
      extra_indicators: ['OBV', 'ZSCORE'],
      use_ma100_filter: true,
      use_golden_cross: false,
      use_vni_regime: true,
      core5_gate_window: 20,
      trade_direction: 'LONG',
      htf_trend_filter: '',
      exit_mode: 'chandelier_2atr',
      stop_loss_pct: 7,
      take_profit_pct: 0,
      trailing_stop_pct: 0,
      atr_sl_mult: 0,
      atr_tp_mult: 0,
      leverage: 1,
      funding_rate_8h: 0,
      sl_on_close: true,
    },
  },
  {
    id: 'bot_crypto_4h1d_2way',
    title: '⚠️ Thử nghiệm · Crypto 4h+1D Mean-Rev (OBV + Z-Score)',
    tag: 'Tham khảo · Kém hơn TOP 2',
    desc: 'Bản thử nghiệm khung 4h (phí & nhiễu cao hơn nhiều so với TOP 2 Bot V3.4 1D). Giữ lại để đối chiếu.',
    color: '#a855f7',
    patch: {
      interval: '4h',
      extra_indicators: ['OBV', 'ZSCORE'],
      use_ma100_filter: true,
      use_golden_cross: false,
      use_vni_regime: false,
      core5_gate_window: 0,
      trade_direction: 'BOTH',
      htf_trend_filter: '1D',
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 0,
      take_profit_pct: 0,
      trailing_stop_pct: 0,
      atr_sl_mult: 2.5,
      atr_tp_mult: 0,
      leverage: 2,
      funding_rate_8h: 0.0001,
      sl_on_close: true,
    },
  },
  {
    id: 'sniper_gc_vni_obv_zscore',
    title: 'Siêu Bắn Tỉa: GC + VNI>MA50 + OBV + Z-Score',
    tag: 'Win 90% · PF 7.0',
    desc: 'Offer #1: Golden Cross (MA50>200) + VN-Index > MA50 + OBV + Z-Score quá bán (SL đóng cửa 7%, Max DD 2.1%)',
    color: '#10b981',
    patch: {
      extra_indicators: ['OBV', 'ZSCORE'],
      use_ma100_filter: false,
      use_golden_cross: true,
      use_vni_regime: true,
      core5_gate_window: 0,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'sniper_vni_core5_obv_zscore',
    title: 'Bắn Tỉa 5CB: VNI>MA50 + 5CB(20p) + OBV + Z-Score',
    tag: 'Win 88% · DD 2%',
    desc: 'Offer #1 (Giữ 5 chỉ báo): VN-Index > MA50 + 5 chỉ báo ≥4/5 (20p) + MA100 + OBV + Z-Score (SL đóng cửa 7%)',
    color: '#059669',
    patch: {
      extra_indicators: ['OBV', 'ZSCORE'],
      use_ma100_filter: true,
      use_golden_cross: false,
      use_vni_regime: true,
      core5_gate_window: 20,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'gc_core5_obv_zscore',
    title: 'Lọc kép GC: 5CB(20p) + MA50>200 + OBV + Z-Score',
    tag: 'Win 80% · PF 3.1',
    desc: 'Offer #2 (Giữ 5 chỉ báo): Golden Cross + 5 chỉ báo ≥4/5 (20p) + OBV + Z-Score (SL đóng cửa 7%, ổn định 2023–2026)',
    color: '#22c55e',
    patch: {
      extra_indicators: ['OBV', 'ZSCORE'],
      use_ma100_filter: false,
      use_golden_cross: true,
      use_vni_regime: false,
      core5_gate_window: 20,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'gc_obv_zscore',
    title: 'Golden Cross (MA50>200) + OBV + Z-Score',
    tag: 'Win 79% · PF 3.3',
    desc: 'Offer #2 (Toàn diện nhất): Golden Cross dài hạn + OBV + Z-Score — PF 3.32, lãi +5.5%/mã (SL đóng cửa 7%)',
    color: '#14b8a6',
    patch: {
      extra_indicators: ['OBV', 'ZSCORE'],
      use_ma100_filter: false,
      use_golden_cross: true,
      use_vni_regime: false,
      core5_gate_window: 0,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'gc_cmf_rsi2',
    title: 'Quant RSI(2) < 5: GC + CMF + RSI(2) (Chốt SMA5)',
    tag: 'Win 66% · DD 6%',
    desc: 'Offer #3 (Nhiều lệnh an toàn): Golden Cross + CMF dương + RSI(2) < 5, chốt nhanh khi hồi vượt SMA(5) — PF 1.60, DD 6.1%',
    color: '#34d399',
    patch: {
      extra_indicators: ['CMF', 'RSI2'],
      use_ma100_filter: false,
      use_golden_cross: true,
      use_vni_regime: false,
      core5_gate_window: 0,
      exit_mode: 'sma5_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'hybrid_core5_cmf_wr',
    title: 'Lọc kép Cân bằng: 5 chỉ báo (20p) + CMF + WR',
    tag: 'Win 65% · 145 lệnh',
    desc: 'Lọc kép 2 tầng: 5 chỉ báo ≥4/5 (20p) + MA100 + dòng tiền CMF + Williams %R (SL đóng cửa 7%, cân bằng số lệnh & lãi)',
    color: '#22c55e',
    patch: {
      extra_indicators: ['CMF', 'WR'],
      use_ma100_filter: true,
      core5_gate_window: 20,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'hybrid_core5_adl_wr',
    title: 'Lọc kép An toàn: 5 chỉ báo (20p) + A/D Line + WR',
    tag: 'Win 66% · DD 11%',
    desc: 'Lọc kép 2 tầng: 5 chỉ báo ≥4/5 (20p) + MA100 + tích lũy A/D Line + Williams %R (SL đóng cửa 7%)',
    color: '#34d399',
    patch: {
      extra_indicators: ['AD_LINE', 'WR'],
      use_ma100_filter: true,
      core5_gate_window: 20,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'pullback_obv_zscore',
    title: 'MA100 + OBV + Z-Score (SL đóng cửa 7%)',
    tag: 'Win 76% · PF 2.53',
    desc: 'Pullback định lượng Z-Score + dòng tiền OBV + MA100 + cắt lỗ đóng cửa 7% (hiệu suất cao nhất sàn VN)',
    color: '#14b8a6',
    patch: {
      extra_indicators: ['OBV', 'ZSCORE'],
      use_ma100_filter: true,
      core5_gate_window: 0,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'pullback_adl_wr',
    title: 'MA100 + A/D Line + Williams %R',
    tag: 'Win 67% · PF 1.36',
    desc: 'Tích lũy A/D Line + bắt nhịp chỉnh Williams %R + cắt lỗ đóng cửa 7%',
    color: '#06b6d4',
    patch: {
      extra_indicators: ['AD_LINE', 'WR'],
      use_ma100_filter: true,
      core5_gate_window: 0,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'pullback_cmf_wr',
    title: 'MA100 + CMF + Williams %R',
    tag: 'Win 65% · Lãi tốt',
    desc: 'Dòng tiền CMF dương + bắt nhịp chỉnh Williams %R ≤ -80 + cắt lỗ đóng cửa 7%',
    color: '#38bdf8',
    patch: {
      extra_indicators: ['CMF', 'WR'],
      use_ma100_filter: true,
      core5_gate_window: 0,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'user_5_bb_sar_macd_ww_tsi',
    title: '5 chỉ báo + SuperTrend + MA100 (Gồng sóng)',
    tag: 'Thoát SuperTrend',
    desc: 'BB + SAR + CM MACD MTF + Weis Wave + TSI + SuperTrend — thoát khi SuperTrend đảo chiều để chống bán non 93% lệnh',
    color: '#2962ff',
    patch: {
      use_macd: true,
      use_weis_wave: true,
      use_supertrend: true,
      extra_indicators: ['BOLL', 'SAR', 'TSI'],
      combine_mode: 'MAJORITY',
      use_ma100_filter: true,
      core5_gate_window: 0,
      exit_mode: 'supertrend',
      stop_loss_pct: 7,
      trailing_stop_pct: 8,
      take_profit_pct: 0,
      sl_on_close: true,
    },
  },
  {
    id: 'supertrend_wr',
    title: 'SuperTrend + Williams %R',
    tag: 'Win 63% · Nhiều lệnh',
    desc: 'SuperTrend xanh giữ xu hướng + vào lệnh giá rẻ khi WR quá bán (SL đóng cửa 7%)',
    color: '#818cf8',
    patch: {
      use_supertrend: true,
      extra_indicators: ['WR'],
      use_ma100_filter: true,
      core5_gate_window: 0,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 7,
      trailing_stop_pct: 0,
      take_profit_pct: 20,
      sl_on_close: true,
    },
  },
  {
    id: 'supertrend_pure',
    title: 'SuperTrend ATR (Gồng sóng)',
    tag: 'Bám trend thuần',
    desc: 'Bám sóng lớn + Trailing Stop 8% không chặn trần TP',
    color: '#f59e0b',
    patch: {
      use_supertrend: true,
      st_period: 10,
      st_mult: 3.0,
      use_ma100_filter: false,
      core5_gate_window: 0,
      exit_mode: 'supertrend',
      stop_loss_pct: 7,
      trailing_stop_pct: 8,
      take_profit_pct: 0,
      sl_on_close: true,
    },
  },
  {
    id: 'ichimoku_trend',
    title: 'Mây Ichimoku + OBV',
    tag: 'Xu hướng',
    desc: 'Giá vượt mây Kumo + dòng tiền OBV dương, cắt lỗ chặt 5%',
    color: '#a855f7',
    patch: {
      extra_indicators: ['ICHIMOKU', 'OBV'],
      use_ma100_filter: false,
      exit_mode: 'selected_bearish',
      stop_loss_pct: 5,
      trailing_stop_pct: 8,
      take_profit_pct: 0,
    },
  },
  {
    id: 'combo_classic',
    title: 'MACD + ADX + Weis Wave',
    tag: 'Cân bằng',
    desc: 'Xác nhận sóng + dòng tiền mạnh',
    color: '#60a5fa',
    patch: { use_macd: true, use_adx: true, use_weis_wave: true, use_ma100_filter: false, exit_mode: 'macd_or_di' },
  },
  {
    id: 'ut_bot_qqe',
    title: 'UT Bot + QQE Mod',
    tag: 'Community Top',
    desc: 'Bộ đôi nổi tiếng TradingView (QuantNomad + Mihkel00) bám sóng cực mượt',
    color: '#2dd4bf',
    patch: {
      extra_indicators: ['UT_BOT', 'QQE_MOD'],
      use_ma100_filter: false,
      exit_mode: 'selected_bearish',
      stop_loss_pct: 6,
      trailing_stop_pct: 8,
      take_profit_pct: 0,
    },
  },
  {
    id: 'pullback_connors_rsi',
    title: 'MA100 + OBV + Connors RSI',
    tag: 'Pullback Pro',
    desc: 'Bắt đáy ngắn hạn theo Larry Connors trong xu hướng tăng có dòng tiền OBV',
    color: '#34d399',
    patch: {
      extra_indicators: ['OBV', 'CONNORS_RSI'],
      use_ma100_filter: true,
      exit_mode: 'pullback_rebound',
      stop_loss_pct: 6,
      trailing_stop_pct: 0,
      take_profit_pct: 0,
    },
  },
  {
    id: 'hull_alpha',
    title: 'Hull Suite + AlphaTrend',
    tag: 'Xu hướng TV',
    desc: 'Kết hợp InSilico Hull Suite & KivancOzbilgic AlphaTrend chống nhiễu sideway',
    color: '#fb923c',
    patch: {
      extra_indicators: ['HULL_SUITE', 'ALPHA_TREND'],
      use_ma100_filter: false,
      exit_mode: 'selected_bearish',
      stop_loss_pct: 6,
      trailing_stop_pct: 8,
      take_profit_pct: 0,
    },
  },
  {
    id: 'vix_fix',
    title: 'CM VixFix Bắt đáy',
    tag: 'Đảo chiều',
    desc: 'Bắt điểm hoảng loạn tạo đáy',
    color: '#ec4899',
    patch: { extra_indicators: ['WILLIAMS_VIX_FIX'], use_ma100_filter: false, exit_mode: 'selected_bearish' },
  },
]

const DATE_PRESETS = [
  { id: '6M', label: '6T', days: 180 },
  { id: '1Y', label: '1N', days: 365 },
  { id: '2Y', label: '2N', days: 730 },
  { id: '3Y', label: '3N', days: 1095 },
  { id: '5Y', label: '5N', days: 1825 },
]

function dateMinusDays(days) {
  const d = new Date(Date.now() - days * 86400000)
  return d.toISOString().slice(0, 10)
}

export default function BottomBacktestDock({
  activeSymbol,
  isOpen,
  onClose,
  activeIndicators = [],
  showChartMarkers = false,
  onToggleChartMarkers,
  embeddedMobile = false,
}) {
  const [windowMode, setWindowMode] = useState('normal') // 'normal', 'minimized', 'maximized'
  const [activeTab, setActiveTab] = useState('OVERVIEW') // 'OVERVIEW', 'TRADES', 'EQUITY', 'RANK', 'SETTINGS'
  const [indSearch, setIndSearch] = useState('')
  const [rankLoading, setRankLoading] = useState(false)
  const [rankData, setRankData] = useState(null)

  const initialSym = activeSymbol || 'VNINDEX'
  const initialIsGlobal = isGlobalSymbol(initialSym)

  const [form, setForm] = useState({
    symbol: initialSym,
    interval: '1D',
    start_date: dateMinusDays(730),
    end_date: new Date().toISOString().slice(0, 10),
    initial_capital: initialIsGlobal ? 10000 : 100000000,
    adx_threshold: 20,
    stop_loss_pct: 7,
    take_profit_pct: 20,
    trailing_stop_pct: 0,
    sl_on_close: true,
    use_ma100_filter: false,
    use_golden_cross: true,
    use_vni_regime: false,
    core5_gate_window: 20,
    trade_direction: initialIsGlobal ? 'BOTH' : 'LONG',
    htf_trend_filter: '',
    atr_sl_mult: 0,
    atr_tp_mult: 0,
    leverage: 1,
    funding_rate_8h: 0,
    exit_mode: 'pullback_rebound',
    combine_mode: 'AND',
    extra_indicators: ['OBV', 'ZSCORE'],
    enforce_t_plus_2: !initialIsGlobal,
    use_macd: false,
    use_adx: false,
    use_weis_wave: false,
    use_supertrend: false,
    use_squeeze: false,
    use_wavetrend: false,
    st_period: 10,
    st_mult: 3.0,
    sqz_length: 20,
    wt_chlen: 10,
    wt_avglen: 21,
  })

  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)

  // User-saved Backtest strategy templates
  const [savedBtTemplates, setSavedBtTemplates] = useState(() => loadSavedBacktestTemplates())
  const [isSavingBtTpl, setIsSavingBtTpl] = useState(false)
  const [btTplDraft, setBtTplDraft] = useState('')
  const [btSaveToast, setBtSaveToast] = useState('')
  const btToastTimerRef = useRef(null)

  useEffect(() => () => {
    if (btToastTimerRef.current) clearTimeout(btToastTimerRef.current)
  }, [])

  const currentIsGlobal = isGlobalSymbol(form.symbol)
  const currentCurrency = isCryptoSymbol(form.symbol) ? 'USDT' : currentIsGlobal ? 'USD' : 'VND'

  // Sync activeSymbol & auto-adapt capital/T+2.5 defaults when crossing VN <-> Global markets
  React.useEffect(() => {
    if (!activeSymbol) return
    setForm((prev) => {
      const prevGlobal = isGlobalSymbol(prev.symbol)
      const nextGlobal = isGlobalSymbol(activeSymbol)
      const patch = { symbol: activeSymbol }
      if (prevGlobal !== nextGlobal) {
        patch.initial_capital = nextGlobal ? 10000 : 100000000
        patch.enforce_t_plus_2 = !nextGlobal
        patch.trade_direction = nextGlobal ? 'BOTH' : 'LONG'
        if (!nextGlobal) {
          patch.leverage = 1
          patch.funding_rate_8h = 0
        }
      }
      return { ...prev, ...patch }
    })
  }, [activeSymbol])

  const activeIndicatorCodes = useMemo(() => {
    const codes = []
    if (form.use_supertrend) codes.push('SUPERTREND')
    if (form.use_squeeze) codes.push('SQUEEZE_MOMENTUM')
    if (form.use_wavetrend) codes.push('WAVETREND')
    if (form.use_macd) codes.push('CM_MACD_MTF')
    if (form.use_adx) codes.push('ADX_DI')
    if (form.use_weis_wave) codes.push('WEIS_WAVE')
    ;(form.extra_indicators || []).forEach((id) => {
      if (id && !codes.includes(id)) codes.push(id)
    })
    return codes
  }, [form])

  const btNameSuggestions = useMemo(
    () =>
      generateStrategyNameSuggestions({
        indicators: activeIndicatorCodes,
        useMa100: Boolean(form.use_ma100_filter),
        exitMode: form.exit_mode,
        interval: form.interval,
        stopLossPct: Number(form.stop_loss_pct) || 0,
        trailingStopPct: Number(form.trailing_stop_pct) || 0,
      }),
    [activeIndicatorCodes, form.use_ma100_filter, form.exit_mode, form.interval, form.stop_loss_pct, form.trailing_stop_pct]
  )

  const handleOpenSaveBtTpl = () => {
    setBtTplDraft(btNameSuggestions[0] || `Chiến lược ${activeStrategyLabels.join(' + ')}`)
    setIsSavingBtTpl(true)
  }

  const handleConfirmSaveBtTpl = () => {
    const name = btTplDraft.trim() || btNameSuggestions[0] || 'Mẫu chiến lược Backtest'
    const patch = {
      interval: form.interval,
      use_macd: Boolean(form.use_macd),
      use_adx: Boolean(form.use_adx),
      use_weis_wave: Boolean(form.use_weis_wave),
      use_supertrend: Boolean(form.use_supertrend),
      use_squeeze: Boolean(form.use_squeeze),
      use_wavetrend: Boolean(form.use_wavetrend),
      extra_indicators: [...(form.extra_indicators || [])],
      use_ma100_filter: Boolean(form.use_ma100_filter),
      use_golden_cross: Boolean(form.use_golden_cross),
      use_vni_regime: Boolean(form.use_vni_regime),
      core5_gate_window: Number(form.core5_gate_window || 0),
      trade_direction: form.trade_direction || 'LONG',
      htf_trend_filter: form.htf_trend_filter || '',
      atr_sl_mult: Number(form.atr_sl_mult || 0),
      atr_tp_mult: Number(form.atr_tp_mult || 0),
      leverage: Number(form.leverage || 1),
      funding_rate_8h: Number(form.funding_rate_8h || 0),
      exit_mode: form.exit_mode,
      combine_mode: form.combine_mode,
      stop_loss_pct: Number(form.stop_loss_pct),
      take_profit_pct: Number(form.take_profit_pct),
      trailing_stop_pct: Number(form.trailing_stop_pct),
      sl_on_close: Boolean(form.sl_on_close),
      adx_threshold: Number(form.adx_threshold),
    }
    const updated = saveBacktestTemplate({
      name,
      indicators: [...activeIndicatorCodes],
      patch,
    })
    setSavedBtTemplates(updated)
    setIsSavingBtTpl(false)
    setBtSaveToast(`Đã lưu mẫu "${name}"`)
    if (btToastTimerRef.current) clearTimeout(btToastTimerRef.current)
    btToastTimerRef.current = setTimeout(() => setBtSaveToast(''), 2600)
  }

  const handleLoadBtTpl = (tpl) => {
    if (!tpl?.patch) return
    setForm((prev) => {
      const merged = {
        ...prev,
        ...tpl.patch,
        extra_indicators: [...(tpl.patch.extra_indicators || [])],
      }
      if (!isGlobalSymbol(merged.symbol)) {
        merged.leverage = 1
        merged.funding_rate_8h = 0
        merged.trade_direction = 'LONG'
      }
      return merged
    })
  }

  const handleDeleteBtTpl = (e, id) => {
    e.stopPropagation()
    setSavedBtTemplates(deleteBacktestTemplate(id))
  }

  // Summary of all currently enabled indicators in the strategy
  const activeStrategyLabels = useMemo(() => {
    const labels = []
    if (form.use_supertrend) labels.push('SuperTrend')
    if (form.use_squeeze) labels.push('Squeeze Mom')
    if (form.use_wavetrend) labels.push('WaveTrend')
    if (form.use_macd) labels.push('MACD MTF')
    if (form.use_adx) labels.push('ADX/DI')
    if (form.use_weis_wave) labels.push('Weis Wave')
    const mapLabel = new Map([
      ...BACKTEST_OVERLAY_INDICATORS.map((x) => [x.id, x.label]),
      ...BACKTEST_EXTRA_INDICATORS.map((x) => [x.id, x.label]),
    ])
    for (const id of form.extra_indicators || []) {
      labels.push(mapLabel.get(id) || id)
    }
    return labels
  }, [form])

  if (!isOpen) return null

  const handleChange = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }))
  }

  const toggleExtraIndicator = (id) => {
    setForm((prev) => {
      const exists = (prev.extra_indicators || []).includes(id)
      const next = exists
        ? prev.extra_indicators.filter((x) => x !== id)
        : [...(prev.extra_indicators || []), id]
      return { ...prev, extra_indicators: next }
    })
  }

  const runWithForm = async (nextForm) => {
    setLoading(true)
    setError('')
    try {
      const sym = (nextForm.symbol || activeSymbol || 'VNINDEX').toUpperCase()
      const payload = {
        ...nextForm,
        symbol: sym,
        interval: nextForm.interval || '1D',
        initial_capital: Number(nextForm.initial_capital),
        adx_threshold: Number(nextForm.adx_threshold),
        st_period: Number(nextForm.st_period) || 10,
        st_mult: Number(nextForm.st_mult) || 3.0,
        sqz_length: Number(nextForm.sqz_length) || 20,
        wt_chlen: Number(nextForm.wt_chlen) || 10,
        wt_avglen: Number(nextForm.wt_avglen) || 21,
        stop_loss_pct: Number(nextForm.stop_loss_pct) / 100,
        take_profit_pct: Number(nextForm.take_profit_pct) / 100,
        trailing_stop_pct: Number(nextForm.trailing_stop_pct || 0) / 100,
        sl_on_close: Boolean(nextForm.sl_on_close),
        use_ma100_filter: Boolean(nextForm.use_ma100_filter),
        use_golden_cross: Boolean(nextForm.use_golden_cross),
        use_vni_regime: Boolean(nextForm.use_vni_regime),
        core5_gate_window: Number(nextForm.core5_gate_window || 0),
        trade_direction: nextForm.trade_direction || 'LONG',
        htf_trend_filter: nextForm.htf_trend_filter || null,
        atr_sl_mult: Number(nextForm.atr_sl_mult || 0),
        atr_tp_mult: Number(nextForm.atr_tp_mult || 0),
        leverage: Number(nextForm.leverage || 1),
        funding_rate_8h: Number(nextForm.funding_rate_8h || 0),
      }
      const data = await executeBacktest(payload)
      setResult(data)
      if (showChartMarkers && onToggleChartMarkers) {
        onToggleChartMarkers(data?.trades || [], data?.symbol || nextForm.symbol, true)
      }
      if (activeTab === 'SETTINGS' || activeTab === 'RANK') {
        setActiveTab('OVERVIEW')
      }
    } catch (err) {
      setError(err?.response?.data?.detail || err.message || 'Lỗi chạy backtest')
    } finally {
      setLoading(false)
    }
  }

  const handleRankStrategies = async () => {
    setRankLoading(true)
    setError('')
    try {
      const res = await rankBacktestStrategies({
        symbol: form.symbol,
        start_date: form.start_date,
        end_date: form.end_date,
        interval: form.interval,
        initial_capital: Number(form.initial_capital),
      })
      setRankData(res)
    } catch (err) {
      setError(err?.response?.data?.detail || err.message || 'Lỗi xếp hạng chiến lược')
    } finally {
      setRankLoading(false)
    }
  }

  const applyRankedStrategy = (strat) => {
    const inds = strat.indicators || []
    const nextForm = {
      ...form,
      use_macd: inds.includes('CM_MACD_MTF'),
      use_adx: inds.includes('ADX_DI'),
      use_weis_wave: inds.includes('WEIS_WAVE'),
      use_supertrend: inds.includes('SUPERTREND'),
      use_squeeze: inds.includes('SQUEEZE_MOMENTUM'),
      use_wavetrend: inds.includes('WAVETREND'),
      extra_indicators: inds.filter((n) => ALL_EXTRA_IDS.has(n)),
      use_ma100_filter: Boolean(strat.use_ma100_filter),
      use_golden_cross: Boolean(strat.use_golden_cross),
      use_vni_regime: Boolean(strat.use_vni_regime),
      core5_gate_window: Number(strat.core5_gate_window || 0),
      trade_direction: strat.trade_direction || 'LONG',
      htf_trend_filter: strat.htf_trend_filter || '',
      atr_sl_mult: Number(strat.atr_sl_mult || 0),
      atr_tp_mult: Number(strat.atr_tp_mult || 0),
      leverage: Number(strat.leverage || 1),
      combine_mode: strat.combine_mode || 'AND',
      exit_mode: strat.exit_mode || (inds.some((n) => ALL_EXTRA_IDS.has(n)) ? 'selected_bearish' : form.exit_mode),
      ...(strat.stop_loss_pct != null ? { stop_loss_pct: Number(strat.stop_loss_pct) } : {}),
      ...(strat.take_profit_pct != null ? { take_profit_pct: Number(strat.take_profit_pct) } : {}),
      ...(strat.trailing_stop_pct != null ? { trailing_stop_pct: Number(strat.trailing_stop_pct) } : {}),
      ...(typeof strat.sl_on_close === 'boolean' ? { sl_on_close: strat.sl_on_close } : {}),
    }
    if (!currentIsGlobal) {
      nextForm.leverage = 1
      nextForm.funding_rate_8h = 0
      nextForm.trade_direction = 'LONG'
    }
    setForm(nextForm)
    runWithForm(nextForm)
  }

  const exportTradesCsv = () => {
    if (!result?.trades || result.trades.length === 0) return
    const header = ['STT', 'Chieu', 'NgayVao', 'NgayThoat', 'KhoiLuong', 'GiaVao', 'GiaThoat', 'PhiThue', 'LaiLo', 'TySuatPct', 'SoNen', 'LyDoThoat']
    const lines = [header.join(',')]
    result.trades.forEach((t, idx) => {
      lines.push(
        [
          idx + 1,
          String(t.side || 'LONG').toUpperCase(),
          t.entry_date,
          t.exit_date,
          t.shares,
          t.entry_price,
          t.exit_price,
          t.fees_and_tax,
          t.net_pnl,
          t.pnl_pct,
          t.holding_bars,
          `"${String(t.exit_reason || '').replace(/"/g, '""')}"`,
        ].join(',')
      )
    })
    const blob = new Blob(['\uFEFF' + lines.join('\n')], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `backtest_${result.symbol || form.symbol}_${form.interval}.csv`
    a.click()
    URL.revokeObjectURL(url)
  }

  const handleRun = () => runWithForm(form)

  const syncFromActiveChart = (autoRun = false) => {
    const names = (activeIndicators || []).map((i) => i.name)
    const nextExtra = names.filter((n) => ALL_EXTRA_IDS.has(n))
    const hasMacd = names.includes('CM_MACD_MTF') || names.includes('MACD')
    const hasAdx = names.includes('ADX_DI') || names.includes('ADX_DI_BO')
    const hasWw = names.includes('WEIS_WAVE') || names.includes('WEIS_WAVE_VOL')
    const hasSt = names.includes('SUPERTREND')
    const hasSqz = names.includes('SQUEEZE_MOMENTUM')
    const hasWt = names.includes('WAVETREND')

    const nextForm = {
      ...form,
      use_macd: hasMacd,
      use_adx: hasAdx,
      use_weis_wave: hasWw,
      use_supertrend: hasSt,
      use_squeeze: hasSqz,
      use_wavetrend: hasWt,
      extra_indicators: nextExtra,
      exit_mode:
        nextExtra.length > 0 && !hasMacd && !hasAdx && !hasSt && !hasSqz && !hasWt
          ? 'selected_bearish'
          : hasSt && !hasMacd && !hasSqz && !hasWt
          ? 'supertrend'
          : form.exit_mode,
    }
    setForm(nextForm)
    if (autoRun) runWithForm(nextForm)
  }

  const applyPreset = (preset, autoRun = false) => {
    const baseOff = {
      use_squeeze: false,
      use_supertrend: false,
      use_wavetrend: false,
      use_macd: false,
      use_adx: false,
      use_weis_wave: false,
      extra_indicators: [],
      combine_mode: 'AND',
      use_ma100_filter: false,
      use_golden_cross: false,
      use_vni_regime: false,
      core5_gate_window: 0,
      trade_direction: 'LONG',
      htf_trend_filter: '',
      atr_sl_mult: 0,
      atr_tp_mult: 0,
      leverage: 1,
      funding_rate_8h: 0,
    }
    const nextForm = { ...form, ...baseOff, ...preset.patch }
    if (!currentIsGlobal) {
      nextForm.leverage = 1
      nextForm.funding_rate_8h = 0
      nextForm.trade_direction = 'LONG'
    }
    setForm(nextForm)
    if (autoRun) runWithForm(nextForm)
  }

  const clearAllIndicators = () => {
    setForm((prev) => ({
      ...prev,
      use_macd: false,
      use_adx: false,
      use_weis_wave: false,
      use_supertrend: false,
      use_squeeze: false,
      use_wavetrend: false,
      extra_indicators: [],
    }))
  }

  const m = result?.metrics
  const resCurrency = result?.currency || currentCurrency

  const qSearch = indSearch.trim().toLowerCase()
  const filterBySearch = (list) =>
    !qSearch
      ? list
      : list.filter((it) => it.label.toLowerCase().includes(qSearch) || it.id.toLowerCase().includes(qSearch))

  const totalBtIndCount =
    BACKTEST_OVERLAY_INDICATORS.length +
    BACKTEST_CORE_SUB_INDICATORS.length +
    BACKTEST_EXTRA_INDICATORS.length
  const rankTotalCount = rankData?.rankings?.length || 29

  // Minimized Bar View (Desktop only)
  if (!embeddedMobile && windowMode === 'minimized') {
    return (
      <div className="tv-dock-minimized" onClick={() => setWindowMode('normal')}>
        <div className="tv-dock-min-left">
          <TrendingUp size={15} color="#58a6ff" />
          <span className="tv-dock-min-title">Strategy Tester ({totalBtIndCount} Chỉ báo)</span>
          <span className="tv-dock-min-badge">
            {form.symbol} · {form.interval}
          </span>
          {m && (
            <span className={`tv-dock-min-stat ${m.total_return_pct >= 0 ? 'pos' : 'neg'}`}>
              Lợi nhuận: {m.total_return_pct > 0 ? '+' : ''}{m.total_return_pct}% | Win: {m.win_rate_pct}% ({m.total_trades} lệnh)
            </span>
          )}
        </div>
        <div className="tv-dock-min-right">
          <button
            type="button"
            className="tv-dock-action-btn"
            onClick={(e) => {
              e.stopPropagation()
              setWindowMode('normal')
            }}
            title="Mở rộng bảng"
          >
            <Maximize2 size={13} />
          </button>
          <button
            type="button"
            className="tv-dock-action-btn"
            onClick={(e) => {
              e.stopPropagation()
              onClose()
            }}
            title="Đóng bảng"
          >
            <X size={13} />
          </button>
        </div>
      </div>
    )
  }

  return (
    <div className={`tv-bottom-dock ${!embeddedMobile && windowMode === 'maximized' ? 'maximized' : ''} ${embeddedMobile ? 'tv-dock-mobile-embedded' : ''}`}>
      {/* Header Bar */}
      <div className="tv-dock-header">
        <div className="tv-dock-tabs">
          <div className="tv-dock-title-label">
            <TrendingUp size={15} color="#58a6ff" />
            <span>Strategy Tester</span>
          </div>

          <button
            className={`tv-dock-tab-btn ${activeTab === 'OVERVIEW' ? 'active' : ''}`}
            onClick={() => setActiveTab('OVERVIEW')}
          >
            <CheckCircle2 size={13} />
            <span>Tổng quan</span>
          </button>

          <button
            className={`tv-dock-tab-btn ${activeTab === 'TRADES' ? 'active' : ''}`}
            onClick={() => setActiveTab('TRADES')}
          >
            <FileText size={13} />
            <span>Lệnh ({result?.trades?.length || 0})</span>
          </button>

          <button
            className={`tv-dock-tab-btn ${activeTab === 'EQUITY' ? 'active' : ''}`}
            onClick={() => setActiveTab('EQUITY')}
          >
            <LineChart size={13} />
            <span>Đường vốn</span>
          </button>

          <button
            className={`tv-dock-tab-btn ${activeTab === 'RANK' ? 'active' : ''}`}
            onClick={() => {
              setActiveTab('RANK')
              if (!rankData || rankData.symbol !== form.symbol) {
                handleRankStrategies()
              }
            }}
          >
            <Trophy size={13} />
            <span>{embeddedMobile ? 'Xếp hạng' : 'Tìm chiến lược tốt nhất'}</span>
          </button>

          <button
            className={`tv-dock-tab-btn ${activeTab === 'SETTINGS' ? 'active' : ''}`}
            onClick={() => setActiveTab('SETTINGS')}
          >
            <Sliders size={13} />
            <span>{embeddedMobile ? `Tham số (${activeStrategyLabels.length})` : `Chọn chỉ báo & Tham số (${activeStrategyLabels.length})`}</span>
          </button>
        </div>

        {/* Window controls */}
        <div className="tv-dock-controls">
          <button
            className="tv-dock-action-btn tv-btn-run-fast"
            onClick={handleRun}
            disabled={loading || activeStrategyLabels.length === 0}
            title={activeStrategyLabels.length === 0 ? 'Vui lòng chọn ít nhất 1 chỉ báo' : 'Chạy Backtest ngay'}
          >
            <Play size={13} />
            {loading ? 'Đang tính...' : 'Chạy Backtest'}
          </button>

          {!embeddedMobile && (
            <>
              <button
                className="tv-dock-action-btn"
                onClick={() => setWindowMode('minimized')}
                title="Thu nhỏ xuống thanh đáy"
              >
                <Minus size={14} />
              </button>

              <button
                className="tv-dock-action-btn"
                onClick={() => setWindowMode(windowMode === 'maximized' ? 'normal' : 'maximized')}
                title={windowMode === 'maximized' ? 'Khôi phục kích thước' : 'Phóng to toàn màn hình'}
              >
                {windowMode === 'maximized' ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
              </button>

              <button
                className="tv-dock-action-btn tv-dock-close"
                onClick={onClose}
                title="Đóng bảng Backtest (✕)"
              >
                <X size={15} />
              </button>
            </>
          )}
        </div>
      </div>

      {/* Always-visible Quick Strategy Bar (No hunting inside Settings tab!) */}
      <div className="tv-bt-quickbar">
        <div className="tv-bt-qb-left">
          <span className="tv-bt-sym-badge">
            {form.symbol} · {currentCurrency}
          </span>

          {result?.engine === 'rust_wasm' && (
            <span
              className="tv-bt-sym-badge"
              style={{
                backgroundColor: 'rgba(16, 185, 129, 0.14)',
                borderColor: 'rgba(16, 185, 129, 0.4)',
                color: '#34d399',
              }}
              title="Tính toán trực tiếp trên máy bằng lõi Rust WebAssembly (100% khớp Python, 0ms trễ server)"
            >
              ⚡ Rust WASM{result.elapsed_ms != null ? ` · ${result.elapsed_ms}ms` : ''}
            </span>
          )}

          <select
            className="tv-bt-mini-select"
            value={form.interval}
            onChange={(e) => handleChange('interval', e.target.value)}
            title="Khung thời gian chạy Backtest"
          >
            <optgroup label="Phút (Intraday)">
              <option value="1m">1m</option>
              <option value="5m">5m</option>
              <option value="15m">15m</option>
              <option value="30m">30m</option>
              <option value="45m">45m</option>
            </optgroup>
            <optgroup label="Giờ (Swing ngắn)">
              <option value="1h">1h</option>
              <option value="2h">2h</option>
              <option value="3h">3h</option>
              <option value="4h">4h</option>
              <option value="6h">6h</option>
              <option value="8h">8h</option>
              <option value="12h">12h</option>
            </optgroup>
            <optgroup label="Ngày / Tuần / Tháng">
              <option value="1D">1D (Ngày)</option>
              <option value="2D">2D</option>
              <option value="3D">3D</option>
              <option value="1W">1W (Tuần)</option>
              <option value="1M">1M (Tháng)</option>
            </optgroup>
          </select>

          <select
            className="tv-bt-mini-select"
            value={form.trade_direction || 'LONG'}
            onChange={(e) => handleChange('trade_direction', e.target.value)}
            title="Chiều giao dịch (2 chiều Long + Short cho Crypto, Vàng, Mỹ, Forex)"
            style={{
              color:
                form.trade_direction === 'BOTH'
                  ? '#c084fc'
                  : form.trade_direction === 'SHORT'
                  ? '#fb7185'
                  : '#34d399',
              fontWeight: 600,
            }}
          >
            <option value="LONG">Long ↑ (Tăng)</option>
            <option value="BOTH">2 chiều (L+S)</option>
            <option value="SHORT">Short ↓ (Giảm)</option>
          </select>

          <div className="tv-bt-date-pills">
            {DATE_PRESETS.map((dp) => (
              <button
                key={dp.id}
                type="button"
                className="tv-bt-date-pill"
                onClick={() =>
                  setForm((prev) => ({
                    ...prev,
                    start_date: dateMinusDays(dp.days),
                    end_date: new Date().toISOString().slice(0, 10),
                  }))
                }
                title={`Lấy dữ liệu ${dp.label} gần nhất`}
              >
                {dp.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            className="tv-bt-active-summary"
            onClick={() => setActiveTab('SETTINGS')}
            title="Bấm để chỉnh sửa danh sách chỉ báo & tham số"
          >
            <Sliders size={11} />
            <span>
              {activeStrategyLabels.length === 0
                ? 'Chưa chọn chỉ báo nào'
                : activeStrategyLabels.length <= 3
                ? activeStrategyLabels.join(' + ')
                : `${activeStrategyLabels.slice(0, 2).join(' + ')} +${activeStrategyLabels.length - 2} chỉ báo`}
            </span>
          </button>
        </div>

        <div className="tv-bt-qb-right">
          {result?.trades && result.trades.length > 0 && onToggleChartMarkers && (
            <button
              type="button"
              className={`tv-bt-sync-btn ${showChartMarkers ? 'active-marker' : ''}`}
              onClick={() => onToggleChartMarkers(result.trades, result.symbol || form.symbol, !showChartMarkers)}
              title="Vẽ trực tiếp các mũi tên MUA / BÁN của kết quả Backtest lên trên nến biểu đồ"
            >
              <MapPin size={12} />
              <span>{showChartMarkers ? 'Đang hiện lệnh trên Chart' : 'Hiện lệnh trên Chart'}</span>
            </button>
          )}
          <button
            type="button"
            className="tv-bt-sync-btn"
            onClick={() => syncFromActiveChart(true)}
            disabled={loading}
            title="Lấy toàn bộ chỉ báo đang bật trên biểu đồ hiện tại và chạy Backtest ngay"
          >
            <Sparkles size={12} />
            <span>Test theo biểu đồ ({activeIndicators.length})</span>
          </button>
        </div>
      </div>

      {/* Dock Content Body */}
      <div className="tv-dock-content">
        {error && <div className="tv-error-banner">{error}</div>}

        {/* TAB 1: OVERVIEW */}
        {activeTab === 'OVERVIEW' && (
          <div className="tv-tab-overview">
            {m ? (
              <>
                {result?.symbol &&
                  String(result.symbol).toUpperCase() !== String(form.symbol || '').toUpperCase() && (
                    <div className="tv-bt-stale-sym-banner">
                      <span>
                        Đang hiển thị kết quả của <strong>{result.symbol}</strong> (biểu đồ hiện tại là{' '}
                        <strong>{form.symbol}</strong>).
                      </span>
                      <button type="button" className="tv-bt-link-btn" onClick={handleRun} disabled={loading}>
                        Chạy lại cho {form.symbol}
                      </button>
                    </div>
                  )}
                <div className="tv-metrics-summary-bar">
                  <div className="tv-metric-card">
                    <span className="tv-metric-title">Tổng lợi nhuận (Chiến lược)</span>
                    <span className={`tv-metric-big ${m.total_return_pct >= 0 ? 'pos' : 'neg'}`}>
                      {m.total_return_pct > 0 ? '+' : ''}{m.total_return_pct}%
                    </span>
                    <span className="tv-metric-sub">
                      Lãi/Lỗ: {m.net_profit > 0 ? '+' : ''}{formatMoney(m.net_profit, resCurrency)}
                    </span>
                  </div>

                  <div className="tv-metric-card">
                    <span className="tv-metric-title">Mua &amp; Nắm giữ (Buy &amp; Hold)</span>
                    <span className={`tv-metric-big ${m.buy_hold_return_pct >= 0 ? 'pos' : 'neg'}`}>
                      {m.buy_hold_return_pct > 0 ? '+' : ''}{m.buy_hold_return_pct}%
                    </span>
                    <span className="tv-metric-sub">
                      {m.total_return_pct >= m.buy_hold_return_pct ? 'Vượt trội Buy & Hold' : 'Thấp hơn Buy & Hold'}
                    </span>
                  </div>

                  <div className="tv-metric-card">
                    <span className="tv-metric-title">Vốn cuối kỳ (Net Equity)</span>
                    <span className="tv-metric-big">{formatMoney(m.final_equity, resCurrency)}</span>
                    <span className="tv-metric-sub">Vốn đầu: {formatMoney(m.initial_capital, resCurrency)}</span>
                  </div>

                  <div className="tv-metric-card">
                    <span className="tv-metric-title">Sụt giảm tối đa (Max DD)</span>
                    <span className="tv-metric-big neg">-{m.max_drawdown_pct}%</span>
                    <span className="tv-metric-sub">Rủi ro tối đa</span>
                  </div>

                  <div className="tv-metric-card">
                    <span className="tv-metric-title">Tỷ lệ thắng (Win Rate)</span>
                    <span className="tv-metric-big">{m.win_rate_pct}%</span>
                    <span className="tv-metric-sub">
                      {m.total_trades} lệnh · TB +{m.avg_win_pct}% / {m.avg_loss_pct}%
                    </span>
                  </div>

                  <div className="tv-metric-card">
                    <span className="tv-metric-title">Profit Factor / Sharpe</span>
                    <span className="tv-metric-big">{m.profit_factor} / {m.sharpe_ratio}</span>
                    <span className="tv-metric-sub">CAGR: {m.cagr_pct}% / năm</span>
                  </div>
                </div>

                {(m.trade_direction !== 'LONG' || m.short_trades > 0 || m.htf_trend_filter || (m.leverage || 1) > 1) && (
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      gap: 10,
                      alignItems: 'center',
                      padding: '8px 12px',
                      marginBottom: 8,
                      borderRadius: 8,
                      background: 'rgba(255,255,255,0.03)',
                      border: '1px solid rgba(255,255,255,0.08)',
                      fontSize: 12,
                    }}
                  >
                    <span style={{ color: '#34d399', fontWeight: 600 }}>
                      ▲ LONG: {m.long_trades ?? 0} lệnh · Win {m.long_win_rate_pct ?? 0}% · PF {m.long_profit_factor ?? 0} ({(m.long_pnl ?? 0) >= 0 ? '+' : ''}{formatMoney(m.long_pnl ?? 0, resCurrency)})
                    </span>
                    <span style={{ color: '#475569' }}>|</span>
                    <span style={{ color: '#fb7185', fontWeight: 600 }}>
                      ▼ SHORT: {m.short_trades ?? 0} lệnh · Win {m.short_win_rate_pct ?? 0}% · PF {m.short_profit_factor ?? 0} ({(m.short_pnl ?? 0) >= 0 ? '+' : ''}{formatMoney(m.short_pnl ?? 0, resCurrency)})
                    </span>
                    {m.htf_trend_filter && (
                      <span className="tv-bt-sym-badge" style={{ marginLeft: 'auto', color: '#38bdf8', borderColor: 'rgba(56,189,248,0.4)' }}>
                        MTF Khung lớn: {m.htf_trend_filter}
                      </span>
                    )}
                    {(m.leverage || 1) > 1 && (
                      <span className="tv-bt-sym-badge" style={{ color: '#f59e0b', borderColor: 'rgba(245,158,11,0.4)' }}>
                        Đòn bẩy {m.leverage}x
                      </span>
                    )}
                  </div>
                )}

                <div className="tv-overview-sparkline-row">
                  <EquitySparkline curve={result.equity_curve} currency={resCurrency} />
                </div>
              </>
            ) : (
              <div className="tv-bt-quickstart">
                <div className="tv-bt-qs-header">
                  <span>Chọn nhanh 1 chiến lược bên dưới để chạy Backtest ngay cho <strong>{form.symbol}</strong> (hỗ trợ đầy đủ {BACKTEST_OVERLAY_INDICATORS.length + BACKTEST_CORE_SUB_INDICATORS.length + BACKTEST_EXTRA_INDICATORS.length} chỉ báo + Cổ phiếu VN, Mỹ, Forex, Crypto):</span>
                </div>
                <div className="tv-bt-qs-grid">
                  {STRATEGY_PRESETS.slice(0, 6).map((preset) => (
                    <button
                      key={preset.id}
                      type="button"
                      className="tv-bt-qs-card"
                      onClick={() => applyPreset(preset, true)}
                      disabled={loading}
                    >
                      <div className="tv-bt-qs-card-top">
                        <span className="tv-bt-qs-title" style={{ color: preset.color }}>
                          {preset.title}
                        </span>
                        <span className="tv-bt-qs-tag">{preset.tag}</span>
                      </div>
                      <div className="tv-bt-qs-desc">{preset.desc}</div>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 2: TRADES LOG */}
        {activeTab === 'TRADES' && (
          <div className="tv-tab-trades">
            {result?.trades && result.trades.length > 0 ? (
              <>
                <div className="tv-bt-trades-bar">
                  <span>Tổng cộng {result.trades.length} lệnh đã khớp ({result.symbol || form.symbol} · {form.interval})</span>
                  <button type="button" className="tv-bt-link-btn" onClick={exportTradesCsv}>
                    <Download size={12} /> Xuất CSV
                  </button>
                </div>
                {embeddedMobile ? (
                  <div className="tv-bt-mob-cards">
                    {result.trades.map((t, idx) => {
                      const isShort = String(t.side || 'LONG').toUpperCase() === 'SHORT'
                      return (
                      <div key={idx} className="tv-bt-mob-card">
                        <div className="tv-bt-mob-row">
                          <strong style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                            <span
                              style={{
                                fontSize: 10,
                                padding: '1px 5px',
                                borderRadius: 4,
                                fontWeight: 700,
                                background: isShort ? 'rgba(242,54,69,0.2)' : 'rgba(8,153,129,0.2)',
                                color: isShort ? '#fb7185' : '#34d399',
                              }}
                            >
                              {isShort ? 'SHORT ↓' : 'LONG ↑'}
                            </span>
                            #{idx + 1} · {t.holding_bars} nến
                          </strong>
                          <span className={t.pnl_pct >= 0 ? 'pos' : 'neg'} style={{ fontWeight: 700 }}>
                            {t.pnl_pct > 0 ? '+' : ''}{t.pnl_pct}% ({t.net_pnl > 0 ? '+' : ''}{formatMoney(t.net_pnl, resCurrency)})
                          </span>
                        </div>
                        <div className="tv-bt-mob-grid">
                          <span>{isShort ? 'Short:' : 'Mua:'} <b>{t.entry_date}</b> ({formatTradePrice(t.entry_price, result?.symbol || form.symbol)})</span>
                          <span>{isShort ? 'Cover:' : 'Bán:'} <b>{t.exit_date}</b> ({formatTradePrice(t.exit_price, result?.symbol || form.symbol)})</span>
                        </div>
                        <div className="tv-bt-mob-row">
                          <span className="tv-exit-badge">{t.exit_reason}</span>
                          <span style={{ fontSize: 11, color: '#787b86' }}>
                            KL: {Number(t.shares).toLocaleString('en-US', { maximumFractionDigits: 4 })}
                          </span>
                        </div>
                      </div>
                      )
                    })}
                  </div>
                ) : (
                  <table className="tv-table">
                    <thead>
                      <tr>
                        <th>STT</th>
                        <th>Chiều</th>
                        <th>Ngày Vào</th>
                        <th>Ngày Thoát</th>
                        <th>Khối Lượng</th>
                        <th>Giá Vào</th>
                        <th>Giá Thoát</th>
                        <th>Phí &amp; Funding</th>
                        <th>Lãi / Lỗ ({resCurrency})</th>
                        <th>Tỷ suất %</th>
                        <th>Thời gian nắm</th>
                        <th>Lý do thoát lệnh</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.trades.map((t, idx) => {
                        const isShort = String(t.side || 'LONG').toUpperCase() === 'SHORT'
                        return (
                        <tr key={idx}>
                          <td>#{idx + 1}</td>
                          <td>
                            <span
                              style={{
                                fontSize: 10,
                                padding: '2px 6px',
                                borderRadius: 4,
                                fontWeight: 700,
                                background: isShort ? 'rgba(242,54,69,0.2)' : 'rgba(8,153,129,0.2)',
                                color: isShort ? '#fb7185' : '#34d399',
                              }}
                            >
                              {isShort ? 'SHORT ↓' : 'LONG ↑'}
                            </span>
                          </td>
                          <td>{t.entry_date}</td>
                          <td>{t.exit_date}</td>
                          <td>{Number(t.shares).toLocaleString('en-US', { maximumFractionDigits: 4 })}</td>
                          <td>{formatTradePrice(t.entry_price, result?.symbol || form.symbol)}</td>
                          <td>{formatTradePrice(t.exit_price, result?.symbol || form.symbol)}</td>
                          <td>{formatMoney(t.fees_and_tax, resCurrency)}</td>
                          <td className={t.net_pnl >= 0 ? 'pos' : 'neg'}>
                            {t.net_pnl > 0 ? '+' : ''}{formatMoney(t.net_pnl, resCurrency)}
                          </td>
                          <td className={t.pnl_pct >= 0 ? 'pos' : 'neg'}>
                            {t.pnl_pct > 0 ? '+' : ''}{t.pnl_pct}%
                          </td>
                          <td>{t.holding_bars} nến</td>
                          <td>
                            <span className="tv-exit-badge">{t.exit_reason}</span>
                          </td>
                        </tr>
                        )
                      })}
                    </tbody>
                  </table>
                )}
              </>
            ) : (
              <div className="tv-empty-prompt">Chưa có lệnh giao dịch nào. Vui lòng chọn chiến lược và bấm "Chạy Backtest".</div>
            )}
          </div>
        )}

        {/* TAB 3: EQUITY CURVE */}
        {activeTab === 'EQUITY' && (
          <div className="tv-tab-equity">
            {result?.equity_curve?.length >= 2 ? (
              <EquitySparkline curve={result.equity_curve} currency={resCurrency} />
            ) : (
              <div className="tv-empty-prompt">Chưa có dữ liệu đường cong vốn (cần ít nhất 2 phiên dữ liệu).</div>
            )}
          </div>
        )}

        {/* TAB 3b: STRATEGY AUTO-RANKING */}
        {activeTab === 'RANK' && (
          <div className="tv-tab-trades">
            <div className="tv-bt-trades-bar">
              <span>
                Xếp hạng {rankTotalCount} chiến lược tốt nhất cho <strong>{form.symbol}</strong> ({form.interval}, {form.start_date} → {form.end_date})
              </span>
              <button
                type="button"
                className="tv-bt-link-btn"
                disabled={rankLoading}
                onClick={handleRankStrategies}
              >
                <Trophy size={12} /> {rankLoading ? 'Đang chạy xếp hạng...' : `Quét lại ${rankTotalCount} chiến lược`}
              </button>
            </div>
            {rankLoading ? (
              <div className="tv-empty-prompt">Đang chạy Backtest song song {rankTotalCount} chiến lược trên {form.symbol}...</div>
            ) : rankData?.rankings?.length > 0 ? (
              embeddedMobile ? (
                <div className="tv-bt-mob-cards">
                  {rankData.rankings.map((r, idx) => (
                    <div key={r.id} className="tv-bt-mob-card">
                      <div className="tv-bt-mob-row">
                        <strong
                          className="tv-bt-rank-name"
                          style={idx === 0 ? { color: '#f59e0b' } : idx === 1 ? { color: '#3b82f6' } : undefined}
                        >
                          #{idx + 1} {r.name}
                        </strong>
                        <span className={r.total_return_pct >= 0 ? 'pos' : 'neg'} style={{ fontWeight: 700, whiteSpace: 'nowrap' }}>
                          {r.total_return_pct > 0 ? '+' : ''}{r.total_return_pct}%
                        </span>
                      </div>
                      <div className="tv-bt-mob-meta-row">
                        <span>Win: <b>{r.win_rate_pct}%</b></span>
                        <span>MaxDD: <b className="neg">-{r.max_drawdown_pct}%</b></span>
                        <span>Sharpe: <b>{r.sharpe_ratio}</b></span>
                        <span>{r.total_trades} lệnh</span>
                      </div>
                      <button
                        type="button"
                        className="tv-bt-link-btn"
                        style={{ alignSelf: 'flex-end' }}
                        onClick={() => applyRankedStrategy(r)}
                      >
                        Áp dụng &amp; Chạy
                      </button>
                    </div>
                  ))}
                </div>
              ) : (
                <table className="tv-table">
                  <thead>
                    <tr>
                      <th>Hạng</th>
                      <th>Chiến lược</th>
                      <th>Lợi nhuận</th>
                      <th>Buy &amp; Hold</th>
                      <th>Win Rate</th>
                      <th>Max DD</th>
                      <th>Sharpe</th>
                      <th>Số lệnh</th>
                      <th></th>
                    </tr>
                  </thead>
                  <tbody>
                    {rankData.rankings.map((r, idx) => (
                      <tr key={r.id}>
                        <td>
                          <strong style={{ color: idx === 0 ? '#f59e0b' : idx === 1 ? '#93c5fd' : '#787b86' }}>
                            #{idx + 1}
                          </strong>
                        </td>
                        <td>
                          <strong>{r.name}</strong>
                        </td>
                        <td className={r.total_return_pct >= 0 ? 'pos' : 'neg'}>
                          {r.total_return_pct > 0 ? '+' : ''}
                          {r.total_return_pct}%
                        </td>
                        <td className={r.buy_hold_return_pct >= 0 ? 'pos' : 'neg'}>
                          {r.buy_hold_return_pct > 0 ? '+' : ''}
                          {r.buy_hold_return_pct}%
                        </td>
                        <td>{r.win_rate_pct}%</td>
                        <td className="neg">-{r.max_drawdown_pct}%</td>
                        <td>{r.sharpe_ratio}</td>
                        <td>{r.total_trades}</td>
                        <td>
                          <button
                            type="button"
                            className="tv-bt-link-btn"
                            onClick={() => applyRankedStrategy(r)}
                          >
                            Áp dụng &amp; Chạy
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )
            ) : (
              <div className="tv-empty-prompt">Bấm "Quét lại {rankTotalCount} chiến lược" để tìm bộ chỉ báo hiệu quả nhất cho {form.symbol}.</div>
            )}
          </div>
        )}

        {/* TAB 4: SETTINGS & ALL 66 INDICATORS */}
        {activeTab === 'SETTINGS' && (
          <div className="tv-tab-settings">
            {/* Step 1: One-click Strategy Presets + User Saved Templates */}
            <div className="tv-bt-section">
              <div className="tv-bt-sec-head">
                <span>1. Chiến lược mẫu (Bấm để nạp ngay)</span>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                  <button
                    type="button"
                    className={`tv-bt-link-btn tv-bt-save-tpl-trigger ${isSavingBtTpl ? 'active' : ''}`}
                    onClick={() => (isSavingBtTpl ? setIsSavingBtTpl(false) : handleOpenSaveBtTpl())}
                    disabled={activeStrategyLabels.length === 0}
                    title="Lưu tổ hợp chỉ báo & tham số quản trị rủi ro hiện tại thành mẫu riêng"
                  >
                    <BookmarkPlus size={12} /> Lưu mẫu hiện tại
                  </button>
                  <button
                    type="button"
                    className="tv-bt-link-btn"
                    onClick={() => syncFromActiveChart(false)}
                  >
                    <Sparkles size={12} /> Nạp theo biểu đồ ({activeIndicators.length})
                  </button>
                </div>
              </div>

              {isSavingBtTpl && (
                <div className="tv-save-tpl-box" style={{ marginBottom: 8 }}>
                  <div className="tv-save-tpl-top">
                    <BookmarkPlus size={14} color="#f59e0b" />
                    <span className="tv-save-tpl-title">Lưu mẫu Backtest:</span>
                    <input
                      type="text"
                      className="tv-save-tpl-input"
                      value={btTplDraft}
                      onChange={(e) => setBtTplDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') handleConfirmSaveBtTpl()
                        if (e.key === 'Escape') setIsSavingBtTpl(false)
                      }}
                      placeholder="Nhập tên mẫu chiến lược..."
                      autoFocus
                    />
                    <button type="button" className="tv-save-tpl-confirm" onClick={handleConfirmSaveBtTpl}>
                      <Check size={12} /> Lưu ngay
                    </button>
                    <button type="button" className="tv-save-tpl-cancel" onClick={() => setIsSavingBtTpl(false)}>
                      Hủy
                    </button>
                  </div>
                  <div className="tv-save-tpl-sugg-row">
                    <span className="tv-save-tpl-sugg-lbl">
                      <Wand2 size={11} /> Gợi ý tên:
                    </span>
                    {btNameSuggestions.map((sugg) => (
                      <button
                        key={sugg}
                        type="button"
                        className={`tv-save-tpl-sugg-chip ${btTplDraft === sugg ? 'active' : ''}`}
                        onClick={() => setBtTplDraft(sugg)}
                      >
                        {sugg}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {btSaveToast && <div className="tv-save-tpl-toast" style={{ marginBottom: 6 }}>✓ {btSaveToast}</div>}

              {savedBtTemplates.length > 0 && (
                <div className="tv-bt-chip-wrap" style={{ marginBottom: 6 }}>
                  {savedBtTemplates.map((tpl) => (
                    <div
                      key={tpl.id}
                      className="tv-scr-saved-chip"
                      onClick={() => handleLoadBtTpl(tpl)}
                      title={`${(tpl.indicators || []).join(' + ')}${tpl.patch?.use_ma100_filter ? ' + MA100' : ''} · SL ${tpl.patch?.stop_loss_pct ?? 5}%`}
                    >
                      <Star size={11} style={{ color: '#f59e0b', flexShrink: 0 }} />
                      <span>{tpl.name}</span>
                      <button
                        type="button"
                        className="tv-scr-saved-del"
                        onClick={(e) => handleDeleteBtTpl(e, tpl.id)}
                        title="Xóa mẫu đã lưu"
                      >
                        ×
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div className="tv-bt-chip-wrap">
                {STRATEGY_PRESETS.map((preset) => (
                  <button
                    key={preset.id}
                    type="button"
                    className="tv-bt-preset-chip"
                    style={{ borderColor: `${preset.color}66`, color: preset.color }}
                    onClick={() => applyPreset(preset, false)}
                    title={preset.desc}
                  >
                    ★ {preset.title}
                  </button>
                ))}
              </div>
            </div>

            {/* Step 2: All 66 Indicators Grouped & Searchable */}
            <div className="tv-bt-section">
              <div className="tv-bt-sec-head">
                <span>
                  2. Chọn Chỉ báo vào Chiến lược ({activeStrategyLabels.length}/{BACKTEST_OVERLAY_INDICATORS.length + BACKTEST_CORE_SUB_INDICATORS.length + BACKTEST_EXTRA_INDICATORS.length} đang bật)
                </span>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <div className="tv-bt-search-mini">
                    <Search size={12} />
                    <input
                      type="text"
                      placeholder="Lọc tên chỉ báo hoặc tác giả..."
                      value={indSearch}
                      onChange={(e) => setIndSearch(e.target.value)}
                    />
                  </div>
                  {activeStrategyLabels.length > 0 && (
                    <button type="button" className="tv-bt-clear-btn" onClick={clearAllIndicators}>
                      <RotateCcw size={11} /> Xóa hết
                    </button>
                  )}
                </div>
              </div>

              {/* Group A: Overlay Indicators */}
              {filterBySearch(BACKTEST_OVERLAY_INDICATORS).length > 0 && (
                <div className="tv-bt-ind-group">
                  <div className="tv-bt-group-label">Chỉ báo Xu hướng &amp; Overlay trên nến ({BACKTEST_OVERLAY_INDICATORS.length})</div>
                  <div className="tv-bt-chip-wrap">
                    {filterBySearch(BACKTEST_OVERLAY_INDICATORS).map((ind) => {
                      const selected =
                        ind.kind === 'core'
                          ? Boolean(form[ind.field])
                          : (form.extra_indicators || []).includes(ind.id)
                      return (
                        <button
                          key={ind.id}
                          type="button"
                          className={`tv-bt-ind-pill ${selected ? 'active' : ''}`}
                          onClick={() =>
                            ind.kind === 'core'
                              ? handleChange(ind.field, !form[ind.field])
                              : toggleExtraIndicator(ind.id)
                          }
                        >
                          {selected ? '✓ ' : '+ '}{ind.label}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}

              {/* Group B: 5 Core Sub-pane Indicators */}
              {filterBySearch(BACKTEST_CORE_SUB_INDICATORS).length > 0 && (
                <div className="tv-bt-ind-group">
                  <div className="tv-bt-group-label">Chỉ báo Động lượng &amp; Sóng chính (5)</div>
                  <div className="tv-bt-chip-wrap">
                    {filterBySearch(BACKTEST_CORE_SUB_INDICATORS).map((ind) => {
                      const selected = Boolean(form[ind.field])
                      return (
                        <button
                          key={ind.id}
                          type="button"
                          className={`tv-bt-ind-pill ${selected ? 'active' : ''}`}
                          onClick={() => handleChange(ind.field, !form[ind.field])}
                        >
                          {selected ? '✓ ' : '+ '}{ind.label}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}

              {/* Group C: TradingView & Community Sub-pane Indicators */}
              {filterBySearch(BACKTEST_EXTRA_INDICATORS).length > 0 && (
                <div className="tv-bt-ind-group">
                  <div className="tv-bt-group-label">{BACKTEST_EXTRA_INDICATORS.length} Chỉ báo phụ &amp; Cộng đồng TradingView</div>
                  <div className="tv-bt-chip-wrap">
                    {filterBySearch(BACKTEST_EXTRA_INDICATORS).map((ind) => {
                      const selected = (form.extra_indicators || []).includes(ind.id)
                      return (
                        <button
                          key={ind.id}
                          type="button"
                          className={`tv-bt-ind-pill ${selected ? 'active' : ''}`}
                          onClick={() => toggleExtraIndicator(ind.id)}
                        >
                          {selected ? '✓ ' : '+ '}{ind.label}
                        </button>
                      )
                    })}
                  </div>
                </div>
              )}
            </div>

            {/* Step 3: Risk, Capital & Market Rules */}
            <div className="tv-bt-section">
              <div className="tv-bt-sec-head">
                <span>
                  3. Vốn, Thời gian &amp; Quản trị rủi ro ({currentIsGlobal ? `Thị trường Quốc tế · ${currentCurrency} · T+0` : 'TTCK Việt Nam · VND · Lô 100'})
                </span>
              </div>
              <div className="tv-form-grid-3col">
                <div className="tv-field">
                  <label>Mã giao dịch</label>
                  <input
                    type="text"
                    value={form.symbol}
                    onChange={(e) => handleChange('symbol', e.target.value.toUpperCase())}
                  />
                </div>

                <div className="tv-field">
                  <label>Vốn ban đầu ({currentCurrency})</label>
                  <input
                    type="number"
                    value={form.initial_capital}
                    onChange={(e) => handleChange('initial_capital', e.target.value)}
                  />
                </div>

                <div className="tv-field">
                  <label>Quy tắc gộp chỉ báo</label>
                  <select value={form.combine_mode} onChange={(e) => handleChange('combine_mode', e.target.value)}>
                    <option value="MAJORITY">Đồng thuận đa số (≥ 4/5 hoặc ≥ 3/4 chỉ báo)</option>
                    <option value="AND">AND (Khớp TẤT CẢ 100% chỉ báo đang chọn)</option>
                    <option value="OR">OR (Chỉ cần 1 chỉ báo báo Mua)</option>
                  </select>
                </div>

                <div className="tv-field">
                  <label>Từ ngày</label>
                  <input
                    type="date"
                    value={form.start_date}
                    onChange={(e) => handleChange('start_date', e.target.value)}
                  />
                </div>

                <div className="tv-field">
                  <label>Đến ngày</label>
                  <input
                    type="date"
                    value={form.end_date}
                    onChange={(e) => handleChange('end_date', e.target.value)}
                  />
                </div>

                <div className="tv-field">
                  <label>Chế độ thoát lệnh</label>
                  <select value={form.exit_mode} onChange={(e) => handleChange('exit_mode', e.target.value)}>
                    <option value="macd_or_di">Cân bằng: Đồng thuận đa số chỉ báo bật</option>
                    <option value="chandelier_2atr">Gồng sóng VN V3.6: BE@+5% (+0.5%) + Chandelier 2.0×ATR (Bỏ trần TP)</option>
                    <option value="pullback_rebound">Chốt lời hồi quá mua (WR ≥ -20 / Z-Score ≥ 1.5)</option>
                    <option value="sma5_rebound">Chốt nhanh nhịp hồi (Giá &gt; SMA5 — Quant RSI2)</option>
                    <option value="atr_only">Chỉ thoát theo SL / TP cứng (Keltner Breakout)</option>
                    <option value="selected_bearish">Theo chỉ báo đang chọn đảo chiều</option>
                    <option value="squeeze">Squeeze Momentum suy yếu</option>
                    <option value="wavetrend">WaveTrend quá mua cắt xuống</option>
                    <option value="supertrend">SuperTrend chuyển sang Đỏ</option>
                    <option value="macd_cross">Chỉ khi MACD cắt xuống Signal</option>
                    <option value="any_bearish">Nhạy: Bất kỳ chỉ báo nào đảo chiều</option>
                  </select>
                </div>

                <div className="tv-field">
                  <label>Cắt lỗ cứng Stop-Loss (%)</label>
                  <input
                    type="number"
                    step="0.5"
                    min="0"
                    value={form.stop_loss_pct}
                    onChange={(e) => handleChange('stop_loss_pct', e.target.value)}
                  />
                </div>

                <div className="tv-field">
                  <label>Trailing Stop bám đỉnh (%, 0=Tắt)</label>
                  <input
                    type="number"
                    step="0.5"
                    min="0"
                    value={form.trailing_stop_pct}
                    onChange={(e) => handleChange('trailing_stop_pct', e.target.value)}
                  />
                </div>

                <div className="tv-field">
                  <label>Chốt lời trần TP (%, 0=Gồng sóng)</label>
                  <input
                    type="number"
                    step="1"
                    min="0"
                    value={form.take_profit_pct}
                    onChange={(e) => handleChange('take_profit_pct', e.target.value)}
                  />
                </div>

                <div className="tv-field">
                  <label>Kiểu kích hoạt Cắt lỗ</label>
                  <select
                    value={form.sl_on_close ? 'close' : 'intrabar'}
                    onChange={(e) => handleChange('sl_on_close', e.target.value === 'close')}
                  >
                    <option value="close">Giá đóng cửa (Chống quét râu VN)</option>
                    <option value="intrabar">Chạm râu trong phiên (Cắt ngay)</option>
                  </select>
                </div>

                <div className="tv-field">
                  <label>Ngưỡng ADX tối thiểu</label>
                  <input
                    type="number"
                    value={form.adx_threshold}
                    onChange={(e) => handleChange('adx_threshold', e.target.value)}
                  />
                </div>

                <div className="tv-field">
                  <label>Lọc xu hướng lớn (MA100 / Golden Cross)</label>
                  <select
                    value={form.use_golden_cross ? 'gc' : form.use_ma100_filter ? 'ma100' : 'off'}
                    onChange={(e) => {
                      const v = e.target.value
                      setForm((prev) => ({
                        ...prev,
                        use_golden_cross: v === 'gc',
                        use_ma100_filter: v === 'ma100',
                      }))
                    }}
                  >
                    <option value="gc">Golden Cross (Giá &gt; MA200 &amp; MA50 &gt; MA200 · Mạnh nhất)</option>
                    <option value="ma100">Uptrend MA100 (Giá &gt; MA100)</option>
                    <option value="off">Tắt: Mua mọi xu hướng</option>
                  </select>
                </div>

                {!currentIsGlobal && (
                  <div className="tv-field">
                    <label>Lọc pha thị trường (VN-Index &gt; MA50)</label>
                    <select
                      value={form.use_vni_regime ? 'on' : 'off'}
                      onChange={(e) => handleChange('use_vni_regime', e.target.value === 'on')}
                    >
                      <option value="on">Bật: Chỉ mua khi VN-Index &gt; MA50 (Win 88–90%)</option>
                      <option value="off">Tắt: Không lọc theo VN-Index</option>
                    </select>
                  </div>
                )}

                <div className="tv-field">
                  <label>Chiều giao dịch (Long / Short)</label>
                  <select
                    value={form.trade_direction || 'LONG'}
                    onChange={(e) => handleChange('trade_direction', e.target.value)}
                  >
                    <option value="LONG">Chỉ Long ↑ (Mua tăng — Chuẩn CP VN)</option>
                    <option value="BOTH">Cả 2 chiều (Long ↑ + Short ↓ — Crypto/Vàng/Mỹ)</option>
                    <option value="SHORT">Chỉ Short ↓ (Bán khống giảm giá)</option>
                  </select>
                </div>

                <div className="tv-field">
                  <label>Khung xu hướng lớn HTF (Zero-Lookahead)</label>
                  <select
                    value={form.htf_trend_filter || ''}
                    onChange={(e) => handleChange('htf_trend_filter', e.target.value)}
                  >
                    <option value="">Tắt (Đơn khung)</option>
                    <option value="1W">Khung 1W (EMA50 + SuperTrend — Chuẩn Crypto 1D V3.4)</option>
                    <option value="1D">Khung 1D (EMA50 + SuperTrend — Chuẩn cho 4h)</option>
                    <option value="4h">Khung 4h (EMA50 + SuperTrend — Chuẩn cho 1h)</option>
                  </select>
                </div>

                <div className="tv-field">
                  <label>SL động theo ATR (×ATR14, 0=dùng %)</label>
                  <input
                    type="number"
                    step="0.5"
                    min="0"
                    max="10"
                    value={form.atr_sl_mult ?? 0}
                    onChange={(e) => handleChange('atr_sl_mult', e.target.value)}
                  />
                </div>

                <div className="tv-field">
                  <label>TP động theo ATR (×ATR14, 0=dùng %)</label>
                  <input
                    type="number"
                    step="0.5"
                    min="0"
                    max="20"
                    value={form.atr_tp_mult ?? 0}
                    onChange={(e) => handleChange('atr_tp_mult', e.target.value)}
                  />
                </div>

                {currentIsGlobal && (
                  <div className="tv-field">
                    <label>
                      Đòn bẩy Futures (Isolated)
                      {isCryptoSymbol(form.symbol) && Number(form.leverage || 1) >= 5 && (
                        <span style={{ color: '#fb7185', marginLeft: 6, fontSize: 10 }}>
                          ⚠️ Crypto nên ≤ x3
                        </span>
                      )}
                    </label>
                    <select
                      value={Number(form.leverage || 1)}
                      onChange={(e) => handleChange('leverage', Number(e.target.value))}
                    >
                      <option value={1}>1x (Không đòn bẩy — An toàn nhất)</option>
                      <option value={2}>2x (Tối ưu Bot Crypto Top-15 · 0 cháy)</option>
                      <option value={3}>3x (Mức trần Crypto · DD ~38%)</option>
                      <option value={5}>5x (Vàng XAUUSD thận trọng · DD ~10%)</option>
                      <option value={7}>7x (Vàng XAUUSD nâng cao · DD ~14%)</option>
                      <option value={8}>8x (Chuẩn Bot V3.4 Vàng &amp; Bạc · 0 cháy)</option>
                      <option value={10}>10x (Chỉ Vàng XAUUSD có SL cứng · DD ~19%)</option>
                    </select>
                  </div>
                )}

                <div className="tv-field">
                  <label>Lọc kép 2 tầng (5 chỉ báo ≥4/5)</label>
                  <select
                    value={Number(form.core5_gate_window || 0)}
                    onChange={(e) => handleChange('core5_gate_window', Number(e.target.value))}
                  >
                    <option value={0}>Tắt (Chạy độc lập chỉ báo đang chọn)</option>
                    <option value={15}>Bật: 5CB ≥4/5 trong 15 phiên gần nhất</option>
                    <option value={20}>Bật: 5CB ≥4/5 trong 20 phiên (Khuyên dùng)</option>
                    <option value={30}>Bật: 5CB ≥4/5 trong 30 phiên gần nhất</option>
                  </select>
                </div>

                {form.use_supertrend && (
                  <>
                    <div className="tv-field">
                      <label>SuperTrend ATR Period</label>
                      <input
                        type="number"
                        value={form.st_period}
                        onChange={(e) => handleChange('st_period', Number(e.target.value))}
                      />
                    </div>
                    <div className="tv-field">
                      <label>SuperTrend Multiplier</label>
                      <input
                        type="number"
                        step="0.5"
                        value={form.st_mult}
                        onChange={(e) => handleChange('st_mult', Number(e.target.value))}
                      />
                    </div>
                  </>
                )}

                {!currentIsGlobal && (
                  <div className="tv-field" style={{ justifyContent: 'flex-end' }}>
                    <label className="tv-chk-label" style={{ marginTop: 14 }}>
                      <input
                        type="checkbox"
                        checked={form.enforce_t_plus_2}
                        onChange={(e) => handleChange('enforce_t_plus_2', e.target.checked)}
                      />
                      <span>Áp dụng quy định T+2.5 TTCK VN</span>
                    </label>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
