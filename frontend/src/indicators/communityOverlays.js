/**
 * 12 Open-Source TradingView Community Overlay Indicators for KlineCharts v9
 * Authors: InSilico (Hull Suite), QuantNomad (UT Bot), Everget (HalfTrend, TEMA, ZLMA, McGinley),
 * KivancOzbilgic (AlphaTrend), LazyBear (Keltner), Richard Donchian (Donchian),
 * ErwinBeckers/Mihkel00 (SSL Channel), Patrick Mulloy (DEMA), Bill Williams (Alligator).
 * Exact mathematical parity with Python backtester in backend/indicators.py.
 */

function calcSma(values, period) {
  const n = values.length
  const out = new Array(n).fill(null)
  if (period < 1) return out
  for (let i = period - 1; i < n; i++) {
    let sum = 0
    let ok = true
    for (let j = i - period + 1; j <= i; j++) {
      const v = values[j]
      if (v == null || !Number.isFinite(v)) { ok = false; break }
      sum += v
    }
    if (ok) out[i] = sum / period
  }
  return out
}

function calcWma(values, period) {
  const n = values.length
  const out = new Array(n).fill(null)
  if (period < 1) return out
  const denom = (period * (period + 1)) / 2
  for (let i = period - 1; i < n; i++) {
    let sum = 0
    let ok = true
    for (let j = 0; j < period; j++) {
      const v = values[i - period + 1 + j]
      if (v == null || !Number.isFinite(v)) { ok = false; break }
      sum += v * (j + 1)
    }
    if (ok) out[i] = sum / denom
  }
  return out
}

function calcEma(values, period) {
  const n = values.length
  const out = new Array(n).fill(null)
  if (n === 0 || period < 1) return out
  const k = 2 / (period + 1)
  let sum = 0
  let count = 0
  let ema = null
  for (let i = 0; i < n; i++) {
    const v = values[i]
    if (v == null || !Number.isFinite(v)) continue
    if (ema === null) {
      sum += v
      count++
      if (count === period) {
        ema = sum / period
        out[i] = ema
      }
    } else {
      ema = v * k + ema * (1 - k)
      out[i] = ema
    }
  }
  return out
}

function calcRma(values, period) {
  const n = values.length
  const out = new Array(n).fill(null)
  if (n === 0 || period < 1) return out
  let sum = 0
  let count = 0
  let rma = null
  for (let i = 0; i < n; i++) {
    const v = values[i]
    if (v == null || !Number.isFinite(v)) continue
    if (rma === null) {
      sum += v
      count++
      if (count === period) {
        rma = sum / period
        out[i] = rma
      }
    } else {
      rma = (rma * (period - 1) + v) / period
      out[i] = rma
    }
  }
  return out
}

function calcTr(dataList) {
  const n = dataList.length
  const tr = new Array(n).fill(0)
  for (let i = 0; i < n; i++) {
    const h = dataList[i].high
    const l = dataList[i].low
    tr[i] = i === 0 ? h - l : Math.max(h - l, Math.abs(h - dataList[i - 1].close), Math.abs(l - dataList[i - 1].close))
  }
  return tr
}

function calcHma(values, period) {
  const half = Math.max(1, Math.round(period / 2))
  const sqrtP = Math.max(1, Math.round(Math.sqrt(period)))
  const w1 = calcWma(values, half)
  const w2 = calcWma(values, period)
  const diff = values.map((_, i) => (w1[i] != null && w2[i] != null ? 2 * w1[i] - w2[i] : null))
  return calcWma(diff, sqrtP)
}

function getIdx(kLineDataList, crosshair) {
  if (crosshair && crosshair.dataIndex >= 0 && crosshair.dataIndex < kLineDataList.length) {
    return crosshair.dataIndex
  }
  return kLineDataList.length - 1
}

function fmtPrice(val) {
  if (val == null || !Number.isFinite(Number(val))) return '--'
  const num = Number(val)
  return Math.abs(num) >= 1000 ? num.toLocaleString('en-US', { maximumFractionDigits: 2 }) : num.toFixed(2)
}

