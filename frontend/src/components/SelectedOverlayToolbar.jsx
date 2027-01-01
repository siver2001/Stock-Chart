import React from 'react'
import { Trash2, Lock, Unlock } from 'lucide-react'

const FALLBACK_OVERLAY_LABELS = {
  horizontalStraightLine: 'Đường ngang',
  horizontalRayLine: 'Tia ngang',
  verticalStraightLine: 'Đường dọc',
  rayLine: 'Tia xu hướng',
  segment: 'Đoạn xu hướng',
  straightLine: 'Đường thẳng',
  crossLine: 'Chữ thập',
  fibonacciLine: 'Fibonacci thoái lui',
  fibExtension: 'Fibonacci mở rộng',
  priceChannelLine: 'Kênh giá song song',
  rect: 'Hình chữ nhật',
  rectangle: 'Hình chữ nhật',
  circle: 'Hình tròn',
  triangle: 'Hình tam giác',
  datePriceRange: 'Thước đo',
  priceLine: 'Đường giá',
  simpleAnnotation: 'Ghi chú',
  priceNote: 'Nhãn giá',
  brush: 'Cọ vẽ',
}

export default function SelectedOverlayToolbar({
  selectedOverlay,
  onDeleteOverlay,
  onUpdateStyle,
  onToggleLock,
  allToolsMap = {},
}) {
  if (!selectedOverlay) return null

  const overlayLabel =
    allToolsMap?.[selectedOverlay.name]?.name ||
    FALLBACK_OVERLAY_LABELS[selectedOverlay.name] ||
    selectedOverlay.name

  const colors = [
    { id: '#2962ff', label: 'Xanh dương' },
    { id: '#089981', label: 'Xanh lá' },
    { id: '#f23645', label: 'Đỏ' },
    { id: '#e3b341', label: 'Vàng' },
    { id: '#ffffff', label: 'Trắng', isLight: true },
  ]

  const widths = [1, 2, 3, 4]

  return (
    <div className="tv-selected-overlay-bar">
      <div className="tv-overlay-info-tag">
        <span>Đang chọn:</span>
        <b className="tv-overlay-name">{overlayLabel}</b>
      </div>

      <div className="tv-overlay-bar-divider" />

      {/* Colors */}
      <div className="tv-overlay-colors">
        {colors.map((c) => (
          <button
            type="button"
            key={c.id}
            className={`tv-color-dot ${c.isLight ? 'is-white' : ''}`}
            style={{ backgroundColor: c.id }}
            onClick={() =>
              onUpdateStyle({
                line: { color: c.id },
                rect: { borderColor: c.id },
                polygon: { borderColor: c.id },
                circle: { borderColor: c.id },
                arc: { color: c.id },
                text: { color: c.id },
                point: { borderColor: c.id },
              })
            }
            title={`Đổi màu ${c.label}`}
          />
        ))}
      </div>

      <div className="tv-overlay-bar-divider" />

      {/* Line Width */}
      <div className="tv-overlay-widths">
        {widths.map((w) => (
          <button
            type="button"
            key={w}
            className="tv-width-btn"
            onClick={() =>
              onUpdateStyle({
                line: { size: w },
                rect: { borderSize: w },
                polygon: { borderSize: w },
                circle: { borderSize: w },
                arc: { size: w },
              })
            }
            title={`Độ dày ${w}px`}
          >
            <span
              className="tv-width-bar"
              style={{
                display: 'block',
                width: 14,
                height: w,
                backgroundColor: 'currentColor',
                borderRadius: 1,
              }}
            />
          </button>
        ))}
      </div>

      <div className="tv-overlay-bar-divider" />

      {/* Lock Toggle */}
      <button
        type="button"
        className="tv-overlay-action-btn"
        onClick={onToggleLock}
        title={selectedOverlay.lock ? 'Mở khóa hình vẽ' : 'Khóa hình vẽ'}
      >
        {selectedOverlay.lock ? <Lock size={13} color="#e3b341" /> : <Unlock size={13} />}
      </button>

      {/* DELETE BUTTON */}
      <button
        type="button"
        className="tv-overlay-action-btn tv-btn-delete-overlay"
        onClick={() => onDeleteOverlay(selectedOverlay.id)}
        title="Xóa hình vẽ này (Nhấn phím Delete hoặc Backspace)"
      >
        <Trash2 size={14} />
        <span>Xóa</span>
      </button>
    </div>
  )
}
