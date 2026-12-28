// Shared multi-market metadata, classification, precision, and formatting utilities
// Supports Vietnam Stocks/Indices + Global Stocks, ETFs, Futures, Forex, Crypto, Global Indices

export const VN_INDEX_SYMBOLS = new Set(['VNINDEX', 'VN30', 'HNXINDEX', 'HNX30', 'UPCOMINDEX'])
export const VN_EXPLICIT_SYMBOLS = new Set([
  'VNINDEX', 'VN30', 'HNXINDEX', 'HNX30', 'UPCOMINDEX',
  'E1VFVN30', 'FUEVFVND', 'FUESSVFL', 'FUEKIV30', 'FUEMAV30', 'FUEDCMID',
])

const FX_CCY_CODES = new Set([
  'USD', 'EUR', 'GBP', 'JPY', 'AUD', 'NZD', 'CAD', 'CHF', 'CNY', 'CNH', 'HKD',
  'SGD', 'KRW', 'VND', 'THB', 'TRY', 'INR', 'MXN', 'ZAR', 'SEK', 'NOK',
  'PLN', 'CZK', 'HUF', 'DKK', 'TWD', 'MYR', 'IDR', 'PHP', 'BRL',
])

export const GLOBAL_META_MAP = {
  // Crypto
  BTCUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#f7931a', label: 'BTC', coin: 'btc' },
  ETHUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#627eea', label: 'ETH', coin: 'eth' },
  SOLUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#14f195', text: '#0b0e14', label: 'SOL', coin: 'sol' },
  BNBUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#f3ba2f', text: '#0b0e14', label: 'BNB', coin: 'bnb' },
  XRPUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#23292f', label: 'XRP', coin: 'xrp' },
  DOGEUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#c2a633', label: 'DOGE', coin: 'doge' },
  ADAUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#0033ad', label: 'ADA', coin: 'ada' },
  APTUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#12161c', label: 'APT', coin: 'apt' },
  NEARUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#00c08b', label: 'NEAR', coin: 'near' },
  AVAXUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#e84142', label: 'AVAX', coin: 'avax' },
  LINKUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#2a5ada', label: 'LINK', coin: 'link' },
  SUIUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#4da2ff', label: 'SUI', coin: 'sui' },
  TONUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#0098ea', label: 'TON', coin: 'ton' },
  DOTUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#e6007a', label: 'DOT', coin: 'dot' },
  ATOMUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#2e3148', label: 'ATOM', coin: 'atom' },
  LTCUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#345d9d', label: 'LTC', coin: 'ltc' },
  TRXUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#eb0029', label: 'TRX', coin: 'trx' },
  PEPEUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#3d8f2f', label: 'PEPE', coin: 'pepe' },
  SHIBUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#ffa409', label: 'SHIB', coin: 'shib' },
  OPUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#ff0420', label: 'OP', coin: 'op' },
  ARBUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#28a0f0', label: 'ARB', coin: 'arb' },
  PEOPLEUSDT: { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', bg: '#4b5563', label: 'PPL' },

  // Global Stocks
  AAPL: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#111827', label: 'AAPL' },
  NVDA: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#76b900', label: 'NVDA' },
  MSFT: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#00a4ef', label: 'MSFT' },
  TSLA: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#cc0000', label: 'TSLA' },
  GOOGL: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#4285f4', label: 'G' },
  AMZN: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#ff9900', text: '#111', label: 'AMZN' },
  META: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0668e1', label: 'META' },
  PYPL: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#003087', label: 'PP' },
  AMD: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#ed1c24', label: 'AMD' },
  NFLX: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#e50914', label: 'N' },
  INTC: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0071c5', label: 'INTC' },
  AVGO: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#cc092f', label: 'AVGO' },
  COIN: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0052ff', label: 'COIN' },
  PLTR: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#1f2937', label: 'PLTR' },
  ATOM: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#2563eb', label: 'ATOM' },
  ASML: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0f238c', label: 'ASML' },
  TSM: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#b91c1c', label: 'TSM' },
  BABA: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#ff6a00', label: 'BABA' },
  'BRK-B': { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#1e3a8a', label: 'BRK' },
  JPM: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#111827', label: 'JPM' },
  WMT: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0071ce', label: 'WMT' },
  KO: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#f40009', label: 'KO' },
  DIS: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#113ccf', label: 'DIS' },
  // 1-3 letter & key expanded US Stocks so they never default to VND
  V: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#1a1f71', label: 'V' },
  MA: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#eb001b', label: 'MA' },
  MU: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0077c8', label: 'MU' },
  GS: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#7399c6', label: 'GS' },
  MS: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#002b5c', label: 'MS' },
  HD: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#f96302', label: 'HD' },
  PG: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#003da5', label: 'PG' },
  GE: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#3b73b9', label: 'GE' },
  BA: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0039a6', label: 'BA' },
  DE: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#367c2b', label: 'DE' },
  VZ: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#cd040b', label: 'VZ' },
  T: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#00a8e0', label: 'T' },
  C: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#003b70', label: 'C' },
  F: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#003478', label: 'F' },
  GM: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0170ce', label: 'GM' },
  CRM: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#00a1e0', label: 'CRM' },
  TXN: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#cc0000', label: 'TXN' },
  ARM: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0091bd', label: 'ARM' },
  NOW: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#293e40', label: 'NOW' },
  IBM: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#054ada', label: 'IBM' },
  NET: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#f38020', label: 'NET' },
  APP: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0c70f2', label: 'APP' },
  BAC: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#012169', label: 'BAC' },
  WFC: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#d71e28', label: 'WFC' },
  BLK: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#111827', label: 'BLK' },
  AXP: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#006fcf', label: 'AXP' },
  LLY: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#d52b1e', label: 'LLY' },
  UNH: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#002677', label: 'UNH' },
  JNJ: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#d51900', label: 'JNJ' },
  MRK: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#00857c', label: 'MRK' },
  PFE: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0093d0', label: 'PFE' },
  TMO: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#e31837', label: 'TMO' },
  LOW: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#004990', label: 'LOW' },
  PEP: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#004b93', label: 'PEP' },
  MCD: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#da291c', label: 'MCD' },
  NKE: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#111827', label: 'NKE' },
  XOM: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#fe000c', label: 'XOM' },
  CVX: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0066b2', label: 'CVX' },
  COP: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#e31837', label: 'COP' },
  SLB: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0014dc', label: 'SLB' },
  CAT: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#ffcd11', text: '#111', label: 'CAT' },
  RTX: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#1e293b', label: 'RTX' },
  LMT: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#005baa', label: 'LMT' },
  HON: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#ee3124', label: 'HON' },
  UNP: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#00529b', label: 'UNP' },
  UPS: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#351c15', label: 'UPS' },
  LIN: { exchange: 'NASDAQ', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#005591', label: 'LIN' },
  NEE: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#0073a8', label: 'NEE' },
  NEM: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#1e3a8a', label: 'NEM' },
  FCX: { exchange: 'NYSE', category: 'global_stock', type: 'STOCK', currency: 'USD', bg: '#005596', label: 'FCX' },
  '0700.HK': { exchange: 'HKEX', category: 'global_stock', type: 'STOCK', currency: 'HKD', bg: '#0052d9', label: '700' },
  '9988.HK': { exchange: 'HKEX', category: 'global_stock', type: 'STOCK', currency: 'HKD', bg: '#ff6a00', label: '9988' },
  '7203.T': { exchange: 'TSE', category: 'global_stock', type: 'STOCK', currency: 'JPY', bg: '#eb0a1e', label: 'TYT' },
  '6758.T': { exchange: 'TSE', category: 'global_stock', type: 'STOCK', currency: 'JPY', bg: '#1f2937', label: 'SONY' },
  '005930.KS': { exchange: 'KRX', category: 'global_stock', type: 'STOCK', currency: 'KRW', bg: '#1428a0', label: 'SMS' },
  'SAP.DE': { exchange: 'XETRA', category: 'global_stock', type: 'STOCK', currency: 'EUR', bg: '#008fd3', label: 'SAP' },
  'MC.PA': { exchange: 'EURONEXT', category: 'global_stock', type: 'STOCK', currency: 'EUR', bg: '#1e293b', label: 'LVMH' },

  // Forex
  EURUSD: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'USD', bg: '#1d4ed8', label: 'EU' },
  USDJPY: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'JPY', bg: '#dc2626', label: 'JP' },
  GBPUSD: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'USD', bg: '#1e3a8a', label: 'GB' },
  AUDUSD: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'USD', bg: '#0284c7', label: 'AU' },
  USDCHF: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'CHF', bg: '#b91c1c', label: 'CH' },
  USDCAD: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'CAD', bg: '#dc2626', label: 'CA' },
  NZDUSD: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'USD', bg: '#0f172a', label: 'NZ' },
  EURJPY: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'JPY', bg: '#2563eb', label: 'EJ' },
  GBPJPY: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'JPY', bg: '#4f46e5', label: 'GJ' },
  EURGBP: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'GBP', bg: '#1d4ed8', label: 'EG' },
  USDVND: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'VND', bg: '#da251d', label: 'VN' },
  USDCNY: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'CNY', bg: '#de2910', label: 'CN' },
  USDTRY: { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'TRY', bg: '#e30a17', label: 'TR' },
  XAUUSD: { exchange: 'COMEX', category: 'forex', type: 'FOREX', currency: 'USD', bg: '#d97706', label: 'Au' },
  XAGUSD: { exchange: 'COMEX', category: 'forex', type: 'FOREX', currency: 'USD', bg: '#64748b', label: 'Ag' },

  // Global Indices
  SPX: { exchange: 'SP', category: 'index', type: 'INDEX', currency: 'USD', bg: '#dc2626', label: '500' },
  NDX: { exchange: 'NASDAQ', category: 'index', type: 'INDEX', currency: 'USD', bg: '#0284c7', label: '100' },
  DJI: { exchange: 'DJ', category: 'index', type: 'INDEX', currency: 'USD', bg: '#1d4ed8', label: 'DJI' },
  '^VIX': { exchange: 'CBOE', category: 'index', type: 'INDEX CFD', currency: 'USD', bg: '#16a34a', label: 'VIX' },
  DXY: { exchange: 'ICE', category: 'index', type: 'INDEX', currency: 'USD', bg: '#059669', label: 'DXY' },
  N225: { exchange: 'TSE', category: 'index', type: 'INDEX', currency: 'JPY', bg: '#dc2626', label: '225' },
  HSI: { exchange: 'HKEX', category: 'index', type: 'INDEX', currency: 'HKD', bg: '#b91c1c', label: 'HSI' },
  FTSE: { exchange: 'LSE', category: 'index', type: 'INDEX', currency: 'GBP', bg: '#1e3a8a', label: 'UK' },
  DAX: { exchange: 'XETRA', category: 'index', type: 'INDEX', currency: 'EUR', bg: '#ca8a04', label: 'DAX' },
  KOSPI: { exchange: 'KRX', category: 'index', type: 'INDEX', currency: 'KRW', bg: '#2563eb', label: 'KR' },

  // Futures
  'GC=F': { exchange: 'COMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#d97706', label: 'Au' },
  'SI=F': { exchange: 'COMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#64748b', label: 'Ag' },
  'CL=F': { exchange: 'NYMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#1e293b', label: 'WTI' },
  'BZ=F': { exchange: 'ICE', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#334155', label: 'OIL' },
  'NG=F': { exchange: 'NYMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#0284c7', label: 'GAS' },
  'HG=F': { exchange: 'COMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#b45309', label: 'Cu' },
  'ES=F': { exchange: 'CME', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#2563eb', label: 'ES' },
  'NQ=F': { exchange: 'CME', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#0284c7', label: 'NQ' },
  'YM=F': { exchange: 'CBOT', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#1d4ed8', label: 'YM' },
  'RTY=F': { exchange: 'CME', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#4f46e5', label: 'RTY' },
  'PL=F': { exchange: 'NYMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#64748b', label: 'Pt' },
  'PA=F': { exchange: 'NYMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#475569', label: 'Pd' },
  'RB=F': { exchange: 'NYMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#ea580c', label: 'RB' },
  'HO=F': { exchange: 'NYMEX', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#9a3412', label: 'HO' },
  'ZC=F': { exchange: 'CBOT', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#ca8a04', label: 'CORN' },
  'ZW=F': { exchange: 'CBOT', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#a16207', label: 'WHT' },
  'ZS=F': { exchange: 'CBOT', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#65a30d', label: 'SOY' },
  'KC=F': { exchange: 'ICE', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#78350f', label: 'COF' },
  'SB=F': { exchange: 'ICE', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#0284c7', label: 'SUG' },
  'CC=F': { exchange: 'ICE', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#7c2d12', label: 'COC' },
  'CT=F': { exchange: 'ICE', category: 'futures', type: 'FUTURES', currency: 'USD', bg: '#475569', label: 'COT' },

  // ETFs
  SPY: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#059669', label: 'SPY' },
  QQQ: { exchange: 'NASDAQ', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#0284c7', label: 'QQQ' },
  VOO: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#991b1b', label: 'VOO' },
  IWM: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#1d4ed8', label: 'IWM' },
  DIA: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#1e3a8a', label: 'DIA' },
  GLD: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#d97706', label: 'GLD' },
  SLV: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#64748b', label: 'SLV' },
  TLT: { exchange: 'NASDAQ', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#0f766e', label: 'TLT' },
  SMH: { exchange: 'NASDAQ', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#7c3aed', label: 'SMH' },
  XLF: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#0369a1', label: 'XLF' },
  XLK: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#2563eb', label: 'XLK' },
  XLE: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#b45309', label: 'XLE' },
  XLV: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#0d9488', label: 'XLV' },
  ARKK: { exchange: 'NYSE ARCA', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#4f46e5', label: 'ARKK' },
  IBIT: { exchange: 'NASDAQ', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#f7931a', label: 'IBIT' },
  NEAR: { exchange: 'CBOE', category: 'etf', type: 'FUND ETF', currency: 'USD', bg: '#0284c7', label: 'i' },
}

export function isCryptoSymbol(symbol = '') {
  const s = String(symbol || '').trim().toUpperCase()
  if (!s) return false
  if (
    s.startsWith('BINANCE:') ||
    s.startsWith('BINANCEF:') ||
    s.startsWith('BINANCE_FUTURES:') ||
    s.startsWith('BINANCEPERP:') ||
    s.startsWith('CRYPTO:') ||
    s.startsWith('COINBASE:') ||
    s.startsWith('CB:') ||
    s.startsWith('BYBIT:') ||
    s.startsWith('OKX:')
  ) return true
  if (GLOBAL_META_MAP[s]?.category === 'crypto') return true
  return s.length >= 5 && (s.endsWith('USDT') || s.endsWith('USDC') || s.endsWith('BUSD')) && /^[A-Z0-9]+$/.test(s)
}

export function isForexSymbol(symbol = '') {
  const s = String(symbol || '').trim().toUpperCase()
  if (!s) return false
  if (s.startsWith('FX:') || s.startsWith('FOREX:') || s.endsWith('=X')) return true
  if (s.startsWith('EXNESS:')) {
    const base = s.slice(7).replace('/', '')
    if (base.startsWith('XAU') || base.startsWith('XAG')) return true
    if (base.length === 6 && FX_CCY_CODES.has(base.slice(0, 3)) && FX_CCY_CODES.has(base.slice(3))) return true
    return false
  }
  if (GLOBAL_META_MAP[s]?.category === 'forex') return true
  const clean = s.replace('/', '')
  if (clean.length === 6 && FX_CCY_CODES.has(clean.slice(0, 3)) && FX_CCY_CODES.has(clean.slice(3))) return true
  return false
}

export function isGlobalSymbol(symbol = '') {
  const s = String(symbol || '').trim().toUpperCase()
  if (!s || VN_EXPLICIT_SYMBOLS.has(s)) return false
  if (s.startsWith('HOSE:') || s.startsWith('HNX:') || s.startsWith('UPCOM:') || s.startsWith('VN:')) return false
  if (s.includes(':')) return true
  if (GLOBAL_META_MAP[s]) return true
  if (isCryptoSymbol(s) || isForexSymbol(s)) return true
  if (/[=^./-]/.test(s)) return true
  if (s.length >= 4 && /^[A-Z]+$/.test(s)) return true
  return false
}

export function getSymbolMeta(symbol = '') {
  const s = String(symbol || '').trim().toUpperCase()
  if (!s) return { exchange: 'HOSE', category: 'vn_stock', type: 'STOCK', currency: 'VND' }
  if (VN_INDEX_SYMBOLS.has(s)) {
    const ex = s.startsWith('HNX') ? 'HNX' : s.startsWith('UPCOM') ? 'UPCOM' : 'HOSE'
    return { exchange: ex, category: 'index', type: 'INDEX', currency: 'VND' }
  }
  if (GLOBAL_META_MAP[s]) return GLOBAL_META_MAP[s]
  if (s.includes(':')) {
    const [ex, base] = s.split(':', 2)
    const isCbUsd = ex === 'COINBASE' && !base.includes('USDT')
    return {
      exchange: ex,
      category: isCryptoSymbol(s) ? 'crypto' : isForexSymbol(s) ? 'forex' : 'global_stock',
      type: isCryptoSymbol(s) ? 'SPOT CRYPTO' : isForexSymbol(s) ? 'FOREX' : 'STOCK',
      currency: isCbUsd ? 'USD' : (isCryptoSymbol(s) ? 'USDT' : 'USD'),
      label: base.slice(0, 4),
    }
  }
  if (isCryptoSymbol(s)) {
    const base = s.replace(/(USDT|USDC|BUSD)$/, '')
    return { exchange: 'BINANCE', category: 'crypto', type: 'SPOT CRYPTO', currency: 'USDT', coin: base.toLowerCase(), label: base.slice(0, 4), bg: '#f3ba2f', text: '#0b0e14' }
  }
  if (isForexSymbol(s)) {
    return { exchange: 'FX', category: 'forex', type: 'FOREX', currency: 'USD', label: s.slice(0, 2), bg: '#1d4ed8' }
  }
  if (s.endsWith('=F')) {
    return { exchange: 'FUTURES', category: 'futures', type: 'FUTURES', currency: 'USD', label: s.slice(0, 2), bg: '#d97706' }
  }
  if (s.startsWith('^')) {
    return { exchange: 'INDEX', category: 'index', type: 'INDEX', currency: 'USD', label: s.slice(1, 4), bg: '#16a34a' }
  }
  if (isGlobalSymbol(s)) {
    return { exchange: 'GLOBAL', category: 'global_stock', type: 'STOCK', currency: 'USD', label: s.slice(0, 4), bg: '#2563eb' }
  }
  return { exchange: 'HOSE', category: 'vn_stock', type: 'STOCK', currency: 'VND' }
}

export function getPricePrecision(symbol = '', samplePrice = null) {
  const s = String(symbol || '').trim().toUpperCase()
  const p = Number(samplePrice)
  const hasPrice = Number.isFinite(p) && p > 0

  if (s === 'USDVND' || s === 'USD/VND') return 0
  if (VN_INDEX_SYMBOLS.has(s)) return 2
  if (!isGlobalSymbol(s)) return 0

  if (isCryptoSymbol(s)) {
    if (!hasPrice) return 2
    if (p < 0.001) return 6
    if (p < 1) return 4
    if (p < 50) return 3
    return 2
  }
  if (isForexSymbol(s)) {
    if (s.includes('XAU') || s.includes('XAG')) return 2
    if (s.includes('JPY') || s.includes('KRW')) return 3
    if (s.includes('VND')) return 0
    return hasPrice && p < 20 ? 4 : 4
  }
  if (hasPrice && p < 1) return 4
  return 2
}

export function formatMarketPrice(val, symbol = '') {
  if (val == null || Number.isNaN(Number(val))) return '--'
  const num = Number(val)
  const prec = getPricePrecision(symbol, Math.abs(num))
  if (!isGlobalSymbol(symbol)) {
    return num.toLocaleString('vi-VN', {
      minimumFractionDigits: prec,
      maximumFractionDigits: prec,
    })
  }
  return num.toLocaleString('en-US', {
    minimumFractionDigits: prec,
    maximumFractionDigits: prec,
  })
}

export const WATCHLIST_MARKET_FILTERS = [
  { id: 'ALL', label: 'Tất cả', fullLabel: 'Tất cả thị trường', shortLabel: 'Tất cả', badge: 'ALL', alwaysShow: true },
  { id: 'VN', label: 'Việt Nam', fullLabel: 'Chứng khoán Việt Nam', shortLabel: 'VN', badge: 'VN', alwaysShow: true },
  { id: 'US', label: 'Mỹ (US)', fullLabel: 'Cổ phiếu Mỹ (US)', shortLabel: 'US', badge: 'US', alwaysShow: true },
  { id: 'INTL', label: 'Quốc tế', fullLabel: 'Quốc tế (EU / Châu Á)', shortLabel: 'QT', badge: 'QT', alwaysShow: false },
  { id: 'FOREX', label: 'Forex', fullLabel: 'Ngoại hối (Forex)', shortLabel: 'FX', badge: 'FX', alwaysShow: true },
  { id: 'CRYPTO', label: 'Crypto', fullLabel: 'Tiền điện tử (Crypto)', shortLabel: 'Coin', badge: 'COIN', alwaysShow: true },
  { id: 'INDEX', label: 'Chỉ số', fullLabel: 'Chỉ số thị trường', shortLabel: 'IDX', badge: 'IDX', alwaysShow: true },
  { id: 'FUTURES', label: 'Tương lai', fullLabel: 'Hợp đồng tương lai', shortLabel: 'FUT', badge: 'FUT', alwaysShow: false },
]

export function getSymbolMarketGroup(symbol = '') {
  const s = String(symbol || '').trim().toUpperCase()
  if (!s) return 'VN'
  if (VN_INDEX_SYMBOLS.has(s)) return 'INDEX'
  if (isCryptoSymbol(s)) return 'CRYPTO'
  if (isForexSymbol(s)) return 'FOREX'

  const meta = getSymbolMeta(s)
  if (meta.category === 'index') return 'INDEX'
  if (meta.category === 'futures') return 'FUTURES'
  if (meta.category === 'crypto') return 'CRYPTO'
  if (meta.category === 'forex') return 'FOREX'

  if (!isGlobalSymbol(s)) return 'VN'

  // International non-US markets by suffix or exchange
  if (
    s.endsWith('.HK') ||
    s.endsWith('.T') ||
    s.endsWith('.KS') ||
    s.endsWith('.KQ') ||
    s.endsWith('.DE') ||
    s.endsWith('.PA') ||
    s.endsWith('.L') ||
    s.endsWith('.SS') ||
    s.endsWith('.SZ') ||
    ['HKEX', 'TSE', 'KRX', 'XETRA', 'EURONEXT', 'LSE'].includes(meta.exchange) ||
    ['TSM', 'BABA', 'ASML'].includes(s)
  ) {
    return 'INTL'
  }
  return 'US'
}

export function getSymbolCountryTag(symbol = '') {
  const s = String(symbol || '').trim().toUpperCase()
  if (!s) return { code: 'VN', title: 'Chứng khoán Việt Nam' }
  if (VN_INDEX_SYMBOLS.has(s)) return { code: 'VN', title: 'Chỉ số Việt Nam' }
  if (isCryptoSymbol(s)) {
    const [pref, rawBase] = s.includes(':') ? s.split(':', 2) : ['BINANCE', s]
    const exMap = {
      BINANCE: { code: 'BN', title: 'Crypto (Binance Spot)' },
      CRYPTO: { code: 'BN', title: 'Crypto (Binance Spot)' },
      BINANCEF: { code: 'BF', title: 'Crypto Perpetual (Binance Futures)' },
      BINANCE_FUTURES: { code: 'BF', title: 'Crypto Perpetual (Binance Futures)' },
      COINBASE: { code: 'CB', title: 'Crypto (Coinbase Exchange)' },
      CB: { code: 'CB', title: 'Crypto (Coinbase Exchange)' },
      BYBIT: { code: 'BB', title: 'Crypto (Bybit Spot)' },
      OKX: { code: 'OK', title: 'Crypto (OKX Spot)' },
    }
    return exMap[pref] || { code: 'COIN', title: `Crypto (${rawBase ? pref : 'Binance'})` }
  }
  if (s.startsWith('EXNESS:')) return { code: 'EX', title: 'Exness MT5 CFD' }
  if (isForexSymbol(s)) return { code: 'FX', title: 'Ngoại hối (Forex)' }
  if (s.endsWith('=F')) return { code: 'FUT', title: 'Hợp đồng tương lai / Hàng hóa' }
  if (s.endsWith('.T')) return { code: 'JP', title: 'Chứng khoán Nhật Bản (TSE)' }
  if (s.endsWith('.KS') || s.endsWith('.KQ')) return { code: 'KR', title: 'Chứng khoán Hàn Quốc (KRX)' }
  if (s.endsWith('.HK')) return { code: 'HK', title: 'Chứng khoán Hồng Kông (HKEX)' }
  if (s.endsWith('.DE')) return { code: 'DE', title: 'Chứng khoán Đức (XETRA)' }
  if (s.endsWith('.PA')) return { code: 'FR', title: 'Chứng khoán Pháp (EURONEXT)' }
  if (s.endsWith('.L')) return { code: 'UK', title: 'Chứng khoán Anh (LSE)' }
  if (s === 'TSM') return { code: 'TW', title: 'Đài Loan (NYSE ADR)' }
  if (s === 'BABA') return { code: 'CN', title: 'Trung Quốc (NYSE ADR)' }
  if (s === 'ASML') return { code: 'EU', title: 'Hà Lan / Châu Âu (NASDAQ)' }

  const meta = getSymbolMeta(s)
  if (meta.category === 'index') return { code: 'IDX', title: `Chỉ số ${meta.exchange}` }
  if (meta.category === 'futures') return { code: 'FUT', title: `Hợp đồng tương lai ${meta.exchange}` }
  if (!isGlobalSymbol(s)) return { code: 'VN', title: 'Chứng khoán Việt Nam' }
  return { code: 'US', title: `Chứng khoán Mỹ (${meta.exchange})` }
}
