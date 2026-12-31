import React, { useState, useEffect, useRef, useCallback } from 'react'
import { Search, X, Plus, Check, Globe, Sparkles } from 'lucide-react'
import { searchSymbols } from '../api/stockApi'
import { StockLogo } from './TradingViewWatchlist'
import { formatDisplaySymbol } from '../utils/marketMeta'
import { makeBackdropCloseProps } from '../utils/modalBackdrop'

const PRIMARY_TABS = [
  { id: 'all', label: 'Tất cả' },
  { id: 'stocks', label: 'Cổ phiếu' },
  { id: 'etf', label: 'Quỹ' },
  { id: 'futures', label: 'Hợp đồng Tương lai' },
  { id: 'forex', label: 'Ngoại hối' },
  { id: 'crypto', label: 'Tiền điện tử' },
  { id: 'index', label: 'Các chỉ số' },
]

const STOCK_SUB_TABS = [
  { id: 'stocks', label: 'Tất cả cổ phiếu' },
  { id: 'vn_stocks', label: 'Việt Nam (HOSE/HNX/UPCOM)' },
  { id: 'global_stocks', label: 'Quốc tế (Mỹ, Nhật, Hàn, HK, EU)' },
]

const EXCHANGE_BADGE_COLORS = {
  HOSE: { bg: '#1e3a8a', text: '#ffffff', short: 'VN' },
  HNX: { bg: '#b91c1c', text: '#ffffff', short: 'HN' },
  UPCOM: { bg: '#047857', text: '#ffffff', short: 'UP' },
  NASDAQ: { bg: '#0284c7', text: '#ffffff', short: 'NQ' },
  NYSE: { bg: '#1d4ed8', text: '#ffffff', short: 'NY' },
  'NYSE ARCA': { bg: '#0f766e', text: '#ffffff', short: 'AR' },
  BINANCE: { bg: '#f3ba2f', text: '#111827', short: 'BN' },
  BINANCEF: { bg: '#eab308', text: '#111827', short: 'BF' },
  COINBASE: { bg: '#0052ff', text: '#ffffff', short: 'CB' },
  BYBIT: { bg: '#18181b', text: '#facc15', short: 'BB' },
  OKX: { bg: '#111827', text: '#ffffff', short: 'OK' },
  EXNESS: { bg: '#facc15', text: '#111827', short: 'EX' },
  FX: { bg: '#2563eb', text: '#ffffff', short: 'FX' },
  COMEX: { bg: '#d97706', text: '#ffffff', short: 'CM' },
  NYMEX: { bg: '#334155', text: '#ffffff', short: 'NM' },
  CME: { bg: '#1e40af', text: '#ffffff', short: 'CM' },
  CBOE: { bg: '#0369a1', text: '#ffffff', short: 'CB' },
  HKEX: { bg: '#dc2626', text: '#ffffff', short: 'HK' },
  TSE: { bg: '#b91c1c', text: '#ffffff', short: 'JP' },
  KRX: { bg: '#1d4ed8', text: '#ffffff', short: 'KR' },
  XETRA: { bg: '#ca8a04', text: '#ffffff', short: 'DE' },
  EURONEXT: { bg: '#1e3a8a', text: '#ffffff', short: 'EU' },
  ICE: { bg: '#0f766e', text: '#ffffff', short: 'IC' },
  LSE: { bg: '#1e3a8a', text: '#ffffff', short: 'UK' },
}

function ExchangeMiniBadge({ exchange = 'HOSE' }) {
  const key = String(exchange || 'HOSE').toUpperCase()
  const cfg = EXCHANGE_BADGE_COLORS[key] || { bg: '#374151', text: '#e5e7eb', short: key.slice(0, 2) }
  return (
    <span
      className="tv-exch-mini-badge"
      style={{ backgroundColor: cfg.bg, color: cfg.text }}
      title={key}
    >
      {cfg.short}
    </span>
  )
}

