import React from 'react'
import ReactDOM from 'react-dom/client'
import '@klinecharts/pro/dist/klinecharts-pro.css'
import './index.css'
import './mobile.css'
import './tailwind.css'
import App from './App.jsx'

// Register lightweight PWA Service Worker (production only, safe network-first for API)
if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(() => {})
  })
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
)