// ============================================================================
// 1. HULL SUITE [InSilico] (HULL_SUITE) [55]
// ============================================================================
export const hullSuiteIndicator = {
  name: 'HULL_SUITE',
  shortName: 'Hull Suite',
  series: 'price',
  calcParams: [55],
  figures: [
    { key: 'mhullUp', title: 'MHULL: ', type: 'line', styles: () => ({ color: '#00ff00', size: 2.2 }) },
    { key: 'mhullDn', title: 'MHULL: ', type: 'line', styles: () => ({ color: '#ff2233', size: 2.2 }) },
    { key: 'shull', title: 'SHULL: ', type: 'line', styles: () => ({ color: '#64748b', size: 1.2, style: 'dashed' }) },
  ],
  createTooltipDataSource: ({ kLineDataList, indicator, crosshair }) => {
    const cur = (indicator.result || [])[getIdx(kLineDataList, crosshair)]
    if (!cur || cur.mhull == null) return { name: 'Hull Suite', calcParamsText: `(${indicator.calcParams[0]})`, icons: [], values: [] }
    const col = cur.bull ? '#00ff00' : '#ff2233'
    return {
      name: 'Hull Suite',
      calcParamsText: `(${indicator.calcParams[0]})`,
      icons: [],
      values: [
        { title: 'MHULL: ', value: { text: fmtPrice(cur.mhull), color: col } },
        { title: 'SHULL: ', value: { text: fmtPrice(cur.shull), color: '#94a3b8' } },
      ],
    }
  },
  calc: (dataList, indicator) => {
    const len = Math.max(4, Number(indicator.calcParams[0]) || 55)
    const closes = dataList.map((d) => d.close)
    const hma = calcHma(closes, len)
    return dataList.map((_, i) => {
      const mh = hma[i]
      const sh = i >= 2 ? hma[i - 2] : null
      if (mh == null || sh == null) return {}
      const bull = mh > sh
      return {
        mhull: mh,
        shull: sh,
        bull,
        mhullUp: bull ? mh : null,
        mhullDn: !bull ? mh : null,
      }
    })
  },
}

// ============================================================================
// 2. UT BOT ALERTS [QuantNomad] (UT_BOT) [1, 10] (keyValue=1, atrPeriod=10)
// ============================================================================
export const utBotIndicator = {
  name: 'UT_BOT',
  shortName: 'UT Bot',
  series: 'price',
  calcParams: [1, 10],
  figures: [
    { key: 'stopUp', title: 'UT Stop: ', type: 'line', styles: () => ({ color: '#089981', size: 2.0 }) },
    { key: 'stopDn', title: 'UT Stop: ', type: 'line', styles: () => ({ color: '#f23645', size: 2.0 }) },
  ],
  createTooltipDataSource: ({ kLineDataList, indicator, crosshair }) => {
    const cur = (indicator.result || [])[getIdx(kLineDataList, crosshair)]
    if (!cur || cur.stop == null) return { name: 'UT Bot', calcParamsText: `(${indicator.calcParams.join(',')})`, icons: [], values: [] }
    const col = cur.pos === 1 ? '#089981' : '#f23645'
    return {
      name: 'UT Bot',
      calcParamsText: `(${indicator.calcParams.join(',')})`,
      icons: [],
      values: [
        { title: 'Trail: ', value: { text: fmtPrice(cur.stop), color: col } },
        { title: 'Signal: ', value: { text: cur.pos === 1 ? 'BUY' : 'SELL', color: col } },
      ],
    }
  },
  calc: (dataList, indicator) => {
    const keyVal = Math.max(0.5, Number(indicator.calcParams[0]) || 1)
    const atrLen = Math.max(2, Number(indicator.calcParams[1]) || 10)
    const tr = calcTr(dataList)
    const atr = calcRma(tr, atrLen)
    const out = []
    let stop = null
    let pos = 1
    for (let i = 0; i < dataList.length; i++) {
      const c = dataList[i].close
      const a = atr[i]
      if (a == null) {
        out.push({})
        continue
      }
      const nLoss = keyVal * a
      const prevC = i > 0 ? dataList[i - 1].close : c
      if (stop === null) {
        stop = c - nLoss
      } else if (c > stop && prevC > stop) {
        stop = Math.max(stop, c - nLoss)
      } else if (c < stop && prevC < stop) {
        stop = Math.min(stop, c + nLoss)
      } else if (c > stop) {
        stop = c - nLoss
      } else {
        stop = c + nLoss
      }
      if (c > stop) pos = 1
      else if (c < stop) pos = -1
      out.push({
        stop,
        pos,
        stopUp: pos === 1 ? stop : null,
        stopDn: pos === -1 ? stop : null,
      })
    }
    return out
  },
}

