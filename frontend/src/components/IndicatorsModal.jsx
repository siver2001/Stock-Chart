import React, { useState, useEffect } from 'react'
import { Search, X, Check, Star, Sparkles, Activity, BarChart2 } from 'lucide-react'

import { AVAILABLE_INDICATORS } from '../data/indicatorsCatalog'
import { makeBackdropCloseProps } from '../utils/modalBackdrop'
export { AVAILABLE_INDICATORS }

export default function IndicatorsModal({ isOpen, onClose, activeIndicators, onToggleIndicator }) {
  const [search, setSearch] = useState('')
  const [activeCategory, setActiveCategory] = useState('ALL')

  useEffect(() => {
    if (!isOpen) return undefined
    const onKey = (e) => {
      if (e.key === 'Escape') onClose?.()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isOpen, onClose])

  if (!isOpen) return null

  const filtered = AVAILABLE_INDICATORS.filter((ind) => {
    const matchesCategory =
      activeCategory === 'ALL' ||
      (activeCategory === 'OVERLAY' && ind.isOverlay) ||
      (activeCategory === 'CUSTOM_VN' && ind.category === 'CUSTOM_VN') ||
      (activeCategory === 'SUB_PANE' && !ind.isOverlay) ||
      (activeCategory === 'TREND' && ind.category === 'TREND') ||
      (activeCategory === 'MOMENTUM' && (ind.category === 'MOMENTUM' || ind.category === 'VOLUME'))

    const q = search.trim().toLowerCase()
    const matchesSearch =
      !q ||
      ind.name.toLowerCase().includes(q) ||
      ind.title.toLowerCase().includes(q) ||
      (ind.author || '').toLowerCase().includes(q) ||
      ind.description.toLowerCase().includes(q) ||
      ind.tags.some((t) => t.toLowerCase().includes(q))

    return matchesCategory && matchesSearch
  })

  return (
    <div className="tv-modal-backdrop" {...makeBackdropCloseProps(onClose)}>
      <div className="tv-modal-box tv-indicators-modal" onClick={(e) => e.stopPropagation()}>
        <div className="tv-modal-header">
          <div className="tv-modal-title">
            <Sparkles size={18} color="#58a6ff" />
            <span>Bảng chỉ báo, Số liệu &amp; Chiến lược (Indicators)</span>
          </div>
          <button type="button" className="tv-modal-close-btn" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <div className="tv-indicators-search-bar">
          <Search size={16} className="tv-search-icon" />
          <input
            type="text"
            placeholder="Tìm chỉ báo hoặc tác giả (VD: LazyBear, Everget, UT Bot, Hull, QQE, Connors RSI)..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="tv-indicators-search-input"
            autoFocus
          />
          {search && (
            <button type="button" className="tv-icon-btn" onClick={() => setSearch('')}>
              <X size={14} />
            </button>
          )}
        </div>

        <div className="tv-indicators-body">
          <div className="tv-indicators-sidebar">
            {[
              { id: 'ALL', label: `Tất cả (${AVAILABLE_INDICATORS.length})`, icon: <Star size={14} /> },
              { id: 'OVERLAY', label: `Trên nến (${AVAILABLE_INDICATORS.filter((i) => i.isOverlay).length})`, icon: <Activity size={14} color="#58a6ff" /> },
              { id: 'SUB_PANE', label: `Chỉ báo phụ (${AVAILABLE_INDICATORS.filter((i) => !i.isOverlay).length})`, icon: <BarChart2 size={14} color="#38bdf8" /> },
              { id: 'CUSTOM_VN', label: 'Chỉ báo Custom VN', icon: <Sparkles size={14} color="#f1e05a" /> },
              { id: 'TREND', label: 'Xu hướng & Biến động', icon: <Activity size={14} /> },
              { id: 'MOMENTUM', label: 'Động lượng & Volume', icon: <BarChart2 size={14} /> },
            ].map((cat) => (
              <button
                type="button"
                key={cat.id}
                className={`tv-cat-btn ${activeCategory === cat.id ? 'active' : ''}`}
                onClick={() => setActiveCategory(cat.id)}
              >
                {cat.icon}
                <span>{cat.label}</span>
              </button>
            ))}
          </div>

          <div className="tv-indicators-list">
            {filtered.length === 0 && (
              <div className="tv-list-empty">Không tìm thấy chỉ báo phù hợp</div>
            )}
            {filtered.map((ind) => {
              const isActive = activeIndicators.some((ai) => ai.name === ind.name)
              const isCustom = ind.category === 'CUSTOM_VN'
              return (
                <div key={ind.name} className={`tv-ind-card ${isActive ? 'is-active' : ''}`}>
                  <div className="tv-ind-card-info">
                    <div className="tv-ind-card-title-row">
                      <span className="tv-ind-name">{ind.title}</span>
                      <span className="tv-ind-code">({ind.name})</span>
                      {isCustom && <span className="tv-tag-custom-vn">VN Custom</span>}
                      {ind.isOverlay ? (
                        <span className="tv-tag-overlay">Trên nến</span>
                      ) : (
                        <span className="tv-tag-subpane">Khung phụ</span>
                      )}
                    </div>
                    <div className="tv-ind-desc">{ind.description}</div>
                    <div className="tv-ind-meta-row">
                      <span className="tv-ind-author">
                        Tác giả: <b>{ind.author}</b>
                      </span>
                      <div className="tv-ind-tags">
                        {ind.tags.map((tag) => (
                          <span key={tag} className="tv-mini-tag">
                            {tag}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>
                  <div className="tv-ind-card-action">
                    {isActive ? (
                      <button
                        type="button"
                        className="tv-btn-remove-ind"
                        onClick={() => onToggleIndicator(ind.name)}
                        title="Tắt chỉ báo này"
                      >
                        <Check size={14} />
                        Đang bật • Tắt
                      </button>
                    ) : (
                      <button
                        type="button"
                        className="tv-btn-add-ind"
                        onClick={() => onToggleIndicator(ind.name)}
                        title="Thêm chỉ báo vào biểu đồ"
                      >
                        + Thêm vào biểu đồ
                      </button>
                    )}
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>
    </div>
  )
}
