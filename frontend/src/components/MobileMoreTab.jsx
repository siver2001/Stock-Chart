import React from 'react'
import {
  Bell,
  Cloud,
  Sun,
  Moon,
  Camera,
  Rewind,
  Sparkles,
  Trash2,
  Smartphone,
  Download,
  Share,
  CheckCircle2,
  ChevronRight,
  RefreshCw,
  Bot,
} from 'lucide-react'

export default function MobileMoreTab({
  activeSymbol,
  activeAlertsCount = 0,
  drawingsCount = 0,
  activeIndicatorsCount = 0,
  cloudSyncStatus,
  theme,
  onToggleTheme,
  onOpenAlerts,
  onOpenBotWorkspace,
  onOpenCloudSync,
  onOpenIndicators,
  onToggleReplay,
  isReplayActive,
  onScreenshot,
  onClearOverlays,
  onGoToChart,
  isStandalone = false,
  isIOS = false,
  canInstallPwa = false,
  onInstallPwa,
  hasUpdate = false,
  currentBuildId = '',
  isCheckingUpdate = false,
  isUpdatingApp = false,
  updateCheckMessage = '',
  onCheckForUpdate,
  onApplyUpdate,
}) {
  return (
    <div className="tv-mob-more-page">
      <div className="tv-mob-page-header">
        <div>
          <h2 className="tv-mob-page-title">Tiện ích &amp; Cài đặt</h2>
          <span className="tv-mob-page-sub">Đang theo dõi: {activeSymbol}</span>
        </div>
      </div>

      <div className="tv-mob-more-scroll">
        {/* PWA Install Banner */}
        {!isStandalone && (
          <div className="tv-mob-pwa-card">
            <div className="tv-mob-pwa-head">
              <Smartphone size={18} color="#38bdf8" />
              <div>
                <div className="tv-mob-pwa-title">Cài đặt ứng dụng lên màn hình chính</div>
                <div className="tv-mob-pwa-desc">
                  Mở toàn màn hình không thanh địa chỉ, chạy mượt như app TradingView gốc.
                </div>
              </div>
            </div>
            {canInstallPwa ? (
              <button type="button" className="tv-mob-pwa-btn" onClick={onInstallPwa}>
                <Download size={15} />
                <span>Cài App ngay (1 chạm)</span>
              </button>
            ) : isIOS ? (
              <div className="tv-mob-pwa-steps">
                <Share size={14} style={{ flexShrink: 0, color: '#60a5fa' }} />
                <span>
                  Trên Safari iPhone: bấm nút <strong>Chia sẻ (↑)</strong> ở dưới → chọn{' '}
                  <strong>Thêm vào Màn hình chính</strong>.
                </span>
              </div>
            ) : (
              <div className="tv-mob-pwa-steps">
                <Download size={14} style={{ flexShrink: 0, color: '#34d399' }} />
                <span>
                  Trên Chrome Android: bấm dấu <strong>⋮</strong> góc trên phải → chọn{' '}
                  <strong>Cài đặt ứng dụng / Thêm vào MH chính</strong>.
                </span>
              </div>
            )}
          </div>
        )}

        {isStandalone && (
          <div className="tv-mob-pwa-installed">
            <CheckCircle2 size={15} color="#089981" />
            <span>Đang chạy ở chế độ Ứng dụng toàn màn hình (Standalone App)</span>
          </div>
        )}

        {/* OTA In-App Update Card (1-tap update without reinstalling!) */}
        {hasUpdate && (
          <div className="tv-mob-update-card">
            <div className="tv-mob-pwa-head">
              <Sparkles size={18} color="#34d399" />
              <div>
                <div className="tv-mob-pwa-title">Có phiên bản mới sẵn sàng!</div>
                <div className="tv-mob-pwa-desc">
                  Cập nhật trực tiếp chỉ 1 chạm — giữ nguyên 100% Watchlist, Nét vẽ &amp; Mẫu lọc.
                </div>
              </div>
            </div>
            <button
              type="button"
              className="tv-mob-update-cta"
              disabled={isUpdatingApp}
              onClick={onApplyUpdate}
            >
              <RefreshCw size={15} className={isUpdatingApp ? 'tv-spin' : ''} />
              <span>{isUpdatingApp ? 'Đang cập nhật...' : 'Cập nhật phiên bản mới ngay'}</span>
            </button>
          </div>
        )}

        {/* Primary tools */}
        <div className="tv-mob-more-group">
          <div className="tv-mob-more-group-title">Công cụ giao dịch</div>

          <button type="button" className="tv-mob-more-row tv-mob-bot-featured" onClick={onOpenBotWorkspace}>
            <span className="tv-mob-more-ico cyan"><Bot size={18} /></span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">Bot Trade 2 Chiều (Chuyên biệt)</span>
              <span className="tv-mob-more-desc">
                Đa tài khoản · 2FA &amp; Két sắt AES-256 · Paper-Trade 4h+1D · Telegram 24/7
              </span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>

          <button type="button" className="tv-mob-more-row" onClick={onOpenAlerts}>
            <span className="tv-mob-more-ico amber"><Bell size={17} /></span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">Cảnh báo giá</span>
              <span className="tv-mob-more-desc">
                {activeAlertsCount > 0 ? `Đang bật ${activeAlertsCount} cảnh báo` : 'Đặt cảnh báo cắt lên / cắt xuống mức giá'}
              </span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>

          <button type="button" className="tv-mob-more-row" onClick={onOpenCloudSync}>
            <span className="tv-mob-more-ico green"><Cloud size={17} /></span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">Đồng bộ đám mây (Cloud Sync)</span>
              <span className="tv-mob-more-desc">
                {cloudSyncStatus === 'synced' ? 'Đã đồng bộ Watchlist, Nét vẽ & Chỉ báo' : 'Đồng bộ dữ liệu giữa Máy tính & Điện thoại'}
              </span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>

          <button type="button" className="tv-mob-more-row" onClick={onOpenIndicators}>
            <span className="tv-mob-more-ico blue"><Sparkles size={17} /></span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">Kho 69 Chỉ báo kỹ thuật</span>
              <span className="tv-mob-more-desc">Đang bật {activeIndicatorsCount} chỉ báo trên biểu đồ</span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>

          <button
            type="button"
            className="tv-mob-more-row"
            onClick={() => {
              onToggleReplay?.()
              onGoToChart?.()
            }}
          >
            <span className="tv-mob-more-ico purple"><Rewind size={17} /></span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">Phát lại nến (Bar Replay)</span>
              <span className="tv-mob-more-desc">
                {isReplayActive ? 'Đang bật chế độ phát lại' : 'Luyện đọc biểu đồ & đặt lệnh giả lập từng nến'}
              </span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>
        </div>

        {/* Display & Utilities */}
        <div className="tv-mob-more-group">
          <div className="tv-mob-more-group-title">Hiển thị &amp; Tiện ích</div>

          <button type="button" className="tv-mob-more-row" onClick={onToggleTheme}>
            <span className="tv-mob-more-ico slate">
              {theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}
            </span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">Giao diện {theme === 'dark' ? 'Tối (Dark)' : 'Sáng (Light)'}</span>
              <span className="tv-mob-more-desc">Chạm để chuyển chế độ màu</span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>

          <button
            type="button"
            className="tv-mob-more-row"
            onClick={() => {
              onGoToChart?.()
              setTimeout(() => onScreenshot?.(), 120)
            }}
          >
            <span className="tv-mob-more-ico slate"><Camera size={17} /></span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">Chụp ảnh biểu đồ</span>
              <span className="tv-mob-more-desc">Lưu ảnh PNG sắc nét toàn bộ nến &amp; chỉ báo</span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>

          <button type="button" className="tv-mob-more-row" onClick={onClearOverlays}>
            <span className="tv-mob-more-ico red"><Trash2 size={17} /></span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">Xóa tất cả nét vẽ ({drawingsCount})</span>
              <span className="tv-mob-more-desc">Dọn sạch Fibo, kênh giá, ghi chú trên mã {activeSymbol}</span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>

          <button
            type="button"
            className="tv-mob-more-row"
            disabled={isCheckingUpdate || isUpdatingApp}
            onClick={() => (hasUpdate ? onApplyUpdate?.() : onCheckForUpdate?.(true))}
          >
            <span className="tv-mob-more-ico green">
              <RefreshCw size={17} className={isCheckingUpdate || isUpdatingApp ? 'tv-spin' : ''} />
            </span>
            <div className="tv-mob-more-text">
              <span className="tv-mob-more-name">
                {hasUpdate ? 'Cập nhật phiên bản mới' : 'Kiểm tra cập nhật ứng dụng'}
              </span>
              <span className="tv-mob-more-desc">
                {updateCheckMessage ||
                  (currentBuildId ? `Phiên bản hiện tại: ${currentBuildId}` : 'Tự động kiểm tra bản nâng cấp mới nhất')}
              </span>
            </div>
            <ChevronRight size={16} className="tv-mob-more-chev" />
          </button>
        </div>
      </div>
    </div>
  )
}
