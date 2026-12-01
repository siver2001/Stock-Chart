import React, { useState, useMemo } from 'react'
import { X, Radar, Play, Sparkles, ExternalLink, Filter, ShieldCheck, Plus, Check } from 'lucide-react'
import { runSignalScreener } from '../api/stockApi'
import { formatMarketPrice } from '../utils/marketMeta'

const NON_TRADABLE = new Set(['VOL', 'VOLUME_PROFILE'])

const UNIVERSES = [
  { id: 'VN_MARKET', label: 'Toàn thị trường VN (Chuẩn)' },
  { id: 'WATCHLIST', label: 'Watchlist của tôi' },
  { id: 'VN30', label: 'VN30' },
  { id: 'BANKING', label: 'Ngân hàng' },
  { id: 'SECURITIES', label: 'Chứng khoán' },
  { id: 'REAL_ESTATE', label: 'Bất động sản' },
  { id: 'TECH_ENERGY', label: 'CNTT & Dầu khí' },
  { id: 'CRYPTO', label: 'Crypto Top 20' },
  { id: 'US_STOCKS', label: 'Cổ phiếu Mỹ Top 20' },
]

const STRATEGY_PRESETS = [
  {
    id: 'chart',
    label: 'Bộ chỉ báo đang bật trên Chart',
    badge: 'Đang dùng',
    color: '#2962ff',
    indicators: [],
  },
  {
    id: 'sqz_st',
    label: 'Squeeze + SuperTrend',
    badge: 'Bùng nổ',
    color: '#f59e0b',
    indicators: ['SQUEEZE_MOMENTUM', 'SUPERTREND'],
  },
  {
    id: 'vix_wt',
    label: 'CM VixFix + WaveTrend',
    badge: 'Bắt đáy',
    color: '#10b981',
    indicators: ['WILLIAMS_VIX_FIX', 'WAVETREND'],
  },
  {
    id: 'ichi_adx',
    label: 'Mây Ichimoku + ADX/DI',
    badge: 'Xu hướng',
    color: '#a855f7',
    indicators: ['ICHIMOKU', 'ADX_DI'],
  },
  {
    id: 'srsi_cmf',
    label: 'StochRSI + CMF',
    badge: 'Dòng tiền',
    color: '#06b6d4',
    indicators: ['STOCH_RSI', 'CMF'],
  },
  {
    id: 'macd_adx_ww',
    label: 'MACD MTF + ADX + Weis Wave',
    badge: 'Chuẩn TV',
    color: '#3b82f6',
    indicators: ['CM_MACD_MTF', 'ADX_DI', 'WEIS_WAVE'],
  },
]

