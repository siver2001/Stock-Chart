/**
 * Price & % Change Alerts Engine with Web Audio chime + Browser Notification support.
 */

const ALERTS_STORAGE_KEY = 'vn_stock_price_alerts_v1'

export function loadAlerts() {
  try {
    const raw = localStorage.getItem(ALERTS_STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

export function saveAlerts(alerts) {
  try {
    localStorage.setItem(ALERTS_STORAGE_KEY, JSON.stringify(alerts || []))
  } catch {}
}

let _sharedAudioCtx = null

export function playAlertChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext
    if (!AudioCtx) return
    if (!_sharedAudioCtx || _sharedAudioCtx.state === 'closed') {
      _sharedAudioCtx = new AudioCtx()
    }
    const ctx = _sharedAudioCtx
    if (ctx.state === 'suspended') {
      ctx.resume?.().catch(() => {})
    }
    const now = ctx.currentTime
    ;[880, 1174.66].forEach((freq, i) => {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = 'sine'
      osc.frequency.setValueAtTime(freq, now + i * 0.14)
      gain.gain.setValueAtTime(0.001, now + i * 0.14)
      gain.gain.exponentialRampToValueAtTime(0.18, now + i * 0.14 + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.001, now + i * 0.14 + 0.28)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start(now + i * 0.14)
      osc.stop(now + i * 0.14 + 0.3)
    })
  } catch {}
}

export function sendDesktopNotification(title, body) {
  try {
    if (typeof Notification === 'undefined') return
    if (Notification.permission === 'granted') {
      new Notification(title, { body })
    }
  } catch {}
}

export function evaluateAlertsAgainstQuotes(alerts = [], quotesMap = {}) {
  const triggered = []
  let changed = false

  const nextAlerts = alerts.map((a) => {
    if (!a.active || a.triggeredAt) return a
    const sym = String(a.symbol || '').toUpperCase()
    const q = quotesMap[sym]
    if (!q || q.close == null) return a

    const price = Number(q.close)
    const pct = Number(q.pct_change || 0)
    const target = Number(a.value)
    if (!Number.isFinite(price) || !Number.isFinite(target)) return a

    let hit = false
    if (a.condition === 'price_above' && price >= target) hit = true
    if (a.condition === 'price_below' && price <= target) hit = true
    if (a.condition === 'pct_above' && pct >= target) hit = true
    if (a.condition === 'pct_below' && pct <= target) hit = true

    if (hit) {
      changed = true
      const hitObj = {
        ...a,
        active: false,
        triggeredAt: new Date().toISOString(),
        triggeredPrice: price,
      }
      triggered.push(hitObj)
      return hitObj
    }
    return a
  })

  return { triggered, nextAlerts, changed }
}
