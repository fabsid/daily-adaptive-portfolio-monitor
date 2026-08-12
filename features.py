"""
Feature engineering — Step 2 of the Daily Adaptive Portfolio Monitor.

HARD RULE for every function in this file: a feature value for date T must
be computable using only rows with date <= T. No centered windows, no
forward fills that reach into the future, no full-series normalization.
Breaking this rule doesn't crash anything — it just quietly invalidates
every backtest and live prediction built on top of it.

Run standalone to build features for all tracked tickers:
    python3 features.py
"""

import logging
import numpy as np
import pandas as pd

import config


def compute_log_returns(prices: pd.Series) -> pd.Series:
    """Log return: additive across time — the right choice for a single
    asset's own time series (regime model, volatility model)."""
    return np.log(prices / prices.shift(1))


def compute_simple_returns(prices: pd.Series) -> pd.Series:
    """Simple return: additive across assets — the right choice whenever
    returns from different instruments get combined (the allocator)."""
    return prices.pct_change()


def compute_rolling_volatility(log_returns: pd.Series, window: int) -> pd.Series:
    """
    Trailing realized volatility: std dev of log returns over the past
    `window` days, annualised. pandas .rolling(window) is trailing by
    default (uses [t-window+1, t]) — do not add center=True here.
    """
    daily_vol = log_returns.rolling(window=window, min_periods=window).std()
    return daily_vol * np.sqrt(252)  # annualise assuming ~252 trading days/year


def compute_momentum(prices: pd.Series, window: int) -> pd.Series:
    """Trailing cumulative return over the past `window` days."""
    return prices.pct_change(periods=window)


def build_features_for_ticker(ticker_name: str) -> pd.DataFrame:
    """Load one ticker's cached prices and compute its full feature set."""
    path = config.PRICES_DIR / f"{ticker_name}.csv"
    df = pd.read_csv(path, parse_dates=["Date"], index_col="Date")

    features = pd.DataFrame(index=df.index)
    features["close"] = df["Close"]
    features["log_return"] = compute_log_returns(df["Close"])
    features["simple_return"] = compute_simple_returns(df["Close"])

    for w in (5, 20):
        features[f"log_return_lag{w}d"] = features["log_return"].shift(w)
        features[f"realized_vol_{w}d"] = compute_rolling_volatility(features["log_return"], w)
        features[f"momentum_{w}d"] = compute_momentum(df["Close"], w)

    return features


def build_all_features() -> dict[str, pd.DataFrame]:
    """Build and persist features for every ticker in config.TICKERS."""
    config.DATA_DIR.joinpath("features").mkdir(parents=True, exist_ok=True)
    all_features = {}
    for ticker_name in config.TICKERS:
        try:
            feats = build_features_for_ticker(ticker_name)
            out_path = config.DATA_DIR / "features" / f"{ticker_name}_features.csv"
            feats.to_csv(out_path)
            all_features[ticker_name] = feats
            logging.info(
                f"{ticker_name}: {len(feats)} rows, "
                f"{feats.dropna().shape[0]} usable after warmup (rolling windows create NaN at the start)"
            )
        except FileNotFoundError:
            logging.error(f"{ticker_name}: no price data found — run data_fetch.py first")
    return all_features


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    build_all_features()