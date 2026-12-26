import React, { useEffect } from 'react'
import { X } from 'lucide-react'
import { makeBackdropCloseProps } from '../utils/modalBackdrop'

export default function MobileBottomSheet({
  isOpen,
  onClose,
  title,
  subtitle,
  children,
  maxHeight = '82dvh',
}) {
  useEffect(() => {
    if (!isOpen) return
    const onKey = (e) => {
      if (e.key === 'Escape') onClose?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  if (!isOpen) return null

  return (
    <div className="tv-mob-sheet-backdrop" {...makeBackdropCloseProps(onClose)}>
      <div
        className="tv-mob-sheet"
        style={{ maxHeight }}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="tv-mob-sheet-handle-wrap" onClick={onClose}>
          <span className="tv-mob-sheet-handle" />
        </div>
        {title && (
          <div className="tv-mob-sheet-header">
            <div className="tv-mob-sheet-title-wrap">
              <span className="tv-mob-sheet-title">{title}</span>
              {subtitle && <span className="tv-mob-sheet-sub">{subtitle}</span>}
            </div>
            <button
              type="button"
              className="tv-mob-sheet-close"
              onClick={onClose}
              aria-label="Đóng"
            >
              <X size={18} />
            </button>
          </div>
        )}
        <div className="tv-mob-sheet-body">{children}</div>
      </div>
    </div>
  )
}