export default function ScreenerModal({
  isOpen,
  onClose,
  watchlistSymbols = [],
  activeChartIndicators = [],
  onSelectSymbol,
  onToggleWatchlist,
}) {
  const chartTradable = useMemo(() => {
    const out = []
    for (const item of activeChartIndicators || []) {
      const code = (typeof item === 'string' ? item : item?.name || '').toUpperCase()
      if (code && !NON_TRADABLE.has(code) && !out.includes(code)) out.push(code)
    }
    return out
  }, [activeChartIndicators])

  const wlSet = useMemo(
    () => new Set((watchlistSymbols || []).map((s) => String(s || '').toUpperCase())),
    [watchlistSymbols]
  )

  const [universe, setUniverse] = useState('VN_MARKET')
  const [presetId, setPresetId] = useState(chartTradable.length > 0 ? 'chart' : 'sqz_st')
  const [interval, setInterval] = useState('1D')
  const [minMatchPct, setMinMatchPct] = useState(60)
  const [minLiqBn, setMinLiqBn] = useState(15)
  const [qualityOnly, setQualityOnly] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [data, setData] = useState(null)

  if (!isOpen) return null

  const isGlobalUniverse = universe === 'CRYPTO' || universe === 'US_STOCKS'
  const activePreset = STRATEGY_PRESETS.find((p) => p.id === presetId) || STRATEGY_PRESETS[1]
  const resolvedIndicators =
    presetId === 'chart' && chartTradable.length > 0
      ? chartTradable
      : activePreset.indicators.length > 0
      ? activePreset.indicators
      : ['SQUEEZE_MOMENTUM', 'SUPERTREND']

  const handleScan = async (overridePresetId = null, overrideUniverse = null) => {
    const pid = overridePresetId || presetId
    const uni = overrideUniverse || universe
    const pObj = STRATEGY_PRESETS.find((p) => p.id === pid) || STRATEGY_PRESETS[1]
    const inds =
      pid === 'chart' && chartTradable.length > 0
        ? chartTradable
        : pObj.indicators.length > 0
        ? pObj.indicators
        : ['SQUEEZE_MOMENTUM', 'SUPERTREND']

    const isGlob = uni === 'CRYPTO' || uni === 'US_STOCKS'
    setLoading(true)
    setError(null)
    try {
      const res = await runSignalScreener({
        symbols: uni === 'WATCHLIST' ? watchlistSymbols : [],
        universe: uni,
        indicators: inds,
        interval,
        min_match_pct: Number(minMatchPct),
        min_liquidity_bn: isGlob ? 0 : Number(minLiqBn),
        min_price_vnd: isGlob || !qualityOnly ? 0 : 10000,
        min_avg_vol: isGlob || !qualityOnly ? 0 : 300000,
        quality_only: !isGlob && qualityOnly,
        include_backtest: true,
      })
      setData(res)
    } catch (err) {
      setError(err?.response?.data?.detail || err?.message || 'Lỗi khi quét tín hiệu.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="tv-modal-backdrop" onClick={onClose}>
      <div className="tv-modal-box tv-screener-modal" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="tv-modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Radar size={18} style={{ color: '#2962ff' }} />
            <span className="tv-modal-title">Bộ lọc Tín hiệu Thông minh (34 Chỉ báo + Backtest)</span>
          </div>
          <button type="button" className="tv-modal-close" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        {/* Filter Controls */}
        <div className="tv-scr-controls">
          {/* Universe Chips */}
          <div className="tv-scr-row">
            <span className="tv-scr-lbl">Nhóm mã:</span>
            <div className="tv-scr-chips">
              {UNIVERSES.map((u) => (
                <button
                  key={u.id}
                  type="button"
                  className={`tv-scr-chip ${universe === u.id ? 'active' : ''}`}
                  onClick={() => setUniverse(u.id)}
                >
                  {u.label}
                  {u.id === 'WATCHLIST' && ` (${watchlistSymbols.length})`}
                </button>
              ))}
            </div>
          </div>

          {/* Strategy Preset Chips */}
          <div className="tv-scr-row">
            <span className="tv-scr-lbl">Bộ chỉ báo:</span>
            <div className="tv-scr-chips">
              {STRATEGY_PRESETS.map((p) => {
                const disabled = p.id === 'chart' && chartTradable.length === 0
                return (
                  <button
                    key={p.id}
                    type="button"
                    disabled={disabled}
                    className={`tv-scr-preset ${presetId === p.id ? 'active' : ''}`}
                    style={presetId === p.id ? { borderColor: p.color, backgroundColor: `${p.color}22`, color: '#f0f3fa' } : undefined}
                    onClick={() => setPresetId(p.id)}
                    title={
                      p.id === 'chart'
                        ? chartTradable.length > 0
                          ? `Dùng ${chartTradable.join(', ')}`
                          : 'Chưa có chỉ báo tín hiệu nào trên biểu đồ'
                        : p.indicators.join(' + ')
                    }
                  >
                    <Sparkles size={11} style={{ color: p.color }} />
                    <span>{p.label}</span>
                    <span className="tv-scr-badge">{p.badge}</span>
                  </button>
                )
              })}
            </div>
          </div>

          {/* Parameters & Run */}
          <div className="tv-scr-actions-bar">
            <div className="tv-scr-mini-params">
              <label>
                Khung:
                <select value={interval} onChange={(e) => setInterval(e.target.value)}>
                  <option value="1D">1D (Ngày)</option>
                  <option value="1W">1W (Tuần)</option>
                  <option value="4h">4h</option>
                  <option value="1h">1h</option>
                </select>
              </label>
              <label>
                Khớp tối thiểu:
                <select value={minMatchPct} onChange={(e) => setMinMatchPct(Number(e.target.value))}>
                  <option value={100}>100% (Tuyệt đối)</option>
                  <option value={80}>≥ 80% (Rất chặt)</option>
                  <option value={60}>≥ 60% (Cân bằng)</option>
                  <option value={50}>≥ 50% (Rộng)</option>
                </select>
              </label>
              {!isGlobalUniverse && (
                <>
                  <label>
                    Thanh khoản TB20:
                    <select value={minLiqBn} onChange={(e) => setMinLiqBn(Number(e.target.value))}>
                      <option value={5}>≥ 5 tỷ/phiên</option>
                      <option value={15}>≥ 15 tỷ/phiên (Chuẩn)</option>
                      <option value={30}>≥ 30 tỷ/phiên (Lớn)</option>
                      <option value={50}>≥ 50 tỷ/phiên (Trụ)</option>
                      <option value={0}>Không giới hạn</option>
                    </select>
                  </label>
                  <label
                    className="tv-scr-quality-toggle"
                    title="Tự động loại bỏ cổ phiếu penny dưới 10.000đ, mã thanh khoản yếu < 300k CP/phiên hoặc giao dịch gián đoạn"
                  >
                    <input
                      type="checkbox"
                      checked={qualityOnly}
                      onChange={(e) => setQualityOnly(e.target.checked)}
                    />
                    <ShieldCheck size={12} color="#089981" />
                    <span>Loại mã rác (Giá ≥10k · KL ổn định)</span>
                  </label>
                </>
              )}
              <span className="tv-scr-active-inds">
                <Filter size={11} /> {resolvedIndicators.join(' + ')}
              </span>
            </div>

            <button
              type="button"
              className="tv-bt-run-btn"
              disabled={loading}
              onClick={() => handleScan()}
            >
              <Play size={13} />
              <span>{loading ? 'Đang quét dữ liệu live...' : 'Quét ngay'}</span>
            </button>
          </div>
        </div>

        {/* Results Table */}
        <div className="tv-scr-body">
          {error && <div className="tv-bt-error-banner">{error}</div>}

          {!data && !loading && (
            <div className="tv-scr-empty">
              <Radar size={36} style={{ opacity: 0.35, marginBottom: 8 }} />
              <div style={{ fontSize: 13, fontWeight: 600, color: '#d1d4dc' }}>
                Chọn nhóm mã & bộ chỉ báo phía trên rồi bấm <strong>Quét ngay</strong>
              </div>
              <div style={{ fontSize: 11.5, color: '#787b86', marginTop: 4 }}>
                Hệ thống sẽ tải dữ liệu live (VNDIRECT / Binance / Yahoo), lọc tín hiệu thực và chạy Backtest 16 tháng kiểm chứng tự động.
              </div>
            </div>
          )}

          {loading && (
            <div className="tv-scr-empty">
              <div className="tv-scr-spinner" />
              <div style={{ fontSize: 13, color: '#d1d4dc', marginTop: 10 }}>
                Đang quét song song dữ liệu live & kiểm chứng Backtest...
              </div>
            </div>
          )}

          {data && !loading && (
            <>
              <div className="tv-scr-summary">
                <span>
                  Đã quét <strong>{data.scanned_count}</strong> mã · Đạt chuẩn thanh khoản:{' '}
                  <strong>{data.qualified_count ?? data.scanned_count}</strong> · Khớp tín hiệu:{' '}
                  <strong style={{ color: '#089981' }}>{data.matched_count}</strong> ({data.interval})
                </span>
                <span style={{ color: '#787b86', fontSize: 11 }}>
                  Dấu <strong style={{ color: '#f59e0b' }}>*</strong> = tín hiệu vừa mới kích hoạt trong 1–2 phiên gần nhất
                </span>
              </div>

              {data.results.length === 0 ? (
                <div className="tv-scr-empty">
                  Không có mã nào đạt mức khớp ≥ {minMatchPct}%. Hãy thử hạ mức khớp hoặc đổi bộ chỉ báo.
                </div>
              ) : (
                <div className="tv-scr-table-wrap">
                  <table className="tv-trades-table tv-scr-table">
                    <thead>
                      <tr>
                        <th>Mã</th>
                        <th>Giá</th>
                        <th>% 1D</th>
                        <th>% 5D</th>
                        <th>Khớp tín hiệu</th>
                        <th>Vol / TB20</th>
                        <th>ADX</th>
                        <th>Backtest (Lợi nhuận / Win)</th>
                        <th></th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.results.map((r) => (
                        <tr
                          key={r.symbol}
                          className="tv-scr-tr"
                          onClick={() => {
                            onSelectSymbol?.(r.symbol)
                            onClose?.()
                          }}
                        >
                          <td>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                              <strong style={{ color: '#f0f3fa' }}>{r.symbol}</strong>
                              <span className={`tv-wl-origin-badge origin-${r.route === 'crypto' ? 'coin' : r.route === 'vn' ? 'vn' : 'us'}`}>
                                {r.route === 'crypto' ? 'COIN' : r.route === 'vn' ? 'VN' : 'US'}
                              </span>
                            </div>
                          </td>
                          <td>{formatMarketPrice(r.close, r.symbol)}</td>
                          <td className={r.pct_1d >= 0 ? 'up' : 'down'}>
                            {r.pct_1d >= 0 ? '+' : ''}
                            {r.pct_1d}%
                          </td>
                          <td className={r.pct_5d >= 0 ? 'up' : 'down'}>
                            {r.pct_5d >= 0 ? '+' : ''}
                            {r.pct_5d}%
                          </td>
                          <td>
                            <div className="tv-scr-match-cell">
                              <span className={`tv-scr-score ${r.matched_count === r.total_indicators ? 'perfect' : ''}`}>
                                {r.matched_count}/{r.total_indicators}
                              </span>
                              <span className="tv-scr-inds-list">
                                {r.matched_indicators.map((ind) => (
                                  <span
                                    key={ind}
                                    className={`tv-scr-ind-tag ${r.fresh_indicators.includes(ind) ? 'fresh' : ''}`}
                                  >
                                    {ind}
                                    {r.fresh_indicators.includes(ind) ? '*' : ''}
                                  </span>
                                ))}
                              </span>
                            </div>
                          </td>
                          <td style={{ color: r.vol_ratio >= 1.2 ? '#f59e0b' : undefined, fontWeight: r.vol_ratio >= 1.2 ? 700 : 500 }}>
                            {r.vol_ratio}x
                            {r.avg_val_bn != null && (
                              <span style={{ color: '#787b86', fontSize: 10, marginLeft: 4 }}>
                                ({r.avg_val_bn}B)
                              </span>
                            )}
                          </td>
                          <td>{r.adx}</td>
                          <td>
                            {r.bt_return_pct != null ? (
                              <span className={r.bt_return_pct >= 0 ? 'up' : 'down'}>
                                {r.bt_return_pct >= 0 ? '+' : ''}
                                {r.bt_return_pct}% · Win {r.bt_win_rate_pct}%
                              </span>
                            ) : (
                              <span style={{ color: '#787b86' }}>—</span>
                            )}
                          </td>
                          <td>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 5 }}>
                              {onToggleWatchlist && (
                                <button
                                  type="button"
                                  className={`tv-scr-wl-btn ${wlSet.has(r.symbol.toUpperCase()) ? 'in-wl' : ''}`}
                                  onClick={(e) => {
                                    e.stopPropagation()
                                    onToggleWatchlist(r.symbol, 'toggle')
                                  }}
                                  title={wlSet.has(r.symbol.toUpperCase()) ? 'Đã có trong Watchlist (Bấm để bỏ)' : 'Thêm vào Watchlist theo dõi'}
                                >
                                  {wlSet.has(r.symbol.toUpperCase()) ? <Check size={11} /> : <Plus size={11} />}
                                </button>
                              )}
                              <button
                                type="button"
                                className="tv-scr-open-btn"
                                onClick={(e) => {
                                  e.stopPropagation()
                                  onSelectSymbol?.(r.symbol)
                                  onClose?.()
                                }}
                              >
                                <ExternalLink size={12} /> Mở
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
