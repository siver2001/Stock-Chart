import { useEffect, useState } from 'react'

function readViewport() {
  if (typeof window === 'undefined') {
    return {
      width: 1440,
      height: 900,
      isMobile: false,
      isLandscapePhone: false,
      isStandalone: false,
      isIOS: false,
    }
  }
  const width = window.innerWidth
  const height = window.innerHeight
  const isLandscapePhone = height <= 500 && width > height && width <= 960
  const isMobile = width < 768 || isLandscapePhone
  const isStandalone =
    window.matchMedia?.('(display-mode: standalone)')?.matches ||
    window.navigator?.standalone === true
  const ua = window.navigator?.userAgent || ''
  const isIOS = /iPhone|iPad|iPod/i.test(ua)
  return { width, height, isMobile, isLandscapePhone, isStandalone, isIOS }
}

export function useMobileViewport() {
  const [vp, setVp] = useState(readViewport)

  useEffect(() => {
    let rafId = null
    const handleResize = () => {
      if (rafId) cancelAnimationFrame(rafId)
      rafId = requestAnimationFrame(() => {
        setVp(readViewport())
      })
    }
    window.addEventListener('resize', handleResize)
    window.addEventListener('orientationchange', handleResize)
    return () => {
      if (rafId) cancelAnimationFrame(rafId)
      window.removeEventListener('resize', handleResize)
      window.removeEventListener('orientationchange', handleResize)
    }
  }, [])

  useEffect(() => {
    document.body.classList.toggle('is-mobile-app', vp.isMobile)
    document.body.classList.toggle('is-mobile-landscape', vp.isLandscapePhone)
    document.body.classList.toggle('is-ios-standalone', vp.isIOS && vp.isStandalone)
    return () => {
      document.body.classList.remove('is-mobile-app')
      document.body.classList.remove('is-mobile-landscape')
      document.body.classList.remove('is-ios-standalone')
    }
  }, [vp.isMobile, vp.isLandscapePhone, vp.isIOS, vp.isStandalone])

  return vp
}
