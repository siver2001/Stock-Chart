import React, { useState, useEffect, useRef, useCallback } from 'react'
import { GripVertical, X } from 'lucide-react'

const DEFAULT_POS = { x: 14, y: 56 }

export default function FloatingFavoriteToolbar({
  activeTool,
  onSelectTool,
  onSelectOverlay,
  favorites = [],
  onToggleFavorite,
  isOpen = true,
  onClose,
  allToolsMap = {},
}) {
  const rootRef = useRef(null)
  const [pos, setPos] = useState(() => {
    try {
      const saved = localStorage.getItem('vn_fav_toolbar_pos')
      if (saved) {
        const parsed = JSON.parse(saved)
        if (parsed && Number.isFinite(parsed.x) && Number.isFinite(parsed.y)) {
          return { x: parsed.x, y: parsed.y }
        }
      }
    } catch {}
    return DEFAULT_POS
  })
  const posRef = useRef(pos)
  posRef.current = pos

  const [isDragging, setIsDragging] = useState(false)
  const dragStartRef = useRef({ mouseX: 0, mouseY: 0, posX: 0, posY: 0 })

  const clampToParent = useCallback((rawX, rawY) => {
    const el = rootRef.current
    const parent = el?.offsetParent
    const pw = parent ? parent.clientWidth : window.innerWidth
    const ph = parent ? parent.clientHeight : window.innerHeight
    const ew = el ? el.offsetWidth : 180
    const eh = el ? el.offsetHeight : 40
    const maxX = Math.max(8, pw - ew - 8)
    const maxY = Math.max(8, ph - eh - 8)
    return {
      x: Math.round(Math.max(8, Math.min(maxX, rawX))),
      y: Math.round(Math.max(8, Math.min(maxY, rawY))),
    }
  }, [])

  // Keep toolbar inside visible chart container on resize / Watchlist toggle
  useEffect(() => {
    if (!isOpen || !favorites?.length) return undefined
    const applyClamp = () => {
      const clamped = clampToParent(posRef.current.x, posRef.current.y)
      if (clamped.x !== posRef.current.x || clamped.y !== posRef.current.y) {
        posRef.current = clamped
        setPos(clamped)
      }
    }
    const raf = requestAnimationFrame(applyClamp)
    const parent = rootRef.current?.offsetParent
    let ro = null
    if (typeof ResizeObserver !== 'undefined' && parent) {
      ro = new ResizeObserver(applyClamp)
      ro.observe(parent)
    }
    window.addEventListener('resize', applyClamp)
    return () => {
      cancelAnimationFrame(raf)
      if (ro) ro.disconnect()
      window.removeEventListener('resize', applyClamp)
    }
  }, [isOpen, favorites?.length, clampToParent])

  const handlePointerDown = (e) => {
    e.preventDefault()
    setIsDragging(true)
    dragStartRef.current = {
      mouseX: e.clientX,
      mouseY: e.clientY,
      posX: posRef.current.x,
      posY: posRef.current.y,
    }
  }

  useEffect(() => {
    if (!isDragging) return undefined

    const handlePointerMove = (e) => {
      const dx = e.clientX - dragStartRef.current.mouseX
      const dy = e.clientY - dragStartRef.current.mouseY
      const clamped = clampToParent(dragStartRef.current.posX + dx, dragStartRef.current.posY + dy)
      posRef.current = clamped
      setPos(clamped)
    }

    const finishDrag = () => {
      setIsDragging(false)
      try {
        localStorage.setItem('vn_fav_toolbar_pos', JSON.stringify(posRef.current))
      } catch {}
    }

    window.addEventListener('pointermove', handlePointerMove)
    window.addEventListener('pointerup', finishDrag)
    window.addEventListener('pointercancel', finishDrag)
    return () => {
      window.removeEventListener('pointermove', handlePointerMove)
      window.removeEventListener('pointerup', finishDrag)
      window.removeEventListener('pointercancel', finishDrag)
    }
  }, [isDragging, clampToParent])

  if (!isOpen || !favorites || favorites.length === 0) return null

  return (
    <div
      ref={rootRef}
      className="tv-fav-toolbar"
      style={{ left: `${pos.x}px`, top: `${pos.y}px` }}
      onPointerDown={(e) => e.stopPropagation()}
    >
      {/* Drag Handle */}
      <div
        className="tv-fav-drag-handle"
        onPointerDown={handlePointerDown}
        title="Kéo thả để di chuyển thanh công cụ yêu thích"
      >
        <GripVertical size={14} />
      </div>

      {/* Favorite Tools */}
      <div className="tv-fav-items">
        {favorites.map((toolId) => {
          const tool = allToolsMap[toolId]
          if (!tool) return null
          const isActive = activeTool === toolId

          return (
            <button
              type="button"
              key={toolId}
              className={`tv-fav-btn ${isActive ? 'active' : ''}`}
              onClick={() => {
                onSelectTool(toolId)
                if (toolId === 'crosshair') {
                  onSelectOverlay(null)
                } else {
                  onSelectOverlay(toolId)
                }
              }}
              title={`${tool.name}${tool.hotkey ? ` (${tool.hotkey})` : ''}`}
            >
              {tool.icon}
            </button>
          )
        })}
      </div>

      {/* Close button */}
      {onClose && (
        <button
          type="button"
          className="tv-fav-close-btn"
          onClick={onClose}
          title="Ẩn thanh công cụ yêu thích (Mở lại ở thanh bên trái)"
        >
          <X size={12} />
        </button>
      )}
    </div>
  )
}
