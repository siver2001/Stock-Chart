"""
Multi-market data & symbol catalog provider for Global Stocks, ETFs, Futures,
Forex, Crypto (Binance Vision), and Global Indices (Yahoo Finance).
"""

import json
import logging
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

from http_pool import http_get_json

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
    # Expanded S&P 100 & Nasdaq 100 US Stocks
    {"ticker": "ORCL", "name": "Oracle Corporation", "shortName": "ORCL", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "CRM", "name": "Salesforce, Inc.", "shortName": "CRM", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "ADBE", "name": "Adobe Inc.", "shortName": "ADBE", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "QCOM", "name": "Qualcomm Incorporated", "shortName": "QCOM", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "TXN", "name": "Texas Instruments", "shortName": "TXN", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "AMAT", "name": "Applied Materials, Inc.", "shortName": "AMAT", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "LRCX", "name": "Lam Research Corporation", "shortName": "LRCX", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "KLAC", "name": "KLA Corporation", "shortName": "KLAC", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MU", "name": "Micron Technology, Inc.", "shortName": "MU", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "ARM", "name": "Arm Holdings plc", "shortName": "ARM", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "SMCI", "name": "Super Micro Computer", "shortName": "SMCI", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "NOW", "name": "ServiceNow, Inc.", "shortName": "NOW", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "INTU", "name": "Intuit Inc.", "shortName": "INTU", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "PANW", "name": "Palo Alto Networks", "shortName": "PANW", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "CRWD", "name": "CrowdStrike Holdings", "shortName": "CRWD", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "SNPS", "name": "Synopsys, Inc.", "shortName": "SNPS", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "CDNS", "name": "Cadence Design Systems", "shortName": "CDNS", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "CSCO", "name": "Cisco Systems, Inc.", "shortName": "CSCO", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "IBM", "name": "International Business Machines", "shortName": "IBM", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "UBER", "name": "Uber Technologies, Inc.", "shortName": "UBER", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "ABNB", "name": "Airbnb, Inc.", "shortName": "ABNB", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "SHOP", "name": "Shopify Inc.", "shortName": "SHOP", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "SNOW", "name": "Snowflake Inc.", "shortName": "SNOW", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "NET", "name": "Cloudflare, Inc.", "shortName": "NET", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "DDOG", "name": "Datadog, Inc.", "shortName": "DDOG", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MSTR", "name": "Strategy (MicroStrategy)", "shortName": "MSTR", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "HOOD", "name": "Robinhood Markets, Inc.", "shortName": "HOOD", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "SPOT", "name": "Spotify Technology", "shortName": "SPOT", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "APP", "name": "AppLovin Corporation", "shortName": "APP", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "ANET", "name": "Arista Networks, Inc.", "shortName": "ANET", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MRVL", "name": "Marvell Technology", "shortName": "MRVL", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "BKNG", "name": "Booking Holdings Inc.", "shortName": "BKNG", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MELI", "name": "MercadoLibre, Inc.", "shortName": "MELI", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "TMUS", "name": "T-Mobile US, Inc.", "shortName": "TMUS", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "V", "name": "Visa Inc.", "shortName": "V", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MA", "name": "Mastercard Incorporated", "shortName": "MA", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "BAC", "name": "Bank of America Corp.", "shortName": "BAC", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "WFC", "name": "Wells Fargo & Company", "shortName": "WFC", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "GS", "name": "Goldman Sachs Group", "shortName": "GS", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MS", "name": "Morgan Stanley", "shortName": "MS", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "BLK", "name": "BlackRock, Inc.", "shortName": "BLK", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "SCHW", "name": "Charles Schwab Corp.", "shortName": "SCHW", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "AXP", "name": "American Express Company", "shortName": "AXP", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "C", "name": "Citigroup Inc.", "shortName": "C", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "LLY", "name": "Eli Lilly and Company", "shortName": "LLY", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "UNH", "name": "UnitedHealth Group", "shortName": "UNH", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "JNJ", "name": "Johnson & Johnson", "shortName": "JNJ", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "ABBV", "name": "AbbVie Inc.", "shortName": "ABBV", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MRK", "name": "Merck & Co., Inc.", "shortName": "MRK", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "PFE", "name": "Pfizer Inc.", "shortName": "PFE", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "TMO", "name": "Thermo Fisher Scientific", "shortName": "TMO", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "ISRG", "name": "Intuitive Surgical, Inc.", "shortName": "ISRG", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "AMGN", "name": "Amgen Inc.", "shortName": "AMGN", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "GILD", "name": "Gilead Sciences, Inc.", "shortName": "GILD", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "COST", "name": "Costco Wholesale Corp.", "shortName": "COST", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "HD", "name": "The Home Depot, Inc.", "shortName": "HD", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "LOW", "name": "Lowe's Companies, Inc.", "shortName": "LOW", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "PG", "name": "Procter & Gamble Co.", "shortName": "PG", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "PEP", "name": "PepsiCo, Inc.", "shortName": "PEP", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "MCD", "name": "McDonald's Corporation", "shortName": "MCD", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "NKE", "name": "NIKE, Inc.", "shortName": "NKE", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "SBUX", "name": "Starbucks Corporation", "shortName": "SBUX", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "XOM", "name": "Exxon Mobil Corporation", "shortName": "XOM", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "CVX", "name": "Chevron Corporation", "shortName": "CVX", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "COP", "name": "ConocoPhillips", "shortName": "COP", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "SLB", "name": "SLB (Schlumberger)", "shortName": "SLB", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "GE", "name": "GE Aerospace", "shortName": "GE", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "CAT", "name": "Caterpillar Inc.", "shortName": "CAT", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "BA", "name": "The Boeing Company", "shortName": "BA", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "RTX", "name": "RTX Corporation", "shortName": "RTX", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "LMT", "name": "Lockheed Martin Corp.", "shortName": "LMT", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "HON", "name": "Honeywell International", "shortName": "HON", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "UNP", "name": "Union Pacific Corp.", "shortName": "UNP", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "UPS", "name": "United Parcel Service", "shortName": "UPS", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "DE", "name": "Deere & Company", "shortName": "DE", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "LIN", "name": "Linde plc", "shortName": "LIN", "exchange": "NASDAQ", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "NEE", "name": "NextEra Energy, Inc.", "shortName": "NEE", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "NEM", "name": "Newmont Corporation", "shortName": "NEM", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "FCX", "name": "Freeport-McMoRan Inc.", "shortName": "FCX", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "VZ", "name": "Verizon Communications", "shortName": "VZ", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "T", "name": "AT&T Inc.", "shortName": "T", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "GM", "name": "General Motors Company", "shortName": "GM", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "F", "name": "Ford Motor Company", "shortName": "F", "exchange": "NYSE", "market": "stocks", "category": "global_stock", "priceCurrency": "USD", "type": "STOCK", "country": "US"},
    {"ticker": "0700.HK", "name": "Tencent Holdings Limited", "shortName": "0700.HK", "exchange": "HKEX", "market": "stocks", "category": "global_stock", "priceCurrency": "HKD", "type": "STOCK", "country": "HK"},
    {"ticker": "9988.HK", "name": "Alibaba Group (HK)", "shortName": "9988.HK", "exchange": "HKEX", "market": "stocks", "category": "global_stock", "priceCurrency": "HKD", "type": "STOCK", "country": "HK"},
    {"ticker": "7203.T", "name": "Toyota Motor Corporation", "shortName": "7203.T", "exchange": "TSE", "market": "stocks", "category": "global_stock", "priceCurrency": "JPY", "type": "STOCK", "country": "JP"},
    {"ticker": "6758.T", "name": "Sony Group Corporation", "shortName": "6758.T", "exchange": "TSE", "market": "stocks", "category": "global_stock", "priceCurrency": "JPY", "type": "STOCK", "country": "JP"},
    {"ticker": "005930.KS", "name": "Samsung Electronics", "shortName": "005930.KS", "exchange": "KRX", "market": "stocks", "category": "global_stock", "priceCurrency": "KRW", "type": "STOCK", "country": "KR"},
    {"ticker": "SAP.DE", "name": "SAP SE", "shortName": "SAP.DE", "exchange": "XETRA", "market": "stocks", "category": "global_stock", "priceCurrency": "EUR", "type": "STOCK", "country": "DE"},
    {"ticker": "MC.PA", "name": "LVMH Moët Hennessy", "shortName": "MC.PA", "exchange": "EURONEXT", "market": "stocks", "category": "global_stock", "priceCurrency": "EUR", "type": "STOCK", "country": "FR"},

    # --- FOREX (45 cặp: 7 Majors + 21 Crosses G8 + 15 Exotics & Châu Á + Kim loại quý) ---
    # 7 Majors
    {"ticker": "EURUSD", "name": "Euro / US Dollar", "shortName": "EUR/USD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "FX", "providerSymbol": "EURUSD=X"},
    {"ticker": "GBPUSD", "name": "British Pound / US Dollar", "shortName": "GBP/USD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "FX", "providerSymbol": "GBPUSD=X"},
    {"ticker": "USDJPY", "name": "US Dollar / Japanese Yen", "shortName": "USD/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "USDJPY=X"},
    {"ticker": "AUDUSD", "name": "Australian Dollar / US Dollar", "shortName": "AUD/USD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "FX", "providerSymbol": "AUDUSD=X"},
    {"ticker": "NZDUSD", "name": "New Zealand Dollar / US Dollar", "shortName": "NZD/USD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "USD", "type": "FOREX", "country": "FX", "providerSymbol": "NZDUSD=X"},
    {"ticker": "USDCAD", "name": "US Dollar / Canadian Dollar", "shortName": "USD/CAD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CAD", "type": "FOREX", "country": "FX", "providerSymbol": "USDCAD=X"},
    {"ticker": "USDCHF", "name": "US Dollar / Swiss Franc", "shortName": "USD/CHF", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CHF", "type": "FOREX", "country": "FX", "providerSymbol": "USDCHF=X"},
    # 21 Minors / Crosses (complete G8 matrix)
    {"ticker": "EURGBP", "name": "Euro / British Pound", "shortName": "EUR/GBP", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "GBP", "type": "FOREX", "country": "FX", "providerSymbol": "EURGBP=X"},
    {"ticker": "EURJPY", "name": "Euro / Japanese Yen", "shortName": "EUR/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "EURJPY=X"},
    {"ticker": "EURAUD", "name": "Euro / Australian Dollar", "shortName": "EUR/AUD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "AUD", "type": "FOREX", "country": "FX", "providerSymbol": "EURAUD=X"},
    {"ticker": "EURNZD", "name": "Euro / New Zealand Dollar", "shortName": "EUR/NZD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "NZD", "type": "FOREX", "country": "FX", "providerSymbol": "EURNZD=X"},
    {"ticker": "EURCAD", "name": "Euro / Canadian Dollar", "shortName": "EUR/CAD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CAD", "type": "FOREX", "country": "FX", "providerSymbol": "EURCAD=X"},
    {"ticker": "EURCHF", "name": "Euro / Swiss Franc", "shortName": "EUR/CHF", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CHF", "type": "FOREX", "country": "FX", "providerSymbol": "EURCHF=X"},
    {"ticker": "GBPJPY", "name": "British Pound / Japanese Yen", "shortName": "GBP/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "GBPJPY=X"},
    {"ticker": "GBPAUD", "name": "British Pound / Australian Dollar", "shortName": "GBP/AUD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "AUD", "type": "FOREX", "country": "FX", "providerSymbol": "GBPAUD=X"},
    {"ticker": "GBPNZD", "name": "British Pound / New Zealand Dollar", "shortName": "GBP/NZD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "NZD", "type": "FOREX", "country": "FX", "providerSymbol": "GBPNZD=X"},
    {"ticker": "GBPCAD", "name": "British Pound / Canadian Dollar", "shortName": "GBP/CAD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CAD", "type": "FOREX", "country": "FX", "providerSymbol": "GBPCAD=X"},
    {"ticker": "GBPCHF", "name": "British Pound / Swiss Franc", "shortName": "GBP/CHF", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CHF", "type": "FOREX", "country": "FX", "providerSymbol": "GBPCHF=X"},
    {"ticker": "AUDJPY", "name": "Australian Dollar / Japanese Yen", "shortName": "AUD/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "AUDJPY=X"},
    {"ticker": "AUDNZD", "name": "Australian Dollar / New Zealand Dollar", "shortName": "AUD/NZD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "NZD", "type": "FOREX", "country": "FX", "providerSymbol": "AUDNZD=X"},
    {"ticker": "AUDCAD", "name": "Australian Dollar / Canadian Dollar", "shortName": "AUD/CAD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CAD", "type": "FOREX", "country": "FX", "providerSymbol": "AUDCAD=X"},
    {"ticker": "AUDCHF", "name": "Australian Dollar / Swiss Franc", "shortName": "AUD/CHF", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CHF", "type": "FOREX", "country": "FX", "providerSymbol": "AUDCHF=X"},
    {"ticker": "NZDJPY", "name": "New Zealand Dollar / Japanese Yen", "shortName": "NZD/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "NZDJPY=X"},
    {"ticker": "NZDCAD", "name": "New Zealand Dollar / Canadian Dollar", "shortName": "NZD/CAD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CAD", "type": "FOREX", "country": "FX", "providerSymbol": "NZDCAD=X"},
    {"ticker": "NZDCHF", "name": "New Zealand Dollar / Swiss Franc", "shortName": "NZD/CHF", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CHF", "type": "FOREX", "country": "FX", "providerSymbol": "NZDCHF=X"},
    {"ticker": "CADJPY", "name": "Canadian Dollar / Japanese Yen", "shortName": "CAD/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "CADJPY=X"},
    {"ticker": "CADCHF", "name": "Canadian Dollar / Swiss Franc", "shortName": "CAD/CHF", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CHF", "type": "FOREX", "country": "FX", "providerSymbol": "CADCHF=X"},
    {"ticker": "CHFJPY", "name": "Swiss Franc / Japanese Yen", "shortName": "CHF/JPY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "JPY", "type": "FOREX", "country": "FX", "providerSymbol": "CHFJPY=X"},
    # 15 Exotics & Asia-Pacific
    {"ticker": "USDVND", "name": "US Dollar / Vietnamese Dong", "shortName": "USD/VND", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "VND", "type": "FOREX", "country": "FX", "providerSymbol": "USDVND=X"},
    {"ticker": "USDSGD", "name": "US Dollar / Singapore Dollar", "shortName": "USD/SGD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "SGD", "type": "FOREX", "country": "FX", "providerSymbol": "USDSGD=X"},
    {"ticker": "USDHKD", "name": "US Dollar / Hong Kong Dollar", "shortName": "USD/HKD", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "HKD", "type": "FOREX", "country": "FX", "providerSymbol": "USDHKD=X"},
    {"ticker": "USDTHB", "name": "US Dollar / Thai Baht", "shortName": "USD/THB", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "THB", "type": "FOREX", "country": "FX", "providerSymbol": "USDTHB=X"},
    {"ticker": "USDCNY", "name": "US Dollar / Chinese Yuan", "shortName": "USD/CNY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "CNY", "type": "FOREX", "country": "FX", "providerSymbol": "USDCNY=X"},
    {"ticker": "USDKRW", "name": "US Dollar / South Korean Won", "shortName": "USD/KRW", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "KRW", "type": "FOREX", "country": "FX", "providerSymbol": "USDKRW=X"},
    {"ticker": "USDMXN", "name": "US Dollar / Mexican Peso", "shortName": "USD/MXN", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "MXN", "type": "FOREX", "country": "FX", "providerSymbol": "USDMXN=X"},
    {"ticker": "USDZAR", "name": "US Dollar / South African Rand", "shortName": "USD/ZAR", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "ZAR", "type": "FOREX", "country": "FX", "providerSymbol": "USDZAR=X"},
    {"ticker": "USDTRY", "name": "US Dollar / Turkish Lira", "shortName": "USD/TRY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "TRY", "type": "FOREX", "country": "FX", "providerSymbol": "USDTRY=X"},
    {"ticker": "USDSEK", "name": "US Dollar / Swedish Krona", "shortName": "USD/SEK", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "SEK", "type": "FOREX", "country": "FX", "providerSymbol": "USDSEK=X"},
    {"ticker": "USDNOK", "name": "US Dollar / Norwegian Krone", "shortName": "USD/NOK", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "NOK", "type": "FOREX", "country": "FX", "providerSymbol": "USDNOK=X"},
    {"ticker": "USDPLN", "name": "US Dollar / Polish Zloty", "shortName": "USD/PLN", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "PLN", "type": "FOREX", "country": "FX", "providerSymbol": "USDPLN=X"},
    {"ticker": "EURSEK", "name": "Euro / Swedish Krona", "shortName": "EUR/SEK", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "SEK", "type": "FOREX", "country": "FX", "providerSymbol": "EURSEK=X"},
    {"ticker": "EURNOK", "name": "Euro / Norwegian Krone", "shortName": "EUR/NOK", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "NOK", "type": "FOREX", "country": "FX", "providerSymbol": "EURNOK=X"},
    {"ticker": "EURTRY", "name": "Euro / Turkish Lira", "shortName": "EUR/TRY", "exchange": "FX", "market": "forex", "category": "forex", "priceCurrency": "TRY", "type": "FOREX", "country": "FX", "providerSymbol": "EURTRY=X"},
    # Precious Metals FX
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
    {"ticker": "HG=F", "name": "Copper Futures (Đồng kỳ hạn)", "shortName": "HG=F", "exchange": "COMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "GOLD", "providerSymbol": "HG=F"},
    {"ticker": "PL=F", "name": "Platinum Futures (Bạch kim)", "shortName": "PL=F", "exchange": "NYMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "SILVER", "providerSymbol": "PL=F"},
    {"ticker": "PA=F", "name": "Palladium Futures (Paladi)", "shortName": "PA=F", "exchange": "NYMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "SILVER", "providerSymbol": "PA=F"},
    {"ticker": "CL=F", "name": "Crude Oil WTI Futures (Dầu thô WTI)", "shortName": "CL=F", "exchange": "NYMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "OIL", "providerSymbol": "CL=F"},
    {"ticker": "BZ=F", "name": "Brent Crude Oil Futures (Dầu Brent)", "shortName": "BZ=F", "exchange": "ICE", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "OIL", "providerSymbol": "BZ=F"},
    {"ticker": "NG=F", "name": "Natural Gas Futures (Khí tự nhiên)", "shortName": "NG=F", "exchange": "NYMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "OIL", "providerSymbol": "NG=F"},
    {"ticker": "RB=F", "name": "RBOB Gasoline Futures (Xăng kỳ hạn)", "shortName": "RB=F", "exchange": "NYMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "OIL", "providerSymbol": "RB=F"},
    {"ticker": "HO=F", "name": "Heating Oil Futures (Dầu sưởi)", "shortName": "HO=F", "exchange": "NYMEX", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "OIL", "providerSymbol": "HO=F"},
    {"ticker": "ZC=F", "name": "Corn Futures (Ngô kỳ hạn)", "shortName": "ZC=F", "exchange": "CBOT", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "AGRI", "providerSymbol": "ZC=F"},
    {"ticker": "ZW=F", "name": "Wheat Futures (Lúa mì kỳ hạn)", "shortName": "ZW=F", "exchange": "CBOT", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "AGRI", "providerSymbol": "ZW=F"},
    {"ticker": "ZS=F", "name": "Soybean Futures (Đậu nành kỳ hạn)", "shortName": "ZS=F", "exchange": "CBOT", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "AGRI", "providerSymbol": "ZS=F"},
    {"ticker": "KC=F", "name": "Coffee Futures (Cà phê Arabica)", "shortName": "KC=F", "exchange": "ICE", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "AGRI", "providerSymbol": "KC=F"},
    {"ticker": "SB=F", "name": "Sugar #11 Futures (Đường kỳ hạn)", "shortName": "SB=F", "exchange": "ICE", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "AGRI", "providerSymbol": "SB=F"},
    {"ticker": "CC=F", "name": "Cocoa Futures (Ca cao kỳ hạn)", "shortName": "CC=F", "exchange": "ICE", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "AGRI", "providerSymbol": "CC=F"},
    {"ticker": "CT=F", "name": "Cotton Futures (Bông sợi kỳ hạn)", "shortName": "CT=F", "exchange": "ICE", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "AGRI", "providerSymbol": "CT=F"},
    {"ticker": "ES=F", "name": "E-Mini S&P 500 Futures", "shortName": "ES=F", "exchange": "CME", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "US", "providerSymbol": "ES=F"},
    {"ticker": "NQ=F", "name": "E-Mini Nasdaq 100 Futures", "shortName": "NQ=F", "exchange": "CME", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "US", "providerSymbol": "NQ=F"},
    {"ticker": "YM=F", "name": "Mini Dow Jones Futures", "shortName": "YM=F", "exchange": "CBOT", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "US", "providerSymbol": "YM=F"},
    {"ticker": "RTY=F", "name": "E-Mini Russell 2000 Futures", "shortName": "RTY=F", "exchange": "CME", "market": "futures", "category": "futures", "priceCurrency": "USD", "type": "FUTURES", "country": "US", "providerSymbol": "RTY=F"},

    # --- ETFs / FUNDS (Quỹ ETF) ---
    {"ticker": "SPY", "name": "SPDR S&P 500 ETF Trust", "shortName": "SPY", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "QQQ", "name": "Invesco QQQ Trust (Nasdaq 100)", "shortName": "QQQ", "exchange": "NASDAQ", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "VOO", "name": "Vanguard S&P 500 ETF", "shortName": "VOO", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "IWM", "name": "iShares Russell 2000 ETF", "shortName": "IWM", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "DIA", "name": "SPDR Dow Jones Industrial ETF", "shortName": "DIA", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "GLD", "name": "SPDR Gold Shares ETF", "shortName": "GLD", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "GOLD"},
    {"ticker": "SLV", "name": "iShares Silver Trust ETF", "shortName": "SLV", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "SILVER"},
    {"ticker": "TLT", "name": "iShares 20+ Year Treasury Bond ETF", "shortName": "TLT", "exchange": "NASDAQ", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "SMH", "name": "VanEck Semiconductor ETF", "shortName": "SMH", "exchange": "NASDAQ", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "XLF", "name": "Financial Select Sector SPDR", "shortName": "XLF", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "XLK", "name": "Technology Select Sector SPDR", "shortName": "XLK", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "XLE", "name": "Energy Select Sector SPDR", "shortName": "XLE", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "XLV", "name": "Health Care Select Sector SPDR", "shortName": "XLV", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
    {"ticker": "ARKK", "name": "ARK Innovation ETF", "shortName": "ARKK", "exchange": "NYSE ARCA", "market": "etf", "category": "etf", "priceCurrency": "USD", "type": "FUND ETF", "country": "US"},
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
    "USD", "EUR", "GBP", "JPY", "AUD", "NZD", "CAD", "CHF", "CNY", "CNH", "HKD",
    "SGD", "KRW", "VND", "THB", "TRY", "INR", "MXN", "ZAR", "SEK", "NOK",
    "PLN", "CZK", "HUF", "DKK", "TWD", "MYR", "IDR", "PHP", "BRL",
}

_GLOBAL_CACHE_LOCK = threading.RLock()
_YAHOO_SEARCH_CACHE: Dict[str, Tuple[float, List[Dict[str, str]]]] = {}
_MAX_YAHOO_SEARCH_CACHE = 256
_BINANCE_TOP_USDT_CACHE: Dict[str, Any] = {"ts": 0.0, "pairs": []}

_CRYPTO_STABLE_BASES = {
    "USDC", "FDUSD", "TUSD", "USDP", "BUSD", "DAI", "EUR", "AEUR", "EURI", "EURC",
    "USD1", "USDE", "BFUSD", "RLUSD", "PYUSD", "XUSD", "USDT", "USDS", "USTC",
    "U", "USD", "USDG", "USDD", "GUSD", "SUSD", "FRAX", "CRVUSD", "GHO", "PAX",
}

_CRYPTO_FALLBACK_TOP50: List[str] = [
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT", "ADAUSDT", "SUIUSDT",
    "TRXUSDT", "LINKUSDT", "AVAXUSDT", "PEPEUSDT", "LTCUSDT", "TONUSDT", "NEARUSDT", "APTUSDT",
    "DOTUSDT", "SHIBUSDT", "UNIUSDT", "AAVEUSDT", "TAOUSDT", "RENDERUSDT", "FETUSDT", "WIFUSDT",
    "BONKUSDT", "FLOKIUSDT", "OPUSDT", "ARBUSDT", "INJUSDT", "SEIUSDT", "TIAUSDT", "ATOMUSDT",
    "FILUSDT", "ICPUSDT", "ETCUSDT", "BCHUSDT", "XLMUSDT", "HBARUSDT", "ALGOUSDT", "VETUSDT",
    "STXUSDT", "IMXUSDT", "GRTUSDT", "MKRUSDT", "LDOUSDT", "ENAUSDT", "ONDOUSDT", "PENDLEUSDT",
    "JUPUSDT", "WLDUSDT",
]


def fetch_binance_top_usdt_symbols(
    limit: int = 100,
    min_quote_vol_usd: float = 5_000_000.0,
) -> Tuple[List[str], int]:
    """
    Dynamically fetch all active Binance Spot *USDT pairs ranked by 24h USD quoteVolume.
    Excludes stablecoin-to-USDT pairs and leveraged tokens (UP/DOWN/BULL/BEAR).
    Cached for 5 minutes for instant repeat scans.
    Returns (selected_symbols, total_usdt_pairs_discovered).
    """
    now = time.time()
    with _GLOBAL_CACHE_LOCK:
        cached_pairs: List[Tuple[str, float]] = list(_BINANCE_TOP_USDT_CACHE.get("pairs") or [])
        cached_ts = float(_BINANCE_TOP_USDT_CACHE.get("ts", 0.0))
    if cached_pairs and (now - cached_ts) < 300.0:
        filtered = [sym for sym, qv in cached_pairs if qv >= min_quote_vol_usd]
        return filtered[:limit], len(cached_pairs)

    hosts = ("https://data-api.binance.vision", "https://api.binance.com")
    ranked: List[Tuple[str, float]] = []
    for host in hosts:
        try:
            data = http_get_json(f"{host}/api/v3/ticker/24hr", headers=_HTTP_HEADERS, timeout=8)
            if not isinstance(data, list) or len(data) < 50:
                continue
            for item in data:
                if not isinstance(item, dict):
                    continue
                sym = str(item.get("symbol") or "").upper()
                if not sym.endswith("USDT") or len(sym) < 5:
                    continue
                base = sym[:-4]
                if base in _CRYPTO_STABLE_BASES:
                    continue
                if base.endswith(("UP", "DOWN", "BULL", "BEAR")) and len(base) > 4:
                    continue
                try:
                    last_px = float(item.get("lastPrice") or 0.0)
                    qvol = float(item.get("quoteVolume") or 0.0)
                except Exception:
                    continue
                if last_px <= 0.0 or qvol <= 0.0:
                    continue
                ranked.append((sym, qvol))
            if ranked:
                ranked.sort(key=lambda x: x[1], reverse=True)
                with _GLOBAL_CACHE_LOCK:
                    _BINANCE_TOP_USDT_CACHE["pairs"] = ranked
                    _BINANCE_TOP_USDT_CACHE["ts"] = now
                break
        except Exception as e:
            logger.debug(f"Binance full 24hr universe fetch failed on {host}: {e}")

    if not ranked:
        return _CRYPTO_FALLBACK_TOP50[:limit], len(_CRYPTO_FALLBACK_TOP50)

    filtered = [sym for sym, qv in ranked if qv >= min_quote_vol_usd]
    if len(filtered) < min(limit, 20):
        filtered = [sym for sym, _ in ranked[:limit]]
    return filtered[:limit], len(ranked)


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


def _normalize_crypto_base_quote(raw_sym: str, default_quote: str = "USDT") -> Tuple[str, str]:
    s = str(raw_sym or "").upper().replace("/", "").replace("-", "").strip()
    for q in ("USDT", "USDC", "BUSD", "USD", "BTC", "ETH"):
        if len(s) > len(q) and s.endswith(q):
            return s[: -len(q)], q
    return s, default_quote


def resolve_exchange_route(symbol: str, vn_known_tickers: Optional[set] = None) -> Tuple[str, str, str]:
    """
    Resolves any ticker to (route, exchange, provider_symbol):
      - route: 'vn' | 'crypto' | 'exness' | 'yahoo'
      - exchange: 'VN' | 'BINANCE' | 'BINANCEF' | 'COINBASE' | 'BYBIT' | 'OKX' | 'EXNESS' | 'YAHOO'
      - provider_symbol: normalized ticker for that exchange (e.g. 'BTC-USD', 'BTCUSDT', 'XAUUSD', 'GC=F')
    """
    raw = str(symbol or "VNINDEX").strip().upper()
    if not raw:
        return "vn", "VN", "VNINDEX"

    if ":" in raw:
        prefix, base = raw.split(":", 1)
        prefix = prefix.strip()
        base = base.strip()
        if prefix in ("HOSE", "HNX", "UPCOM", "VN"):
            return "vn", "VN", base
        if prefix in ("BINANCE", "CRYPTO"):
            is_perp = bool(re.search(r"(\.P|-?PERP)$", base))
            clean_base = re.sub(r"(\.P|-?PERP)$", "", base)
            b, q = _normalize_crypto_base_quote(clean_base, "USDT")
            return "crypto", ("BINANCEF" if is_perp else "BINANCE"), f"{b}{q}"
        if prefix in ("BINANCEF", "BINANCE_FUTURES", "BINANCEPERP"):
            clean_base = re.sub(r"(\.P|-?PERP)$", "", base)
            b, q = _normalize_crypto_base_quote(clean_base, "USDT")
            return "crypto", "BINANCEF", f"{b}{q}"
        if prefix in ("COINBASE", "CB"):
            b, q = _normalize_crypto_base_quote(base, "USD")
            if q == "USDT":
                q = "USD"
            return "crypto", "COINBASE", f"{b}-{q}"
        if prefix == "BYBIT":
            b, q = _normalize_crypto_base_quote(base, "USDT")
            return "crypto", "BYBIT", f"{b}{q}"
        if prefix == "OKX":
            b, q = _normalize_crypto_base_quote(base, "USDT")
            return "crypto", "OKX", f"{b}-{q}"
        if prefix == "EXNESS":
            clean_ex = base.replace("/", "").replace(".", "")
            if clean_ex.startswith("XAUUSD"):
                return "exness", "EXNESS", "XAUUSD"
            if clean_ex.startswith("XAGUSD"):
                return "exness", "EXNESS", "XAGUSD"
            return "exness", "EXNESS", clean_ex
        if prefix in ("FX", "FOREX", "OANDA"):
            clean_fx = base.replace("/", "")
            if clean_fx == "XAUUSD":
                return "yahoo", "YAHOO", "GC=F"
            if clean_fx == "XAGUSD":
                return "yahoo", "YAHOO", "SI=F"
            return "yahoo", "YAHOO", clean_fx if clean_fx.endswith("=X") else f"{clean_fx}=X"
        return "yahoo", "YAHOO", base

    if raw in _VN_EXPLICIT_TICKERS:
        return "vn", "VN", raw

    if vn_known_tickers and raw in vn_known_tickers:
        return "vn", "VN", raw

    item = GLOBAL_BY_TICKER.get(raw)
    if item:
        if item.get("exchange") in ("HOSE", "HNX", "UPCOM"):
            return "vn", "VN", raw
        if item.get("category") == "crypto":
            return "crypto", "BINANCE", item.get("providerSymbol", raw)
        return "yahoo", "YAHOO", item.get("providerSymbol", raw)

    if "/" in raw:
        compact = raw.replace("/", "")
        if compact == "XAUUSD":
            return "yahoo", "YAHOO", "GC=F"
        if compact == "XAGUSD":
            return "yahoo", "YAHOO", "SI=F"
        if compact.endswith(("USDT", "USDC")):
            return "crypto", "BINANCE", compact
        return "yahoo", "YAHOO", f"{compact}=X"

    if re.search(r"(\.P|-?PERP)$", raw):
        stripped = re.sub(r"(\.P|-?PERP)$", "", raw)
        # Only USD-M Futures symbols exist on fapi.binance.com (coin-margined BTCUSD lives on dapi, not fapi!)
        if len(stripped) >= 5 and stripped.endswith(("USDT", "USDC", "BUSD")) and stripped.isalnum():
            return "crypto", "BINANCEF", stripped

    if len(raw) >= 5 and raw.endswith(("USDT", "USDC", "BUSD")) and raw.isalnum():
        return "crypto", "BINANCE", raw

    if len(raw) == 6 and raw.isalpha() and raw[:3] in _FX_CCY_CODES and raw[3:] in _FX_CCY_CODES:
        return "yahoo", "YAHOO", f"{raw}=X"

    if any(ch in raw for ch in ("=", "^", ".", "-")):
        return "yahoo", "YAHOO", raw

    if len(raw) >= 4 and raw.isalpha():
        return "yahoo", "YAHOO", raw

    return "vn", "VN", raw


def exness_to_yahoo_symbol(canonical_sym: str) -> str:
    s = str(canonical_sym or "").upper().strip()
    if s == "XAUUSD":
        return "GC=F"
    if s == "XAGUSD":
        return "SI=F"
    _crypto_usd_bases = {"BTC", "ETH", "SOL", "BNB", "XRP", "ADA", "DOGE", "LTC", "AVAX", "LINK", "DOT", "MATIC", "BCH", "UNI"}
    if s.endswith("USD") and s[:-3] in _crypto_usd_bases:
        return f"{s[:-3]}-USD"
    if len(s) == 6 and s.isalpha() and s[:3] in _FX_CCY_CODES and s[3:] in _FX_CCY_CODES:
        return f"{s}=X"
    return s


def classify_symbol(symbol: str, vn_known_tickers: Optional[set] = None) -> Tuple[str, str]:
    """
    Backwards-compatible classifier returning ('vn' | 'crypto' | 'yahoo', provider_symbol).
    Preserves all 3-char VN tickers (VIX, CSV, FPT, SSI, CEO...) on VNDIRECT/VPS.
    Supports EXCHANGE:SYMBOL (e.g. NYSE:CSV, BINANCE:BTCUSDT, COINBASE:BTCUSD, EXNESS:XAUUSD).
    """
    route, _exch, provider_sym = resolve_exchange_route(symbol, vn_known_tickers)
    if route == "exness":
        return "yahoo", exness_to_yahoo_symbol(provider_sym)
    return route, provider_sym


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


def fetch_binance_ohlcv_with_origin(
    symbol: str,
    binance_sym: str,
    interval: str,
    from_ts: int,
    to_ts: int,
    resample_fn: Callable[[pd.DataFrame, str], pd.DataFrame],
    prefer_futures: bool = False,
    allow_spot_fallback: bool = True,
) -> Tuple[Optional[pd.DataFrame], str]:
    """
    Fetch real-time & historical OHLCV from Binance public REST API and return (DataFrame, origin).
    - Default (prefer_futures=False): Spot first (data-api.binance.vision -> api.binance.com -> fapi).
    - Bot Futures mode (prefer_futures=True): USD-M Futures first (fapi.binance.com, honoring
      BOT_BINANCE_PROXY_URL if configured), falling back to Spot if geo-blocked/unreachable.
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

    spot_hosts = (
        ("https://data-api.binance.vision/api/v3/klines", "binance:spot_fallback" if prefer_futures else "binance:live"),
        ("https://api.binance.com/api/v3/klines", "binance:spot_fallback" if prefer_futures else "binance:live"),
    )
    fut_hosts = (("https://fapi.binance.com/fapi/v1/klines", "binance:futures"),)
    if prefer_futures:
        hosts = (fut_hosts + spot_hosts) if allow_spot_fallback else fut_hosts
    else:
        hosts = spot_hosts + fut_hosts

    proxy_url = (os.environ.get("BOT_BINANCE_PROXY_URL") or os.environ.get("BINANCE_PROXY_URL") or "").strip()
    raw_rows = None
    origin = "binance:empty"
    for endpoint, tag in hosts:
        url = f"{endpoint}?{params}"
        max_tries = 2 if (prefer_futures and "fapi.binance.com" in endpoint) else 1
        for attempt in range(max_tries):
            try:
                if proxy_url and "fapi.binance.com" in endpoint:
                    req = urllib.request.Request(url, headers=_HTTP_HEADERS)
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy_url, "https": proxy_url}))
                    with opener.open(req, timeout=8) as resp:
                        parsed = json.loads(resp.read().decode("utf-8", errors="ignore"))
                else:
                    parsed = http_get_json(url, headers=_HTTP_HEADERS, timeout=8)
                if isinstance(parsed, list) and len(parsed) > 0:
                    raw_rows = parsed
                    origin = tag
                    break
            except Exception as e:
                err_txt = str(e)
                logger.debug(f"Binance klines failed on {endpoint} (try {attempt + 1}/{max_tries}) for {binance_sym}: {err_txt}")
                # Don't waste time retrying permanent HTTP 451 geo-blocks or 400/404 bad symbol errors
                if ("451" in err_txt) or ("400" in err_txt) or ("404" in err_txt):
                    break
                if attempt + 1 < max_tries:
                    time.sleep(0.35)
        if raw_rows:
            break

    if not raw_rows:
        return None, "binance:empty"

    import math
    records = []
    for row in raw_rows:
        try:
            o_v, h_v, l_v, c_v, vol_v = float(row[1]), float(row[2]), float(row[3]), float(row[4]), float(row[5])
            if not (
                math.isfinite(o_v) and math.isfinite(h_v) and math.isfinite(l_v) and math.isfinite(c_v)
                and o_v > 0 and h_v > 0 and l_v > 0 and c_v > 0 and h_v >= l_v
            ):
                continue
            if not math.isfinite(vol_v) or vol_v < 0:
                vol_v = 0.0
            records.append({
                "timestamp": int(row[0]),
                "open": o_v,
                "high": h_v,
                "low": l_v,
                "close": c_v,
                "volume": vol_v,
            })
        except Exception:
            continue

    if not records:
        return None, "binance:empty"

    df = pd.DataFrame(records)
    med = float(df["close"].median())
    prec = _precision_for_price(symbol, med, "crypto")
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].round(prec)
    df["volume"] = df["volume"].round(2)

    if needs_resample and resample_rule:
        df = resample_fn(df, resample_rule)

    df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"])
    if from_ts > 0:
        df = df[df["timestamp"] >= int(from_ts) * 1000]
    if to_ts > 0:
        df = df[df["timestamp"] <= int(to_ts) * 1000]
    return df.reset_index(drop=True), origin


def fetch_binance_ohlcv(
    symbol: str,
    binance_sym: str,
    interval: str,
    from_ts: int,
    to_ts: int,
    resample_fn: Callable[[pd.DataFrame, str], pd.DataFrame],
    prefer_futures: bool = False,
) -> Optional[pd.DataFrame]:
    """Backwards-compatible wrapper returning DataFrame only."""
    df, _ = fetch_binance_ohlcv_with_origin(
        symbol, binance_sym, interval, from_ts, to_ts, resample_fn, prefer_futures=prefer_futures
    )
    return df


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
                data = http_get_json(url, headers=_HTTP_HEADERS, timeout=5)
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
                        it = http_get_json(f"{host}/api/v3/ticker/24hr?symbol={b_sym}", headers=_HTTP_HEADERS, timeout=4)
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


# ---------------------------------------------------------------------------
# Multi-Exchange Public Crypto Feeds (Coinbase, Bybit, OKX, Binance Futures)
# ---------------------------------------------------------------------------

def _finalize_exchange_df(symbol: str, records: List[Dict[str, float]], resample_fn: Callable, needs_resample: bool, resample_rule: Optional[str]) -> Optional[pd.DataFrame]:
    if not records:
        return None
    df = pd.DataFrame(records)
    med = float(df["close"].median())
    prec = _precision_for_price(symbol, med, "crypto")
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].round(prec)
    df["volume"] = df["volume"].round(4 if med >= 100 else 2)
    df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)
    if needs_resample and resample_rule:
        df = resample_fn(df, resample_rule)
    return df.sort_values("timestamp").drop_duplicates(subset=["timestamp"]).reset_index(drop=True)


def fetch_exchange_crypto_ohlcv(
    exchange: str,
    symbol: str,
    pair_sym: str,
    interval: str,
    from_ts: int,
    to_ts: int,
    resample_fn: Callable[[pd.DataFrame, str], pd.DataFrame],
) -> Tuple[Optional[pd.DataFrame], str]:
    ex = str(exchange or "BINANCE").upper()
    if ex == "BINANCE":
        return fetch_binance_ohlcv_with_origin(symbol, pair_sym, interval, from_ts, to_ts, resample_fn, prefer_futures=False)
    if ex == "BINANCEF":
        return fetch_binance_ohlcv_with_origin(symbol, pair_sym, interval, from_ts, to_ts, resample_fn, prefer_futures=True)

    unit, mult = _parse_interval_parts(interval)
    needs_resample = False
    resample_rule = None

    if ex == "COINBASE":
        cb_map = {("m", 1): 60, ("m", 5): 300, ("m", 15): 900, ("h", 1): 3600, ("h", 6): 21600, ("D", 1): 86400}
        gran = cb_map.get((unit, mult))
        if not gran:
            needs_resample = True
            if unit == "m":
                gran = 900 if mult >= 15 and mult % 15 == 0 else (300 if mult % 5 == 0 else 60)
                resample_rule = f"{mult}min"
            elif unit == "h":
                gran = 3600
                resample_rule = f"{mult}h"
            elif unit == "D":
                gran = 86400
                resample_rule = f"{mult}D"
            elif unit == "W":
                gran = 86400
                resample_rule = f"{mult}W" if mult > 1 else "W"
            else:
                gran = 86400
                resample_rule = f"{mult}ME" if mult > 1 else "ME"
        end_sec = int(to_ts) if to_ts > 0 else int(time.time())
        max_span = max(gran * 299, 86400)
        start_sec = max(int(from_ts) if from_ts > 0 else (end_sec - max_span), end_sec - max_span)
        if start_sec >= end_sec:
            start_sec = max(0, end_sec - max_span)
        iso_s = urllib.parse.quote(datetime.fromtimestamp(start_sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        iso_e = urllib.parse.quote(datetime.fromtimestamp(end_sec, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        url = (
            f"https://api.exchange.coinbase.com/products/{urllib.parse.quote(pair_sym)}/candles"
            f"?granularity={gran}&start={iso_s}&end={iso_e}"
        )
        try:
            rows = http_get_json(url, headers=_HTTP_HEADERS, timeout=7)
            if isinstance(rows, list) and rows:
                # Coinbase format: [time_sec, low, high, open, close, volume] newest-first
                recs = [
                    {
                        "timestamp": int(r[0]) * 1000,
                        "open": float(r[3]),
                        "high": float(r[2]),
                        "low": float(r[1]),
                        "close": float(r[4]),
                        "volume": float(r[5]),
                    }
                    for r in rows
                    if isinstance(r, (list, tuple)) and len(r) >= 6
                ]
                df = _finalize_exchange_df(symbol, recs, resample_fn, needs_resample, resample_rule)
                if df is not None and not df.empty:
                    if from_ts > 0:
                        df = df[df["timestamp"] >= int(from_ts) * 1000]
                    if to_ts > 0:
                        df = df[df["timestamp"] <= int(to_ts) * 1000]
                    if not df.empty:
                        return df.reset_index(drop=True), "coinbase:live"
        except Exception as e:
            logger.debug(f"Coinbase candles failed for {pair_sym}: {e}")
        return None, "coinbase:empty"

    if ex == "BYBIT":
        bb_map = {
            ("m", 1): "1", ("m", 3): "3", ("m", 5): "5", ("m", 15): "15", ("m", 30): "30",
            ("h", 1): "60", ("h", 2): "120", ("h", 4): "240", ("h", 6): "360", ("h", 12): "720",
            ("D", 1): "D", ("W", 1): "W", ("M", 1): "M",
        }
        b_int = bb_map.get((unit, mult))
        if not b_int:
            needs_resample = True
            if unit == "m":
                b_int = "15" if mult >= 15 and mult % 15 == 0 else ("5" if mult % 5 == 0 else "1")
                resample_rule = f"{mult}min"
            elif unit == "h":
                b_int = "60"
                resample_rule = f"{mult}h"
            elif unit == "D":
                b_int = "D"
                resample_rule = f"{mult}D"
            elif unit == "W":
                b_int = "D"
                resample_rule = f"{mult}W"
            else:
                b_int = "D"
                resample_rule = f"{mult}ME"
        end_ms = int(to_ts) * 1000
        url = f"https://api.bybit.com/v5/market/kline?category=spot&symbol={urllib.parse.quote(pair_sym)}&interval={b_int}&limit=1000&end={end_ms}"
        try:
            data = http_get_json(url, headers=_HTTP_HEADERS, timeout=7)
            rows = ((data or {}).get("result") or {}).get("list") or []
            if rows:
                recs = [
                    {
                        "timestamp": int(r[0]),
                        "open": float(r[1]),
                        "high": float(r[2]),
                        "low": float(r[3]),
                        "close": float(r[4]),
                        "volume": float(r[5]),
                    }
                    for r in rows
                    if isinstance(r, (list, tuple)) and len(r) >= 6
                ]
                df = _finalize_exchange_df(symbol, recs, resample_fn, needs_resample, resample_rule)
                if df is not None and not df.empty:
                    if from_ts > 0:
                        df = df[df["timestamp"] >= int(from_ts) * 1000]
                    if to_ts > 0:
                        df = df[df["timestamp"] <= int(to_ts) * 1000]
                    if not df.empty:
                        return df.reset_index(drop=True), "bybit:live"
        except Exception as e:
            logger.debug(f"Bybit kline failed for {pair_sym}: {e}")
        return None, "bybit:empty"

    if ex == "OKX":
        okx_map = {
            ("m", 1): "1m", ("m", 3): "3m", ("m", 5): "5m", ("m", 15): "15m", ("m", 30): "30m",
            ("h", 1): "1H", ("h", 2): "2H", ("h", 4): "4H", ("h", 6): "6H", ("h", 12): "12H",
            ("D", 1): "1D", ("W", 1): "1W", ("M", 1): "1M",
        }
        bar = okx_map.get((unit, mult))
        if not bar:
            needs_resample = True
            if unit == "m":
                bar = "15m" if mult >= 15 and mult % 15 == 0 else ("5m" if mult % 5 == 0 else "1m")
                resample_rule = f"{mult}min"
            elif unit == "h":
                bar = "1H"
                resample_rule = f"{mult}h"
            elif unit == "D":
                bar = "1D"
                resample_rule = f"{mult}D"
            elif unit == "W":
                bar = "1D"
                resample_rule = f"{mult}W"
            else:
                bar = "1D"
                resample_rule = f"{mult}ME"
        now_sec = int(time.time())
        okx_ep = "history-candles" if (to_ts > 0 and to_ts < now_sec - 86400) else "candles"
        after_q = f"&after={int(to_ts) * 1000 + 1}" if to_ts > 0 else ""
        url = f"https://www.okx.com/api/v5/market/{okx_ep}?instId={urllib.parse.quote(pair_sym)}&bar={bar}&limit=300{after_q}"
        try:
            data = http_get_json(url, headers=_HTTP_HEADERS, timeout=7)
            rows = (data or {}).get("data") or []
            if rows:
                recs = [
                    {
                        "timestamp": int(r[0]),
                        "open": float(r[1]),
                        "high": float(r[2]),
                        "low": float(r[3]),
                        "close": float(r[4]),
                        "volume": float(r[5]),
                    }
                    for r in rows
                    if isinstance(r, (list, tuple)) and len(r) >= 6
                ]
                df = _finalize_exchange_df(symbol, recs, resample_fn, needs_resample, resample_rule)
                if df is not None and not df.empty:
                    if from_ts > 0:
                        df = df[df["timestamp"] >= int(from_ts) * 1000]
                    if to_ts > 0:
                        df = df[df["timestamp"] <= int(to_ts) * 1000]
                    if not df.empty:
                        return df.reset_index(drop=True), "okx:live"
        except Exception as e:
            logger.debug(f"OKX candles failed for {pair_sym}: {e}")
        return None, "okx:empty"

    return None, f"{ex.lower()}:unsupported"


def fetch_exchange_crypto_quote(exchange: str, orig_sym: str, pair_sym: str) -> Optional[dict]:
    ex = str(exchange or "BINANCE").upper()
    now_ms = int(time.time() * 1000)
    try:
        if ex == "BINANCEF":
            it = http_get_json(
                f"https://fapi.binance.com/fapi/v1/ticker/24hr?symbol={urllib.parse.quote(pair_sym)}",
                headers=_HTTP_HEADERS,
                timeout=4,
            )
            if isinstance(it, dict) and float(it.get("lastPrice") or 0) > 0:
                last_c = float(it["lastPrice"])
                open_p = float(it.get("openPrice") or last_c)
                diff = float(it.get("priceChange") or (last_c - open_p))
                pct = float(it.get("priceChangePercent") or 0)
                prec = _precision_for_price(orig_sym, last_c, "crypto")
                return {
                    "symbol": orig_sym,
                    "close": round(last_c, prec),
                    "open": round(open_p, prec),
                    "high": round(float(it.get("highPrice") or last_c), prec),
                    "low": round(float(it.get("lowPrice") or last_c), prec),
                    "volume": round(float(it.get("volume") or 0), 2),
                    "timestamp": int(it.get("closeTime") or now_ms),
                    "ref_price": round(last_c - diff, prec),
                    "change": round(diff, prec),
                    "pct_change": round(pct, 2),
                }
        elif ex == "COINBASE":
            st = http_get_json(
                f"https://api.exchange.coinbase.com/products/{urllib.parse.quote(pair_sym)}/stats",
                headers=_HTTP_HEADERS,
                timeout=4,
            )
            if isinstance(st, dict) and float(st.get("last") or 0) > 0:
                last_c = float(st["last"])
                open_p = float(st.get("open") or last_c)
                diff = last_c - open_p
                pct = (diff / open_p * 100.0) if open_p > 0 else 0.0
                prec = _precision_for_price(orig_sym, last_c, "crypto")
                return {
                    "symbol": orig_sym,
                    "close": round(last_c, prec),
                    "open": round(open_p, prec),
                    "high": round(float(st.get("high") or last_c), prec),
                    "low": round(float(st.get("low") or last_c), prec),
                    "volume": round(float(st.get("volume") or 0), 2),
                    "timestamp": now_ms,
                    "ref_price": round(open_p, prec),
                    "change": round(diff, prec),
                    "pct_change": round(pct, 2),
                }
        elif ex == "BYBIT":
            data = http_get_json(
                f"https://api.bybit.com/v5/market/tickers?category=spot&symbol={urllib.parse.quote(pair_sym)}",
                headers=_HTTP_HEADERS,
                timeout=4,
            )
            items = ((data or {}).get("result") or {}).get("list") or []
            if items:
                it = items[0]
                last_c = float(it.get("lastPrice") or 0)
                if last_c > 0:
                    ref_p = float(it.get("prevPrice24h") or last_c)
                    diff = last_c - ref_p
                    pct = float(it.get("price24hPcnt") or 0) * 100.0
                    prec = _precision_for_price(orig_sym, last_c, "crypto")
                    return {
                        "symbol": orig_sym,
                        "close": round(last_c, prec),
                        "open": round(ref_p, prec),
                        "high": round(float(it.get("highPrice24h") or last_c), prec),
                        "low": round(float(it.get("lowPrice24h") or last_c), prec),
                        "volume": round(float(it.get("volume24h") or 0), 2),
                        "timestamp": now_ms,
                        "ref_price": round(ref_p, prec),
                        "change": round(diff, prec),
                        "pct_change": round(pct, 2),
                    }
        elif ex == "OKX":
            data = http_get_json(
                f"https://www.okx.com/api/v5/market/ticker?instId={urllib.parse.quote(pair_sym)}",
                headers=_HTTP_HEADERS,
                timeout=4,
            )
            items = (data or {}).get("data") or []
            if items:
                it = items[0]
                last_c = float(it.get("last") or 0)
                if last_c > 0:
                    open_p = float(it.get("open24h") or last_c)
                    diff = last_c - open_p
                    pct = (diff / open_p * 100.0) if open_p > 0 else 0.0
                    prec = _precision_for_price(orig_sym, last_c, "crypto")
                    return {
                        "symbol": orig_sym,
                        "close": round(last_c, prec),
                        "open": round(open_p, prec),
                        "high": round(float(it.get("high24h") or last_c), prec),
                        "low": round(float(it.get("low24h") or last_c), prec),
                        "volume": round(float(it.get("vol24h") or 0), 2),
                        "timestamp": int(it.get("ts") or now_ms),
                        "ref_price": round(open_p, prec),
                        "change": round(diff, prec),
                        "pct_change": round(pct, 2),
                    }
    except Exception as e:
        logger.debug(f"{ex} quote failed for {pair_sym}: {e}")
    return None


def build_multi_exchange_search_entries(query: str, existing_results: List[Dict[str, str]], category: str = "") -> List[Dict[str, str]]:
    """
    Adds cross-exchange choices when searching Crypto (Binance Futures, Coinbase, Bybit, OKX)
    or Gold/Silver/FX/US majors (Exness MT5 CFD), plus handles explicit EXCHANGE:SYMBOL queries.
    """
    q = str(query or "").strip().upper()
    cat = str(category or "").strip().lower()
    if len(q) < 2:
        return []

    extra: List[Dict[str, str]] = []
    seen = {str(r.get("ticker") or "").upper() for r in existing_results}

    def _add(ticker: str, name: str, exch: str, mkt: str, cate: str, cur: str, typ: str, country: str) -> None:
        if ticker in seen:
            return
        seen.add(ticker)
        extra.append({
            "ticker": ticker,
            "name": name,
            "shortName": ticker.split(":", 1)[-1],
            "exchange": exch,
            "market": mkt,
            "category": cate,
            "priceCurrency": cur,
            "type": typ,
            "country": country,
        })

    # 1. Explicit prefix query like "COINBASE:BTC", "BYBIT:ETH", "OKX:SOL", "BINANCEF:BTC", "EXNESS:XAU"
    if ":" in q:
        pref, base = q.split(":", 1)
        pref, base = pref.strip(), base.strip().replace("/", "")
        if pref in ("BINANCEF", "COINBASE", "BYBIT", "OKX") and base and (not cat or cat in ("all", "crypto")):
            b, quote = _normalize_crypto_base_quote(base, "USD" if pref == "COINBASE" else "USDT")
            if pref == "COINBASE":
                _add(f"COINBASE:{b}USD", f"{b} / USD (Coinbase Exchange Spot)", "COINBASE", "crypto", "crypto", "USD", "SPOT CRYPTO", "CRYPTO")
            elif pref == "BINANCEF":
                _add(f"BINANCEF:{b}USDT", f"{b} / USDT Perpetual (Binance Futures)", "BINANCEF", "crypto", "crypto", "USDT", "PERP FUTURES", "CRYPTO")
            else:
                _add(f"{pref}:{b}{quote}", f"{b} / {quote} ({pref.title()} Spot)", pref, "crypto", "crypto", quote, "SPOT CRYPTO", "CRYPTO")
        elif pref == "EXNESS" and base:
            sym_ex = "XAUUSD" if base.startswith("XAU") else ("XAGUSD" if base.startswith("XAG") else base)
            is_fx = sym_ex in ("XAUUSD", "XAGUSD") or (len(sym_ex) == 6 and sym_ex.isalpha() and sym_ex[:3] in _FX_CCY_CODES and sym_ex[3:] in _FX_CCY_CODES)
            _add(
                f"EXNESS:{sym_ex}",
                f"{sym_ex} (Exness MT5 CFD — giá sàn thật nếu đã gắn EA)",
                "EXNESS",
                "forex" if is_fx else "stocks",
                "forex" if is_fx else "global_stock",
                "USD",
                "EXNESS CFD",
                "FX" if is_fx else "US",
            )
        return extra

    # 2. Expand top matched crypto base coin across Binance Futures, Coinbase, Bybit, OKX
    if not cat or cat in ("all", "crypto"):
        crypto_bases: List[str] = []
        for r in existing_results[:6]:
            if r.get("category") == "crypto":
                b, _ = _normalize_crypto_base_quote(str(r.get("ticker") or ""), "USDT")
                if b and b not in crypto_bases:
                    crypto_bases.append(b)
        if not crypto_bases and q.endswith(("USDT", "USDC")) and len(q) >= 5:
            crypto_bases.append(q[:-4])
        for b in crypto_bases[:1]:
            _add(f"BINANCEF:{b}USDT", f"{b} / USDT Perpetual (Binance USD-M Futures)", "BINANCEF", "crypto", "crypto", "USDT", "PERP FUTURES", "CRYPTO")
            _add(f"COINBASE:{b}USD", f"{b} / USD (Coinbase Exchange Spot)", "COINBASE", "crypto", "crypto", "USD", "SPOT CRYPTO", "CRYPTO")
            _add(f"BYBIT:{b}USDT", f"{b} / USDT (Bybit Spot)", "BYBIT", "crypto", "crypto", "USDT", "SPOT CRYPTO", "CRYPTO")
            _add(f"OKX:{b}USDT", f"{b} / USDT (OKX Spot)", "OKX", "crypto", "crypto", "USDT", "SPOT CRYPTO", "CRYPTO")

    # 3. Offer EXNESS CFD option for Gold/Silver, Forex pairs, and US stocks matching query
    if not cat or cat in ("all", "forex", "futures", "stocks", "global_stocks"):
        for r in existing_results[:6]:
            tk = str(r.get("ticker") or "").upper()
            cate = str(r.get("category") or "")
            exch = str(r.get("exchange") or "").upper()
            if tk in ("XAUUSD", "GC=F") and (not cat or cat in ("all", "forex", "futures")):
                _add("EXNESS:XAUUSD", "Vàng Giao Ngay XAUUSD (Exness MT5 CFD)", "EXNESS", "forex", "forex", "USD", "EXNESS CFD", "FX")
                break
            if tk in ("XAGUSD", "SI=F") and (not cat or cat in ("all", "forex", "futures")):
                _add("EXNESS:XAGUSD", "Bạc Giao Ngay XAGUSD (Exness MT5 CFD)", "EXNESS", "forex", "forex", "USD", "EXNESS CFD", "FX")
                break
            if cate == "forex" and len(tk) == 6 and tk.isalpha() and (not cat or cat in ("all", "forex")):
                _add(f"EXNESS:{tk}", f"{tk} (Exness MT5 Forex CFD)", "EXNESS", "forex", "forex", "USD", "EXNESS CFD", "FX")
                break
            if cate == "global_stock" and exch in ("NASDAQ", "NYSE") and ":" not in tk and len(tk) <= 5 and tk.isalpha() and (not cat or cat in ("all", "stocks", "global_stocks")):
                _add(f"EXNESS:{tk}", f"{tk} CFD (Exness MT5 — Cổ phiếu Mỹ)", "EXNESS", "stocks", "global_stock", "USD", "EXNESS CFD", "US")
                break

    return extra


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
            data = http_get_json(url, headers=_HTTP_HEADERS, timeout=8)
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

    import math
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
        try:
            o_f, h_f, l_f, c_f, v_f = float(o), float(h), float(l), float(c), float(v or 0)
        except Exception:
            continue
        if not (
            math.isfinite(o_f) and math.isfinite(h_f) and math.isfinite(l_f) and math.isfinite(c_f)
            and o_f > 0 and h_f > 0 and l_f > 0 and c_f > 0 and h_f >= l_f
        ):
            continue
        if not math.isfinite(v_f) or v_f < 0:
            v_f = 0.0
        rows.append({
            "timestamp": int(ts) * 1000,
            "open": o_f,
            "high": h_f,
            "low": l_f,
            "close": c_f,
            "volume": v_f,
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


_SPOT_METAL_REF_CACHE: Dict[str, Tuple[float, float]] = {}  # XAUUSD/XAGUSD -> (expires_ts, ref_price)
_SPOT_METAL_PRICE_CACHE: Dict[str, Tuple[float, float, int]] = {}  # XAUUSD/XAGUSD -> (expires_ts, price, ts_ms)
_SPOT_METAL_GOLDAPI_FAIL_UNTIL: Dict[str, float] = {}


def fetch_spot_metal_quote(orig_sym: str, metal_sym: str) -> Optional[dict]:
    """
    Fetch real-time Spot Gold (XAUUSD) / Silver (XAGUSD) quote instead of lagged COMEX GC=F/SI=F futures!
    Primary: api.gold-api.com (keyless, fast, 5s cache + 15s failure cooldown). Fallback: Swissquote public BBO mid-price.
    Estimates daily ref_price using cached 5-min Yahoo GC=F/SI=F daily delta so % change stays accurate.
    """
    canon = str(metal_sym or "").upper().strip()
    if canon not in ("XAUUSD", "XAGUSD"):
        return None
    metal_code = "XAG" if canon == "XAGUSD" else "XAU"
    now_ts = time.time()
    now_ms = int(now_ts * 1000)
    price = 0.0
    ts_ms = now_ms

    with _GLOBAL_CACHE_LOCK:
        cached_px = _SPOT_METAL_PRICE_CACHE.get(canon)
        gold_api_cool = float(_SPOT_METAL_GOLDAPI_FAIL_UNTIL.get(canon) or 0.0)
    if cached_px and cached_px[0] > now_ts and cached_px[1] > 0:
        price, ts_ms = cached_px[1], cached_px[2]

    # 1. Primary: api.gold-api.com (skipped briefly during 15s failure cooldown)
    if price <= 0.0 and now_ts >= gold_api_cool:
        try:
            data = http_get_json(f"https://api.gold-api.com/price/{metal_code}", headers=_HTTP_HEADERS, timeout=4)
            p_val = float((data or {}).get("price") or 0.0)
            if p_val > 0 and math.isfinite(p_val):
                price = p_val
                raw_upd = str((data or {}).get("updatedAt") or "").strip()
                if raw_upd:
                    try:
                        dt = datetime.fromisoformat(raw_upd.replace("Z", "+00:00"))
                        ts_ms = int(dt.timestamp() * 1000)
                    except Exception:
                        ts_ms = now_ms
            else:
                with _GLOBAL_CACHE_LOCK:
                    _SPOT_METAL_GOLDAPI_FAIL_UNTIL[canon] = now_ts + 15.0
        except Exception as e:
            logger.debug(f"gold-api spot failed for {canon}: {e}")
            with _GLOBAL_CACHE_LOCK:
                _SPOT_METAL_GOLDAPI_FAIL_UNTIL[canon] = now_ts + 15.0

    # 2. Fallback: Swissquote public BBO mid
    if price <= 0.0:
        try:
            sq = http_get_json(
                f"https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/{metal_code}/USD",
                headers=_HTTP_HEADERS,
                timeout=4,
            )
            if isinstance(sq, list) and sq:
                profiles = sq[0].get("spreadProfilePrices") or []
                if profiles:
                    bid = float(profiles[0].get("bid") or 0.0)
                    ask = float(profiles[0].get("ask") or 0.0)
                    if bid > 0 and ask >= bid and math.isfinite(bid) and math.isfinite(ask):
                        price = (bid + ask) / 2.0
        except Exception as e:
            logger.debug(f"Swissquote spot failed for {canon}: {e}")

    if price <= 0.0:
        return None
    with _GLOBAL_CACHE_LOCK:
        _SPOT_METAL_PRICE_CACHE[canon] = (now_ts + 5.0, price, ts_ms)

    # Compute accurate daily ref_price via cached 5-min Futures daily move
    ref_price = price
    with _GLOBAL_CACHE_LOCK:
        cached_ref = _SPOT_METAL_REF_CACHE.get(canon)
    if cached_ref and cached_ref[0] > now_ts and cached_ref[1] > 0:
        ref_price = cached_ref[1]
    else:
        y_fut = "SI=F" if canon == "XAGUSD" else "GC=F"
        yq = fetch_yahoo_quote(canon, y_fut)
        if yq and float(yq.get("close") or 0) > 0 and float(yq.get("ref_price") or 0) > 0:
            fut_delta = float(yq["close"]) - float(yq["ref_price"])
            est_ref = price - fut_delta
            if est_ref > 0:
                ref_price = est_ref
                with _GLOBAL_CACHE_LOCK:
                    _SPOT_METAL_REF_CACHE[canon] = (now_ts + 300.0, ref_price)

    diff = price - ref_price
    pct = (diff / ref_price * 100.0) if ref_price > 0 else 0.0
    return {
        "symbol": orig_sym,
        "close": round(price, 2),
        "open": round(ref_price, 2),
        "high": round(max(price, ref_price), 2),
        "low": round(min(price, ref_price), 2),
        "volume": 0.0,
        "timestamp": ts_ms,
        "ref_price": round(ref_price, 2),
        "change": round(diff, 2),
        "pct_change": round(pct, 2),
    }


def fetch_yahoo_quote(symbol: str, yahoo_sym: str) -> Optional[dict]:
    """Fetch fast latest quote for a single Yahoo Finance symbol."""
    enc_sym = urllib.parse.quote(yahoo_sym, safe="")
    for host in ("https://query1.finance.yahoo.com", "https://query2.finance.yahoo.com"):
        url = f"{host}/v8/finance/chart/{enc_sym}?interval=1d&range=5d"
        try:
            data = http_get_json(url, headers=_HTTP_HEADERS, timeout=5)
            res_list = (data.get("chart") or {}).get("result") or []
            if not res_list:
                continue
            r0 = res_list[0]
            meta = r0.get("meta") or {}
            price = meta.get("regularMarketPrice")
            if price is None:
                continue
            import math
            price = float(price)
            if not math.isfinite(price) or price <= 0:
                continue
            prev_close = meta.get("chartPreviousClose") or meta.get("previousClose") or price
            # Prefer penultimate daily bar close if available for true 1-day change
            # Guard FX/Futures rollover where last forming bar has close=None
            quotes = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
            q_ts = r0.get("timestamp") or []
            raw_closes = quotes.get("close") or []
            valid_pairs = [(int(q_ts[idx]) if idx < len(q_ts) else 0, float(x)) for idx, x in enumerate(raw_closes) if x is not None and math.isfinite(float(x)) and float(x) > 0]
            closes = [p[1] for p in valid_pairs]
            opens = [float(x) for x in (quotes.get("open") or []) if x is not None and math.isfinite(float(x))]
            highs = [float(x) for x in (quotes.get("high") or []) if x is not None and math.isfinite(float(x))]
            lows = [float(x) for x in (quotes.get("low") or []) if x is not None and math.isfinite(float(x))]
            vols = [float(x) for x in (quotes.get("volume") or []) if x is not None and math.isfinite(float(x)) and float(x) >= 0]
            ts_sec = int(meta.get("regularMarketTime") or time.time())
            if raw_closes and raw_closes[-1] is None and valid_pairs:
                last_valid_day = valid_pairs[-1][0] // 86400
                cur_mkt_day = ts_sec // 86400
                if len(closes) >= 2 and last_valid_day >= cur_mkt_day:
                    prev_close = closes[-2]
                else:
                    prev_close = closes[-1]
            elif len(closes) >= 2:
                prev_close = closes[-2]
            else:
                prev_close = float(prev_close)
            if not math.isfinite(prev_close) or prev_close <= 0:
                prev_close = price

            open_p = float(opens[-1]) if opens else price
            high_p = float(meta.get("regularMarketDayHigh") or (highs[-1] if highs else price))
            low_p = float(meta.get("regularMarketDayLow") or (lows[-1] if lows else price))
            vol = float(meta.get("regularMarketVolume") or (vols[-1] if vols else 0))
            if not math.isfinite(high_p) or high_p <= 0:
                high_p = price
            if not math.isfinite(low_p) or low_p <= 0:
                low_p = price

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
    with _GLOBAL_CACHE_LOCK:
        cached = _YAHOO_SEARCH_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return list(cached[1])

    url = (
        "https://query1.finance.yahoo.com/v1/finance/search"
        f"?q={urllib.parse.quote(q)}&quotesCount=10&newsCount=0&enableFuzzyQuery=false"
    )
    results: List[Dict[str, str]] = []
    fetch_ok = False
    try:
        data = http_get_json(url, headers=_HTTP_HEADERS, timeout=3)
        fetch_ok = True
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

    if fetch_ok:
        with _GLOBAL_CACHE_LOCK:
            _YAHOO_SEARCH_CACHE[cache_key] = (now + 300, results)
            if len(_YAHOO_SEARCH_CACHE) > _MAX_YAHOO_SEARCH_CACHE:
                oldest = sorted(_YAHOO_SEARCH_CACHE.items(), key=lambda kv: kv[1][0])[:64]
                for ok_k, _ in oldest:
                    _YAHOO_SEARCH_CACHE.pop(ok_k, None)
    return results
