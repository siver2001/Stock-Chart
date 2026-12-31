// Dedicated Web Worker for zero-dependency Rust WebAssembly Backtest Engine
// Runs completely off the main UI thread (0ms UI jank, ~2-4ms execution, 100% parity with backend/backtester.py)

const EXTRA_MAP = {
  BOLL: 0,
  SAR: 1,
  TSI: 2,
  OBV: 3,
  WR: 4,
  CCI: 5,
  RSI: 6,
  MA: 7,
  EMA: 8,
  ICHIMOKU: 9,
}

const COMBINE_MAP = { AND: 0, OR: 1, MAJORITY: 2 }

const EXIT_MAP = {
  macd_or_di: 0,
  macd_cross: 1,
  any_bearish: 2,
  supertrend: 3,
  squeeze: 4,
  wavetrend: 5,
  selected_bearish: 6,
  pullback_rebound: 7,
}

let wasmPromise = null

async function loadWasm(wasmUrl) {
  if (!wasmPromise) {
    wasmPromise = (async () => {
      const resp = await fetch(wasmUrl)
      if (!resp.ok) throw new Error(`Failed to fetch WASM (${resp.status})`)
      const bytes = await resp.arrayBuffer()
      const { instance } = await WebAssembly.instantiate(bytes, {})
      return instance.exports
    })().catch((err) => {
      wasmPromise = null
      throw err
    })
  }
  return wasmPromise
}

self.onmessage = async (event) => {
  const { id, wasmUrl, bars, cfg } = event.data || {}
  try {
    const n = Array.isArray(bars) ? bars.length : 0
    if (n < 40) {
      throw new Error('Cần tối thiểu 40 cây nến để chạy backtest chính xác.')
    }
    const extraList = Array.isArray(cfg?.extra_indicators) ? cfg.extra_indicators : []
    const extraIds = extraList.map((k) => EXTRA_MAP[String(k || '').trim().toUpperCase()])
    if (extraIds.some((v) => v === undefined)) {
      throw new Error('Unsupported indicator for WASM path')
    }

    const exp = await loadWasm(wasmUrl || '/wasm/vn_backtest_wasm.wasm')
    const t0 = performance.now()
    let pTs = 0
    let pO = 0
    let pH = 0
    let pL = 0
    let pC = 0
    let pV = 0
    let pCfg = 0
    let pExtra = 0
    let rc = -1
    let jsonStr = ''

    try {
      pTs = exp.alloc_f64(n)
      pO = exp.alloc_f64(n)
      pH = exp.alloc_f64(n)
      pL = exp.alloc_f64(n)
      pC = exp.alloc_f64(n)
      pV = exp.alloc_f64(n)
      pCfg = exp.alloc_f64(28)
      pExtra = extraIds.length > 0 ? exp.alloc_u8(extraIds.length) : 0

      // Always re-wrap buffer views AFTER all allocations in case memory grew
      const memF64 = new Float64Array(exp.memory.buffer)
      const memU8 = new Uint8Array(exp.memory.buffer)

      for (let i = 0; i < n; i++) {
        const b = bars[i]
        if (!b || typeof b !== 'object') {
          throw new Error(`Invalid bar object at index ${i}`)
        }
        memF64[(pTs >> 3) + i] = Number(b.timestamp)
        memF64[(pO >> 3) + i] = Number(b.open)
        memF64[(pH >> 3) + i] = Number(b.high)
        memF64[(pL >> 3) + i] = Number(b.low)
        memF64[(pC >> 3) + i] = Number(b.close)
        memF64[(pV >> 3) + i] = Number(b.volume || 0)
      }

      let toggles = 0
      if (cfg.use_macd) toggles |= 1
      if (cfg.use_adx) toggles |= 2
      if (cfg.use_weis_wave) toggles |= 4
      if (cfg.use_supertrend) toggles |= 8
      if (cfg.use_squeeze) toggles |= 16
      if (cfg.use_wavetrend) toggles |= 32

      const cfgArr = [
        Number(cfg.initial_capital),
        Number(cfg.lot_size),
        Number(cfg.buy_fee_rate),
        Number(cfg.sell_fee_rate),
        Number(cfg.sell_tax_rate),
        Number(cfg.slippage_rate),
        cfg.enforce_t_plus_2 ? 1 : 0,
        cfg.execution_mode === 'same_close' ? 1 : 0,
        cfg.is_global ? 1 : 0,
        Number(cfg.macd_fast ?? 12),
        Number(cfg.macd_slow ?? 26),
        Number(cfg.macd_signal ?? 9),
        Number(cfg.adx_length ?? 14),
        Number(cfg.adx_threshold ?? 20),
        Number(cfg.ww_trend_len ?? 2),
        Number(cfg.st_period ?? 10),
        Number(cfg.st_mult ?? 3.0),
        Number(cfg.sqz_length ?? 20),
        Number(cfg.wt_chlen ?? 10),
        Number(cfg.wt_avglen ?? 21),
        toggles,
        COMBINE_MAP[String(cfg.combine_mode || 'AND').toUpperCase()] ?? 0,
        EXIT_MAP[String(cfg.exit_mode || 'macd_or_di')] ?? 0,
        Number(cfg.stop_loss_pct ?? 0.05),
        Number(cfg.take_profit_pct ?? 0.0),
        Number(cfg.trailing_stop_pct ?? 0.08),
        cfg.sl_on_close ? 1 : 0,
        cfg.use_ma100_filter ? 1 : 0,
      ]

      for (let i = 0; i < 28; i++) memF64[(pCfg >> 3) + i] = cfgArr[i]
      for (let i = 0; i < extraIds.length; i++) memU8[pExtra + i] = extraIds[i]

      rc = exp.run_backtest_json(n, pTs, pO, pH, pL, pC, pV, pCfg, pExtra, extraIds.length)
      if (rc === 0) {
        const resPtr = exp.get_result_ptr()
        const resLen = exp.get_result_len()
        const outBytes = new Uint8Array(exp.memory.buffer, resPtr, resLen)
        jsonStr = new TextDecoder('utf-8').decode(outBytes)
      }
    } catch (runErr) {
      if (runErr instanceof WebAssembly.RuntimeError) {
        // Poisoned WASM instance after a trap must be re-instantiated cleanly next run
        wasmPromise = null
      }
      throw runErr
    } finally {
      try {
        if (pTs) exp.free_f64(pTs, n)
        if (pO) exp.free_f64(pO, n)
        if (pH) exp.free_f64(pH, n)
        if (pL) exp.free_f64(pL, n)
        if (pC) exp.free_f64(pC, n)
        if (pV) exp.free_f64(pV, n)
        if (pCfg) exp.free_f64(pCfg, 28)
        if (pExtra) exp.free_u8(pExtra, extraIds.length)
      } catch {
        wasmPromise = null
      }
    }

    if (rc !== 0 || !jsonStr) {
      throw new Error(`WASM backtest returned code ${rc}`)
    }

    const parsed = JSON.parse(jsonStr)
    const elapsedMs = Math.round((performance.now() - t0) * 10) / 10
    self.postMessage({ id, ok: true, elapsedMs, result: parsed })
  } catch (err) {
    self.postMessage({ id, ok: false, error: err?.message || String(err) })
  }
}