// ============================================================================
// 3. HALFTREND [Everget] (HALF_TREND) [2, 2]
// ============================================================================
export const halfTrendIndicator = {
  name: 'HALF_TREND',
  shortName: 'HalfTrend',
  series: 'price',
  calcParams: [2, 2],
  figures: [
    { key: 'htUp', title: 'HT: ', type: 'line', styles: () => ({ color: '#2962ff', size: 2.2 }) },
    { key: 'htDn', title: 'HT: ', type: 'line', styles: () => ({ color: '#f23645', size: 2.2 }) },
    { key: 'atrHi', title: '', type: 'line', styles: () => ({ color: 'rgba(41,98,255,0.45)', size: 1, style: 'dashed' }) },
    { key: 'atrLo', title: '', type: 'line', styles: () => ({ color: 'rgba(242,54,69,0.45)', size: 1, style: 'dashed' }) },
  ],
  createTooltipDataSource: ({ kLineDataList, indicator, crosshair }) => {
    const cur = (indicator.result || [])[getIdx(kLineDataList, crosshair)]
    if (!cur || cur.ht == null) return { name: 'HalfTrend', calcParamsText: `(${indicator.calcParams.join(',')})`, icons: [], values: [] }
    const col = cur.trend === 0 ? '#2962ff' : '#f23645'
    return {
      name: 'HalfTrend',
      calcParamsText: `(${indicator.calcParams.join(',')})`,
      icons: [],
      values: [{ title: 'HT: ', value: { text: fmtPrice(cur.ht), color: col } }],
    }
  },
  calc: (dataList, indicator) => {
    const amp = Math.max(1, Math.round(Number(indicator.calcParams[0]) || 2))
    const chDev = Math.max(0.5, Number(indicator.calcParams[1]) || 2)
    const n = dataList.length
    const highs = dataList.map((d) => d.high)
    const lows = dataList.map((d) => d.low)
    const tr = calcTr(dataList)
    const atr = calcRma(tr, 100)
    const highMa = calcSma(highs, amp)
    const lowMa = calcSma(lows, amp)

    const out = []
    let trend = 0 // 0 = up, 1 = down
    let nextTrend = 0
    let maxLow = lows[0] || 0
    let minHigh = highs[0] || 0
    let up = 0
    let down = 0

    for (let i = 0; i < n; i++) {
      let hiP = highs[i]
      let loP = lows[i]
      for (let j = Math.max(0, i - amp + 1); j <= i; j++) {
        if (highs[j] > hiP) hiP = highs[j]
        if (lows[j] < loP) loP = lows[j]
      }
      const hMa = highMa[i]
      const lMa = lowMa[i]
      const a = atr[i] != null ? atr[i] / 2 : (highs[i] - lows[i]) / 2
      const dev = chDev * a

      if (hMa == null || lMa == null) {
        out.push({})
        continue
      }

      if (nextTrend === 1) {
        maxLow = Math.max(loP, maxLow)
        if (hMa < maxLow && dataList[i].close < (i > 0 ? lows[i - 1] : lows[i])) {
          trend = 1
          nextTrend = 0
          minHigh = hiP
        }
      } else {
        minHigh = Math.min(hiP, minHigh)
        if (lMa > minHigh && dataList[i].close > (i > 0 ? highs[i - 1] : highs[i])) {
          trend = 0
          nextTrend = 1
          maxLow = loP
        }
      }

      if (trend === 0) {
        up = i > 0 && up > 0 ? Math.max(maxLow, up) : maxLow
        out.push({ ht: up, trend: 0, htUp: up, htDn: null, atrHi: up + dev, atrLo: up - dev })
      } else {
        down = i > 0 && down > 0 ? Math.min(minHigh, down) : minHigh
        out.push({ ht: down, trend: 1, htUp: null, htDn: down, atrHi: down + dev, atrLo: down - dev })
      }
    }
    return out
  },
}

