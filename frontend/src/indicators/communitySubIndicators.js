/**
 * 20 Open-Source TradingView Community Sub-Pane Indicators for KlineCharts v9
 * Authors: Mihkel00 (QQE Mod), LazyBear (WAE, Fisher, Coppock, KVO, PPO, BOP, SMI, PMO, LinReg),
 * Marc Chaikin (Chaikin Osc, AD Line), Tushar Chande (Aroon), Donald Dorsey (Mass Index),
 * Richard Arms (EOM), Larry Connors / Everget (Connors RSI, RMI), Bill Williams (AC Osc),
 * QuantNomad (Z-Score), Classic (DPO).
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

function calcRsi(values, period) {
  const n = values.length
  const gains = new Array(n).fill(0)
  const losses = new Array(n).fill(0)
  for (let i = 1; i < n; i++) {
    const d = (values[i] ?? 0) - (values[i - 1] ?? 0)
    gains[i] = d > 0 ? d : 0
    losses[i] = d < 0 ? -d : 0
  }
  const ag = calcRma(gains, period)
  const al = calcRma(losses, period)
  return values.map((_, i) => {
    if (ag[i] == null || al[i] == null) return null
    if (al[i] === 0) return 100
    return 100 - 100 / (1 + ag[i] / al[i])
  })
}

function calcAdl(dataList) {
  let acc = 0
  return dataList.map((d) => {
    const range = d.high - d.low
    const mfm = range > 0 ? ((d.close - d.low) - (d.high - d.close)) / range : 0
    acc += mfm * (d.volume || 0)
    return acc
  })
}

// ============================================================================
// 13. QQE MOD [Mihkel00] (QQE_MOD) [6, 5, 3]
// ============================================================================
export const qqeModIndicator = {
  name: 'QQE_MOD',
  shortName: 'QQE Mod',
  calcParams: [6, 5, 3],
  precision: 2,
  figures: [
    {
      key: 'hist',
      title: 'QQE: ',
      type: 'bar',
      baseValue: 0,
      styles: (data) => ({
        color: (data?.current?.indicatorData?.hist ?? 0) >= 0 ? '#00e5ff' : '#f23645',
      }),
    },
    { key: 'fast', title: 'Fast: ', type: 'line', styles: () => ({ color: '#f59e0b', size: 1.5 }) },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const rsiLen = Math.max(2, Number(indicator.calcParams[0]) || 6)
    const sf = Math.max(2, Number(indicator.calcParams[1]) || 5)
    const qqeFactor = Math.max(1, Number(indicator.calcParams[2]) || 3)
    const rsi = calcRsi(dataList.map((d) => d.close), rsiLen)
    const rsiMa = calcEma(rsi, sf)
    const atrRsi = rsiMa.map((v, i) => (i > 0 && v != null && rsiMa[i - 1] != null ? Math.abs(v - rsiMa[i - 1]) : null))
    const wilders = rsiLen * 2 - 1
    const maAtr = calcEma(atrRsi, wilders)
    const dar = calcEma(maAtr, wilders).map((v) => (v != null ? v * qqeFactor : null))

    let longBand = 0
    let shortBand = 0
    let trend = 1
    return dataList.map((_, i) => {
      const r = rsiMa[i]
      const d = dar[i]
      if (r == null || d == null) return {}
      const newLong = r - d
      const newShort = r + d
      const prevR = i > 0 && rsiMa[i - 1] != null ? rsiMa[i - 1] : r
      longBand = prevR > longBand && r > longBand ? Math.max(longBand, newLong) : newLong
      shortBand = prevR < shortBand && r < shortBand ? Math.min(shortBand, newShort) : newShort
      if (r > shortBand) trend = 1
      else if (r < longBand) trend = -1
      const fastTrail = trend === 1 ? longBand : shortBand
      return { hist: r - 50, fast: fastTrail - 50, zero: 0 }
    })
  },
}

// ============================================================================
// 14. WADDAH ATTAR EXPLOSION [LazyBear / Waddah Attar] (WAE) [150, 20, 40, 20, 2]
// ============================================================================
export const waeIndicator = {
  name: 'WAE',
  shortName: 'WAE',
  calcParams: [150, 20, 40, 20, 2],
  precision: 2,
  figures: [
    {
      key: 'trendUp',
      title: 'Up: ',
      type: 'bar',
      baseValue: 0,
      styles: () => ({ color: '#089981' }),
    },
    {
      key: 'trendDn',
      title: 'Dn: ',
      type: 'bar',
      baseValue: 0,
      styles: () => ({ color: '#f23645' }),
    },
    { key: 'explosion', title: 'Explosion: ', type: 'line', styles: () => ({ color: '#f59e0b', size: 1.8 }) },
  ],
  calc: (dataList, indicator) => {
    const sens = Number(indicator.calcParams[0]) || 150
    const fastL = Number(indicator.calcParams[1]) || 20
    const slowL = Number(indicator.calcParams[2]) || 40
    const chL = Number(indicator.calcParams[3]) || 20
    const mult = Number(indicator.calcParams[4]) || 2
    const closes = dataList.map((d) => d.close)
    const ef = calcEma(closes, fastL)
    const es = calcEma(closes, slowL)
    const macd = closes.map((_, i) => (ef[i] != null && es[i] != null ? ef[i] - es[i] : null))
    const sma = calcSma(closes, chL)

    return dataList.map((_, i) => {
      if (i < chL || macd[i] == null || macd[i - 1] == null || sma[i] == null) return {}
      const t1 = (macd[i] - macd[i - 1]) * sens
      let variance = 0
      for (let j = i - chL + 1; j <= i; j++) {
        const diff = closes[j] - sma[i]
        variance += diff * diff
      }
      const sd = Math.sqrt(variance / chL)
      const expLine = 2 * mult * sd
      return {
        trendUp: t1 >= 0 ? t1 : 0,
        trendDn: t1 < 0 ? -t1 : 0,
        explosion: expLine,
      }
    })
  },
}

// ============================================================================
// 15. FISHER TRANSFORM [John Ehlers / LazyBear] (FISHER) [9]
// ============================================================================
export const fisherIndicator = {
  name: 'FISHER',
  shortName: 'Fisher',
  calcParams: [9],
  precision: 2,
  figures: [
    { key: 'fisher', title: 'Fisher: ', type: 'line', styles: () => ({ color: '#2962ff', size: 1.8 }) },
    { key: 'trigger', title: 'Trigger: ', type: 'line', styles: () => ({ color: '#ff6d00', size: 1.5 }) },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 9))
    const hl2 = dataList.map((d) => (d.high + d.low) / 2)
    let val = 0
    let fish = 0
    return dataList.map((_, i) => {
      if (i < len - 1) return {}
      let hi = -Infinity
      let lo = Infinity
      for (let j = i - len + 1; j <= i; j++) {
        if (hl2[j] > hi) hi = hl2[j]
        if (hl2[j] < lo) lo = hl2[j]
      }
      const norm = hi > lo ? (hl2[i] - lo) / (hi - lo) - 0.5 : 0
      val = Math.max(-0.999, Math.min(0.999, 0.66 * norm + 0.67 * val))
      const prevFish = fish
      fish = 0.5 * Math.log((1 + val) / (1 - val)) + 0.5 * prevFish
      return { fisher: fish, trigger: prevFish, zero: 0 }
    })
  },
}

// ============================================================================
// 16. COPPOCK CURVE [Edwin Coppock / LazyBear] (COPPOCK) [10, 14, 11]
// ============================================================================
export const coppockIndicator = {
  name: 'COPPOCK',
  shortName: 'Coppock',
  calcParams: [10, 14, 11],
  precision: 2,
  figures: [
    {
      key: 'coppock',
      title: 'Coppock: ',
      type: 'bar',
      baseValue: 0,
      styles: (data) => ({
        color: (data?.current?.indicatorData?.coppock ?? 0) >= 0 ? '#089981' : '#f23645',
      }),
    },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const wLen = Math.max(2, Number(indicator.calcParams[0]) || 10)
    const rLong = Math.max(2, Number(indicator.calcParams[1]) || 14)
    const rShort = Math.max(2, Number(indicator.calcParams[2]) || 11)
    const closes = dataList.map((d) => d.close)
    const rocSum = closes.map((c, i) => {
      if (i < Math.max(rLong, rShort)) return null
      const r1 = closes[i - rLong] ? ((c - closes[i - rLong]) / closes[i - rLong]) * 100 : 0
      const r2 = closes[i - rShort] ? ((c - closes[i - rShort]) / closes[i - rShort]) * 100 : 0
      return r1 + r2
    })
    const w = calcWma(rocSum, wLen)
    return dataList.map((_, i) => (w[i] != null ? { coppock: w[i], zero: 0 } : {}))
  },
}

// ============================================================================
// 17. CHAIKIN OSCILLATOR [Marc Chaikin] (CHAIKIN_OSC) [3, 10]
// ============================================================================
export const chaikinOscIndicator = {
  name: 'CHAIKIN_OSC',
  shortName: 'Chaikin Osc',
  calcParams: [3, 10],
  precision: 0,
  shouldFormatBigNumber: true,
  figures: [
    { key: 'osc', title: 'Chaikin: ', type: 'line', styles: () => ({ color: '#ec4899', size: 1.8 }) },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const fast = Math.max(2, Number(indicator.calcParams[0]) || 3)
    const slow = Math.max(3, Number(indicator.calcParams[1]) || 10)
    const adl = calcAdl(dataList)
    const ef = calcEma(adl, fast)
    const es = calcEma(adl, slow)
    return dataList.map((_, i) => (ef[i] != null && es[i] != null ? { osc: ef[i] - es[i], zero: 0 } : {}))
  },
}

// ============================================================================
// 18. KLINGER VOLUME OSCILLATOR [Stephen Klinger / LazyBear] (KVO) [34, 55, 13]
// ============================================================================
export const kvoIndicator = {
  name: 'KVO',
  shortName: 'KVO',
  calcParams: [34, 55, 13],
  precision: 0,
  shouldFormatBigNumber: true,
  figures: [
    { key: 'kvo', title: 'KVO: ', type: 'line', styles: () => ({ color: '#2962ff', size: 1.8 }) },
    { key: 'sig', title: 'Sig: ', type: 'line', styles: () => ({ color: '#f59e0b', size: 1.4 }) },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const fast = Number(indicator.calcParams[0]) || 34
    const slow = Number(indicator.calcParams[1]) || 55
    const sigL = Number(indicator.calcParams[2]) || 13
    const vf = dataList.map((d, i) => {
      if (i === 0) return 0
      const hlc = d.high + d.low + d.close
      const phlc = dataList[i - 1].high + dataList[i - 1].low + dataList[i - 1].close
      const dir = hlc >= phlc ? 1 : -1
      return dir * (d.volume || 0) * Math.max(0.01, (d.high - d.low) / Math.max(1e-6, d.close)) * 100
    })
    const ef = calcEma(vf, fast)
    const es = calcEma(vf, slow)
    const kvo = dataList.map((_, i) => (ef[i] != null && es[i] != null ? ef[i] - es[i] : null))
    const sig = calcEma(kvo, sigL)
    return dataList.map((_, i) => (kvo[i] != null ? { kvo: kvo[i], sig: sig[i], zero: 0 } : {}))
  },
}

// ============================================================================
// 19. PERCENTAGE PRICE OSCILLATOR [LazyBear / Classic] (PPO) [12, 26, 9]
// ============================================================================
export const ppoIndicator = {
  name: 'PPO',
  shortName: 'PPO',
  calcParams: [12, 26, 9],
  precision: 2,
  figures: [
    {
      key: 'hist',
      title: 'Hist: ',
      type: 'bar',
      baseValue: 0,
      styles: (data) => ({ color: (data?.current?.indicatorData?.hist ?? 0) >= 0 ? '#089981' : '#f23645' }),
    },
    { key: 'ppo', title: 'PPO: ', type: 'line', styles: () => ({ color: '#2962ff', size: 1.7 }) },
    { key: 'sig', title: 'Sig: ', type: 'line', styles: () => ({ color: '#ff6d00', size: 1.4 }) },
  ],
  calc: (dataList, indicator) => {
    const f = Number(indicator.calcParams[0]) || 12
    const s = Number(indicator.calcParams[1]) || 26
    const sg = Number(indicator.calcParams[2]) || 9
    const closes = dataList.map((d) => d.close)
    const ef = calcEma(closes, f)
    const es = calcEma(closes, s)
    const ppo = closes.map((_, i) => (ef[i] != null && es[i] ? ((ef[i] - es[i]) / es[i]) * 100 : null))
    const sig = calcEma(ppo, sg)
    return dataList.map((_, i) => (ppo[i] != null ? { ppo: ppo[i], sig: sig[i], hist: sig[i] != null ? ppo[i] - sig[i] : 0 } : {}))
  },
}

// ============================================================================
// 20. DETRENDED PRICE OSCILLATOR [Classic] (DPO) [20]
// ============================================================================
export const dpoIndicator = {
  name: 'DPO',
  shortName: 'DPO',
  calcParams: [20],
  precision: 2,
  figures: [
    { key: 'dpo', title: 'DPO: ', type: 'line', styles: () => ({ color: '#38bdf8', size: 1.7 }) },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(4, Math.round(Number(indicator.calcParams[0]) || 20))
    const shift = Math.floor(len / 2) + 1
    const closes = dataList.map((d) => d.close)
    const sma = calcSma(closes, len)
    return dataList.map((d, i) => {
      if (i < shift || sma[i] == null) return {}
      return { dpo: closes[i - shift] - sma[i], zero: 0 }
    })
  },
}

// ============================================================================
// 21. AROON UP & DOWN [Tushar Chande] (AROON) [14]
// ============================================================================
export const aroonIndicator = {
  name: 'AROON',
  shortName: 'Aroon',
  calcParams: [14],
  precision: 1,
  figures: [
    { key: 'up', title: 'Up: ', type: 'line', styles: () => ({ color: '#089981', size: 1.8 }) },
    { key: 'down', title: 'Dn: ', type: 'line', styles: () => ({ color: '#f23645', size: 1.8 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 14))
    return dataList.map((_, i) => {
      if (i < len) return {}
      let hiIdx = i
      let loIdx = i
      for (let j = i - len; j <= i; j++) {
        if (dataList[j].high >= dataList[hiIdx].high) hiIdx = j
        if (dataList[j].low <= dataList[loIdx].low) loIdx = j
      }
      return {
        up: ((len - (i - hiIdx)) / len) * 100,
        down: ((len - (i - loIdx)) / len) * 100,
      }
    })
  },
}

// ============================================================================
// 22. BALANCE OF POWER [Igor Livshin / LazyBear] (BOP) [14]
// ============================================================================
export const bopIndicator = {
  name: 'BOP',
  shortName: 'BOP',
  calcParams: [14],
  precision: 3,
  figures: [
    {
      key: 'bop',
      title: 'BOP: ',
      type: 'bar',
      baseValue: 0,
      styles: (data) => ({ color: (data?.current?.indicatorData?.bop ?? 0) >= 0 ? '#089981' : '#f23645' }),
    },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 14))
    const raw = dataList.map((d) => (d.high > d.low ? (d.close - d.open) / (d.high - d.low) : 0))
    const sm = calcSma(raw, len)
    return dataList.map((_, i) => (sm[i] != null ? { bop: sm[i], zero: 0 } : {}))
  },
}

// ============================================================================
// 23. MASS INDEX [Donald Dorsey] (MASS_INDEX) [9, 25]
// ============================================================================
export const massIndexIndicator = {
  name: 'MASS_INDEX',
  shortName: 'MassIdx',
  calcParams: [9, 25],
  precision: 2,
  figures: [
    { key: 'mi', title: 'MI: ', type: 'line', styles: () => ({ color: '#a855f7', size: 1.8 }) },
    { key: 'bulge', title: '', type: 'line', styles: () => ({ color: '#f59e0b', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const eLen = Math.max(2, Number(indicator.calcParams[0]) || 9)
    const sumL = Math.max(5, Number(indicator.calcParams[1]) || 25)
    const span = dataList.map((d) => Math.max(1e-6, d.high - d.low))
    const e1 = calcEma(span, eLen)
    const e2 = calcEma(e1, eLen)
    const ratio = span.map((_, i) => (e1[i] != null && e2[i] ? e1[i] / e2[i] : null))
    return dataList.map((_, i) => {
      if (i < sumL - 1) return {}
      let sum = 0
      for (let j = i - sumL + 1; j <= i; j++) {
        if (ratio[j] == null) return {}
        sum += ratio[j]
      }
      return { mi: sum, bulge: 27 }
    })
  },
}

// ============================================================================
// 24. EASE OF MOVEMENT [Richard Arms] (EOM) [14]
// ============================================================================
export const eomIndicator = {
  name: 'EOM',
  shortName: 'EOM',
  calcParams: [14],
  precision: 2,
  figures: [
    { key: 'eom', title: 'EOM: ', type: 'line', styles: () => ({ color: '#10b981', size: 1.7 }) },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 14))
    const raw = dataList.map((d, i) => {
      if (i === 0) return 0
      const dm = (d.high + d.low) / 2 - (dataList[i - 1].high + dataList[i - 1].low) / 2
      const hl = Math.max(1e-6, d.high - d.low)
      const vol = Math.max(1, d.volume || 1)
      return (dm * hl * 1e6) / vol
    })
    const sm = calcSma(raw, len)
    return dataList.map((_, i) => (sm[i] != null ? { eom: sm[i], zero: 0 } : {}))
  },
}

// ============================================================================
// 25. CONNORS RSI [Larry Connors / Everget] (CONNORS_RSI) [3, 2, 100]
// ============================================================================
export const connorsRsiIndicator = {
  name: 'CONNORS_RSI',
  shortName: 'CRSI',
  calcParams: [3, 2, 100],
  precision: 2,
  figures: [
    { key: 'crsi', title: 'CRSI: ', type: 'line', styles: () => ({ color: '#2962ff', size: 1.8 }) },
    { key: 'ob', title: '', type: 'line', styles: () => ({ color: '#ef4444', style: 'dashed', size: 1 }) },
    { key: 'os', title: '', type: 'line', styles: () => ({ color: '#10b981', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const rLen = Math.max(2, Number(indicator.calcParams[0]) || 3)
    const uLen = Math.max(2, Number(indicator.calcParams[1]) || 2)
    const rocL = Math.max(10, Number(indicator.calcParams[2]) || 100)
    const closes = dataList.map((d) => d.close)
    const rsiClose = calcRsi(closes, rLen)

    const streak = new Array(closes.length).fill(0)
    for (let i = 1; i < closes.length; i++) {
      if (closes[i] > closes[i - 1]) streak[i] = streak[i - 1] >= 0 ? streak[i - 1] + 1 : 1
      else if (closes[i] < closes[i - 1]) streak[i] = streak[i - 1] <= 0 ? streak[i - 1] - 1 : -1
      else streak[i] = 0
    }
    const rsiStreak = calcRsi(streak, uLen)

    const roc1 = closes.map((c, i) => (i > 0 && closes[i - 1] ? ((c - closes[i - 1]) / closes[i - 1]) * 100 : 0))
    return dataList.map((_, i) => {
      if (rsiClose[i] == null || rsiStreak[i] == null || i < 20) return {}
      const win = Math.min(i, rocL)
      let less = 0
      for (let j = i - win; j < i; j++) {
        if (roc1[j] < roc1[i]) less++
      }
      const pRank = (less / win) * 100
      return { crsi: (rsiClose[i] + rsiStreak[i] + pRank) / 3, ob: 70, os: 30 }
    })
  },
}

// ============================================================================
// 26. STOCHASTIC MOMENTUM INDEX [William Blau / LazyBear] (SMI) [10, 3, 3]
// ============================================================================
export const smiIndicator = {
  name: 'SMI',
  shortName: 'SMI',
  calcParams: [10, 3, 3],
  precision: 2,
  figures: [
    { key: 'smi', title: 'SMI: ', type: 'line', styles: () => ({ color: '#06b6d4', size: 1.8 }) },
    { key: 'sig', title: 'Sig: ', type: 'line', styles: () => ({ color: '#f23645', size: 1.4 }) },
    { key: 'ob', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
    { key: 'os', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const kLen = Math.max(2, Number(indicator.calcParams[0]) || 10)
    const dLen = Math.max(2, Number(indicator.calcParams[1]) || 3)
    const sigLen = Math.max(1, Number(indicator.calcParams[2]) || 3)
    const dRel = dataList.map((d, i) => {
      if (i < kLen - 1) return null
      let hi = -Infinity
      let lo = Infinity
      for (let j = i - kLen + 1; j <= i; j++) {
        if (dataList[j].high > hi) hi = dataList[j].high
        if (dataList[j].low < lo) lo = dataList[j].low
      }
      return d.close - (hi + lo) / 2
    })
    const hlDiff = dataList.map((_, i) => {
      if (i < kLen - 1) return null
      let hi = -Infinity
      let lo = Infinity
      for (let j = i - kLen + 1; j <= i; j++) {
        if (dataList[j].high > hi) hi = dataList[j].high
        if (dataList[j].low < lo) lo = dataList[j].low
      }
      return hi - lo
    })
    const num = calcEma(calcEma(dRel, dLen), dLen)
    const den = calcEma(calcEma(hlDiff, dLen), dLen)
    const smi = dataList.map((_, i) => (num[i] != null && den[i] ? (num[i] / (den[i] / 2)) * 100 : null))
    const sig = calcEma(smi, sigLen)
    return dataList.map((_, i) => (smi[i] != null ? { smi: smi[i], sig: sig[i], ob: 40, os: -40 } : {}))
  },
}

// ============================================================================
// 27. RELATIVE MOMENTUM INDEX [Roger Altman / Everget] (RMI) [14, 5]
// ============================================================================
export const rmiIndicator = {
  name: 'RMI',
  shortName: 'RMI',
  calcParams: [14, 5],
  precision: 2,
  figures: [
    { key: 'rmi', title: 'RMI: ', type: 'line', styles: () => ({ color: '#a855f7', size: 1.8 }) },
    { key: 'ob', title: '', type: 'line', styles: () => ({ color: '#ef4444', style: 'dashed', size: 1 }) },
    { key: 'os', title: '', type: 'line', styles: () => ({ color: '#10b981', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Number(indicator.calcParams[0]) || 14)
    const mom = Math.max(1, Number(indicator.calcParams[1]) || 5)
    const n = dataList.length
    const up = new Array(n).fill(0)
    const dn = new Array(n).fill(0)
    for (let i = mom; i < n; i++) {
      const diff = dataList[i].close - dataList[i - mom].close
      up[i] = diff > 0 ? diff : 0
      dn[i] = diff < 0 ? -diff : 0
    }
    const au = calcRma(up, len)
    const ad = calcRma(dn, len)
    return dataList.map((_, i) => {
      if (au[i] == null || ad[i] == null) return {}
      const rmi = ad[i] === 0 ? 100 : 100 - 100 / (1 + au[i] / ad[i])
      return { rmi, ob: 70, os: 30 }
    })
  },
}

// ============================================================================
// 28. ACCELERATOR OSCILLATOR [Bill Williams] (AC_OSC) [5, 34, 5]
// ============================================================================
export const acOscIndicator = {
  name: 'AC_OSC',
  shortName: 'AC Osc',
  calcParams: [5, 34, 5],
  precision: 2,
  figures: [
    {
      key: 'ac',
      title: 'AC: ',
      type: 'bar',
      baseValue: 0,
      styles: (data) => {
        const cur = data?.current?.indicatorData?.ac ?? 0
        const prev = data?.prev?.indicatorData?.ac ?? cur
        return { color: cur >= prev ? '#089981' : '#f23645' }
      },
    },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const f = Number(indicator.calcParams[0]) || 5
    const s = Number(indicator.calcParams[1]) || 34
    const sm = Number(indicator.calcParams[2]) || 5
    const hl2 = dataList.map((d) => (d.high + d.low) / 2)
    const sma5 = calcSma(hl2, f)
    const sma34 = calcSma(hl2, s)
    const aoFast = hl2.map((_, i) => (sma5[i] != null && sma34[i] != null ? sma5[i] - sma34[i] : null))
    const aoSma = calcSma(aoFast, sm)
    return dataList.map((_, i) => (aoFast[i] != null && aoSma[i] != null ? { ac: aoFast[i] - aoSma[i], zero: 0 } : {}))
  },
}

// ============================================================================
// 29. DECISIONPOINT PMO [Carl Swenlin / LazyBear] (PMO) [35, 20, 10]
// ============================================================================
export const pmoIndicator = {
  name: 'PMO',
  shortName: 'PMO',
  calcParams: [35, 20, 10],
  precision: 2,
  figures: [
    { key: 'pmo', title: 'PMO: ', type: 'line', styles: () => ({ color: '#22c55e', size: 1.8 }) },
    { key: 'sig', title: 'Sig: ', type: 'line', styles: () => ({ color: '#f23645', size: 1.5 }) },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const l1 = Math.max(2, Number(indicator.calcParams[0]) || 35)
    const l2 = Math.max(2, Number(indicator.calcParams[1]) || 20)
    const sg = Math.max(2, Number(indicator.calcParams[2]) || 10)
    const roc1 = dataList.map((d, i) => (i > 0 && dataList[i - 1].close ? ((d.close - dataList[i - 1].close) / dataList[i - 1].close) * 100 : 0))
    const k1 = 2 / l1
    const k2 = 2 / l2
    const sm1 = new Array(dataList.length).fill(null)
    const pmo = new Array(dataList.length).fill(null)
    for (let i = 1; i < dataList.length; i++) {
      sm1[i] = sm1[i - 1] == null ? roc1[i] * 10 : sm1[i - 1] + k1 * (roc1[i] * 10 - sm1[i - 1])
      pmo[i] = pmo[i - 1] == null ? sm1[i] : pmo[i - 1] + k2 * (sm1[i] - pmo[i - 1])
    }
    const sig = calcEma(pmo, sg)
    return dataList.map((_, i) => (i >= l1 && pmo[i] != null ? { pmo: pmo[i], sig: sig[i], zero: 0 } : {}))
  },
}

// ============================================================================
// 30. LINEAR REGRESSION SLOPE [LazyBear] (LINREG_SLOPE) [20, 5]
// ============================================================================
export const linregSlopeIndicator = {
  name: 'LINREG_SLOPE',
  shortName: 'LinReg Slope',
  calcParams: [20, 5],
  precision: 3,
  figures: [
    {
      key: 'slope',
      title: 'Slope%: ',
      type: 'bar',
      baseValue: 0,
      styles: (data) => ({ color: (data?.current?.indicatorData?.slope ?? 0) >= 0 ? '#089981' : '#f23645' }),
    },
    { key: 'sig', title: 'Sig: ', type: 'line', styles: () => ({ color: '#f59e0b', size: 1.5 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(4, Math.round(Number(indicator.calcParams[0]) || 20))
    const sg = Math.max(2, Math.round(Number(indicator.calcParams[1]) || 5))
    const closes = dataList.map((d) => d.close)
    const xMean = (len - 1) / 2
    let xVar = 0
    for (let k = 0; k < len; k++) xVar += (k - xMean) * (k - xMean)
    const slopes = closes.map((c, i) => {
      if (i < len - 1 || !c) return null
      let yMean = 0
      for (let k = 0; k < len; k++) yMean += closes[i - len + 1 + k]
      yMean /= len
      let cov = 0
      for (let k = 0; k < len; k++) cov += (k - xMean) * (closes[i - len + 1 + k] - yMean)
      return ((cov / xVar) / c) * 100
    })
    const sig = calcEma(slopes, sg)
    return dataList.map((_, i) => (slopes[i] != null ? { slope: slopes[i], sig: sig[i] } : {}))
  },
}

// ============================================================================
// 31. MEAN-REVERSION Z-SCORE [QuantNomad] (ZSCORE) [20]
// ============================================================================
export const zscoreIndicator = {
  name: 'ZSCORE',
  shortName: 'Z-Score',
  calcParams: [20],
  precision: 2,
  figures: [
    { key: 'z', title: 'Z: ', type: 'line', styles: () => ({ color: '#38bdf8', size: 1.8 }) },
    { key: 'up2', title: '', type: 'line', styles: () => ({ color: '#ef4444', style: 'dashed', size: 1 }) },
    { key: 'zero', title: '', type: 'line', styles: () => ({ color: '#475569', style: 'dashed', size: 1 }) },
    { key: 'dn2', title: '', type: 'line', styles: () => ({ color: '#10b981', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(5, Math.round(Number(indicator.calcParams[0]) || 20))
    const closes = dataList.map((d) => d.close)
    const sma = calcSma(closes, len)
    return dataList.map((d, i) => {
      if (sma[i] == null) return {}
      let sumSq = 0
      for (let j = i - len + 1; j <= i; j++) {
        const diff = closes[j] - sma[i]
        sumSq += diff * diff
      }
      const sd = Math.sqrt(sumSq / len)
      const z = sd > 1e-9 ? (d.close - sma[i]) / sd : 0
      return { z, up2: 2, zero: 0, dn2: -2 }
    })
  },
}

// ============================================================================
// 32. ACCUMULATION / DISTRIBUTION LINE [Marc Chaikin] (AD_LINE) [20]
// ============================================================================
export const adLineIndicator = {
  name: 'AD_LINE',
  shortName: 'A/D Line',
  calcParams: [20],
  precision: 0,
  shouldFormatBigNumber: true,
  figures: [
    { key: 'adl', title: 'ADL: ', type: 'line', styles: () => ({ color: '#089981', size: 1.8 }) },
    { key: 'ema', title: 'EMA20: ', type: 'line', styles: () => ({ color: '#f59e0b', size: 1.4, style: 'dashed' }) },
  ],
  calc: (dataList, indicator) => {
    const len = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 20))
    const adl = calcAdl(dataList)
    const ema = calcEma(adl, len)
    return dataList.map((_, i) => ({ adl: adl[i], ema: ema[i] }))
  },
}

// ============================================================================
// 33. LARRY CONNORS RSI(2) QUANT MEAN-REVERSION (RSI2) [2, 5, 70]
// ============================================================================
export const rsi2Indicator = {
  name: 'RSI2',
  shortName: 'RSI(2)',
  calcParams: [2, 5, 70],
  precision: 1,
  figures: [
    { key: 'rsi2', title: 'RSI2: ', type: 'line', styles: () => ({ color: '#22c55e', size: 1.8 }) },
    { key: 'ob', title: '', type: 'line', styles: () => ({ color: '#ef4444', style: 'dashed', size: 1 }) },
    { key: 'os', title: '', type: 'line', styles: () => ({ color: '#10b981', style: 'dashed', size: 1 }) },
  ],
  calc: (dataList, indicator) => {
    const period = Math.max(2, Math.round(Number(indicator.calcParams[0]) || 2))
    const osLvl = Number(indicator.calcParams[1]) || 5
    const obLvl = Number(indicator.calcParams[2]) || 70
    const closes = dataList.map((d) => d.close)
    const vals = calcRsi(closes, period)
    return dataList.map((_, i) => (vals[i] != null ? { rsi2: vals[i], ob: obLvl, os: osLvl } : {}))
  },
}

export const COMMUNITY_SUB_INDICATORS = [
  qqeModIndicator,
  waeIndicator,
  fisherIndicator,
  coppockIndicator,
  chaikinOscIndicator,
  kvoIndicator,
  ppoIndicator,
  dpoIndicator,
  aroonIndicator,
  bopIndicator,
  massIndexIndicator,
  eomIndicator,
  connorsRsiIndicator,
  smiIndicator,
  rmiIndicator,
  acOscIndicator,
  pmoIndicator,
  linregSlopeIndicator,
  zscoreIndicator,
  adLineIndicator,
  rsi2Indicator,
]
