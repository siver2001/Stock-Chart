"""
Multi-market data & symbol catalog provider for Global Stocks, ETFs, Futures,
Forex, Crypto (Binance Vision), and Global Indices (Yahoo Finance).
"""

import json
import logging
import re
import time
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

logger = logging.getLogger(__name__)

_HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
}

# Curated multi-market catalog (TradingView-style categories)
GLOBAL_SYMBOLS_CATALOG: List[Dict[str, str]] = [
    # --- CRYPTO (Binance Spot) ---
    {"ticker": "BTCUSDT", "name": "Bitcoin / TetherUS", "shortName": "BTCUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "ETHUSDT", "name": "Ethereum / TetherUS", "shortName": "ETHUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "SOLUSDT", "name": "Solana / TetherUS", "shortName": "SOLUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "BNBUSDT", "name": "BNB / TetherUS", "shortName": "BNBUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "XRPUSDT", "name": "XRP / TetherUS", "shortName": "XRPUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "DOGEUSDT", "name": "Dogecoin / TetherUS", "shortName": "DOGEUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "ADAUSDT", "name": "Cardano / TetherUS", "shortName": "ADAUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "APTUSDT", "name": "Aptos / TetherUS", "shortName": "APTUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "NEARUSDT", "name": "NEAR Protocol / TetherUS", "shortName": "NEARUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "AVAXUSDT", "name": "Avalanche / TetherUS", "shortName": "AVAXUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "LINKUSDT", "name": "Chainlink / TetherUS", "shortName": "LINKUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "SUIUSDT", "name": "Sui / TetherUS", "shortName": "SUIUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "TONUSDT", "name": "Toncoin / TetherUS", "shortName": "TONUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "DOTUSDT", "name": "Polkadot / TetherUS", "shortName": "DOTUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "ATOMUSDT", "name": "Cosmos / TetherUS", "shortName": "ATOMUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "LTCUSDT", "name": "Litecoin / TetherUS", "shortName": "LTCUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "TRXUSDT", "name": "TRON / TetherUS", "shortName": "TRXUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "PEPEUSDT", "name": "Pepe / TetherUS", "shortName": "PEPEUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "SHIBUSDT", "name": "Shiba Inu / TetherUS", "shortName": "SHIBUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "OPUSDT", "name": "Optimism / TetherUS", "shortName": "OPUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "ARBUSDT", "name": "Arbitrum / TetherUS", "shortName": "ARBUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},
    {"ticker": "PEOPLEUSDT", "name": "ConstitutionDAO / TetherUS", "shortName": "PEOPLEUSDT", "exchange": "BINANCE", "market": "crypto", "category": "crypto", "priceCurrency": "USDT", "type": "SPOT CRYPTO", "country": "CRYPTO"},

    # --- GLOBAL STOCKS (US / Asia / Europe) ---
    {"ticker": "AAPL", "name": "Apple Inc.", "shortName": "AAPL", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "NVDA", "name": "NVIDIA Corporation", "shortName": "NVDA", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MSFT", "name": "Microsoft Corporation", "shortName": "MSFT", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "TSLA", "name": "Tesla, Inc.", "shortName": "TSLA", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "GOOGL", "name": "Alphabet Inc. (Google)", "shortName": "GOOGL", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "AMZN", "name": "Amazon.com, Inc.", "shortName": "AMZN", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "META", "name": "Meta Platforms, Inc.", "shortName": "META", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "PYPL", "name": "PayPal Holdings, Inc.", "shortName": "PYPL", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "AMD", "name": "Advanced Micro Devices", "shortName": "AMD", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "NFLX", "name": "Netflix, Inc.", "shortName": "NFLX", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "INTC", "name": "Intel Corporation", "shortName": "INTC", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "AVGO", "name": "Broadcom Inc.", "shortName": "AVGO", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "COIN", "name": "Coinbase Global, Inc.", "shortName": "COIN", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "PLTR", "name": "Palantir Technologies", "shortName": "PLTR", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "ATOM", "name": "Atomera Incorporated", "shortName": "ATOM", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "ASML", "name": "ASML Holding N.V.", "shortName": "ASML", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "EU"},
    {"ticker": "TSM", "name": "Taiwan Semiconductor (TSMC)", "shortName": "TSM", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "TW"},
    {"ticker": "BABA", "name": "Alibaba Group Holding", "shortName": "BABA", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "CN"},
    {"ticker": "BRK-B", "name": "Berkshire Hathaway Inc.", "shortName": "BRK-B", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "JPM", "name": "JPMorgan Chase & Co.", "shortName": "JPM", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "WMT", "name": "Walmart Inc.", "shortName": "WMT", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "KO", "name": "The Coca-Cola Company", "shortName": "KO", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "DIS", "name": "The Walt Disney Company", "shortName": "DIS", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "0700.HK", "name": "Tencent Holdings Limited", "shortName": "0700.HK", "exchange": "HKEX", "market": "stocks", "category": "global_stock", "priceCurrency": "HKD", "type": "STOCK", "country": "HK"},
    {"ticker": "9988.HK", "name": "Alibaba Group (HK)", "shortName": "9988.HK", "exchange": "HKEX", "market": "stocks", "category": "global_stock", "priceCurrency": "HKD", "type": "STOCK", "country": "HK"},
    {"ticker": "7203.T", "name": "Toyota Motor Corporation", "shortName": "7203.T", "exchange": "TSE", "market": "stocks", "category": "global_stock", "priceCurrency": "JPY", "type": "STOCK", "country": "JP"},
    {"ticker": "6758.T", "name": "Sony Group Corporation", "shortName": "6758.T", "exchange": "TSE", "market": "stocks", "category": "global_stock", "priceCurrency": "JPY", "type": "STOCK", "country": "JP"},
    {"ticker": "005930.KS", "name": "Samsung Electronics", "shortName": "005930.KS", "exchange": "KRX", "market": "stocks", "category": "global_stock", "priceCurrency": "KRW", "type": "STOCK", "country": "KR"},
    {"ticker": "SAP.DE", "name": "SAP SE", "shortName": "SAP.DE", "exchange": "XETRA", "market": "stocks", "category": "global_stock", "priceCurrency": "EUR", "type": "STOCK", "country": "DE"},
    {"ticker": "MC.PA", "name": "LVMH Moët Hennessy", "shortName": "MC.PA", "exchange": "EURONEXT", "market": "stocks", "category": "global_stock", "priceCurrency": "EUR", "type": "STOCK", "country": "FR"},

    # --- FOREX (Ngoại hối & Kim loại quý) ---
    {"ticker": "EURUSD", "name": "Euro / US Dollar", "shortName": "EUR/USD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "FX", "providerSymbol": "EURUSD=X"},
    {"ticker": "USDJPY", "name": "US Dollar / Japanese Yen", "shortName": "USD/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "USDJPY=X"},
    {"ticker": "GBPUSD", "name": "British Pound / US Dollar", "shortName": "GBP/USD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "FX", "providerSymbol": "GBPUSD=X"},
    {"ticker": "AUDUSD", "name": "Australian Dollar / US Dollar", "shortName": "AUD/USD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "FX", "providerSymbol": "AUDUSD=X"},
    {"ticker": "USDCHF", "name": "US Dollar / Swiss Franc", "shortName": "USD/CHF", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CHF", "type": "FOREX", "country": "FX", "providerSymbol": "USDCHF=X"},
    {"ticker": "USDCAD", "name": "US Dollar / Canadian Dollar", "shortName": "USD/CAD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CAD", "type": "FOREX", "country": "FX", "providerSymbol": "USDCAD=X"},
    {"ticker": "NZDUSD", "name": "New Zealand Dollar / US Dollar", "shortName": "NZD/USD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "FX", "providerSymbol": "NZDUSD=X"},
    {"ticker": "EURJPY", "name": "Euro / Japanese Yen", "shortName": "EUR/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "EURJPY=X"},
    {"ticker": "GBPJPY", "name": "British Pound / Japanese Yen", "shortName": "GBP/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "GBPJPY=X"},
    {"ticker": "EURGBP", "name": "Euro / British Pound", "shortName": "EUR/GBP", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "GBP", "type": "FOREX", "country": "FX", "providerSymbol": "EURGBP=X"},
    {"ticker": "USDVND", "name": "US Dollar / Vietnamese Dong", "shortName": "USD/VND", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "VND", "type": "FOREX", "country": "FX", "providerSymbol": "USDVND=X"},
    {"ticker": "USDCNY", "name": "US Dollar / Chinese Yuan", "shortName": "USD/CNY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CNY", "type": "FOREX", "country": "FX", "providerSymbol": "USDCNY=X"},
    {"ticker": "USDTRY", "name": "US Dollar / Turkish Lira", "shortName": "USD/TRY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "TRY", "type": "FOREX", "country": "FX", "providerSymbol": "USDTRY=X"},
    {"ticker": "XAUUSD", "name": "Vàng thế giới (Gold / USD)", "shortName": "XAU/USD", "exchange": "COMEX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "GOLD", "providerSymbol": "GC=F"},
    {"ticker": "XAGUSD", "name": "Bạc thế giới (Silver / USD)", "shortName": "XAG/USD", "exchange": "COMEX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "SILVER", "providerSymbol": "SI=F"},

    # --- GLOBAL INDICES (Các chỉ số quốc tế) ---
    {"ticker": "SPX", "name": "S&P 500 Index", "shortName": "SPX", "exchange": "SP", "market": "index", "category": "index", "priceCurrency": "USD", "type": "INDEX", "country": "US", "providerSymbol": "^GSPC"},
    {"ticker": "NDX", "name": "NASDAQ 100 Index", "shortName": "NDX", "exchange": "NASDAQ", "market": "index", "category": "index", "priceCurrency": "USD", "type": "INDEX", "country": "US", "providerSymbol": "^NDX"},
    {"ticker": "DJI", "name": "Dow Jones Industrial Average", "shortName": "DJI", "exchange": "DJ", "market": "index", "category": "index", "priceCurrency": "USD", "type": "INDEX", "country": "US", "providerSymbol": "^DJI"},
    {"ticker": "^VIX", "name": "CBOE Volatility S&P 500 (VIX)", "shortName": "VIX", "exchange": "CBOE", "market": "index", "category": "index", "priceCurrency": "USD", "type": "INDEX CFD", "country": "US", "providerSymbol": "^VIX"},
    {"ticker": "DXY", "name": "US Dollar Currency Index (DXY)", "shortName": "DXY", "exchange": "ICE", "market": "index", "category": "index", "priceCurrency": "USD", "type": "INDEX", "country": "US", "providerSymbol": "DX-Y.NYB"},
    {"ticker": "N225", "name": "Nikkei 225 (Japan)", "shortName": "N225", "exchange": "TSE", "market": "index", "category": "index", "priceCurrency": "JPY", "type": "INDEX", "country": "JP", "providerSymbol": "^N225"},
    {"ticker": "HSI", "name": "Hang Seng Index (Hong Kong)", "shortName": "HSI", "exchange": "HKEX", "market": "index", "category": "index", "priceCurrency": "HKD", "type": "INDEX", "country": "HK", "providerSymbol": "^HSI"},
    {"ticker": "FTSE", "name": "FTSE 100 Index (UK)", "shortName": "FTSE", "exchange": "LSE", "market": "index", "category": "index", "priceCurrency": "GBP", "type": "INDEX", "country": "GB", "providerSymbol": "^FTSE"},
    {"ticker": "DAX", "name": "DAX Performance Index (Germany)", "shortName": "DAX", "exchange": "XETRA", "market": "index", "category": "index", "priceCurrency": "EUR", "type": "INDEX", "country": "DE", "providerSymbol": "^GDAXI"},
    {"ticker": "KOSPI", "name": "KOSPI Composite Index (Korea)", "shortName": "KOSPI", "exchange": "KRX", "market": "index", "category": "index", "priceCurrency": "KRW", "type": "INDEX", "country": "KR", "providerSymbol": "^KS11"},

    # --- FUTURES (Hợp đồng tương lai & Hàng hóa) ---
    {"ticker": "GC=F", "name": "Gold Futures (Vàng kỳ hạn)", "shortName": "GC=F", "exchange": "COMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "GOLD", "providerSymbol": "GC=F"},
    {"ticker": "SI=F", "name": "Silver Futures (Bạc kỳ hạn)", "shortName": "SI=F", "exchange": "COMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "SILVER", "providerSymbol": "SI=F"},
    {"ticker": "CL=F", "name": "Crude Oil WTI Futures (Dầu thô WTI)", "shortName": "CL=F", "exchange": "NYMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "OIL", "providerSymbol": "CL=F"},
    {"ticker": "BZ=F", "name": "Brent Crude Oil Futures (Dầu Brent)", "shortName": "BZ=F", "exchange": "ICE", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "OIL", "providerSymbol": "BZ=F"},
    {"ticker": "NG=F", "name": "Natural Gas Futures (Khí tự nhiên)", "shortName": "NG=F", "exchange": "NYMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "OIL", "providerSymbol": "NG=F"},
    {"ticker": "HG=F", "name": "Copper Futures (Đồng kỳ hạn)", "shortName": "HG=F", "exchange": "COMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "GOLD", "providerSymbol": "HG=F"},
    {"ticker": "ES=F", "name": "E-Mini S&P 500 Futures", "shortName": "ES=F", "exchange": "CME", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "US", "providerSymbol": "ES=F"},
    {"ticker": "NQ=F", "name": "E-Mini Nasdaq 100 Futures", "shortName": "NQ=F", "exchange": "CME", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "US", "providerSymbol": "NQ=F"},

    # --- ETFs / FUNDS (Quỹ ETF) ---
    {"ticker": "SPY", "name": "SPDR S&P 500 ETF Trust", "shortName": "SPY", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "QQQ", "name": "Invesco QQQ Trust (Nasdaq 100)", "shortName": "QQQ", "exchange": "NASDAQ", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "VOO", "name": "Vanguard S&P 500 ETF", "shortName": "VOO", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "GLD", "name": "SPDR Gold Shares ETF", "shortName": "GLD", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "GOLD"},
    {"ticker": "IBIT", "name": "iShares Bitcoin Trust ETF", "shortName": "IBIT", "exchange": "NASDAQ", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "CRYPTO"},
    {"ticker": "NEAR", "name": "iShares Short Duration Bond ETF", "shortName": "NEAR", "exchange": "CBOE", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "E1VFVN30", "name": "Quỹ ETF DCVFMVN30 (VN30)", "shortName": "E1VFVN30", "exchange": "HOSE", "market": "etf", "category": "etf", "priceCurrency": "VND", "type": "FUND ETF", "country": "VN"},
    {"ticker": "FUEVFVND", "name": "Quỹ ETF DCVFMVN Diamond", "shortName": "FUEVFVND", "exchange": "HOSE", "market": "etf", "category": "etf", "priceCurrency": "VND", "type": "FUND ETF", "country": "VN"},
]

GLOBAL_BY_TICKER: Dict[str, Dict[str, str]] = {item["ticker"].upper(): item for item in GLOBAL_SYMBOLS_CATALOG}

_VN_EXPLICIT_TICKERS = {
    "VNINDEX", "VN30", "HNXINDEX", "HNX30", "UPCOMINDEX",
    "E1VFVN30", "FUEVFVND", "FUESSVFL", "FUEKIV30", "FUEMAV30", "FUEDCMID",
}

_FX_CCY_CODES = {
    "USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "CNY", "HKD",
    "SGD", "KRW", "VND", "THB", "TRY", "INR", "MXN", "ZAR", "SEK", "NOK",
}

_YAHOO_SEARCH_CACHE: Dict[str, Tuple[float, List[Dict[str, str]]]] = {}


def _precision_for_price(symbol: str, sample_price: float, route: str) -> int:
    sym = symbol.upper()
    if sym == "USDVND" or sym.startswith("USD/VND"):
        return 0
    if route == "crypto":
        if sample_price < 0.001:
            return 8
        if sample_price < 0.1:
            return 6
        if sample_price < 2:
            return 4
        if sample_price < 50:
            return 3
        return 2
    # Forex pairs
    item = GLOBAL_BY_TICKER.get(sym)
    is_fx = (item and item.get("category") == "forex") or sym.endswith("=X") or "/" in sym
    if is_fx:
        if "XAU" in sym or "XAG" in sym:
            return 2
        if "JPY" in sym or "KRW" in sym or "HUF" in sym:
            return 3
        if "VND" in sym:
            return 0
        return 5 if sample_price < 20 else 4
    if sample_price < 1:
        return 4
    return 2


def classify_symbol(symbol: str, vn_known_tickers: Optional[set] = None) -> Tuple[str, str]:
    """
    Classify any ticker into ('vn' | 'crypto' | 'yahoo', provider_symbol).
    Preserves all 3-char VN tickers (VIX, CSV, FPT, SSI, CEO...) on VNDIRECT/VPS.
    Supports EXCHANGE:SYMBOL (e.g. NYSE:CSV, BINANCE:BTCUSDT, FX:EURUSD).
    """
    raw = str(symbol or "VNINDEX").strip().upper()
    if not raw:
        return "vn", "VNINDEX"

    # Explicit exchange prefix override, e.g. NYSE:CSV, NASDAQ:AAPL, BINANCE:SOLUSDT, FX:EURUSD
    if ":" in raw:
        prefix, base = raw.split(":", 1)
        base = base.strip()
        if prefix in ("HOSE", "HNX", "UPCOM", "VN"):
            return "vn", base
        if prefix in ("BINANCE", "CRYPTO", "BYBIT", "OKX"):
            sym_c = base.replace("/", "").replace("-", "")
            if not sym_c.endswith(("USDT", "USDC", "BUSD", "BTC", "ETH")):
                sym_c = f"{sym_c}USDT"
            return "crypto", sym_c
        if prefix in ("FX", "FOREX", "OANDA"):
            clean_fx = base.replace("/", "")
            if clean_fx == "XAUUSD":
                return "yahoo", "GC=F"
            if clean_fx == "XAGUSD":
                return "yahoo", "SI=F"
            return "yahoo", clean_fx if clean_fx.endswith("=X") else f"{clean_fx}=X"
        return "yahoo", base

    if raw in _VN_EXPLICIT_TICKERS:
        return "vn", raw

    if vn_known_tickers and raw in vn_known_tickers:
        return "vn", raw

    # Catalog match
    item = GLOBAL_BY_TICKER.get(raw)
    if item:
        if item.get("exchange") in ("HOSE", "HNX", "UPCOM"):
            return "vn", raw
        if item.get("category") == "crypto":
            return "crypto", item.get("providerSymbol", raw)
        return "yahoo", item.get("providerSymbol", raw)

    # Slash Forex pair e.g. EUR/USD, USD/TRY, XAU/USD
    if "/" in raw:
        compact = raw.replace("/", "")
        if compact == "XAUUSD":
            return "yahoo", "GC=F"
        if compact == "XAGUSD":
            return "yahoo", "SI=F"
        if compact.endswith(("USDT", "USDC")):
            return "crypto", compact
        return "yahoo", f"{compact}=X"

    # Crypto pairs e.g. BTCUSDT, WIFUSDT, DOGEUSDC
    if len(raw) >= 5 and raw.endswith(("USDT", "USDC", "BUSD")) and raw.isalnum():
        return "crypto", raw

    # 6-char ISO forex pair e.g. EURUSD, USDJPY, USDTRY
    if len(raw) == 6 and raw.isalpha() and raw[:3] in _FX_CCY_CODES and raw[3:] in _FX_CCY_CODES:
        return "yahoo", f"{raw}=X"

    # Yahoo-style symbols with special chars: ^GSPC, GC=F, EURUSD=X, 0700.HK, 7203.T, BRK-B
    if any(ch in raw for ch in ("=", "^", ".", "-")):
        return "yahoo", raw

    # 4+ letter alphanumeric non-VN ticker (e.g. AAPL, NVDA, TSLA, PYPL, UBER, GOOG, COIN)
    if len(raw) >= 4 and raw.isalpha():
        return "yahoo", raw

    # Default: Vietnam stock ticker (typically 3 chars like FPT, SSI, VCB, HPG, CEO, VIX, CSV)
    return "vn", raw


def _parse_interval_parts(interval: str) -> Tuple[str, int]:
    s = str(interval or "1D").strip()
    m = re.match(r"^(\d*)([a-zA-Z]+)$", s)
    if not m:
        return "D", 1
    mult = int(m.group(1)) if m.group(1) else 1
    raw_unit = m.group(2)
    if raw_unit == "M" or raw_unit.lower() == "mo":
        return "M", mult
    low = raw_unit.lower()
    if low.startswith("m"):
        return "m", mult
    if low.startswith("h"):
        return "h", mult
    if low.startswith("w"):
        return "W", mult
    return "D", mult


def fetch_binance_ohlcv(
    symbol: str,
    binance_sym: str,
    interval: str,
    from_ts: int,
    to_ts: int,
    resample_fn: Callable[[pd.DataFrame, str], pd.DataFrame],
) -> Optional[pd.DataFrame]:
    """
    Fetch real-time & historical OHLCV from Binance Vision public REST API
    (falls back to api.binance.com). Supports all 24+ timeframes.
    """
    unit, mult = _parse_interval_parts(interval)
    native_map = {
        ("m", 1): "1m", ("m", 3): "3m", ("m", 5): "5m", ("m", 15): "15m", ("m", 30): "30m",
        ("h", 1): "1h", ("h", 2): "2h", ("h", 4): "4h", ("h", 6): "6h", ("h", 8): "8h", ("h", 12): "12h",
        ("D", 1): "1d", ("D", 3): "3d", ("W", 1): "1w", ("M", 1): "1M",
    }
    b_int = native_map.get((unit, mult))
    needs_resample = False
    resample_rule = None

    if not b_int:
        needs_resample = True
        if unit == "m":
            b_int = "15m" if mult >= 15 and mult % 15 == 0 else ("5m" if mult % 5 == 0 else "1m")
            resample_rule = f"{mult}min"
        elif unit == "h":
            b_int = "1h"
            resample_rule = f"{mult}h"
        elif unit == "D":
            b_int = "1d"
            resample_rule = f"{mult}D"
        elif unit == "W":
            b_int = "1d"
            resample_rule = f"{mult}W"
        else:
            b_int = "1d"
            resample_rule = f"{mult}ME"

    end_ms = int(to_ts) * 1000
    params = f"symbol={urllib.parse.quote(binance_sym)}&interval={b_int}&limit=1000"
    if end_ms > 0:
        params += f"&endTime={end_ms}"

    hosts = ("https://data-api.binance.vision", "https://api.binance.com")
    raw_rows = None
    for host in hosts:
        url = f"{host}/api/v3/klines?{params}"
        try:
            req = urllib.request.Request(url, headers=_HTTP_HEADERS)
            with urllib.request.urlopen(req, timeout=8) as resp:
                parsed = json.loads(resp.read().decode("utf-8"))
            if isinstance(parsed, list) and len(parsed) > 0:
                raw_rows = parsed
                break
        except Exception as e:
            logger.debug(f"Binance klines failed on {host} for {binance_sym}: {e}")

    if not raw_rows:
        return None

    records = []
    for row in raw_rows:
        try:
            records.append({
                "timestamp": int(row[0]),
                "open": float(row[1]),
                "high": float(row[2]),
                "low": float(row[3]),
                "close": float(row[4]),
                "volume": float(row[5]),
            })
        except Exception:
            continue

    if not records:
        return None

    df = pd.DataFrame(records)
    med = float(df["close"].median())
    prec = _precision_for_price(symbol, med, "crypto")
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].round(prec)
    df["volume"] = df["volume"].round(2)

    if needs_resample and resample_rule:
        df = resample_fn(df, resample_rule)

    return df.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)


def fetch_binance_quotes(sym_pairs: List[Tuple[str, str]]) -> Dict[str, dict]:
    """Bulk-fetch live 24h quotes for crypto pairs via Binance Vision."""
    if not sym_pairs:
        return {}
    out: Dict[str, dict] = {}
    b_to_orig = {b_sym: orig for orig, b_sym in sym_pairs}
    b_syms = list(b_to_orig.keys())

    # Batch up to 50 symbols per call
    now_ms = int(time.time() * 1000)
    hosts = ("https://data-api.binance.vision", "https://api.binance.com")
    for i in range(0, len(b_syms), 50):
        chunk = b_syms[i : i + 50]
        encoded = urllib.parse.quote(json.dumps(chunk, separators=(",", ":")))
        items = None
        for host in hosts:
            url = f"{host}/api/v3/ticker/24hr?symbols={encoded}"
            try:
                req = urllib.request.Request(url, headers=_HTTP_HEADERS)
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, list):
                    items = data
                    break
            except Exception as e:
                logger.debug(f"Binance bulk 24hr failed on {host}: {e}")
        if not items:
            # Fallback single fetch per symbol if any unknown ticker caused batch 400
            for b_sym in chunk:
                orig = b_to_orig[b_sym]
                for host in hosts:
                    try:
                        req = urllib.request.Request(f"{host}/api/v3/ticker/24hr?symbol={b_sym}", headers=_HTTP_HEADERS)
                        with urllib.request.urlopen(req, timeout=4) as resp:
                            it = json.loads(resp.read().decode("utf-8"))
                        if isinstance(it, dict) and "lastPrice" in it:
                            items = (items or []) + [it]
                            break
                    except Exception:
                        pass

        for it in (items or []):
            b_sym = str(it.get("symbol", "")).upper()
            orig = b_to_orig.get(b_sym)
            if not orig:
                continue
            try:
                last_c = float(it.get("lastPrice") or 0)
                if last_c <= 0:
                    continue
                open_p = float(it.get("openPrice") or last_c)
                high_p = float(it.get("highPrice") or last_c)
                low_p = float(it.get("lowPrice") or last_c)
                vol = float(it.get("volume") or 0)
                diff = float(it.get("priceChange") or (last_c - open_p))
                pct = float(it.get("priceChangePercent") or 0)
                ref_p = last_c - diff
                prec = _precision_for_price(orig, last_c, "crypto")
                out[orig] = {
                    "symbol": orig,
                    "close": round(last_c, prec),
                    "open": round(open_p, prec),
                    "high": round(high_p, prec),
                    "low": round(low_p, prec),
                    "volume": round(vol, 2),
                    "timestamp": int(it.get("closeTime") or now_ms),
                    "ref_price": round(ref_p, prec),
                    "change": round(diff, prec),
                    "pct_change": round(pct, 2),
                }
            except Exception:
                continue
    return out


def fetch_yahoo_ohlcv(
    symbol: str,
    yahoo_sym: str,
    interval: str,
    from_ts: int,
    to_ts: int,
    resample_fn: Callable[[pd.DataFrame, str], pd.DataFrame],
) -> Optional[pd.DataFrame]:
    """
    Fetch historical & live OHLCV from Yahoo Finance Chart API v8 for
    Global Stocks, ETFs, Forex, Futures, and Global Indices.
    """
    unit, mult = _parse_interval_parts(interval)
    now_ts = int(time.time())
    to_clamped = min(int(to_ts), now_ts)

    # Respect Yahoo Finance max range limits per interval
    needs_resample = False
    resample_rule = None
    if unit == "m":
        if mult == 1:
            y_int, max_days = "1m", 7
        elif mult in (5, 15, 30):
            y_int, max_days = f"{mult}m", 59
        elif mult % 15 == 0:
            y_int, max_days = "15m", 59
            needs_resample, resample_rule = True, f"{mult}min"
        elif mult % 5 == 0:
            y_int, max_days = "5m", 59
            needs_resample, resample_rule = True, f"{mult}min"
        else:
            y_int, max_days = "1m", 7
            needs_resample, resample_rule = True, f"{mult}min"
    elif unit == "h":
        y_int, max_days = "60m", 720
        if mult > 1:
            needs_resample, resample_rule = True, f"{mult}h"
    elif unit == "D":
        y_int, max_days = "1d", 5475
        if mult > 1:
            needs_resample, resample_rule = True, f"{mult}D"
    elif unit == "W":
        y_int, max_days = "1d", 3650
        needs_resample, resample_rule = True, f"{mult}W" if mult > 1 else "W"
    else:
        y_int, max_days = "1d", 5475
        needs_resample, resample_rule = True, f"{mult}ME" if mult > 1 else "ME"

    min_allowed_from = to_clamped - max_days * 86400
    from_clamped = max(int(from_ts), min_allowed_from)
    if from_clamped >= to_clamped:
        from_clamped = max(0, to_clamped - min(max_days, 5) * 86400)

    enc_sym = urllib.parse.quote(yahoo_sym, safe="")
    query = f"interval={y_int}&period1={from_clamped}&period2={to_clamped}&includePrePost=false"

    payload = None
    for host in ("https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"):
        url = f"{host}/v8/finance/chart/{enc_sym}?{query}"
        try:
            req = urllib.request.Request(url, headers=_HTTP_HEADERS)
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            res_list = (data.get("chart") or {}).get("result") or []
            if res_list:
                payload = res_list[0]
                break
        except Exception as e:
            logger.debug(f"Yahoo chart failed on {host} for {yahoo_sym}: {e}")

    if not payload:
        return None

    timestamps = payload.get("timestamp") or []
    quote_list = ((payload.get("indicators") or {}).get("quote") or [])
    if not timestamps or not quote_list:
        return None

    q = quote_list[0]
    opens = q.get("open") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    closes = q.get("close") or []
    vols = q.get("volume") or []

    rows = []
    for i, ts in enumerate(timestamps):
        if i >= len(closes):
            break
        o = opens[i] if i < len(opens) else None
        h = highs[i] if i < len(highs) else None
        l = lows[i] if i < len(lows) else None
        c = closes[i]
        v = vols[i] if i < len(vols) and vols[i] is not None else 0
        if c is None:
            continue
        o = c if o is None else o
        h = max(o, c) if h is None else h
        l = min(o, c) if l is None else l
        rows.append({
            "timestamp": int(ts) * 1000,
            "open": float(o),
            "high": float(h),
            "low": float(l),
            "close": float(c),
            "volume": float(v or 0),
        })

    if not rows:
        return None

    df = pd.DataFrame(rows)
    med = float(df["close"].median())
    prec = _precision_for_price(symbol, med, "yahoo")
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].round(prec)
    df["volume"] = df["volume"].round(0)

    if needs_resample and resample_rule:
        df = resample_fn(df, resample_rule)

    return df.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)


def fetch_yahoo_quote(symbol: str, yahoo_sym: str) -> Optional[dict]:
    """Fetch fast latest quote for a single Yahoo Finance symbol."""
    enc_sym = urllib.parse.quote(yahoo_sym, safe="")
    for host in ("https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"):
        url = f"{host}/v8/finance/chart/{enc_sym}?interval=1d&range=5d"
        try:
            req = urllib.request.Request(url, headers=_HTTP_HEADERS)
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            res_list = (data.get("chart") or {}).get("result") or []
            if not res_list:
                continue
            r0 = res_list[0]
            meta = r0.get("meta") or {}
            price = meta.get("regularMarketPrice")
            if price is None:
                continue
            price = float(price)
            prev_close = meta.get("chartPreviousClose") or meta.get("previousClose") or price
            # Prefer penultimate daily bar close if available for true 1-day change
            quotes = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
            closes = [float(x) for x in (quotes.get("close") or []) if x is not None]
            opens = [float(x) for x in (quotes.get("open") or []) if x is not None]
            highs = [float(x) for x in (quotes.get("high") or []) if x is not None]
            lows = [float(x) for x in (quotes.get("low") or []) if x is not None]
            vols = [float(x) for x in (quotes.get("volume") or []) if x is not None]
            if len(closes) >= 2:
                prev_close = closes[-2]
            else:
                prev_close = float(prev_close)

            open_p = float(opens[-1]) if opens else price
            high_p = float(meta.get("regularMarketDayHigh") or (highs[-1] if highs else price))
            low_p = float(meta.get("regularMarketDayLow") or (lows[-1] if lows else price))
            vol = float(meta.get("regularMarketVolume") or (vols[-1] if vols else 0))
            ts_sec = int(meta.get("regularMarketTime") or time.time())

            diff = price - prev_close
            pct = (diff / prev_close * 100.0) if prev_close != 0 else 0.0
            prec = _precision_for_price(symbol, price, "yahoo")
            return {
                "symbol": symbol,
                "close": round(price, prec),
                "open": round(open_p, prec),
                "high": round(high_p, prec),
                "low": round(low_p, prec),
                "volume": round(vol, 0),
                "timestamp": ts_sec * 1000,
                "ref_price": round(prev_close, prec),
                "change": round(diff, prec),
                "pct_change": round(pct, 2),
            }
        except Exception as e:
            logger.debug(f"Yahoo quote failed on {host} for {yahoo_sym}: {e}")
    return None


def search_yahoo_live(query: str, vn_known_tickers: Optional[set] = None) -> List[Dict[str, str]]:
    """
    Live dynamic symbol search via Yahoo Finance Search API (cached 5 min).
    Lets users find any global stock, ETF, futures, forex, or index ticker.
    """
    q = str(query or "").strip()
    if len(q) < 2:
        return []

    cache_key = q.upper()
    now = time.time()
    cached = _YAHOO_SEARCH_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    url = (
        "https://query1.finance.yahoo.com/v1/finance/search"
        f"?q={urllib.parse.quote(q)}&quotesCount=10&newsCount=0&enableFuzzyQuery=false"
    )
    results: List[Dict[str, str]] = []
    try:
        req = urllib.request.Request(url, headers=_HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for item in (data.get("quotes") or []):
            sym = str(item.get("symbol") or "").strip().upper()
            if not sym:
                continue
            qtype = str(item.get("quoteType") or "EQUITY").upper()
            exch = str(item.get("exchDisp") or item.get("exchange") or "GLOBAL").upper()
            name = str(item.get("longname") or item.get("shortname") or sym).strip()

            if qtype == "EQUITY":
                cat, t_label, mkt = "global_stock", "STOCK", "stocks"
            elif qtype == "ETF" or qtype == "MUTUALFUND":
                cat, t_label, mkt = "etf", "FUND ETF", "etf"
            elif qtype == "FUTURE":
                cat, t_label, mkt = "futures", "FUTURES", "futures"
            elif qtype == "CURRENCY":
                cat, t_label, mkt = "forex", "FOREX", "forex"
            elif qtype == "CRYPTOCURRENCY":
                cat, t_label, mkt = "crypto", "SPOT CRYPTO", "crypto"
            elif qtype == "INDEX":
                cat, t_label, mkt = "index", "INDEX", "index"
            else:
                continue

            # Convert BTC-USD -> BTCUSDT for Binance Spot consistency
            display_ticker = sym
            if qtype == "CRYPTOCURRENCY" and sym.endswith("-USD"):
                display_ticker = f"{sym[:-4]}USDT"
                exch = "BINANCE"
            elif qtype == "CURRENCY" and sym.endswith("=X"):
                display_ticker = sym[:-2]
                exch = "FX"
            elif vn_known_tickers and sym in vn_known_tickers and exch not in ("HOSE", "HNX", "UPCOM", "VNM"):
                # Disambiguate colliding 3-char foreign stock (e.g. NYSE:CSV vs VN CSV)
                clean_exch = exch.split()[0]
                display_ticker = f"{clean_exch}:{sym}"

            results.append({
                "ticker": display_ticker,
                "name": name,
                "shortName": display_ticker,
                "exchange": exch,
                "market": mkt,
                "category": cat,
                "priceCurrency": "USDT" if cat == "crypto" else "USD",
                "type": t_label,
                "country": "CRYPTO" if cat == "crypto" else ("FX" if cat == "forex" else "GLOBAL"),
            })
    except Exception as e:
        logger.debug(f"Yahoo search failed for '{q}': {e}")

    _YAHOO_SEARCH_CACHE[cache_key] = (now + 300, results)
    return results