// ============================================================================
// 4. ALPHATREND [KivancOzbilgic] (ALPHA_TREND) [1, 14]
// ============================================================================
export const alphaTrendIndicator = {
  name: 'ALPHA_TREND',
  shortName: 'AlphaTrend',
  series: 'price',
  calcParams: [1, 14],
  figures: [
    { key: 'at', title: 'AT: ', type: 'line', styles: () => ({ color: '#2962ff', size: 2.2 }) },
    { key: 'at2', title: 'AT[2]: ', type: 'line', styles: () => ({ color: '#f23645', size: 1.5, style: 'dashed' }) },
  ],
  createTooltipDataSource: ({ kLineDataList, indicator, crosshair }) => {
    const cur = (indicator.result || [])[getIdx(kLineDataList, crosshair)]
    if (!cur || cur.at == null) return { name: 'AlphaTrend', calcParamsText: `(${indicator.calcParams.join(',')})`, icons: [], values: [] }
    const col = cur.at >= (cur.at2 ?? cur.at) ? '#089981' : '#f23645'
    return {
      name: 'AlphaTrend',
      calcParamsText: `(${indicator.calcParams.join(',')})`,
      icons: [],
      values: [
        { title: 'AT: ', value: { text: fmtPrice(cur.at), color: col } },
        { title: 'AT[2]: ', value: { text: fmtPrice(cur.at2), color: '#f23645' } },
      ],
    }
  },
  calc: (dataList, indicator) => {
    const coeff = Math.max(0.5, Number(indicator.calcParams[0]) || 1.0)
    const ap = Math.max(2, Math.round(Number(indicator.calcParams[1]) || 14))
    const n = dataList.length
    const tr = calcTr(dataList)
    const atr = calcSma(tr, ap)

    // Compute MFI(ap) with RSI fallback when volume is zero
    const posMf = new Array(n).fill(0)
    const negMf = new Array(n).fill(0)
    let hasVol = false
    for (let i = 1; i < n; i++) {
      const tp = (dataList[i].high + dataList[i].low + dataList[i].close) / 3
      const ptp = (dataList[i - 1].high + dataList[i - 1].low + dataList[i - 1].close) / 3
      const vol = dataList[i].volume || 0
      if (vol > 0) hasVol = true
      const mf = tp * vol
      if (tp > ptp) posMf[i] = mf
      else if (tp < ptp) negMf[i] = mf
    }
    const gains = new Array(n).fill(0)
    const losses = new Array(n).fill(0)
    for (let i = 1; i < n; i++) {
      const d = dataList[i].close - dataList[i - 1].close
      gains[i] = d > 0 ? d : 0
      losses[i] = d < 0 ? -d : 0
    }
    const avgG = calcRma(gains, ap)
    const avgL = calcRma(losses, ap)

    const atArr = new Array(n).fill(null)
    for (let i = 0; i < n; i++) {
      if (atr[i] == null) continue
      let condBull = false
      if (hasVol && i >= ap) {
        let pSum = 0
        let nSum = 0
        for (let j = i - ap + 1; j <= i; j++) { pSum += posMf[j]; nSum += negMf[j] }
        const mfi = nSum === 0 ? 100 : 100 - 100 / (1 + pSum / nSum)
        condBull = mfi >= 50
      } else if (avgG[i] != null && avgL[i] != null) {
        const rsi = avgL[i] === 0 ? 100 : 100 - 100 / (1 + avgG[i] / avgL[i])
        condBull = rsi >= 50
      }
      const upT = dataList[i].low - atr[i] * coeff
      const downT = dataList[i].high + atr[i] * coeff
      const prevAt = i > 0 && atArr[i - 1] != null ? atArr[i - 1] : dataList[i].close
      atArr[i] = condBull ? Math.max(upT, prevAt) : Math.min(downT, prevAt)
    }

    return dataList.map((_, i) => ({
      at: atArr[i],
      at2: i >= 2 ? atArr[i - 2] : null,
    }))
  },
}

