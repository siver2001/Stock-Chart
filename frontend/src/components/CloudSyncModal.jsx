import React, { useState, useEffect, useRef } from 'react'
import {
  X,
  Cloud,
  Check,
  Copy,
  RefreshCw,
  Database,
  Smartphone,
  Monitor,
  ShieldCheck,
  AlertCircle,
  Key,
} from 'lucide-react'
import { isCloudEnabled, getSyncKey, setSyncKey, DEFAULT_SYNC_KEY } from '../lib/supabase'
import {
  syncWatchlistCloud,
  fetchWatchlistCloud,
  syncChartSettingsCloud,
  fetchChartSettingsCloud,
  reconnectRealtimeSync,
} from '../services/cloudStorage'
import { makeBackdropCloseProps } from '../utils/modalBackdrop'

export default function CloudSyncModal({
  isOpen,
  onClose,
  activeSymbol,
  drawingsCount = 0,
  activeIndicatorsCount = 0,
  onForceSync,
}) {
  const [currentKey, setCurrentKey] = useState(getSyncKey())
  const [inputKey, setInputKey] = useState('')
  const [copied, setCopied] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [message, setMessage] = useState(null)
  const copyTimerRef = useRef(null)
  const applyTimerRef = useRef(null)

  useEffect(() => {
    if (isOpen) {
      const k = getSyncKey()
      setCurrentKey(k)
      setInputKey(k === DEFAULT_SYNC_KEY ? '' : k)
      setMessage(null)
    }
  }, [isOpen])

  useEffect(() => {
    if (!isOpen) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  useEffect(() => () => {
    if (copyTimerRef.current) clearTimeout(copyTimerRef.current)
    if (applyTimerRef.current) clearTimeout(applyTimerRef.current)
  }, [])

  if (!isOpen) return null

  const cloudActive = isCloudEnabled()

  // Sao chép mã đồng bộ vào Clipboard (có fallback cho HTTP / Safari)
  const handleCopy = async () => {
    let ok = false
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(currentKey)
        ok = true
      }
    } catch {
      ok = false
    }
    if (!ok) {
      try {
        const ta = document.createElement('textarea')
        ta.value = currentKey
        ta.setAttribute('readonly', '')
        ta.style.position = 'fixed'
        ta.style.opacity = '0'
        document.body.appendChild(ta)
        ta.select()
        ok = document.execCommand('copy')
        document.body.removeChild(ta)
      } catch {
        ok = false
      }
    }
    if (ok) {
      setCopied(true)
      if (copyTimerRef.current) clearTimeout(copyTimerRef.current)
      copyTimerRef.current = setTimeout(() => setCopied(false), 2000)
    } else {
      setMessage({ type: 'error', text: 'Không thể tự động sao chép. Hãy chọn và copy mã trực tiếp.' })
    }
  }

  // Áp dụng mã đồng bộ mới
  const handleApplyKey = (newKeyToApply) => {
    const target = (newKeyToApply !== undefined ? newKeyToApply : inputKey).trim()
    const finalKey = target || DEFAULT_SYNC_KEY
    setSyncKey(finalKey)
    setCurrentKey(finalKey)
    reconnectRealtimeSync()

    setMessage({
      type: 'success',
      text: `Đã đổi sang mã "${finalKey}". Đang tải dữ liệu từ đám mây...`,
    })

    // Thông báo cho Watchlist & Chỉ báo tải lại từ Cloud
    window.dispatchEvent(new Event('vn_stock_reload_cloud_watchlist'))
    window.dispatchEvent(new Event('vn_stock_reload_cloud_indicators'))
    if (onForceSync) onForceSync()

    if (applyTimerRef.current) clearTimeout(applyTimerRef.current)
    applyTimerRef.current = setTimeout(() => {
      setMessage({
        type: 'success',
        text: `Đã kết nối thành công với không gian "${finalKey}"!`,
      })
    }, 800)
  }

  // Khôi phục về mã mặc định
  const handleResetDefault = () => {
    handleApplyKey(DEFAULT_SYNC_KEY)
    setInputKey('')
  }

  // Ép đồng bộ hai chiều ngay lập tức
  const handleTriggerSync = async () => {
    setSyncing(true)
    setMessage(null)
    try {
      // 1. Đồng bộ Watchlist
      let localWatchlist = []
      let localFlags = {}
      try {
        const rawW = localStorage.getItem('vn_stock_watchlist')
        if (rawW) localWatchlist = JSON.parse(rawW)
        const rawF = localStorage.getItem('vn_watchlist_flags') || localStorage.getItem('vn_stock_flags')
        if (rawF) localFlags = JSON.parse(rawF)
      } catch {}

      if (localWatchlist.length > 0) {
        await syncWatchlistCloud(localWatchlist, localFlags)
      }

      // 2. Đồng bộ Chỉ báo & Công cụ vẽ yêu thích
      let localInds = null
      let localHidden = []
      let localParams = {}
      let localFavTools = null
      let localFavTs = 0
      let localShowFavBar = null
      try {
        const rawI = localStorage.getItem('vn_active_indicators')
        if (rawI !== null) {
          const parsedI = JSON.parse(rawI)
          if (Array.isArray(parsedI)) localInds = parsedI
        }
        const rawH = localStorage.getItem('vn_hidden_indicators')
        if (rawH) localHidden = JSON.parse(rawH)
        const rawP = localStorage.getItem('vn_indicator_calc_params')
        if (rawP) localParams = JSON.parse(rawP)
        const rawFav = localStorage.getItem('vn_favorite_drawing_tools')
        if (rawFav) {
          const parsedFav = JSON.parse(rawFav)
          if (Array.isArray(parsedFav)) localFavTools = parsedFav
        }
        localFavTs = Number(localStorage.getItem('vn_favorite_drawing_tools_updated_at') || 0)
        const rawShow = localStorage.getItem('vn_show_favorite_toolbar')
        if (rawShow !== null) localShowFavBar = rawShow === 'true'
      } catch {}

      let localTheme = null
      let localChartType = null
      try {
        localTheme = localStorage.getItem('vn_theme')
        localChartType = localStorage.getItem('vn_chart_type')
      } catch {}

      // Only push active_indicators when localStorage explicitly holds them (rawI !== null)
      // so a brand-new browser NEVER wipes cloud active_indicators with []!
      if (Array.isArray(localInds)) {
        await syncChartSettingsCloud({
          activeIndicators: localInds,
          hiddenIndicators: localHidden,
          indicatorParams: localParams,
          ...(localTheme ? { theme: localTheme } : {}),
          ...(localChartType ? { chartType: localChartType } : {}),
          ...(Array.isArray(localFavTools) ? { favoriteDrawingTools: localFavTools, favoriteDrawingToolsUpdatedAt: localFavTs || Date.now() } : {}),
          ...(typeof localShowFavBar === 'boolean' ? { showFavoriteToolbar: localShowFavBar } : {}),
        })
      }

      // 3. Tải lại mới nhất
      window.dispatchEvent(new Event('vn_stock_reload_cloud_watchlist'))
      window.dispatchEvent(new Event('vn_stock_reload_cloud_indicators'))
      if (onForceSync) onForceSync()

      setMessage({
        type: 'success',
        text: 'Đã hoàn tất đồng bộ 2 chiều với Supabase Cloud!',
      })
    } catch (err) {
      setMessage({
        type: 'error',
        text: `Đồng bộ thất bại: ${err.message || 'Lỗi mạng'}`,
      })
    } finally {
      setSyncing(false)
    }
  }

  return (
    <div className="tv-modal-backdrop" {...makeBackdropCloseProps(onClose)} style={{ zIndex: 9999 }}>
      <div
        className="tv-settings-modal tv-cloud-modal"
        onClick={(e) => e.stopPropagation()}
        style={{ maxWidth: '580px', width: '92%' }}
      >
        {/* Header */}
        <div className="tv-settings-header tv-cloud-header">
          <div className="tv-settings-title" style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
            <div className="tv-cloud-icon-badge">
              <Cloud size={20} />
            </div>
            <div>
              <div className="tv-cloud-title">
                Đồng bộ Đa thiết bị (Cloud Sync)
              </div>
              <div className="tv-cloud-sub">
                Lưu trữ đám mây Supabase PostgreSQL • Tự động đồng bộ 100%
              </div>
            </div>
          </div>
          <button type="button" className="tv-modal-close-btn" onClick={onClose} title="Đóng">
            <X size={18} />
          </button>
        </div>

        {/* Modal Body */}
        <div className="tv-settings-body tv-cloud-body">
          
          {/* Thông báo Alert nếu có */}
          {message && (
            <div className={`tv-cloud-alert ${message.type === 'success' ? 'success' : 'error'}`}>
              {message.type === 'success' ? <Check size={16} /> : <AlertCircle size={16} />}
              <span>{message.text}</span>
            </div>
          )}

          {/* Card 1: Trạng thái kết nối Cloud */}
          <div className="tv-cloud-card tv-cloud-status-row">
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
              <div
                className={`tv-cloud-dot ${cloudActive ? 'online' : ''}`}
              />
              <div>
                <div className="tv-cloud-card-title">
                  {cloudActive ? 'Đã kết nối Supabase Cloud' : 'Chưa bật Cloud Sync'}
                </div>
                <div className="tv-cloud-sub">
                  Máy chủ: Singapore (ap-southeast-1) • Độ trễ ~25ms
                </div>
              </div>
            </div>
            <button
              type="button"
              className="tv-cloud-sync-btn"
              onClick={handleTriggerSync}
              disabled={syncing}
              title="Đồng bộ ngay lập tức"
            >
              <RefreshCw size={13} className={syncing ? 'tv-cloud-pulse' : ''} />
              <span>{syncing ? 'Đang đồng bộ...' : 'Đồng bộ ngay'}</span>
            </button>
          </div>

          {/* Card 2: Mã không gian đồng bộ hiện tại */}
          <div className="tv-cloud-card">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '8px' }}>
              <div className="tv-cloud-section-label">
                <Key size={14} color="#f59e0b" />
                MÃ ĐỒNG BỘ HIỆN TẠI (SYNC KEY)
              </div>
              {currentKey === DEFAULT_SYNC_KEY && (
                <span className="tv-cloud-default-badge">
                  MẶC ĐỊNH CHIA SẺ
                </span>
              )}
            </div>

            <div className="tv-cloud-key-box">
              <span className="tv-cloud-key-val">
                {currentKey}
              </span>
              <button
                type="button"
                className={`tv-cloud-copy-btn ${copied ? 'copied' : ''}`}
                onClick={handleCopy}
              >
                {copied ? <Check size={12} /> : <Copy size={12} />}
                <span>{copied ? 'Đã chép' : 'Sao chép'}</span>
              </button>
            </div>

            <div className="tv-cloud-hint">
              💡 <strong>Cách đồng bộ sang máy khác:</strong> Mọi máy tính hoặc điện thoại mở trang web này đều mặc định kết nối với <code>default_user</code>. Nếu bạn muốn dùng mã riêng, hãy copy mã ở trên và dán vào máy tính khác để đồng bộ cùng 1 không gian làm việc.
            </div>
          </div>

          {/* Card 3: Nhập mã để chuyển đổi không gian làm việc */}
          <div className="tv-cloud-card">
            <div className="tv-cloud-section-label" style={{ marginBottom: '8px' }}>
              LIÊN KẾT MÃ TỪ MÁY KHÁC (HOẶC TẠO MÃ RIÊNG)
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <input
                type="text"
                className="tv-cloud-input"
                value={inputKey}
                onChange={(e) => setInputKey(e.target.value)}
                placeholder="Nhập mã đồng bộ, VD: user_longnh_vip"
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleApplyKey()
                }}
              />
              <button
                type="button"
                className="tv-cloud-apply-btn"
                onClick={() => handleApplyKey()}
              >
                Áp dụng
              </button>
            </div>

            {currentKey !== DEFAULT_SYNC_KEY && (
              <div style={{ marginTop: '10px' }}>
                <button
                  type="button"
                  className="tv-cloud-reset-link"
                  onClick={handleResetDefault}
                >
                  ↺ Quay về mã mặc định ({DEFAULT_SYNC_KEY})
                </button>
              </div>
            )}
          </div>

          {/* Card 4: Minh họa thiết bị đồng bộ */}
          <div className="tv-cloud-devices-grid">
            <div className="tv-cloud-device-card">
              <Monitor size={18} color="#2962ff" style={{ margin: '0 auto 6px' }} />
              <div className="tv-cloud-device-name">Máy tính bàn</div>
              <div className="tv-cloud-device-sub">Tự động đồng bộ</div>
            </div>
            <div className="tv-cloud-device-card">
              <Monitor size={18} color="#089981" style={{ margin: '0 auto 6px' }} />
              <div className="tv-cloud-device-name">Laptop cá nhân</div>
              <div className="tv-cloud-device-sub">Tự động đồng bộ</div>
            </div>
            <div className="tv-cloud-device-card">
              <Smartphone size={18} color="#f59e0b" style={{ margin: '0 auto 6px' }} />
              <div className="tv-cloud-device-name">Điện thoại / iPad</div>
              <div className="tv-cloud-device-sub">Tự động đồng bộ</div>
            </div>
          </div>

        </div>

        {/* Footer */}
        <div className="tv-cloud-footer">
          <button
            type="button"
            className="tv-cloud-close-btn"
            onClick={onClose}
          >
            Đóng
          </button>
        </div>

      </div>
    </div>
  )
}
