import { useState, useEffect, useCallback, useRef } from 'react'

/* global __APP_BUILD_ID__, __APP_BUILT_AT__ */
const CURRENT_BUILD_ID = typeof __APP_BUILD_ID__ !== 'undefined' ? __APP_BUILD_ID__ : 'dev'
const CURRENT_BUILT_AT = typeof __APP_BUILT_AT__ !== 'undefined' ? __APP_BUILT_AT__ : ''

/**
 * Dual-layer Over-The-Air (OTA) PWA Update detector for iOS Safari & Android WebAPK:
 * 1. Polls `/version.json?t=<now>` (cache: no-store) on startup, resume from background, and periodically.
 * 2. Listens to Service Worker `updatefound` / `waiting` state.
 * 3. 1-tap `applyUpdate()` clears old static Cache Storage (keeping 100% of localStorage & IndexedDB user data)
 *    and reloads cleanly into the latest deployed Vercel version — zero reinstall required!
 */
export function useAppUpdater() {
  const [hasUpdate, setHasUpdate] = useState(false)
  const [latestBuildId, setLatestBuildId] = useState('')
  const [isChecking, setIsChecking] = useState(false)
  const [isUpdating, setIsUpdating] = useState(false)
  const [dismissed, setDismissed] = useState(false)
  const [checkMessage, setCheckMessage] = useState('')
  const lastCheckAtRef = useRef(0)

  const checkForUpdate = useCallback(async (manual = false) => {
    if (typeof window === 'undefined') return false
    // Dev mode has no emitted version.json unless mocked
    const now = Date.now()
    if (!manual && now - lastCheckAtRef.current < 15000) return false
    lastCheckAtRef.current = now

    if (manual) {
      setIsChecking(true)
      setCheckMessage('')
    }

    let foundNew = false
    try {
      // 1. Trigger SW background update check if registered
      if ('serviceWorker' in navigator) {
        const reg = await navigator.serviceWorker.getRegistration().catch(() => null)
        if (reg) {
          if (reg.waiting) foundNew = true
          reg.update().catch(() => {})
        }
      }

      // 2. Compare live deployed /version.json against running bundle's __APP_BUILD_ID__
      const resp = await fetch(`/version.json?t=${Date.now()}`, {
        cache: 'no-store',
        headers: { 'Cache-Control': 'no-cache' },
      })
      if (resp.ok) {
        const ct = resp.headers.get('content-type') || ''
        if (ct.includes('json')) {
          const data = await resp.json()
          const remoteId = String(data?.buildId || '').trim()
          if (remoteId && CURRENT_BUILD_ID !== 'dev' && remoteId !== CURRENT_BUILD_ID) {
            foundNew = true
            setLatestBuildId(remoteId)
          } else if (remoteId && CURRENT_BUILD_ID === 'dev' && remoteId !== 'dev') {
            // Allow testing in preview/mock environments
            setLatestBuildId(remoteId)
          }
        }
      }
    } catch {
      if (manual) {
        setCheckMessage('Không thể kiểm tra lúc này (kiểm tra kết nối mạng).')
      }
    } finally {
      if (manual) setIsChecking(false)
    }

    if (foundNew) {
      setHasUpdate(true)
      setDismissed(false)
      if (manual) setCheckMessage('Đã phát hiện phiên bản mới!')
    } else if (manual) {
      setCheckMessage('Bạn đang dùng phiên bản mới nhất ✓')
    }

    return foundNew
  }, [])

  useEffect(() => {
    // 1. Check shortly after initial load (keep startup 100% prioritized)
    const initTimer = setTimeout(() => {
      checkForUpdate(false)
    }, 3500)

    // 2. Check every time installed PWA returns from background (critical for iOS & Android!)
    const onVisChange = () => {
      if (document.visibilityState === 'visible') {
        checkForUpdate(false)
      }
    }
    const onFocus = () => checkForUpdate(false)
    document.addEventListener('visibilitychange', onVisChange)
    window.addEventListener('focus', onFocus)

    // 3. Periodic check every 8 minutes while app stays open
    const intervalId = setInterval(() => {
      if (document.visibilityState === 'visible') {
        checkForUpdate(false)
      }
    }, 8 * 60 * 1000)

    // 4. Listen for SW waiting/updatefound events
    let swReg = null
    const onUpdateFound = () => {
      const installing = swReg?.installing
      if (!installing) return
      installing.addEventListener('statechange', () => {
        if (installing.state === 'installed' && navigator.serviceWorker.controller) {
          setHasUpdate(true)
          setDismissed(false)
        }
      })
    }

    if ('serviceWorker' in navigator) {
      navigator.serviceWorker
        .getRegistration()
        .then((reg) => {
          if (!reg) return
          swReg = reg
          if (reg.waiting && navigator.serviceWorker.controller) {
            setHasUpdate(true)
          }
          reg.addEventListener('updatefound', onUpdateFound)
        })
        .catch(() => {})
    }

    return () => {
      clearTimeout(initTimer)
      clearInterval(intervalId)
      document.removeEventListener('visibilitychange', onVisChange)
      window.removeEventListener('focus', onFocus)
      if (swReg) {
        try {
          swReg.removeEventListener('updatefound', onUpdateFound)
        } catch {}
      }
    }
  }, [checkForUpdate])

  const applyUpdate = useCallback(async () => {
    setIsUpdating(true)
    try {
      // 1. Activate any waiting Service Worker immediately
      if ('serviceWorker' in navigator) {
        const reg = await navigator.serviceWorker.getRegistration().catch(() => null)
        if (reg?.waiting) {
          reg.waiting.postMessage({ type: 'SKIP_WAITING' })
        }
        await reg?.update?.().catch(() => {})
      }

      // 2. Clear static asset caches ONLY (100% preserves localStorage & IndexedDB user data!)
      if ('caches' in window) {
        const keys = await caches.keys().catch(() => [])
        await Promise.all(keys.map((k) => caches.delete(k).catch(() => {})))
      }
    } catch {}

    // 3. Clean reload into the fresh Vercel build
    window.location.reload()
  }, [])

  const dismissUpdate = useCallback(() => {
    setDismissed(true)
  }, [])

  return {
    hasUpdate,
    showBanner: hasUpdate && !dismissed,
    currentBuildId: CURRENT_BUILD_ID,
    currentBuiltAt: CURRENT_BUILT_AT,
    latestBuildId,
    isChecking,
    isUpdating,
    checkMessage,
    checkForUpdate,
    applyUpdate,
    dismissUpdate,
  }
}
