import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react'
import QRCode from 'qrcode'
import { makeBackdropCloseProps } from '../utils/modalBackdrop'
import {
  ArrowLeft,
  Bot,
  Shield,
  ShieldCheck,
  ShieldAlert,
  Lock,
  Unlock,
  KeyRound,
  Wallet,
  Activity,
  Radio,
  Play,
  Pause,
  RefreshCw,
  Plus,
  Trash2,
  Send,
  LogOut,
  AlertTriangle,
  CheckCircle2,
  Copy,
  TrendingUp,
  TrendingDown,
  Sliders,
  X,
  ExternalLink,
  BookOpen,
  Zap,
} from 'lucide-react'
import {
  getBotToken,
  setBotToken,
  extractApiError,
  botGetAuthStatus,
  botRegister,
  botLogin,
  botGetMe,
  botSetupTotp,
  botEnableTotp,
  botSetPin,
  botForgotPassword,
  botResetPassword,
  botChangePassword,
  botListSessions,
  botLogout,
  botLogoutAll,
  botCreateAccount,
  botUpdateAccount,
  botDeleteAccount,
  botSaveCredentials,
  botDeleteCredentials,
  botListSavedKeys,
  botReuseSavedKey,
  botDeleteSavedKey,
  botToggleLock,
  botGetOverview,
  botRunCycle,
  botListPositions,
  botClosePosition,
  botPanicClose,
  botListOrders,
  botListSignals,
  botListAuditLogs,
  botSaveTelegram,
  botTestTelegram,
  botSetupTelegramWebhook,
  botTestExchange,
  botSyncExchange,
  botAdjustBalance,
  botAutoAllocate,
  botApplySizingProfile,
  botGetRebalancePlan,
  botGetEquityCurve,
  botGetAnalytics,
  botGenerateMt5Token,
  botRevokeMt5Token,
  botDownloadMt5Ea,
  botGetScheduler,
  botToggleScheduler,
  botGenerateEd25519Keypair,
  botListVnHoldings,
  botCreateVnHolding,
  botUpdateVnHolding,
  botDeleteVnHolding,
  botSendVnHoldingsTelegram,
} from '../api/botApi'

const STRATEGY_META = {
  bot_gold_4h1d_keltner: {
    rank: 1,
    label: '🏆 TOP 1 · Vàng & Bạc (DUAL88 + BullMR + DXY/TNX 0.40× + Carver VolFloor · x8 · R3%)',
    shortLabel: '🏆 TOP 1 · Vàng & Bạc',
    defaultName: '🏆 TOP 1 · Vàng & Bạc (x8 · R3%)',
    defaultLiveName: '💰 LIVE · Exness Vàng & Bạc',
    defaultCapital: 5000,
    defaultExchange: 'EXNESS_CFD',
    defaultLeverage: 8,
    recMaxLeverage: 8,
    hardMaxLeverage: 8,
    defaultRiskPct: 3.0,
    defaultSlots: 2,
    defaultSameDir: 2,
    defaultCooldown: 2,
    defaultSpikeGuard: 0,
    defaultDirection: 'BOTH',
    defaultOrderType: 'LIMIT_MAKER',
    defaultEntryStyle: 'LIMIT_RETEST_CLOSE',
    defaultPartialRunner: true,
    defaultFunding: 0.0005,
    defaultDailyMaxLoss: 6,
    defaultMaxDd: 26,
    winRate: '67.7% (2-Slot GC+SI) · 64.0% (PAXG 6Y $10k)',
    pf: 'PF 3.74 · Calmar 1.77 ($10k) / 7.0 (GC+SI) · 0 Thanh lý',
    annReturn: '+178%/năm (GC+SI 2Y) · +44.5%/năm ($10k) · +33.2%/năm ($1.25k LIVE)',
    maxDd: '-25.2% ($10k · Khiên DXY/TNX 0.40× + Carver ATR50 Floor)',
    timeframe: '4h',
  },
  bot_crypto_1d_supertrend: {
    rank: 2,
    label: '🥈 TOP 2 · Crypto Top-50 (2 Chiều · Beta60 + Yang-Zhang + HouseMoney · S3% · StepSL · TP4R)',
    shortLabel: '🥈 TOP 2 · Crypto Top-50',
    defaultName: '🥈 TOP 2 · Crypto Top-50 (x2/x1.5 · R3%)',
    defaultLiveName: '💰 LIVE · Binance Crypto Top-50',
    defaultCapital: 2500,
    defaultExchange: 'BINANCE_FUTURES',
    defaultLeverage: 2,
    recMaxLeverage: 2,
    hardMaxLeverage: 3,
    defaultRiskPct: 3.0,
    defaultSlots: 5,
    defaultSameDir: 5,
    defaultCooldown: 2,
    defaultSpikeGuard: 0,
    defaultDirection: 'BOTH',
    defaultOrderType: 'LIMIT_MAKER',
    defaultEntryStyle: 'LIMIT_RETEST_CLOSE',
    defaultPartialRunner: true,
    defaultFunding: 0.0003,
    defaultDailyMaxLoss: 7,
    defaultMaxDd: 38,
    winRate: '62.6% (48 mã Futures 6Y · SHORT=LONG 3% + Beta60 + YZ Floor + HouseMoney)',
    pf: 'PF 4.29 · Calmar 3.26 · Sh 1.96 (0 Thanh lý · Alt khóa x1.5)',
    annReturn: '+142.3%/năm (6Y $1.52k · Worst 1L -3.3%)',
    maxDd: '-43.7% đơn lẻ · Gộp 3 trụ 30/40/30 chỉ -14.6% (Calmar 6.35)',
    timeframe: '1D',
  },
  us_mega15_1d_rsi2: {
    rank: 3,
    label: '🥉 TOP 3 · Cổ phiếu Mỹ Top-120 (Slot2× + Prado Meta + Breadth + YZ Blend + Thoát >High[-1] · x2 · R3%)',
    shortLabel: '🥉 TOP 3 · CP Mỹ Top-120',
    defaultName: '🥉 TOP 3 · Cổ phiếu Mỹ Top-120 (x2 · R3%)',
    defaultLiveName: '💰 LIVE · Exness Cổ phiếu Mỹ Top-120',
    defaultCapital: 5000,
    defaultExchange: 'EXNESS_CFD',
    defaultLeverage: 2,
    recMaxLeverage: 3,
    hardMaxLeverage: 3,
    defaultRiskPct: 3.0,
    defaultSlots: 5,
    defaultSameDir: 5,
    defaultCooldown: 1,
    defaultSpikeGuard: 0,
    defaultDirection: 'LONG',
    defaultOrderType: 'MARKET',
    defaultEntryStyle: 'NEXT_OPEN_MARKET',
    defaultPartialRunner: false,
    defaultFunding: 0.0005,
    defaultDailyMaxLoss: 6,
    defaultMaxDd: 25,
    winRate: '68.3% (104 mã Exness thật 6Y · Giữ nguyên x2, KHÔNG tăng đòn bẩy!)',
    pf: 'PF 2.43 ($10k) / 2.48 (LIVE) · Calmar 2.54 · Sh 1.81',
    annReturn: '+49.5%/năm ($10k) · +47.1%/năm ($771 LIVE)',
    maxDd: '-19.5% ($10k) / -19.2% ($771 LIVE) · Tự bỏ 15 ETF Exness',
    timeframe: '1D',
  },
  vn_sniper_1d: {
    rank: 4,
    label: '🏅 TOP 4 (PF 3.68) · Cổ phiếu VN Bắn Tỉa (BE@+5% + Chandelier 2.0×ATR)',
    shortLabel: 'VN Bắn Tỉa (PF 3.68)',
    defaultName: '🏅 TOP 4 · Cổ phiếu VN Bắn Tỉa (BE@+5% + Chand 2×ATR)',
    defaultLiveName: '💰 LIVE · Cổ phiếu VN Bắn Tỉa',
    defaultCapital: 5000,
    defaultExchange: 'PAPER_ENGINE',
    defaultLeverage: 1,
    recMaxLeverage: 1,
    hardMaxLeverage: 1,
    defaultRiskPct: 2.0,
    defaultSlots: 5,
    defaultSameDir: 5,
    defaultCooldown: 2,
    defaultSpikeGuard: 3.0,
    defaultDirection: 'LONG',
    defaultOrderType: 'LIMIT_MAKER',
    defaultEntryStyle: 'LIMIT_RETEST_CLOSE',
    defaultPartialRunner: false,
    defaultFunding: 0.0,
    defaultDailyMaxLoss: 5,
    defaultMaxDd: 15,
    winRate: '48.0% (6Y · 49 mã VN · Tiền mặt 0% Margin)',
    pf: 'PF 3.68 (IS 3.68 / OOS 3.67 · Cal 1.19 · Sh 1.53)',
    annReturn: '+13.1%/năm (Gấp 5.2× bản cũ +2.5% · Tương quan ~0)',
    maxDd: '-11.0% (2022 VNI -33% chỉ -5.0% · Khóa T+2.5)',
    timeframe: '1D',
  },
  bot_crypto_4h1d_2way: {
    rank: 5,
    label: '⚠️ Thử nghiệm · Crypto 4h+1D Mean-Rev (Biên mỏng)',
    shortLabel: 'Crypto 4h+1D [Exp]',
    defaultName: '⚠️ Thử nghiệm · Crypto 4h+1D',
    defaultLiveName: '💰 LIVE · Crypto 4h+1D',
    defaultCapital: 2000,
    defaultExchange: 'BINANCE_FUTURES',
    defaultLeverage: 2,
    recMaxLeverage: 2,
    hardMaxLeverage: 3,
    defaultRiskPct: 1.5,
    defaultSlots: 5,
    defaultSameDir: 3,
    defaultCooldown: 3,
    defaultSpikeGuard: 2.8,
    defaultDirection: 'BOTH',
    defaultOrderType: 'LIMIT_MAKER',
    defaultEntryStyle: 'LIMIT_RETEST_CLOSE',
    defaultPartialRunner: false,
    defaultFunding: 0.0005,
    defaultDailyMaxLoss: 5,
    defaultMaxDd: 20,
    winRate: '46.0%',
    pf: '1.08',
    annReturn: '+6.5%/năm',
    maxDd: '-26.0%',
    timeframe: '4h',
  },
}

const AUTO_DEFAULT_NAMES = new Set(
  Object.values(STRATEGY_META).flatMap((m) => [m.defaultName, m.defaultLiveName]),
)
const AUTO_DEFAULT_CAPITALS = new Set([
  1000,
  ...Object.values(STRATEGY_META).map((m) => m.defaultCapital),
])

function buildStrategyDefaults(strategyKey, forLive = false) {
  const st = STRATEGY_META[strategyKey] || STRATEGY_META.bot_gold_4h1d_keltner
  return {
    name: forLive ? st.defaultLiveName : st.defaultName,
    exchange: st.defaultExchange || 'EXNESS_CFD',
    mode: forLive ? 'ALERT_ONLY' : 'PAPER',
    strategy: strategyKey,
    direction: st.defaultDirection || 'BOTH',
    capital_usd: forLive ? 1000 : (st.defaultCapital ?? 5000),
    leverage: st.defaultLeverage ?? 2,
    risk_per_trade_pct: st.defaultRiskPct ?? 2.5,
    max_slots: st.defaultSlots ?? 5,
    max_same_dir_slots: st.defaultSameDir ?? 3,
    cooldown_bars: st.defaultCooldown ?? 2,
    spike_guard_atr: st.defaultSpikeGuard ?? 0,
    entry_style: st.defaultEntryStyle || 'LIMIT_RETEST_CLOSE',
    use_partial_tp_runner: st.defaultPartialRunner ?? true,
    sync_exchange_balance: true,
    order_type: st.defaultOrderType || 'LIMIT_MAKER',
    max_funding_rate_8h: st.defaultFunding ?? 0.0005,
    daily_max_loss_pct: st.defaultDailyMaxLoss ?? 6,
    max_dd_pct: st.defaultMaxDd ?? 22,
  }
}

const V31_STANDARD_PROFILE_FALLBACK = {
  id: 'V31_STANDARD',
  short_label: '🏆 Chuẩn Tối ưu (0 Thanh lý)',
  label: 'Cấu hình Chuẩn Tối ưu (0 Thanh lý)',
  badge: '6Y LIVE $3.54k→$179.5k (+92.5%/năm, DD -14.6%, Cal 6.35, PF 4.29) · No-Rebal $320.2k',
  description: 'Chuẩn mặc định tối ưu (KHÔNG tăng đòn bẩy rủi ro): Vàng R3.0%·x8 (Khiên DXY/TNX 0.40× + Carver VolFloor) | Crypto R3.0%/S3.0%·x2/x1.5 (Beta60 + Yang-Zhang Floor + Van Tharp HouseMoney) | CP Mỹ R3.0%·x2 (SlotCap 2.0× + López de Prado Meta ±30% + Market Breadth + YZ Blend).',
  recommended: true,
  pillars: {
    bot_gold_4h1d_keltner: {
      risk_per_trade_pct: 3.0,
      leverage: 8.0,
      daily_max_loss_pct: 6.0,
      max_dd_pct: 26.0,
      default_name_live: '💰 LIVE · Exness Vàng & Bạc',
      default_name_test: '🏆 TOP 1 · Vàng & Bạc (x8 · R3%)',
    },
    bot_crypto_1d_supertrend: {
      risk_per_trade_pct: 3.0,
      leverage: 2.0,
      daily_max_loss_pct: 7.0,
      max_dd_pct: 38.0,
      max_funding_rate_8h: 0.0003,
      default_name_live: '💰 LIVE · Binance Crypto Top-50',
      default_name_test: '🥈 TOP 2 · Crypto Top-50 (x2/x1.5 · R3%)',
    },
    us_mega15_1d_rsi2: {
      risk_per_trade_pct: 3.0,
      leverage: 2.0,
      daily_max_loss_pct: 6.0,
      max_dd_pct: 25.0,
      default_name_live: '💰 LIVE · Exness Cổ phiếu Mỹ Top-120',
      default_name_test: '🥉 TOP 3 · Cổ phiếu Mỹ Top-120 (x2 · R3%)',
    },
  },
}

function getMinCapitalGuidance(strategy, exchange) {
  const s = String(strategy || '').toLowerCase()
  const ex = String(exchange || '').toUpperCase()
  if (s.includes('crypto') || ex.includes('BINANCE')) {
    return 'Chuẩn tối ưu Crypto: khóa cứng x2 BTC/ETH · x1.5 Altcoin (0 thanh lý!) + cân bằng SHORT=LONG 3% + Beta60 vs BTC + Yang-Zhang Vol Floor + Van Tharp HouseMoney + StepSL (+1R→-0.4R) + SHORT TP +4R Maker & MFE 60% (+142.3%/năm, Calmar 3.26, Sharpe 1.96). Từ ~$50–$100 đánh tốt Altcoin, ~$250+ vào mượt BTC/ETH.'
  }
  if (s.includes('us_') || s.includes('stock')) {
    return 'Chuẩn tối ưu Cổ phiếu Mỹ (Exness MT5 · giữ nguyên x2 an toàn!): mở trần Blue-chip SlotCap 2.0× + López de Prado Meta-Bet-Sizing (±30%) + Market Breadth (>65% >EMA50) + Yang-Zhang 50/50 Blend + Thoát >High[-1] ($10k +49.5%/năm, DD -19.5%, Calmar 2.54, Sharpe 1.81 · LIVE $771 +47.1%/năm). 0.01 Lot = 1 CP; vốn ~$750+ vào mượt rổ 104+ mã thật.'
  }
  if (s.includes('vn_') || ex.includes('PAPER')) {
    return 'Chuẩn Cổ phiếu VN (0% Margin · T+2.5): VNI>MA50 + MA100 + 5CB(20p)≥3 + OBV + Z≤-1.5 · SL đóng cửa -7%, Khóa Hòa vốn +5%→+0.5%, Chandelier 2.0×ATR không trần TP (+13.1%/năm, PF 3.68, MaxDD -11.0%).'
  }
  return 'Chuẩn tối ưu Vàng & Bạc (Exness MT5 · 0.01 Lot = 1 oz Vàng / 50 oz Bạc): x8 + Risk 3.0% + Khiên DXY/TNX 0.40× + Rob Carver ATR50 Floor + Anti-Chase ≤2.5ATR, giữ thả trôi sóng lớn (0 thanh lý, LIVE $1,250 +33.2%/năm, GC+SI +178%/năm)!'
}

function fmtUsd(val, showSign = false) {
  const n = Number(val || 0)
  const sign = showSign && n > 0 ? '+' : n < 0 ? '-' : ''
  return `${sign}$${Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

function fmtPrice(val) {
  const n = Number(val || 0)
  if (!Number.isFinite(n) || n === 0) return '—'
  if (Math.abs(n) >= 1000) return n.toLocaleString('en-US', { maximumFractionDigits: 2 })
  if (Math.abs(n) >= 1) return n.toLocaleString('en-US', { maximumFractionDigits: 4 })
  return n.toLocaleString('en-US', { maximumFractionDigits: 6 })
}

function fmtTime(iso) {
  if (!iso) return '—'
  try {
    const d = new Date(iso)
    return d.toLocaleString('vi-VN', {
      hour: '2-digit',
      minute: '2-digit',
      day: '2-digit',
      month: '2-digit',
    })
  } catch {
    return iso
  }
}

function fmtExnessLotHint(symbol, qty, strategy = '') {
  const s = String(symbol || '').toUpperCase()
  const q = Math.abs(Number(qty || 0))
  if (!q) return ''
  if (s === 'XAUUSD' || s === 'GC=F') {
    const lots = Math.max(0.01, Math.floor((q / 100) * 100 + 1e-9) / 100)
    return `${lots.toFixed(2)} Lot Exness (${q.toFixed(1)} oz)`
  }
  if (s === 'XAGUSD' || s === 'SI=F') {
    const lots = Math.max(0.01, Math.floor((q / 5000) * 100 + 1e-9) / 100)
    return `${lots.toFixed(2)} Lot Exness (${q.toFixed(0)} oz)`
  }
  if (strategy === 'us_mega15_1d_rsi2' || (!s.endsWith('USDT') && s.length <= 5 && /^[A-Z]+$/.test(s))) {
    const lots = Math.max(0.01, Math.floor((q / 100) * 100 + 1e-9) / 100)
    return `${lots.toFixed(2)} Lot Exness (${q.toFixed(1)} CP)`
  }
  return ''
}

export default function BotWorkspace({
  isOpen,
  onClose,
  isMobile = false,
  onOpenChartSymbol,
  onApplyTradeSetup,
}) {
  const [bootLoading, setBootLoading] = useState(true)
  const [initialized, setInitialized] = useState(true)
  const [storageStatus, setStorageStatus] = useState(null)
  const [user, setUser] = useState(null)
  const [activeTab, setActiveTab] = useState('overview')

  // Auth Gate state
  const [authEmail, setAuthEmail] = useState('')
  const [authPassword, setAuthPassword] = useState('')
  const [authPin, setAuthPin] = useState('')
  const [authTotp, setAuthTotp] = useState('')
  const [needsTotp, setNeedsTotp] = useState(false)
  const [authBusy, setAuthBusy] = useState(false)
  const [authError, setAuthError] = useState('')
  const [gmailRecoveryReady, setGmailRecoveryReady] = useState(false)

  // Forgot Password (Gmail / Telegram OTP) state
  const [authView, setAuthView] = useState('login') // 'login' | 'forgot_req' | 'forgot_reset'
  const [resetChannel, setResetChannel] = useState('gmail')
  const [resetOtp, setResetOtp] = useState('')
  const [resetNewPwd, setResetNewPwd] = useState('')
  const [resetConfirmPwd, setResetConfirmPwd] = useState('')
  const [resetTotp, setResetTotp] = useState('')
  const [resetRequiresTotp, setResetRequiresTotp] = useState(false)
  const [resetInfoMsg, setResetInfoMsg] = useState('')

  // Change password (logged in)
  const [pwdForm, setPwdForm] = useState({ current_password: '', new_password: '', confirm_password: '' })

  // Dashboard data
  const [overview, setOverview] = useState(null)
  const [positionsTab, setPositionsTab] = useState('OPEN')
  const [positions, setPositions] = useState([])
  const [orders, setOrders] = useState([])
  const [signals, setSignals] = useState([])
  const [auditLogs, setAuditLogs] = useState([])
  const [sessions, setSessions] = useState([])
  const [currentSessionId, setCurrentSessionId] = useState('')
  const [isScanning, setIsScanning] = useState(false)
  const [scheduler, setScheduler] = useState(null)
  const [testingAcctId, setTestingAcctId] = useState('')
  const [syncingAcctId, setSyncingAcctId] = useState('')
  const [toast, setToast] = useState(null)

  // Account Create / Edit / Vault modals
  const [showCreateAcct, setShowCreateAcct] = useState(false)
  const [newAcct, setNewAcct] = useState(() => buildStrategyDefaults('bot_gold_4h1d_keltner', false))
  const [editingAcct, setEditingAcct] = useState(null)
  const [vaultAcct, setVaultAcct] = useState(null)
  const [vaultForm, setVaultForm] = useState({
    api_key: '',
    api_secret: '',
    passphrase: '',
    key_label: '',
    permissions_note: 'Trade-Only (No Withdraw)',
    confirm_code: '',
  })

  // Panic Modal
  const [panicTarget, setPanicTarget] = useState(null) // null | { accountId, label }
  const [panicCode, setPanicCode] = useState('')
  const [panicBusy, setPanicBusy] = useState(false)
  const [unlockTarget, setUnlockTarget] = useState(null)
  const [unlockCode, setUnlockCode] = useState('')
  const [unlockBusy, setUnlockBusy] = useState(false)

  // Telegram form
  const [tgForm, setTgForm] = useState({
    bot_token: '',
    chat_id: '',
    notify_security: true,
    notify_signals: true,
    notify_trades: true,
    confirm_code: '',
  })
  const [tgBusy, setTgBusy] = useState(false)

  // Security tab (2FA & PIN)
  const [totpSetup, setTotpSetup] = useState(null)
  const [totpQrUrl, setTotpQrUrl] = useState('')
  const [totpVerifyCode, setTotpVerifyCode] = useState('')
  const [pinForm, setPinForm] = useState({ current_password: '', new_pin: '' })
  const [showSetupGuide, setShowSetupGuide] = useState(null)
  const [showLiveGuide, setShowLiveGuide] = useState(false)
  const [posSideFilter, setPosSideFilter] = useState('ALL') // 'ALL' | 'LONG' | 'SHORT'
  const [rebalancePlans, setRebalancePlans] = useState({ LIVE: null, TEST: null })
  const [sizingModal, setSizingModal] = useState(null) // null | { profile, zone, targets }
  const [sizingConfirmCode, setSizingConfirmCode] = useState('')
  const [sizingRenameStd, setSizingRenameStd] = useState(true)
  const [sizingBusy, setSizingBusy] = useState(false)
  const [allocCardZone, setAllocCardZone] = useState('AUTO') // 'AUTO' | 'LIVE' | 'TEST'
  const [expandedAcctParams, setExpandedAcctParams] = useState({})
  const [livePosPrices, setLivePosPrices] = useState({}) // symbol -> { price, ts, source }
  const [auditFilter, setAuditFilter] = useState('ALL') // 'ALL' | 'SECURITY' | 'TRADE' | 'ERROR'
  const [hideCronLogs, setHideCronLogs] = useState(true)
  const [auditSearch, setAuditSearch] = useState('')
  const [equityCurve, setEquityCurve] = useState(null)
  const [liveAnalytics, setLiveAnalytics] = useState(null)
  const [tgWebhookBusy, setTgWebhookBusy] = useState(false)
  const [vnHoldingsData, setVnHoldingsData] = useState(null)
  const [vnLoading, setVnLoading] = useState(false)
  const [vnFormOpen, setVnFormOpen] = useState(false)
  const [vnSaving, setVnSaving] = useState(false)
  const [vnTgBusy, setVnTgBusy] = useState(false)
  const [vnForm, setVnForm] = useState(() => ({
    symbol: '',
    entry_price: '',
    qty: '1000',
    buy_date: new Date(Date.now() + 7 * 3600 * 1000).toISOString().slice(0, 10),
    sl_pct: '7',
    be_trigger_pct: '5',
    be_lock_pct: '0.5',
    trail_atr_mult: '2.0',
    note: '',
  }))
  const [vnClosingItem, setVnClosingItem] = useState(null)
  const [vnClosePrice, setVnClosePrice] = useState('')
  const [vnCloseReason, setVnCloseReason] = useState('Chandelier 2.0×ATR')
  const [vnShowHistory, setVnShowHistory] = useState(false)
  const [eqDays, setEqDays] = useState(90)
  const [eqZone, setEqZone] = useState('AUTO') // 'AUTO' | 'LIVE' | 'TEST' | 'ALL'
  const [eqHoverIdx, setEqHoverIdx] = useState(null)
  const eqParamsRef = useRef({ days: 90, zone: 'AUTO' })
  const loadSeqRef = useRef(0)
  eqParamsRef.current = { days: eqDays, zone: eqZone }
  const [accountsZone, setAccountsZone] = useState('TEST') // 'TEST' | 'LIVE' | 'ALL'
  const [creatingForLive, setCreatingForLive] = useState(false)
  const [confirmDialog, setConfirmDialog] = useState(null) // { title, message, confirmLabel, danger, requirePin, onConfirm }
  const [confirmCode, setConfirmCode] = useState('')
  const [confirmBusy, setConfirmBusy] = useState(false)
  const [testResultModal, setTestResultModal] = useState(null) // { ok, accountName, environment, balance, available, openCount, withdrawWarning, message, tips }
  const [exnessGuideAcct, setExnessGuideAcct] = useState(null)
  const [balanceModalAcct, setBalanceModalAcct] = useState(null)
  const [balanceForm, setBalanceForm] = useState({ action: 'DEPOSIT', amount_usd: '', note: '', confirm_code: '' })
  const [balanceBusy, setBalanceBusy] = useState(false)
  const [mt5ModalAcct, setMt5ModalAcct] = useState(null)
  const [mt5ConfirmCode, setMt5ConfirmCode] = useState('')
  const [mt5GeneratedToken, setMt5GeneratedToken] = useState('')
  const [mt5Busy, setMt5Busy] = useState(false)
  const [allocModalOpen, setAllocModalOpen] = useState(false)
  const [allocZone, setAllocZone] = useState('TEST')
  const [allocMode, setAllocMode] = useState('SYNCED_PER_EXCHANGE')
  const [allocTotalUsd, setAllocTotalUsd] = useState('')
  const [allocExnessUsd, setAllocExnessUsd] = useState('')
  const [allocBinanceUsd, setAllocBinanceUsd] = useState('')
  const [allocConfirmCode, setAllocConfirmCode] = useState('')
  const [allocPreview, setAllocPreview] = useState(null)
  const [allocBusy, setAllocBusy] = useState(false)
  const [ed25519PubKey, setEd25519PubKey] = useState('')
  const [ed25519Busy, setEd25519Busy] = useState(false)
  const [savedKeys, setSavedKeys] = useState([])
  const [reuseBusyId, setReuseBusyId] = useState('')
  const [newAcctSavedKeyId, setNewAcctSavedKeyId] = useState('')
  const [newAcctConfirmCode, setNewAcctConfirmCode] = useState('')

  const isBinanceAccount = (acct) =>
    String(acct?.exchange || '').toUpperCase().includes('BINANCE') ||
    String(acct?.market || '').toUpperCase() === 'CRYPTO'

  const isLiveWallet = (a) =>
    a?.mode === 'LIVE' ||
    String(a?.name || '').toUpperCase().includes('LIVE') ||
    String(a?.credentials?.permissions_note || '').toUpperCase().includes('LIVE')

  const formatAccountTitle = (acct) => {
    const raw = String(acct?.name || '').trim()
    const hasLeadingEmoji = /^(💰|🛡️|🛡|🧪|🏆|🥈|🥉|🏅|⚠️|⚠|🔔)/.test(raw)
    if (hasLeadingEmoji) return raw
    const prefix = acct?.mode === 'LIVE' ? '💰 ' : isLiveWallet(acct) ? '🛡️ ' : '🧪 '
    return `${prefix}${raw}`
  }

  useEffect(() => {
    let active = true
    if (totpSetup?.otpauth_uri) {
      QRCode.toDataURL(totpSetup.otpauth_uri, {
        width: 184,
        margin: 2,
        color: { dark: '#0f172a', light: '#ffffff' },
      })
        .then((url) => {
          if (active) setTotpQrUrl(url)
        })
        .catch(() => {
          if (active) setTotpQrUrl('')
        })
    } else {
      setTotpQrUrl('')
    }
    return () => {
      active = false
    }
  }, [totpSetup?.otpauth_uri])

  const notifyToast = useCallback((type, text) => {
    setToast({ type, text, id: Date.now() })
    setTimeout(() => {
      setToast((prev) => (prev && Date.now() - prev.id >= 4200 ? null : prev))
    }, 4500)
  }, [])

  const loadAllData = useCallback(async () => {
    const seq = ++loadSeqRef.current
    try {
      const [ov, sigRes, posRes, schRes, rbLive, rbTest, skRes] = await Promise.all([
        botGetOverview(),
        botListSignals(60),
        botListPositions(positionsTab === 'ORDERS' ? 'OPEN' : positionsTab),
        botGetScheduler().catch(() => null),
        botGetRebalancePlan('LIVE', 'GROWTH_30_40_30').catch(() => null),
        botGetRebalancePlan('TEST', 'GROWTH_30_40_30').catch(() => null),
        botListSavedKeys().catch(() => ({ saved_keys: [] })),
      ])
      if (seq !== loadSeqRef.current) return
      setOverview(ov)
      if (ov?.storage) setStorageStatus(ov.storage)
      setSignals(sigRes.signals || [])
      if (schRes?.scheduler) setScheduler(schRes.scheduler)
      setRebalancePlans({ LIVE: rbLive, TEST: rbTest })
      setSavedKeys(Array.isArray(skRes?.saved_keys) ? skRes.saved_keys : [])
      const ovAccounts = ov?.accounts || []
      const hasOvLive = ovAccounts.some((a) => isLiveWallet(a))
      const hasOvTest = ovAccounts.some((a) => !isLiveWallet(a))
      const curEqZone = eqParamsRef.current.zone
      const curEqDays = eqParamsRef.current.days
      const resolvedZ =
        curEqZone === 'AUTO'
          ? hasOvLive
            ? 'LIVE'
            : hasOvTest
            ? 'TEST'
            : 'ALL'
          : curEqZone
      const [eqRes, anRes, vnRes] = await Promise.all([
        botGetEquityCurve(curEqDays, resolvedZ).catch(() => null),
        botGetAnalytics(curEqDays, resolvedZ).catch(() => null),
        botListVnHoldings().catch(() => null),
      ])
      if (seq !== loadSeqRef.current) return
      if (eqRes) setEquityCurve(eqRes)
      if (anRes) setLiveAnalytics(anRes)
      if (vnRes) setVnHoldingsData(vnRes)
      if (positionsTab !== 'ORDERS') {
        setPositions(posRes.positions || [])
      }
    } catch (err) {
      if (seq !== loadSeqRef.current) return
      if (err?.response?.status === 401) {
        setBotToken('')
        setUser(null)
        notifyToast('error', 'Phiên đăng nhập Bot đã hết hạn. Vui lòng đăng nhập lại.')
      }
    }
  }, [positionsTab, notifyToast])

  const loadSecondaryTab = useCallback(async (tab) => {
    try {
      if (tab === 'positions') {
        if (positionsTab === 'ORDERS') {
          const ord = await botListOrders(null, 120)
          setOrders(ord.orders || [])
        } else {
          const pos = await botListPositions(positionsTab)
          setPositions(pos.positions || [])
        }
      } else if (tab === 'signals') {
        const sig = await botListSignals(80)
        setSignals(sig.signals || [])
      } else if (tab === 'vn_holdings') {
        setVnLoading(true)
        try {
          const vnRes = await botListVnHoldings()
          setVnHoldingsData(vnRes)
        } finally {
          setVnLoading(false)
        }
      } else if (tab === 'security') {
        const [sessRes, logRes] = await Promise.all([botListSessions(), botListAuditLogs(80)])
        setSessions(sessRes.sessions || [])
        setCurrentSessionId(sessRes.current_session_id || '')
        setAuditLogs(logRes.logs || [])
      }
    } catch {
      // handled silently
    }
  }, [positionsTab])

  // Boot check when workspace opens
  useEffect(() => {
    if (!isOpen) return
    let cancelled = false
    async function boot() {
      setBootLoading(true)
      setAuthError('')
      try {
        const st = await botGetAuthStatus()
        if (cancelled) return
        setInitialized(Boolean(st.initialized))
        if (st.storage) setStorageStatus(st.storage)
        setGmailRecoveryReady(Boolean(st.gmail_recovery_configured))
        const existingToken = getBotToken()
        if (existingToken && st.initialized) {
          try {
            const me = await botGetMe()
            if (cancelled) return
            setUser(me.user)
            setTgForm({
              bot_token: '',
              chat_id: me.user?.telegram?.chat_id || '',
              notify_security: me.user?.telegram?.notify_security ?? true,
              notify_signals: me.user?.telegram?.notify_signals ?? true,
              notify_trades: me.user?.telegram?.notify_trades ?? true,
              confirm_code: '',
            })
          } catch {
            setBotToken('')
            setUser(null)
          }
        }
      } catch (err) {
        if (!cancelled) setAuthError(extractApiError(err, 'Không kết nối được Backend Bot API.'))
      } finally {
        if (!cancelled) setBootLoading(false)
      }
    }
    boot()
    return () => {
      cancelled = true
    }
  }, [isOpen])

  useEffect(() => {
    if (isOpen && user) {
      loadAllData()
    }
  }, [isOpen, user, loadAllData])

  // Gentle 60s auto-refresh of balances/positions when workspace is visible and no modal is open
  useEffect(() => {
    if (!isOpen || !user) return undefined
    const timer = setInterval(() => {
      if (document.visibilityState !== 'visible') return
      if (showCreateAcct || editingAcct || vaultAcct || panicTarget || balanceModalAcct || mt5ModalAcct || allocModalOpen || vnClosingItem || vnFormOpen || sizingModal || unlockTarget) {
        return
      }
      loadAllData()
    }, 60000)
    return () => clearInterval(timer)
  }, [isOpen, user, showCreateAcct, editingAcct, vaultAcct, panicTarget, balanceModalAcct, mt5ModalAcct, allocModalOpen, vnClosingItem, vnFormOpen, sizingModal, unlockTarget, loadAllData])

  useEffect(() => {
    if (isOpen && user) {
      loadSecondaryTab(activeTab)
    }
  }, [isOpen, user, activeTab, positionsTab, loadSecondaryTab])

  const openPosLiveKey = useMemo(() => {
    if (!Array.isArray(positions) || positionsTab !== 'OPEN') return ''
    const pairs = []
    const seen = new Set()
    for (const p of positions) {
      const sym = String(p?.symbol || '').toUpperCase().trim()
      if (!sym || seen.has(sym)) continue
      seen.add(sym)
      pairs.push(`${sym}:${String(p?.strategy || '').toLowerCase()}`)
    }
    pairs.sort()
    return pairs.join('|')
  }, [positions, positionsTab])

  // Browser-direct LIVE mark prices for open Bot positions (0 Vercel CPU — matches Binance Futures app exactly!)
  useEffect(() => {
    if (!isOpen || !user || activeTab !== 'positions' || positionsTab !== 'OPEN' || !openPosLiveKey) {
      setLivePosPrices((prev) => (Object.keys(prev).length > 0 ? {} : prev))
      return undefined
    }
    let cancelled = false
    const entries = openPosLiveKey.split('|').filter(Boolean).map((item) => {
      const idx = item.lastIndexOf(':')
      return idx > 0 ? [item.slice(0, idx), item.slice(idx + 1)] : [item, '']
    })
    const fetchLivePositions = async () => {
      if (cancelled || (typeof document !== 'undefined' && document.visibilityState !== 'visible')) return
      const next = {}
      await Promise.all(
        entries.map(async ([sym, strat]) => {
          try {
            const canonMetal = sym.replace(/^EXNESS:/, '').replace(/M$/i, '')
            if (canonMetal === 'XAUUSD' || canonMetal === 'XAGUSD') {
              const code = canonMetal === 'XAGUSD' ? 'XAG' : 'XAU'
              const r = await fetch(`https://api.gold-api.com/price/${code}`, { cache: 'no-store' })
              if (!r.ok) return
              const j = await r.json()
              const px = Number(j?.price || 0)
              if (px > 0 && Number.isFinite(px)) next[sym] = { price: px, ts: Date.now(), source: 'SPOT' }
            } else if (strat.includes('crypto') || sym.endsWith('USDT') || sym.endsWith('USDC')) {
              const clean = sym.replace(/^[A-Z]+:/, '').replace(/(\.P|-?PERP)$/i, '').replace(/[-/_]/g, '')
              const r = await fetch(`https://fapi.binance.com/fapi/v1/premiumIndex?symbol=${encodeURIComponent(clean)}`, { cache: 'no-store' })
              if (r.ok) {
                const j = await r.json()
                const px = Number(j?.markPrice || 0)
                if (px > 0 && Number.isFinite(px)) {
                  next[sym] = { price: px, ts: Date.now(), source: 'MARK' }
                  return
                }
              }
              const r2 = await fetch(`https://data-api.binance.vision/api/v3/ticker/price?symbol=${encodeURIComponent(clean)}`, { cache: 'no-store' })
              if (r2.ok) {
                const j2 = await r2.json()
                const px2 = Number(j2?.price || 0)
                if (px2 > 0 && Number.isFinite(px2)) next[sym] = { price: px2, ts: Date.now(), source: 'SPOT' }
              }
            }
          } catch {}
        })
      )
      if (!cancelled && Object.keys(next).length > 0) {
        setLivePosPrices((prev) => {
          const pruned = {}
          for (const [sym] of entries) {
            if (next[sym]) pruned[sym] = next[sym]
            else if (prev[sym]) pruned[sym] = prev[sym]
          }
          return pruned
        })
      }
    }
    fetchLivePositions()
    const timer = setInterval(fetchLivePositions, 5000)
    return () => {
      cancelled = true
      clearInterval(timer)
    }
  }, [isOpen, user, activeTab, positionsTab, openPosLiveKey])

  // Always clear stale Panic confirmation code when opening/closing Panic modal
  useEffect(() => {
    setPanicCode('')
  }, [panicTarget])

  // Escape closes the topmost open sub-modal cleanly (respecting busy states)
  useEffect(() => {
    if (!isOpen) return undefined
    const onKeyDown = (e) => {
      if (e.key !== 'Escape') return
      if (confirmDialog) { if (!confirmBusy) setConfirmDialog(null); return }
      if (testResultModal) { setTestResultModal(null); return }
      if (sizingModal) { if (!sizingBusy) setSizingModal(null); return }
      if (allocModalOpen) { if (!allocBusy) setAllocModalOpen(false); return }
      if (mt5ModalAcct) { if (!mt5Busy) setMt5ModalAcct(null); return }
      if (balanceModalAcct) { if (!balanceBusy) setBalanceModalAcct(null); return }
      if (exnessGuideAcct) { setExnessGuideAcct(null); return }
      if (panicTarget) { if (!panicBusy) { setPanicTarget(null); setPanicCode('') } return }
      if (unlockTarget) { if (!unlockBusy) setUnlockTarget(null); return }
      if (vaultAcct) {
        setVaultAcct(null)
        setEd25519PubKey('')
        setVaultForm((p) => ({ ...p, api_key: '', api_secret: '', confirm_code: '' }))
        return
      }
      if (editingAcct) { setEditingAcct(null); return }
      if (showCreateAcct) { setShowCreateAcct(false); return }
      if (vnClosingItem) { if (!vnSaving) setVnClosingItem(null); return }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [
    isOpen, confirmDialog, confirmBusy, testResultModal, sizingModal, sizingBusy,
    allocModalOpen, allocBusy, mt5ModalAcct, mt5Busy, balanceModalAcct, balanceBusy,
    exnessGuideAcct, panicTarget, panicBusy, unlockTarget, unlockBusy, vaultAcct,
    editingAcct, showCreateAcct, vnClosingItem, vnSaving,
  ])

  if (!isOpen) return null

  // -------------------------------------------------------------------------
  // Auth Handlers
  // -------------------------------------------------------------------------
  const handleRegister = async (e) => {
    e.preventDefault()
    setAuthBusy(true)
    setAuthError('')
    try {
      const res = await botRegister({
        email: authEmail.trim(),
        password: authPassword,
        action_pin: authPin.trim() || null,
      })
      setBotToken(res.token)
      setUser(res.user)
      setInitialized(true)
      setTotpSetup(res.totp_setup || null)
      setAuthPassword('')
      setAuthPin('')
      notifyToast('success', 'Đã khởi tạo Bot Vault & tạo sẵn 2 ví Paper chuẩn (Vàng x8 & Crypto x2)!')
    } catch (err) {
      setAuthError(extractApiError(err))
    } finally {
      setAuthBusy(false)
    }
  }

  const handleLogin = async (e) => {
    e.preventDefault()
    setAuthBusy(true)
    setAuthError('')
    try {
      const res = await botLogin({
        email: authEmail.trim(),
        password: authPassword,
        totp_code: authTotp.trim() || null,
      })
      if (res.requires_totp) {
        setNeedsTotp(true)
        setAuthError('')
        return
      }
      setBotToken(res.token)
      setUser(res.user)
      setTgForm({
        bot_token: '',
        chat_id: res.user?.telegram?.chat_id || '',
        notify_security: res.user?.telegram?.notify_security ?? true,
        notify_signals: res.user?.telegram?.notify_signals ?? true,
        notify_trades: res.user?.telegram?.notify_trades ?? true,
        confirm_code: '',
      })
      setAuthPassword('')
      setAuthTotp('')
      setNeedsTotp(false)
      notifyToast('success', 'Đăng nhập Bot Workspace thành công!')
    } catch (err) {
      setAuthError(extractApiError(err))
    } finally {
      setAuthBusy(false)
    }
  }

  const handleLockWorkspace = async () => {
    try {
      await botLogout()
    } catch {
      // ignore
    }
    setBotToken('')
    setUser(null)
    setOverview(null)
    setNeedsTotp(false)
    notifyToast('info', 'Đã khóa phiên Bot Workspace.')
  }

  // -------------------------------------------------------------------------
  // Bot Actions
  // -------------------------------------------------------------------------
  const handleRunScan = async (accountId = null) => {
    setIsScanning(true)
    try {
      const res = await botRunCycle(accountId)
      await loadAllData()
      await loadSecondaryTab(activeTab)
      if (res?.skipped) {
        notifyToast('info', 'Auto Cron 24/7 đang quét cùng thời điểm — Bot đã tự tránh chạy trùng an toàn!')
      } else {
        notifyToast(
          'success',
          `Đã quét ${res.scanned_symbols}${res.target_symbols ? `/${res.target_symbols}` : ''} mã · ${res.signals_found} tín hiệu · Mở ${res.opened} / Đóng ${res.closed} lệnh.`,
        )
      }
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setIsScanning(false)
    }
  }

  const handleConfirmSizingProfile = async (e) => {
    e.preventDefault()
    if (!sizingModal || sizingBusy) return
    setSizingBusy(true)
    try {
      const res = await botApplySizingProfile({
        profile: sizingModal.profile.id || 'V31_STANDARD',
        zone: sizingModal.zone,
        rename_to_standard: Boolean(sizingRenameStd),
        confirm_code: sizingConfirmCode.trim() || undefined,
      })
      setSizingModal(null)
      setSizingConfirmCode('')
      await loadAllData()
      notifyToast('success', res?.message || `Đã đồng bộ ${sizingModal.profile.short_label}!`)
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setSizingBusy(false)
    }
  }

  const handleToggleLock = async (acct) => {
    if (acct.is_locked && acct.mode === 'LIVE' && (user?.totp_enabled || user?.pin_configured)) {
      setUnlockTarget(acct)
      setUnlockCode('')
      return
    }
    try {
      await botToggleLock(acct.id)
      await loadAllData()
      notifyToast(
        'info',
        acct.is_locked
          ? `Đã MỞ KHÓA giao dịch cho ${acct.name}.`
          : `Đã KHÓA giao dịch cho ${acct.name} (vẫn gửi thông báo Telegram 24/7).`,
      )
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleConfirmUnlockLive = async (e) => {
    e.preventDefault()
    if (!unlockTarget) return
    setUnlockBusy(true)
    try {
      const name = unlockTarget.name
      const isResume = unlockTarget._action === 'resume'
      if (isResume) {
        await botUpdateAccount(unlockTarget.id, {
          is_paused: false,
          circuit_breaker_reason: '',
          confirm_code: unlockCode.trim(),
        })
      } else {
        await botToggleLock(unlockTarget.id, unlockCode.trim())
      }
      setUnlockTarget(null)
      setUnlockCode('')
      await loadAllData()
      notifyToast('success', isResume ? `▶️ Đã xác thực & tiếp tục chạy ví LIVE "${name}".` : `🔓 Đã xác thực & MỞ KHÓA ví LIVE "${name}".`)
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setUnlockBusy(false)
    }
  }

  const handleTogglePause = async (acct) => {
    if (acct.is_paused && acct.mode === 'LIVE' && (user?.totp_enabled || user?.pin_configured)) {
      setUnlockTarget({ ...acct, _action: 'resume' })
      setUnlockCode('')
      return
    }
    try {
      await botUpdateAccount(acct.id, {
        is_paused: !acct.is_paused,
        ...(acct.is_paused ? { circuit_breaker_reason: '' } : {}),
      })
      await loadAllData()
      notifyToast('info', acct.is_paused ? `Đã tiếp tục chạy ${acct.name}.` : `Đã tạm dừng mở lệnh mới cho ${acct.name}.`)
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleOpenCreateAccountModal = (forLive = false) => {
    setCreatingForLive(forLive)
    const defaultStrat = forLive ? 'bot_crypto_1d_supertrend' : 'bot_gold_4h1d_keltner'
    const defaults = buildStrategyDefaults(defaultStrat, forLive)
    setNewAcct(defaults)
    const wantEnv = forLive ? 'LIVE' : 'TESTNET'
    const matchingKey =
      defaults.exchange === 'BINANCE_FUTURES'
        ? savedKeys.find((k) => String(k.env || '').toUpperCase() === wantEnv)
        : null
    setNewAcctSavedKeyId(matchingKey ? matchingKey.id : '')
    setNewAcctConfirmCode('')
    setShowCreateAcct(true)
  }

  const handleCreateAccount = async (e) => {
    e.preventDefault()
    try {
      const attachSavedId =
        newAcct.exchange === 'BINANCE_FUTURES' && newAcctSavedKeyId ? newAcctSavedKeyId : undefined
      const createdRes = await botCreateAccount({
        ...newAcct,
        capital_usd: Number(newAcct.capital_usd),
        leverage: Number(newAcct.leverage),
        risk_per_trade_pct: Number(newAcct.risk_per_trade_pct),
        max_slots: Number(newAcct.max_slots),
        max_same_dir_slots: Number(newAcct.max_same_dir_slots),
        cooldown_bars: Number(newAcct.cooldown_bars),
        spike_guard_atr: Number(newAcct.spike_guard_atr),
        use_partial_tp_runner: Boolean(newAcct.use_partial_tp_runner),
        sync_exchange_balance: Boolean(newAcct.sync_exchange_balance ?? true),
        max_funding_rate_8h: Number(newAcct.max_funding_rate_8h),
        daily_max_loss_pct: Number(newAcct.daily_max_loss_pct),
        max_dd_pct: Number(newAcct.max_dd_pct),
        saved_key_id: attachSavedId,
        confirm_code: attachSavedId ? newAcctConfirmCode.trim() || undefined : undefined,
      })
      const wasForLive = creatingForLive
      setShowCreateAcct(false)
      setCreatingForLive(false)
      setNewAcctSavedKeyId('')
      setNewAcctConfirmCode('')
      setNewAcct((p) => ({ ...p, name: '' }))
      await loadAllData()
      const createdAcct = createdRes?.account
      const reusedMeta = createdRes?.reused_key
      if (reusedMeta && createdAcct) {
        if (wasForLive) setAccountsZone('LIVE')
        notifyToast(
          'success',
          `✅ Đã tạo ví & tự động gắn lại API Key ${reusedMeta.api_key_mask} (không cần tạo mới trên Binance)! Bấm Test Binance để kiểm tra.`,
        )
      } else if (wasForLive && createdAcct && isBinanceAccount(createdAcct)) {
        setAccountsZone('LIVE')
        notifyToast('success', 'Đã tạo khung ví Trade Thật! Bước tiếp theo: chọn Key đã lưu hoặc gắn API Key LIVE từ binance.com.')
        setVaultAcct(createdAcct)
        setVaultForm({
          api_key: '',
          api_secret: '',
          passphrase: '',
          key_label: 'Binance LIVE',
          permissions_note: 'LIVE Futures Only (No Withdraw)',
          confirm_code: '',
        })
      } else {
        if (wasForLive) setAccountsZone('LIVE')
        notifyToast('success', 'Đã tạo tài khoản Bot mới!')
      }
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleSaveEditAccount = async (e) => {
    e.preventDefault()
    if (!editingAcct) return
    try {
      const res = await botUpdateAccount(editingAcct.id, {
        name: editingAcct.name,
        mode: editingAcct.mode,
        strategy: editingAcct.strategy,
        direction: editingAcct.direction,
        capital_usd: Number(editingAcct.capital_usd),
        leverage: Number(editingAcct.leverage),
        risk_per_trade_pct: Number(editingAcct.risk_per_trade_pct ?? 2.5),
        max_slots: Number(editingAcct.max_slots),
        max_same_dir_slots: Number(editingAcct.max_same_dir_slots ?? editingAcct.max_slots),
        cooldown_bars: Number(editingAcct.cooldown_bars ?? 2),
        spike_guard_atr: Number(editingAcct.spike_guard_atr ?? 0),
        entry_style: editingAcct.entry_style || 'LIMIT_RETEST_CLOSE',
        use_partial_tp_runner: Boolean(editingAcct.use_partial_tp_runner ?? true),
        sync_exchange_balance: Boolean(editingAcct.sync_exchange_balance ?? true),
        order_type: editingAcct.order_type,
        max_funding_rate_8h: Number(editingAcct.max_funding_rate_8h),
        daily_max_loss_pct: Number(editingAcct.daily_max_loss_pct),
        max_dd_pct: Number(editingAcct.max_dd_pct),
        ...(editingAcct.clear_circuit_breaker ? { circuit_breaker_reason: '' } : {}),
        confirm_code: editingAcct.confirm_code || undefined,
      })
      const saved = res?.account
      if (saved) {
        setOverview((prev) =>
          prev
            ? { ...prev, accounts: (prev.accounts || []).map((a) => (a.id === saved.id ? saved : a)) }
            : prev,
        )
      }
      setEditingAcct(null)
      await loadAllData()
      notifyToast(
        'success',
        `Đã lưu thay đổi cho "${saved?.name || editingAcct.name}" (Chế độ: ${saved?.mode || editingAcct.mode})!`,
      )
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleQuickSwitchToTestnet = async (acct) => {
    try {
      const res = await botUpdateAccount(acct.id, { mode: 'TESTNET' })
      const saved = res?.account
      if (saved) {
        setOverview((prev) =>
          prev
            ? { ...prev, accounts: (prev.accounts || []).map((a) => (a.id === saved.id ? saved : a)) }
            : prev,
        )
      }
      setTestResultModal(null)
      await loadAllData()
      notifyToast('success', `✅ Đã chuyển "${acct.name}" sang chế độ TESTNET (DEMO)! Bot sẽ tự khớp lệnh lên Binance Demo.`)
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleDeleteAcct = (acct) => {
    const needPin = isLiveWallet(acct) && Boolean(user?.totp_enabled || user?.pin_configured)
    setConfirmCode('')
    setConfirmDialog({
      title: 'Xóa tài khoản Bot?',
      message: `Bạn có chắc muốn xóa tài khoản "${acct.name}" khỏi danh sách? Cấu hình ví sẽ bị xóa, nhưng API Key Binance đã lưu trong Kho Key tái sử dụng vẫn được giữ an toàn (AES-256-GCM) để bạn dùng lại cho ví mới.`,
      confirmLabel: 'Xóa tài khoản',
      danger: true,
      requirePin: needPin,
      onConfirm: async (pin) => {
        await botDeleteAccount(acct.id, pin)
        await loadAllData()
        notifyToast('info', `Đã xóa tài khoản ${acct.name} (API Key trong Kho Key vẫn được giữ lại để dùng sau).`)
      },
    })
  }

  const handleGenerateEd25519 = async () => {
    setEd25519Busy(true)
    try {
      const res = await botGenerateEd25519Keypair()
      setEd25519PubKey(res.public_key_pem || '')
      setVaultForm((p) => ({
        ...p,
        api_secret: res.private_key_pem || '',
        permissions_note: p.permissions_note?.includes('Ed25519')
          ? p.permissions_note
          : 'LIVE Futures Ed25519 (No Withdraw)',
      }))
      notifyToast('success', 'Đã tạo cặp khóa Ed25519! Hãy copy Public Key dán lên Binance (Self-generated) rồi dán API Key về đây.')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setEd25519Busy(false)
    }
  }

  const handleSaveVault = async (e) => {
    e.preventDefault()
    if (!vaultAcct) return
    try {
      const res = await botSaveCredentials(vaultAcct.id, vaultForm)
      setVaultAcct(null)
      setEd25519PubKey('')
      setVaultForm({
        api_key: '',
        api_secret: '',
        passphrase: '',
        key_label: '',
        permissions_note: 'Trade-Only (No Withdraw)',
        confirm_code: '',
      })
      await loadAllData()
      notifyToast('success', res.message || 'Đã mã hóa AES-256-GCM thành công!')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleReuseSavedKey = async (savedKey) => {
    if (!vaultAcct) return
    if ((user?.totp_enabled || user?.pin_configured) && !vaultForm.confirm_code.trim()) {
      notifyToast('error', 'Vui lòng nhập mã PIN hoặc mã 6 số 2FA ở ô xác nhận phía trên trước khi gắn Key đã lưu.')
      return
    }
    setReuseBusyId(savedKey.id)
    try {
      const res = await botReuseSavedKey(vaultAcct.id, {
        saved_key_id: savedKey.id,
        confirm_code: vaultForm.confirm_code.trim() || undefined,
      })
      setVaultAcct(null)
      setEd25519PubKey('')
      setVaultForm({
        api_key: '',
        api_secret: '',
        passphrase: '',
        key_label: '',
        permissions_note: 'Trade-Only (No Withdraw)',
        confirm_code: '',
      })
      await loadAllData()
      notifyToast('success', res.message || `Đã gắn lại API Key ${savedKey.api_key_mask} thành công!`)
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setReuseBusyId('')
    }
  }

  const handleDeleteSavedKey = (savedKey) => {
    if ((user?.totp_enabled || user?.pin_configured) && !vaultForm.confirm_code.trim()) {
      notifyToast('error', 'Vui lòng nhập mã PIN hoặc mã 6 số 2FA ở ô xác nhận trước khi xóa vĩnh viễn Key khỏi Kho.')
      return
    }
    setConfirmDialog({
      title: 'Xóa vĩnh viễn API Key khỏi Kho?',
      message: `Xóa bản sao mã hóa của ${savedKey.api_key_mask} (${savedKey.key_label} · ${savedKey.env}) khỏi Kho Key tái sử dụng? Các ví hiện đang gắn Key này vẫn chạy bình thường, nhưng bạn sẽ không thể chọn lại Key này 1 chạm cho ví mới nữa.`,
      confirmLabel: 'Xóa khỏi Kho',
      danger: true,
      onConfirm: async () => {
        await botDeleteSavedKey(savedKey.id, vaultForm.confirm_code.trim())
        await loadAllData()
        notifyToast('info', `Đã xóa ${savedKey.api_key_mask} khỏi Kho Key tái sử dụng.`)
      },
    })
  }

  const handleDeleteVault = (acct) => {
    const needPin = isLiveWallet(acct) && Boolean(user?.totp_enabled || user?.pin_configured)
    setConfirmCode('')
    setConfirmDialog({
      title: 'Gỡ API Key khỏi ví này?',
      message: `Gỡ API Key đang gắn trên ví "${acct.name}"? Ví sẽ không đặt lệnh sàn nữa, nhưng bản sao mã hóa trong Kho Key tái sử dụng vẫn được giữ an toàn để bạn gắn lại 1 chạm bất cứ lúc nào.`,
      confirmLabel: 'Gỡ khỏi ví',
      danger: true,
      requirePin: needPin,
      onConfirm: async (pin) => {
        await botDeleteCredentials(acct.id, pin)
        await loadAllData()
        notifyToast('info', 'Đã gỡ API Key khỏi ví (bản sao trong Kho Key vẫn được giữ lại).')
      },
    })
  }

  const handleTestExchange = async (acct) => {
    setTestingAcctId(acct.id)
    try {
      const res = await botTestExchange(acct.id)
      setTestResultModal({
        ok: true,
        acct,
        accountName: acct.name,
        environment: res.environment || 'BINANCE FUTURES',
        balance: res.usdt_wallet_balance,
        available: res.usdt_available_balance,
        openCount: Array.isArray(res.open_exchange_positions) ? res.open_exchange_positions.length : 0,
        withdrawWarning: res.withdraw_warning || '',
        hedgeModeWarning: res.hedge_mode_warning || '',
        message: res.message,
        tips: [],
      })
    } catch (err) {
      const errMsg = extractApiError(err)
      const lower = errMsg.toLowerCase()
      const tips = []
      if (lower.includes('451') || lower.includes('restricted') || lower.includes('eligibility')) {
        tips.push('Máy chủ Vercel đang đặt ở Mỹ nên bị Binance chặn vùng (HTTP 451).')
        tips.push('Cách sửa 15 giây: Vào Vercel → stock-chart-c3m6 → Settings → Functions → Function Region → đổi sang Singapore (sin1) → bấm Save rồi Redeploy!')
      } else if (lower.includes('-2015') || lower.includes('invalid api-key') || lower.includes('permissions')) {
        tips.push('Kiểm tra bạn đã tạo đúng loại Self-generated (Ed25519) — hoặc HMAC có IP tĩnh — và đã tích bật quyền ✅ Enable Futures chưa.')
        tips.push('Kiểm tra không gắn nhầm Key Demo (demo.binance.com) sang ví LIVE (binance.com) hoặc ngược lại.')
        tips.push('Nếu trên Binance có bật giới hạn IP (IP Whitelist) thì tạm bỏ giới hạn IP khi test trên Vercel.')
      } else if (lower.includes('-1022') || lower.includes('signature')) {
        tips.push('Secret Key bị thiếu ký tự hoặc dính khoảng trắng khi copy. Hãy tạo Key mới và copy bằng nút Copy của Binance.')
      } else if (lower.includes('exness') || lower.includes('vàng')) {
        tips.push('Ví Vàng/Bạc (XAUUSD, XAGUSD) chạy trên Exness CFD — không kết nối qua API Binance.')
      } else {
        tips.push('Kiểm tra lại API Key & Secret Key, đảm bảo đã tích Enable Reading + Enable Futures (tắt Withdrawals).')
      }
      setTestResultModal({
        ok: false,
        accountName: acct.name,
        environment: acct.mode === 'LIVE' ? 'BINANCE FUTURES LIVE' : 'BINANCE FUTURES TESTNET',
        message: errMsg,
        tips,
      })
    } finally {
      setTestingAcctId('')
    }
  }

  const handleSyncExchange = async (acct) => {
    setSyncingAcctId(acct.id)
    try {
      const res = await botSyncExchange(acct.id)
      const s = res.sync || {}
      if (res.account) {
        setOverview((prev) =>
          prev
            ? { ...prev, accounts: (prev.accounts || []).map((a) => (a.id === res.account.id ? res.account : a)) }
            : prev,
        )
      }
      await loadAllData()
      const flowText =
        s.flow_event === 'DEPOSIT'
          ? ` · Nạp thêm +${fmtUsd(s.balance_delta)}`
          : s.flow_event === 'WITHDRAWAL'
          ? ` · Rút bớt -${fmtUsd(Math.abs(s.balance_delta || 0))}`
          : ''
      const extras = []
      if (s.closed_externally > 0) extras.push(`đối soát đóng ${s.closed_externally} lệnh`)
      if (s.sl_restored > 0) extras.push(`khôi phục ${s.sl_restored} SL sàn`)
      notifyToast(
        'success',
        `🔄 Đã đồng bộ Binance: Số dư ${fmtUsd(s.usdt_wallet_balance)} (Khả dụng ${fmtUsd(s.usdt_available_balance)})${flowText}${extras.length ? ` · ${extras.join(', ')}` : ''}.`,
      )
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setSyncingAcctId('')
    }
  }

  const handleAdjustBalanceSubmit = async (e) => {
    e.preventDefault()
    if (!balanceModalAcct) return
    const amt = Number(balanceForm.amount_usd)
    if (!Number.isFinite(amt) || amt <= 0) {
      notifyToast('error', 'Vui lòng nhập số tiền USD hợp lệ (> 0).')
      return
    }
    setBalanceBusy(true)
    try {
      const res = await botAdjustBalance(balanceModalAcct.id, {
        action: balanceForm.action,
        amount_usd: amt,
        note: balanceForm.note.trim(),
        confirm_code: balanceForm.confirm_code?.trim() || undefined,
      })
      if (res.account) {
        setOverview((prev) =>
          prev
            ? { ...prev, accounts: (prev.accounts || []).map((a) => (a.id === res.account.id ? res.account : a)) }
            : prev,
        )
      }
      setBalanceModalAcct(null)
      setBalanceForm({ action: 'DEPOSIT', amount_usd: '', note: '', confirm_code: '' })
      await loadAllData()
      notifyToast('success', res.message || 'Đã cập nhật số dư vốn thành công!')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setBalanceBusy(false)
    }
  }

  const runAutoAllocate = async ({
    zone = allocZone,
    mode = allocMode,
    total = allocTotalUsd,
    exness = allocExnessUsd,
    binance = allocBinanceUsd,
    syncFirst = false,
    apply = false,
  } = {}) => {
    setAllocBusy(true)
    try {
      const payload = {
        zone,
        allocation_mode: mode,
        sync_first: syncFirst,
        apply_changes: apply,
        ...(apply && zone === 'LIVE' && allocConfirmCode.trim() ? { confirm_code: allocConfirmCode.trim() } : {}),
      }
      if (mode === 'CUSTOM_TOTAL' && Number(total) > 0) {
        payload.total_capital_usd = Number(total)
      }
      if (mode === 'SYNCED_PER_EXCHANGE') {
        if (exness !== '' && Number(exness) >= 0) payload.exness_total_usd = Number(exness)
        if (binance !== '' && Number(binance) >= 0) payload.binance_total_usd = Number(binance)
      }
      const res = await botAutoAllocate(payload)
      setAllocPreview(res)
      if (!apply && syncFirst) {
        setAllocExnessUsd(String(res.observed?.exness_usd ?? 0))
        setAllocBinanceUsd(String(res.observed?.binance_usd ?? 0))
        setAllocTotalUsd(String(res.observed?.total_usd ?? 0))
      }
      if (apply) {
        setAllocModalOpen(false)
        setAllocConfirmCode('')
        await loadAllData()
        notifyToast('success', res.message || 'Đã tự động chia vốn tối ưu vào các ví!')
      }
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setAllocBusy(false)
    }
  }

  const handleOpenAutoAllocate = () => {
    const z = accountsZone === 'LIVE' ? 'LIVE' : 'TEST'
    setAllocZone(z)
    setAllocMode('SYNCED_PER_EXCHANGE')
    setAllocExnessUsd('')
    setAllocBinanceUsd('')
    setAllocTotalUsd('')
    setAllocConfirmCode('')
    setAllocModalOpen(true)
    runAutoAllocate({ zone: z, mode: 'SYNCED_PER_EXCHANGE', exness: '', binance: '', total: '', syncFirst: true, apply: false })
  }

  const handleGenerateMt5Token = async (e) => {
    e.preventDefault()
    if (!mt5ModalAcct) return
    setMt5Busy(true)
    try {
      const res = await botGenerateMt5Token(mt5ModalAcct.id, mt5ConfirmCode.trim())
      setMt5GeneratedToken(res.bridge_token || '')
      setMt5ConfirmCode('')
      if (res.account) {
        setMt5ModalAcct(res.account)
        setOverview((prev) =>
          prev
            ? { ...prev, accounts: (prev.accounts || []).map((a) => (a.id === res.account.id ? res.account : a)) }
            : prev,
        )
      }
      await loadAllData()
      notifyToast('success', res.message || 'Đã tạo Token Cầu nối Exness MT5 EA!')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setMt5Busy(false)
    }
  }

  const handleRevokeMt5Token = (acct) => {
    const needPin = isLiveWallet(acct) && Boolean(user?.totp_enabled || user?.pin_configured)
    setConfirmCode('')
    setConfirmDialog({
      title: 'Thu hồi Token Cầu nối Exness MT5?',
      message: `EA MT5 đang chạy trên ví "${acct.name}" sẽ mất kết nối ngay lập tức và toàn bộ lệnh đang chờ sẽ bị hủy.`,
      confirmLabel: 'Thu hồi Token',
      danger: true,
      requirePin: needPin,
      onConfirm: async (pin) => {
        const res = await botRevokeMt5Token(acct.id, pin)
        setMt5GeneratedToken('')
        if (res.account) setMt5ModalAcct(res.account)
        await loadAllData()
        notifyToast('info', 'Đã thu hồi Token Cầu nối MT5.')
      },
    })
  }

  const handleDownloadMt5Ea = async (acct) => {
    try {
      const src = await botDownloadMt5Ea(acct.id)
      const blob = new Blob([src], { type: 'text/plain;charset=utf-8' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = 'VNStockPro_Exness_Bridge.mq5'
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      URL.revokeObjectURL(url)
      notifyToast('success', 'Đã tải file VNStockPro_Exness_Bridge.mq5! Copy vào thư mục MQL5/Experts/ trên Exness MT5.')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleToggleScheduler = async () => {
    const next = !(scheduler?.enabled ?? true)
    const needPin = Boolean(user?.totp_enabled || user?.pin_configured)
    if (needPin) {
      setConfirmCode('')
      setConfirmDialog({
        title: next ? 'Bật quét tự động 24/7?' : 'Tạm tắt quét tự động 24/7?',
        message: next ? 'Bot sẽ tiếp tục quét nến và khớp lệnh tự động.' : 'Bot sẽ dừng mở lệnh mới (các SL/TP đã đặt trên sàn vẫn giữ nguyên).',
        confirmLabel: next ? 'Bật Auto 24/7' : 'Tắt Auto 24/7',
        danger: !next,
        requirePin: true,
        onConfirm: async (pin) => {
          const res = await botToggleScheduler(next, pin)
          setScheduler(res.scheduler)
          notifyToast('info', next ? 'Đã BẬT quét tự động 24/7 theo giờ đóng nến!' : 'Đã TẠM TẮT quét tự động 24/7.')
        },
      })
      return
    }
    try {
      const res = await botToggleScheduler(next)
      setScheduler(res.scheduler)
      notifyToast('info', next ? 'Đã BẬT quét tự động 24/7 theo giờ đóng nến!' : 'Đã TẠM TẮT quét tự động 24/7.')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleClosePosition = (pos) => {
    const acctMatch = (overview?.accounts || []).find((a) => a.id === pos.account_id)
    const needPin = Boolean(acctMatch && isLiveWallet(acctMatch) && (user?.totp_enabled || user?.pin_configured))
    setConfirmCode('')
    setConfirmDialog({
      title: `Đóng tay lệnh ${pos.side} ${pos.symbol}?`,
      message: `Xác nhận đóng ngay vị thế ${pos.side} ${pos.symbol} (${pos.account_name || ''}) ở giá thị trường hiện tại?`,
      confirmLabel: 'Đóng vị thế',
      danger: true,
      requirePin: needPin,
      onConfirm: async (pin) => {
        const res = await botClosePosition(pos.id, pin)
        await loadAllData()
        await loadSecondaryTab('positions')
        notifyToast('success', `Đã đóng lệnh ${pos.side} ${pos.symbol} (${fmtUsd(res.closed?.realized_pnl_usd, true)}).`)
      },
    })
  }

  const handleConfirmPanic = async (e) => {
    e.preventDefault()
    if (!panicTarget) return
    setPanicBusy(true)
    try {
      const hasSecretCheck = Boolean(user?.totp_enabled || user?.pin_configured)
      const res = await botPanicClose({
        account_id: panicTarget.accountId || null,
        confirm_code: hasSecretCheck ? panicCode.trim() : null,
        confirm_text: hasSecretCheck ? null : panicCode.trim(),
      })
      setPanicTarget(null)
      setPanicCode('')
      await loadAllData()
      await loadSecondaryTab(activeTab)
      notifyToast('success', res.message || 'Đã kích hoạt PANIC CLOSE!')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setPanicBusy(false)
    }
  }

  const handleSaveTelegram = async (e) => {
    e.preventDefault()
    setTgBusy(true)
    try {
      const res = await botSaveTelegram({
        bot_token: tgForm.bot_token.trim() || null,
        chat_id: tgForm.chat_id.trim(),
        notify_security: tgForm.notify_security,
        notify_signals: tgForm.notify_signals,
        notify_trades: tgForm.notify_trades,
        confirm_code: tgForm.confirm_code.trim() || null,
      })
      setUser(res.user)
      setTgForm((prev) => ({ ...prev, bot_token: '', confirm_code: '' }))
      notifyToast('success', res.message || 'Đã lưu cấu hình Telegram!')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setTgBusy(false)
    }
  }

  const handleTestTelegram = async () => {
    setTgBusy(true)
    try {
      const res = await botTestTelegram({
        bot_token: tgForm.bot_token.trim() || null,
        chat_id: tgForm.chat_id.trim() || null,
      })
      notifyToast('success', res.message || 'Đã gửi tin test Telegram thành công!')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    } finally {
      setTgBusy(false)
    }
  }

  const handleStartTotpSetup = async () => {
    try {
      const res = await botSetupTotp()
      setTotpSetup(res)
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleOpen2faGuide = async () => {
    setActiveTab('security')
    loadSecondaryTab('security')
    if (!user?.totp_enabled && !totpSetup) {
      await handleStartTotpSetup()
    }
  }

  const handleOpenTelegramGuide = () => {
    setActiveTab('signals')
    loadSecondaryTab('signals')
  }

  const handleEnableTotp = async (e) => {
    e.preventDefault()
    try {
      const res = await botEnableTotp(totpVerifyCode.trim())
      setUser((u) => (u ? { ...u, totp_enabled: true } : u))
      setTotpVerifyCode('')
      setTotpSetup(null)
      notifyToast('success', res.message || 'Đã bật 2FA thành công!')
      loadSecondaryTab('security')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleSavePin = async (e) => {
    e.preventDefault()
    try {
      const res = await botSetPin(pinForm.current_password, pinForm.new_pin)
      setUser((u) => (u ? { ...u, pin_configured: true } : u))
      setPinForm({ current_password: '', new_pin: '' })
      notifyToast('success', res.message || 'Đã cập nhật mã PIN!')
      loadSecondaryTab('security')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleRequestResetOtp = async (e) => {
    e.preventDefault()
    setAuthBusy(true)
    setAuthError('')
    setResetInfoMsg('')
    try {
      const res = await botForgotPassword(authEmail.trim(), resetChannel)
      setResetRequiresTotp(Boolean(res.requires_totp))
      setResetInfoMsg(res.message || 'Đã gửi mã PIN 6 số! Kiểm tra hộp thư Gmail (kể cả mục Spam).')
      setAuthView('forgot_reset')
    } catch (err) {
      setAuthError(extractApiError(err))
    } finally {
      setAuthBusy(false)
    }
  }

  const handleConfirmResetPassword = async (e) => {
    e.preventDefault()
    setAuthError('')
    if (resetNewPwd !== resetConfirmPwd) {
      setAuthError('Mật khẩu xác nhận không khớp.')
      return
    }
    setAuthBusy(true)
    try {
      const res = await botResetPassword({
        email: authEmail.trim(),
        otp_code: resetOtp.trim(),
        new_password: resetNewPwd,
        totp_code: resetTotp.trim() || null,
      })
      setResetOtp('')
      setResetNewPwd('')
      setResetConfirmPwd('')
      setResetTotp('')
      setAuthPassword('')
      setAuthView('login')
      setResetInfoMsg(res.message || 'Đặt lại mật khẩu thành công! Hãy đăng nhập bằng mật khẩu mới.')
    } catch (err) {
      setAuthError(extractApiError(err))
    } finally {
      setAuthBusy(false)
    }
  }

  const handleChangePassword = async (e) => {
    e.preventDefault()
    if (pwdForm.new_password !== pwdForm.confirm_password) {
      notifyToast('error', 'Mật khẩu mới nhập lại không khớp.')
      return
    }
    try {
      const res = await botChangePassword(pwdForm.current_password, pwdForm.new_password)
      setPwdForm({ current_password: '', new_password: '', confirm_password: '' })
      notifyToast('success', res.message || 'Đã đổi mật khẩu thành công!')
      loadSecondaryTab('security')
    } catch (err) {
      notifyToast('error', extractApiError(err))
    }
  }

  const handleLogoutAll = () => {
    setConfirmDialog({
      title: 'Đăng xuất toàn bộ thiết bị?',
      message: 'Tất cả phiên đăng nhập Bot Workspace trên máy tính và điện thoại sẽ bị thu hồi ngay lập tức (kênh Telegram 24/7 vẫn chạy bình thường).',
      confirmLabel: 'Đăng xuất tất cả',
      danger: true,
      onConfirm: async () => {
        await botLogoutAll()
        setBotToken('')
        setUser(null)
        notifyToast('info', 'Đã thu hồi toàn bộ phiên đăng nhập trên mọi thiết bị.')
      },
    })
  }

  const handleResetEditToDefaults = () => {
    if (!editingAcct) return
    const st = STRATEGY_META[editingAcct.strategy] || STRATEGY_META.bot_gold_4h1d_keltner
    setEditingAcct((p) => ({
      ...p,
      direction: st.defaultDirection || 'BOTH',
      order_type: st.defaultOrderType || 'LIMIT_MAKER',
      leverage: st.defaultLeverage ?? 2,
      risk_per_trade_pct: st.defaultRiskPct ?? 2.5,
      max_slots: st.defaultSlots ?? 5,
      max_same_dir_slots: st.defaultSameDir ?? 3,
      cooldown_bars: st.defaultCooldown ?? 2,
      spike_guard_atr: st.defaultSpikeGuard ?? 0,
      entry_style: st.defaultEntryStyle || 'LIMIT_RETEST_CLOSE',
      use_partial_tp_runner: st.defaultPartialRunner ?? true,
      max_funding_rate_8h: st.defaultFunding ?? 0.0005,
      daily_max_loss_pct: st.defaultDailyMaxLoss ?? 6,
      max_dd_pct: st.defaultMaxDd ?? 22,
    }))
    notifyToast('info', 'Đã khôi phục bộ tham số mặc định chuẩn theo Backtest! Bấm "Lưu thay đổi" để áp dụng.')
  }

  const handleJumpChart = (symbol, timeframe = '4h', posObj = null) => {
    if (posObj && onApplyTradeSetup && Number(posObj.entry_price) > 0) {
      const side = String(posObj.side || 'LONG').toUpperCase()
      const ep = Number(posObj.entry_price)
      const rawSl = Number(posObj.hard_stop_price || posObj.stop_loss_price || 0)
      const isLong = side === 'LONG'
      const sl = rawSl > 0 ? rawSl : isLong ? ep * 0.97 : ep * 1.03
      const risk = Math.max(Math.abs(ep - sl), ep * 0.005)
      const rawTp = Number(posObj.take_profit_price || 0)
      const tp1 = rawTp > 0 ? rawTp : isLong ? ep + 1.5 * risk : Math.max(ep * 0.1, ep - 2.5 * risk)
      const tp2 = isLong ? ep + 3.0 * risk : Math.max(ep * 0.05, rawTp > 0 ? rawTp : ep - 4.0 * risk)
      const slPct = Number((((isLong ? (ep - sl) : (sl - ep)) / Math.max(ep, 1e-9)) * 100).toFixed(2))
      const tp1Pct = Number(((Math.abs(tp1 - ep) / Math.max(ep, 1e-9)) * 100).toFixed(2))
      const tp2Pct = Number(((Math.abs(tp2 - ep) / Math.max(ep, 1e-9)) * 100).toFixed(2))
      const rrTp2 = Number((Math.abs(tp2 - ep) / Math.max(risk, 1e-9)).toFixed(2))
      onApplyTradeSetup({
        symbol,
        interval: timeframe,
        strategyLabel: STRATEGY_META[posObj.strategy]?.shortLabel || 'Bot Auto',
        trade_setup: {
          side,
          status: isLong ? 'BUY_ZONE' : 'SHORT_ZONE',
          status_label: `Vị thế ${side} đang mở`,
          entry_low: ep,
          entry_high: ep,
          stop_loss: sl,
          tp1,
          tp2,
          sl_pct: slPct,
          tp1_pct: tp1Pct,
          tp2_pct: tp2Pct,
          rr_tp2: rrTp2,
          note: `Lệnh LIVE/Bot ${side} x${posObj.leverage || 1} · Vào ${ep} · SL ${sl || '—'} · uPnL ${fmtUsd(posObj.unrealized_pnl_usd, true)}`,
        },
      })
    } else if (onOpenChartSymbol) {
      onOpenChartSymbol(symbol, timeframe)
    }
    onClose?.()
  }

  const handleExportJournalCsv = () => {
    const rows = Array.isArray(liveAnalytics?.journal_rows) ? liveAnalytics.journal_rows : []
    if (rows.length === 0) {
      notifyToast('info', 'Chưa có giao dịch đã đóng nào để xuất CSV.')
      return
    }
    const headers = [
      'ID', 'TaiKhoan', 'CheDo', 'ChienLuoc', 'Ma', 'Chieu',
      'GiaVao', 'GiaDong', 'KhoiLuong', 'DonBay',
      'PnL_USD', 'PnL_Pct', 'Phi_USD', 'Funding_USD', 'MoLuc', 'DongLuc', 'LyDoDong',
    ]
    const esc = (v) => {
      let s = String(v ?? '')
      if (/^[=+\-@\t\r]/.test(s) && !/^-?\d+(\.\d+)?$/.test(s)) {
        s = "'" + s
      }
      s = s.replace(/"/g, '""')
      return /[",\n\r]/.test(s) ? `"${s}"` : s
    }
    const csvLines = [
      headers.join(','),
      ...rows.map((r) =>
        [
          r.id, r.account_name, r.mode, r.strategy, r.symbol, r.side,
          r.entry_price, r.exit_price, r.qty, r.leverage,
          r.realized_pnl_usd, r.realized_pnl_pct, r.fee_paid_usd, r.funding_paid_usd,
          r.opened_at, r.closed_at, r.exit_reason,
        ]
          .map(esc)
          .join(',')
      ),
    ]
    const blob = new Blob(['\uFEFF' + csvLines.join('\r\n')], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `bot_v34_journal_${(liveAnalytics?.zone || 'ALL').toLowerCase()}_${new Date().toISOString().slice(0, 10)}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    notifyToast('success', `Đã xuất ${rows.length} giao dịch ra file CSV (mở trực tiếp bằng Excel)!`)
  }

  const handleToggleTelegramWebhook = async (enable) => {
    setTgWebhookBusy(true)
    try {
      const origin = typeof window !== 'undefined' ? window.location.origin : ''
      const res = await botSetupTelegramWebhook(enable, origin, tgForm?.confirm_code?.trim() || '')
      notifyToast('success', res.message || (enable ? 'Đã bật Webhook 2 chiều!' : 'Đã tắt Webhook.'))
    } catch (err) {
      notifyToast('error', extractApiError(err, 'Không thể cập nhật Webhook Telegram.'))
    } finally {
      setTgWebhookBusy(false)
    }
  }

  const fmtVndShort = (val) => {
    const num = Number(val || 0)
    const sign = num > 0 ? '+' : num < 0 ? '-' : ''
    const av = Math.abs(num)
    if (av >= 1e9) return `${sign}${(av / 1e9).toFixed(2)} tỷ`
    if (av >= 1e6) return `${sign}${(av / 1e6).toFixed(2)} tr`
    return `${sign}${Math.round(av).toLocaleString('vi-VN')}đ`
  }

  const handleRefreshVnHoldings = async () => {
    setVnLoading(true)
    try {
      const res = await botListVnHoldings()
      setVnHoldingsData(res)
      notifyToast('success', `Đã cập nhật giá, ATR(14) & đường Chandelier cho ${res?.summary?.open_count || 0} mã VN!`)
    } catch (err) {
      notifyToast('error', extractApiError(err, 'Không tải được dữ liệu Trợ lý VN.'))
    } finally {
      setVnLoading(false)
    }
  }

  const handleCreateVnHolding = async (e) => {
    e.preventDefault()
    if (!vnForm.symbol.trim() || !vnForm.entry_price || !vnForm.qty) return
    setVnSaving(true)
    try {
      const res = await botCreateVnHolding({
        symbol: vnForm.symbol.trim().toUpperCase(),
        entry_price: Number(vnForm.entry_price),
        qty: Number(vnForm.qty),
        buy_date: vnForm.buy_date || null,
        sl_pct: Number(vnForm.sl_pct || 7),
        be_trigger_pct: Number(vnForm.be_trigger_pct || 5),
        be_lock_pct: Number(vnForm.be_lock_pct || 0.5),
        trail_atr_mult: Number(vnForm.trail_atr_mult || 2.0),
        note: vnForm.note || '',
      })
      if (res?.data) setVnHoldingsData(res.data)
      setVnForm((p) => ({ ...p, symbol: '', entry_price: '', note: '' }))
      setVnFormOpen(false)
      notifyToast('success', `Đã thêm ${res?.holding?.symbol || vnForm.symbol.toUpperCase()} vào Trợ lý Thoát lệnh VN!`)
    } catch (err) {
      notifyToast('error', extractApiError(err, 'Không thể thêm mã nắm giữ VN.'))
    } finally {
      setVnSaving(false)
    }
  }

  const handleCloseVnHolding = async (e) => {
    e.preventDefault()
    if (!vnClosingItem) return
    setVnSaving(true)
    try {
      const res = await botUpdateVnHolding(vnClosingItem.id, {
        status: 'CLOSED',
        exit_price: Number(vnClosePrice || vnClosingItem.current_price || vnClosingItem.entry_price),
        exit_reason: vnCloseReason || 'Chốt tay',
      })
      if (res?.data) setVnHoldingsData(res.data)
      setVnClosingItem(null)
      notifyToast('success', `Đã chốt sổ vị thế VN ${vnClosingItem.symbol}!`)
    } catch (err) {
      notifyToast('error', extractApiError(err, 'Không thể chốt vị thế VN.'))
    } finally {
      setVnSaving(false)
    }
  }

  const handleDeleteVnHolding = (item) => {
    setConfirmCode('')
    setConfirmDialog({
      title: `Xóa mã VN ${item.symbol}?`,
      message: `Xóa ${item.symbol} khỏi danh sách theo dõi Trợ lý Cổ phiếu VN?`,
      confirmLabel: 'Xóa mã',
      danger: true,
      onConfirm: async () => {
        const res = await botDeleteVnHolding(item.id)
        if (res?.data) setVnHoldingsData(res.data)
        notifyToast('info', `Đã xóa ${item.symbol} khỏi danh sách theo dõi VN.`)
      },
    })
  }

  const handleSendVnTelegram = async () => {
    setVnTgBusy(true)
    try {
      const res = await botSendVnHoldingsTelegram()
      if (res?.data) setVnHoldingsData(res.data)
      notifyToast('success', res?.message || 'Đã gửi báo cáo Trợ lý Cổ phiếu VN sang Telegram!')
    } catch (err) {
      notifyToast('error', extractApiError(err, 'Không thể gửi báo cáo VN sang Telegram.'))
    } finally {
      setVnTgBusy(false)
    }
  }

  const handleJumpVnChart = (h) => {
    if (onApplyTradeSetup && Number(h.entry_price) > 0) {
      // KLineChart renders VN equities in full VND (e.g., 27,500), while vn_holdings stores thousands VND (27.50)
      const toChartVnd = (v) => {
        const n = Number(v || 0)
        return n > 0 && n < 1000 ? Math.round(n * 1000) : n
      }
      const ep = toChartVnd(h.entry_price)
      const effStop = toChartVnd(h.effective_stop || h.hard_close_sl || Number(h.entry_price) * 0.93)
      const beTrig = toChartVnd(h.be_trigger_price || Number(h.entry_price) * 1.05)
      const peakRef = Math.max(toChartVnd(h.peak_price || h.entry_price), Math.round(ep * 1.15))
      const risk = Math.max(Math.abs(ep - effStop), ep * 0.01)
      const slPct = Number((((ep - effStop) / Math.max(ep, 1)) * 100).toFixed(2))
      const tp1Pct = Number((((beTrig - ep) / Math.max(ep, 1)) * 100).toFixed(2))
      const tp2Pct = Number((((peakRef - ep) / Math.max(ep, 1)) * 100).toFixed(2))
      const rrTp2 = Number(((peakRef - ep) / risk).toFixed(2))
      onApplyTradeSetup({
        symbol: h.symbol,
        interval: '1D',
        strategyLabel: 'Trợ lý VN (Chandelier 2.0×ATR)',
        trade_setup: {
          side: 'LONG',
          status: h.severity === 'danger' ? 'SELL_ZONE' : 'BUY_ZONE',
          status_label: h.signal_label,
          entry_low: ep,
          entry_high: ep,
          stop_loss: effStop,
          tp1: beTrig,
          tp2: peakRef,
          sl_pct: slPct,
          tp1_pct: tp1Pct,
          tp2_pct: tp2Pct,
          rr_tp2: rrTp2,
          note: `${h.symbol} · Vốn ${Number(h.entry_price).toFixed(2)} · Chặn ${h.stop_source_label}: ${Number(h.effective_stop).toFixed(2)} · ${h.t25_label} · Ròng ${h.net_pnl_pct >= 0 ? '+' : ''}${h.net_pnl_pct}%`,
        },
      })
    } else if (onOpenChartSymbol) {
      onOpenChartSymbol(h.symbol, '1D')
    }
    onClose?.()
  }

  const accounts = overview?.accounts || []
  const summary = overview?.summary || {}

  // -------------------------------------------------------------------------
  // RENDER: Auth Gate (Zero-Trust Entry)
  // -------------------------------------------------------------------------
  if (bootLoading || !user) {
    return (
      <div className={`tv-bot-workspace ${isMobile ? 'is-mobile' : ''}`}>
        <div className="tv-bot-topbar">
          <button type="button" className="tv-bot-back-btn" onClick={onClose}>
            <ArrowLeft size={16} />
            <span>Quay lại Biểu đồ</span>
          </button>
          <div className="tv-bot-brand">
            <Bot size={18} color="#38bdf8" />
            <span>{isMobile ? 'Bot 2 Chiều · Vault' : 'Bot Trade 2 Chiều · Zero-Trust Vault'}</span>
          </div>
          <div />
        </div>

        <div className="tv-bot-auth-wrap">
          <div className="tv-bot-auth-card">
            <div className="tv-bot-auth-badge">
              <ShieldCheck size={16} color="#10b981" />
              <span>{storageStatus?.label || 'Khu vực Bảo mật Độc lập · AES-256-GCM'}</span>
            </div>

            {bootLoading ? (
              <div className="tv-bot-loading-box">
                <RefreshCw size={22} className="tv-spin" />
                <span>Đang kiểm tra trạng thái két sắt Bot...</span>
              </div>
            ) : !initialized ? (
              <form onSubmit={handleRegister} className="tv-bot-auth-form">
                <h2>Khởi tạo Tài khoản Quản trị Bot</h2>
                <p className="tv-bot-auth-sub">
                  Tạo tài khoản riêng để bảo vệ ví Bot &amp; API Key bằng mã hóa <strong>AES-256-GCM</strong> +{' '}
                  <strong>2FA Google Authenticator</strong>. Hệ thống sẽ tạo sẵn 2 ví <strong>Paper-Trade chuẩn</strong>{' '}
                  (Vàng &amp; Bạc x8 &amp; Crypto Top-50 x2) để bạn chạy thử ngay lập tức.
                </p>

                <label className="tv-bot-field">
                  <span>Email quản trị</span>
                  <input
                    type="email"
                    required
                    placeholder="ban@domain.com"
                    value={authEmail}
                    onChange={(e) => setAuthEmail(e.target.value)}
                  />
                </label>

                <label className="tv-bot-field">
                  <span>Mật khẩu mạnh (tối thiểu 8 ký tự, gồm chữ + số)</span>
                  <input
                    type="password"
                    required
                    minLength={8}
                    placeholder="••••••••••"
                    value={authPassword}
                    onChange={(e) => setAuthPassword(e.target.value)}
                  />
                </label>

                <label className="tv-bot-field">
                  <span>Mã PIN 6 số cho nút PANIC CLOSE / Live (khuyến nghị)</span>
                  <input
                    type="password"
                    inputMode="numeric"
                    maxLength={8}
                    placeholder="VD: 246810 (có thể đặt sau)"
                    value={authPin}
                    onChange={(e) => setAuthPin(e.target.value.replace(/\D/g, ''))}
                  />
                </label>

                {authError && <div className="tv-bot-error-box">{authError}</div>}

                <button type="submit" className="tv-bot-primary-btn" disabled={authBusy}>
                  {authBusy ? 'Đang khởi tạo...' : 'Khởi tạo Két sắt Bot & Vào bảng điều khiển'}
                </button>
              </form>
            ) : authView === 'forgot_req' ? (
              <form onSubmit={handleRequestResetOtp} className="tv-bot-auth-form">
                <h2>Quên mật khẩu · Gửi mã PIN 6 số</h2>
                <p className="tv-bot-auth-sub">
                  Hệ thống sẽ gửi <strong>mã PIN xác nhận 6 số (hiệu lực 10 phút)</strong> về{' '}
                  <strong>Gmail (Google)</strong> hoặc <strong>Telegram</strong> của bạn để đặt lại mật khẩu mới an toàn.
                </p>

                <label className="tv-bot-field">
                  <span>Email quản trị đã đăng ký</span>
                  <input
                    type="email"
                    required
                    placeholder="ban@gmail.com"
                    value={authEmail}
                    onChange={(e) => setAuthEmail(e.target.value)}
                  />
                </label>

                <label className="tv-bot-field">
                  <span>Kênh nhận mã PIN khôi phục</span>
                  <select value={resetChannel} onChange={(e) => setResetChannel(e.target.value)}>
                    <option value="gmail">
                      📧 Gửi mã 6 số về Gmail (Google) {gmailRecoveryReady ? '✓ Sẵn sàng' : '— cần cài App Password'}
                    </option>
                    <option value="telegram">✈️ Gửi mã 6 số về Telegram đã kết nối</option>
                  </select>
                </label>

                {authError && <div className="tv-bot-error-box">{authError}</div>}

                <button type="submit" className="tv-bot-primary-btn" disabled={authBusy}>
                  <Send size={15} />
                  <span>{authBusy ? 'Đang gửi mã PIN...' : 'Gửi mã PIN 6 số ngay'}</span>
                </button>
                <button
                  type="button"
                  className="tv-bot-ghost-btn"
                  style={{ justifyContent: 'center' }}
                  onClick={() => {
                    setAuthError('')
                    setAuthView('login')
                  }}
                >
                  ← Quay lại Đăng nhập
                </button>
              </form>
            ) : authView === 'forgot_reset' ? (
              <form onSubmit={handleConfirmResetPassword} className="tv-bot-auth-form">
                <h2>Nhập mã PIN &amp; Đặt mật khẩu mới</h2>
                {resetInfoMsg && (
                  <div className="tv-bot-info-banner" style={{ marginBottom: 4 }}>
                    <CheckCircle2 size={16} color="#10b981" style={{ flexShrink: 0 }} />
                    <span>{resetInfoMsg}</span>
                  </div>
                )}

                <label className="tv-bot-field">
                  <span>Mã PIN 6 số vừa nhận ({resetChannel === 'gmail' ? 'trong Gmail' : 'trong Telegram'})</span>
                  <input
                    type="text"
                    inputMode="numeric"
                    maxLength={6}
                    required
                    autoFocus
                    placeholder="000000"
                    value={resetOtp}
                    onChange={(e) => setResetOtp(e.target.value.replace(/\D/g, ''))}
                  />
                </label>

                {resetRequiresTotp && (
                  <label className="tv-bot-field">
                    <span>Mã 6 số Google Authenticator (2FA đang bật)</span>
                    <input
                      type="text"
                      inputMode="numeric"
                      maxLength={6}
                      required
                      placeholder="123456"
                      value={resetTotp}
                      onChange={(e) => setResetTotp(e.target.value.replace(/\D/g, ''))}
                    />
                  </label>
                )}

                <label className="tv-bot-field">
                  <span>Mật khẩu mới (tối thiểu 8 ký tự, gồm chữ + số)</span>
                  <input
                    type="password"
                    required
                    minLength={8}
                    placeholder="••••••••••"
                    value={resetNewPwd}
                    onChange={(e) => setResetNewPwd(e.target.value)}
                  />
                </label>

                <label className="tv-bot-field">
                  <span>Nhập lại mật khẩu mới</span>
                  <input
                    type="password"
                    required
                    minLength={8}
                    placeholder="••••••••••"
                    value={resetConfirmPwd}
                    onChange={(e) => setResetConfirmPwd(e.target.value)}
                  />
                </label>

                {authError && <div className="tv-bot-error-box">{authError}</div>}

                <button type="submit" className="tv-bot-primary-btn" disabled={authBusy}>
                  <CheckCircle2 size={15} />
                  <span>{authBusy ? 'Đang cập nhật...' : 'Xác nhận đổi mật khẩu'}</span>
                </button>
                <button
                  type="button"
                  className="tv-bot-ghost-btn"
                  style={{ justifyContent: 'center' }}
                  onClick={() => {
                    setAuthError('')
                    setAuthView('forgot_req')
                  }}
                >
                  Gửi lại mã PIN khác
                </button>
              </form>
            ) : (
              <form onSubmit={handleLogin} className="tv-bot-auth-form">
                <h2>Đăng nhập Bot Control Center</h2>
                <p className="tv-bot-auth-sub">
                  Nhập sai quá 5 lần sẽ tự động khóa IP 15 phút và bắn cảnh báo ngay về Telegram của bạn.
                  Kênh thông báo tín hiệu vẫn chạy độc lập 24/7 kể cả khi bạn chưa mở khóa.
                </p>

                {resetInfoMsg && (
                  <div className="tv-bot-info-banner">
                    <CheckCircle2 size={16} color="#10b981" style={{ flexShrink: 0 }} />
                    <span>{resetInfoMsg}</span>
                  </div>
                )}

                <label className="tv-bot-field">
                  <span>Email quản trị</span>
                  <input
                    type="email"
                    required
                    placeholder="ban@domain.com"
                    value={authEmail}
                    onChange={(e) => setAuthEmail(e.target.value)}
                  />
                </label>

                <label className="tv-bot-field">
                  <span>Mật khẩu</span>
                  <input
                    type="password"
                    required
                    placeholder="••••••••••"
                    value={authPassword}
                    onChange={(e) => setAuthPassword(e.target.value)}
                  />
                </label>

                {needsTotp && (
                  <label className="tv-bot-field">
                    <span>Mã 6 số Google Authenticator (2FA)</span>
                    <input
                      type="text"
                      inputMode="numeric"
                      maxLength={6}
                      required
                      autoFocus
                      placeholder="000000"
                      value={authTotp}
                      onChange={(e) => setAuthTotp(e.target.value.replace(/\D/g, ''))}
                    />
                  </label>
                )}

                {authError && <div className="tv-bot-error-box">{authError}</div>}

                <button type="submit" className="tv-bot-primary-btn" disabled={authBusy}>
                  <Lock size={15} />
                  <span>{authBusy ? 'Đang xác thực...' : needsTotp ? 'Xác nhận 2FA & Mở khóa' : 'Mở khóa Bot Workspace'}</span>
                </button>

                <button
                  type="button"
                  className="tv-bot-ghost-btn"
                  style={{ justifyContent: 'center', marginTop: 2 }}
                  onClick={() => {
                    setAuthError('')
                    setResetInfoMsg('')
                    setAuthView('forgot_req')
                  }}
                >
                  🔑 Quên mật khẩu? Gửi mã PIN về Gmail / Telegram
                </button>
              </form>
            )}
          </div>
        </div>
      </div>
    )
  }

  // -------------------------------------------------------------------------
  // RENDER: Main Full-Screen Dedicated Bot Workspace
  // -------------------------------------------------------------------------
  const vnActionCount = Number(vnHoldingsData?.summary?.action_count || 0)
  const navItems = [
    { id: 'overview', label: 'Tổng quan', mobLabel: 'Tổng quan', icon: Activity },
    { id: 'accounts', label: 'Tài khoản', mobLabel: 'Ví', icon: Wallet },
    { id: 'positions', label: 'Vị thế', mobLabel: 'Vị thế', icon: TrendingUp },
    { id: 'vn_holdings', label: vnActionCount > 0 ? `Trợ lý VN (${vnActionCount})` : 'Trợ lý VN', mobLabel: 'VN', icon: ShieldCheck },
    { id: 'signals', label: 'Tín hiệu & TG', mobLabel: 'Tín hiệu', icon: Radio },
    { id: 'security', label: 'Bảo mật', mobLabel: 'Bảo mật', icon: Shield },
    { id: 'guide', label: 'Hướng dẫn', mobLabel: 'Hướng dẫn', icon: BookOpen },
  ]

  return (
    <div className={`tv-bot-workspace ${isMobile ? 'is-mobile' : ''}`}>
      {/* Dedicated Top Header */}
      <header className="tv-bot-topbar">
        <div className="tv-bot-topbar-left">
          <button type="button" className="tv-bot-back-btn" onClick={onClose}>
            <ArrowLeft size={16} />
            <span>{isMobile ? 'Biểu đồ' : 'Quay lại Biểu đồ'}</span>
          </button>
          <div className="tv-bot-brand">
            <Bot size={18} color="#38bdf8" />
            <span>{isMobile ? 'Bot 2 Chiều' : 'Bot Trade 2 Chiều · Multi-Account Control'}</span>
            {!isMobile && (() => {
              const liveActive = Number(summary.active_live_count || 0)
              const paperActive = Number(summary.active_paper_count || 0)
              const pillText =
                liveActive > 0 && paperActive > 0
                  ? `${liveActive} LIVE · ${paperActive} Test`
                  : liveActive > 0
                  ? `${liveActive} LIVE Active`
                  : `${paperActive} Paper Active`
              return (
                <span className={`tv-bot-pill ${liveActive > 0 ? 'red' : 'green'}`}>
                  {pillText}
                </span>
              )
            })()}
          </div>
        </div>

        <div className="tv-bot-topbar-right">
          {scheduler && (
            <button
              type="button"
              className={`tv-bot-auto-btn ${scheduler.enabled ? 'is-on' : 'is-off'}`}
              onClick={handleToggleScheduler}
              title={
                scheduler.enabled
                  ? `ĐANG BẬT (${scheduler.mode_label || 'Auto 24/7'}) · Đã chạy ${scheduler.runs_count || 0} chu kỳ${
                      scheduler.last_run_at ? ` · Gần nhất: ${fmtTime(scheduler.last_run_at)}` : ''
                    }${
                      scheduler.last_summary
                        ? ` (${scheduler.last_summary.scanned_symbols || 0} mã · ${scheduler.last_summary.signals_found || 0} tín hiệu)`
                        : ''
                    }. Bấm để TẠM TẮT.`
                  : 'ĐANG TẮT quét tự động 24/7 (Cron & Scheduler đều tạm dừng). Bấm để BẬT LẠI.'
              }
            >
              <span className={`tv-bot-led ${scheduler.enabled ? 'on' : 'off'}`} />
              <span>
                {isMobile
                  ? scheduler.enabled
                    ? 'Auto: BẬT'
                    : 'Auto: TẮT'
                  : scheduler.enabled
                  ? 'Auto 24/7: ĐANG BẬT'
                  : 'Auto 24/7: ĐANG TẮT'}
              </span>
            </button>
          )}
          {scheduler?.enabled && Number(scheduler?.seconds_since_last_run || 0) > (scheduler?.is_vercel ? 2700 : 900) && (
            <span
              className={`tv-bot-pill ${Number(scheduler.seconds_since_last_run) > (scheduler?.is_vercel ? 4500 : 1800) ? 'red' : 'amber'}`}
              title={`Lần quét gần nhất: ${fmtTime(scheduler.last_run_at)} (lịch Vercel 20 phút/lần lệch giờ cao điểm; kiểm tra GitHub Actions / bấm Quét & Khớp ngay nếu trễ >75 phút)`}
              style={{ fontSize: 11, padding: '3px 8px' }}
            >
              {Number(scheduler.seconds_since_last_run) > (scheduler?.is_vercel ? 4500 : 1800) ? '⚠️' : '⏳'} Trễ{' '}
              {Math.max(1, Math.floor(Number(scheduler.seconds_since_last_run) / 60))}p
            </span>
          )}
          <button
            type="button"
            className="tv-bot-scan-btn"
            disabled={isScanning}
            onClick={() => handleRunScan(null)}
            title="Quét nến 4h+1D live ngay và cập nhật lệnh Paper + gửi Telegram"
          >
            <RefreshCw size={14} className={isScanning ? 'tv-spin' : ''} />
            <span>{isScanning ? 'Đang quét...' : isMobile ? 'Quét ngay' : 'Quét & Khớp ngay'}</span>
          </button>

          <button
            type="button"
            className="tv-bot-lock-btn"
            onClick={handleLockWorkspace}
            title="Khóa ngay phiên Bot Workspace"
          >
            <Lock size={14} />
            {!isMobile && <span>Khóa ngay</span>}
          </button>
        </div>
      </header>

      {/* Toast Notification */}
      {toast && (
        <div className={`tv-bot-toast ${toast.type}`}>
          <span>{toast.text}</span>
          <button type="button" onClick={() => setToast(null)}>
            <X size={14} />
          </button>
        </div>
      )}

      {/* Desktop Sub-Nav Bar vs Mobile Synced Status Bar */}
      {!isMobile ? (
        <nav className="tv-bot-desktop-tabs">
          {navItems.map((item) => {
            const Icon = item.icon
            return (
              <button
                key={item.id}
                type="button"
                className={`tv-bot-tab-btn ${activeTab === item.id ? 'active' : ''}`}
                onClick={() => setActiveTab(item.id)}
              >
                <Icon size={15} />
                <span>{item.label}</span>
              </button>
            )
          })}
          <div className="tv-bot-tabs-spacer" />
          <div className="tv-bot-sec-pills">
            {storageStatus && (
              <span
                className={`tv-bot-pill ${storageStatus.persistent ? 'green' : 'red'}`}
                title={storageStatus.label}
              >
                {storageStatus.persistent ? 'Vault ✓' : storageStatus.label}
              </span>
            )}
            <button
              type="button"
              className={`tv-bot-pill clickable ${user.totp_enabled ? 'green' : 'amber'}`}
              onClick={handleOpen2faGuide}
              title="Bấm để mở hướng dẫn & bật bảo mật 2 lớp (Google Authenticator)"
            >
              {user.totp_enabled ? '2FA ✓' : '⚠️ Bật 2FA'}
            </button>
            <button
              type="button"
              className={`tv-bot-pill clickable ${user.telegram?.configured ? 'blue' : 'amber'}`}
              onClick={handleOpenTelegramGuide}
              title="Bấm để mở hướng dẫn & kết nối Telegram nhận tín hiệu 24/7"
            >
              {user.telegram?.configured ? 'TG 24/7 ✓' : '✈️ Cài TG'}
            </button>
          </div>
        </nav>
      ) : (
        <div className="tv-bot-mob-status-bar">
          {(() => {
            const liveActive = Number(summary.active_live_count || 0)
            const totalActive = Number(summary.active_total_count ?? (liveActive + Number(summary.active_paper_count || 0)))
            return (
              <span className={`tv-bot-pill ${liveActive > 0 ? 'red' : 'green'}`}>
                {liveActive > 0 ? `${liveActive} LIVE` : `${totalActive} Active`}
              </span>
            )
          })()}
          {storageStatus && (
            <span className={`tv-bot-pill ${storageStatus.persistent ? 'green' : 'red'}`}>
              {storageStatus.persistent ? 'Cloud Vault ✓' : storageStatus.label}
            </span>
          )}
          <button
            type="button"
            className={`tv-bot-pill clickable ${user.totp_enabled ? 'green' : 'amber'}`}
            onClick={handleOpen2faGuide}
          >
            {user.totp_enabled ? '2FA ✓' : '⚠️ Bật 2FA'}
          </button>
          <button
            type="button"
            className={`tv-bot-pill clickable ${user.telegram?.configured ? 'blue' : 'amber'}`}
            onClick={handleOpenTelegramGuide}
          >
            {user.telegram?.configured ? 'Telegram ✓' : '✈️ Cài TG'}
          </button>
        </div>
      )}

      {/* Main Scrollable Content */}
      <main className="tv-bot-body">
        {/* ================= TAB 1: OVERVIEW ================= */}
        {activeTab === 'overview' && (() => {
          const hasLiveAccts = accounts.some((a) => isLiveWallet(a))
          const hasTestAccts = accounts.some((a) => !isLiveWallet(a))
          const ovZone =
            allocCardZone === 'LIVE' && hasLiveAccts
              ? 'LIVE'
              : allocCardZone === 'TEST' && hasTestAccts
              ? 'TEST'
              : hasLiveAccts
              ? 'LIVE'
              : 'TEST'
          const kpiSum = (overview?.summary_by_zone && overview.summary_by_zone[ovZone]) || summary
          const kpiZoneLabel = ovZone === 'LIVE' ? 'LIVE' : 'TEST/DEMO'
          return (
          <div className="tv-bot-section">
            <div className="tv-bot-kpi-grid">
              <div className="tv-bot-kpi-card">
                <div className="tv-bot-kpi-label">Tổng vốn phân bổ ({kpiZoneLabel})</div>
                <div className="tv-bot-kpi-val">{fmtUsd(kpiSum.total_capital_usd)}</div>
                <div className="tv-bot-kpi-sub">{kpiSum.accounts_count || 0} tài khoản độc lập</div>
              </div>
              <div className="tv-bot-kpi-card">
                <div className="tv-bot-kpi-label">
                  {ovZone === 'LIVE' ? 'Tài sản Live (Equity)' : 'Tài sản Test (Equity)'}
                </div>
                <div className={`tv-bot-kpi-val ${(kpiSum.total_pnl_usd || 0) >= 0 ? 'pos' : 'neg'}`}>
                  {fmtUsd(kpiSum.total_live_equity_usd)}
                </div>
                <div className="tv-bot-kpi-sub" title="Tổng lãi/lỗ giao dịch thực tế của Bot (đã chốt + đang mở) toàn thời gian — đã tách hoàn toàn tiền nạp/rút/chuyển giữa các ví. Xem theo 30/90 ngày/1 năm hoặc TWR% tại phần Phân tích bên dưới.">
                  PnL Bot (Toàn bộ): {fmtUsd(kpiSum.total_pnl_usd, true)} ({(kpiSum.total_pnl_pct || 0) >= 0 ? '+' : ''}
                  {Number(kpiSum.total_pnl_pct || 0).toFixed(2)}%)
                </div>
              </div>
              <div className="tv-bot-kpi-card">
                <div className="tv-bot-kpi-label">Vị thế đang mở ({kpiZoneLabel})</div>
                <div className="tv-bot-kpi-val">{kpiSum.open_positions_count || 0} lệnh</div>
                <div className="tv-bot-kpi-sub">
                  <span className="pos">LONG ↑ {kpiSum.open_long_count || 0}</span> ·{' '}
                  <span className="neg">SHORT ↓ {kpiSum.open_short_count || 0}</span>
                </div>
              </div>
              <div className="tv-bot-kpi-card">
                <div className="tv-bot-kpi-label">Lệnh đã chốt · Win Rate</div>
                <div className="tv-bot-kpi-val">{Number(kpiSum.win_rate_pct || 0).toFixed(1)}%</div>
                <div className="tv-bot-kpi-sub">
                  {kpiSum.closed_trades_count || 0} lệnh · Thực nhận {fmtUsd(kpiSum.total_realized_pnl_usd, true)}
                </div>
              </div>
            </div>

            {overview?.slippage_stats?.samples_count > 0 && (
              <div className="tv-bot-slippage-bar">
                <span>
                  📏 Trượt giá TB (30n):{' '}
                  <b style={{ color: Number(overview.slippage_stats.avg_slippage_bps) <= 5 ? '#34d399' : '#fbbf24' }}>
                    {Number(overview.slippage_stats.avg_slippage_bps) >= 0 ? '+' : ''}
                    {Number(overview.slippage_stats.avg_slippage_bps).toFixed(1)} bps
                  </b>
                  {' '}(max {Number(overview.slippage_stats.max_slippage_bps) >= 0 ? '+' : ''}
                  {Number(overview.slippage_stats.max_slippage_bps).toFixed(1)} bps · {overview.slippage_stats.samples_count} lệnh)
                </span>
                <span>
                  Maker: <b>{overview.slippage_stats.maker_count}</b> / Market: <b>{overview.slippage_stats.market_count}</b>
                </span>
                <span>
                  Phí 30n: <b>{fmtUsd(overview.slippage_stats.total_fee_usd)}</b>
                </span>
              </div>
            )}

            {/* Capital Allocation & Rebalance Assistant Card (Single optimal 30/40/30 target) */}
            {(() => {
              const hasLive = accounts.some((a) => isLiveWallet(a))
              const hasTest = accounts.some((a) => !isLiveWallet(a))
              const activeZone =
                allocCardZone === 'LIVE' && hasLive
                  ? 'LIVE'
                  : allocCardZone === 'TEST' && hasTest
                  ? 'TEST'
                  : hasLive
                  ? 'LIVE'
                  : 'TEST'
              const zoneAccounts = accounts.filter((a) => (activeZone === 'LIVE' ? isLiveWallet(a) : !isLiveWallet(a)))
              const rbPlan = rebalancePlans[activeZone]
              const tw = rbPlan?.target_weights || {}
              const tGoldPct = Math.round((Number(tw.bot_gold_4h1d_keltner ?? 0.30)) * 1000) / 10
              const tCryptoPct = Math.round((Number(tw.bot_crypto_1d_supertrend ?? 0.40)) * 1000) / 10
              const tUsPct = Math.round((Number(tw.us_mega15_1d_rsi2 ?? 0.30)) * 1000) / 10
              const bucketDefs = [
                { key: 'GOLD', label: 'Vàng & Bạc', targetPct: tGoldPct, barCls: 'tw-bg-amber-400', dotCls: 'tw-bg-amber-400' },
                { key: 'CRYPTO', label: 'Crypto', targetPct: tCryptoPct, barCls: 'tw-bg-sky-400', dotCls: 'tw-bg-sky-400' },
                { key: 'US_STOCK', label: 'Cổ phiếu Mỹ', targetPct: tUsPct, barCls: 'tw-bg-indigo-400', dotCls: 'tw-bg-indigo-400' },
                { key: 'OTHER', label: 'Khác', targetPct: 0, barCls: 'tw-bg-slate-400', dotCls: 'tw-bg-slate-400' },
              ]
              const totals = { GOLD: 0, CRYPTO: 0, US_STOCK: 0, OTHER: 0 }
              let grandTotal = 0
              for (const acct of zoneAccounts) {
                const eq = Math.max(0, Number(acct.live_equity_usd ?? acct.equity_usd ?? acct.capital_usd ?? 0))
                if (!Number.isFinite(eq) || eq <= 0) continue
                const strat = String(acct.strategy || '').toLowerCase()
                const mkt = String(acct.market || '').toUpperCase()
                const exch = String(acct.exchange || '').toUpperCase()
                if (strat.includes('gold') || mkt === 'GOLD' || mkt === 'METALS') {
                  totals.GOLD += eq
                } else if (strat.includes('crypto') || mkt === 'CRYPTO' || exch.includes('BINANCE')) {
                  totals.CRYPTO += eq
                } else if (strat.includes('us_') || mkt === 'US_STOCK' || mkt === 'US_STOCKS' || mkt === 'US') {
                  totals.US_STOCK += eq
                } else {
                  totals.OTHER += eq
                }
                grandTotal += eq
              }
              if (accounts.length === 0 || grandTotal <= 0) return null
              const activeBuckets = bucketDefs
                .map((b) => {
                  const valueUsd = totals[b.key] || 0
                  const actualPct = (valueUsd / grandTotal) * 100
                  const diffPct = actualPct - b.targetPct
                  return { ...b, valueUsd, actualPct, diffPct }
                })
                .filter((b) => b.key !== 'OTHER' || b.valueUsd > 0)

              const rbTransfers = Array.isArray(rbPlan?.transfers) ? rbPlan.transfers : []
              const cleanBadge = String(rbPlan?.profile_badge || '+92.5%/năm ($179.5k) · DD -14.6% · Cal 6.35 · PF 4.29').replace(/^V\d+(?:\.\d+)*\s*:\s*/i, '')

              return (
                <div className="tw-rounded-xl tw-border tw-border-solid tw-border-slate-200 dark:tw-border-slate-700/70 tw-bg-white/95 dark:tw-bg-[#151b26]/90 tw-p-4 tw-shadow-sm">
                  <div className="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2 tw-mb-3">
                    <div className="tw-flex tw-flex-wrap tw-items-center tw-gap-2">
                      <span className="tw-text-sm tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">
                        📊 Phân bổ vốn thực tế & Trợ lý Rebalance
                      </span>
                      <span className="tw-text-[11px] tw-font-medium tw-px-2 tw-py-0.5 tw-rounded-full tw-bg-slate-100 dark:tw-bg-slate-800 tw-text-slate-600 dark:tw-text-slate-300 tw-tabular-nums">
                        Mục tiêu {rbPlan?.weights_label || `${Math.round(tGoldPct)}/${Math.round(tCryptoPct)}/${Math.round(tUsPct)}`}
                      </span>
                      {hasLive && hasTest ? (
                        <div className="tw-inline-flex tw-items-center tw-rounded-full tw-border tw-border-solid tw-border-slate-300/70 dark:tw-border-slate-700 tw-p-0.5 tw-bg-slate-100/80 dark:tw-bg-slate-900/70">
                          {['LIVE', 'TEST'].map((z) => (
                            <button
                              key={z}
                              type="button"
                              onClick={() => setAllocCardZone(z)}
                              className={`tw-px-2 tw-py-0.5 tw-rounded-full tw-text-[10px] tw-font-bold tw-cursor-pointer tw-transition-colors ${
                                activeZone === z
                                  ? z === 'LIVE'
                                    ? 'tw-bg-rose-500/20 tw-text-rose-700 dark:tw-text-rose-300'
                                    : 'tw-bg-sky-500/20 tw-text-sky-700 dark:tw-text-sky-300'
                                  : 'tw-text-slate-500 dark:tw-text-slate-400'
                              }`}
                            >
                              {z}
                            </button>
                          ))}
                        </div>
                      ) : (
                        <span className={`tw-text-[10px] tw-font-bold tw-px-2 tw-py-0.5 tw-rounded-full tw-border tw-border-solid ${
                          activeZone === 'LIVE'
                            ? 'tw-bg-rose-500/15 tw-text-rose-700 dark:tw-text-rose-300 tw-border-rose-500/35'
                            : 'tw-bg-sky-500/15 tw-text-sky-700 dark:tw-text-sky-300 tw-border-sky-500/35'
                        }`}>
                          {activeZone === 'LIVE' ? '💰 LIVE' : '🧪 TEST'}
                        </span>
                      )}
                      {cleanBadge && (
                        <span className="tw-text-[11px] tw-text-emerald-700 dark:tw-text-emerald-400 tw-font-medium tw-tabular-nums">
                          6Y Backtest: {cleanBadge}
                        </span>
                      )}
                    </div>
                    <span className="tw-text-xs tw-text-slate-500 dark:tw-text-slate-400 tw-tabular-nums">
                      Tổng Equity ({activeZone}): <strong className="tw-text-slate-800 dark:tw-text-slate-100">{fmtUsd(grandTotal)}</strong>
                    </span>
                  </div>

                  {/* Proportional Stacked Bar */}
                  <div className="tw-flex tw-h-2.5 tw-w-full tw-overflow-hidden tw-rounded-full tw-bg-slate-200/80 dark:tw-bg-slate-800/90 tw-mb-3.5">
                    {activeBuckets.map((b) =>
                      b.actualPct > 0 ? (
                        <div
                          key={b.key}
                          className={`${b.barCls} tw-h-full tw-transition-all tw-duration-300 first:tw-rounded-l-full last:tw-rounded-r-full`}
                          style={{ width: `${b.actualPct}%` }}
                          title={`${b.label}: ${b.actualPct.toFixed(1)}% (${fmtUsd(b.valueUsd)})`}
                        />
                      ) : null
                    )}
                  </div>

                  {/* Bucket Details Grid */}
                  <div className={`tw-grid tw-grid-cols-1 sm:tw-grid-cols-2 ${activeBuckets.length > 3 ? 'lg:tw-grid-cols-4' : 'lg:tw-grid-cols-3'} tw-gap-2.5`}>
                    {activeBuckets.map((b) => {
                      const absDiff = Math.abs(b.diffPct)
                      let badgeText = '✓ Cân đối'
                      let badgeCls = 'tw-bg-emerald-500/15 tw-text-emerald-600 dark:tw-text-emerald-400 tw-border-emerald-500/30'
                      if (b.targetPct === 0) {
                        badgeText = `${b.actualPct.toFixed(1)}%`
                        badgeCls = 'tw-bg-slate-500/15 tw-text-slate-600 dark:tw-text-slate-300 tw-border-slate-500/30'
                      } else if (b.valueUsd === 0) {
                        badgeText = 'Chưa có ví'
                        badgeCls = 'tw-bg-slate-500/10 tw-text-slate-500 dark:tw-text-slate-400 tw-border-slate-500/25'
                      } else if (absDiff > 4) {
                        badgeText = b.diffPct > 0 ? `Vượt +${b.diffPct.toFixed(1)}%` : `Thiếu ${b.diffPct.toFixed(1)}%`
                        badgeCls = 'tw-bg-amber-500/15 tw-text-amber-700 dark:tw-text-amber-300 tw-border-amber-500/35'
                      }
                      return (
                        <div
                          key={b.key}
                          className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/50 tw-bg-slate-50/80 dark:tw-bg-slate-900/50 tw-px-3 tw-py-2"
                        >
                          <div className="tw-flex tw-items-center tw-justify-between tw-gap-2 tw-mb-1">
                            <span className="tw-inline-flex tw-items-center tw-gap-1.5 tw-text-xs tw-font-medium tw-text-slate-700 dark:tw-text-slate-200">
                              <span className={`tw-w-2 tw-h-2 tw-rounded-full tw-shrink-0 ${b.dotCls}`} />
                              {b.label}
                            </span>
                            <span className={`tw-text-[10px] tw-font-semibold tw-px-1.5 tw-py-0.5 tw-rounded-full tw-border tw-border-solid tw-whitespace-nowrap tw-tabular-nums ${badgeCls}`}>
                              {badgeText}
                            </span>
                          </div>
                          <div className="tw-flex tw-items-baseline tw-justify-between tw-gap-2 tw-tabular-nums">
                            <span className="tw-text-sm tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">
                              {fmtUsd(b.valueUsd)}
                            </span>
                            <span className="tw-text-[11px] tw-text-slate-500 dark:tw-text-slate-400">
                              {b.actualPct.toFixed(1)}%
                              {b.targetPct > 0 ? ` / ${b.targetPct.toFixed(b.targetPct % 1 === 0 ? 0 : 1)}%` : ''}
                            </span>
                          </div>
                        </div>
                      )
                    })}
                  </div>

                  {/* Actionable Rebalance Suggestions from /api/bot/rebalance-plan */}
                  {rbPlan && (
                    <div className="tw-mt-3 tw-pt-2.5 tw-border-0 tw-border-t tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/50">
                      <div className="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2">
                        <span className="tw-text-xs tw-text-slate-600 dark:tw-text-slate-300">
                          {rbPlan.needs_rebalance ? '⚖️ Gợi ý tái cân bằng:' : '✅ Trạng thái cân bằng:'}{' '}
                          <strong className="tw-font-medium tw-text-slate-800 dark:tw-text-slate-100">
                            {rbPlan.summary || (rbPlan.needs_rebalance ? 'Có chênh lệch > 4%' : 'Đang nằm trong biên chuẩn ±4%')}
                          </strong>
                        </span>
                        {typeof rbPlan.max_abs_drift_usd === 'number' && rbPlan.total_usd >= 100 && (
                          <span className="tw-text-[11px] tw-text-slate-500 dark:tw-text-slate-400 tw-tabular-nums">
                            Lệch tối đa: {fmtUsd(rbPlan.max_abs_drift_usd)} (ngưỡng {fmtUsd(rbPlan.drift_threshold_usd)})
                          </span>
                        )}
                      </div>
                      {rbTransfers.length > 0 && (
                        <div className="tw-mt-2 tw-flex tw-flex-col tw-gap-1.5">
                          {rbTransfers.map((tr, idx) => (
                            <div
                              key={`${tr.from_strategy}-${tr.to_strategy}-${idx}`}
                              className="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2 tw-rounded-lg tw-border tw-border-solid tw-border-amber-500/25 tw-bg-amber-500/10 tw-px-2.5 tw-py-1.5 tw-text-xs"
                            >
                              <span className="tw-text-slate-800 dark:tw-text-amber-100">
                                <strong>{tr.from_label}</strong> → <strong>{tr.to_label}</strong>
                                {tr.note ? <span className="tw-text-slate-500 dark:tw-text-amber-200/80"> · {tr.note}</span> : null}
                              </span>
                              <span className="tw-font-bold tw-text-amber-700 dark:tw-text-amber-300 tw-tabular-nums">
                                {fmtUsd(tr.amount_usd)}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )
            })()}

            {/* Package B: Daily Equity Curve & Drawdown Chart + Cron Health Strip */}
            {(() => {
              const hasLiveEq = accounts.some((a) => isLiveWallet(a))
              const hasTestEq = accounts.some((a) => !isLiveWallet(a))
              const resolvedEqZone =
                eqZone === 'AUTO'
                  ? hasLiveEq && !hasTestEq
                    ? 'LIVE'
                    : hasTestEq && !hasLiveEq
                    ? 'TEST'
                    : hasLiveEq
                    ? 'LIVE'
                    : 'ALL'
                  : eqZone
              const pts = Array.isArray(equityCurve?.points) ? equityCurve.points : []
              const changeUsd = Number(equityCurve?.change_usd || 0)
              const changePct = Number(equityCurve?.change_pct || 0)
              const maxDd = Number(equityCurve?.max_dd_pct || 0)
              const isPos = changeUsd >= 0
              const strokeColor = isPos ? '#10b981' : '#f43f5e'
              const cronSec = scheduler?.seconds_since_last_run
              const cronEnabled = Boolean(scheduler?.enabled)
              const cronStale = cronEnabled && cronSec !== null && cronSec !== undefined && Number(cronSec) > 7200

              const W = 680
              const H = 188
              const padL = 56
              const padR = 16
              const padT = 16
              const padB = 30
              const plotW = W - padL - padR
              const plotH = H - padT - padB
              const eqVals = pts.map((p) => Number(p.equity_usd || 0))
              const rawMin = eqVals.length ? Math.min(...eqVals) : 0
              const rawMax = eqVals.length ? Math.max(...eqVals) : 100
              const span = Math.max(rawMax - rawMin, rawMax * 0.02, 1)
              const minV = Math.max(0, rawMin - span * 0.15)
              const maxV = rawMax + span * 0.15
              const vSpan = Math.max(maxV - minV, 1)

              const xAt = (i) => (pts.length <= 1 ? padL + plotW / 2 : padL + (i / (pts.length - 1)) * plotW)
              const yAt = (v) => padT + (1 - (v - minV) / vSpan) * plotH
              const linePath = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${xAt(i).toFixed(1)},${yAt(Number(p.equity_usd || 0)).toFixed(1)}`).join(' ')
              const areaPath =
                pts.length >= 2
                  ? `${linePath} L${xAt(pts.length - 1).toFixed(1)},${(padT + plotH).toFixed(1)} L${xAt(0).toFixed(1)},${(padT + plotH).toFixed(1)} Z`
                  : ''
              const activePt = eqHoverIdx !== null && pts[eqHoverIdx] ? pts[eqHoverIdx] : null

              const handleZoneChange = async (z) => {
                setEqZone(z)
                setEqHoverIdx(null)
                const [res, anRes] = await Promise.all([
                  botGetEquityCurve(eqDays, z).catch(() => null),
                  botGetAnalytics(eqDays, z).catch(() => null),
                ])
                if (res) setEquityCurve(res)
                if (anRes) setLiveAnalytics(anRes)
              }
              const handleDaysChange = async (d) => {
                setEqDays(d)
                setEqHoverIdx(null)
                const [res, anRes] = await Promise.all([
                  botGetEquityCurve(d, resolvedEqZone).catch(() => null),
                  botGetAnalytics(d, resolvedEqZone).catch(() => null),
                ])
                if (res) setEquityCurve(res)
                if (anRes) setLiveAnalytics(anRes)
              }

              return (
                <div className="tw-rounded-xl tw-border tw-border-solid tw-border-slate-200 dark:tw-border-slate-700/70 tw-bg-white/95 dark:tw-bg-[#151b26]/90 tw-p-4 tw-shadow-sm">
                  <div className="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2.5 tw-mb-3">
                    <div className="tw-flex tw-flex-wrap tw-items-center tw-gap-2">
                      <span className="tw-text-sm tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">
                        📈 Đường cong Vốn &amp; Drawdown (Snapshot hàng ngày)
                      </span>
                      <span className={`tw-text-[11px] tw-font-semibold tw-px-2 tw-py-0.5 tw-rounded-full tw-border tw-border-solid tw-tabular-nums ${
                        isPos
                          ? 'tw-bg-emerald-500/15 tw-text-emerald-700 dark:tw-text-emerald-300 tw-border-emerald-500/30'
                          : 'tw-bg-rose-500/15 tw-text-rose-700 dark:tw-text-rose-300 tw-border-rose-500/30'
                      }`}>
                        {changeUsd >= 0 ? '+' : ''}{fmtUsd(changeUsd)} ({changePct >= 0 ? '+' : ''}{changePct.toFixed(2)}%)
                      </span>
                      <span className="tw-text-[11px] tw-font-medium tw-px-2 tw-py-0.5 tw-rounded-full tw-bg-slate-100 dark:tw-bg-slate-800 tw-text-slate-600 dark:tw-text-slate-300 tw-tabular-nums">
                        Max DD: {maxDd.toFixed(2)}%
                      </span>
                      {Math.abs(Number(equityCurve?.net_cashflow_usd || 0)) >= 1 && (
                        <span
                          className="tw-text-[11px] tw-font-medium tw-px-2 tw-py-0.5 tw-rounded-full tw-bg-sky-500/15 tw-text-sky-700 dark:tw-text-sky-300 tw-tabular-nums"
                          title="TWR đã tự động loại bỏ tiền Nạp/Rút để phản ánh đúng hiệu suất giao dịch thực tế"
                        >
                          TWR tách nạp/rút (CF {Number(equityCurve.net_cashflow_usd) >= 0 ? '+' : ''}{fmtUsd(equityCurve.net_cashflow_usd)})
                        </span>
                      )}
                    </div>

                    <div className="tw-flex tw-flex-wrap tw-items-center tw-gap-1.5">
                      {(hasLiveEq || hasTestEq) && (
                        <div className="tw-inline-flex tw-items-center tw-rounded-full tw-border tw-border-solid tw-border-slate-300/70 dark:tw-border-slate-700 tw-p-0.5 tw-bg-slate-100/80 dark:tw-bg-slate-900/70">
                          {['LIVE', 'TEST', 'ALL'].map((z) => (
                            <button
                              key={z}
                              type="button"
                              onClick={() => handleZoneChange(z)}
                              className={`tw-px-2 tw-py-0.5 tw-rounded-full tw-text-[10.5px] tw-font-semibold tw-cursor-pointer tw-transition-colors ${
                                resolvedEqZone === z
                                  ? 'tw-bg-sky-500/20 tw-text-sky-700 dark:tw-text-sky-300'
                                  : 'tw-text-slate-500 dark:tw-text-slate-400'
                              }`}
                            >
                              {z === 'ALL' ? 'Tất cả' : z}
                            </button>
                          ))}
                        </div>
                      )}
                      <div className="tw-inline-flex tw-items-center tw-rounded-full tw-border tw-border-solid tw-border-slate-300/70 dark:tw-border-slate-700 tw-p-0.5 tw-bg-slate-100/80 dark:tw-bg-slate-900/70">
                        {[
                          { d: 30, l: '30N' },
                          { d: 90, l: '90N' },
                          { d: 365, l: '1Y' },
                        ].map((opt) => (
                          <button
                            key={opt.d}
                            type="button"
                            onClick={() => handleDaysChange(opt.d)}
                            className={`tw-px-2 tw-py-0.5 tw-rounded-full tw-text-[10.5px] tw-font-semibold tw-cursor-pointer tw-transition-colors tw-tabular-nums ${
                              eqDays === opt.d
                                ? 'tw-bg-emerald-500/20 tw-text-emerald-700 dark:tw-text-emerald-300'
                                : 'tw-text-slate-500 dark:tw-text-slate-400'
                            }`}
                          >
                            {opt.l}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>

                  {pts.length < 2 ? (
                    <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/70 dark:tw-border-slate-700/50 tw-bg-slate-50/70 dark:tw-bg-slate-900/45 tw-px-4 tw-py-5 tw-text-center">
                      <div className="tw-text-xs tw-font-semibold tw-text-slate-700 dark:tw-text-slate-200 tw-tabular-nums">
                        {pts.length === 1
                          ? `📍 Đã ghi nhận mốc đầu tiên (${pts[0].date}): ${fmtUsd(pts[0].equity_usd)}`
                          : '📍 Đang chờ snapshot đầu tiên của khu vực này'}
                      </div>
                      <p className="tw-text-[11.5px] tw-text-slate-500 dark:tw-text-slate-400 tw-mt-1">
                        Hệ thống tự lưu gọn 1 dòng/ví/ngày (tối đa 365 ngày) để tiết kiệm Free Tier. Từ ngày mai biểu đồ đường cong vốn &amp; Drawdown sẽ tự động nối liền.
                      </p>
                    </div>
                  ) : (
                    <div className="tw-relative">
                      {activePt && (
                        <div className="tw-mb-1.5 tw-flex tw-flex-wrap tw-items-center tw-gap-3 tw-text-[11.5px] tw-tabular-nums tw-text-slate-600 dark:tw-text-slate-300">
                          <span className="tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">{activePt.date}</span>
                          <span>Equity: <strong className="tw-text-slate-900 dark:tw-text-slate-100">{fmtUsd(activePt.equity_usd)}</strong></span>
                          <span>DD: <strong className={Number(activePt.dd_pct) < 0 ? 'tw-text-rose-500' : 'tw-text-emerald-500'}>{Number(activePt.dd_pct).toFixed(2)}%</strong></span>
                          <span>Mở: <strong>{activePt.open_positions_count} lệnh</strong></span>
                        </div>
                      )}
                      <svg
                        viewBox={`0 0 ${W} ${H}`}
                        className="tw-w-full tw-h-[188px] tw-block tw-select-none"
                        onMouseLeave={() => setEqHoverIdx(null)}
                        onMouseMove={(e) => {
                          const rect = e.currentTarget.getBoundingClientRect()
                          if (!rect.width) return
                          const relX = ((e.clientX - rect.left) / rect.width) * W
                          const idx = Math.round(((relX - padL) / plotW) * (pts.length - 1))
                          setEqHoverIdx(Math.max(0, Math.min(pts.length - 1, idx)))
                        }}
                      >
                        <defs>
                          <linearGradient id="tvBotEqGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor={strokeColor} stopOpacity="0.28" />
                            <stop offset="100%" stopColor={strokeColor} stopOpacity="0.02" />
                          </linearGradient>
                        </defs>
                        {[0, 0.5, 1].map((frac) => {
                          const gy = padT + frac * plotH
                          const gv = maxV - frac * vSpan
                          return (
                            <g key={frac}>
                              <line x1={padL} y1={gy} x2={W - padR} y2={gy} stroke="currentColor" className="tw-text-slate-300/60 dark:tw-text-slate-700/70" strokeDasharray="3 3" strokeWidth="1" />
                              <text x={padL - 8} y={gy + 4} textAnchor="end" fontSize="10" fill="currentColor" className="tw-text-slate-500 dark:tw-text-slate-400">
                                ${gv >= 1000 ? `${(gv / 1000).toFixed(1)}k` : gv.toFixed(0)}
                              </text>
                            </g>
                          )
                        })}
                        {/* Subtle Drawdown bars hanging from top? Actually anchored bottom for clean reading */}
                        {pts.map((p, i) => {
                          const ddAbs = Math.min(50, Math.abs(Number(p.dd_pct || 0)))
                          if (ddAbs <= 0.1) return null
                          const bh = (ddAbs / 50) * (plotH * 0.35)
                          return (
                            <rect
                              key={`dd-${p.date}`}
                              x={xAt(i) - 1.5}
                              y={padT + plotH - bh}
                              width="3"
                              height={bh}
                              fill="#f43f5e"
                              opacity="0.22"
                            />
                          )
                        })}
                        <path d={areaPath} fill="url(#tvBotEqGrad)" />
                        <path d={linePath} fill="none" stroke={strokeColor} strokeWidth="2.2" strokeLinejoin="round" strokeLinecap="round" />
                        <text x={padL} y={H - 8} fontSize="10" fill="currentColor" className="tw-text-slate-500 dark:tw-text-slate-400">
                          {pts[0].date}
                        </text>
                        <text x={W - padR} y={H - 8} textAnchor="end" fontSize="10" fill="currentColor" className="tw-text-slate-500 dark:tw-text-slate-400">
                          {pts[pts.length - 1].date}
                        </text>
                        {activePt && eqHoverIdx !== null && (
                          <g>
                            <line x1={xAt(eqHoverIdx)} y1={padT} x2={xAt(eqHoverIdx)} y2={padT + plotH} stroke={strokeColor} strokeDasharray="3 3" strokeWidth="1" opacity="0.7" />
                            <circle cx={xAt(eqHoverIdx)} cy={yAt(Number(activePt.equity_usd || 0))} r="4.5" fill={strokeColor} stroke="#0f172a" strokeWidth="1.5" />
                          </g>
                        )}
                      </svg>
                    </div>
                  )}

                  {/* Compact System Health & Dead-man's Switch Status Footer */}
                  <div className="tw-mt-3 tw-pt-2.5 tw-border-0 tw-border-t tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/50 tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2 tw-text-[11px] tw-text-slate-500 dark:tw-text-slate-400">
                    <div className="tw-flex tw-flex-wrap tw-items-center tw-gap-2.5">
                      <span className={`tw-font-semibold ${cronStale ? 'tw-text-rose-500' : cronEnabled ? 'tw-text-emerald-600 dark:tw-text-emerald-400' : 'tw-text-amber-500'}`}>
                        {cronStale
                          ? `⚠️ Cron trễ ${Math.round(Number(cronSec) / 60)}p (cần kiểm tra!)`
                          : cronEnabled
                          ? `● Cron 24/7 khoẻ mạnh${cronSec != null ? ` (${Math.max(1, Math.round(Number(cronSec) / 60))}p trước)` : ''}`
                          : '⏸ Cron 24/7 đang tạm tắt'}
                      </span>
                      <span>· Báo cáo Telegram: <strong>07:00 GMT+7 hàng ngày</strong> &amp; <strong>Thứ 2 hàng tuần</strong></span>
                    </div>
                    <span>
                      Uptime endpoint: <code>/api/bot/health</code>
                    </span>
                  </div>
                </div>
              )
            })()}

            {/* Live Performance Analytics, Exness VPS Watchdog & CSV Trade Journal */}
            {liveAnalytics && (() => {
              const sm = liveAnalytics.summary || {}
              const ls = liveAnalytics.by_side?.LONG || {}
              const ss = liveAnalytics.by_side?.SHORT || {}
              const slp = liveAnalytics.slippage || {}
              const vps = liveAnalytics.vps_health || {}
              const monthly = Array.isArray(liveAnalytics.monthly) ? liveAnalytics.monthly : []
              const vpsTone =
                vps.status === 'offline' || vps.status === 'urgent'
                  ? 'tw-bg-rose-500/15 tw-text-rose-600 dark:tw-text-rose-300 tw-border-rose-500/35'
                  : vps.status === 'warn'
                  ? 'tw-bg-amber-500/15 tw-text-amber-700 dark:tw-text-amber-300 tw-border-amber-500/35'
                  : 'tw-bg-emerald-500/15 tw-text-emerald-700 dark:tw-text-emerald-300 tw-border-emerald-500/30'

              return (
                <div className="tw-rounded-xl tw-border tw-border-solid tw-border-slate-200 dark:tw-border-slate-700/70 tw-bg-white/95 dark:tw-bg-[#151b26]/90 tw-p-4 tw-shadow-sm">
                  <div className="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2 tw-mb-3">
                    <div className="tw-flex tw-flex-wrap tw-items-center tw-gap-2">
                      <span className="tw-text-sm tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">
                        📊 Hiệu suất Thực chiến ({liveAnalytics.zone}) &amp; Giám sát VPS Exness
                      </span>
                      {vps.exness_live_total > 0 && (
                        <span
                          className={`tw-text-[11px] tw-font-semibold tw-px-2.5 tw-py-0.5 tw-rounded-full tw-border tw-border-solid tw-tabular-nums ${vpsTone}`}
                          title="Watchdog tự động báo Telegram nếu MT5 EA mất kết nối >= 15 phút hoặc trống lệnh Exness >= 20/25 ngày"
                        >
                          🖥 VPS Exness: {vps.exness_live_online}/{vps.exness_live_total} EA Online
                          {vps.days_since_last_trade != null ? ` · ${vps.days_since_last_trade}/30 ngày trống lệnh` : ''}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      className="tv-bot-mini-btn"
                      onClick={handleExportJournalCsv}
                      title="Xuất toàn bộ nhật ký giao dịch đã đóng ra file CSV mở trực tiếp trên Excel"
                    >
                      📥 Xuất Nhật ký CSV ({(liveAnalytics.journal_rows || []).length})
                    </button>
                  </div>

                  <div className="tw-grid tw-grid-cols-2 sm:tw-grid-cols-5 tw-gap-2.5">
                    <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/45 tw-p-2.5">
                      <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">TWR (Tách nạp/rút)</div>
                      <div className={`tw-text-sm tw-font-bold tw-tabular-nums ${Number(liveAnalytics.twr_pct || 0) >= 0 ? 'tw-text-emerald-600 dark:tw-text-emerald-400' : 'tw-text-rose-500'}`}>
                        {Number(liveAnalytics.twr_pct || 0) >= 0 ? '+' : ''}{Number(liveAnalytics.twr_pct || 0).toFixed(2)}%
                      </div>
                      <div className="tw-text-[10px] tw-text-slate-500 tw-tabular-nums">TWR DD: {Number(liveAnalytics.twr_max_dd_pct || 0).toFixed(2)}%</div>
                    </div>

                    <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/45 tw-p-2.5">
                      <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Lãi chốt / uPnL nổi</div>
                      <div className={`tw-text-sm tw-font-bold tw-tabular-nums ${Number(sm.net_pnl_usd || 0) >= 0 ? 'tw-text-emerald-600 dark:tw-text-emerald-400' : 'tw-text-rose-500'}`}>
                        {fmtUsd(sm.net_pnl_usd || 0, true)}
                      </div>
                      <div className="tw-text-[10px] tw-text-slate-500 tw-tabular-nums">uPnL: {fmtUsd(liveAnalytics.unrealized_pnl_usd || 0, true)}</div>
                    </div>

                    <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/45 tw-p-2.5">
                      <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Win Rate · PF</div>
                      <div className="tw-text-sm tw-font-bold tw-text-slate-900 dark:tw-text-slate-100 tw-tabular-nums">
                        {Number(sm.wr_pct || 0).toFixed(1)}% · PF {Number(sm.pf || 0).toFixed(2)}
                      </div>
                      <div className="tw-text-[10px] tw-text-slate-500 tw-tabular-nums">{sm.trades || 0} lệnh ({sm.wins || 0}W / {sm.losses || 0}L)</div>
                    </div>

                    <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/45 tw-p-2.5">
                      <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">LONG vs SHORT</div>
                      <div className="tw-text-[11.5px] tw-font-semibold tw-text-emerald-600 dark:tw-text-emerald-400 tw-tabular-nums">
                        L: {ls.trades || 0}L · {fmtUsd(ls.net_pnl_usd || 0, true)}
                      </div>
                      <div className="tw-text-[11.5px] tw-font-semibold tw-text-rose-500 tw-tabular-nums">
                        S: {ss.trades || 0}L · {fmtUsd(ss.net_pnl_usd || 0, true)}
                      </div>
                    </div>

                    <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/45 tw-p-2.5">
                      <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Slippage &amp; Phí</div>
                      <div className="tw-text-sm tw-font-bold tw-text-slate-900 dark:tw-text-slate-100 tw-tabular-nums">
                        {slp.samples_count > 0 ? `${Number(slp.avg_slippage_bps || 0) >= 0 ? '+' : ''}${Number(slp.avg_slippage_bps || 0).toFixed(1)} bps` : 'Chưa có mẫu'}
                      </div>
                      <div className="tw-text-[10px] tw-text-slate-500 tw-tabular-nums">
                        Phí+Fund: -{fmtUsd((sm.fees_usd || 0) + (sm.funding_usd || 0))}
                      </div>
                    </div>
                  </div>

                  {monthly.length > 0 && (
                    <div className="tw-mt-3 tw-pt-2.5 tw-border-0 tw-border-t tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/50 tw-flex tw-flex-wrap tw-items-center tw-gap-2">
                      <span className="tw-text-[11px] tw-font-semibold tw-text-slate-500 dark:tw-text-slate-400">Theo tháng:</span>
                      {monthly.slice(0, 6).map((m) => (
                        <span
                          key={m.month}
                          className={`tw-text-[11px] tw-font-semibold tw-px-2 tw-py-0.5 tw-rounded-md tw-border tw-border-solid tw-tabular-nums ${
                            m.net_pnl_usd >= 0
                              ? 'tw-bg-emerald-500/10 tw-text-emerald-700 dark:tw-text-emerald-300 tw-border-emerald-500/25'
                              : 'tw-bg-rose-500/10 tw-text-rose-600 dark:tw-text-rose-300 tw-border-rose-500/25'
                          }`}
                        >
                          {m.month}: {fmtUsd(m.net_pnl_usd, true)} ({m.trades}L · WR {m.wr_pct}%)
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )
            })()}

            {/* Quick 3-Step Interactive Setup & Status Checklist */}
            {(() => {
              const stepTgDone = Boolean(user.telegram?.configured)
              const step2faDone = Boolean(user.totp_enabled)
              const stepAutoDone = Boolean(scheduler?.enabled)
              const doneCount = [stepTgDone, step2faDone, stepAutoDone].filter(Boolean).length
              const allDone = doneCount === 3
              const isSetupExpanded = showSetupGuide === null ? !allDone : showSetupGuide

              return (
                <div className={`tv-bot-setup-card ${allDone ? 'all-done' : ''}`}>
                  <div className="tv-bot-setup-head">
                    <div>
                      <h3>
                        {allDone
                          ? '✅ Hệ thống Bot 24/7 & Bảo mật đã sẵn sàng (3/3)'
                          : `🚀 Hướng dẫn kích hoạt nhanh (${doneCount}/3 bước hoàn tất)`}
                      </h3>
                      <p className="tv-bot-muted">
                        {allDone
                          ? `Telegram 24/7 ✓ · 2FA ✓ · Auto 24/7 đang BẬT (${scheduler?.mode_label || 'Cloud Cron'}${
                              scheduler?.last_run_at ? ` · Quét gần nhất: ${fmtTime(scheduler.last_run_at)}` : ''
                            }).`
                          : 'Bấm trực tiếp nút ở từng bước để xem hướng dẫn chi tiết và kích hoạt ngay lập tức.'}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="tv-bot-mini-btn"
                      onClick={() => setShowSetupGuide(!isSetupExpanded)}
                    >
                      {isSetupExpanded ? 'Thu gọn' : 'Xem chi tiết'}
                    </button>
                  </div>

                  {isSetupExpanded && (
                    <div className="tv-bot-setup-steps">
                      <div className={`tv-bot-setup-step ${stepTgDone ? 'done' : ''}`}>
                        <div className="tv-bot-setup-step-top">
                          <span className="tv-bot-step-num">{stepTgDone ? '✓' : '1'}</span>
                          <strong>Kết nối Telegram 24/7</strong>
                          <span className={`tv-bot-pill ${stepTgDone ? 'green' : 'amber'}`}>
                            {stepTgDone ? 'Đã kết nối ✓' : 'Chưa kết nối'}
                          </span>
                        </div>
                        <p className="tv-bot-muted">
                          Nhận tín hiệu Long/Short, khớp lệnh Paper/Live &amp; cảnh báo đăng nhập trái phép ngay trên điện thoại.
                        </p>
                        <button
                          type="button"
                          className={`tv-bot-mini-btn ${stepTgDone ? '' : 'primary'}`}
                          onClick={handleOpenTelegramGuide}
                        >
                          <Send size={13} />
                          <span>{stepTgDone ? 'Xem / Test lại Telegram' : 'Mở hướng dẫn & Cài Telegram →'}</span>
                        </button>
                      </div>

                      <div className={`tv-bot-setup-step ${step2faDone ? 'done' : ''}`}>
                        <div className="tv-bot-setup-step-top">
                          <span className="tv-bot-step-num">{step2faDone ? '✓' : '2'}</span>
                          <strong>Bật 2FA Google Authenticator</strong>
                          <span className={`tv-bot-pill ${step2faDone ? 'green' : 'amber'}`}>
                            {step2faDone ? 'Đã bật ✓' : 'Chưa bật'}
                          </span>
                        </div>
                        <p className="tv-bot-muted">
                          Quét mã QR 1 chạm bằng app Google Authenticator — chống tuyệt đối kẻ lạ đăng nhập dù lộ mật khẩu.
                        </p>
                        <button
                          type="button"
                          className={`tv-bot-mini-btn ${step2faDone ? '' : 'primary'}`}
                          onClick={handleOpen2faGuide}
                        >
                          <ShieldCheck size={13} />
                          <span>{step2faDone ? 'Xem trạng thái Bảo mật' : 'Quét QR & Bật 2FA ngay →'}</span>
                        </button>
                      </div>

                      <div className={`tv-bot-setup-step ${stepAutoDone ? 'done' : ''}`}>
                        <div className="tv-bot-setup-step-top">
                          <span className="tv-bot-step-num">{stepAutoDone ? '✓' : '3'}</span>
                          <strong>Trạng thái Quét tự động 24/7</strong>
                          <span className={`tv-bot-pill ${stepAutoDone ? 'green' : 'red'}`}>
                            {stepAutoDone ? '🟢 ĐANG BẬT' : '🔴 ĐANG TẮT'}
                          </span>
                        </div>
                        <p className="tv-bot-muted">
                          {stepAutoDone
                            ? `Đang chạy qua ${scheduler?.mode_label || 'Cloud Cron'} · Đã chạy ${scheduler?.runs_count || 0} chu kỳ${
                                scheduler?.last_run_at ? ` · Gần nhất: ${fmtTime(scheduler.last_run_at)}` : ' (chờ chu kỳ cron tiếp theo)'
                              }${
                                scheduler?.last_summary
                                  ? ` · Quét ${scheduler.last_summary.scanned_symbols || 0}${
                                      scheduler.last_summary.target_symbols ? `/${scheduler.last_summary.target_symbols}` : ''
                                    } mã (${scheduler.last_summary.signals_found || 0} tín hiệu)`
                                  : ''
                              }.`
                            : 'Đang tạm dừng toàn bộ lịch quét tự động 24/7. Bấm nút dưới để bật lại ngay.'}
                        </p>
                        {stepAutoDone && scheduler?.is_vercel && Number(scheduler?.seconds_since_last_run || 0) > 2700 && (
                          <p className="tv-bot-muted" style={{ color: '#f59e0b', marginTop: 4 }}>
                            ⏳ Lần Cron gần nhất cách đây {Math.round(Number(scheduler.seconds_since_last_run) / 60)} phút
                            {' '}(GitHub Actions chạy mỗi 20 phút và đôi khi có trễ lịch). Bạn có thể bấm Quét &amp; Khớp ngay để cập nhật tức thì!
                          </p>
                        )}
                        <button
                          type="button"
                          className={`tv-bot-mini-btn ${stepAutoDone ? 'danger' : 'primary'}`}
                          onClick={handleToggleScheduler}
                        >
                          <Radio size={13} />
                          <span>{stepAutoDone ? 'Tạm tắt Auto 24/7' : 'Bật Auto 24/7 ngay'}</span>
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              )
            })()}

            {/* Accounts Overview Cards */}
            <div className="tv-bot-block-head">
              <h3>Danh sách Tài khoản Bot ({accounts.length})</h3>
              <button type="button" className="tv-bot-ghost-btn" onClick={() => setActiveTab('accounts')}>
                <Sliders size={14} />
                <span>Quản lý &amp; Tinh chỉnh</span>
              </button>
            </div>

            <div className="tv-bot-acct-grid">
              {accounts.map((acct) => (
                <div key={acct.id} className={`tv-bot-acct-card ${acct.is_locked ? 'locked' : ''}`}>
                  <div className="tv-bot-acct-top">
                    <div>
                      <div className="tv-bot-acct-name">{formatAccountTitle(acct)}</div>
                      <div className="tv-bot-acct-meta">
                        {STRATEGY_META[acct.strategy]?.shortLabel || acct.strategy} · {acct.direction} · x
                        {acct.leverage} · {acct.open_positions_count}/{acct.max_slots} slot
                      </div>
                    </div>
                    <div className="tv-bot-acct-badges">
                      <span className={`tv-bot-pill ${acct.mode === 'PAPER' ? 'blue' : acct.mode === 'LIVE' ? 'red' : 'amber'}`}>
                        {acct.mode}
                      </span>
                      {acct.is_locked ? (
                        <span className="tv-bot-pill red">🔒 ĐÃ KHÓA (CHỈ BÁO)</span>
                      ) : acct.is_paused ? (
                        <span className="tv-bot-pill amber">⏸ TẠM DỪNG</span>
                      ) : (
                        <span className="tv-bot-pill green">● ĐANG CHẠY</span>
                      )}
                    </div>
                  </div>

                  {acct.circuit_breaker_reason && (
                    <div className="tv-bot-breaker-note">🛑 {acct.circuit_breaker_reason}</div>
                  )}

                  <div className="tv-bot-acct-stats">
                    <div>
                      <span>Tài sản Live</span>
                      <strong>{fmtUsd(acct.live_equity_usd)}</strong>
                    </div>
                    <div title="Tổng lãi/lỗ giao dịch thực tế của Bot (đã chốt + đang mở) từ trước tới nay — không bị sai lệch bởi tiền nạp/rút hay chuyển ví.">
                      <span>PnL Bot (Toàn bộ)</span>
                      <strong className={acct.total_pnl_usd >= 0 ? 'pos' : 'neg'}>
                        {fmtUsd(acct.total_pnl_usd, true)} ({acct.total_pnl_pct >= 0 ? '+' : ''}
                        {acct.total_pnl_pct}%)
                      </strong>
                    </div>
                    <div>
                      <span>Drawdown</span>
                      <strong>-{acct.current_dd_pct}% / -{acct.max_dd_pct}%</strong>
                    </div>
                  </div>

                  <div className="tv-bot-acct-actions">
                    <button type="button" className="tv-bot-mini-btn" onClick={() => handleToggleLock(acct)}>
                      {acct.is_locked ? <Unlock size={13} /> : <Lock size={13} />}
                      <span>{acct.is_locked ? 'Mở khóa' : 'Khóa ví'}</span>
                    </button>
                    <button type="button" className="tv-bot-mini-btn" onClick={() => handleTogglePause(acct)}>
                      {acct.is_paused ? <Play size={13} /> : <Pause size={13} />}
                      <span>{acct.is_paused ? 'Chạy tiếp' : 'Tạm dừng'}</span>
                    </button>
                    <button
                      type="button"
                      className="tv-bot-mini-btn"
                      disabled={isScanning}
                      onClick={() => handleRunScan(acct.id)}
                    >
                      <RefreshCw size={13} />
                      <span>Quét</span>
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {/* Emergency Panic Close All Box */}
            <div className="tv-bot-panic-box">
              <div className="tv-bot-panic-info">
                <AlertTriangle size={20} color="#ef4444" style={{ flexShrink: 0 }} />
                <div>
                  <strong>Nút Khẩn Cấp (PANIC CLOSE ALL)</strong>
                  <p>
                    Đóng tức thì toàn bộ vị thế đang mở ở mọi tài khoản, khóa toàn bộ ví về chế độ{' '}
                    <code>ALERT_ONLY</code> và bắn cảnh báo khẩn cấp về Telegram. Yêu cầu xác nhận 2 bước (PIN / 2FA).
                  </p>
                </div>
              </div>
              <button
                type="button"
                className="tv-bot-panic-btn"
                onClick={() => setPanicTarget({ accountId: null, label: 'TOÀN BỘ TÀI KHOẢN' })}
              >
                🚨 PANIC CLOSE ALL
              </button>
            </div>
          </div>
          )
        })()}

        {/* ================= TAB 2: ACCOUNTS & ENCRYPTED VAULT (SEPARATED TEST vs LIVE ZONES) ================= */}
        {activeTab === 'accounts' && (() => {
          const testAccounts = accounts.filter((a) => !isLiveWallet(a))
          const liveAccounts = accounts.filter((a) => isLiveWallet(a))
          const visibleAccounts =
            accountsZone === 'LIVE' ? liveAccounts : accountsZone === 'TEST' ? testAccounts : accounts

          return (
            <div className="tv-bot-section">
              <div className="tv-bot-block-head">
                <div>
                  <h3>Quản lý Đa Tài Khoản · Tách riêng TEST &amp; TRADE THẬT</h3>
                  <p className="tv-bot-muted">
                    Mỗi ví dùng két sắt API Key AES-256-GCM riêng biệt — tách rõ ràng giữa môi trường chạy thử (Demo/Paper) và tiền thật (LIVE).
                  </p>
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className="tv-bot-scan-btn"
                    onClick={handleOpenAutoAllocate}
                    title="Tự đọc số dư thật từ Binance & Exness và chia tỷ trọng tối ưu chuẩn 30/40/30"
                  >
                    <span>⚖️ Tự động Chia vốn Tối ưu</span>
                  </button>
                  <button
                    type="button"
                    className="tv-bot-mini-btn primary"
                    onClick={() => handleOpenCreateAccountModal(false)}
                  >
                    <Plus size={14} />
                    <span>+ Ví Test / Demo</span>
                  </button>
                  <button
                    type="button"
                    className="tv-bot-live-add-btn"
                    onClick={() => handleOpenCreateAccountModal(true)}
                  >
                    <ShieldCheck size={14} />
                    <span>+ Kết nối Ví Trade Thật (LIVE)</span>
                  </button>
                </div>
              </div>

              {/* Dedicated Test vs Live Environment Switcher */}
              <div className="tv-bot-zone-switcher">
                <button
                  type="button"
                  className={`tv-bot-zone-tab test ${accountsZone === 'TEST' ? 'active' : ''}`}
                  onClick={() => setAccountsZone('TEST')}
                >
                  <span>🧪 Khu vực TEST / DEMO (Tiền ảo)</span>
                  <span className="tv-bot-zone-count">{testAccounts.length}</span>
                </button>
                <button
                  type="button"
                  className={`tv-bot-zone-tab live ${accountsZone === 'LIVE' ? 'active' : ''}`}
                  onClick={() => setAccountsZone('LIVE')}
                >
                  <span>💰 Khu vực TRADE THẬT (LIVE · Tiền thật)</span>
                  <span className="tv-bot-zone-count">{liveAccounts.length}</span>
                </button>
                <button
                  type="button"
                  className={`tv-bot-zone-tab all ${accountsZone === 'ALL' ? 'active' : ''}`}
                  onClick={() => setAccountsZone('ALL')}
                >
                  <span>📋 Tất cả</span>
                  <span className="tv-bot-zone-count">{accounts.length}</span>
                </button>
              </div>

              {/* Zone-Specific Clear Guide Banner */}
              {accountsZone === 'TEST' && (
                <div className="tv-bot-guide-box">
                  <div className="tv-bot-guide-title">🧪 Môi trường TEST / DEMO — 100% tiền ảo, không chạm tiền thật:</div>
                  <div style={{ fontSize: 12.5 }}>
                    • <strong>Binance Demo / Testnet (Crypto):</strong> Tạo Key HMAC tại{' '}
                    <a href="https://demo.binance.com" target="_blank" rel="noreferrer"><strong>demo.binance.com ↗</strong></a>{' '}
                    → gắn vào ví <strong>TOP 2 Crypto</strong> → bấm <strong>Test Binance</strong> → đổi chế độ sang <code>TESTNET</code>.<br />
                    • <strong>Vàng/Bạc &amp; Cổ phiếu Mỹ (Exness):</strong> Chạy ở chế độ <code>PAPER</code> và nhận kèo chi tiết qua Telegram để đối chiếu trên Exness Demo.
                  </div>
                </div>
              )}

              {accountsZone === 'LIVE' && (
                showLiveGuide ? (
                  <div className="tv-bot-live-guide-box">
                    <div className="tv-bot-panel-head" style={{ marginBottom: 6 }}>
                      <div className="tv-bot-live-guide-title" style={{ margin: 0 }}>
                        💰 KHU VỰC TRADE THẬT (LIVE · TIỀN THẬT) — Quy trình kết nối an toàn 4 bước
                      </div>
                      <button type="button" className="tv-bot-mini-btn" onClick={() => setShowLiveGuide(false)}>
                        Thu gọn
                      </button>
                    </div>
                    <ol className="tv-bot-guide-list">
                      <li>
                        <strong>Tạo ví LIVE tách riêng:</strong> Bấm nút <strong>+ Kết nối Ví Trade Thật (LIVE)</strong> bên trên (không dùng chung ví với Testnet để tránh nhầm lẫn).
                      </li>
                      <li>
                        <strong>Tạo API Key trên Binance thật (<code>binance.com</code> · đã duyệt KYC):</strong> Chọn <strong>Self-generated (Ed25519)</strong> <em>(dùng nút tạo cặp khóa trong hộp gắn Key; HMAC chỉ mở được Futures khi có IP tĩnh)</em> → chỉ tích{' '}
                        <code>✅ Enable Reading</code> và <code>✅ Enable Futures</code> → <strong>TUYỆT ĐỐI TẮT <code>Enable Withdrawals</code> (Rút tiền)</strong>!
                      </li>
                      <li>
                        <strong>Gắn Key &amp; Kiểm tra bảo mật:</strong> Bấm <strong>Gắn API Key LIVE</strong> → bấm <strong>Test Binance</strong> (hệ thống tự kiểm tra số dư ví Futures thật và <strong>báo động đỏ nếu phát hiện Key lỡ bật quyền Rút tiền</strong>!).
                      </li>
                      <li>
                        <strong>Bật công tắc LIVE (2 lớp 2FA/PIN):</strong> Bấm nút <strong>🚀 Kích hoạt LIVE</strong> trên thẻ ví → nhập mã <strong>PIN / 2FA 6 số</strong> để bắt đầu chạy tiền thật. *(Với Vàng/Bạc trên Exness, dùng kênh Telegram hoặc cầu nối EA MT5).*
                      </li>
                    </ol>
                  </div>
                ) : (
                  <div className="tv-bot-compact-guide-bar">
                    <span>💰 <strong>Khu vực LIVE (Tiền thật)</strong> — API Ed25519 (tắt Rút tiền) · Khóa 2FA/PIN 2 lớp · Tự đối soát sàn</span>
                    <button type="button" className="tv-bot-mini-btn" onClick={() => setShowLiveGuide(true)}>
                      Xem hướng dẫn 4 bước
                    </button>
                  </div>
                )
              )}

              {/* V3.1 Unified Default Sync Strip (Single Standard · 0 Liquidations) */}
              {(() => {
                const stdProf =
                  (Array.isArray(overview?.sizing_profiles) && overview.sizing_profiles.find((p) => p.id === 'V31_STANDARD')) ||
                  V31_STANDARD_PROFILE_FALLBACK
                const zoneForSizing = accountsZone === 'ALL' ? (liveAccounts.length > 0 ? 'LIVE' : 'TEST') : accountsZone
                const pillarAccts = visibleAccounts.filter((a) => a.strategy && stdProf.pillars?.[a.strategy])
                if (pillarAccts.length === 0) return null

                const paramsAllSynced = pillarAccts.every((a) => {
                  const p = stdProf.pillars?.[a.strategy]
                  if (!p) return true
                  return (
                    Math.abs(Number(a.risk_per_trade_pct ?? 0) - Number(p.risk_per_trade_pct)) < 0.05 &&
                    Math.abs(Number(a.leverage ?? 0) - Number(p.leverage)) < 0.05 &&
                    Math.abs(Number(a.max_dd_pct ?? 0) - Number(p.max_dd_pct)) < 0.05
                  )
                })
                const namesAllSynced = pillarAccts.every((a) => {
                  const p = stdProf.pillars?.[a.strategy]
                  if (!p) return true
                  const wantName = isLiveWallet(a) ? p.default_name_live : p.default_name_test
                  return !wantName || String(a.name || '').trim() === String(wantName).trim()
                })

                if (paramsAllSynced && namesAllSynced) {
                  return (
                    <div className="tw-rounded-xl tw-border tw-border-solid tw-border-emerald-500/25 tw-bg-emerald-500/5 tw-px-3.5 tw-py-2 tw-mb-2 tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2 tw-text-xs">
                      <span className="tw-font-semibold tw-text-emerald-700 dark:tw-text-emerald-300">
                        ✅ Đang chạy {stdProf.short_label} · Vàng x8/R3% (Khiên 0.4×+CarverVol) · Crypto x2/x1.5 L/S 3% (Beta60+YZFloor+HouseMoney) · CP Mỹ x2/R3% (Slot2×+PradoMeta+Breadth+YZBlend)
                      </span>
                      <span className="tw-text-[11px] tw-text-slate-500 dark:tw-text-slate-400">
                        {stdProf.badge}
                      </span>
                    </div>
                  )
                }

                return (
                  <div className="tw-rounded-xl tw-border tw-border-solid tw-border-emerald-500/35 tw-bg-white/95 dark:tw-bg-[#151b26]/90 tw-p-3.5 tw-shadow-sm tw-mb-2 tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-3">
                    <div className="tw-flex tw-flex-col tw-gap-0.5">
                      <div className="tw-text-xs tw-font-bold tw-text-slate-900 dark:tw-text-slate-100">
                        ⚡ Đồng bộ {pillarAccts.length} ví ({zoneForSizing}) lên {stdProf.short_label}
                      </div>
                      <div className="tw-text-[11.5px] tw-text-slate-600 dark:tw-text-slate-300">
                        {stdProf.description} · <strong className="tw-text-emerald-600 dark:tw-text-emerald-400">{stdProf.badge}</strong>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        setSizingConfirmCode('')
                        setSizingRenameStd(true)
                        setSizingModal({
                          profile: stdProf,
                          zone: zoneForSizing,
                          targets: pillarAccts,
                        })
                      }}
                      className="tv-bot-scan-btn"
                      style={{ padding: '7px 14px', fontSize: 12.5, whiteSpace: 'nowrap' }}
                    >
                      <span>⚡ Đồng bộ Chuẩn Tối ưu ngay</span>
                    </button>
                  </div>
                )
              })()}

              {visibleAccounts.length === 0 ? (
                <div className="tv-bot-empty">
                  <Wallet size={28} />
                  {accountsZone === 'LIVE' ? (
                    <>
                      <p>
                        <strong>Chưa có ví Trade Thật (LIVE) nào.</strong> Khuyên chạy thử 1 tuần ở tab{' '}
                        <strong>🧪 TEST / DEMO</strong> trước, khi sẵn sàng hãy bấm nút dưới để tạo ví tiền thật riêng!
                      </p>
                      <button
                        type="button"
                        className="tv-bot-live-add-btn"
                        onClick={() => handleOpenCreateAccountModal(true)}
                      >
                        <ShieldCheck size={15} />
                        <span>+ Tạo &amp; Kết nối Ví Trade Thật (LIVE) đầu tiên</span>
                      </button>
                    </>
                  ) : (
                    <p>Chưa có tài khoản nào trong mục này.</p>
                  )}
                </div>
              ) : (
                <div className="tv-bot-acct-list">
                  {visibleAccounts.map((acct) => {
                    const acctIsLiveZone = isLiveWallet(acct)
                    return (
                      <div
                        key={acct.id}
                        className={`tv-bot-acct-detail-card ${acct.mode === 'LIVE' ? 'is-live-card' : acctIsLiveZone ? 'is-live-staging' : 'is-test-card'}`}
                      >
                        <div className="tv-bot-acct-top">
                          <div>
                            <div className="tv-bot-acct-name">
                              {formatAccountTitle(acct)}
                            </div>
                            <div className="tv-bot-acct-meta">
                              Sàn: <strong>{acct.exchange}</strong> · Chiến lược:{' '}
                              <strong>{STRATEGY_META[acct.strategy]?.label || acct.strategy}</strong>
                            </div>
                          </div>
                          <div className="tv-bot-acct-badges">
                            <span className={`tv-bot-pill ${acct.mode === 'LIVE' ? 'red' : acct.mode === 'TESTNET' ? 'green' : acct.mode === 'PAPER' ? 'blue' : 'amber'}`}>
                              {acct.mode === 'LIVE'
                                ? '💰 LIVE (TIỀN THẬT)'
                                : acct.mode === 'TESTNET'
                                ? '🧪 TESTNET (DEMO)'
                                : acct.mode === 'PAPER'
                                ? '🧪 PAPER'
                                : '🔔 ALERT ONLY'}
                            </span>
                            {acct.is_locked ? (
                              <span className="tv-bot-pill red">🔒 ĐÃ KHÓA (CHỈ BÁO)</span>
                            ) : acct.is_paused ? (
                              <span className="tv-bot-pill amber">⏸ TẠM DỪNG</span>
                            ) : (
                              <span className="tv-bot-pill green">● ĐANG CHẠY</span>
                            )}
                          </div>
                        </div>

                        {acct.circuit_breaker_reason && (
                          <div className="tv-bot-breaker-note" style={{ marginBottom: 8 }}>
                            🛑 {acct.circuit_breaker_reason}
                          </div>
                        )}

                        {/* Package A: 2-tier Account Metrics + Collapsible Technical Params */}
                        {(() => {
                          const showExchangeBal = Boolean(acct.last_exchange_sync_at || (isBinanceAccount(acct) && (acct.mode === 'TESTNET' || acct.mode === 'LIVE')))
                          const isExpanded = Boolean(expandedAcctParams[acct.id])
                          return (
                            <div className="tw-flex tw-flex-col tw-gap-2 tw-my-1.5">
                              <div className="tw-grid tw-grid-cols-2 sm:tw-grid-cols-4 lg:tw-grid-cols-6 tw-gap-2">
                                {showExchangeBal && (
                                  <div className="tw-rounded-lg tw-border tw-border-solid tw-border-emerald-500/25 tw-bg-emerald-500/5 tw-px-2.5 tw-py-1.5 tw-tabular-nums">
                                    <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Số dư thật</div>
                                    <div className="tw-text-sm tw-font-bold tw-text-emerald-600 dark:tw-text-emerald-400">
                                      {acct.last_exchange_sync_at ? fmtUsd(acct.exchange_wallet_usd) : 'Chưa đồng bộ'}
                                    </div>
                                  </div>
                                )}
                                {acct.last_exchange_sync_at && (
                                  <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/50 tw-px-2.5 tw-py-1.5 tw-tabular-nums">
                                    <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Khả dụng</div>
                                    <div className="tw-text-sm tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">
                                      {fmtUsd(acct.exchange_available_usd)}
                                    </div>
                                  </div>
                                )}
                                <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/50 tw-px-2.5 tw-py-1.5 tw-tabular-nums">
                                  <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Vốn hiệu lực</div>
                                  <div className="tw-text-sm tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">
                                    {fmtUsd(acct.equity_usd)}
                                  </div>
                                </div>
                                <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/50 tw-px-2.5 tw-py-1.5 tw-tabular-nums">
                                  <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Risk / lệnh</div>
                                  <div className="tw-text-sm tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">
                                    {acct.risk_per_trade_pct ?? 2.5}%
                                  </div>
                                </div>
                                <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/60 tw-bg-slate-50/70 dark:tw-bg-slate-900/50 tw-px-2.5 tw-py-1.5 tw-tabular-nums">
                                  <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Đòn bẩy / Chiều</div>
                                  <div className="tw-text-sm tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">
                                    x{acct.leverage} · {acct.direction}
                                  </div>
                                </div>
                                <button
                                  type="button"
                                  onClick={() =>
                                    setExpandedAcctParams((prev) => ({ ...prev, [acct.id]: !prev[acct.id] }))
                                  }
                                  className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-300/70 dark:tw-border-slate-700/70 tw-bg-slate-100/70 dark:tw-bg-slate-800/60 hover:tw-border-sky-500/50 tw-px-2.5 tw-py-1.5 tw-text-left tw-cursor-pointer tw-transition-colors"
                                >
                                  <div className="tw-text-[10.5px] tw-text-slate-500 dark:tw-text-slate-400">Tham số kỹ thuật</div>
                                  <div className="tw-text-xs tw-font-semibold tw-text-sky-600 dark:tw-text-sky-400">
                                    {isExpanded ? 'Thu gọn ▴' : 'Xem chi tiết ▾'}
                                  </div>
                                </button>
                              </div>
                              {isExpanded && (
                                <div className="tv-bot-param-chips">
                                  <span>
                                    Chế độ vốn:{' '}
                                    <b>
                                      {acct.sync_exchange_balance !== false
                                        ? '🔄 Toàn ví (Lãi kép)'
                                        : `🔒 Cố định ${fmtUsd(acct.capital_usd)}`}
                                    </b>
                                  </span>
                                  <span>Slots (Cùng chiều): <b>{acct.max_slots} ({acct.max_same_dir_slots ?? acct.max_slots})</b></span>
                                  <span>Cooldown SL: <b>{acct.cooldown_bars ?? 2} nến</b></span>
                                  <span>Spike Guard: <b>{Number(acct.spike_guard_atr || 0) > 0 ? `>${acct.spike_guard_atr}×ATR` : 'Tắt'}</b></span>
                                  <span>Điểm vào: <b>{acct.entry_style || 'LIMIT_RETEST_CLOSE'}</b></span>
                                  <span>Ra lệnh: <b>{acct.strategy === 'bot_gold_4h1d_keltner' ? '🔥 L: 5CB+ExtE20≤2.5+PYR1×+Trail5@4R+🛡DXY/TNX 0.4×+CarverVol / BullMR | S: Bear RSI>88+IBS≥0.7' : acct.strategy === 'bot_crypto_1d_supertrend' ? '🔥 L/S 3%·Beta60+YZFloor+HouseMoney | L: ST+Vol≥1×+StepSL+MR SL2× | S: Bear SL2×+TP4R+MFE60%' : acct.strategy === 'us_mega15_1d_rsi2' ? '🎯 Slot2×+PradoMeta±30%+Breadth+YZBlend · >EMA50+ADX≥22+Thoát >High[-1] · Exness lọc 15 ETF' : acct.strategy === 'vn_sniper_1d' ? '🚀 BE@+5% (+0.5%) + Chandelier 2.0×ATR (Bỏ trần TP) · SL -7% · T+2.5' : acct.use_partial_tp_runner !== false ? '🎯 Chốt 50%@1.5R + BE + Runner' : 'TP cố định'}</b></span>
                                  <span>Cắt lỗ ngày / DD: <b>-{acct.daily_max_loss_pct}% / -{acct.max_dd_pct}%</b></span>
                                </div>
                              )}
                            </div>
                          )
                        })()}
                        {acct.last_exchange_error && (
                          <div className="tv-bot-error-box" style={{ marginTop: 6, marginBottom: 6, fontSize: 12 }}>
                            ⚠️ Lỗi đồng bộ sàn gần nhất: {acct.last_exchange_error}
                          </div>
                        )}

                        {/* Write-Only Vault Status — Exchange-Aware (Binance API vs Exness CFD) */}
                        {isBinanceAccount(acct) ? (
                          <div className="tv-bot-vault-strip">
                            <div className="tv-bot-vault-info">
                              <KeyRound size={15} color={acct.credentials?.configured ? '#10b981' : '#94a3b8'} />
                              {acct.credentials?.configured ? (
                                <span>
                                  {acctIsLiveZone ? '💰 API Key Binance LIVE' : '🧪 API Key Binance Demo'}:{' '}
                                  <code>{acct.credentials.api_key_mask}</code> ·{' '}
                                  <em>{acct.credentials.permissions_note}</em> (Write-Only)
                                </span>
                              ) : (
                                <span>
                                  {acctIsLiveZone
                                    ? 'Chưa gắn API Key LIVE từ binance.com — bấm "Gắn API Key LIVE" bên phải'
                                    : 'Chưa gắn API Key Binance Demo — đang chạy an toàn bằng Paper / Alert-Only'}
                                </span>
                              )}
                            </div>
                            <div className="tv-bot-vault-btns">
                              <button
                                type="button"
                                className="tv-bot-mini-btn"
                                onClick={() => {
                                  setVaultAcct(acct)
                                  setVaultForm({
                                    api_key: '',
                                    api_secret: '',
                                    passphrase: '',
                                    key_label: (acct.credentials?.configured && acct.credentials?.key_label) || (acctIsLiveZone ? 'Binance LIVE' : 'Binance Demo/Testnet'),
                                    permissions_note:
                                      (acct.credentials?.configured && acct.credentials?.permissions_note) ||
                                      (acctIsLiveZone ? 'LIVE Futures Only (No Withdraw)' : 'Binance Demo Futures (Testnet)'),
                                    confirm_code: '',
                                  })
                                }}
                              >
                                <KeyRound size={13} />
                                <span>
                                  {acct.credentials?.configured
                                    ? 'Đổi API Key'
                                    : acctIsLiveZone
                                    ? 'Gắn API Key LIVE'
                                    : 'Gắn API Key Testnet'}
                                </span>
                              </button>
                              {acct.credentials?.configured && (
                                <>
                                  <button
                                    type="button"
                                    className="tv-bot-mini-btn primary"
                                    disabled={testingAcctId === acct.id}
                                    onClick={() => handleTestExchange(acct)}
                                  >
                                    <RefreshCw size={13} className={testingAcctId === acct.id ? 'tv-spin' : ''} />
                                    <span>
                                      {testingAcctId === acct.id
                                        ? 'Đang kiểm tra...'
                                        : acct.mode === 'LIVE'
                                        ? 'Test Binance LIVE'
                                        : 'Test Binance'}
                                    </span>
                                  </button>
                                  {(acct.mode === 'TESTNET' || acct.mode === 'LIVE') && (
                                    <button
                                      type="button"
                                      className="tv-bot-mini-btn"
                                      disabled={syncingAcctId === acct.id}
                                      onClick={() => handleSyncExchange(acct)}
                                      title="Đồng bộ ngay số dư nạp/rút mới nhất và đối soát vị thế/SL thật trên Binance"
                                    >
                                      <RefreshCw size={13} className={syncingAcctId === acct.id ? 'tv-spin' : ''} />
                                      <span>{syncingAcctId === acct.id ? 'Đang đồng bộ...' : '🔄 Đồng bộ sàn'}</span>
                                    </button>
                                  )}
                                  <button
                                    type="button"
                                    className="tv-bot-mini-btn danger"
                                    title="Gỡ API Key"
                                    onClick={() => handleDeleteVault(acct)}
                                  >
                                    <Trash2 size={13} />
                                  </button>
                                </>
                              )}
                            </div>
                          </div>
                        ) : (
                          <div className="tv-bot-vault-strip">
                            <div className="tv-bot-vault-info">
                              <ShieldCheck size={15} color={acct.mt5_bridge?.online ? '#10b981' : '#38bdf8'} />
                              {acct.mt5_bridge?.configured ? (
                                <span>
                                  <strong>
                                    {acct.mt5_bridge.online ? '🟢 Exness MT5 EA ĐANG KẾT NỐI' : '🟡 Exness MT5 EA đã tạo Token'}
                                  </strong>{' '}
                                  (<code>{acct.mt5_bridge.token_mask}</code>)
                                  {acct.mt5_bridge.broker_info ? ` · ${acct.mt5_bridge.broker_info}` : ''}
                                  {acct.last_exchange_sync_at
                                    ? ` · Số dư MT5: ${fmtUsd(acct.exchange_wallet_usd)} (Khả dụng ${fmtUsd(acct.exchange_available_usd)})`
                                    : ' · Chờ EA MT5 gửi nhịp đầu tiên (120s)'}
                                </span>
                              ) : (
                                <span>
                                  <strong>Sàn Exness CFD / Cổ phiếu</strong> — Chạy <strong>Paper + Telegram (có sẵn số Lot Exness)</strong>, hoặc gắn <strong>Cầu nối Exness MT5 EA (.mq5)</strong> để tự động đồng bộ nạp/rút &amp; khớp lệnh 100%!
                                </span>
                              )}
                            </div>
                            <div className="tv-bot-vault-btns">
                              {acct.mt5_bridge?.configured && (
                                <button
                                  type="button"
                                  className="tv-bot-mini-btn"
                                  onClick={async () => {
                                    await loadAllData()
                                    notifyToast('info', `🔄 Đã làm mới số dư MT5 cho ${acct.name}.`)
                                  }}
                                  title="Tải lại số dư MT5 mới nhất từ EA"
                                >
                                  <RefreshCw size={13} />
                                  <span>Làm mới</span>
                                </button>
                              )}
                              <button
                                type="button"
                                className="tv-bot-mini-btn primary"
                                onClick={() => {
                                  setMt5ModalAcct(acct)
                                  setMt5GeneratedToken('')
                                  setMt5ConfirmCode('')
                                }}
                              >
                                <KeyRound size={13} />
                                <span>{acct.mt5_bridge?.configured ? '🔌 Quản lý MT5 EA' : '🔌 Kết nối Exness MT5 EA'}</span>
                              </button>
                              <button
                                type="button"
                                className="tv-bot-mini-btn"
                                onClick={() => setExnessGuideAcct(acct)}
                              >
                                <span>📖 Hướng dẫn</span>
                              </button>
                              {acct.credentials?.configured && (
                                <button
                                  type="button"
                                  className="tv-bot-mini-btn danger"
                                  onClick={() => handleDeleteVault(acct)}
                                >
                                  <Trash2 size={13} />
                                  <span>Gỡ Key Binance thừa</span>
                                </button>
                              )}
                            </div>
                          </div>
                        )}

                        <div className="tv-bot-acct-actions-bar">
                          <div className="tv-bot-acct-actions-group">
                            {isBinanceAccount(acct) && !acctIsLiveZone && acct.credentials?.configured && acct.mode !== 'TESTNET' && (
                              <button
                                type="button"
                                className="tv-bot-scan-btn"
                                style={{ padding: '6px 11px', fontSize: 12 }}
                                onClick={() => handleQuickSwitchToTestnet(acct)}
                              >
                                <span>🚀 Bật chạy TESTNET (DEMO) ngay</span>
                              </button>
                            )}
                            {acctIsLiveZone && acct.mode !== 'LIVE' && (acct.credentials?.configured || acct.mt5_bridge?.configured) && (
                              <button
                                type="button"
                                className="tv-bot-live-add-btn"
                                onClick={() => setEditingAcct({ ...acct, mode: 'LIVE', confirm_code: '' })}
                              >
                                <span>🚀 Kích hoạt LIVE (Tiền thật)</span>
                              </button>
                            )}
                            <button
                              type="button"
                              className="tv-bot-mini-btn"
                              onClick={() => {
                                setBalanceModalAcct(acct)
                                setBalanceForm({ action: 'DEPOSIT', amount_usd: '', note: '' })
                              }}
                              title="Cập nhật nhanh khi nạp thêm / rút bớt vốn trên Exness, chứng khoán hoặc khớp lại số dư thực tế (không báo lỗi Drawdown giả)"
                            >
                              <Wallet size={13} />
                              <span>Nạp / Rút vốn</span>
                            </button>
                            <button
                              type="button"
                              className="tv-bot-mini-btn primary"
                              onClick={() => setEditingAcct({ ...acct, confirm_code: '' })}
                            >
                              <Sliders size={13} />
                              <span>Điều chỉnh tham số</span>
                            </button>
                          </div>

                          <div className="tv-bot-acct-actions-group danger-zone">
                            <button type="button" className="tv-bot-mini-btn" onClick={() => handleToggleLock(acct)}>
                              {acct.is_locked ? <Unlock size={13} /> : <Lock size={13} />}
                              <span>{acct.is_locked ? 'Mở khóa ví' : 'Khóa ví'}</span>
                            </button>
                            <button type="button" className="tv-bot-mini-btn" onClick={() => handleTogglePause(acct)}>
                              {acct.is_paused ? <Play size={13} /> : <Pause size={13} />}
                              <span>{acct.is_paused ? 'Chạy tiếp' : 'Tạm dừng'}</span>
                            </button>
                            <button
                              type="button"
                              className="tv-bot-mini-btn danger"
                              onClick={() => setPanicTarget({ accountId: acct.id, label: acct.name })}
                            >
                              🚨 Panic Close
                            </button>
                            <button type="button" className="tv-bot-mini-btn danger" onClick={() => handleDeleteAcct(acct)}>
                              <Trash2 size={13} />
                              <span>Xóa</span>
                            </button>
                          </div>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}
            </div>
          )
        })()}

        {/* ================= TAB 3: POSITIONS & ORDERS ================= */}
        {activeTab === 'positions' && (() => {
          const posLongCount = positions.filter((p) => p.side === 'LONG').length
          const posShortCount = positions.filter((p) => p.side === 'SHORT').length
          const ordLongCount = orders.filter((o) => o.side === 'LONG').length
          const ordShortCount = orders.filter((o) => o.side === 'SHORT').length
          const activeAllCount = positionsTab === 'ORDERS' ? orders.length : positions.length
          const activeLongCount = positionsTab === 'ORDERS' ? ordLongCount : posLongCount
          const activeShortCount = positionsTab === 'ORDERS' ? ordShortCount : posShortCount
          const filteredPositions = positions.filter(
            (p) => posSideFilter === 'ALL' || p.side === posSideFilter
          )
          const filteredOrders = orders.filter(
            (o) => posSideFilter === 'ALL' || o.side === posSideFilter
          )

          return (
          <div className="tv-bot-section">
            <div className="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2.5">
              <div className="tv-bot-subtabs">
                {[
                  { id: 'OPEN', label: `Đang mở (${summary.open_positions_count || 0})` },
                  { id: 'CLOSED', label: `Đã đóng (${summary.closed_trades_count || 0})` },
                  { id: 'ORDERS', label: 'Sổ lệnh (Orders)' },
                ].map((st) => (
                  <button
                    key={st.id}
                    type="button"
                    className={`tv-bot-subtab ${positionsTab === st.id ? 'active' : ''}`}
                    onClick={() => setPositionsTab(st.id)}
                  >
                    {st.label}
                  </button>
                ))}
              </div>

              {/* Phase 3: Quick Direction Filter Chips (LONG / SHORT) */}
              <div className="tw-inline-flex tw-flex-wrap tw-items-center tw-gap-1.5" role="group" aria-label="Lọc chiều lệnh">
                {[
                  {
                    id: 'ALL',
                    label: `Tất cả (${activeAllCount})`,
                    activeCls: 'tw-bg-sky-500/20 tw-text-sky-700 dark:tw-text-sky-300 tw-border-sky-500/50',
                  },
                  {
                    id: 'LONG',
                    label: `LONG ↑ (${activeLongCount})`,
                    activeCls: 'tw-bg-emerald-500/20 tw-text-emerald-700 dark:tw-text-emerald-300 tw-border-emerald-500/50',
                  },
                  {
                    id: 'SHORT',
                    label: `SHORT ↓ (${activeShortCount})`,
                    activeCls: 'tw-bg-rose-500/20 tw-text-rose-700 dark:tw-text-rose-300 tw-border-rose-500/50',
                  },
                ].map((chip) => {
                  const isActive = posSideFilter === chip.id
                  return (
                    <button
                      key={chip.id}
                      type="button"
                      onClick={() => setPosSideFilter(chip.id)}
                      className={`tw-inline-flex tw-items-center tw-gap-1 tw-px-2.5 tw-py-1 tw-rounded-full tw-text-xs tw-font-semibold tw-border tw-border-solid tw-transition-colors tw-cursor-pointer tw-tabular-nums ${
                        isActive
                          ? chip.activeCls
                          : 'tw-bg-slate-100/80 dark:tw-bg-slate-800/70 tw-text-slate-600 dark:tw-text-slate-400 tw-border-slate-300/70 dark:tw-border-slate-700/70 hover:tw-text-slate-900 dark:hover:tw-text-slate-200 hover:tw-border-slate-400 dark:hover:tw-border-slate-500'
                      }`}
                    >
                      {chip.label}
                    </button>
                  )
                })}
              </div>
            </div>

            {positionsTab !== 'ORDERS' ? (
              positions.length === 0 ? (
                <div className="tv-bot-empty">
                  <Activity size={28} />
                  <p>
                    {positionsTab === 'OPEN'
                      ? 'Chưa có vị thế nào đang mở. Bấm "Quét & Khớp ngay" ở góc trên để quét nến 4h+1D mới nhất.'
                      : 'Chưa có lịch sử vị thế đã đóng.'}
                  </p>
                </div>
              ) : filteredPositions.length === 0 ? (
                <div className="tv-bot-empty">
                  <Activity size={24} />
                  <p>Không có vị thế {posSideFilter} nào trong mục này.</p>
                  <button
                    type="button"
                    className="tv-bot-mini-btn"
                    onClick={() => setPosSideFilter('ALL')}
                  >
                    Xem tất cả ({positions.length})
                  </button>
                </div>
              ) : (
                <div className="tv-bot-pos-list">
                  {filteredPositions.map((pos) => {
                    const isLong = pos.side === 'LONG'
                    const liveFeed = positionsTab === 'OPEN' ? livePosPrices[String(pos.symbol || '').toUpperCase().trim()] : null
                    const livePx = liveFeed?.price > 0 ? Number(liveFeed.price) : Number(pos.current_price || 0)
                    const entryPx = Number(pos.entry_price || 0)
                    const qtyVal = Number(pos.qty || 0)
                    const marginVal = Number(pos.margin_usd || 0) > 0
                      ? Number(pos.margin_usd)
                      : (Math.abs(qtyVal * entryPx) / Math.max(Number(pos.leverage || 1), 1))
                    const rawLiveUpnl = liveFeed && entryPx > 0 && qtyVal > 0
                      ? ((isLong ? (livePx - entryPx) : (entryPx - livePx)) * qtyVal) - Number(pos.fee_paid_usd || 0) - Number(pos.funding_paid_usd || 0)
                      : Number(pos.unrealized_pnl_usd || 0)
                    const liveUpnl = liveFeed && marginVal > 0
                      ? Math.max(-marginVal, rawLiveUpnl)
                      : rawLiveUpnl
                    const liveUpnlPct = liveFeed && marginVal > 0
                      ? (liveUpnl / marginVal) * 100
                      : Number(pos.unrealized_pnl_pct || 0)
                    const pnl = positionsTab === 'OPEN' ? liveUpnl : pos.realized_pnl_usd
                    const pnlPct = positionsTab === 'OPEN' ? liveUpnlPct : pos.realized_pnl_pct
                    return (
                      <div key={pos.id} className="tv-bot-pos-card">
                        <div className="tv-bot-pos-head">
                          <div className="tv-bot-pos-title">
                            <span className={`tv-bot-side-tag ${isLong ? 'long' : 'short'}`}>
                              {isLong ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
                              {pos.side} x{pos.leverage}
                            </span>
                            <strong>{pos.symbol}</strong>
                            {fmtExnessLotHint(pos.symbol, pos.qty, pos.strategy) && (
                              <span className="tv-bot-pill blue">
                                📦 {fmtExnessLotHint(pos.symbol, pos.qty, pos.strategy)}
                              </span>
                            )}
                            {Boolean(pos.partial_tp_done) && (
                              <span className="tv-bot-pill green">
                                🎯 {pos.partial_tp2_done ? 'Đã chốt Bậc 2 (SL +1R)' : `Đã chốt ${pos.strategy === 'bot_gold_4h1d_keltner' ? (pos.side === 'SHORT' ? '45%' : '35%') : pos.strategy === 'bot_crypto_1d_supertrend' ? (pos.side === 'SHORT' ? '60%' : '35%') : '50%'}`} ({fmtUsd(pos.realized_partial_usd, true)}) · Runner
                              </span>
                            )}
                            <span className="tv-bot-muted">{pos.account_name}</span>
                          </div>
                          <div className={`tv-bot-pos-pnl ${pnl >= 0 ? 'pos' : 'neg'}`}>
                            {fmtUsd(pnl, true)} ({pnlPct >= 0 ? '+' : ''}
                            {Number(pnlPct || 0).toFixed(2)}%)
                          </div>
                        </div>

                        <div className="tv-bot-pos-grid">
                          <div><span>Giá vào</span><b>{fmtPrice(pos.entry_price)}</b></div>
                          <div>
                            <span>
                              {positionsTab === 'OPEN' ? (
                                <>
                                  Giá hiện tại{' '}
                                  {liveFeed && (
                                    <span style={{ color: '#10b981', fontWeight: 700, fontSize: 10 }}>
                                      ● {liveFeed.source}
                                    </span>
                                  )}
                                </>
                              ) : 'Giá đóng'}
                            </span>
                            <b>{fmtPrice(positionsTab === 'OPEN' ? livePx : pos.exit_price)}</b>
                          </div>
                          <div><span>{pos.partial_tp_done ? 'Trail SL (Hòa vốn+)' : 'SL bảo vệ'}</span><b>{fmtPrice(pos.hard_stop_price || pos.stop_loss_price)}</b></div>
                          <div>
                            <span>
                              {pos.partial_tp2_done
                                ? 'Bậc 2 xong (SL +1R)'
                                : pos.partial_tp_done && pos.partial_tp2_price > 0
                                ? `Bậc 2 (${pos.strategy === 'bot_crypto_1d_supertrend' ? '35%@+3.0R' : pos.side === 'SHORT' ? '30%@+2.5R' : '35%@+3.2R'})`
                                : pos.partial_tp_done
                                ? `Bậc 1 xong (${pos.strategy === 'bot_crypto_1d_supertrend' ? (pos.side === 'SHORT' ? '60%' : '35%') : pos.strategy === 'bot_gold_4h1d_keltner' ? (pos.side === 'SHORT' ? '45%' : '35%') : '50%'})`
                                : pos.strategy === 'bot_gold_4h1d_keltner'
                                ? (pos.entry_kind === 'MR' ? (pos.side === 'SHORT' ? 'BearMR: EMA4 / 3d' : 'BullMR: EMA4 / 3d') : (pos.pyr_done ? 'PYR +1× · Trail 5×@4R' : 'BE@1.5R · PYR@2R · Tr5@4R'))
                                : pos.strategy === 'bot_crypto_1d_supertrend'
                                ? (pos.entry_kind === 'MR' ? 'MR SL2.0× · PrevC / RSI2>75' : pos.side === 'SHORT' ? (pos.pyr_done ? 'ShPYR +0.5× · TP4R · MFE60%' : 'StepSL@1R · TP4R · MFE60%') : (pos.pyr_done ? 'PYR +0.5× · Bảo toàn EMA50' : 'StepSL@1R · BE@1.5R · PYR@1.8R'))
                                : pos.strategy === 'us_mega15_1d_rsi2'
                                ? (pos.side === 'SHORT' ? 'DeathCross SHORT · Tr3×ATR' : 'Thoát: Close > High[-1] / 16D')
                                : pos.strategy === 'vn_sniper_1d'
                                ? 'Gồng sóng VN (T+2.5)'
                                : pos.strategy?.startsWith('bot_gold_')
                                ? 'Chốt 50% (+1.5R)'
                                : 'Chốt 50% (+2R)'}
                            </span>
                            <b>
                              {pos.partial_tp2_done
                                ? fmtUsd(pos.realized_partial_usd, true)
                                : pos.partial_tp_done && pos.partial_tp2_price > 0
                                ? fmtPrice(pos.partial_tp2_price)
                                : pos.partial_tp_done
                                ? fmtUsd(pos.realized_partial_usd, true)
                                : pos.partial_tp_price > 0
                                ? fmtPrice(pos.partial_tp_price)
                                : pos.strategy === 'us_mega15_1d_rsi2'
                                ? 'Sz 2.5× / HardSL 4.5×'
                                : pos.strategy === 'vn_sniper_1d'
                                ? 'BE@+5% + Chand 2×ATR'
                                : '—'}
                            </b>
                          </div>
                          <div><span>Mục tiêu phần còn lại</span><b>{pos.take_profit_price > 0 ? fmtPrice(pos.take_profit_price) : 'Chandelier Trail Runner'}</b></div>
                          <div><span>Phí + Funding</span><b>{fmtUsd((pos.fee_paid_usd || 0) + (pos.funding_paid_usd || 0))}</b></div>
                        </div>

                        <div className="tv-bot-pos-foot">
                          <span className="tv-bot-muted">
                            Mở: {fmtTime(pos.opened_at)}
                            {pos.exit_reason ? ` · Lý do: ${pos.exit_reason}` : ''}
                          </span>
                          <div className="tv-bot-acct-actions">
                            <button
                              type="button"
                              className="tv-bot-mini-btn"
                              onClick={() => handleJumpChart(pos.symbol, STRATEGY_META[pos.strategy]?.timeframe || '4h', positionsTab === 'OPEN' ? pos : null)}
                              title={positionsTab === 'OPEN' ? 'Mở biểu đồ & tự vẽ sẵn đường Giá vào, SL bảo vệ, TP của vị thế này' : 'Mở biểu đồ mã này'}
                            >
                              <ExternalLink size={13} />
                              <span>Xem Chart</span>
                            </button>
                            {positionsTab === 'OPEN' && (
                              <button type="button" className="tv-bot-mini-btn danger" onClick={() => handleClosePosition(pos)}>
                                Đóng lệnh tay
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )
            ) : orders.length === 0 ? (
              <div className="tv-bot-empty">Chưa có lệnh khớp nào trong sổ lệnh.</div>
            ) : filteredOrders.length === 0 ? (
              <div className="tv-bot-empty">
                <p>Không có lệnh {posSideFilter} nào trong sổ lệnh.</p>
                <button
                  type="button"
                  className="tv-bot-mini-btn"
                  onClick={() => setPosSideFilter('ALL')}
                >
                  Xem tất cả ({orders.length})
                </button>
              </div>
            ) : (
              <div className="tv-bot-table-wrap">
                <table className="tv-bot-table">
                  <thead>
                    <tr>
                      <th>Thời gian</th>
                      <th>Tài khoản</th>
                      <th>Mã</th>
                      <th>Hành động</th>
                      <th>Giá khớp</th>
                      <th>Giá trị ($)</th>
                      <th>Phí ($)</th>
                      <th>Lý do</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredOrders.map((o) => (
                      <tr key={o.id}>
                        <td>{fmtTime(o.created_at)}</td>
                        <td>{o.account_name}</td>
                        <td><strong>{o.symbol}</strong></td>
                        <td>
                          <span className={`tv-bot-side-tag ${o.side === 'LONG' ? 'long' : 'short'}`}>
                            {o.action} {o.side}
                          </span>
                        </td>
                        <td>{fmtPrice(o.price)}</td>
                        <td>{fmtUsd(o.notional_usd)}</td>
                        <td>{fmtUsd(o.fee_usd)}</td>
                        <td className="tv-bot-muted">{o.reason || o.mode}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
          )
        })()}

        {/* ================= TAB 4: SIGNALS & INDEPENDENT TELEGRAM ================= */}
        {activeTab === 'signals' && (
          <div className="tv-bot-section">
            {/* Independent Telegram Config Panel */}
            <form onSubmit={handleSaveTelegram} className="tv-bot-panel-card">
              <div className="tv-bot-panel-head">
                <div>
                  <h3>📡 Kênh Thông Báo Telegram Độc Lập 24/7</h3>
                  <p className="tv-bot-muted">
                    Hoạt động hoàn toàn tách biệt: vẫn gửi tín hiệu Long/Short &amp; cảnh báo đăng nhập trái phép ngay cả khi bạn Khóa ví hoặc đặt Alert-Only.
                  </p>
                </div>
                <span className={`tv-bot-pill ${user.telegram?.configured ? 'green' : 'amber'}`}>
                  {user.telegram?.configured ? `Đã gắn (${user.telegram.bot_token_mask})` : 'Chưa cấu hình'}
                </span>
              </div>

              {/* Built-in Step-by-Step Telegram Setup Guide */}
              <div className="tv-bot-guide-box">
                <div className="tv-bot-guide-title">📖 Hướng dẫn lấy Bot Token &amp; Chat ID trong 60 giây:</div>
                <ol className="tv-bot-guide-list">
                  <li>
                    Mở Telegram → nhắn{' '}
                    <a href="https://t.me/BotFather" target="_blank" rel="noreferrer">
                      <strong>@BotFather ↗</strong>
                    </a>{' '}
                    → gõ <code>/newbot</code> → đặt tên bot (VD: <code>LongTradeBot</code>) → copy đoạn{' '}
                    <strong>HTTP API Token</strong> (dạng <code>123456789:AAH...</code>) dán vào ô <strong>Bot Token</strong> bên dưới.
                  </li>
                  <li>
                    <strong>Quan trọng:</strong> Bấm vào link con bot bạn vừa tạo trong tin nhắn của @BotFather và bấm nút{' '}
                    <strong>START</strong> (<code>/start</code>) 1 lần để Telegram mở khóa quyền gửi tin cho bạn.
                  </li>
                  <li>
                    Nhắn{' '}
                    <a href="https://t.me/userinfobot" target="_blank" rel="noreferrer">
                      <strong>@userinfobot ↗</strong>
                    </a>{' '}
                    → copy dãy số ở dòng <code>Id</code> (VD: <code>5812940123</code>) dán vào ô <strong>Chat ID</strong> bên dưới.
                  </li>
                  <li>
                    Bấm <strong>Lưu cấu hình Telegram</strong> → bấm <strong>Gửi tin test ngay</strong> để xác nhận điện thoại nổ tin báo!
                  </li>
                </ol>
              </div>

              <div className="tv-bot-form-grid">
                <label className="tv-bot-field">
                  <span>Telegram Bot Token (từ @BotFather · Write-Only AES-256)</span>
                  <input
                    type="password"
                    placeholder={user.telegram?.configured ? `Đã lưu (${user.telegram.bot_token_mask}) — nhập mới nếu muốn đổi` : '123456789:AAH...'}
                    value={tgForm.bot_token}
                    onChange={(e) => setTgForm((p) => ({ ...p, bot_token: e.target.value }))}
                  />
                </label>

                <label className="tv-bot-field">
                  <span>Telegram Chat ID của bạn (lấy qua @userinfobot)</span>
                  <input
                    type="text"
                    placeholder="VD: 5812940123"
                    value={tgForm.chat_id}
                    onChange={(e) => setTgForm((p) => ({ ...p, chat_id: e.target.value }))}
                  />
                </label>
              </div>

              <div className="tv-bot-checks-row">
                <label>
                  <input
                    type="checkbox"
                    checked={tgForm.notify_security}
                    onChange={(e) => setTgForm((p) => ({ ...p, notify_security: e.target.checked }))}
                  />
                  <span>Cảnh báo Bảo mật (đăng nhập mới / sai mật khẩu / khóa IP / Panic)</span>
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={tgForm.notify_signals}
                    onChange={(e) => setTgForm((p) => ({ ...p, notify_signals: e.target.checked }))}
                  />
                  <span>Tín hiệu Long/Short mới (kể cả ví đang Khóa / Alert-Only)</span>
                </label>
                <label>
                  <input
                    type="checkbox"
                    checked={tgForm.notify_trades}
                    onChange={(e) => setTgForm((p) => ({ ...p, notify_trades: e.target.checked }))}
                  />
                  <span>Thông báo khớp lệnh &amp; chốt lời/cắt lỗ Paper/Testnet</span>
                </label>
              </div>

              {(user.totp_enabled || user.pin_configured) && (
                <div className="tv-bot-form-grid" style={{ marginTop: 10 }}>
                  <label className="tv-bot-field">
                    <span>Mã PIN hoặc 2FA xác nhận thay đổi Telegram (bắt buộc)</span>
                    <input
                      type="password"
                      inputMode="numeric"
                      autoComplete="one-time-code"
                      placeholder="Nhập mã PIN hoặc mã 6 số Google Authenticator"
                      value={tgForm.confirm_code}
                      onChange={(e) => setTgForm((p) => ({ ...p, confirm_code: e.target.value }))}
                      required
                    />
                  </label>
                </div>
              )}

              <div className="tv-bot-acct-actions">
                <button type="submit" className="tv-bot-primary-btn compact" disabled={tgBusy}>
                  <CheckCircle2 size={14} />
                  <span>Lưu cấu hình Telegram</span>
                </button>
                <button type="button" className="tv-bot-ghost-btn" disabled={tgBusy} onClick={handleTestTelegram}>
                  <Send size={14} />
                  <span>Gửi tin test ngay</span>
                </button>
                {user.telegram?.configured && (
                  <>
                    <button
                      type="button"
                      className="tv-bot-ghost-btn"
                      disabled={tgWebhookBusy}
                      onClick={() => handleToggleTelegramWebhook(true)}
                      title="Kích hoạt phản hồi tức thì dưới 1 giây cho lệnh /status, /pos, /pnl, /rebal, /pause, /resume trên bản web HTTPS"
                    >
                      <Zap size={14} />
                      <span>Bật Bot 2 Chiều Tức Thì (Webhook)</span>
                    </button>
                    <button
                      type="button"
                      className="tv-bot-ghost-btn"
                      disabled={tgWebhookBusy}
                      onClick={() => handleToggleTelegramWebhook(false)}
                      title="Chuyển về chế độ polling tự động theo nhịp Cron (không cần HTTPS công khai)"
                    >
                      <span>Tắt Webhook</span>
                    </button>
                  </>
                )}
              </div>

              <div className="tv-bot-guide-box" style={{ marginTop: 12 }}>
                <div className="tv-bot-guide-title">📱 Lệnh điều khiển Bot 2 chiều ngay trên Telegram (chỉ chấp nhận đúng Chat ID của bạn):</div>
                <div className="tv-bot-guide-cmd-list">
                  <code>/status</code> (Số dư LIVE + trạng thái VPS Exness) ·{' '}
                  <code>/pos</code> (Lệnh đang mở + PnL + SL/TP) ·{' '}
                  <code>/pnl</code> (Hiệu suất TWR + Win Rate + PF) ·{' '}
                  <code>/vn</code> (Trợ lý Cổ phiếu VN: T+2.5, BE@+5%, Chandelier 2.0×ATR) ·{' '}
                  <code>/rebal</code> (Tính chuyển tiền cân bằng 3 ví) ·{' '}
                  <code>/pause</code> / <code>/resume</code> (Tạm dừng / Bật lại Auto 24/7)
                </div>
              </div>
            </form>

            {/* Live Signals Feed */}
            <div className="tv-bot-block-head" style={{ marginTop: 18 }}>
              <h3>Luồng Tín Hiệu 2 Chiều Gần Nhất ({signals.length})</h3>
              <button type="button" className="tv-bot-ghost-btn" disabled={isScanning} onClick={() => handleRunScan(null)}>
                <RefreshCw size={14} className={isScanning ? 'tv-spin' : ''} />
                <span>Quét lại ngay</span>
              </button>
            </div>

            {signals.length === 0 ? (
              <div className="tv-bot-empty">
                <Radio size={26} />
                <p>Chưa ghi nhận tín hiệu nào. Bấm "Quét &amp; Khớp ngay" để quét toàn bộ 120 Cổ phiếu Mỹ, Top-50 Crypto &amp; Vàng/Bạc.</p>
              </div>
            ) : (
              <div className="tv-bot-pos-list tv-bot-scroll-panel">
                {signals.map((s) => (
                  <div key={s.id} className="tv-bot-pos-card">
                    <div className="tv-bot-pos-head">
                      <div className="tv-bot-pos-title">
                        <span className={`tv-bot-side-tag ${s.side === 'LONG' ? 'long' : 'short'}`}>
                          {s.side === 'LONG' ? 'LONG ↑' : 'SHORT ↓'}
                        </span>
                        <strong>{s.symbol}</strong>
                        <span className="tv-bot-pill muted">{s.timeframe}{s.htf_timeframe ? ` + ${s.htf_timeframe}` : ''}</span>
                        <span className="tv-bot-muted">{s.account_name}</span>
                      </div>
                      <span className={`tv-bot-pill ${String(s.status || '').startsWith('EXECUTED_') ? 'green' : 'amber'}`}>
                        {s.status}
                      </span>
                    </div>
                    <div className="tv-bot-pos-grid">
                      <div><span>Giá tín hiệu</span><b>{fmtPrice(s.price)}</b></div>
                      <div><span>Close SL</span><b>{fmtPrice(s.stop_loss)}</b></div>
                      <div><span>Hard SL</span><b>{fmtPrice(s.hard_stop)}</b></div>
                      <div><span>TP</span><b>{s.take_profit > 0 ? fmtPrice(s.take_profit) : 'Trail / Tín hiệu'}</b></div>
                    </div>
                    <div className="tv-bot-pos-foot">
                      <span className="tv-bot-muted">
                        {fmtTime(s.created_at)} · {s.score_text} {s.note ? `· ${s.note}` : ''}
                      </span>
                      <button
                        type="button"
                        className="tv-bot-mini-btn"
                        onClick={() => handleJumpChart(s.symbol, s.timeframe || '4h')}
                      >
                        <ExternalLink size={13} />
                        <span>Mở trên Chart</span>
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* ================= TAB VN: V3.6 VN STOCK HOLDING EXIT ASSISTANT ================= */}
        {activeTab === 'vn_holdings' && (() => {
          const vnSum = vnHoldingsData?.summary || {}
          const vni = vnHoldingsData?.vni_regime || {}
          const openList = Array.isArray(vnHoldingsData?.open_holdings) ? vnHoldingsData.open_holdings : []
          const closedList = Array.isArray(vnHoldingsData?.closed_holdings) ? vnHoldingsData.closed_holdings : []
          return (
            <div className="tv-bot-section">
              <div className="tv-bot-block-head" style={{ flexWrap: 'wrap', gap: 10 }}>
                <div>
                  <h3 style={{ margin: 0 }}>🇻🇳 Trợ lý Nắm giữ &amp; Thoát lệnh Cổ phiếu VN</h3>
                  <div className="tv-bot-muted" style={{ fontSize: 12, marginTop: 3 }}>
                    Chuẩn kiểm thử 6Y trên 49 mã VN (PF 3.68 · IS 3.68 / OOS 3.67 · DD -11%): <strong>Khóa T+2.5</strong> ·{' '}
                    <strong>Hòa vốn @+5% (+0.5%)</strong> · <strong>Chandelier Trail 2.0×ATR</strong> (bỏ trần TP +20%) ·{' '}
                    <strong>SL đóng cửa -7%</strong> · tự báo Telegram lúc <strong>14:50 VN</strong> &amp; lệnh <code>/vn</code>!
                  </div>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
                  <span className={`tv-bot-pill ${vni.is_bullish !== false ? 'green' : 'red'}`}>
                    {vni.is_bullish !== false ? '🟢 VNI > MA50' : '🔴 VNI < MA50'}
                    {Number(vni.close || 0) > 0 ? ` · ${Number(vni.close).toFixed(1)} (${Number(vni.diff_pct || 0) >= 0 ? '+' : ''}${Number(vni.diff_pct || 0).toFixed(1)}%)` : ''}
                  </span>
                  <button type="button" className="tv-bot-ghost-btn" disabled={vnLoading} onClick={handleRefreshVnHoldings}>
                    <RefreshCw size={14} className={vnLoading ? 'tv-spin' : ''} />
                    <span>{vnLoading ? 'Đang tính ATR...' : 'Cập nhật giá'}</span>
                  </button>
                  <button type="button" className="tv-bot-ghost-btn" disabled={vnTgBusy} onClick={handleSendVnTelegram}>
                    <Send size={14} />
                    <span>{vnTgBusy ? 'Đang gửi...' : 'Gửi Telegram'}</span>
                  </button>
                  <button type="button" className="tv-bot-primary-btn" style={{ padding: '7px 12px', fontSize: 12 }} onClick={() => setVnFormOpen((v) => !v)}>
                    <Plus size={14} />
                    <span>{vnFormOpen ? 'Đóng khung nhập' : 'Thêm mã đang cầm'}</span>
                  </button>
                </div>
              </div>

              {/* KPI Strip */}
              <div className="tw-grid tw-grid-cols-2 sm:tw-grid-cols-4 tw-gap-2 tw-mb-3">
                <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/70 tw-bg-white/80 dark:tw-bg-slate-900/50 tw-p-3">
                  <div className="tw-text-[11px] tw-text-slate-500">Đang nắm giữ</div>
                  <div className="tw-text-base tw-font-bold tw-tabular-nums">{vnSum.open_count || 0} mã</div>
                  <div className="tw-text-[10px] tw-text-slate-500">Đã chốt: {vnSum.closed_count || 0} mã</div>
                </div>
                <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/70 tw-bg-white/80 dark:tw-bg-slate-900/50 tw-p-3">
                  <div className="tw-text-[11px] tw-text-slate-500">Giá trị danh mục VN</div>
                  <div className="tw-text-base tw-font-bold tw-tabular-nums">{fmtVndShort(vnSum.total_market_vnd || 0).replace(/^\+/, '')}</div>
                  <div className="tw-text-[10px] tw-text-slate-500">Vốn (+0.15% phí): {fmtVndShort(vnSum.total_cost_vnd || 0).replace(/^\+/, '')}</div>
                </div>
                <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/70 tw-bg-white/80 dark:tw-bg-slate-900/50 tw-p-3">
                  <div className="tw-text-[11px] tw-text-slate-500">Lãi/Lỗ ròng (sau 0.40%)</div>
                  <div className={`tw-text-base tw-font-bold tw-tabular-nums ${Number(vnSum.total_net_pnl_vnd || 0) >= 0 ? 'tw-text-emerald-600 dark:tw-text-emerald-400' : 'tw-text-rose-500'}`}>
                    {fmtVndShort(vnSum.total_net_pnl_vnd || 0)} ({Number(vnSum.total_net_pnl_pct || 0) >= 0 ? '+' : ''}{Number(vnSum.total_net_pnl_pct || 0).toFixed(2)}%)
                  </div>
                  <div className="tw-text-[10px] tw-text-slate-500">Đã chốt: {fmtVndShort(vnSum.realized_pnl_vnd || 0)}</div>
                </div>
                <div className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200/80 dark:tw-border-slate-700/70 tw-bg-white/80 dark:tw-bg-slate-900/50 tw-p-3">
                  <div className="tw-text-[11px] tw-text-slate-500">Cảnh báo thoát lệnh</div>
                  <div className={`tw-text-base tw-font-bold tw-tabular-nums ${(vnSum.sell_count || 0) > 0 ? 'tw-text-rose-500' : (vnSum.warn_count || 0) > 0 ? 'tw-text-amber-500' : 'tw-text-emerald-500'}`}>
                    {(vnSum.sell_count || 0) > 0 ? `🚨 ${vnSum.sell_count} mã BÁN` : (vnSum.warn_count || 0) > 0 ? `⚠️ ${vnSum.warn_count} sát chặn` : '✅ An toàn'}
                  </div>
                  <div className="tw-text-[10px] tw-text-slate-500">Quét EOD tự động 14:50 VN</div>
                </div>
              </div>

              {/* Add Holding Form */}
              {vnFormOpen && (
                <form className="tv-bot-panel-card" style={{ marginBottom: 14, padding: 14 }} onSubmit={handleCreateVnHolding}>
                  <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 10 }}>➕ Thêm cổ phiếu VN đang nắm giữ (tự tính T+2.5, BE@+5% &amp; Chandelier 2.0×ATR)</div>
                  <div className="tv-bot-form-grid">
                    <label className="tv-bot-field">
                      <span>Mã CP VN (VD: FPT, HPG, SSI)</span>
                      <input required placeholder="FPT" value={vnForm.symbol} onChange={(e) => setVnForm((p) => ({ ...p, symbol: e.target.value.toUpperCase() }))} />
                    </label>
                    <label className="tv-bot-field">
                      <span>Giá vốn (nghìn đ hoặc VND)</span>
                      <input required type="number" step="0.01" min="0.1" placeholder="VD: 27.5 hoặc 27500" value={vnForm.entry_price} onChange={(e) => setVnForm((p) => ({ ...p, entry_price: e.target.value }))} />
                    </label>
                    <label className="tv-bot-field">
                      <span>Khối lượng (cổ phiếu)</span>
                      <input required type="number" step="100" min="100" placeholder="1000" value={vnForm.qty} onChange={(e) => setVnForm((p) => ({ ...p, qty: e.target.value }))} />
                    </label>
                    <label className="tv-bot-field">
                      <span>Ngày mua (đếm T+2.5 &amp; Đỉnh)</span>
                      <input required type="date" value={vnForm.buy_date} onChange={(e) => setVnForm((p) => ({ ...p, buy_date: e.target.value }))} />
                    </label>
                    <label className="tv-bot-field">
                      <span>SL đóng cửa (%)</span>
                      <input type="number" step="0.5" min="1" max="30" value={vnForm.sl_pct} onChange={(e) => setVnForm((p) => ({ ...p, sl_pct: e.target.value }))} />
                    </label>
                    <label className="tv-bot-field">
                      <span>Khóa Hòa vốn @ lãi (%)</span>
                      <input type="number" step="0.5" min="1" max="30" value={vnForm.be_trigger_pct} onChange={(e) => setVnForm((p) => ({ ...p, be_trigger_pct: e.target.value }))} />
                    </label>
                    <label className="tv-bot-field">
                      <span>Chandelier Trail (×ATR14)</span>
                      <input type="number" step="0.1" min="0.5" max="6" value={vnForm.trail_atr_mult} onChange={(e) => setVnForm((p) => ({ ...p, trail_atr_mult: e.target.value }))} />
                    </label>
                    <label className="tv-bot-field">
                      <span>Ghi chú (tùy chọn)</span>
                      <input placeholder="VD: Bắn tỉa 5CB · VPS" value={vnForm.note} onChange={(e) => setVnForm((p) => ({ ...p, note: e.target.value }))} />
                    </label>
                  </div>
                  <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 10 }}>
                    <button type="button" className="tv-bot-ghost-btn" onClick={() => setVnFormOpen(false)}>Hủy</button>
                    <button type="submit" className="tv-bot-primary-btn" disabled={vnSaving}>
                      {vnSaving ? 'Đang lưu & tính ATR...' : 'Lưu & Bắt đầu giám sát'}
                    </button>
                  </div>
                </form>
              )}

              {/* Open Holdings List */}
              {openList.length === 0 ? (
                <div className="tv-bot-empty">
                  <ShieldCheck size={28} />
                  <p>Chưa có cổ phiếu VN nào đang theo dõi. Bấm <strong>"Thêm mã đang cầm"</strong> để Trợ lý tự tính mốc cắt lỗ -7%, tự nâng Hòa vốn @+5%, và tự kéo đường Chandelier 2.0×ATR báo qua Telegram mỗi 14:50 VN!</p>
                </div>
              ) : (
                <div className="tv-bot-pos-list">
                  {openList.map((h) => {
                    const pillCls =
                      h.severity === 'danger' ? 'red' : h.severity === 'warn' ? 'amber' : h.severity === 'success' ? 'green' : 'blue'
                    return (
                      <div key={h.id} className="tv-bot-pos-card" style={h.severity === 'danger' ? { borderColor: 'rgba(244,63,94,0.65)' } : undefined}>
                        <div className="tv-bot-pos-head">
                          <div className="tv-bot-pos-title">
                            <span className="tv-bot-side-tag long">VN · LONG</span>
                            <strong style={{ fontSize: 15 }}>{h.symbol}</strong>
                            <span className={`tv-bot-pill ${pillCls}`}>{h.signal_label}</span>
                            <span className="tv-bot-pill muted">{h.t25_label}</span>
                            {h.data_ok === false && (
                              <span className="tv-bot-pill amber">⚠️ Không lấy được giá live</span>
                            )}
                          </div>
                          <div className={`tv-bot-pos-pnl ${Number(h.net_pnl_vnd) >= 0 ? 'pos' : 'neg'}`}>
                            {fmtVndShort(h.net_pnl_vnd)} ({Number(h.net_pnl_pct) >= 0 ? '+' : ''}{Number(h.net_pnl_pct).toFixed(2)}%)
                          </div>
                        </div>

                        <div className="tv-bot-pos-grid">
                          <div><span>Giá vốn · KL</span><b>{Number(h.entry_price).toFixed(2)} · {Number(h.qty).toLocaleString('vi-VN')} cp</b></div>
                          <div><span>Giá hiện tại ({h.last_bar_date})</span><b>{Number(h.current_price).toFixed(2)} ({Number(h.gross_pnl_pct) >= 0 ? '+' : ''}{Number(h.gross_pnl_pct).toFixed(2)}%)</b></div>
                          <div><span>Đỉnh từ {h.buy_date}</span><b>{Number(h.peak_price).toFixed(2)} · ATR14: {Number(h.atr14).toFixed(2)}</b></div>
                          <div>
                            <span>Chặn hiệu lực ({h.stop_source_label})</span>
                            <b style={{ color: h.severity === 'danger' ? '#f43f5e' : h.be_locked ? '#10b981' : '#f59e0b' }}>
                              {Number(h.effective_stop).toFixed(2)} (cách {Number(h.dist_to_stop_pct) >= 0 ? '+' : ''}{Number(h.dist_to_stop_pct).toFixed(1)}%)
                            </b>
                          </div>
                          <div>
                            <span>Thang 3 mốc bảo vệ</span>
                            <b>SL {Number(h.hard_close_sl).toFixed(2)} · {h.be_locked ? `🔒BE ${Number(h.be_sl_price).toFixed(2)}` : `Mở BE @${Number(h.be_trigger_price).toFixed(2)}`} · Chand {Number(h.chandelier_sl).toFixed(2)}</b>
                          </div>
                          <div><span>Giá trị ròng</span><b>{fmtVndShort(h.market_vnd).replace(/^\+/, '')}</b></div>
                        </div>

                        <div className="tv-bot-pos-foot" style={{ flexWrap: 'wrap', gap: 8 }}>
                          <span className="tv-bot-muted" style={{ fontSize: 12 }}>
                            👉 <strong>{h.signal_action}</strong>{h.note ? ` · ${h.note}` : ''}
                          </span>
                          <div className="tv-bot-acct-actions">
                            <button
                              type="button"
                              className="tv-bot-mini-btn"
                              onClick={() => handleJumpVnChart(h)}
                              title="Mở biểu đồ & vẽ sẵn đường Giá vốn, Chặn hiệu lực (Chandelier/BE/SL) và Đỉnh"
                            >
                              <ExternalLink size={13} />
                              <span>Xem Chart (SL/Trail)</span>
                            </button>
                            <button
                              type="button"
                              className="tv-bot-mini-btn"
                              onClick={() => {
                                setVnClosingItem(h)
                                setVnClosePrice(String(h.current_price || h.entry_price))
                                setVnCloseReason(h.stop_source_label || 'Chốt tay')
                              }}
                            >
                              <CheckCircle2 size={13} />
                              <span>Chốt bán</span>
                            </button>
                            <button
                              type="button"
                              className="tv-bot-mini-btn danger"
                              onClick={() => handleDeleteVnHolding(h)}
                              title="Xóa khỏi danh sách theo dõi"
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>
                        </div>
                      </div>
                    )
                  })}
                </div>
              )}

              {/* Closed VN History */}
              {closedList.length > 0 && (
                <div style={{ marginTop: 16 }}>
                  <button
                    type="button"
                    className="tv-bot-ghost-btn"
                    onClick={() => setVnShowHistory((v) => !v)}
                    style={{ marginBottom: 8 }}
                  >
                    <span>{vnShowHistory ? 'Ẩn' : 'Xem'} lịch sử đã chốt ({closedList.length} mã · Lãi ròng {fmtVndShort(vnSum.realized_pnl_vnd || 0)})</span>
                  </button>
                  {vnShowHistory && (
                    <div className="tv-bot-pos-list">
                      {closedList.map((c) => (
                        <div key={c.id} className="tv-bot-pos-card" style={{ opacity: 0.88 }}>
                          <div className="tv-bot-pos-head">
                            <div className="tv-bot-pos-title">
                              <strong>{c.symbol}</strong>
                              <span className="tv-bot-pill muted">{c.buy_date} → {c.exit_date}</span>
                              <span className="tv-bot-muted">{c.exit_reason}</span>
                            </div>
                            <div className={`tv-bot-pos-pnl ${Number(c.net_pnl_vnd) >= 0 ? 'pos' : 'neg'}`}>
                              {fmtVndShort(c.net_pnl_vnd)} ({Number(c.net_pnl_pct) >= 0 ? '+' : ''}{Number(c.net_pnl_pct).toFixed(2)}%)
                            </div>
                          </div>
                          <div className="tv-bot-pos-foot">
                            <span className="tv-bot-muted">
                              Mua {Number(c.entry_price).toFixed(2)} · Bán {Number(c.exit_price).toFixed(2)} · Đỉnh {Number(c.peak_price).toFixed(2)} · KL {Number(c.qty).toLocaleString('vi-VN')} cp
                            </span>
                            <button type="button" className="tv-bot-mini-btn danger" onClick={() => handleDeleteVnHolding(c)}>
                              <Trash2 size={12} />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Close VN Holding Modal */}
              {vnClosingItem && (
                <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => setVnClosingItem(null))}>
                  <form className="tv-bot-modal" style={{ maxWidth: 420 }} onSubmit={handleCloseVnHolding} onClick={(e) => e.stopPropagation()}>
                    <div className="tv-bot-modal-head">
                      <h3>✅ Chốt sổ vị thế VN · {vnClosingItem.symbol}</h3>
                      <button type="button" onClick={() => setVnClosingItem(null)}><X size={16} /></button>
                    </div>
                    <div className="tv-bot-form-grid">
                      <label className="tv-bot-field full">
                        <span>Giá bán thực tế (nghìn đ hoặc VND)</span>
                        <input required type="number" step="0.01" min="0.1" value={vnClosePrice} onChange={(e) => setVnClosePrice(e.target.value)} />
                      </label>
                      <label className="tv-bot-field full">
                        <span>Lý do chốt</span>
                        <input value={vnCloseReason} onChange={(e) => setVnCloseReason(e.target.value)} placeholder="VD: Chandelier 2.0×ATR / Hòa vốn BE / Chốt chủ động" />
                      </label>
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 12 }}>
                      <button type="button" className="tv-bot-ghost-btn" onClick={() => setVnClosingItem(null)}>Hủy</button>
                      <button type="submit" className="tv-bot-primary-btn" disabled={vnSaving}>
                        {vnSaving ? 'Đang lưu...' : 'Xác nhận chốt sổ'}
                      </button>
                    </div>
                  </form>
                </div>
              )}
            </div>
          )
        })()}

        {/* ================= TAB 5: ZERO-TRUST SECURITY & AUDIT ================= */}
        {activeTab === 'security' && (
          <div className="tv-bot-section">
            <div className="tv-bot-sec-grid">
              {/* 2FA Google Authenticator */}
              <div className="tv-bot-panel-card">
                <div className="tv-bot-panel-head">
                  <h3>🔐 Xác thực 2 lớp (2FA Google Authenticator)</h3>
                  <span className={`tv-bot-pill ${user.totp_enabled ? 'green' : 'amber'}`}>
                    {user.totp_enabled ? 'Đã kích hoạt ✓' : 'Chưa bật'}
                  </span>
                </div>
                <p className="tv-bot-muted">
                  Chống 100% kẻ gian đăng nhập dù lộ mật khẩu. Mã QR được tạo <strong>100% offline ngay trên trình duyệt</strong>, tuyệt đối không gửi khóa ra bên ngoài.
                </p>

                {!user.totp_enabled && (
                  <div className="tv-bot-guide-box">
                    <div className="tv-bot-guide-title">📖 3 bước bật 2FA trong 30 giây:</div>
                    <ol className="tv-bot-guide-list">
                      <li>Tải app <strong>Google Authenticator</strong> (App Store / CH Play) hoặc <strong>Authy</strong> trên điện thoại.</li>
                      <li>Bấm nút <strong>Hiện mã QR &amp; Thiết lập 2FA</strong> bên dưới → mở app bấm dấu <strong>+</strong> → chọn <strong>Quét mã QR</strong>.</li>
                      <li>Nhập <strong>6 chữ số</strong> đang hiện trên điện thoại vào ô xác nhận rồi bấm <strong>Xác nhận &amp; Bật 2FA</strong>.</li>
                    </ol>
                  </div>
                )}

                {user.totp_enabled && (
                  <div className="tv-bot-info-banner" style={{ marginTop: 4 }}>
                    <CheckCircle2 size={16} color="#10b981" style={{ flexShrink: 0 }} />
                    <span>
                      <strong>2FA đang hoạt động!</strong> Mọi lần đăng nhập mới, gắn API Key hoặc bấm Panic Close đều được bảo vệ bằng mã 6 số Google Authenticator.
                    </span>
                  </div>
                )}

                {!user.totp_enabled && !totpSetup && (
                  <button type="button" className="tv-bot-primary-btn compact" onClick={handleStartTotpSetup}>
                    <ShieldCheck size={15} />
                    <span>Hiện mã QR &amp; Thiết lập 2FA ngay</span>
                  </button>
                )}

                {totpSetup && !user.totp_enabled && (
                  <form onSubmit={handleEnableTotp} className="tv-bot-totp-box">
                    <div className="tv-bot-totp-qr-wrap">
                      {totpQrUrl && (
                        <div className="tv-bot-qr-frame">
                          <img src={totpQrUrl} alt="Mã QR 2FA Google Authenticator" width={168} height={168} />
                          <span>Quét bằng Google Authenticator</span>
                        </div>
                      )}
                      <div className="tv-bot-totp-secret-row" style={{ flex: 1, minWidth: 200 }}>
                        <span>Hoặc nhập thủ công khóa bí mật này vào app:</span>
                        <div className="tv-bot-copy-code">
                          <code>{totpSetup.secret}</code>
                          <button
                            type="button"
                            title="Copy khóa bí mật"
                            onClick={() => {
                              navigator.clipboard?.writeText(totpSetup.secret)
                              notifyToast('info', 'Đã copy khóa bí mật 2FA!')
                            }}
                          >
                            <Copy size={13} />
                          </button>
                        </div>
                        <span className="tv-bot-muted" style={{ fontSize: 11.5, display: 'block', marginTop: 6 }}>
                          Loại khóa: <strong>Theo thời gian (TOTP · 30 giây · 6 số)</strong> · Tài khoản: <code>{user.email}</code>
                        </span>
                      </div>
                    </div>
                    <label className="tv-bot-field">
                      <span>Bước cuối: Nhập mã 6 số hiển thị trên Google Authenticator</span>
                      <input
                        type="text"
                        inputMode="numeric"
                        maxLength={6}
                        required
                        placeholder="VD: 482910"
                        value={totpVerifyCode}
                        onChange={(e) => setTotpVerifyCode(e.target.value.replace(/\D/g, ''))}
                      />
                    </label>
                    <button type="submit" className="tv-bot-primary-btn compact">
                      <CheckCircle2 size={14} />
                      <span>Xác nhận &amp; Bật 2FA</span>
                    </button>
                  </form>
                )}
              </div>

              {/* Action PIN */}
              <form onSubmit={handleSavePin} className="tv-bot-panel-card">
                <div className="tv-bot-panel-head">
                  <h3>🔑 Mã PIN xác nhận (Panic Close &amp; Live Mode)</h3>
                  <span className={`tv-bot-pill ${user.pin_configured ? 'green' : 'amber'}`}>
                    {user.pin_configured ? 'Đã đặt PIN ✓' : 'Chưa đặt'}
                  </span>
                </div>
                <label className="tv-bot-field">
                  <span>Mật khẩu đăng nhập hiện tại</span>
                  <input
                    type="password"
                    required
                    value={pinForm.current_password}
                    onChange={(e) => setPinForm((p) => ({ ...p, current_password: e.target.value }))}
                  />
                </label>
                <label className="tv-bot-field">
                  <span>Mã PIN mới (4 – 8 chữ số)</span>
                  <input
                    type="password"
                    inputMode="numeric"
                    minLength={4}
                    maxLength={8}
                    required
                    placeholder="VD: 246810"
                    value={pinForm.new_pin}
                    onChange={(e) => setPinForm((p) => ({ ...p, new_pin: e.target.value.replace(/\D/g, '') }))}
                  />
                </label>
                <button type="submit" className="tv-bot-primary-btn compact">
                  Lưu mã PIN bảo vệ
                </button>
              </form>
            </div>

            {/* Change Password + Gmail Recovery Status */}
            <form onSubmit={handleChangePassword} className="tv-bot-panel-card" style={{ marginTop: 14 }}>
              <div className="tv-bot-panel-head">
                <h3>🔒 Đổi mật khẩu &amp; Kênh khôi phục Gmail (Google)</h3>
                <span className={`tv-bot-pill ${gmailRecoveryReady ? 'green' : 'amber'}`}>
                  {gmailRecoveryReady ? 'Gmail OTP: Đã kết nối ✓' : 'Gmail OTP: Chưa cài App Password'}
                </span>
              </div>
              <div className="tv-bot-form-grid">
                <label className="tv-bot-field">
                  <span>Mật khẩu hiện tại</span>
                  <input
                    type="password"
                    required
                    value={pwdForm.current_password}
                    onChange={(e) => setPwdForm((p) => ({ ...p, current_password: e.target.value }))}
                  />
                </label>
                <label className="tv-bot-field">
                  <span>Mật khẩu mới (tối thiểu 8 ký tự, chữ + số)</span>
                  <input
                    type="password"
                    required
                    minLength={8}
                    value={pwdForm.new_password}
                    onChange={(e) => setPwdForm((p) => ({ ...p, new_password: e.target.value }))}
                  />
                </label>
                <label className="tv-bot-field">
                  <span>Nhập lại mật khẩu mới</span>
                  <input
                    type="password"
                    required
                    minLength={8}
                    value={pwdForm.confirm_password}
                    onChange={(e) => setPwdForm((p) => ({ ...p, confirm_password: e.target.value }))}
                  />
                </label>
                <div style={{ display: 'flex', alignItems: 'flex-end' }}>
                  <button type="submit" className="tv-bot-primary-btn compact">
                    Cập nhật mật khẩu mới
                  </button>
                </div>
              </div>
            </form>

            {/* Active Sessions */}
            <div className="tv-bot-panel-card" style={{ marginTop: 14 }}>
              <div className="tv-bot-panel-head">
                <h3>🖥 Phiên đăng nhập đang hoạt động ({sessions.length})</h3>
                <button type="button" className="tv-bot-mini-btn danger" onClick={handleLogoutAll}>
                  <LogOut size={13} />
                  <span>Đăng xuất mọi thiết bị</span>
                </button>
              </div>
              <div className="tv-bot-sessions-list">
                {sessions.map((s) => (
                  <div key={s.id} className="tv-bot-session-row">
                    <div>
                      <strong>IP: {s.ip_address || 'local'}</strong>
                      {s.id === currentSessionId && <span className="tv-bot-pill green" style={{ marginLeft: 8 }}>Phiên hiện tại</span>}
                      <div className="tv-bot-muted">{s.user_agent || 'Trình duyệt'}</div>
                    </div>
                    <span className="tv-bot-muted">Hoạt động: {fmtTime(s.last_seen_at)}</span>
                  </div>
                ))}
              </div>
            </div>

            {/* Audit Log with Package A Filter Chips & Cron Toggle */}
            {(() => {
              const cronCount = auditLogs.filter((l) => String(l.event_type || '').includes('CRON')).length
              const q = auditSearch.trim().toLowerCase()
              const filteredLogs = auditLogs.filter((log) => {
                const ev = String(log.event_type || '').toUpperCase()
                const sev = String(log.severity || 'INFO').toUpperCase()
                if (hideCronLogs && ev.includes('CRON_TICK')) return false
                if (auditFilter === 'SECURITY' && !/(AUTH|PIN|TOTP|2FA|LOGIN|LOGOUT|PASSWORD|KEY|CRED|VAULT|LOCK|TOKEN)/.test(ev)) return false
                if (auditFilter === 'TRADE' && !/(OPEN|CLOSE|TRADE|ORDER|POSITION|DEPOSIT|WITHDRAW|EXCHANGE|SYNC|PANIC|SL|TP|BALANCE|ALLOC|MT5)/.test(ev)) return false
                if (auditFilter === 'ERROR' && !/(WARN|ERROR|CRIT|FAIL)/.test(sev) && !/(ERROR|FAIL|ALERT|GAP|BREAKER|DENIED|LOCKED)/.test(ev)) return false
                if (q) {
                  const hay = `${log.event_type || ''} ${log.summary || ''} ${log.ip_address || ''}`.toLowerCase()
                  if (!hay.includes(q)) return false
                }
                return true
              })

              return (
                <div className="tv-bot-panel-card" style={{ marginTop: 14 }}>
                  <div className="tv-bot-panel-head">
                    <div>
                      <h3>📜 Nhật ký Kiểm toán Bảo mật ({filteredLogs.length}/{auditLogs.length})</h3>
                      <p className="tv-bot-muted" style={{ marginTop: 2, fontSize: 11.5 }}>
                        Tự động giữ tối đa 300 dòng mới nhất (log Cron tối đa 60 dòng) · tự dọn bản cũ để tiết kiệm dung lượng Free Tier.
                      </p>
                    </div>
                  </div>
                  <div className="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2 tw-mb-2.5">
                    <div className="tw-flex tw-flex-wrap tw-items-center tw-gap-1.5">
                      {[
                        { id: 'ALL', label: 'Tất cả' },
                        { id: 'SECURITY', label: 'Bảo mật' },
                        { id: 'TRADE', label: 'Giao dịch & Ví' },
                        { id: 'ERROR', label: 'Cảnh báo / Lỗi' },
                      ].map((chip) => (
                        <button
                          key={chip.id}
                          type="button"
                          onClick={() => setAuditFilter(chip.id)}
                          className={`tw-px-2.5 tw-py-1 tw-rounded-full tw-text-[11.5px] tw-font-semibold tw-border tw-border-solid tw-cursor-pointer tw-transition-colors ${
                            auditFilter === chip.id
                              ? 'tw-bg-sky-500/20 tw-text-sky-700 dark:tw-text-sky-300 tw-border-sky-500/50'
                              : 'tw-bg-slate-100/80 dark:tw-bg-slate-800/60 tw-text-slate-600 dark:tw-text-slate-400 tw-border-slate-300/70 dark:tw-border-slate-700/70 hover:tw-text-slate-900 dark:hover:tw-text-slate-200'
                          }`}
                        >
                          {chip.label}
                        </button>
                      ))}
                      <button
                        type="button"
                        onClick={() => setHideCronLogs((v) => !v)}
                        className={`tw-px-2.5 tw-py-1 tw-rounded-full tw-text-[11.5px] tw-font-semibold tw-border tw-border-solid tw-cursor-pointer tw-transition-colors tw-tabular-nums ${
                          hideCronLogs
                            ? 'tw-bg-amber-500/15 tw-text-amber-700 dark:tw-text-amber-300 tw-border-amber-500/40'
                            : 'tw-bg-slate-100/80 dark:tw-bg-slate-800/60 tw-text-slate-600 dark:tw-text-slate-400 tw-border-slate-300/70 dark:tw-border-slate-700/70'
                        }`}
                      >
                        {hideCronLogs ? `Đã ẩn CRON (${cronCount})` : `Hiện CRON (${cronCount})`}
                      </button>
                    </div>
                    <input
                      type="text"
                      value={auditSearch}
                      onChange={(e) => setAuditSearch(e.target.value)}
                      placeholder="Tìm sự kiện, IP, số tiền..."
                      className="tw-min-w-[190px] tw-flex-1 sm:tw-flex-none tw-rounded-lg tw-border tw-border-solid tw-border-slate-300/80 dark:tw-border-slate-700 tw-bg-white dark:tw-bg-slate-900/70 tw-px-2.5 tw-py-1 tw-text-xs tw-text-slate-900 dark:tw-text-slate-100"
                    />
                  </div>
                  <div className="tv-bot-audit-list">
                    {filteredLogs.length === 0 ? (
                      <div className="tw-py-6 tw-text-center tw-text-xs tw-text-slate-500 dark:tw-text-slate-400">
                        Không có dòng log nào khớp bộ lọc hiện tại.
                      </div>
                    ) : (
                      filteredLogs.map((log) => (
                        <div key={log.id} className={`tv-bot-audit-row sev-${String(log.severity || 'INFO').toLowerCase()}`}>
                          <span className="tv-bot-audit-time">{fmtTime(log.created_at)}</span>
                          <span className="tv-bot-audit-type">{log.event_type}</span>
                          <span className="tv-bot-audit-msg">{log.summary}</span>
                          {log.ip_address && <span className="tv-bot-audit-ip">IP: {log.ip_address}</span>}
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )
            })()}
          </div>
        )}

        {/* ================= TAB 6: COMPLETE LIVE & DEMO USER GUIDE ================= */}
        {activeTab === 'guide' && (
          <div className="tv-bot-section">
            <div className="tv-bot-block-head">
              <div>
                <h3>📖 Cẩm nang vận hành Bot Trade 2 Chiều (Demo → Tiền Thật)</h3>
                <p className="tv-bot-muted">
                  Hướng dẫn đầy đủ từng bước kết nối Binance Demo, Binance LIVE (tiền thật), Exness LIVE (Vàng/Bạc), Telegram &amp; 2FA ngay trên giao diện.
                </p>
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                <button
                  type="button"
                  className="tv-bot-mini-btn primary"
                  onClick={() => {
                    setAccountsZone('TEST')
                    setActiveTab('accounts')
                  }}
                >
                  <span>🧪 Mở khu vực TEST</span>
                </button>
                <button
                  type="button"
                  className="tv-bot-live-add-btn"
                  onClick={() => {
                    setAccountsZone('LIVE')
                    setActiveTab('accounts')
                  }}
                >
                  <span>💰 Mở khu vực LIVE</span>
                </button>
              </div>
            </div>

            {/* 1. 3-Week Safe Ramp-Up Roadmap */}
            <div className="tv-bot-panel-card">
              <div className="tv-bot-panel-head">
                <h3>🗓️ 1. Lộ trình 3 tuần đưa tiền thật vào an toàn (Khuyên tuân thủ)</h3>
                <span className="tv-bot-pill green">Tỷ lệ tối ưu cố định: 30/40/30 (+92.5%/năm · DD -14.6% · PF 4.29)</span>
              </div>
              <div className="tv-bot-setup-steps">
                <div className="tv-bot-setup-step">
                  <div className="tv-bot-setup-step-top">
                    <span className="tv-bot-step-num">T1</span>
                    <strong>Tuần 1 · Chạy Demo ($0)</strong>
                  </div>
                  <p className="tv-bot-muted">
                    Bật <strong>Binance Demo (TESTNET)</strong> cho TOP 2 Crypto + <strong>Paper Telegram</strong> (hoặc Exness Demo MT5 EA) cho Vàng/Bạc &amp; Cổ phiếu Mỹ. Kiểm tra Bot quét <strong>5 phút/lần</strong>, gắn SL, khóa lãi BE-Lock và đối soát sàn chuẩn 100%.
                  </p>
                </div>
                <div className="tv-bot-setup-step">
                  <div className="tv-bot-setup-step-top">
                    <span className="tv-bot-step-num">T2</span>
                    <strong>Tuần 2 · Vốn nhỏ ($200–$500/sàn)</strong>
                  </div>
                  <p className="tv-bot-muted">
                    Nạp vốn nhỏ trải nghiệm spread, trượt giá &amp; tâm lý tiền thật trong 1–2 lệnh đầu tiên trên Binance LIVE &amp; Exness LIVE.
                  </p>
                </div>
                <div className="tv-bot-setup-step">
                  <div className="tv-bot-setup-step-top">
                    <span className="tv-bot-step-num">T3</span>
                    <strong>Từ Tuần 3 · Phân bổ tối ưu 30/40/30</strong>
                  </div>
                  <p className="tv-bot-muted">
                    <strong>30% Vàng/Bạc Exness</strong> (TOP 1 <code>x8 · R3.0% · Khiên DXY/TNX 0.40× · Carver VolFloor</code>) + <strong>40% Crypto Top-50 Binance</strong> (TOP 2 <code>x2/x1.5 · L/S 3% · Beta60 + Yang-Zhang + HouseMoney · StepSL · TP4R</code>) + <strong>30% Cổ phiếu Mỹ Top-120 Exness</strong> (TOP 3 <code>x2 · R3% · Slot2× + Prado Meta ±30% + Breadth + YZ Blend · Thoát &gt;High[-1]</code>) — tái cân bằng định kỳ hàng tháng khi lệch ≥4%.
                  </p>
                </div>
              </div>
            </div>

            {/* 2. Binance Demo & Binance LIVE side-by-side */}
            <div className="tv-bot-sec-grid">
              {/* Binance DEMO */}
              <div className="tv-bot-panel-card">
                <div className="tv-bot-panel-head">
                  <h3>🧪 2. Kết nối Binance DEMO / Testnet (Crypto Top-50)</h3>
                  <span className="tv-bot-pill blue">Miễn phí · Không cần IP tĩnh</span>
                </div>
                <ol className="tv-bot-guide-list" style={{ marginTop: 6 }}>
                  <li>
                    Truy cập{' '}
                    <a href="https://demo.binance.com" target="_blank" rel="noreferrer">
                      <strong>demo.binance.com ↗</strong>
                    </a>{' '}
                    (tặng sẵn $5,000–$15,000 USDT tiền ảo, không cần KYC).
                  </li>
                  <li>
                    Vào <strong>API Management → Create API → Chọn <code>System generated</code> (HMAC)</strong> → tích{' '}
                    <code>✅ Enable Futures</code> → copy ngay <strong>API Key</strong> và <strong>Secret Key</strong>.
                  </li>
                  <li>
                    Vào tab <strong>Tài khoản → 🧪 Khu vực TEST / DEMO</strong> → ở ví <strong>🥈 TOP 2 Crypto</strong> bấm{' '}
                    <strong>Gắn API Key Testnet</strong> → lưu lại.
                  </li>
                  <li>
                    Bấm <strong>Test Binance</strong> thấy popup xanh hiện số dư USDT → bấm nút xanh{' '}
                    <strong>🚀 Bật chạy TESTNET (DEMO) ngay</strong> là xong!
                  </li>
                </ol>
                <div style={{ marginTop: 10 }}>
                  <button
                    type="button"
                    className="tv-bot-mini-btn primary"
                    onClick={() => {
                      setAccountsZone('TEST')
                      setActiveTab('accounts')
                    }}
                  >
                    <span>Đi tới ví Binance Demo →</span>
                  </button>
                </div>
              </div>

              {/* Binance LIVE */}
              <div className="tv-bot-panel-card" style={{ borderColor: 'rgba(245, 158, 11, 0.45)' }}>
                <div className="tv-bot-panel-head">
                  <h3>💰 3. Kết nối Binance THẬT (LIVE · Tiền thật)</h3>
                  <span className="tv-bot-pill red">Bảo vệ 2FA/PIN + Khóa Rút tiền</span>
                </div>
                <ol className="tv-bot-guide-list" style={{ marginTop: 6 }}>
                  <li>
                    Hoàn tất <strong>KYC (CCCD)</strong> trên{' '}
                    <a href="https://www.binance.com" target="_blank" rel="noreferrer">
                      <strong>binance.com ↗</strong>
                    </a>{' '}
                    → nạp USDT và <strong>chuyển riêng khoản muốn chạy Bot sang ví <code>USDⓈ-M Futures</code></strong> (Bot không đụng được ví Spot).
                  </li>
                  <li>
                    <strong>⚠️ BẮT BUỘC:</strong> Vào Binance Futures → Cài đặt (Preferences) → Position Mode → chọn{' '}
                    <strong><code>One-Way Mode</code> (Chế độ Một chiều)</strong>.
                  </li>
                  <li>
                    <strong>⚠️ Lưu ý IP tĩnh cho LIVE:</strong> Binance thật bắt điền <strong>IP tĩnh</strong> mới cho tích{' '}
                    <code>Enable Futures</code>. Khi lên tiền thật tự động 24/7, nên thuê 1 <strong>VPS Singapore IP tĩnh (~$4–$6/tháng)</strong> rồi điền đúng IP đó vào{' '}
                    <code>Restrict access to trusted IPs only</code> (vừa né chặn vùng 451, vừa khóa chống trộm Key 100%).
                  </li>
                  <li>
                    Tạo API Key <code>Self-generated (Ed25519)</code> <em>(khuyên dùng — bấm nút tạo cặp khóa sẵn trong form gắn Key để không bị khóa IP tĩnh)</em> hoặc <code>HMAC</code> → chỉ tích <code>✅ Enable Reading</code> +{' '}
                    <code>✅ Enable Futures</code> → <strong>TUYỆT ĐỐI TẮT <code>Enable Withdrawals</code></strong>.
                  </li>
                  <li>
                    Vào <strong>Tài khoản → 💰 Khu vực TRADE THẬT (LIVE)</strong> → bấm{' '}
                    <strong>+ Kết nối Ví Trade Thật (LIVE)</strong> → gắn Key → bấm <strong>Test Binance</strong> xanh → bấm{' '}
                    <strong>🚀 Kích hoạt LIVE</strong> và nhập mã <strong>2FA / PIN</strong>.
                  </li>
                </ol>
                <div style={{ marginTop: 10 }}>
                  <button
                    type="button"
                    className="tv-bot-live-add-btn"
                    onClick={() => {
                      setAccountsZone('LIVE')
                      setActiveTab('accounts')
                    }}
                  >
                    <span>Đi tới Khu vực TRADE THẬT (LIVE) →</span>
                  </button>
                </div>
              </div>
            </div>

            {/* 4. Exness LIVE (Gold & Silver) */}
            <div className="tv-bot-panel-card">
              <div className="tv-bot-panel-head">
                <h3>🏆 4. Hướng dẫn mở ví &amp; chạy Exness THẬT (Vàng/Bạc DUAL88+PYR1.0 &amp; Cổ phiếu Mỹ Top-120)</h3>
                <span className="tv-bot-pill green">Raw Spread + Swap-Free Việt Nam</span>
              </div>
              <ol className="tv-bot-guide-list" style={{ marginTop: 6 }}>
                <li>
                  Đăng nhập{' '}
                  <a href="https://www.exness.com" target="_blank" rel="noreferrer">
                    <strong>exness.com ↗</strong>
                  </a>{' '}
                  (hoàn tất KYC) → mở 2 tài khoản <strong>MT5 loại <code>Raw Spread</code> (hoặc <code>Zero</code>)</strong> tách riêng cho Vàng/Bạc và Cổ phiếu Mỹ để spread thấp nhất &amp; dễ kiểm soát vốn từng ví.
                </li>
                <li>
                  <strong>Lợi thế cực lớn ở VN:</strong> Exness mặc định bật <strong><code>Extended Swap-Free</code> (Miễn phí qua đêm Vàng &amp; Cổ phiếu Mỹ)</strong> — giúp lãi thực tế sát và thậm chí cao hơn Backtest!
                </li>
                <li>
                  <strong>Nạp tiền &amp; thông số tối ưu:</strong> Dùng <strong>VietQR / Chuyển khoản ngân hàng VN</strong> (miễn phí). Đòn bẩy tài khoản MT5 để <code>1:100</code>–<code>1:200</code> cho thoải mái ký quỹ, còn Bot sẽ tự tính Lot chuẩn theo <strong>Risk 3.0% · trần x8</strong> (Vàng/Bạc) và <strong>Risk 3.0% · trần x2 · Slot2× + Prado Meta + YZ Blend</strong> (Cổ phiếu Mỹ).
                </li>
                <li>
                  <strong>Chạy tự động 100% qua Exness MT5 EA (v2.11):</strong> Gắn file <code>VNStockPro_Exness_Bridge.mq5</code> trên MT5 (PC hoặc VPS miễn phí của Exness) → Bot tự đồng bộ số dư thích ứng (120s / 30s lúc đóng nến 4h &amp; mở phiên Mỹ / 300s cuối tuần / 5s khi có lệnh), tự đặt SL cứng trên sàn, tự khóa lãi <code>BE+0.15R @ +1.5R</code>, tự nhồi miễn phí <code>PYR +1.0× @ +2.0R</code> (Vàng) và tự khớp đúng khung giờ phiên Mỹ theo DST. *(Hoặc để chế độ <code>PAPER</code> + Telegram nếu muốn bấm tay theo Lot Bot tính sẵn).*
                </li>
              </ol>
            </div>

            {/* 5. 6 Real-Money Safety Guards & Quick Links */}
            <div className="tv-bot-panel-card">
              <div className="tv-bot-panel-head">
                <h3>🛡️ 5. 6 Lớp Bảo Vệ Tiền Thật đang hoạt động tự động</h3>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  <button type="button" className="tv-bot-mini-btn" onClick={handleOpenTelegramGuide}>
                    <Send size={13} />
                    <span>Cài Telegram 24/7</span>
                  </button>
                  <button type="button" className="tv-bot-mini-btn" onClick={handleOpen2faGuide}>
                    <ShieldCheck size={13} />
                    <span>Cài 2FA &amp; PIN</span>
                  </button>
                </div>
              </div>
              <div className="tv-bot-guide-box" style={{ marginTop: 4 }}>
                <ul className="tv-bot-guide-list">
                  <li><strong>Chống mở trùng lệnh trên sàn:</strong> Hỏi trực tiếp Binance trước mỗi lần mở lệnh — không bao giờ vào đúp 2 lệnh.</li>
                  <li><strong>Khóa cứng ISOLATED + Trần đòn bẩy:</strong> Hủy lệnh ngay nếu không khóa được Isolated (0% rủi ro Cross Margin) &amp; khóa cứng trần x8 Vàng / x2 Crypto (Altcoin x1.5) / x2 Cổ phiếu Mỹ.</li>
                  <li><strong>Tự đóng khẩn cấp nếu lỗi SL:</strong> Luôn gắn <code>STOP_MARKET</code> trên server Binance ngay khi khớp; nếu lỗi SL sẽ tự đóng lệnh ngay để không bao giờ chạy trần.</li>
                  <li><strong>Dời SL không hở 1 mili-giây (Place-Before-Cancel):</strong> Đặt SL mới thành công xong mới hủy SL cũ.</li>
                  <li><strong>Chặn bật LIVE khi thiếu an toàn:</strong> Tự động từ chối bật LIVE nếu chưa bật 2FA/PIN, gắn nhầm Key Testnet, đang bật Hedge Mode, hoặc API Key lỡ bật quyền Rút tiền!</li>
                  <li><strong>Tự động đồng bộ Nạp / Rút tiền &amp; Đối soát sàn mỗi 5 phút:</strong> Khi bạn nạp thêm USDT vào ví Futures, Bot tự nâng vốn đánh lệnh tiếp theo; khi rút bớt tiền, Bot tự điều chỉnh mốc Peak/Ngày để <strong>không báo lỗi Drawdown giả</strong>. Nếu bạn tự đóng lệnh tay trên app Binance hoặc dính SL sàn, Bot tự đối soát chốt sổ &amp; tự gắn lại SL nếu phát hiện lệnh đang mở bị mất SL!</li>
                  <li><strong>Bảo vệ lệnh tay &amp; ký quỹ khả dụng:</strong> Không mở đè lên mã bạn đang tự trade tay trên sàn, tự co khối lượng theo <code>availableBalance</code> thật và kiểm tra <code>MIN_NOTIONAL</code> để tránh lỗi từ chối lệnh.</li>
                  <li><strong>Két sắt AES-256-GCM + Cloud Vault Supabase:</strong> Mã hóa Write-Only, nút <strong>🚨 PANIC CLOSE ALL</strong> đóng khẩn cấp toàn bộ trong 1 chạm.</li>
                </ul>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* Mobile Dedicated Bottom 6-Tab Bar */}
      {isMobile && (
        <nav className="tv-bot-mob-nav">
          {navItems.map((item) => {
            const Icon = item.icon
            return (
              <button
                key={item.id}
                type="button"
                className={`tv-bot-mob-nav-btn ${activeTab === item.id ? 'active' : ''}`}
                onClick={() => setActiveTab(item.id)}
              >
                <Icon size={17} />
                <span>{item.mobLabel || item.label}</span>
              </button>
            )
          })}
        </nav>
      )}

      {/* ================= MODAL: CREATE ACCOUNT ================= */}
      {showCreateAcct && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => { setShowCreateAcct(false); setCreatingForLive(false); setNewAcctConfirmCode('') })}>
          <form className="tv-bot-modal" onSubmit={handleCreateAccount} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>
                {creatingForLive
                  ? '💰 Bước 1: Tạo khung Ví Trade Thật (LIVE)'
                  : '🧪 Tạo Tài khoản Bot Test / Demo mới'}
              </h3>
              <button type="button" onClick={() => { setShowCreateAcct(false); setCreatingForLive(false); setNewAcctConfirmCode('') }}><X size={16} /></button>
            </div>
            {creatingForLive && (
              <div className="tv-bot-live-guide-box" style={{ marginBottom: 8, padding: '8px 11px' }}>
                <strong>🛡️ An toàn 2 bước:</strong> Ví sẽ tạo ở chế độ chờ <code>ALERT_ONLY</code> trước, sau đó tự mở khung{' '}
                <strong>Gắn API Key LIVE (từ binance.com)</strong>. Sau khi bấm <strong>Test Binance</strong> xanh bạn mới bật công tắc <strong>LIVE</strong> bằng PIN/2FA!
              </div>
            )}
            {STRATEGY_META[newAcct.strategy] && (
              <div className="tv-bot-info-banner" style={{ marginBottom: 8 }}>
                <CheckCircle2 size={16} color="#10b981" style={{ flexShrink: 0 }} />
                <span>
                  <strong>Backtest thực tế (đã tự điền tham số tối ưu):</strong> Win Rate{' '}
                  <strong>{STRATEGY_META[newAcct.strategy].winRate}</strong> · Profit Factor{' '}
                  <strong>{STRATEGY_META[newAcct.strategy].pf}</strong> · Lợi nhuận{' '}
                  <strong>{STRATEGY_META[newAcct.strategy].annReturn}</strong> · Max DD{' '}
                  <strong>{STRATEGY_META[newAcct.strategy].maxDd}</strong> · 0 cháy
                </span>
              </div>
            )}
            <div className="tv-bot-param-chips" style={{ marginBottom: 10 }}>
              <span>✨ Tự động cài chuẩn:</span>
              <span>Vào lệnh: <b>{newAcct.entry_style === 'NEXT_OPEN_MARKET' ? 'Market tức thì' : 'Limit Retest (phí thấp)'}</b></span>
              <span>Chốt lời: <b>{newAcct.strategy === 'bot_gold_4h1d_keltner' ? 'L: 5CB+ExtE20≤2.5+PYR1×+Trail5@4R+🛡DXY/TNX 0.4×+CarverVol / BullMR | S: Bear RSI>88+IBS≥0.7' : newAcct.strategy === 'bot_crypto_1d_supertrend' ? 'L/S 3%·Beta60+YZFloor+HouseMoney | L: ST+Vol≥1×+StepSL+MR SL2× | S: Bear SL2×+TP4R+MFE60%' : newAcct.strategy === 'us_mega15_1d_rsi2' ? 'Slot2×+PradoMeta±30%+Breadth+YZBlend · >EMA50+ADX≥22+Thoát >High[-1]' : newAcct.strategy === 'vn_sniper_1d' ? '🚀 BE@+5% (+0.5%) + Chandelier 2.0×ATR (Bỏ trần TP) · SL -7% · T+2.5' : newAcct.use_partial_tp_runner ? 'BE-Lock + Runner theo tín hiệu' : 'Thoát theo tín hiệu'}</b></span>
              <span>Cooldown: <b>{newAcct.cooldown_bars} nến</b></span>
              <span>Spike Guard: <b>{Number(newAcct.spike_guard_atr || 0) > 0 ? `>${newAcct.spike_guard_atr}×ATR` : 'Tắt'}</b></span>
            </div>
            <div className="tv-bot-form-grid">
              <label className="tv-bot-field full">
                <span>Tên tài khoản</span>
                <input
                  required
                  placeholder="VD: Exness CP Mỹ Top-120 / Binance Phụ"
                  value={newAcct.name}
                  onChange={(e) => setNewAcct((p) => ({ ...p, name: e.target.value }))}
                />
              </label>
              <label className="tv-bot-field full">
                <span>Chiến lược định lượng</span>
                <select
                  value={newAcct.strategy}
                  onChange={(e) => {
                    const nextStrat = e.target.value
                    const best = buildStrategyDefaults(nextStrat, creatingForLive)
                    if (best.exchange !== 'BINANCE_FUTURES') {
                      setNewAcctSavedKeyId('')
                    } else {
                      const wantEnv = creatingForLive ? 'LIVE' : 'TESTNET'
                      const mk = savedKeys.find((k) => String(k.env || '').toUpperCase() === wantEnv)
                      setNewAcctSavedKeyId((prev) => prev || (mk ? mk.id : ''))
                    }
                    setNewAcct((p) => {
                      const keepCustomName = p.name && !AUTO_DEFAULT_NAMES.has(p.name)
                      const keepCustomCap =
                        p.capital_usd !== '' &&
                        !AUTO_DEFAULT_CAPITALS.has(Number(p.capital_usd))
                      return {
                        ...best,
                        name: keepCustomName ? p.name : best.name,
                        capital_usd: keepCustomCap ? p.capital_usd : best.capital_usd,
                      }
                    })
                  }}
                >
                  {Object.entries(STRATEGY_META).map(([k, v]) => (
                    <option key={k} value={k}>{v.label}</option>
                  ))}
                </select>
              </label>
              <label className="tv-bot-field full">
                <span>Sàn mục tiêu</span>
                <select
                  value={newAcct.exchange}
                  onChange={(e) => {
                    const nextEx = e.target.value
                    setNewAcct((p) => ({ ...p, exchange: nextEx }))
                    if (nextEx !== 'BINANCE_FUTURES') {
                      setNewAcctSavedKeyId('')
                    } else if (!newAcctSavedKeyId) {
                      const wantEnv = creatingForLive ? 'LIVE' : 'TESTNET'
                      const mk = savedKeys.find((k) => String(k.env || '').toUpperCase() === wantEnv)
                      if (mk) setNewAcctSavedKeyId(mk.id)
                    }
                  }}
                >
                  <option value="EXNESS_CFD">Exness CFD (Vàng/Bạc &amp; Cổ phiếu Mỹ · MT5 / Telegram)</option>
                  <option value="BINANCE_FUTURES">Binance Futures (Crypto · API tự động)</option>
                  <option value="PAPER_ENGINE">Paper Engine (Giả lập nội bộ)</option>
                </select>
              </label>
              {newAcct.exchange === 'BINANCE_FUTURES' && savedKeys.length > 0 && (() => {
                const wantEnv = creatingForLive ? 'LIVE' : 'TESTNET'
                const sortedSaved = [...savedKeys].sort((a, b) => {
                  const am = String(a.env || '').toUpperCase() === wantEnv ? 0 : 1
                  const bm = String(b.env || '').toUpperCase() === wantEnv ? 0 : 1
                  return am - bm
                })
                const picked = sortedSaved.find((k) => k.id === newAcctSavedKeyId)
                return (
                  <div
                    className="tw-rounded-xl tw-border tw-border-solid tw-border-emerald-500/40 tw-bg-emerald-500/10 tw-p-3 tw-flex tw-flex-col tw-gap-2"
                    style={{ gridColumn: '1 / -1' }}
                  >
                    <label className="tv-bot-field" style={{ margin: 0 }}>
                      <span className="tw-text-emerald-700 dark:tw-text-emerald-300">
                        ⚡ Dùng lại API Binance đã lưu (1 bước — không cần tạo lại Key/Secret!)
                      </span>
                      <select
                        value={newAcctSavedKeyId}
                        onChange={(e) => setNewAcctSavedKeyId(e.target.value)}
                      >
                        <option value="">— Chưa gắn sẵn (tạo ví trước, nhập/tạo Key mới sau) —</option>
                        {sortedSaved.map((k) => (
                          <option key={k.id} value={k.id}>
                            {k.env === 'LIVE' ? '💰 LIVE' : '🧪 TESTNET'} · {k.api_key_mask} · {k.key_label} ({k.permissions_note})
                          </option>
                        ))}
                      </select>
                    </label>
                    {picked && (
                      <div className="tw-text-[11.5px] tw-text-slate-600 dark:tw-text-slate-300 tw-flex tw-flex-col tw-gap-1.5">
                        <div>
                          🔐 Key <code>{picked.api_key_mask}</code> sẽ được sao chép mã hóa AES-256-GCM trực tiếp trên máy chủ sang ví mới ngay khi bấm <strong>Tạo tài khoản</strong>.
                          {picked.used_by_accounts?.length > 0 && (
                            <span className="tw-text-amber-600 dark:tw-text-amber-300">
                              {' '}· Hiện đang gắn ở: {picked.used_by_accounts.map((a) => a.name).join(', ')}.
                            </span>
                          )}
                        </div>
                        {(user.totp_enabled || user.pin_configured) && (
                          <label className="tv-bot-field" style={{ margin: 0 }}>
                            <span>Mã PIN hoặc 2FA xác nhận gắn API Key đã lưu</span>
                            <input
                              type="password"
                              required
                              placeholder="Nhập PIN hoặc mã 6 số 2FA"
                              value={newAcctConfirmCode}
                              onChange={(e) => setNewAcctConfirmCode(e.target.value)}
                            />
                          </label>
                        )}
                      </div>
                    )}
                  </div>
                )
              })()}
              <label className="tv-bot-field">
                <span>Chế độ chạy</span>
                <select value={newAcct.mode} onChange={(e) => setNewAcct((p) => ({ ...p, mode: e.target.value }))}>
                  <option value="PAPER">PAPER (Giả lập realtime có phí &amp; Funding)</option>
                  <option value="ALERT_ONLY">ALERT_ONLY (Chỉ báo tín hiệu Telegram)</option>
                  <option value="TESTNET">TESTNET (Sàn Testnet / Demo)</option>
                </select>
              </label>
              <label className="tv-bot-field">
                <span>Chiều giao dịch</span>
                <select value={newAcct.direction} onChange={(e) => setNewAcct((p) => ({ ...p, direction: e.target.value }))}>
                  <option value="BOTH">2 Chiều (LONG + SHORT)</option>
                  <option value="LONG">Chỉ LONG</option>
                  <option value="SHORT">Chỉ SHORT</option>
                </select>
              </label>
              <label className="tv-bot-field full">
                <span>Chế độ phân bổ vốn</span>
                <select
                  value={newAcct.sync_exchange_balance === false ? '0' : '1'}
                  onChange={(e) => setNewAcct((p) => ({ ...p, sync_exchange_balance: e.target.value === '1' }))}
                >
                  <option value="1">🔄 Dùng toàn bộ số tiền trong ví sàn (Lãi kép 100%)</option>
                  <option value="0">🔒 Giới hạn vốn cố định ($ USD · tự kẹp theo ví thật nếu ví nhỏ hơn)</option>
                </select>
              </label>
              <label className="tv-bot-field">
                <span>
                  {newAcct.sync_exchange_balance === false
                    ? 'Hạn mức vốn cố định (USD · tối thiểu $10)'
                    : 'Vốn khởi điểm dự kiến (USD · tự đọc ví sàn khi nối)'}
                </span>
                <input
                  type="number"
                  min={10}
                  max={10000000}
                  step="any"
                  value={newAcct.capital_usd}
                  onChange={(e) => setNewAcct((p) => ({ ...p, capital_usd: e.target.value }))}
                />
              </label>
              <label className="tv-bot-field">
                <span>Đòn bẩy (Tối đa an toàn: x{STRATEGY_META[newAcct.strategy]?.hardMaxLeverage || 5})</span>
                <input
                  type="number"
                  min={1}
                  max={STRATEGY_META[newAcct.strategy]?.hardMaxLeverage || 5}
                  step="any"
                  value={newAcct.leverage}
                  onChange={(e) => setNewAcct((p) => ({ ...p, leverage: e.target.value }))}
                />
              </label>
              <div className="tv-bot-guide-box" style={{ gridColumn: '1 / -1', margin: '2px 0', padding: '7px 10px', fontSize: 12 }}>
                🛡️ {getMinCapitalGuidance(newAcct.strategy, newAcct.exchange)}
              </div>
              <label className="tv-bot-field">
                <span>Rủi ro / 1 lệnh SL (% vốn · Khuyến nghị 2–5%)</span>
                <input
                  type="number"
                  min={0.25}
                  max={6}
                  step="any"
                  value={newAcct.risk_per_trade_pct}
                  onChange={(e) => setNewAcct((p) => ({ ...p, risk_per_trade_pct: e.target.value }))}
                />
              </label>
              <div className="tv-bot-field">
                <span>Giới hạn số lượng lệnh mở đồng thời</span>
                <div className="tw-grid tw-grid-cols-2 tw-gap-2">
                  <label className="tw-flex tw-flex-col tw-gap-1">
                    <span className="tw-text-[10.5px] tw-font-normal tw-text-slate-500 dark:tw-text-slate-400">Slots tối đa</span>
                    <input
                      type="number"
                      min={1}
                      max={12}
                      step={1}
                      value={newAcct.max_slots}
                      onChange={(e) => setNewAcct((p) => ({ ...p, max_slots: e.target.value }))}
                    />
                  </label>
                  <label className="tw-flex tw-flex-col tw-gap-1">
                    <span className="tw-text-[10.5px] tw-font-normal tw-text-slate-500 dark:tw-text-slate-400">Cùng chiều tối đa</span>
                    <input
                      type="number"
                      min={1}
                      max={12}
                      step={1}
                      value={newAcct.max_same_dir_slots}
                      onChange={(e) => setNewAcct((p) => ({ ...p, max_same_dir_slots: e.target.value }))}
                    />
                  </label>
                </div>
              </div>
              <div className="tv-bot-field full">
                <span>Ngắt mạch an toàn (tự tạm ngưng mở lệnh mới)</span>
                <div className="tw-grid tw-grid-cols-2 tw-gap-2">
                  <label className="tw-flex tw-flex-col tw-gap-1">
                    <span className="tw-text-[10.5px] tw-font-normal tw-text-slate-500 dark:tw-text-slate-400">Lỗ ngày tối đa (%)</span>
                    <input
                      type="number"
                      min={1}
                      max={30}
                      step="any"
                      value={newAcct.daily_max_loss_pct}
                      onChange={(e) => setNewAcct((p) => ({ ...p, daily_max_loss_pct: e.target.value }))}
                    />
                  </label>
                  <label className="tw-flex tw-flex-col tw-gap-1">
                    <span className="tw-text-[10.5px] tw-font-normal tw-text-slate-500 dark:tw-text-slate-400">Max DD tối đa (%)</span>
                    <input
                      type="number"
                      min={3}
                      max={50}
                      step="any"
                      value={newAcct.max_dd_pct}
                      onChange={(e) => setNewAcct((p) => ({ ...p, max_dd_pct: e.target.value }))}
                    />
                  </label>
                </div>
              </div>
            </div>
            <div className="tv-bot-modal-foot" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="tv-bot-mini-btn"
                onClick={() => {
                  const best = buildStrategyDefaults(newAcct.strategy, creatingForLive)
                  setNewAcct((p) => ({
                    ...best,
                    name: p.name && !AUTO_DEFAULT_NAMES.has(p.name) ? p.name : best.name,
                  }))
                  notifyToast('info', 'Đã nạp lại toàn bộ tham số mặc định tốt nhất theo Backtest!')
                }}
              >
                <RefreshCw size={13} />
                <span>↺ Mặc định tốt nhất</span>
              </button>
              <div style={{ display: 'flex', gap: 8 }}>
                <button type="button" className="tv-bot-ghost-btn" onClick={() => { setShowCreateAcct(false); setCreatingForLive(false); setNewAcctConfirmCode('') }}>Hủy</button>
                <button type="submit" className="tv-bot-primary-btn compact">Tạo tài khoản</button>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* ================= MODAL: EDIT ACCOUNT ================= */}
      {editingAcct && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => setEditingAcct(null))}>
          <form className="tv-bot-modal" onSubmit={handleSaveEditAccount} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>Điều chỉnh tham số · {editingAcct.name}</h3>
              <button type="button" onClick={() => setEditingAcct(null)}><X size={16} /></button>
            </div>
            {STRATEGY_META[editingAcct.strategy] && (
              <div className="tv-bot-info-banner" style={{ marginBottom: 8 }}>
                <CheckCircle2 size={16} color="#10b981" style={{ flexShrink: 0 }} />
                <span>
                  <strong>Hiệu suất Chuẩn Tối ưu:</strong> Win Rate{' '}
                  <strong>{STRATEGY_META[editingAcct.strategy].winRate}</strong> · PF{' '}
                  <strong>{STRATEGY_META[editingAcct.strategy].pf}</strong> · Lợi nhuận{' '}
                  <strong>{STRATEGY_META[editingAcct.strategy].annReturn}</strong> · Max DD{' '}
                  <strong>{STRATEGY_META[editingAcct.strategy].maxDd}</strong>
                </span>
              </div>
            )}
            <div className="tv-bot-form-grid">
              <label className="tv-bot-field full">
                <span>Tên tài khoản</span>
                <input
                  value={editingAcct.name}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, name: e.target.value }))}
                />
              </label>
              <label className="tv-bot-field full">
                <span>Chế độ hoạt động</span>
                <select
                  value={editingAcct.mode}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, mode: e.target.value }))}
                >
                  <option value="ALERT_ONLY">ALERT_ONLY (Chỉ cảnh báo Telegram)</option>
                  <option value="PAPER">PAPER (Giả lập realtime)</option>
                  <option value="TESTNET">TESTNET (Sàn Testnet / Demo)</option>
                  <option value="LIVE">LIVE (Tiền thật — yêu cầu API Key + PIN/2FA)</option>
                </select>
              </label>
              <label className="tv-bot-field">
                <span>Chiều giao dịch</span>
                <select
                  value={editingAcct.direction}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, direction: e.target.value }))}
                >
                  <option value="BOTH">2 Chiều (LONG + SHORT)</option>
                  <option value="LONG">Chỉ LONG</option>
                  <option value="SHORT">Chỉ SHORT</option>
                </select>
              </label>
              <label className="tv-bot-field">
                <span>Loại lệnh ưu tiên</span>
                <select
                  value={editingAcct.order_type}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, order_type: e.target.value }))}
                >
                  <option value="LIMIT_MAKER">LIMIT_MAKER (Phí thấp 0.04%)</option>
                  <option value="MARKET">MARKET (Khớp tức thì)</option>
                </select>
              </label>
              <label className="tv-bot-field full">
                <span>Chế độ phân bổ vốn</span>
                <select
                  value={editingAcct.sync_exchange_balance === false ? '0' : '1'}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, sync_exchange_balance: e.target.value === '1' }))}
                >
                  <option value="1">🔄 Dùng toàn bộ số tiền trong ví sàn (Lãi kép 100% · Tự đọc nạp/rút)</option>
                  <option value="0">🔒 Giới hạn vốn cố định ($ USD · tự kẹp theo ví thật nếu ví nhỏ hơn)</option>
                </select>
              </label>
              <label className="tv-bot-field">
                <span>
                  {editingAcct.sync_exchange_balance === false
                    ? 'Hạn mức vốn cố định (USD · tối thiểu $10)'
                    : 'Vốn khởi điểm / Đang đồng bộ (USD · tối thiểu $10)'}
                </span>
                <input
                  type="number"
                  min={10}
                  max={10000000}
                  step="any"
                  value={editingAcct.capital_usd}
                  readOnly={editingAcct.sync_exchange_balance !== false && Boolean(editingAcct.last_exchange_sync_at)}
                  style={
                    editingAcct.sync_exchange_balance !== false && editingAcct.last_exchange_sync_at
                      ? { opacity: 0.72, cursor: 'not-allowed' }
                      : undefined
                  }
                  onChange={(e) => setEditingAcct((p) => ({ ...p, capital_usd: e.target.value }))}
                />
                {editingAcct.last_exchange_sync_at && (
                  <small className="tv-bot-muted" style={{ fontSize: 11, color: '#34d399', marginTop: 2 }}>
                    Số dư thật đọc từ sàn: {fmtUsd(editingAcct.exchange_wallet_usd)} (Khả dụng {fmtUsd(editingAcct.exchange_available_usd)})
                    {editingAcct.sync_exchange_balance !== false ? ' · Tự động đồng bộ theo ví sàn (không tạo PnL giả)' : ''}
                  </small>
                )}
              </label>
              <label className="tv-bot-field">
                <span>Đòn bẩy (Khuyến nghị ≤ x{STRATEGY_META[editingAcct.strategy]?.recMaxLeverage || 3})</span>
                <input
                  type="number"
                  min={1}
                  max={STRATEGY_META[editingAcct.strategy]?.hardMaxLeverage || 10}
                  step="any"
                  value={editingAcct.leverage}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, leverage: e.target.value }))}
                />
              </label>
              <div className="tv-bot-guide-box" style={{ gridColumn: '1 / -1', margin: '2px 0', padding: '7px 10px', fontSize: 12 }}>
                🛡️ {getMinCapitalGuidance(editingAcct.strategy, editingAcct.exchange)}
              </div>
              <label className="tv-bot-field">
                <span>Rủi ro / 1 lệnh SL (% vốn · Risk Sizing)</span>
                <input
                  type="number"
                  min={0.25}
                  max={6}
                  step="any"
                  value={editingAcct.risk_per_trade_pct ?? 2.5}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, risk_per_trade_pct: e.target.value }))}
                />
              </label>
              <div className="tv-bot-field">
                <span>Giới hạn số lượng lệnh mở đồng thời</span>
                <div className="tw-grid tw-grid-cols-2 tw-gap-2">
                  <label className="tw-flex tw-flex-col tw-gap-1">
                    <span className="tw-text-[10.5px] tw-font-normal tw-text-slate-500 dark:tw-text-slate-400">Max Slots</span>
                    <input
                      type="number"
                      min={1}
                      max={12}
                      step={1}
                      value={editingAcct.max_slots}
                      onChange={(e) => setEditingAcct((p) => ({ ...p, max_slots: e.target.value }))}
                    />
                  </label>
                  <label className="tw-flex tw-flex-col tw-gap-1">
                    <span className="tw-text-[10.5px] tw-font-normal tw-text-slate-500 dark:tw-text-slate-400">Cùng chiều tối đa</span>
                    <input
                      type="number"
                      min={1}
                      max={12}
                      step={1}
                      value={editingAcct.max_same_dir_slots ?? editingAcct.max_slots}
                      onChange={(e) => setEditingAcct((p) => ({ ...p, max_same_dir_slots: e.target.value }))}
                    />
                  </label>
                </div>
              </div>
              <div className="tv-bot-field">
                <span>Chống quét râu &amp; vào lệnh dồn</span>
                <div className="tw-grid tw-grid-cols-2 tw-gap-2">
                  <label className="tw-flex tw-flex-col tw-gap-1">
                    <span className="tw-text-[10.5px] tw-font-normal tw-text-slate-500 dark:tw-text-slate-400">Cooldown SL (nến)</span>
                    <input
                      type="number"
                      min={0}
                      max={20}
                      step={1}
                      value={editingAcct.cooldown_bars ?? 2}
                      onChange={(e) => setEditingAcct((p) => ({ ...p, cooldown_bars: e.target.value }))}
                    />
                  </label>
                  <label className="tw-flex tw-flex-col tw-gap-1">
                    <span className="tw-text-[10.5px] tw-font-normal tw-text-slate-500 dark:tw-text-slate-400">Spike Guard (×ATR, 0=tắt)</span>
                    <input
                      type="number"
                      min={0}
                      max={10}
                      step="any"
                      value={editingAcct.spike_guard_atr ?? 0}
                      onChange={(e) => setEditingAcct((p) => ({ ...p, spike_guard_atr: e.target.value }))}
                    />
                  </label>
                </div>
              </div>
              <label className="tv-bot-field">
                <span>Trần Funding / 8h (VD: 0.0005 = 0.05%)</span>
                <input
                  type="number"
                  min={0}
                  max={0.01}
                  step="any"
                  value={editingAcct.max_funding_rate_8h}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, max_funding_rate_8h: e.target.value }))}
                />
              </label>
              <label className="tv-bot-field full">
                <span>Kiểu điểm vào lệnh</span>
                <select
                  value={editingAcct.entry_style || 'LIMIT_RETEST_CLOSE'}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, entry_style: e.target.value }))}
                >
                  <option value="LIMIT_RETEST_CLOSE">Limit Retest Close (Tối ưu phí Maker)</option>
                  <option value="NEXT_OPEN_MARKET">Market Next Open (Khớp tức thì)</option>
                </select>
              </label>
              <label className="tv-bot-field full">
                <span>Cơ chế quản trị lãi &amp; chốt lời (Khuyên bật)</span>
                <select
                  value={editingAcct.use_partial_tp_runner === false ? '0' : '1'}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, use_partial_tp_runner: e.target.value === '1' }))}
                >
                  <option value="1">🎯 BẬT · Siêu Bộ (BE-Lock + Nhồi PYR miễn phí + HTF/Trail)</option>
                  <option value="0">Tắt · Chỉ thoát theo tín hiệu / SL cố định</option>
                </select>
              </label>
              <label className="tv-bot-field">
                <span>Cắt lỗ ngày tối đa (%)</span>
                <input
                  type="number"
                  min={1}
                  max={50}
                  step="any"
                  value={editingAcct.daily_max_loss_pct}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, daily_max_loss_pct: e.target.value }))}
                />
              </label>
              <label className="tv-bot-field">
                <span>Ngắt mạch Max Drawdown (%)</span>
                <input
                  type="number"
                  min={3}
                  max={60}
                  step="any"
                  value={editingAcct.max_dd_pct}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, max_dd_pct: e.target.value }))}
                />
              </label>
            </div>
            {editingAcct.circuit_breaker_reason && (
              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  marginTop: 10,
                  padding: '8px 10px',
                  borderRadius: 8,
                  border: '1px solid rgba(245, 158, 11, 0.35)',
                  background: 'rgba(245, 158, 11, 0.08)',
                  fontSize: 12,
                  cursor: 'pointer',
                }}
              >
                <input
                  type="checkbox"
                  checked={Boolean(editingAcct.clear_circuit_breaker)}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, clear_circuit_breaker: e.target.checked }))}
                />
                <span>
                  Gỡ ngắt mạch bảo vệ đang bật (<code>{editingAcct.circuit_breaker_reason}</code>) và cho phép tiếp tục giao dịch
                </span>
              </label>
            )}
            {editingAcct.mode === 'LIVE' && (
              <label className="tv-bot-field" style={{ marginTop: 10 }}>
                <span>Mã PIN hoặc 2FA (bắt buộc khi bật LIVE hoặc chỉnh tham số rủi ro ví LIVE)</span>
                <input
                  type="password"
                  placeholder="Nhập mã PIN / 2FA"
                  value={editingAcct.confirm_code || ''}
                  onChange={(e) => setEditingAcct((p) => ({ ...p, confirm_code: e.target.value }))}
                />
              </label>
            )}
            <div className="tv-bot-modal-foot" style={{ justifyContent: 'space-between', flexWrap: 'wrap' }}>
              <button
                type="button"
                className="tv-bot-mini-btn"
                onClick={handleResetEditToDefaults}
                title="Đặt lại toàn bộ đòn bẩy, rủi ro, slots, cooldown, chốt lời về đúng thông số mặc định đã Backtest"
              >
                <RefreshCw size={13} />
                <span>↺ Khôi phục mặc định chuẩn</span>
              </button>
              <div style={{ display: 'flex', gap: 8 }}>
                <button type="button" className="tv-bot-ghost-btn" onClick={() => setEditingAcct(null)}>Hủy</button>
                <button type="submit" className="tv-bot-primary-btn compact">Lưu thay đổi</button>
              </div>
            </div>
          </form>
        </div>
      )}

      {/* ================= MODAL: WRITE-ONLY ENCRYPTED API KEY VAULT ================= */}
      {vaultAcct && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => { setVaultAcct(null); setEd25519PubKey(''); setVaultForm((p) => ({ ...p, api_key: '', api_secret: '', confirm_code: '' })) })}>
          <form className="tv-bot-modal" onSubmit={handleSaveVault} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>
                {isLiveWallet(vaultAcct)
                  ? `💰 Két sắt API Key LIVE (Tiền thật) · ${vaultAcct.name}`
                  : `🧪 Két sắt API Key DEMO / TESTNET · ${vaultAcct.name}`}
              </h3>
              <button type="button" onClick={() => { setVaultAcct(null); setEd25519PubKey(''); setVaultForm((p) => ({ ...p, api_key: '', api_secret: '', confirm_code: '' })) }}><X size={16} /></button>
            </div>
            {savedKeys.length > 0 && (() => {
              const targetIsLive = isLiveWallet(vaultAcct)
              const targetEnv = targetIsLive ? 'LIVE' : 'TESTNET'
              const orderedKeys = [...savedKeys].sort((a, b) => {
                const am = String(a.env || '').toUpperCase() === targetEnv ? 0 : 1
                const bm = String(b.env || '').toUpperCase() === targetEnv ? 0 : 1
                return am - bm
              })
              return (
                <div className="tw-mb-3 tw-rounded-xl tw-border tw-border-solid tw-border-emerald-500/40 tw-bg-emerald-500/10 tw-p-3">
                  <div className="tw-flex tw-items-center tw-justify-between tw-gap-2 tw-mb-2">
                    <strong className="tw-text-[12.5px] tw-text-emerald-700 dark:tw-text-emerald-300">
                      ⚡ Dùng lại API Binance đã lưu (1 chạm — không cần điền lại Key &amp; Secret!)
                    </strong>
                    <span className="tw-text-[11px] tw-text-slate-500 dark:tw-text-slate-400">{orderedKeys.length} key trong Kho</span>
                  </div>
                  {(user.totp_enabled || user.pin_configured) && (
                    <label className="tv-bot-field" style={{ marginBottom: 8 }}>
                      <span className="tw-text-[11.5px]">Mã PIN hoặc 2FA xác nhận (dùng chung cho nút Gắn ngay bên dưới)</span>
                      <input
                        type="password"
                        placeholder="Nhập PIN hoặc mã 6 số 2FA trước khi bấm Gắn ngay"
                        value={vaultForm.confirm_code}
                        onChange={(e) => setVaultForm((p) => ({ ...p, confirm_code: e.target.value }))}
                      />
                    </label>
                  )}
                  <div className="tw-flex tw-flex-col tw-gap-2">
                    {orderedKeys.map((sk) => {
                      const envMatch = String(sk.env || '').toUpperCase() === targetEnv
                      const alreadyOnThisAcct = (sk.used_by_accounts || []).some((a) => a.id === vaultAcct.id)
                      const otherAccts = (sk.used_by_accounts || []).filter((a) => a.id !== vaultAcct.id)
                      return (
                        <div
                          key={sk.id}
                          className={`tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2 tw-rounded-lg tw-border tw-border-solid tw-px-2.5 tw-py-2 ${
                            envMatch
                              ? 'tw-border-emerald-500/40 tw-bg-white/80 dark:tw-bg-slate-900/60'
                              : 'tw-border-slate-300 dark:tw-border-slate-700/60 tw-bg-white/50 dark:tw-bg-slate-900/35 tw-opacity-80'
                          }`}
                        >
                          <div className="tw-flex tw-flex-col tw-gap-0.5 tw-min-w-0">
                            <div className="tw-flex tw-flex-wrap tw-items-center tw-gap-1.5 tw-text-[12px]">
                              <span className={`tv-bot-pill ${sk.env === 'LIVE' ? 'red' : 'blue'}`} style={{ fontSize: 10.5, padding: '1px 6px' }}>
                                {sk.env === 'LIVE' ? '💰 LIVE' : '🧪 TESTNET'}
                              </span>
                              <code className="tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100">{sk.api_key_mask}</code>
                              <span className="tw-text-slate-700 dark:tw-text-slate-300">{sk.key_label}</span>
                              {alreadyOnThisAcct && (
                                <span className="tw-text-[10.5px] tw-text-emerald-600 dark:tw-text-emerald-400 tw-font-semibold">✓ Đang gắn trên ví này</span>
                              )}
                            </div>
                            <div className="tw-text-[11px] tw-text-slate-500 dark:tw-text-slate-400">
                              {sk.permissions_note}
                              {otherAccts.length > 0 && (
                                <span className="tw-text-amber-600 dark:tw-text-amber-300"> · Đang dùng ở: {otherAccts.map((a) => a.name).join(', ')}</span>
                              )}
                              {!envMatch && (
                                <span className="tw-text-amber-600 dark:tw-text-amber-400"> · Khác môi trường ví ({targetEnv})</span>
                              )}
                            </div>
                          </div>
                          <div className="tw-flex tw-items-center tw-gap-1.5">
                            <button
                              type="button"
                              className={`tv-bot-mini-btn ${envMatch ? 'primary' : ''}`}
                              disabled={reuseBusyId === sk.id}
                              onClick={() => handleReuseSavedKey(sk)}
                            >
                              <KeyRound size={12} />
                              <span>{reuseBusyId === sk.id ? 'Đang gắn...' : alreadyOnThisAcct ? 'Gắn lại' : 'Gắn ngay'}</span>
                            </button>
                            <button
                              type="button"
                              className="tv-bot-mini-btn danger"
                              title="Xóa vĩnh viễn Key này khỏi Kho tái sử dụng"
                              onClick={() => handleDeleteSavedKey(sk)}
                            >
                              <Trash2 size={12} />
                            </button>
                          </div>
                        </div>
                      )
                    })}
                  </div>
                  <div className="tw-mt-2.5 tw-pt-2 tw-border-0 tw-border-t tw-border-solid tw-border-slate-300/80 dark:tw-border-slate-700/60 tw-text-center tw-text-[11px] tw-text-slate-500 dark:tw-text-slate-400">
                    — Hoặc nhập / tạo cặp API Key mới ở bên dưới (sẽ tự lưu thêm vào Kho) —
                  </div>
                </div>
              )
            })()}
            <div
              className={
                isLiveWallet(vaultAcct)
                  ? 'tv-bot-live-guide-box'
                  : 'tv-bot-info-banner'
              }
              style={{ marginBottom: 10 }}
            >
              <ShieldAlert size={18} color="#f59e0b" style={{ flexShrink: 0 }} />
              <div style={{ fontSize: 12.5 }}>
                {isLiveWallet(vaultAcct) ? (
                  <>
                    <strong>💰 Nếu nút <code>Enable Futures</code> trên Binance bị xám:</strong> Binance khóa Futures cho khóa HMAC nếu không điền IP tĩnh.
                    Hãy làm đúng 2 việc: (1) Mở ví <strong>Binance Futures + làm Quiz</strong> trên binance.com trước;
                    (2) Bấm nút <strong>⚡ Tạo khóa Ed25519</strong> bên dưới để tạo API dạng <strong>Self-generated</strong> (tích được <code>Enable Futures</code> không cần IP tĩnh, <strong>TẮT Withdrawals</strong>!).
                  </>
                ) : (
                  <>
                    <strong>🧪 Đang gắn KEY DEMO / TESTNET (lấy từ demo.binance.com):</strong> Tiền ảo 100%, dùng để chạy thử 1 tuần.
                    Sau khi lưu nhớ bấm <strong>Test Binance</strong> để kiểm tra số dư USDT ảo!
                  </>
                )}
              </div>
            </div>
            {isLiveWallet(vaultAcct) && (
              <div className="tv-bot-guide-box" style={{ marginBottom: 10, padding: '8px 10px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                  <span style={{ fontSize: 12, fontWeight: 600 }}>🔐 Khóa Ed25519 (Mở khóa Enable Futures trên Vercel):</span>
                  <button
                    type="button"
                    className="tv-bot-mini-btn primary"
                    disabled={ed25519Busy}
                    onClick={handleGenerateEd25519}
                  >
                    <span>{ed25519Busy ? 'Đang tạo...' : '⚡ Tạo cặp khóa Ed25519'}</span>
                  </button>
                </div>
                {ed25519PubKey && (
                  <div style={{ marginTop: 8 }}>
                    <div style={{ fontSize: 11.5, color: '#34d399', marginBottom: 4 }}>
                      1) Copy <strong>Public Key</strong> này → vào Binance chọn <strong>Create API → Self-generated → Ed25519</strong> → dán vào rồi tích <strong>Enable Futures</strong> (Private Key đã tự điền sẵn ở ô bên dưới):
                    </div>
                    <pre style={{ fontSize: 11, padding: '6px 8px', background: 'rgba(2,6,23,0.85)', color: '#e2e8f0', borderRadius: 6, overflowX: 'auto', margin: 0 }}>{ed25519PubKey}</pre>
                    <button
                      type="button"
                      className="tv-bot-mini-btn"
                      style={{ marginTop: 6 }}
                      onClick={() => {
                        navigator.clipboard?.writeText(ed25519PubKey)
                        notifyToast('success', 'Đã copy Ed25519 Public Key!')
                      }}
                    >
                      <Copy size={12} />
                      <span>Copy Public Key dán lên Binance</span>
                    </button>
                  </div>
                )}
              </div>
            )}
            <label className="tv-bot-field">
              <span>API Key</span>
              <input
                type="password"
                required
                placeholder="Dán API Key sàn..."
                value={vaultForm.api_key}
                onChange={(e) => setVaultForm((p) => ({ ...p, api_key: e.target.value }))}
              />
            </label>
            <label className="tv-bot-field">
              <span>API Secret (hoặc Private Key Ed25519)</span>
              {String(vaultForm.api_secret || '').includes('BEGIN') ? (
                <textarea
                  rows={3}
                  required
                  style={{ fontFamily: 'monospace', fontSize: 11.5 }}
                  placeholder="-----BEGIN PRIVATE KEY----- ..."
                  value={vaultForm.api_secret}
                  onChange={(e) => setVaultForm((p) => ({ ...p, api_secret: e.target.value }))}
                />
              ) : (
                <input
                  type="password"
                  required
                  placeholder="Dán API Secret hoặc Private Key Ed25519..."
                  value={vaultForm.api_secret}
                  onChange={(e) => setVaultForm((p) => ({ ...p, api_secret: e.target.value }))}
                />
              )}
            </label>
            <label className="tv-bot-field">
              <span>Passphrase (nếu sàn yêu cầu, VD: OKX — bỏ trống với Binance/Bybit)</span>
              <input
                type="password"
                placeholder="Tùy chọn"
                value={vaultForm.passphrase}
                onChange={(e) => setVaultForm((p) => ({ ...p, passphrase: e.target.value }))}
              />
            </label>
            <label className="tv-bot-field">
              <span>Ghi chú quyền Key</span>
              <input
                value={vaultForm.permissions_note}
                onChange={(e) => setVaultForm((p) => ({ ...p, permissions_note: e.target.value }))}
              />
            </label>
            {(user.totp_enabled || user.pin_configured) && (
              <label className="tv-bot-field">
                <span>Mã PIN hoặc 2FA xác nhận lưu Key</span>
                <input
                  type="password"
                  required={Boolean(vaultForm.api_key || vaultForm.api_secret)}
                  placeholder="Nhập PIN hoặc mã 6 số 2FA"
                  value={vaultForm.confirm_code}
                  onChange={(e) => setVaultForm((p) => ({ ...p, confirm_code: e.target.value }))}
                />
              </label>
            )}
            <div className="tv-bot-modal-foot">
              <button type="button" className="tv-bot-ghost-btn" onClick={() => { setVaultAcct(null); setEd25519PubKey(''); setVaultForm((p) => ({ ...p, api_key: '', api_secret: '', confirm_code: '' })) }}>Hủy</button>
              <button type="submit" className="tv-bot-primary-btn compact">Mã hóa &amp; Lưu Write-Only</button>
            </div>
          </form>
        </div>
      )}

      {/* ================= MODAL: 2-STEP UNLOCK LIVE WALLET ================= */}
      {unlockTarget && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => !unlockBusy && setUnlockTarget(null))}>
          <form className="tv-bot-modal" style={{ maxWidth: 430 }} onSubmit={handleConfirmUnlockLive} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>{unlockTarget._action === 'resume' ? '▶️ Xác nhận CHẠY TIẾP ví LIVE' : '🔓 Xác nhận MỞ KHÓA ví LIVE'}</h3>
              <button type="button" disabled={unlockBusy} onClick={() => setUnlockTarget(null)}><X size={16} /></button>
            </div>
            <p className="tv-bot-muted" style={{ marginBottom: 12 }}>
              Ví <strong>{unlockTarget.name}</strong> đang ở chế độ <strong>TIỀN THẬT (LIVE)</strong>{unlockTarget._action === 'resume' ? ' và đang tạm dừng' : ' và đã khóa an toàn'}.
              Nhập mã PIN hoặc mã 6 số 2FA để cho phép Bot tiếp tục khớp lệnh.
            </p>
            <label className="tv-bot-field">
              <span>Mã PIN hoặc mã 6 số 2FA</span>
              <input
                type="password"
                required
                autoFocus
                placeholder="Nhập PIN / 2FA"
                value={unlockCode}
                onChange={(e) => setUnlockCode(e.target.value)}
              />
            </label>
            <div className="tv-bot-modal-foot">
              <button type="button" className="tv-bot-ghost-btn" disabled={unlockBusy} onClick={() => setUnlockTarget(null)}>Hủy</button>
              <button type="submit" className="tv-bot-primary-btn compact" disabled={unlockBusy}>
                {unlockBusy ? 'Đang xác thực...' : (unlockTarget._action === 'resume' ? 'Xác nhận Chạy tiếp' : 'Xác nhận Mở khóa')}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* ================= MODAL: 2-STEP PANIC CLOSE ================= */}
      {panicTarget && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => setPanicTarget(null))}>
          <form className="tv-bot-modal danger" onSubmit={handleConfirmPanic} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>🚨 Xác nhận PANIC CLOSE · {panicTarget.label}</h3>
              <button type="button" onClick={() => setPanicTarget(null)}><X size={16} /></button>
            </div>
            <p className="tv-bot-muted" style={{ marginBottom: 12 }}>
              Hành động này sẽ đóng khẩn cấp toàn bộ lệnh đang mở và khóa tài khoản về chế độ{' '}
              <strong>ALERT_ONLY</strong> (vẫn giữ nguyên thông báo Telegram).
            </p>
            <label className="tv-bot-field">
              <span>
                {user.totp_enabled || user.pin_configured
                  ? 'Nhập mã PIN hoặc mã 6 số 2FA để xác nhận:'
                  : 'Gõ chữ PANIC để xác nhận:'}
              </span>
              <input
                type={user.totp_enabled || user.pin_configured ? 'password' : 'text'}
                required
                autoFocus
                placeholder={user.totp_enabled || user.pin_configured ? 'PIN / 2FA' : 'PANIC'}
                value={panicCode}
                onChange={(e) => setPanicCode(e.target.value)}
              />
            </label>
            <div className="tv-bot-modal-foot">
              <button type="button" className="tv-bot-ghost-btn" onClick={() => setPanicTarget(null)}>Hủy</button>
              <button type="submit" className="tv-bot-panic-btn" disabled={panicBusy}>
                {panicBusy ? 'Đang đóng khẩn cấp...' : 'XÁC NHẬN ĐÓNG TOÀN BỘ'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* ================= MODAL: CUSTOM BEAUTIFUL CONFIRMATION POPUP ================= */}
      {confirmDialog && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => !confirmBusy && setConfirmDialog(null))}>
          <div
            className={`tv-bot-modal ${confirmDialog.danger ? 'danger' : ''}`}
            style={{ maxWidth: 440 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="tv-bot-modal-head">
              <h3>
                {confirmDialog.danger ? '⚠️ ' : 'ℹ️ '}
                {confirmDialog.title}
              </h3>
              <button type="button" disabled={confirmBusy} onClick={() => setConfirmDialog(null)}>
                <X size={16} />
              </button>
            </div>
            <p className="tv-bot-muted" style={{ fontSize: 13.5, lineHeight: 1.55, margin: '4px 0 14px 0' }}>
              {confirmDialog.message}
            </p>
            {confirmDialog.requirePin && (
              <label className="tv-bot-field" style={{ marginBottom: 12 }}>
                <span>Mã PIN hoặc 6 số 2FA xác nhận</span>
                <input
                  type="password"
                  placeholder="Nhập PIN hoặc mã 2FA"
                  value={confirmCode}
                  onChange={(e) => setConfirmCode(e.target.value)}
                />
              </label>
            )}
            <div className="tv-bot-modal-foot">
              <button
                type="button"
                className="tv-bot-ghost-btn"
                disabled={confirmBusy}
                onClick={() => { setConfirmDialog(null); setConfirmCode('') }}
              >
                Hủy bỏ
              </button>
              <button
                type="button"
                className={confirmDialog.danger ? 'tv-bot-panic-btn' : 'tv-bot-primary-btn compact'}
                disabled={confirmBusy || (confirmDialog.requirePin && !confirmCode.trim())}
                onClick={async () => {
                  setConfirmBusy(true)
                  try {
                    await confirmDialog.onConfirm?.(confirmCode.trim())
                    setConfirmDialog(null)
                    setConfirmCode('')
                  } catch (err) {
                    notifyToast('error', extractApiError(err))
                  } finally {
                    setConfirmBusy(false)
                  }
                }}
              >
                {confirmBusy ? 'Đang xử lý...' : confirmDialog.confirmLabel || 'Xác nhận'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ================= MODAL: BINANCE CONNECTION TEST RESULT & TROUBLESHOOTING ================= */}
      {testResultModal && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => setTestResultModal(null))}>
          <div
            className={`tv-bot-modal ${testResultModal.ok && !testResultModal.withdrawWarning ? '' : 'danger'}`}
            style={{ maxWidth: 500 }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="tv-bot-modal-head">
              <h3>
                {testResultModal.ok
                  ? testResultModal.withdrawWarning
                    ? '🚨 Cảnh báo bảo mật API Key!'
                    : '✅ Kết nối Binance thành công!'
                  : '❌ Không kết nối được Binance'}
              </h3>
              <button type="button" onClick={() => setTestResultModal(null)}>
                <X size={16} />
              </button>
            </div>

            <div className="tv-bot-muted" style={{ fontSize: 12.5 }}>
              Ví: <strong>{testResultModal.accountName}</strong> · Môi trường:{' '}
              <strong>{testResultModal.environment}</strong>
            </div>

            {testResultModal.ok ? (
              <>
                <div className="tv-bot-pos-grid" style={{ marginTop: 6 }}>
                  <div>
                    <span>Số dư ví Futures</span>
                    <b style={{ color: '#34d399', fontSize: 15 }}>{fmtUsd(testResultModal.balance)}</b>
                  </div>
                  <div>
                    <span>Số dư khả dụng</span>
                    <b style={{ fontSize: 15 }}>{fmtUsd(testResultModal.available)}</b>
                  </div>
                  <div>
                    <span>Lệnh đang mở trên sàn</span>
                    <b style={{ fontSize: 15 }}>{testResultModal.openCount} lệnh</b>
                  </div>
                </div>
                {testResultModal.withdrawWarning ? (
                  <div className="tv-bot-live-guide-box" style={{ marginTop: 8 }}>
                    <strong>{testResultModal.withdrawWarning}</strong>
                  </div>
                ) : (
                  <div className="tv-bot-info-banner" style={{ marginTop: 8 }}>
                    <CheckCircle2 size={16} color="#10b981" style={{ flexShrink: 0 }} />
                    <span>
                      <strong>Quyền API Key an toàn ✓</strong> — Sẵn sàng đổi chế độ hoạt động sang{' '}
                      <code>{testResultModal.environment.includes('LIVE') ? 'LIVE' : 'TESTNET'}</code> để Bot tự động khớp lệnh!
                    </span>
                  </div>
                )}
                {testResultModal.hedgeModeWarning && (
                  <div className="tv-bot-live-guide-box" style={{ marginTop: 8 }}>
                    <strong>{testResultModal.hedgeModeWarning}</strong>
                  </div>
                )}
              </>
            ) : (
              <>
                <div className="tv-bot-error-box" style={{ marginTop: 6 }}>
                  {testResultModal.message}
                </div>
                {testResultModal.tips?.length > 0 && (
                  <div className="tv-bot-guide-box" style={{ marginTop: 8 }}>
                    <div className="tv-bot-guide-title">🔧 Hướng dẫn xử lý nhanh:</div>
                    <ul className="tv-bot-guide-list">
                      {testResultModal.tips.map((tip, idx) => (
                        <li key={idx}>{tip}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}

            <div className="tv-bot-modal-foot">
              {testResultModal.ok &&
                !testResultModal.withdrawWarning &&
                testResultModal.acct &&
                !testResultModal.environment?.includes('LIVE') &&
                testResultModal.acct.mode !== 'TESTNET' && (
                  <button
                    type="button"
                    className="tv-bot-scan-btn"
                    onClick={() => handleQuickSwitchToTestnet(testResultModal.acct)}
                  >
                    <span>🚀 Chuyển ngay sang TESTNET (DEMO)</span>
                  </button>
                )}
              <button type="button" className="tv-bot-primary-btn compact" onClick={() => setTestResultModal(null)}>
                Đóng
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ================= MODAL: EXNESS CFD CONNECTION GUIDE ================= */}
      {exnessGuideAcct && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => setExnessGuideAcct(null))}>
          <div className="tv-bot-modal" style={{ maxWidth: 520 }} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>📊 Hướng dẫn giao dịch trên Exness · {exnessGuideAcct.name}</h3>
              <button type="button" onClick={() => setExnessGuideAcct(null)}>
                <X size={16} />
              </button>
            </div>
            <div className="tv-bot-guide-box">
              <div className="tv-bot-guide-title">Vì sao ví Vàng/Bạc &amp; CP Mỹ không dùng API Key Binance?</div>
              <p style={{ margin: '4px 0 8px 0' }}>
                Binance chỉ hỗ trợ Crypto (<code>BTCUSDT, ETHUSDT...</code>), không có Vàng <code>XAUUSD</code> / Bạc{' '}
                <code>XAGUSD</code> chuẩn CFD. Riêng <strong>Exness</strong> không mở REST API web công khai như Binance.
              </p>
              <div className="tv-bot-guide-title">2 cách chạy chuẩn với Exness:</div>
              <ol className="tv-bot-guide-list">
                <li>
                  <strong>Chạy ngay hôm nay (0 cài đặt):</strong> Để ví ở chế độ <code>PAPER</code> + bật{' '}
                  <strong>Telegram 24/7</strong>. Khi có kèo 4h đóng nến, Bot gửi đủ <strong>Entry · SL · TP1 (+1.5R)</strong> về
                  Telegram để bạn bấm khớp trong 10 giây trên app <strong>Exness Trade / Demo</strong>.
                </li>
                <li>
                  <strong>Tự động khớp 100% (Exness MT5 EA):</strong> Dùng file cầu nối Expert Advisor (<code>.mq5</code>) cài
                  vào phần mềm <strong>MetaTrader 5</strong> trên VPS miễn phí của Exness — không cần đưa mật khẩu Exness lên web!
                </li>
              </ol>
            </div>
            <div className="tv-bot-modal-foot">
              <button
                type="button"
                className="tv-bot-scan-btn"
                onClick={() => {
                  const target = exnessGuideAcct
                  setExnessGuideAcct(null)
                  setMt5ModalAcct(target)
                  setMt5GeneratedToken('')
                  setMt5ConfirmCode('')
                }}
              >
                <span>🔌 Cài Cầu nối Exness MT5 EA (.mq5)</span>
              </button>
              <button type="button" className="tv-bot-primary-btn compact" onClick={() => setExnessGuideAcct(null)}>
                Đóng hướng dẫn
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ================= MODAL: UNIVERSAL DEPOSIT / WITHDRAW / BALANCE SYNC ================= */}
      {balanceModalAcct && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => !balanceBusy && setBalanceModalAcct(null))}>
          <form className="tv-bot-modal" style={{ maxWidth: 480 }} onSubmit={handleAdjustBalanceSubmit} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>💵 Nạp / Rút vốn &amp; Khớp số dư · {balanceModalAcct.name}</h3>
              <button type="button" disabled={balanceBusy} onClick={() => setBalanceModalAcct(null)}>
                <X size={16} />
              </button>
            </div>
            <div className="tv-bot-info-banner" style={{ marginBottom: 10 }}>
              <CheckCircle2 size={16} color="#10b981" style={{ flexShrink: 0 }} />
              <span>
                Số dư hiện tại: <strong>{fmtUsd(balanceModalAcct.live_equity_usd)}</strong> (Vốn gốc:{' '}
                <strong>{fmtUsd(balanceModalAcct.capital_usd)}</strong>). Mọi thao tác nạp/rút ở đây tự điều chỉnh mốc Peak &amp; Lỗ Ngày để{' '}
                <strong>KHÔNG báo lỗi Drawdown giả</strong> và tự tính lại số <strong>Lot Exness / CP Mỹ</strong> mới nhất!
              </span>
            </div>
            <label className="tv-bot-field">
              <span>Loại giao dịch</span>
              <select
                value={balanceForm.action}
                onChange={(e) => setBalanceForm((p) => ({ ...p, action: e.target.value }))}
              >
                <option value="DEPOSIT">💰 Nạp thêm vốn (+ USD vào ví)</option>
                <option value="WITHDRAWAL">💸 Rút bớt vốn / rút lãi (- USD khỏi ví)</option>
                <option value="SET_BALANCE">⚖️ Khớp đúng số dư thực tế trên sàn Exness / MT5 (= USD)</option>
              </select>
            </label>
            <label className="tv-bot-field">
              <span>
                {balanceForm.action === 'SET_BALANCE'
                  ? 'Nhập tổng số dư thực tế hiện có trên sàn (USD)'
                  : balanceForm.action === 'DEPOSIT'
                  ? 'Số tiền nạp thêm (USD)'
                  : 'Số tiền rút bớt (USD)'}
              </span>
              <input
                type="number"
                required
                min={1}
                max={10000000}
                step="any"
                placeholder={balanceForm.action === 'SET_BALANCE' ? 'VD: 8450.50' : 'VD: 2000'}
                value={balanceForm.amount_usd}
                onChange={(e) => setBalanceForm((p) => ({ ...p, amount_usd: e.target.value }))}
              />
            </label>
            <label className="tv-bot-field">
              <span>Ghi chú (tùy chọn)</span>
              <input
                placeholder="VD: Nạp thêm VietQR Exness ngày 24/12"
                value={balanceForm.note}
                onChange={(e) => setBalanceForm((p) => ({ ...p, note: e.target.value }))}
              />
            </label>
            {isLiveWallet(balanceModalAcct) && (user?.totp_enabled || user?.pin_configured) && (
              <label className="tv-bot-field">
                <span>Mã PIN hoặc 6 số 2FA xác nhận (ví LIVE)</span>
                <input
                  type="password"
                  required
                  placeholder="Nhập PIN hoặc mã 2FA"
                  value={balanceForm.confirm_code || ''}
                  onChange={(e) => setBalanceForm((p) => ({ ...p, confirm_code: e.target.value }))}
                />
              </label>
            )}
            <div className="tv-bot-modal-foot">
              <button type="button" className="tv-bot-ghost-btn" disabled={balanceBusy} onClick={() => setBalanceModalAcct(null)}>
                Hủy
              </button>
              <button type="submit" className="tv-bot-primary-btn compact" disabled={balanceBusy}>
                {balanceBusy ? 'Đang cập nhật...' : 'Xác nhận cập nhật số dư'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* ================= MODAL: EXNESS / UNIVERSAL MT5 EA BRIDGE ================= */}
      {mt5ModalAcct && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => !mt5Busy && setMt5ModalAcct(null))}>
          <div className="tv-bot-modal" style={{ maxWidth: 580 }} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>🔌 Cầu nối Tự động Exness MT5 EA (Vàng / Bạc / CP Mỹ)</h3>
              <button type="button" disabled={mt5Busy} onClick={() => setMt5ModalAcct(null)}>
                <X size={16} />
              </button>
            </div>

            <div className="tv-bot-info-banner" style={{ marginBottom: 10 }}>
              <ShieldCheck size={17} color="#10b981" style={{ flexShrink: 0 }} />
              <span>
                <strong>Zero-Trust 100% — KHÔNG cần đưa mật khẩu Exness lên web!</strong> File EA (<code>.mq5</code>) chạy trực tiếp trong{' '}
                <strong>MetaTrader 5</strong> (PC hoặc VPS Windows miễn phí của Exness) — tự động đồng bộ số dư nạp/rút mỗi 10 giây, tự khớp lệnh, khóa lãi BE-Lock + nhồi Pyramid, tự đối soát khi bạn đóng tay trên app Exness Trade, và hỗ trợ <strong>mọi sàn MT5</strong> (Exness, ICMarkets, XM, Tickmill...).
              </span>
            </div>

            <div className="tv-bot-pos-grid" style={{ marginBottom: 10 }}>
              <div>
                <span>Trạng thái Cầu nối</span>
                <b style={{ color: mt5ModalAcct.mt5_bridge?.online ? '#34d399' : '#fbbf24' }}>
                  {mt5ModalAcct.mt5_bridge?.online
                    ? '🟢 ĐANG KẾT NỐI'
                    : mt5ModalAcct.mt5_bridge?.configured
                    ? '🟡 Đã tạo Token (chờ EA)'
                    : '⚪ Chưa cài'}
                </b>
              </div>
              <div>
                <span>Token hiện tại</span>
                <b>{mt5ModalAcct.mt5_bridge?.configured ? mt5ModalAcct.mt5_bridge.token_mask : 'Chưa có'}</b>
              </div>
              <div>
                <span>Số dư MT5 đồng bộ</span>
                <b>{mt5ModalAcct.last_exchange_sync_at ? fmtUsd(mt5ModalAcct.exchange_wallet_usd) : '—'}</b>
              </div>
            </div>

            {mt5GeneratedToken && (
              <div className="tv-bot-live-guide-box" style={{ marginBottom: 10 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>
                  🔑 Token Cầu nối MT5 của bạn (chỉ hiển thị 1 lần duy nhất — hãy copy ngay!):
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  <code style={{ wordBreak: 'break-all', fontSize: 12.5 }}>{mt5GeneratedToken}</code>
                  <button
                    type="button"
                    className="tv-bot-mini-btn primary"
                    onClick={() => {
                      navigator.clipboard?.writeText(mt5GeneratedToken)
                      notifyToast('success', 'Đã copy MT5 Bridge Token!')
                    }}
                  >
                    <Copy size={13} />
                    <span>Copy Token</span>
                  </button>
                </div>
              </div>
            )}

            <form onSubmit={handleGenerateMt5Token} style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 10 }}>
              {(user.totp_enabled || user.pin_configured) && (
                <label className="tv-bot-field" style={{ flex: 1, minWidth: 180, marginBottom: 0 }}>
                  <span>Mã PIN hoặc 2FA để tạo / đổi Token</span>
                  <input
                    type="password"
                    required
                    placeholder="Nhập PIN / 2FA 6 số"
                    value={mt5ConfirmCode}
                    onChange={(e) => setMt5ConfirmCode(e.target.value)}
                  />
                </label>
              )}
              <button type="submit" className="tv-bot-primary-btn compact" disabled={mt5Busy}>
                <KeyRound size={14} />
                <span>{mt5Busy ? 'Đang tạo...' : mt5ModalAcct.mt5_bridge?.configured ? '🔄 Đổi Token mới' : '🔑 Tạo Token Cầu nối MT5'}</span>
              </button>
              <button type="button" className="tv-bot-scan-btn" onClick={() => handleDownloadMt5Ea(mt5ModalAcct)}>
                <span>⬇️ Tải file EA Exness (.mq5)</span>
              </button>
              {mt5ModalAcct.mt5_bridge?.configured && (
                <button type="button" className="tv-bot-mini-btn danger" onClick={() => handleRevokeMt5Token(mt5ModalAcct)}>
                  <Trash2 size={13} />
                  <span>Thu hồi</span>
                </button>
              )}
            </form>

            <div className="tv-bot-guide-box">
              <div className="tv-bot-guide-title">📋 4 bước gắn vào Exness MT5 (chạy được cả Exness Demo &amp; Exness LIVE):</div>
              <ol className="tv-bot-guide-list">
                <li>
                  Bấm <strong>🔑 Tạo Token Cầu nối MT5</strong> → copy Token, rồi bấm <strong>⬇️ Tải file EA Exness (.mq5)</strong>.
                </li>
                <li>
                  Mở <strong>Exness MetaTrader 5</strong> → <code>Tools → Options → Expert Advisors</code> → tích bật{' '}
                  <strong>Allow algorithmic trading</strong> và thêm URL{' '}
                  <code>{typeof window !== 'undefined' ? window.location.origin : 'https://stock-chart-c3m6.vercel.app'}</code>{' '}
                  vào mục <strong>Allow WebRequest for listed URL</strong>.
                </li>
                <li>
                  Copy file <code>VNStockPro_Exness_Bridge.mq5</code> vào <code>File → Open Data Folder → MQL5 → Experts</code> → mở trong MetaEditor bấm <strong>F7 (Compile)</strong>.
                </li>
                <li>
                  Kéo EA vào bất kỳ chart nào (VD: <code>XAUUSDm</code>) → dán Token vào ô <code>InpBridgeToken</code> → bật <strong>Algo Trading</strong> xanh! *(Sau khi thấy đèn 🟢 ĐANG KẾT NỐI, đổi chế độ ví sang <code>TESTNET</code> cho Exness Demo hoặc <code>LIVE</code> cho Exness Thật).*
                </li>
              </ol>
            </div>

            <div className="tv-bot-modal-foot">
              <button type="button" className="tv-bot-primary-btn compact" onClick={() => setMt5ModalAcct(null)}>
                Đóng
              </button>
            </div>
          </div>
        </div>
      )}

      {allocModalOpen && (
        <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => !allocBusy && setAllocModalOpen(false))}>
          <div className="tv-bot-modal" style={{ maxWidth: 600 }} onClick={(e) => e.stopPropagation()}>
            <div className="tv-bot-modal-head">
              <h3>⚖️ Tự động Chia vốn Tối ưu · Đồng bộ Số dư thật</h3>
              <button type="button" disabled={allocBusy} onClick={() => setAllocModalOpen(false)}>
                <X size={16} />
              </button>
            </div>

            <div className="tv-bot-guide-box" style={{ marginBottom: 10 }}>
              <div style={{ fontSize: 12.5 }}>
                Bot tự đọc số dư thật từ <strong>Binance Futures</strong> &amp; <strong>Exness MT5</strong> rồi chia theo bộ tỷ trọng tối ưu cố định (lợi nhuận / rủi ro tốt nhất):
                {' '}<strong>30% 🏆 Vàng &amp; Bạc (Exness · x8 · R3.0%)</strong> · <strong>40% 🥈 Crypto Top-50 (Binance · 2 Chiều · x2/x1.5 · L/S 3%)</strong> · <strong>30% 🥉 Cổ phiếu Mỹ Top-120 (Exness · x2 · R3% · Slot2× + Prado Meta + YZ Blend)</strong>. Bot cũng tự nhắc <strong>Telegram</strong> mỗi đầu tháng (ngày 1–3) khi lệch tỷ trọng ≥4%.
              </div>
            </div>

            <div className="tv-bot-form-grid" style={{ marginBottom: 10 }}>
              <label className="tv-bot-field">
                <span>Khu vực ví</span>
                <select
                  value={allocZone}
                  onChange={(e) => {
                    const z = e.target.value
                    setAllocZone(z)
                    runAutoAllocate({ zone: z, mode: allocMode, exness: '', binance: '', total: '', syncFirst: true, apply: false })
                  }}
                >
                  <option value="TEST">🧪 Khu vực TEST / DEMO</option>
                  <option value="LIVE">💰 Khu vực TRADE THẬT (LIVE)</option>
                </select>
              </label>
              <label className="tv-bot-field">
                <span>Cách tính chia vốn</span>
                <select
                  value={allocMode}
                  onChange={(e) => {
                    const m = e.target.value
                    setAllocMode(m)
                    runAutoAllocate({ zone: allocZone, mode: m, syncFirst: false, apply: false })
                  }}
                >
                  <option value="SYNCED_PER_EXCHANGE">🔄 Chia theo số dư đang có trên từng sàn</option>
                  <option value="CUSTOM_TOTAL">🎯 Nhập 1 tổng vốn tự chia chuẩn 30/40/30</option>
                </select>
              </label>
            </div>

            {allocMode === 'SYNCED_PER_EXCHANGE' ? (
              <div className="tv-bot-form-grid" style={{ marginBottom: 10 }}>
                <label className="tv-bot-field">
                  <span>
                    Số dư Exness MT5 (USD){allocPreview?.observed?.exness_synced ? ' ✓ Đã đồng bộ' : ''}
                  </span>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={allocExnessUsd}
                    onChange={(e) => setAllocExnessUsd(e.target.value)}
                    placeholder="VD: 10000"
                  />
                </label>
                <label className="tv-bot-field">
                  <span>
                    Số dư Binance Futures (USDT){allocPreview?.observed?.binance_synced ? ' ✓ Đã đồng bộ' : ''}
                  </span>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={allocBinanceUsd}
                    onChange={(e) => setAllocBinanceUsd(e.target.value)}
                    placeholder="VD: 5000"
                  />
                </label>
              </div>
            ) : (
              <label className="tv-bot-field" style={{ marginBottom: 10 }}>
                <span>Tổng vốn đầu tư (USD · VD: 10000 hoặc 4000)</span>
                <input
                  type="number"
                  min="100"
                  step="any"
                  value={allocTotalUsd}
                  onChange={(e) => setAllocTotalUsd(e.target.value)}
                  placeholder="Nhập tổng USD muốn bot tự chia 30% / 40% / 30%"
                />
              </label>
            )}

            <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
              <button
                type="button"
                className="tv-bot-mini-btn"
                disabled={allocBusy}
                onClick={() => runAutoAllocate({ syncFirst: false, apply: false })}
              >
                <RefreshCw size={13} className={allocBusy ? 'tv-spin' : ''} />
                <span>Tính lại bảng chia</span>
              </button>
              <button
                type="button"
                className="tv-bot-mini-btn"
                disabled={allocBusy}
                onClick={() => runAutoAllocate({ exness: '', binance: '', total: '', syncFirst: true, apply: false })}
              >
                <span>🔄 Đồng bộ số dư thật từ sàn</span>
              </button>
            </div>

            {allocPreview?.plan && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 10 }}>
                {allocPreview.plan.map((item) => (
                  <div
                    key={item.strategy}
                    className="tv-bot-alloc-row"
                  >
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 13 }}>
                        {item.rank} · {item.title}
                      </div>
                      <div className="tv-bot-muted" style={{ fontSize: 11.5 }}>
                        Sàn: {item.exchange === 'BINANCE_FUTURES' ? 'Binance Futures' : 'Exness CFD (MT5)'} ·{' '}
                        {item.exists ? `Đang đặt: ${fmtUsd(item.current_usd)}` : 'Sẽ tự tạo ví mới'}
                      </div>
                    </div>
                    <div style={{ textAlign: 'right' }}>
                      <div className="tv-bot-alloc-amt">
                        {fmtUsd(item.target_usd)}
                      </div>
                      <div className="tv-bot-muted" style={{ fontSize: 11.5 }}>
                        {item.pct_of_total}% tổng vốn
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}

            {allocPreview?.rebalance_advice && (
              <div className="tv-bot-guide-box" style={{ marginBottom: 10, borderColor: 'rgba(245, 158, 11, 0.4)' }}>
                <div className="tv-bot-alloc-advice">
                  💡 <strong>Gợi ý tối đa hóa lợi nhuận:</strong> {allocPreview.rebalance_advice}
                </div>
              </div>
            )}

            {allocZone === 'LIVE' && (user?.totp_enabled || user?.pin_configured) && (
              <label className="tv-bot-field" style={{ marginBottom: 10 }}>
                <span>Mã PIN hoặc 6 số 2FA xác nhận áp dụng khu vực LIVE</span>
                <input
                  type="password"
                  placeholder="Nhập PIN hoặc mã 2FA trước khi bấm Áp dụng"
                  value={allocConfirmCode}
                  onChange={(e) => setAllocConfirmCode(e.target.value)}
                />
              </label>
            )}
            <div className="tv-bot-modal-foot">
              <button type="button" className="tv-bot-ghost-btn" disabled={allocBusy} onClick={() => setAllocModalOpen(false)}>
                Đóng
              </button>
              <button
                type="button"
                className="tv-bot-primary-btn compact"
                disabled={allocBusy || !allocPreview || Number(allocPreview?.effective?.total_usd || 0) <= 0 || (allocZone === 'LIVE' && (user?.totp_enabled || user?.pin_configured) && !allocConfirmCode.trim())}
                onClick={() => runAutoAllocate({ syncFirst: false, apply: true })}
              >
                <span>{allocBusy ? 'Đang áp dụng...' : '✅ Áp dụng chia vốn vào ví ngay'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ================= MODAL: ONE-CLICK V3.1 STANDARD SYNC ================= */}
      {sizingModal && (() => {
        const prof = sizingModal.profile
        const targets = sizingModal.targets || []
        const touchesLive = targets.some((a) => String(a.mode || '').toUpperCase() === 'LIVE')
        return (
          <div className="tv-bot-modal-backdrop" {...makeBackdropCloseProps(() => !sizingBusy && setSizingModal(null))}>
            <form className="tv-bot-modal" onSubmit={handleConfirmSizingProfile} onClick={(e) => e.stopPropagation()}>
              <div className="tv-bot-modal-head">
                <h3>⚡ Đồng bộ {prof.short_label} ({sizingModal.zone})</h3>
                <button type="button" disabled={sizingBusy} onClick={() => setSizingModal(null)}><X size={16} /></button>
              </div>
              <div className="tv-bot-info-banner" style={{ marginBottom: 10 }}>
                <CheckCircle2 size={16} color="#10b981" style={{ flexShrink: 0 }} />
                <span>
                  <strong>{prof.label}</strong><br />
                  {prof.badge}<br />
                  <span style={{ opacity: 0.9 }}>{prof.description}</span>
                </span>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 10 }}>
                {targets.map((a) => {
                  const p = prof.pillars?.[a.strategy]
                  if (!p) return null
                  const sameR = Math.abs(Number(a.risk_per_trade_pct ?? 0) - Number(p.risk_per_trade_pct)) < 0.05
                  const sameL = Math.abs(Number(a.leverage ?? 0) - Number(p.leverage)) < 0.05
                  const sameDd = Math.abs(Number(a.max_dd_pct ?? 0) - Number(p.max_dd_pct)) < 0.05
                  const wantName = isLiveWallet(a) ? p.default_name_live : p.default_name_test
                  const willRename = sizingRenameStd && wantName && String(a.name || '').trim() !== String(wantName).trim()
                  return (
                    <div
                      key={a.id}
                      className="tw-rounded-lg tw-border tw-border-solid tw-border-slate-200 dark:tw-border-slate-700/70 tw-bg-slate-50/80 dark:tw-bg-slate-900/60 tw-px-3 tw-py-2 tw-text-xs"
                    >
                      <div className="tw-font-semibold tw-text-slate-900 dark:tw-text-slate-100 tw-mb-1">
                        {formatAccountTitle(a)} <span className="tw-opacity-70">[{a.mode}]</span>
                        {willRename && (
                          <div className="tw-text-[11px] tw-font-normal tw-text-sky-600 dark:tw-text-sky-400 tw-mt-0.5">
                            Đổi tên → <strong>{wantName}</strong>
                          </div>
                        )}
                      </div>
                      <div className="tw-flex tw-flex-wrap tw-gap-3 tw-tabular-nums tw-text-slate-600 dark:tw-text-slate-300">
                        <span>
                          Risk: <strong>{a.risk_per_trade_pct}%</strong>
                          {!sameR ? <span className="tw-text-emerald-600 dark:tw-text-emerald-400"> → <strong>{p.risk_per_trade_pct}%</strong></span> : ' ✓'}
                        </span>
                        <span>
                          Đòn bẩy: <strong>x{a.leverage}</strong>
                          {!sameL ? <span className="tw-text-emerald-600 dark:tw-text-emerald-400"> → <strong>x{p.leverage}</strong></span> : ' ✓'}
                        </span>
                        <span>
                          Ngắt mạch DD: <strong>-{a.max_dd_pct}%</strong>
                          {!sameDd ? <span className="tw-text-emerald-600 dark:tw-text-emerald-400"> → <strong>-{p.max_dd_pct}%</strong></span> : ' ✓'}
                        </span>
                      </div>
                    </div>
                  )
                })}
              </div>
              <label
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  fontSize: 12.5,
                  marginBottom: 10,
                  cursor: 'pointer',
                  userSelect: 'none',
                }}
              >
                <input
                  type="checkbox"
                  checked={sizingRenameStd}
                  onChange={(e) => setSizingRenameStd(e.target.checked)}
                />
                <span>Đồng thời đổi tên 3 ví gọn đẹp theo tên chuẩn</span>
              </label>
              <div className="tv-bot-guide-box" style={{ marginBottom: 10, fontSize: 12 }}>
                🛡️ Các vị thế đang mở, API Key và Token MT5 EA đều <strong>giữ nguyên 100% an toàn</strong>. Các lệnh mới sẽ tự dùng cấu hình tối ưu ngay từ chu kỳ quét kế tiếp!
              </div>
              {touchesLive && (user.totp_enabled || user.pin_configured) && (
                <label className="tv-bot-field" style={{ marginBottom: 10 }}>
                  <span>Mã PIN hoặc 2FA (bắt buộc khi cập nhật ví LIVE tiền thật)</span>
                  <input
                    type="password"
                    required
                    autoFocus
                    placeholder="Nhập mã PIN hoặc 6 số 2FA"
                    value={sizingConfirmCode}
                    onChange={(e) => setSizingConfirmCode(e.target.value)}
                  />
                </label>
              )}
              <div className="tv-bot-modal-foot">
                <button type="button" className="tv-bot-ghost-btn" disabled={sizingBusy} onClick={() => setSizingModal(null)}>
                  Hủy
                </button>
                <button type="submit" className="tv-bot-primary-btn compact" disabled={sizingBusy}>
                  <span>{sizingBusy ? 'Đang đồng bộ...' : '✅ Đồng bộ Chuẩn Tối ưu ngay'}</span>
                </button>
              </div>
            </form>
          </div>
        )
      })()}
    </div>
  )
}
