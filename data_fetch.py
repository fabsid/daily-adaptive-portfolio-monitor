"""
Daily data fetch layer — Step 1 of the Daily Adaptive Portfolio Monitor.

Run this manually each day (later: from a scheduler) with:
    python3 data_fetch.py

What it does, in order:
    1. Check whether today is an NSE trading day. If not, exit cleanly
       (no error — a holiday is an expected outcome, not a failure).
    2. For each configured ticker, fetch new rows since the last cached
       date and append them to that ticker's CSV (never overwrite history).
    3. Run a basic sanity check on new rows (catch the kind of data glitch
       you already hit with GOLDBEES in the backtest project).
    4. Write a timestamped log entry summarising what happened, per ticker,
       so a failed run is diagnosable without re-running with a debugger.

Design principle carried over from the concept discussion: a fetch failure
for one ticker must never stop the others, and must never corrupt existing
history. Every write is append + dedupe, never overwrite-from-scratch.
"""

import sys
import logging
from datetime import datetime, timedelta

import pandas as pd
import yfinance as yf
import pandas_market_calendars as mcal

import config


def setup_logging() -> None:
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)
    log_file = config.LOG_DIR / f"{datetime.now():%Y-%m-%d}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.FileHandler(log_file), logging.StreamHandler(sys.stdout)],
    )


def is_trading_day(date: pd.Timestamp) -> bool:
    """True if `date` is an NSE trading day (handles weekends + holidays)."""
    nse = mcal.get_calendar(config.EXCHANGE_CALENDAR)
    schedule = nse.schedule(start_date=date, end_date=date)
    return not schedule.empty


def load_existing(ticker_name: str) -> pd.DataFrame:
    """Load cached history for a ticker, or an empty frame if none exists."""
    path = config.PRICES_DIR / f"{ticker_name}.csv"
    if path.exists():
        return pd.read_csv(path, parse_dates=["Date"], index_col="Date")
    return pd.DataFrame()


def fetch_new_rows(ticker_symbol: str, since: pd.Timestamp | None) -> pd.DataFrame:
    """
    Fetch rows from `since` (exclusive) to today. If `since` is None (first
    run for this ticker), pull 2 years of history as a starting backfill.
    """
    start = (since + timedelta(days=1)) if since is not None else (
        pd.Timestamp.today() - timedelta(days=730)
    )
    df = yf.download(
        ticker_symbol,
        start=start.strftime("%Y-%m-%d"),
        progress=False,
        auto_adjust=True,
    )
    if df.empty:
        return df
    # yfinance sometimes returns MultiIndex columns for a single ticker
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.index.name = "Date"
    return df


def sanity_check(ticker_name: str, df: pd.DataFrame) -> list[str]:
    """
    Flag suspicious rows without blocking the write — same lesson as the
    GOLDBEES glitch in the backtest project: bad data slips in silently,
    so log a warning a human can review rather than silently trusting it.
    """
    warnings = []
    if df.empty or "Close" not in df.columns:
        return warnings
    daily_return = df["Close"].pct_change().abs()
    suspicious = daily_return[daily_return > 0.15]  # >15% single-day move
    for date, move in suspicious.items():
        warnings.append(
            f"{ticker_name}: {date.date()} moved {move:.1%} in one day — verify, don't assume error"
        )
    return warnings


def update_ticker(ticker_name: str, ticker_symbol: str) -> dict:
    """Fetch, dedupe-append, and persist history for one ticker. Never raises."""
    result = {"ticker": ticker_name, "status": "ok", "new_rows": 0, "warnings": []}
    try:
        existing = load_existing(ticker_name)
        last_date = existing.index.max() if not existing.empty else None

        today = pd.Timestamp.today().normalize()
        if last_date is not None and last_date.normalize() >= today:
            # Already have today's (or a future-dated, e.g. tz edge case) row.
            # Nothing to fetch — asking yfinance for start=tomorrow would be
            # an invalid range, not a real "no data" case, so skip it entirely.
            result["status"] = "no_new_data"
            return result

        new_data = fetch_new_rows(ticker_symbol, last_date)
        if new_data.empty:
            result["status"] = "no_new_data"
            return result

        combined = pd.concat([existing, new_data])
        combined = combined[~combined.index.duplicated(keep="last")].sort_index()

        result["warnings"] = sanity_check(ticker_name, new_data)
        result["new_rows"] = len(new_data)

        config.PRICES_DIR.mkdir(parents=True, exist_ok=True)
        combined.to_csv(config.PRICES_DIR / f"{ticker_name}.csv")

    except Exception as e:
        result["status"] = f"error: {e}"
    return result


def run_daily_fetch() -> None:
    setup_logging()
    today = pd.Timestamp.today().normalize()

    if not is_trading_day(today):
        logging.info(f"{today.date()} is not an NSE trading day. Skipping fetch.")
        return

    now_ist_hour = datetime.now().hour  # NOTE: assumes host clock is IST; see README
    if now_ist_hour < 15:
        logging.warning(
            "Running before NSE close (15:30 IST) — today's bar may be incomplete "
            "or missing. Consider re-running after close."
        )

    logging.info(f"Starting daily fetch for {len(config.TICKERS)} tickers...")
    results = [update_ticker(name, symbol) for name, symbol in config.TICKERS.items()]

    for r in results:
        logging.info(f"  {r['ticker']}: status={r['status']} new_rows={r['new_rows']}")
        for w in r["warnings"]:
            logging.warning(f"    {w}")

    failed = [r for r in results if r["status"].startswith("error")]
    if failed:
        logging.error(f"{len(failed)} ticker(s) failed this run: {[r['ticker'] for r in failed]}")
    else:
        logging.info("Daily fetch completed successfully for all tickers.")


if __name__ == "__main__":
    run_daily_fetch()