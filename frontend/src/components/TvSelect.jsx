import React, { useState, useRef, useEffect } from 'react'
import { ChevronDown, Check, Clock } from 'lucide-react'

/**
 * Custom TradingView-style Dark/Light Dropdown Select.
 * Eliminates Windows Chrome native <select> white-background / invisible-text glitches.
 */
export function TvSelect({
  value,
  options = [],
  onChange,
  prefix = '',
  primary = false,
  align = 'left',
  title = '',
  className = '',
}) {
  const [open, setOpen] = useState(false)
  const wrapRef = useRef(null)

  useEffect(() => {
    if (!open) return
    const onDocClick = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false)
      }
    }
    const onKey = (e) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDocClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const selectedObj = options.find((o) => String(o.value) === String(value)) || options[0]

  return (
    <div ref={wrapRef} className={`tv-csel-wrap ${className}`}>
      <button
        type="button"
        className={`tv-csel-trigger ${primary ? 'primary' : ''} ${open ? 'open' : ''}`}
        onClick={() => setOpen((v) => !v)}
        title={title}
      >
        <span className="tv-csel-val">
          {prefix ? <span className="tv-csel-prefix">{prefix}</span> : null}
          <span>{selectedObj?.label ?? value}</span>
        </span>
        <ChevronDown size={13} className={`tv-csel-chev ${open ? 'rot' : ''}`} />
      </button>

      {open && (
        <div className={`tv-csel-menu align-${align}`}>
          {options.map((opt) => {
            const isActive = String(opt.value) === String(value)
            return (
              <button
                key={String(opt.value)}
                type="button"
                className={`tv-csel-item ${isActive ? 'active' : ''}`}
                onClick={() => {
                  onChange?.(opt.value)
                  setOpen(false)
                }}
              >
                <span>{opt.label}</span>
                {isActive && <Check size={13} className="tv-csel-chk" />}
              </button>
            )
          })}
        </div>
      )}
    </div>
  )
}

/**
 * Custom TradingView-style Grouped Timeframe Grid Popover.
 * Clean 3-section grid (Minutes / Hours / Daily-Weekly-Monthly) with crisp contrast.
 */
export function TvTimeframePicker({
  value,
  groups = [],
  onChange,
  title = 'Chọn khung thời gian',
}) {
  const [open, setOpen] = useState(false)
  const wrapRef = useRef(null)

  useEffect(() => {
    if (!open) return
    const onDocClick = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) {
        setOpen(false)
      }
    }
    const onKey = (e) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDocClick)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  return (
    <div ref={wrapRef} className="tv-csel-wrap">
      <button
        type="button"
        className={`tv-csel-trigger primary ${open ? 'open' : ''}`}
        onClick={() => setOpen((v) => !v)}
        title={title}
      >
        <Clock size={12} style={{ color: '#60a5fa', flexShrink: 0 }} />
        <span className="tv-csel-val">
          <span className="tv-csel-prefix">Khung</span>
          <strong>{value}</strong>
        </span>
        <ChevronDown size={13} className={`tv-csel-chev ${open ? 'rot' : ''}`} />
      </button>

      {open && (
        <div className="tv-csel-menu tv-tf-grid-menu align-left">
          {groups.map((grp) => (
            <div key={grp.label} className="tv-tf-group">
              <div className="tv-tf-group-lbl">{grp.label}</div>
              <div className="tv-tf-btn-grid">
                {grp.items.map((iv) => {
                  const isActive = iv === value
                  return (
                    <button
                      key={iv}
                      type="button"
                      className={`tv-tf-grid-btn ${isActive ? 'active' : ''}`}
                      onClick={() => {
                        onChange?.(iv)
                        setOpen(false)
                      }}
                    >
                      {iv}
                    </button>
                  )
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
