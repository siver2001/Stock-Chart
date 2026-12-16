import React from 'react'
import { Sparkles, RefreshCw, X } from 'lucide-react'

export default function AppUpdateBanner({
  isOpen,
  isUpdating = false,
  onUpdate,
  onDismiss,
  isMobile = false,
}) {
  if (!isOpen) return null

  return (
    <div
      className={`tv-app-update-banner ${isMobile ? 'mobile' : 'desktop'}`}
      role="status"
      aria-live="polite"
    >
      <div className="tv-update-ico">
        <Sparkles size={16} />
      </div>
      <div className="tv-update-text">
        <div className="tv-update-title">Có phiên bản mới!</div>
        <div className="tv-update-sub">Cập nhật 1 chạm — giữ nguyên Watchlist &amp; nét vẽ</div>
      </div>
      <button
        type="button"
        className="tv-update-btn"
        disabled={isUpdating}
        onClick={onUpdate}
      >
        <RefreshCw size={13} className={isUpdating ? 'tv-spin' : ''} />
        <span>{isUpdating ? 'Đang tải...' : 'Cập nhật'}</span>
      </button>
      {!isUpdating && (
        <button
          type="button"
          className="tv-update-close"
          onClick={onDismiss}
          aria-label="Để sau"
          title="Để sau"
        >
          <X size={15} />
        </button>
      )}
    </div>
  )
}
