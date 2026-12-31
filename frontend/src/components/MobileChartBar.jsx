import React, { useState } from 'react'
import {
  Search,
  ChevronDown,
  Sparkles,
  PenTool,
  Magnet,
  MoreHorizontal,
  Bell,
  Rewind,
  Camera,
  Sun,
  Moon,
  Trash2,
  Cloud,
  CandlestickChart,
  Maximize2,
  Minimize2,
  RotateCw,
  Eye,
  EyeOff,
  SlidersHorizontal,
} from 'lucide-react'
import { ALL_TIMEFRAME_GROUPS } from './TradingViewHeader'
import { StockLogo } from './TradingViewWatchlist'
import { formatDisplaySymbol, formatMarketPrice, getSymbolMeta } from '../utils/marketMeta'
import MobileBottomSheet from './MobileBottomSheet'

const CHART_TYPES = [
  { id: 'candle_solid', label: 'Nến Nhật đặc' },
  { id: 'candle_stroke', label: 'Nến rỗng' },
  { id: 'ohlc', label: 'Thanh OHLC' },
  { id: 'area', label: 'Biểu đồ vùng' },
]

export function MobileChartTopBar({
  activeSymbol,
  latestBar,
  onOpenSymbolSearch,
  onOpenAlerts,
  activeAlertsCount = 0,
  isLandscapePhone = false,
  isRotatedLandscape = false,
  onToggleLandscape,
  isFocusMode = false,
  onToggleFocusMode,
  onBackToTabs,
}) {
  const meta = getSymbolMeta(activeSymbol)
  const closePx = latestBar?.close
  const refPx = latestBar?.ref_price ?? latestBar?.open
  const pct =
    latestBar?.pct_change != null
      ? Number(latestBar.pct_change)
      : refPx && closePx
      ? ((closePx - refPx) / refPx) * 100
      : null
  const isUp = (pct ?? 0) >= 0

  return (
    <header className={`tv-mob-top-bar ${isLandscapePhone || isRotatedLandscape ? 'landscape' : ''}`}>
      <button
        type="button"
        className="tv-mob-sym-btn"
        onClick={onOpenSymbolSearch}
        title="Đổi mã chứng khoán / Crypto / Forex"
      >
        <StockLogo symbol={activeSymbol} size={22} />
        <div className="tv-mob-sym-meta">
          <span className="tv-mob-sym-code" title={activeSymbol}>
            {formatDisplaySymbol(activeSymbol)}
          </span>
          <span className="tv-mob-sym-ex">{meta?.exchange || 'HOSE'}</span>
        </div>
        <ChevronDown size={14} className="tv-mob-sym-chev" />
      </button>

      <div className="tv-mob-price-cluster">
        {closePx != null && (
          <span className={`tv-mob-price-val ${isUp ? 'up' : 'down'}`}>
            {formatMarketPrice(closePx, activeSymbol)}
          </span>
        )}
        {pct != null && Number.isFinite(pct) && (
          <span className={`tv-mob-price-pct ${isUp ? 'up' : 'down'}`}>
            {pct >= 0 ? '+' : ''}
            {pct.toFixed(2)}%
          </span>
        )}
      </div>

      <div className="tv-mob-top-actions">
        {onToggleLandscape && (
          <button
            type="button"
            className={`tv-mob-icon-btn ${isRotatedLandscape ? 'active' : ''}`}
            onClick={onToggleLandscape}
            aria-label={isRotatedLandscape ? 'Xoay dọc màn hình' : 'Xoay ngang màn hình'}
            title={isRotatedLandscape ? 'Xoay về màn hình dọc' : 'Xoay ngang toàn màn hình'}
          >
            <RotateCw size={16} />
          </button>
        )}

        {onToggleFocusMode && (
          <button
            type="button"
            className={`tv-mob-icon-btn ${isFocusMode ? 'active' : ''}`}
            onClick={onToggleFocusMode}
            aria-label={isFocusMode ? 'Hiện thanh công cụ' : 'Ẩn thanh công cụ (Toàn màn hình)'}
            title={isFocusMode ? 'Hiện thanh công cụ' : 'Ẩn thanh công cụ để xem biểu đồ rộng'}
          >
            {isFocusMode ? <Minimize2 size={16} /> : <Maximize2 size={16} />}
          </button>
        )}

        <button
          type="button"
          className="tv-mob-icon-btn"
          onClick={onOpenAlerts}
          aria-label="Cảnh báo giá"
          title="Cảnh báo giá"
        >
          <Bell size={16} />
          {activeAlertsCount > 0 && <span className="tv-mob-dot-badge">{activeAlertsCount}</span>}
        </button>

        {(isLandscapePhone || isRotatedLandscape) && onBackToTabs && (
          <button
            type="button"
            className="tv-mob-icon-btn"
            onClick={onBackToTabs}
            aria-label="Mở danh sách"
            title="Thoát ngang & mở Watchlist"
          >
            <SlidersHorizontal size={16} />
          </button>
        )}
      </div>
    </header>
  )
}

