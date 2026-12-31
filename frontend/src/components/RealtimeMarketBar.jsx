import React, { useState, useEffect } from 'react'
import { Clock, Radio, Activity } from 'lucide-react'
import { formatMarketPrice } from '../utils/marketMeta'

export function getVietnamMarketSession(date = new Date()) {
  // Always compute VN exchange session strictly in UTC+7 (Asia/Ho_Chi_Minh), independent of browser TZ!
  const vnDate = new Date(date.getTime() + 7 * 3600 * 1000)
  const day = vnDate.getUTCDay() // 0 = Sunday, 6 = Saturday
  const hours = vnDate.getUTCHours()
  const minutes = vnDate.getUTCMinutes()
  const totalMinutes = hours * 60 + minutes

  if (day === 0 || day === 6) {
    return {
      isOpen: false,
      statusText: 'Thị trường đóng cửa (Cuối tuần)',
      badgeClass: 'closed',
      badgeColor: '#f23645',
    }
  }

  // 09:00 - 09:15 (540 - 555 min): ATO
  if (totalMinutes >= 540 && totalMinutes < 555) {
    return {
      isOpen: true,
      statusText: 'Đang mở cửa • Khớp lệnh ATO',
      badgeClass: 'ato',
      badgeColor: '#e3b341',
    }
  }

  // 09:15 - 11:30 (555 - 690 min): Continuous Morning
  if (totalMinutes >= 555 && totalMinutes < 690) {
    return {
      isOpen: true,
      statusText: 'Đang giao dịch liên tục',
      badgeClass: 'open',
      badgeColor: '#089981',
    }
  }

  // 11:30 - 13:00 (690 - 780 min): Lunch break
  if (totalMinutes >= 690 && totalMinutes < 780) {
    return {
      isOpen: false,
      statusText: 'Nghỉ trưa (Mở lại lúc 13:00)',
      badgeClass: 'break',
      badgeColor: '#e3b341',
    }
  }

  // 13:00 - 14:30 (780 - 870 min): Continuous Afternoon
  if (totalMinutes >= 780 && totalMinutes < 870) {
    return {
      isOpen: true,
      statusText: 'Đang giao dịch liên tục',
      badgeClass: 'open',
      badgeColor: '#089981',
    }
  }

  // 14:30 - 14:45 (870 - 885 min): ATC
  if (totalMinutes >= 870 && totalMinutes < 885) {
    return {
      isOpen: true,
      statusText: 'Phiên đóng cửa • Khớp lệnh ATC',
      badgeClass: 'atc',
      badgeColor: '#e3b341',
    }
  }

  // 14:45 - 15:00 (885 - 900 min): Put-through
  if (totalMinutes >= 885 && totalMinutes < 900) {
    return {
      isOpen: false,
      statusText: 'Giao dịch thỏa thuận',
      badgeClass: 'break',
      badgeColor: '#b2b5be',
    }
  }

  // After 15:00 or before 09:00: Closed
  return {
    isOpen: false,
    statusText: 'Thị trường đóng cửa',
    badgeClass: 'closed',
    badgeColor: '#f23645',
  }
}

