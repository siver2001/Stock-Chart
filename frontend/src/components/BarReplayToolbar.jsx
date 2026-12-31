import React from 'react'
import { Play, Pause, SkipForward, SkipBack, X, RotateCcw, TrendingUp, TrendingDown } from 'lucide-react'
import { formatMarketPrice } from '../utils/marketMeta'

export default function BarReplayToolbar({
  symbol,
  currentIndex,
  totalBars,
  currentBar,
  isPlaying,
  speedMs,
  onTogglePlay,
  onStepForward,
  onStepBack,
  onSeekIndex,
  onChangeSpeed,
  onExit,
  paperPos,
  paperRealizedPct,
  onPaperBuy,
  onPaperSell,
}) {
  if (!totalBars || totalBars < 2) return null

  const dateLabel = currentBar?.timestamp
    ? new Date(currentBar.timestamp).toLocaleDateString('vi-VN')
    : '--'
  const closePrice = currentBar?.close ?? 0
  const unrealizedPct =
    paperPos && paperPos.entryPrice > 0
      ? ((closePrice - paperPos.entryPrice) / paperPos.entryPrice) * 100
      : 0

  return (
    <div className="tv-replay-bar">
      <div className="tv-replay-badge">
        <RotateCcw size={13} />
        <span>BAR REPLAY</span>
      </div>

      <div className="tv-replay-controls">
        <button type="button" className="tv-replay-btn" onClick={onStepBack} title="Lùi 5 nến">
          <SkipBack size={13} />
        </button>
        <button
          type="button"
          className={`tv-replay-btn primary ${isPlaying ? 'playing' : ''}`}
          onClick={onTogglePlay}
          title={isPlaying ? 'Tạm dừng' : 'Chạy tự động'}
        >
          {isPlaying ? <Pause size={14} /> : <Play size={14} />}
        </button>
        <button type="button" className="tv-replay-btn" onClick={onStepForward} title="Tiến 1 nến">
          <SkipForward size={13} />
        </button>

        <select
          className="tv-replay-speed"
          value={speedMs}
          onChange={(e) => onChangeSpeed(Number(e.target.value))}
          title="Tốc độ chạy nến"
        >
          <option value={1200}>0.5x</option>
          <option value={650}>1x</option>
          <option value={320}>2x</option>
          <option value={140}>5x</option>
        </select>

        <input
          type="range"
          className="tv-replay-slider"
          min={Math.min(20, Math.max(0, totalBars - 1))}
          max={totalBars - 1}
          value={currentIndex}
          onChange={(e) => onSeekIndex(Number(e.target.value))}
        />
        <span className="tv-replay-meta">
          {dateLabel} · {currentIndex + 1}/{totalBars}
        </span>
      </div>

      <div className="tv-replay-divider" />

      {/* Built-in Paper Trade Practice */}
      <div className="tv-replay-paper">
        {!paperPos ? (
          <button type="button" className="tv-replay-buy" onClick={onPaperBuy} title="Đặt lệnh Mua giả lập tại giá đóng cửa nến hiện tại">
            <TrendingUp size={12} /> Mua ({formatMarketPrice(closePrice, symbol)})
          </button>
        ) : (
          <button type="button" className="tv-replay-sell" onClick={onPaperSell} title="Đóng lệnh giả lập">
            <TrendingDown size={12} /> Bán ({unrealizedPct >= 0 ? '+' : ''}{unrealizedPct.toFixed(2)}%)
          </button>
        )}
        <span className={`tv-replay-pnl ${paperRealizedPct >= 0 ? 'pos' : 'neg'}`} title="Tổng % lãi/lỗ các lệnh đã chốt trong phiên Replay">
          Tổng: {paperRealizedPct >= 0 ? '+' : ''}{paperRealizedPct.toFixed(2)}%
        </span>
      </div>

      <button type="button" className="tv-replay-close" onClick={onExit} title="Thoát chế độ Bar Replay">
        <X size={14} />
      </button>
    </div>
  )
}
