import axios from 'axios'

const rawApiUrl = (import.meta.env.VITE_API_URL || '').trim()
const resolvedBaseUrl = rawApiUrl
  ? (rawApiUrl.endsWith('/api') ? rawApiUrl : `${rawApiUrl.replace(/\/+$/, '')}/api`)
  : '/api'

const BOT_TOKEN_STORAGE_KEY = 'vn_stock_bot_session_token_v1'

export function getBotToken() {
  try {
    return sessionStorage.getItem(BOT_TOKEN_STORAGE_KEY) || ''
  } catch {
    return ''
  }
}

export function setBotToken(token) {
  try {
    if (token) {
      sessionStorage.setItem(BOT_TOKEN_STORAGE_KEY, token)
    } else {
      sessionStorage.removeItem(BOT_TOKEN_STORAGE_KEY)
    }
  } catch {
    // ignore storage errors
  }
}

const botHttp = axios.create({
  baseURL: `${resolvedBaseUrl}/bot`,
  timeout: 45000,
})

botHttp.interceptors.request.use((config) => {
  const tok = getBotToken()
  if (tok) {
    config.headers = config.headers || {}
    config.headers.Authorization = `Bearer ${tok}`
  }
  return config
})

export function extractApiError(err, fallback = 'Đã xảy ra lỗi kết nối máy chủ Bot.') {
  if (err?.response?.data?.detail) {
    return String(err.response.data.detail)
  }
  if (err?.message) return String(err.message)
  return fallback
}

// Auth & Security
export const botGetAuthStatus = async () => (await botHttp.get('/auth/status')).data
export const botRegister = async (payload) => (await botHttp.post('/auth/register', payload)).data
export const botLogin = async (payload) => (await botHttp.post('/auth/login', payload)).data
export const botGetMe = async () => (await botHttp.get('/auth/me')).data
export const botSetupTotp = async () => (await botHttp.post('/auth/totp/setup')).data
export const botEnableTotp = async (code) => (await botHttp.post('/auth/totp/enable', { code })).data
export const botSetPin = async (current_password, new_pin) =>
  (await botHttp.post('/auth/pin', { current_password, new_pin })).data
export const botForgotPassword = async (email, channel = 'gmail') =>
  (await botHttp.post('/auth/forgot-password', { email, channel })).data
export const botResetPassword = async (payload) =>
  (await botHttp.post('/auth/reset-password', payload)).data
export const botChangePassword = async (current_password, new_password) =>
  (await botHttp.post('/auth/change-password', { current_password, new_password })).data
export const botListSessions = async () => (await botHttp.get('/auth/sessions')).data
export const botLogout = async () => (await botHttp.post('/auth/logout')).data
export const botLogoutAll = async () => (await botHttp.post('/auth/logout-all')).data

// Multi-Account & Encrypted Vault
export const botListAccounts = async () => (await botHttp.get('/accounts')).data
export const botCreateAccount = async (payload) => (await botHttp.post('/accounts', payload)).data
export const botUpdateAccount = async (id, payload) => (await botHttp.patch(`/accounts/${id}`, payload)).data
export const botDeleteAccount = async (id, confirm_code = '') =>
  (await botHttp.delete(`/accounts/${id}`, { params: confirm_code ? { confirm_code } : {} })).data
export const botSaveCredentials = async (id, payload) =>
  (await botHttp.post(`/accounts/${id}/credentials`, payload)).data
export const botDeleteCredentials = async (id, confirm_code = '') =>
  (await botHttp.delete(`/accounts/${id}/credentials`, { params: confirm_code ? { confirm_code } : {} })).data
export const botListSavedKeys = async () => (await botHttp.get('/saved-keys')).data
export const botReuseSavedKey = async (id, payload) =>
  (await botHttp.post(`/accounts/${id}/credentials/reuse`, payload)).data
export const botDeleteSavedKey = async (savedKeyId, confirm_code = '') =>
  (await botHttp.post(`/saved-keys/${savedKeyId}/delete`, { confirm_code: confirm_code || null })).data
export const botToggleLock = async (id, confirm_code = '') =>
  (await botHttp.post(`/accounts/${id}/toggle-lock`, confirm_code ? { confirm_code } : {})).data

// Overview, Execution, Positions, Orders, Signals & Audit
export const botGetOverview = async () => (await botHttp.get('/overview')).data
export const botRunCycle = async (accountId = null) =>
  (await botHttp.post('/run-cycle', null, { params: accountId ? { account_id: accountId } : {}, timeout: 115000 })).data