export default function RealtimeMarketBar({ activeSymbol, activePeriod, latestBar }) {
  const [currentTime, setCurrentTime] = useState(new Date())

  useEffect(() => {
    const timer = setInterval(() => {
      setCurrentTime(new Date())
    }, 1000)
    return () => clearInterval(timer)
  }, [])

  const pad = (n) => String(n).padStart(2, '0')
  const vnNow = new Date(currentTime.getTime() + 7 * 3600000)
  const timeStr = `${pad(vnNow.getUTCHours())}:${pad(vnNow.getUTCMinutes())}:${pad(vnNow.getUTCSeconds())}`
  const dateStr = `${pad(vnNow.getUTCDate())}/${pad(vnNow.getUTCMonth() + 1)}/${vnNow.getUTCFullYear()}`

  const session = getVietnamMarketSession(currentTime)

  // Ensure latestBar belongs to the current activeSymbol to prevent displaying stale/wrong stock numbers
  const isMatchingBar = latestBar && (!latestBar.symbol || latestBar.symbol.toUpperCase() === (activeSymbol || '').toUpperCase())
  const validBar = isMatchingBar ? latestBar : null

  // Format running bar timestamp strictly in UTC+7 (matches '(UTC+7)' badge regardless of user OS timezone)
  let barTimeStr = '--:--:--'
  let barDateStr = '--/--/----'
  if (validBar && validBar.timestamp) {
    const bDate = new Date(Number(validBar.timestamp) + 7 * 3600000)
    barTimeStr = `${pad(bDate.getUTCHours())}:${pad(bDate.getUTCMinutes())}:${pad(bDate.getUTCSeconds())}`
    barDateStr = `${pad(bDate.getUTCDate())}/${pad(bDate.getUTCMonth() + 1)}/${bDate.getUTCFullYear()}`
  }

  const formatPrice = (val) => {
    if (val == null) return '--'
    return formatMarketPrice(val, activeSymbol)
  }

  const refPrice = validBar?.ref_price || validBar?.open || 0
  const priceDiff = validBar && refPrice ? (validBar.change != null ? validBar.change : validBar.close - refPrice) : 0
  const pctDiff = validBar && refPrice ? (validBar.pct_change != null ? validBar.pct_change : (priceDiff / refPrice) * 100) : 0
  const isUp = priceDiff >= 0

  return (
    <div className="tv-realtime-market-bar">
      {/* Left: Market session status & Pulse */}
      <div className="tv-rt-session">
        <span
          className="tv-rt-dot"
          style={{
            backgroundColor: session.badgeColor,
            boxShadow: session.isOpen ? `0 0 8px ${session.badgeColor}` : 'none',
          }}
        />
        <span className="tv-rt-session-text" style={{ color: session.badgeColor }}>
          {session.statusText}
        </span>
      </div>

      <div className="tv-rt-divider" />

      {/* Center Left: Live Bar Timestamp (Giờ phút giây của nến đang chạy) */}
      {validBar && (
        <div className="tv-rt-bar-timestamp" title={`Mốc thời gian của nến ${activeSymbol} (${activePeriod.text})`}>
          <span className="tv-rt-label">Mốc nến:</span>
          <b className="tv-rt-val">{barTimeStr}</b>
          <span className="tv-rt-dim">{barDateStr}</span>
        </div>
      )}

      {validBar && <div className="tv-rt-divider" />}

      {/* Center: Running Price & % */}
      {validBar && (
        <div className="tv-rt-price-box">
          <span className="tv-rt-label">Giá khớp:</span>
          <b className={`tv-rt-price ${isUp ? 'up' : 'down'}`}>
            {formatPrice(validBar.close)}
          </b>
          <span className={`tv-rt-change ${isUp ? 'up' : 'down'}`}>
            {isUp ? '+' : ''}
            {pctDiff.toFixed(2)}%
          </span>
        </div>
      )}

      <div className="tv-rt-divider" />

      {/* Right: Live Market Clock (Giờ, phút, giây hiện tại của thị trường) */}
      <div className="tv-rt-clock" title="Thời gian thực TTCK Việt Nam (UTC+7)">
        <Clock size={13} className="tv-rt-clock-icon" />
        <b className="tv-rt-clock-time">{timeStr}</b>
        <span className="tv-rt-dim">(UTC+7)</span>
      </div>

      <div className="tv-rt-divider" />

      {/* Data Source Badge */}
      <div className="tv-rt-source" title="Dữ liệu giá khớp lệnh trực tiếp từ VNDIRECT DChart">
        <Radio size={11} color="#089981" />
        <span>VNDIRECT Live</span>
      </div>
    </div>
  )
}
