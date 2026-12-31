import React, { useState, useEffect, useRef } from 'react'
import { X, Bell, Plus, Trash2, Volume2, CheckCircle2, RotateCcw } from 'lucide-react'
import { formatMarketPrice } from '../utils/marketMeta'
import { playAlertChime } from '../utils/alertsEngine'
import { makeBackdropCloseProps } from '../utils/modalBackdrop'

const CONDITIONS = [
  { id: 'price_above', label: 'Giá cắt lên / ≥ mốc' },
  { id: 'price_below', label: 'Giá xuyên xuống / ≤ mốc' },
  { id: 'pct_above', label: '% trong phiên ≥ (+%)' },
  { id: 'pct_below', label: '% trong phiên ≤ (-%)' },
]

export default function AlertsModal({
  isOpen,
  onClose,
  activeSymbol,
  currentPrice,
  alerts = [],
  onAddAlert,
  onDeleteAlert,
  onResetAlert,
}) {
  const [symbol, setSymbol] = useState(activeSymbol || 'VNINDEX')
  const [condition, setCondition] = useState('price_above')
  const [value, setValue] = useState('')
  const [note, setNote] = useState('')
  const prevOpenRef = useRef(false)
  const latestPriceRef = useRef(currentPrice)
  latestPriceRef.current = currentPrice

  useEffect(() => {
    const justOpened = Boolean(isOpen) && !prevOpenRef.current
    prevOpenRef.current = Boolean(isOpen)
    if (justOpened) {
      setSymbol(activeSymbol || 'VNINDEX')
      const p = latestPriceRef.current
      if (!condition.startsWith('pct') && p != null && Number.isFinite(Number(p))) {
        setValue(String(p))
      } else {
        setValue('')
      }
      if (typeof Notification !== 'undefined' && Notification.permission === 'default') {
        Notification.requestPermission().catch(() => {})
      }
    }
  }, [isOpen, activeSymbol, condition])

  useEffect(() => {
    if (!isOpen) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const handleConditionChange = (nextCond) => {
    const wasPct = condition.startsWith('pct')
    const isNextPct = nextCond.startsWith('pct')
    setCondition(nextCond)
    if (wasPct !== isNextPct) {
      if (isNextPct) {
        setValue('')
      } else {
        const p = latestPriceRef.current
        setValue(p != null && Number.isFinite(Number(p)) ? String(p) : '')
      }
    }
  }

  const handleSubmit = (e) => {
    e.preventDefault()
    let numVal = Number(String(value).replace(/,/g, ''))
    const cleanSym = String(symbol || '').trim().toUpperCase()
    if (!cleanSym || !Number.isFinite(numVal)) return
    if ((condition === 'price_above' || condition === 'price_below') && numVal <= 0) return
    if (condition === 'pct_below' && numVal > 0) {
      numVal = -numVal
    }
    onAddAlert?.({
      id: `al_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      symbol: cleanSym,
      condition,
      value: numVal,
      note: note.trim(),
      active: true,
      createdAt: new Date().toISOString(),
      triggeredAt: null,
    })
    setNote('')
  }

  const activeList = alerts.filter((a) => a.active && !a.triggeredAt)
  const triggeredList = alerts.filter((a) => a.triggeredAt)

  const formatCond = (a) => {
    if (a.condition === 'price_above') return `Giá ≥ ${formatMarketPrice(a.value, a.symbol)}`
    if (a.condition === 'price_below') return `Giá ≤ ${formatMarketPrice(a.value, a.symbol)}`
    const sign = Number(a.value) > 0 ? '+' : ''
    if (a.condition === 'pct_above') return `% Phiên ≥ ${sign}${a.value}%`
    return `% Phiên ≤ ${sign}${a.value}%`
  }

  return (
    <div className="tv-modal-backdrop" {...makeBackdropCloseProps(onClose)}>
      <div className="tv-modal-box tv-alerts-modal" onClick={(e) => e.stopPropagation()}>
        <div className="tv-modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Bell size={17} style={{ color: '#f59e0b' }} />
            <span className="tv-modal-title">Cảnh báo Giá & Biến động ({activeList.length} đang chạy)</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
            <button
              type="button"
              className="tv-bt-link-btn"
              onClick={playAlertChime}
              title="Nghe thử âm thanh cảnh báo"
            >
              <Volume2 size={12} /> Thử âm
            </button>
            <button type="button" className="tv-modal-close-btn" onClick={onClose}>
              <X size={18} />
            </button>
          </div>
        </div>

        <form className="tv-alert-form" onSubmit={handleSubmit}>
          <div className="tv-alert-form-grid">
            <label>
              <span>Mã giao dịch</span>
              <input
                type="text"
                value={symbol}
                onChange={(e) => setSymbol(e.target.value.toUpperCase())}
                placeholder="VD: SSI, BTCUSDT"
                required
              />
            </label>
            <label>
              <span>Điều kiện</span>
              <select value={condition} onChange={(e) => handleConditionChange(e.target.value)}>
                {CONDITIONS.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Mốc kích hoạt</span>
              <input
                type="number"
                step="any"
                min={condition.startsWith('price') ? '0.00000001' : undefined}
                value={value}
                onChange={(e) => setValue(e.target.value)}
                placeholder={
                  condition === 'pct_below'
                    ? 'VD: -3.5'
                    : condition === 'pct_above'
                    ? 'VD: 3.5'
                    : 'VD: 25000'
                }
                required
              />
            </label>
          </div>
          <div className="tv-alert-form-bottom">
            <input
              type="text"
              className="tv-alert-note-input"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Ghi chú tùy chọn (VD: Chạm kháng cự chốt lời 50%...)"
            />
            <button type="submit" className="tv-bt-run-btn">
              <Plus size={13} /> Tạo cảnh báo
            </button>
          </div>
        </form>

        <div className="tv-alert-list-wrap">
          <div className="tv-alert-sec-title">Đang theo dõi ({activeList.length})</div>
          {activeList.length === 0 ? (
            <div className="tv-alert-empty">Chưa có cảnh báo nào đang chạy. Tạo cảnh báo ở trên (hỗ trợ cả Cổ phiếu VN, Mỹ, Forex, Crypto).</div>
          ) : (
            activeList.map((a) => (
              <div key={a.id} className="tv-alert-item">
                <div className="tv-alert-item-main">
                  <strong className="tv-alert-sym">{a.symbol}</strong>
                  <span className="tv-alert-cond">{formatCond(a)}</span>
                  {a.note && <span className="tv-alert-note">{a.note}</span>}
                </div>
                <button
                  type="button"
                  className="tv-alert-del"
                  onClick={() => onDeleteAlert?.(a.id)}
                  title="Xóa cảnh báo"
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))
          )}

          {triggeredList.length > 0 && (
            <>
              <div className="tv-alert-sec-title" style={{ marginTop: 14 }}>
                Đã kích hoạt ({triggeredList.length})
              </div>
              {triggeredList.map((a) => (
                <div key={a.id} className="tv-alert-item triggered">
                  <div className="tv-alert-item-main">
                    <CheckCircle2 size={13} style={{ color: '#089981', flexShrink: 0 }} />
                    <strong className="tv-alert-sym">{a.symbol}</strong>
                    <span className="tv-alert-cond">{formatCond(a)}</span>
                    <span className="tv-alert-time">
                      Khớp tại {formatMarketPrice(a.triggeredPrice, a.symbol)}
                    </span>
                  </div>
                  <div style={{ display: 'flex', gap: 4 }}>
                    <button
                      type="button"
                      className="tv-alert-del"
                      onClick={() => onResetAlert?.(a.id)}
                      title="Kích hoạt lại cảnh báo"
                    >
                      <RotateCcw size={13} />
                    </button>
                    <button
                      type="button"
                      className="tv-alert-del"
                      onClick={() => onDeleteAlert?.(a.id)}
                      title="Xóa"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
      </div>
    </div>
  )
}