export const botListPositions = async (status = 'OPEN', accountId = null) =>
  (await botHttp.get('/positions', { params: { status, ...(accountId ? { account_id: accountId } : {}) } })).data
export const botClosePosition = async (positionId, confirm_code = '') =>
  (await botHttp.post(`/positions/${positionId}/close`, null, { params: confirm_code ? { confirm_code } : {} })).data
export const botPanicClose = async (payload) => (await botHttp.post('/panic-close', payload)).data
export const botListOrders = async (accountId = null, limit = 100) =>
  (await botHttp.get('/orders', { params: { limit, ...(accountId ? { account_id: accountId } : {}) } })).data
export const botListSignals = async (limit = 60) => (await botHttp.get('/signals', { params: { limit } })).data
export const botListAuditLogs = async (limit = 80) => (await botHttp.get('/audit-logs', { params: { limit } })).data

// Independent Telegram Channel
export const botSaveTelegram = async (payload) => (await botHttp.post('/telegram/config', payload)).data
export const botTestTelegram = async (payload = {}) => (await botHttp.post('/telegram/test', payload)).data
export const botSetupTelegramWebhook = async (enable = true, base_url = null, confirm_code = '') =>
  (await botHttp.post('/telegram/webhook-setup', { enable, ...(base_url ? { base_url } : {}), ...(confirm_code ? { confirm_code } : {}) })).data

// Phase 3: Binance Testnet/Live Connection Test, Exchange Sync, Balance Adjust & Exness MT5 EA Bridge
export const botTestExchange = async (accountId, env = null) =>
  (await botHttp.post(`/accounts/${accountId}/test-exchange`, null, { params: env ? { env } : {} })).data
export const botSyncExchange = async (accountId) => (await botHttp.post(`/accounts/${accountId}/sync-exchange`)).data
export const botAdjustBalance = async (accountId, payload) =>
  (await botHttp.post(`/accounts/${accountId}/adjust-balance`, payload)).data
export const botAutoAllocate = async (payload) =>
  (await botHttp.post('/accounts/auto-allocate', payload)).data
export const botApplySizingProfile = async (payload) =>
  (await botHttp.post('/accounts/apply-sizing-profile', payload)).data
export const botGetRebalancePlan = async (zone = 'TEST', profile = null) =>
  (await botHttp.get('/rebalance-plan', { params: { zone, ...(profile ? { profile } : {}) } })).data
export const botSetRebalanceProfile = async (profile) =>
  (await botHttp.post('/rebalance-profile', { profile })).data
export const botGetEquityCurve = async (days = 90, zone = 'ALL') =>
  (await botHttp.get('/equity-curve', { params: { days, zone } })).data
export const botGetAnalytics = async (days = 90, zone = 'ALL') =>
  (await botHttp.get('/analytics', { params: { days, zone } })).data
export const botGetHealth = async () =>
  (await botHttp.get('/health')).data
export const botGenerateMt5Token = async (accountId, confirm_code = '') =>
  (await botHttp.post(`/accounts/${accountId}/mt5-token`, { confirm_code: confirm_code || null })).data
export const botRevokeMt5Token = async (accountId, confirm_code = '') =>
  (await botHttp.delete(`/accounts/${accountId}/mt5-token`, { params: confirm_code ? { confirm_code } : {} })).data
export const botDownloadMt5Ea = async (accountId) =>
  (await botHttp.get(`/accounts/${accountId}/mt5-ea`, { responseType: 'text' })).data
export const botGetScheduler = async () => (await botHttp.get('/scheduler')).data
export const botToggleScheduler = async (enabled, confirm_code = '') =>
  (await botHttp.post('/scheduler/toggle', null, { params: { enabled, ...(confirm_code ? { confirm_code } : {}) } })).data
export const botGenerateEd25519Keypair = async () =>
  (await botHttp.get('/crypto/ed25519-keypair')).data

// V3.6 VN Stock Holding Exit Assistant (T+2.5 + BE@+5% + Chandelier 2.0xATR)
export const botListVnHoldings = async () => (await botHttp.get('/vn-holdings')).data
export const botCreateVnHolding = async (payload) => (await botHttp.post('/vn-holdings', payload)).data
export const botUpdateVnHolding = async (holdingId, payload) =>
  (await botHttp.patch(`/vn-holdings/${holdingId}`, payload)).data
export const botDeleteVnHolding = async (holdingId) =>
  (await botHttp.delete(`/vn-holdings/${holdingId}`)).data
export const botSendVnHoldingsTelegram = async () =>
  (await botHttp.post('/vn-holdings/send-telegram')).data
