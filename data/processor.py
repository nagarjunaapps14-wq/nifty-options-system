"""
Data Processor: Adds technical indicators to spot data used by strategies.
"""

import numpy as np
import pandas as pd


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Add EMA, ATR, Bollinger Bands to OHLCV dataframe."""
    df = df.copy()
    df["ema_20"]  = df["close"].ewm(span=20, adjust=False).mean()
    df["ema_50"]  = df["close"].ewm(span=50, adjust=False).mean()
    df["ema_200"] = df["close"].ewm(span=200, adjust=False).mean()

    # ATR
    df["tr"] = np.maximum(
        df["high"] - df["low"],
        np.maximum(
            abs(df["high"] - df["close"].shift(1)),
            abs(df["low"]  - df["close"].shift(1))
        )
    )
    df["atr_14"] = df["tr"].ewm(span=14, adjust=False).mean()

    # Bollinger Bands (20, 2)
    df["bb_mid"]   = df["close"].rolling(20).mean()
    df["bb_std"]   = df["close"].rolling(20).std()
    df["bb_upper"] = df["bb_mid"] + 2 * df["bb_std"]
    df["bb_lower"] = df["bb_mid"] - 2 * df["bb_std"]
    df["bb_width"]  = (df["bb_upper"] - df["bb_lower"]) / df["bb_mid"]

    # RSI
    delta = df["close"].diff()
    gain  = delta.clip(lower=0).rolling(14).mean()
    loss  = (-delta.clip(upper=0)).rolling(14).mean()
    rs    = gain / loss.replace(0, np.nan)
    df["rsi_14"] = 100 - (100 / (1 + rs))

    # Trend
    df["trend"] = np.where(df["close"] > df["ema_20"], "UP", "DOWN")

    # Expected move (1 SD daily)
    df["daily_return"] = df["close"].pct_change()
    df["hist_vol_20"]  = df["daily_return"].rolling(20).std() * np.sqrt(252)

    return df.drop(columns=["tr", "daily_return"])


def get_strike_nearest(spot: float, step: int = 50) -> int:
    """Round spot to nearest strike step (NIFTY uses 50-point intervals)."""
    return round(spot / step) * step


def get_strike_by_delta(spot: float, days_to_expiry: int, vix: float,
                        target_delta: float, option_type: str) -> int:
    """
    Approximate strike for a target delta using Black-Scholes approximation.
    Uses VIX as proxy for implied volatility.
    """
    import scipy.stats as stats

    sigma = vix / 100
    T = days_to_expiry / 365
    r = 0.065  # risk-free rate

    # Binary search for strike matching target delta
    step = 50
    strikes = range(int(spot * 0.7), int(spot * 1.3), step)
    best_strike = None
    best_diff = float("inf")

    for K in strikes:
        if T <= 0 or sigma <= 0:
            return get_strike_nearest(spot)
        d1 = (np.log(spot / K) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
        if option_type == "CE":
            delta = stats.norm.cdf(d1)
        else:
            delta = stats.norm.cdf(d1) - 1  # negative for puts
            delta = abs(delta)

        diff = abs(delta - target_delta)
        if diff < best_diff:
            best_diff = diff
            best_strike = K

    return best_strike or get_strike_nearest(spot)
