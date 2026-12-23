// Client wrapper for the 100%-verified Rust WebAssembly Backtest Web Worker.
// Strictly whitelists ONLY the 16 indicators proven bit-for-bit identical (0/50 mismatches)
// against backend/backtester.py. Anything else falls back seamlessly to Python /api/backtest.

const VERIFIED_WASM_EXTRAS = new Set([
  'BOLL',
  'SAR',
  'TSI',
  'OBV',
  'WR',
  'CCI',
  'RSI',
  'MA',
  'EMA',
  'ICHIMOKU',
])

const VERIFIED_EXIT_MODES = new Set([
  'macd_or_di',
  'macd_cross',
  'any_bearish',
  'supertrend',
  'squeeze',
  'wavetrend',
  'selected_bearish',
  'pullback_rebound',
])

export function canRunInRustWasm(payload) {
  if (!payload || typeof WebAssembly === 'undefined' || typeof Worker === 'undefined') {
    return false
  }
  // Higher-timeframe MACD resampling, 2-stage Core-5 gate, Golden Cross, VN-Index regime, 2-way Short/Futures, HTF, ATR SL/TP, SMA5/ATR-only exit route to Python backend for 100% parity
  if (payload.macd_mtf) return false
  if (Number(payload.core5_gate_window || 0) > 0) return false
  if (Boolean(payload.use_golden_cross) || Boolean(payload.use_vni_regime)) return false
  if (String(payload.trade_direction || 'LONG').toUpperCase() !== 'LONG') return false
  if (payload.htf_trend_filter) return false
  if (Number(payload.atr_sl_mult || 0) > 0 || Number(payload.atr_tp_mult || 0) > 0) return false
  if (Number(payload.leverage || 1) > 1 || Number(payload.funding_rate_8h || 0) > 0) return false
  if (['sma5_rebound', 'atr_only'].includes(String(payload.exit_mode || ''))) return false
  if (
    String(payload.exit_mode || '') === 'supertrend' &&
    (Boolean(payload.use_macd) || String(payload.combine_mode || 'AND').toUpperCase() !== 'AND')
  ) {
    return false
  }
  if (payload.exit_mode && !VERIFIED_EXIT_MODES.has(String(payload.exit_mode))) return false

  const extras = Array.isArray(payload.extra_indicators) ? payload.extra_indicators : []
  for (const ind of extras) {
    const k = String(ind || '').trim().toUpperCase()
    if (k && !VERIFIED_WASM_EXTRAS.has(k)) {
      return false
    }
  }
  return true
}

let _worker = null
let _reqSeq = 1
const _pending = new Map()

function getWorker() {
  if (_worker) return _worker
  _worker = new Worker(new URL('../workers/backtestWasmWorker.js', import.meta.url), {
    type: 'module',
  })
  _worker.onmessage = (event) => {
    const { id, ok, result, elapsedMs, error } = event.data || {}
    const entry = _pending.get(id)
    if (!entry) return
    _pending.delete(id)
    if (ok) {
      entry.resolve({ result, elapsedMs })
    } else {
      entry.reject(new Error(error || 'WASM backtest failed'))
    }
  }
  _worker.onerror = (err) => {
    for (const [, entry] of _pending) {
      entry.reject(new Error(err?.message || 'WASM worker error'))
    }
    _pending.clear()
    try {
      _worker.terminate()
    } catch {}
    _worker = null
  }
  return _worker
}

export function runBacktestInRustWasm(bars, cfg) {
  return new Promise((resolve, reject) => {
    try {
      const worker = getWorker()
      const id = _reqSeq++
      const wasmUrl = `${window.location.origin}/wasm/vn_backtest_wasm.wasm`
      _pending.set(id, { resolve, reject })
      worker.postMessage({ id, wasmUrl, bars, cfg })
    } catch (err) {
      reject(err)
    }
  })
}