// ============================================================================
// 5. KELTNER CHANNELS [LazyBear / Classic] (KELTNER) [20, 2, 10]
// ============================================================================
export const keltnerIndicator = {
  name: 'KELTNER',
  shortName: 'Keltner',
  series: 'price',
  calcParams: [20, 2, 10],
  figures: [
    { key: 'upper', title: 'UP: ', type: 'line', styles: () => ({ color: '#38bdf8', size: 1.3 }) },
    { key: 'basis', title: 'MID: ', type: 'line', styles: () => ({ color: '#f59e0b', size: 1.5, style: 'dashed' }) },
    { key: 'lower', title: 'DN: ', type: 'line', styles: () => ({ color: '#38bdf8', size: 1.3 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Number(indicator.calcParams[0]) || 20)
    const mult = Math.max(0.5, Number(indicator.calcParams[1]) || 2)
    const atrLen = Math.max(2, Number(indicator.calcParams[2]) || 10)
    const basis = calcEma(dataList.map((d) => d.close), len)
    const atr = calcRma(calcTr(dataList), atrLen)
    return dataList.map((_, i) => {
      if (basis[i] == null || atr[i] == null) return {}
      return { upper: basis[i] + mult * atr[i], basis: basis[i], lower: basis[i] - mult * atr[i] }
    })
  },
}

// ============================================================================
// 6. DONCHIAN CHANNELS [Turtle Trading / Richard Donchian] (DONCHIAN) [20]
// ============================================================================
export const donchianIndicator = {
  name: 'DONCHIAN',
  shortName: 'Donchian',
  series: 'price',
  calcParams: [20],
  figures: [
    { key: 'upper', title: 'HI: ', type: 'line', styles: () => ({ color: '#10b981', size: 1.4 }) },
    { key: 'mid', title: 'MID: ', type: 'line', styles: () => ({ color: '#94a3b8', size: 1.2, style: 'dashed' }) },
    { key: 'lower', title: 'LO: ', type: 'line', styles: () => ({ color: '#ef4444', size: 1.4 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 20))
    return dataList.map((_, i) => {
      if (i < len - 1) return {}
      let hi = -Infinity
      let lo = Infinity
      for (let j = i - len + 1; j <= i; j++) {
        if (dataList[j].high > hi) hi = dataList[j].high
        if (dataList[j].low < lo) lo = dataList[j].low
      }
      return { upper: hi, mid: (hi + lo) / 2, lower: lo }
    })
  },
}

// ============================================================================
// 7. SSL CHANNEL [ErwinBeckers / Mihkel00] (SSL_CHANNEL) [10]
// ============================================================================
export const sslChannelIndicator = {
  name: 'SSL_CHANNEL',
  shortName: 'SSL',
  series: 'price',
  calcParams: [10],
  figures: [
    { key: 'sslUp', title: 'SSL Up: ', type: 'line', styles: () => ({ color: '#089981', size: 1.8 }) },
    { key: 'sslDown', title: 'SSL Dn: ', type: 'line', styles: () => ({ color: '#f23645', size: 1.8 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 10))
    const smaH = calcSma(dataList.map((d) => d.high), len)
    const smaL = calcSma(dataList.map((d) => d.low), len)
    let hlv = 1
    return dataList.map((d, i) => {
      if (smaH[i] == null || smaL[i] == null) return {}
      if (d.close > smaH[i]) hlv = 1
      else if (d.close < smaL[i]) hlv = -1
      return {
        sslUp: hlv < 0 ? smaL[i] : smaH[i],
        sslDown: hlv < 0 ? smaH[i] : smaL[i],
      }
    })
  },
}

// ============================================================================
// 8. TRIPLE EMA [Patrick Mulloy / Everget] (TEMA) [20, 50]
// ============================================================================
export const temaIndicator = {
  name: 'TEMA',
  shortName: 'TEMA',
  series: 'price',
  calcParams: [20, 50],
  figures: [
    { key: 'fast', title: 'TEMA20: ', type: 'line', styles: () => ({ color: '#38bdf8', size: 1.8 }) },
    { key: 'slow', title: 'TEMA50: ', type: 'line', styles: () => ({ color: '#f59e0b', size: 1.6 }) },
  ],
  calc: (dataList, indicator) => {
    const p1 = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 20))
    const p2 = Math.max(3, Math.round(Number(indicator.calcParams[1]) || 50))
    const closes = dataList.map((d) => d.close)
    const calcOne = (p) => {
      const e1 = calcEma(closes, p)
      const e2 = calcEma(e1, p)
      const e3 = calcEma(e2, p)
      return closes.map((_, i) => (e1[i] != null && e2[i] != null && e3[i] != null ? 3 * e1[i] - 3 * e2[i] + e3[i] : null))
    }
    const f = calcOne(p1)
    const s = calcOne(p2)
    return dataList.map((_, i) => ({ fast: f[i], slow: s[i] }))
  },
}

// ============================================================================
// 9. DOUBLE EMA [Patrick Mulloy] (DEMA) [20, 50]
// ============================================================================
export const demaIndicator = {
  name: 'DEMA',
  shortName: 'DEMA',
  series: 'price',
  calcParams: [20, 50],
  figures: [
    { key: 'fast', title: 'DEMA20: ', type: 'line', styles: () => ({ color: '#a855f7', size: 1.8 }) },
    { key: 'slow', title: 'DEMA50: ', type: 'line', styles: () => ({ color: '#ec4899', size: 1.6 }) },
  ],
  calc: (dataList, indicator) => {
    const p1 = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 20))
    const p2 = Math.max(3, Math.round(Number(indicator.calcParams[1]) || 50))
    const closes = dataList.map((d) => d.close)
    const calcOne = (p) => {
      const e1 = calcEma(closes, p)
      const e2 = calcEma(e1, p)
      return closes.map((_, i) => (e1[i] != null && e2[i] != null ? 2 * e1[i] - e2[i] : null))
    }
    const f = calcOne(p1)
    const s = calcOne(p2)
    return dataList.map((_, i) => ({ fast: f[i], slow: s[i] }))
  },
}