export function MobileChartActionStrip({
  activePeriod,
  onPeriodChange,
  activeIndicatorsCount = 0,
  onOpenIndicators,
  onOpenDrawingSheet,
  activeDrawingTool,
  magnetMode,
  onToggleMagnetMode,
  chartType,
  onChartTypeChange,
  theme,
  onToggleTheme,
  isReplayActive,
  onToggleReplay,
  onScreenshot,
  onClearOverlays,
  onOpenCloudSync,
  onAutoScale,
  drawingsCount = 0,
  isRotatedLandscape = false,
  onToggleLandscape,
  isFocusMode = false,
  onToggleFocusMode,
  allIndicatorsHidden = false,
  onToggleAllIndicators,
  isDrawingsHidden = false,
  onToggleHideDrawings,
}) {
  const [showTfSheet, setShowTfSheet] = useState(false)
  const [showToolsSheet, setShowToolsSheet] = useState(false)

  const isDrawingActive =
    activeDrawingTool && !['crosshair', 'dot', 'arrowCursor'].includes(activeDrawingTool)

  return (
    <>
      <div className="tv-mob-chart-strip">
        <button
          type="button"
          className="tv-mob-strip-btn tf"
          onClick={() => setShowTfSheet(true)}
        >
          <span>{activePeriod?.text || '1D'}</span>
          <ChevronDown size={13} />
        </button>

        <button
          type="button"
          className="tv-mob-strip-btn"
          onClick={onOpenIndicators}
        >
          <Sparkles size={15} />
          <span>Chỉ báo</span>
          {activeIndicatorsCount > 0 && (
            <span className="tv-mob-strip-count">{activeIndicatorsCount}</span>
          )}
        </button>

        <button
          type="button"
          className={`tv-mob-strip-btn ${isDrawingActive ? 'active' : ''}`}
          onClick={onOpenDrawingSheet}
        >
          <PenTool size={15} />
          <span>Vẽ</span>
        </button>

        <button
          type="button"
          className={`tv-mob-strip-btn icon-only ${magnetMode !== 'off' ? 'active' : ''}`}
          onClick={onToggleMagnetMode}
          title={magnetMode === 'off' ? 'Bật nam châm dính nến' : `Nam châm: ${magnetMode}`}
          aria-label="Nam châm dính nến"
        >
          <Magnet size={16} />
        </button>

        <button
          type="button"
          className="tv-mob-strip-btn icon-only"
          onClick={() => setShowToolsSheet(true)}
          aria-label="Tiện ích biểu đồ"
        >
          <MoreHorizontal size={18} />
        </button>
      </div>

      {/* Timeframe Grid Bottom Sheet */}
      <MobileBottomSheet
        isOpen={showTfSheet}
        onClose={() => setShowTfSheet(false)}
        title="Chọn khung thời gian"
        subtitle={`Đang xem: ${activePeriod?.text || '1D'}`}
      >
        <div className="tv-mob-tf-groups">
          {ALL_TIMEFRAME_GROUPS.map((grp) => (
            <div key={grp.group} className="tv-mob-tf-group">
              <div className="tv-mob-tf-group-title">{grp.group}</div>
              <div className="tv-mob-tf-grid">
                {grp.periods.map((p) => {
                  const active = activePeriod?.text === p.text
                  return (
                    <button
                      key={p.text}
                      type="button"
                      className={`tv-mob-tf-cell ${active ? 'active' : ''}`}
                      onClick={() => {
                        onPeriodChange(p)
                        setShowTfSheet(false)
                      }}
                    >
                      {p.text}
                    </button>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      </MobileBottomSheet>

      {/* Quick Chart Actions Bottom Sheet */}
      <MobileBottomSheet
        isOpen={showToolsSheet}
        onClose={() => setShowToolsSheet(false)}
        title="Tiện ích biểu đồ"
      >
        <div className="tv-mob-quick-section">
          <div className="tv-mob-quick-label">Kiểu hiển thị nến</div>
          <div className="tv-mob-quick-grid-2">
            {CHART_TYPES.map((ct) => (
              <button
                key={ct.id}
                type="button"
                className={`tv-mob-quick-btn ${chartType === ct.id ? 'active' : ''}`}
                onClick={() => {
                  onChartTypeChange(ct.id)
                  setShowToolsSheet(false)
                }}
              >
                <CandlestickChart size={15} />
                <span>{ct.label}</span>
              </button>
            ))}
          </div>
        </div>

        <div className="tv-mob-quick-section">
          <div className="tv-mob-quick-label">Hiển thị &amp; Xoay màn hình</div>
          <div className="tv-mob-quick-grid-2">
            {onToggleLandscape && (
              <button
                type="button"
                className={`tv-mob-quick-btn ${isRotatedLandscape ? 'active' : ''}`}
                onClick={() => {
                  setShowToolsSheet(false)
                  onToggleLandscape()
                }}
              >
                <RotateCw size={15} />
                <span>{isRotatedLandscape ? 'Xoay về dọc' : 'Xoay ngang chart'}</span>
              </button>
            )}

            {onToggleFocusMode && (
              <button
                type="button"
                className={`tv-mob-quick-btn ${isFocusMode ? 'active' : ''}`}
                onClick={() => {
                  setShowToolsSheet(false)
                  onToggleFocusMode()
                }}
              >
                {isFocusMode ? <Minimize2 size={15} /> : <Maximize2 size={15} />}
                <span>{isFocusMode ? 'Hiện thanh công cụ' : 'Ẩn thanh công cụ'}</span>
              </button>
            )}

            {onToggleAllIndicators && activeIndicatorsCount > 0 && (
              <button
                type="button"
                className={`tv-mob-quick-btn ${allIndicatorsHidden ? 'active' : ''}`}
                onClick={() => {
                  onToggleAllIndicators()
                  setShowToolsSheet(false)
                }}
              >
                {allIndicatorsHidden ? <Eye size={15} /> : <EyeOff size={15} />}
                <span>{allIndicatorsHidden ? 'Hiện hết chỉ báo' : 'Ẩn hết chỉ báo'}</span>
              </button>
            )}

            {onToggleHideDrawings && (
              <button
                type="button"
                className={`tv-mob-quick-btn ${isDrawingsHidden ? 'active' : ''}`}
                onClick={() => {
                  onToggleHideDrawings()
                  setShowToolsSheet(false)
                }}
              >
                {isDrawingsHidden ? <Eye size={15} /> : <EyeOff size={15} />}
                <span>{isDrawingsHidden ? 'Hiện hết nét vẽ' : `Ẩn nét vẽ (${drawingsCount})`}</span>
              </button>
            )}
          </div>
        </div>

        <div className="tv-mob-quick-section">
          <div className="tv-mob-quick-label">Thao tác nhanh</div>
          <div className="tv-mob-quick-grid-2">
            <button
              type="button"
              className="tv-mob-quick-btn"
              onClick={() => {
                onAutoScale?.()
                setShowToolsSheet(false)
              }}
            >
              <Maximize2 size={15} />
              <span>Tự căn thang giá</span>
            </button>

            <button
              type="button"
              className={`tv-mob-quick-btn ${isReplayActive ? 'active' : ''}`}
              onClick={() => {
                onToggleReplay?.()
                setShowToolsSheet(false)
              }}
            >
              <Rewind size={15} />
              <span>{isReplayActive ? 'Tắt Bar Replay' : 'Phát lại (Replay)'}</span>
            </button>

            <button
              type="button"
              className="tv-mob-quick-btn"
              onClick={() => {
                onToggleTheme?.()
                setShowToolsSheet(false)
              }}
            >
              {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
              <span>{theme === 'dark' ? 'Giao diện Sáng' : 'Giao diện Tối'}</span>
            </button>

            <button
              type="button"
              className="tv-mob-quick-btn"
              onClick={() => {
                onScreenshot?.()
                setShowToolsSheet(false)
              }}
            >
              <Camera size={15} />
              <span>Chụp ảnh biểu đồ</span>
            </button>

            <button
              type="button"
              className="tv-mob-quick-btn"
              onClick={() => {
                setShowToolsSheet(false)
                onOpenCloudSync?.()
              }}
            >
              <Cloud size={15} />
              <span>Đồng bộ Cloud</span>
            </button>

            <button
              type="button"
              className="tv-mob-quick-btn danger"
              onClick={() => {
                onClearOverlays?.()
                setShowToolsSheet(false)
              }}
            >
              <Trash2 size={15} />
              <span>Xóa nét vẽ ({drawingsCount})</span>
            </button>
          </div>
        </div>
      </MobileBottomSheet>
    </>
  )
}
