"""
Bull Put Spread Strategy
─────────────────────────
Structure : Sell higher strike PE + Buy lower strike PE
Market view: Bullish to neutral
Best when : Market is above 20 EMA, VIX is moderate
Risk      : Defined. Max loss = spread width - net credit
Profit    : Net credit when NIFTY stays above short PE at expiry

Entry rules:
  - Spot > EMA_20 (bullish trend filter)
  - VIX < 20
  - DTE ~21 days
  - Sell ~30-delta PE
  - Buy 200-pt lower PE

Exit rules:
  - Close at 50% profit
  - Close at 2x loss
  - Close at DTE ≤ 5
"""

from datetime import datetime
from typing import List
import pandas as pd

from strategies.base import BaseStrategy, Leg
from data.processor import get_strike_by_delta


class BullPutSpread(BaseStrategy):
    def should_enter(self, spot: float, vix: float, indicators: dict, dte: int) -> bool:
        if vix > 20:
            return False
        if dte < self.config.get("dte_entry", 18):
            return False
        # Trend filter: only enter if price is above 20 EMA
        if self.config.get("trend_filter", True):
            ema_20 = indicators.get("ema_20", 0)
            if spot < ema_20:
                return False
        return True

    def build_legs(self, spot: float, vix: float, expiry: datetime,
                   instruments_df: pd.DataFrame, dte: int) -> List[Leg]:
        delta = self.config.get("short_delta", 0.30)
        width = self.config.get("width", 200)

        short_pe = get_strike_by_delta(spot, dte, vix, delta, "PE")
        long_pe  = short_pe - width

        def find_price(strike, opt_type):
            row = instruments_df[
                (instruments_df["strike"] == strike) &
                (instruments_df["type"]   == opt_type) &
                (instruments_df["expiry"] == pd.Timestamp(expiry))
            ]
            return float(row["last_price"].values[0]) if not row.empty else 0.0

        def find_token(strike, opt_type):
            row = instruments_df[
                (instruments_df["strike"] == strike) &
                (instruments_df["type"]   == opt_type) &
                (instruments_df["expiry"] == pd.Timestamp(expiry))
            ]
            return int(row["instrument_token"].values[0]) if not row.empty else 0

        legs = [
            Leg(strike=short_pe, option_type="PE", action="SELL", lots=1,
                entry_price=find_price(short_pe, "PE"),
                instrument_token=find_token(short_pe, "PE")),
            Leg(strike=long_pe,  option_type="PE", action="BUY",  lots=1,
                entry_price=find_price(long_pe, "PE"),
                instrument_token=find_token(long_pe, "PE")),
        ]
        return legs
