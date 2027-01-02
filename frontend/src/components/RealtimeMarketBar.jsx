import React, { useState, useEffect } from 'react'
import { Clock, Radio } from 'lucide-react'
import { formatMarketPrice, isGlobalSymbol, isCryptoSymbol, isForexSymbol, getSymbolMeta } from '../utils/marketMeta'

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

export function getMarketSessionForSymbol(symbol, date = new Date()) {
  const s = String(symbol || '').trim().toUpperCase()
  if (!isGlobalSymbol(s)) {
    return {
      ...getVietnamMarketSession(date),
      sourceText: 'VNDIRECT Live',
      sourceTitle: 'Dữ liệu giá khớp lệnh trực tiếp từ VNDIRECT DChart',
    }
  }
  const meta = getSymbolMeta(s)
  if (isCryptoSymbol(s)) {
    const isBinanceFut =
      s.startsWith('BINANCEF:') ||
      s.startsWith('BINANCE_FUTURES:') ||
      s.startsWith('BINANCEPERP:') ||
      ((!s.includes(':') || s.startsWith('BINANCE:') || s.startsWith('CRYPTO:')) && /(\.P|-?PERP)$/i.test(s))
    const srcText = isBinanceFut
      ? 'Binance Futures Live'
      : s.startsWith('EXNESS:')
      ? 'Exness Crypto CFD'
      : s.startsWith('COINBASE:')
      ? 'Coinbase Spot'
      : s.startsWith('BYBIT:')
      ? 'Bybit'
      : s.startsWith('OKX:')
      ? 'OKX'
      : 'Binance Spot Live'
    return {
      isOpen: true,
      statusText: 'Crypto 24/7 • Đang giao dịch',
      badgeClass: 'open',
      badgeColor: '#089981',
      sourceText: srcText,
      sourceTitle: `Dữ liệu tiền điện tử thời gian thực (${srcText})`,
    }
  }
  const utcDay = date.getUTCDay()
  const utcHour = date.getUTCHours()
  if (isForexSymbol(s) || meta.category === 'futures') {
    const isWeekendClosed =
      utcDay === 6 || (utcDay === 5 && utcHour >= 22) || (utcDay === 0 && utcHour < 22)
    const isMetalSpot = s === 'XAUUSD' || s === 'XAGUSD' || s === 'EXNESS:XAUUSD' || s === 'EXNESS:XAGUSD'
    const isExness = s.startsWith('EXNESS:')
    const srcText = isExness
      ? 'Exness MT5 / Spot'
      : isMetalSpot
      ? 'Spot / GC=F'
      : 'Global Live'
    const srcTitle = isExness
      ? 'Ưu tiên giá & nến Exness MT5 EA (cập nhật theo nhịp EA); tự chuyển Spot/COMEX nếu EA tạm nghỉ'
      : isMetalSpot
      ? 'Watchlist hiển thị giá Spot thật (gold-api); nến lịch sử dùng COMEX Futures GC=F/SI=F (có thể lệch basis)'
      : 'Dữ liệu ngoại hối & hàng hóa quốc tế thời gian thực'
    return {
      isOpen: !isWeekendClosed,
      statusText: isWeekendClosed ? 'Forex/Hàng hóa nghỉ cuối tuần' : 'Forex/Hàng hóa 24/5',
      badgeClass: isWeekendClosed ? 'closed' : 'open',
      badgeColor: isWeekendClosed ? '#f23645' : '#089981',
      sourceText: srcText,
      sourceTitle: srcTitle,
    }
  }
  // US & Global equities: compute approximate ET (UTC-5 standard / UTC-4 DST via Intl)
  let etDay = utcDay
  let etMins = utcHour * 60 + date.getUTCMinutes() - 5 * 60
  try {
    const parts = new Intl.DateTimeFormat('en-US', {
      timeZone: 'America/New_York',
      weekday: 'short',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).formatToParts(date)
    const wd = parts.find((p) => p.type === 'weekday')?.value
    const hh = Number(parts.find((p) => p.type === 'hour')?.value || 0)
    const mm = Number(parts.find((p) => p.type === 'minute')?.value || 0)
    etMins = (hh === 24 ? 0 : hh) * 60 + mm
    etDay = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(wd)
  } catch {}
  const isWeekday = etDay >= 1 && etDay <= 5
  const isRegular = isWeekday && etMins >= 570 && etMins < 960 // 09:30 - 16:00 ET
  const isExt = isWeekday && ((etMins >= 240 && etMins < 570) || (etMins >= 960 && etMins < 1200))
  return {
    isOpen: isRegular || isExt,
    statusText: isRegular
      ? `Phiên Mỹ • Đang mở cửa (${meta.exchange})`
      : isExt
      ? `Phiên Mỹ • Ngoài giờ (Pre/After)`
      : `Thị trường quốc tế đóng cửa (${meta.exchange})`,
    badgeClass: isRegular ? 'open' : isExt ? 'ato' : 'closed',
    badgeColor: isRegular ? '#089981' : isExt ? '#e3b341' : '#f23645',
    sourceText: s.startsWith('EXNESS:') ? 'Exness / Market Live' : 'Global Live',
    sourceTitle: `Dữ liệu cổ phiếu/chỉ số quốc tế (${meta.exchange})`,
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

  const session = getMarketSessionForSymbol(activeSymbol, currentTime)

  // Ensure latestBar belongs to the current activeSymbol to prevent displaying stale/wrong stock numbers
  const isMatchingBar = latestBar && (!latestBar.symbol || latestBar.symbol.toUpperCase() === (activeSymbol || '').toUpperCase())
  const validBar = isMatchingBar ? latestBar : null
  const isReplayBar = Boolean(validBar?.isReplay)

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
            backgroundColor: isReplayBar ? '#2962ff' : session.badgeColor,
            boxShadow: isReplayBar
              ? '0 0 8px #2962ff'
              : session.isOpen
              ? `0 0 8px ${session.badgeColor}`
              : 'none',
          }}
        />
        <span
          className="tv-rt-session-text"
          style={{ color: isReplayBar ? '#3b82f6' : session.badgeColor }}
        >
          {isReplayBar ? 'Đang xem lại lịch sử (Bar Replay)' : session.statusText}
        </span>
      </div>

      <div className="tv-rt-divider" />

      {/* Center Left: Live Bar Timestamp (Giờ phút giây của nến đang chạy) */}
      {validBar && (
        <div className="tv-rt-bar-timestamp" title={`Mốc thời gian của nến ${activeSymbol} (${activePeriod?.text || '1D'})`}>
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

      {/* Right: Live Market Clock (Giờ, phút, giây hiện tại theo UTC+7) */}
      <div className="tv-rt-clock" title="Thời gian thực theo giờ Việt Nam (UTC+7)">
        <Clock size={13} className="tv-rt-clock-icon" />
        <b className="tv-rt-clock-time">{timeStr}</b>
        <span className="tv-rt-dim">(UTC+7)</span>
      </div>

      <div className="tv-rt-divider" />

      {/* Data Source Badge */}
      <div className="tv-rt-source" title={session.sourceTitle}>
        <Radio size={11} color={isReplayBar ? '#2962ff' : '#089981'} />
        <span>{isReplayBar ? 'Replay Mode' : session.sourceText}</span>
      </div>
    </div>
  )
}
