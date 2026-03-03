"""
Data Fetcher: Pulls historical NIFTY spot + options chain data from Kite Connect.
"""

import os
import time
import logging
import pandas as pd
from datetime import datetime, timedelta
from kiteconnect import KiteConnect
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)


def get_kite() -> KiteConnect:
    kite = KiteConnect(api_key=os.getenv("KITE_API_KEY"))
    kite.set_access_token(os.getenv("KITE_ACCESS_TOKEN"))
    return kite


def fetch_spot_history(from_date: str, to_date: str, interval: str = "day") -> pd.DataFrame:
    """Fetch NIFTY 50 spot index historical data."""
    kite = get_kite()
    # NIFTY 50 instrument token
    instrument_token = 256265
    data = kite.historical_data(
        instrument_token=instrument_token,
        from_date=from_date,
        to_date=to_date,
        interval=interval,
    )
    df = pd.DataFrame(data)
    df["date"] = pd.to_datetime(df["date"])
    df.set_index("date", inplace=True)
    logger.info(f"Fetched {len(df)} spot candles from {from_date} to {to_date}")
    return df


def fetch_instruments() -> pd.DataFrame:
    """Download full NFO instrument list and filter NIFTY options."""
    kite = get_kite()
    instruments = kite.instruments("NFO")
    df = pd.DataFrame(instruments)
    nifty_opts = df[
        (df["name"] == "NIFTY") &
        (df["instrument_type"].isin(["CE", "PE"]))
    ].copy()
    nifty_opts["expiry"] = pd.to_datetime(nifty_opts["expiry"])
    logger.info(f"Found {len(nifty_opts)} NIFTY option contracts")
    return nifty_opts


def get_nearest_expiry(instruments: pd.DataFrame, from_date: datetime, dte: int = 30) -> datetime:
    """Find the expiry closest to `dte` days from from_date."""
    target = from_date + timedelta(days=dte)
    expiries = instruments["expiry"].unique()
    future_expiries = sorted([e for e in expiries if e >= pd.Timestamp(from_date)])
    for exp in future_expiries:
        if (exp - pd.Timestamp(from_date)).days >= dte - 5:
            return exp
    return future_expiries[-1] if future_expiries else None


def fetch_option_history(
    instrument_token: int,
    from_date: str,
    to_date: str,
    interval: str = "day"
) -> pd.DataFrame:
    """Fetch historical data for a single option contract."""
    kite = get_kite()
    try:
        data = kite.historical_data(
            instrument_token=instrument_token,
            from_date=from_date,
            to_date=to_date,
            interval=interval,
        )
        df = pd.DataFrame(data)
        if df.empty:
            return pd.DataFrame()
        df["date"] = pd.to_datetime(df["date"])
        df.set_index("date", inplace=True)
        return df
    except Exception as e:
        logger.warning(f"Failed to fetch token {instrument_token}: {e}")
        time.sleep(0.5)
        return pd.DataFrame()


def fetch_vix_history(from_date: str, to_date: str) -> pd.DataFrame:
    """Fetch India VIX historical data."""
    kite = get_kite()
    # India VIX instrument token
    instrument_token = 264969
    try:
        data = kite.historical_data(
            instrument_token=instrument_token,
            from_date=from_date,
            to_date=to_date,
            interval="day",
        )
        df = pd.DataFrame(data)
        df["date"] = pd.to_datetime(df["date"])
        df.set_index("date", inplace=True)
        return df[["close"]].rename(columns={"close": "vix"})
    except Exception as e:
        logger.warning(f"Could not fetch VIX: {e}")
        return pd.DataFrame()


def get_live_quote(symbol: str = "NSE:NIFTY 50") -> dict:
    """Get live quote for NIFTY spot."""
    kite = get_kite()
    quote = kite.quote([symbol])
    return quote.get(symbol, {})


def get_live_option_chain(expiry: datetime, spot: float, width: int = 1000) -> pd.DataFrame:
    """
    Fetch live quotes for NIFTY options around the current spot.
    Returns strikes within `width` points of spot.
    """
    kite = get_kite()
    instruments = fetch_instruments()
    exp_opts = instruments[instruments["expiry"] == pd.Timestamp(expiry)].copy()

    # Filter strikes near spot
    exp_opts = exp_opts[
        (exp_opts["strike"] >= spot - width) &
        (exp_opts["strike"] <= spot + width)
    ]

    tokens = exp_opts["instrument_token"].tolist()
    symbols = [f"NFO:{row['tradingsymbol']}" for _, row in exp_opts.iterrows()]

    # Kite quote accepts max 500 instruments
    quotes = {}
    for i in range(0, len(symbols), 500):
        batch = symbols[i:i+500]
        quotes.update(kite.quote(batch))

    rows = []
    for _, row in exp_opts.iterrows():
        sym = f"NFO:{row['tradingsymbol']}"
        q = quotes.get(sym, {})
        rows.append({
            "tradingsymbol": row["tradingsymbol"],
            "instrument_token": row["instrument_token"],
            "strike": row["strike"],
            "type": row["instrument_type"],
            "expiry": row["expiry"],
            "last_price": q.get("last_price", 0),
            "oi": q.get("oi", 0),
            "volume": q.get("volume", 0),
            "iv": q.get("Greeks", {}).get("iv", None) if q else None,
        })

    return pd.DataFrame(rows)