export default function SymbolSearchModal({
  isOpen,
  onClose,
  onSelect,
  currentSymbol,
  mode = 'chart', // 'chart' | 'watchlist'
  initialQuery = '',
  watchlistSymbols = [],
  onToggleWatchlist,
}) {
  const [query, setQuery] = useState('')
  const [primaryTab, setPrimaryTab] = useState('all')
  const [stockSubTab, setStockSubTab] = useState('stocks')
  const [symbols, setSymbols] = useState([])
  const [loading, setLoading] = useState(false)
  const [highlightIdx, setHighlightIdx] = useState(0)
  const inputRef = useRef(null)
  const debounceRef = useRef(null)
  const requestSeqRef = useRef(0)

  const effectiveCategory = primaryTab === 'stocks' ? stockSubTab : primaryTab
  const watchlistSet = new Set((watchlistSymbols || []).map((s) => String(s || '').toUpperCase()))

  const loadSymbols = useCallback(async (q, category) => {
    const seq = ++requestSeqRef.current
    setLoading(true)
    try {
      const list = await searchSymbols(q, category)
      if (seq === requestSeqRef.current) {
        setSymbols(Array.isArray(list) ? list : [])
        setHighlightIdx(0)
      }
    } catch {
      if (seq === requestSeqRef.current) {
        setSymbols([])
      }
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    if (isOpen) {
      setQuery(initialQuery || '')
      setPrimaryTab('all')
      setStockSubTab('stocks')
      setHighlightIdx(0)
      setTimeout(() => {
        const el = inputRef.current
        if (el) {
          el.focus()
          const len = (initialQuery || '').length
          el.setSelectionRange?.(len, len)
        }
      }, 40)
    }
  }, [isOpen, initialQuery])

  useEffect(() => {
    if (!isOpen) return
    if (debounceRef.current) clearTimeout(debounceRef.current)
    debounceRef.current = setTimeout(() => {
      loadSymbols(query.trim(), effectiveCategory)
    }, query.trim() ? 180 : 0)
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current)
    }
  }, [query, effectiveCategory, isOpen, loadSymbols])

  useEffect(() => {
    if (!isOpen) return
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const handleRowPrimaryAction = (ticker) => {
    const clean = String(ticker || '').trim().toUpperCase()
    if (!clean) return
    if (mode === 'watchlist' && onToggleWatchlist) {
      if (!watchlistSet.has(clean)) {
        onToggleWatchlist(clean, 'add')
      }
      onSelect(clean)
      onClose()
      return
    }
    onSelect(clean)
    onClose()
  }

  const handleKeyDown = (e) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setHighlightIdx((prev) => Math.min(prev + 1, Math.max(0, symbols.length - 1)))
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setHighlightIdx((prev) => Math.max(prev - 1, 0))
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (symbols[highlightIdx]) {
        handleRowPrimaryAction(symbols[highlightIdx].ticker)
      } else if (query.trim()) {
        handleRowPrimaryAction(query.trim().toUpperCase())
      }
    }
  }

  return (
    <div className="tv-modal-backdrop" {...makeBackdropCloseProps(onClose)}>
      <div
        className="tv-modal-box tv-symbol-search-modal tv-global-search-modal"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Top Title + Close (TradingView Style) */}
        <div className="tv-gs-top-bar">
          <div className="tv-gs-title">
            <Globe size={15} className="tv-gs-title-icon" />
            <span>
              {mode === 'watchlist'
                ? 'Thêm mã vào danh sách theo dõi'
                : 'Tìm kiếm mã giao dịch (VN, Quốc tế, Forex, Crypto, Chỉ số)'}
            </span>
          </div>
          <button type="button" className="tv-modal-close-btn" onClick={onClose} title="Đóng (Esc)">
            <X size={18} />
          </button>
        </div>

        {/* Search Input */}
        <div className="tv-gs-search-wrap">
          <Search size={17} className="tv-search-icon" />
          <input
            ref={inputRef}
            type="text"
            placeholder="Tìm mã hoặc chọn sàn: FPT, AAPL, BTC, COINBASE:BTCUSD, BINANCEF:SOLUSDT, BYBIT:ETHUSDT, OKX:BTCUSDT, EXNESS:XAUUSD..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            className="tv-symbol-input"
          />
          {query && (
            <button
              type="button"
              className="tv-icon-btn"
              onClick={() => {
                setQuery('')
                inputRef.current?.focus()
              }}
              title="Xóa từ khóa"
            >
              <X size={15} />
            </button>
          )}
        </div>

        {/* TradingView Pill Category Filter Bar */}
        <div className="tv-gs-pills-row">
          {PRIMARY_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={`tv-gs-pill ${primaryTab === tab.id ? 'active' : ''}`}
              onClick={() => setPrimaryTab(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Sub-filter when "Cổ phiếu" tab is active */}
        {primaryTab === 'stocks' && (
          <div className="tv-gs-subpills-row">
            {STOCK_SUB_TABS.map((sub) => (
              <button
                key={sub.id}
                type="button"
                className={`tv-gs-subpill ${stockSubTab === sub.id ? 'active' : ''}`}
                onClick={() => setStockSubTab(sub.id)}
              >
                {sub.label}
              </button>
            ))}
          </div>
        )}

        {/* Results List */}
        <div className="tv-symbol-list tv-gs-list">
          {loading && (
            <div className="tv-list-empty">
              <Sparkles size={14} style={{ marginRight: 6, verticalAlign: 'middle' }} />
              Đang tìm kiếm trên thị trường toàn cầu...
            </div>
          )}

          {!loading && symbols.length === 0 && query.trim() && (
            <div
              className="tv-gs-row highlighted"
              onClick={() => handleRowPrimaryAction(query.trim().toUpperCase())}
            >
              <div className="tv-gs-row-left">
                <StockLogo symbol={query.trim().toUpperCase()} size="modal" />
                <div className="tv-gs-info">
                  <div className="tv-gs-ticker">{query.trim().toUpperCase()}</div>
                  <div className="tv-gs-desc">
                    <span>Mở trực tiếp mã này (Hỗ trợ VN, US, Crypto *USDT, Forex, Futures)</span>
                    <span className="tv-gs-type-tag">CUSTOM</span>
                  </div>
                </div>
              </div>
              <div className="tv-gs-row-right">
                {onToggleWatchlist && (
                  <button
                    type="button"
                    className={`tv-gs-add-btn ${watchlistSet.has(query.trim().toUpperCase()) ? 'added' : ''}`}
                    onClick={(e) => {
                      e.stopPropagation()
                      onToggleWatchlist(query.trim().toUpperCase())
                    }}
                    title="Thêm vào Danh sách theo dõi"
                  >
                    {watchlistSet.has(query.trim().toUpperCase()) ? <Check size={15} /> : <Plus size={16} />}
                  </button>
                )}
              </div>
            </div>
          )}

          {!loading && symbols.length === 0 && !query.trim() && (
            <div className="tv-list-empty">Không có mã giao dịch nào trong mục này</div>
          )}

          {!loading &&
            symbols.map((item, idx) => {
              const ticker = item.ticker
              const isSelected = ticker === currentSymbol
              const inWatchlist = watchlistSet.has(ticker.toUpperCase())
              const isHighlighted = idx === highlightIdx
              const displayCode =
                item.shortName && item.category === 'forex'
                  ? item.shortName
                  : formatDisplaySymbol(ticker)

              return (
                <div
                  key={`${ticker}_${item.exchange || ''}`}
                  className={`tv-gs-row ${isSelected ? 'selected' : ''} ${isHighlighted ? 'highlighted' : ''}`}
                  onMouseEnter={() => setHighlightIdx(idx)}
                  onClick={() => handleRowPrimaryAction(ticker)}
                >
                  <div className="tv-gs-row-left">
                    <StockLogo symbol={ticker} size="modal" />
                    <div className="tv-gs-info">
                      <div className="tv-gs-ticker-line">
                        <span className="tv-gs-ticker" title={ticker}>
                          {displayCode}
                        </span>
                        {isSelected && <span className="tv-gs-active-dot" title="Đang xem" />}
                      </div>
                      <div className="tv-gs-desc">
                        <span className="tv-gs-name">{item.name}</span>
                        <span className="tv-gs-type-tag">{item.type || 'STOCK'}</span>
                      </div>
                    </div>
                  </div>

                  <div className="tv-gs-row-right">
                    <span className="tv-gs-exchange-label">{item.exchange || 'HOSE'}</span>
                    <ExchangeMiniBadge exchange={item.exchange || 'HOSE'} />
                    {onToggleWatchlist && (
                      <button
                        type="button"
                        className={`tv-gs-add-btn ${inWatchlist ? 'added' : ''}`}
                        onClick={(e) => {
                          e.stopPropagation()
                          onToggleWatchlist(ticker)
                        }}
                        title={
                          inWatchlist
                            ? `Đã có trong danh sách theo dõi (Bấm để gỡ ${ticker})`
                            : `Thêm ${ticker} vào danh sách theo dõi`
                        }
                      >
                        {inWatchlist ? <Check size={15} /> : <Plus size={16} />}
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
        </div>

        {/* Footer hint */}
        <div className="tv-gs-footer">
          <span>Bấm vào mã để mở biểu đồ ngay · Bấm dấu <strong>+</strong> để thêm nhanh nhiều mã vào Danh sách theo dõi</span>
          <span>ESC để đóng</span>
        </div>
      </div>
    </div>
  )
}
