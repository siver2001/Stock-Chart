import React, { useState } from 'react'
import { Magnet, Lock, Unlock, Eye, EyeOff, Trash2, Star, Flame } from 'lucide-react'
import { DRAWING_CATEGORIES, ALL_DRAWING_TOOLS_MAP } from './DrawingToolbar'
import MobileBottomSheet from './MobileBottomSheet'

const SHORT_CAT_LABELS = {
  LINES: 'Xu hướng',
  HORIZONTAL: 'Đường ngang',
  FIBONACCI_GANN: 'Fibo & Gann',
  PATTERNS: 'Sóng & MH',
  PROJECTION: 'Long / Short',
  BRUSH: 'Cọ vẽ',
  SHAPES: 'Hình học',
  TEXT: 'Ghi chú',
  MEASUREMENT: 'Thước đo',
}

export default function MobileDrawingSheet({
  isOpen,
  onClose,
  activeTool,
  onSelectOverlay,
  favorites = [],
  onToggleFavorite,
  magnetMode,
  onToggleMagnetMode,
  isContinuousDrawing,
  onToggleContinuousDrawing,
  isDrawingsLocked,
  onToggleLockDrawings,
  isDrawingsHidden,
  onToggleHideDrawings,
  onClearOverlays,
}) {
  const usableCats = DRAWING_CATEGORIES.filter((c) => c.category !== 'CURSOR')
  const [catId, setCatId] = useState('FIBONACCI_GANN')
  const activeCat = usableCats.find((c) => c.category === catId) || usableCats[0]

  const pickTool = (toolId) => {
    onSelectOverlay?.(toolId)
    onClose?.()
  }

  return (
    <MobileBottomSheet
      isOpen={isOpen}
      onClose={onClose}
      title="Công cụ vẽ biểu đồ"
      subtitle="Chạm chọn công cụ, rồi chạm 2–3 điểm trên biểu đồ"
      maxHeight="84dvh"
    >
      {/* Quick controls row */}
      <div className="tv-mob-draw-controls">
        <button
          type="button"
          className={`tv-mob-draw-ctrl ${magnetMode !== 'off' ? 'active' : ''}`}
          onClick={onToggleMagnetMode}
        >
          <Magnet size={14} />
          <span>{magnetMode === 'strong' ? 'Nam châm mạnh' : magnetMode === 'weak' ? 'Nam châm nhẹ' : 'Nam châm: Tắt'}</span>
        </button>
        <button
          type="button"
          className={`tv-mob-draw-ctrl ${isContinuousDrawing ? 'active' : ''}`}
          onClick={onToggleContinuousDrawing}
        >
          <Flame size={14} />
          <span>Vẽ liên tục</span>
        </button>
        <button
          type="button"
          className={`tv-mob-draw-ctrl ${isDrawingsLocked ? 'active' : ''}`}
          onClick={onToggleLockDrawings}
        >
          {isDrawingsLocked ? <Lock size={14} /> : <Unlock size={14} />}
          <span>{isDrawingsLocked ? 'Đang khóa' : 'Khóa'}</span>
        </button>
        <button
          type="button"
          className={`tv-mob-draw-ctrl ${isDrawingsHidden ? 'active' : ''}`}
          onClick={onToggleHideDrawings}
        >
          {isDrawingsHidden ? <EyeOff size={14} /> : <Eye size={14} />}
          <span>{isDrawingsHidden ? 'Đang ẩn' : 'Ẩn vẽ'}</span>
        </button>
        <button
          type="button"
          className="tv-mob-draw-ctrl danger"
          onClick={() => {
            onClearOverlays?.()
            onClose?.()
          }}
        >
          <Trash2 size={14} />
          <span>Xóa hết</span>
        </button>
      </div>

      {/* Starred Favorites quick strip */}
      {favorites.length > 0 && (
        <div className="tv-mob-draw-favs">
          <div className="tv-mob-quick-label">★ Công cụ yêu thích</div>
          <div className="tv-mob-draw-fav-row">
            {favorites.map((fid) => {
              const t = ALL_DRAWING_TOOLS_MAP[fid]
              if (!t) return null
              return (
                <button
                  key={fid}
                  type="button"
                  className={`tv-mob-draw-fav-chip ${activeTool === fid ? 'active' : ''}`}
                  onClick={() => pickTool(fid)}
                >
                  {t.icon}
                  <span>{t.name.split('(')[0].trim()}</span>
                </button>
              )
            })}
          </div>
        </div>
      )}

      {/* Category tabs */}
      <div className="tv-mob-draw-tabs">
        {usableCats.map((c) => (
          <button
            key={c.category}
            type="button"
            className={`tv-mob-draw-tab ${catId === c.category ? 'active' : ''}`}
            onClick={() => setCatId(c.category)}
          >
            {SHORT_CAT_LABELS[c.category] || c.title}
          </button>
        ))}
      </div>

      {/* Tools Grid */}
      <div className="tv-mob-draw-sections">
        {activeCat.sections.map((sec) => (
          <div key={sec.title} className="tv-mob-draw-sec">
            <div className="tv-mob-quick-label">{sec.title}</div>
            <div className="tv-mob-draw-grid">
              {sec.tools.map((t) => {
                const isFav = favorites.includes(t.id)
                return (
                  <div
                    key={t.id}
                    className={`tv-mob-draw-card ${activeTool === t.id ? 'active' : ''}`}
                    onClick={() => pickTool(t.id)}
                  >
                    <span className="tv-mob-draw-card-icon">{t.icon}</span>
                    <span className="tv-mob-draw-card-name">{t.name.split('(')[0].trim()}</span>
                    {onToggleFavorite && (
                      <button
                        type="button"
                        className="tv-mob-draw-star"
                        onClick={(e) => {
                          e.stopPropagation()
                          onToggleFavorite(t.id)
                        }}
                        aria-label="Yêu thích"
                      >
                        <Star size={13} fill={isFav ? '#f59e0b' : 'none'} color={isFav ? '#f59e0b' : '#6b7280'} />
                      </button>
                    )}
                  </div>
                )
              })}
            </div>
          </div>
        ))}
      </div>
    </MobileBottomSheet>
  )
}