// ============================================================================
// 10. ZERO-LAG MOVING AVERAGE [John Ehlers / Everget] (ZLMA) [20]
// ============================================================================
export const zlmaIndicator = {
  name: 'ZLMA',
  shortName: 'ZLMA',
  series: 'price',
  calcParams: [20],
  figures: [
    { key: 'zlma', title: 'ZLMA: ', type: 'line', styles: () => ({ color: '#06b6d4', size: 2.0 }) },
    { key: 'ema', title: 'EMA: ', type: 'line', styles: () => ({ color: '#94a3b8', size: 1.3, style: 'dashed' }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(3, Math.round(Number(indicator.calcParams[0]) || 20))
    const lag = Math.max(1, Math.floor((len - 1) / 2))
    const closes = dataList.map((d) => d.close)
    const adj = closes.map((c, i) => (i >= lag ? c + (c - closes[i - lag]) : c))
    const zl = calcEma(adj, len)
    const base = calcEma(closes, len)
    return dataList.map((_, i) => ({ zlma: zl[i], ema: base[i] }))
  },
}

// ============================================================================
// 11. MCGINLEY DYNAMIC [John McGinley / Everget] (MCGINLEY) [14]
// ============================================================================
export const mcginleyIndicator = {
  name: 'MCGINLEY',
  shortName: 'McGinley',
  series: 'price',
  calcParams: [14],
  figures: [
    { key: 'md', title: 'MD: ', type: 'line', styles: () => ({ color: '#fbbf24', size: 2.0 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 14))
    let md = null
    return dataList.map((d) => {
      const c = d.close
      if (md === null || md <= 0) {
        md = c
      } else {
        const ratio = Math.max(0.5, Math.min(2.0, c / md))
        md = md + (c - md) / (0.6 * len * Math.pow(ratio, 4))
      }
      return { md }
    })
  },
}

// ============================================================================
// 12. WILLIAMS ALLIGATOR [Bill Williams] (ALLIGATOR) [13, 8, 5]
// ============================================================================
export const alligatorIndicator = {
  name: 'ALLIGATOR',
  shortName: 'Alligator',
  series: 'price',
  calcParams: [13, 8, 5],
  figures: [
    { key: 'jaw', title: 'Jaw: ', type: 'line', styles: () => ({ color: '#2962ff', size: 1.6 }) },
    { key: 'teeth', title: 'Teeth: ', type: 'line', styles: () => ({ color: '#f23645', size: 1.6 }) },
    { key: 'lips', title: 'Lips: ', type: 'line', styles: () => ({ color: '#089981', size: 1.6 }) },
  ],
  calc: (dataList, indicator) => {
    const pJaw = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 13))
    const pTeeth = Math.max(2, Math.round(Number(indicator.calcParams[1]) || 8))
    const pLips = Math.max(2, Math.round(Number(indicator.calcParams[2]) || 5))
    const hl2 = dataList.map((d) => (d.high + d.low) / 2)
    const jaw = calcRma(hl2, pJaw)
    const teeth = calcRma(hl2, pTeeth)
    const lips = calcRma(hl2, pLips)
    return dataList.map((_, i) => ({ jaw: jaw[i], teeth: teeth[i], lips: lips[i] }))
  },
}

export const COMMUNITY_OVERLAY_INDICATORS = [
  hullSuiteIndicator,
  utBotIndicator,
  halfTrendIndicator,
  alphaTrendIndicator,
  keltnerIndicator,
  donchianIndicator,
  sslChannelIndicator,
  temaIndicator,
  demaIndicator,
  zlmaIndicator,
  mcginleyIndicator,
  alligatorIndicator,
]
