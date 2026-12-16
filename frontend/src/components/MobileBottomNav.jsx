import React from 'react'
import { List, CandlestickChart, Radar, BarChart3, Menu } from 'lucide-react'

const TABS = [
  { id: 'watchlist', label: 'Danh sách', Icon: List },
  { id: 'chart', label: 'Biểu đồ', Icon: CandlestickChart },
  { id: 'screener', label: 'Bộ lọc', Icon: Radar },
  { id: 'backtest', label: 'Backtest', Icon: BarChart3 },
  { id: 'more', label: 'Thêm', Icon: Menu },
]

export default function MobileBottomNav({
  activeTab,
  onSelectTab,
  alertsCount = 0,
  watchlistCount = 0,
  hasUpdate = false,
}) {
  return (
    <nav className="tv-mob-bottom-nav" aria-label="Điều hướng ứng dụng">
      {TABS.map(({ id, label, Icon }) => {
        const active = activeTab === id
        const badge =
          id === 'more' && alertsCount > 0
            ? alertsCount
            : id === 'watchlist' && watchlistCount > 0
            ? null
            : null
        const showUpdateDot = id === 'more' && hasUpdate && badge == null
        return (
          <button
            key={id}
            type="button"
            className={`tv-mob-nav-btn ${active ? 'active' : ''}`}
            onClick={() => onSelectTab(id)}
          >
            <span className="tv-mob-nav-icon">
              <Icon size={20} strokeWidth={active ? 2.2 : 1.8} />
              {badge != null && <span className="tv-mob-nav-badge">{badge}</span>}
              {showUpdateDot && <span className="tv-mob-nav-update-dot" />}
            </span>
            <span className="tv-mob-nav-lbl">{label}</span>
          </button>
        )
      })}
    </nav>
  )
}
