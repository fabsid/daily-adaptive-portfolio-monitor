"""
Configuration for the Daily Adaptive Portfolio Monitor.

Keep this small and explicit — every value here is a design decision you
should be able to explain, not a default you copy-pasted.
"""

from pathlib import Path

# --- Instruments to track --------------------------------------------------
# Keep this list small at first (3-5). NSE tickers need the ".NS" suffix for
# yfinance; indices use "^" (e.g. Nifty 50 = ^NSEI, India VIX = ^INDIAVIX).
TICKERS = {
    "NIFTY50": "^NSEI",
    "INDIA_VIX": "^INDIAVIX",
    "GOLD": "GOLDBEES.NS",
    "LIQUID": "LIQUIDBEES.NS",
}

# --- Storage -----------------------------------------------------------
# All data lives under DATA_DIR. Each ticker gets its own append-only CSV
# so a corrupt/failed fetch for one instrument never touches the others.
DATA_DIR = Path(__file__).parent / "data"
PRICES_DIR = DATA_DIR / "prices"
LOG_DIR = DATA_DIR / "logs"

# --- Trading calendar ----------------------------------------------------
# 'NSE' is a valid exchange calendar in pandas_market_calendars.
EXCHANGE_CALENDAR = "NSE"

# --- Fetch policy ----------------------------------------------------------
# NSE closes 15:30 IST. Running before this on a trading day risks pulling
# an incomplete/partial final bar from yfinance. We don't hard-block early
# runs (you may want to test the script anytime), but we DO warn loudly.
MARKET_CLOSE_IST = "15:30"