"""
Iron Condor Strategy
────────────────────
Structure : Sell OTM CE + Buy further OTM CE + Sell OTM PE + Buy further OTM PE
Market view : Neutral / sideways
Best when  : VIX is low-medium (<18), market has no strong trend
Risk       : Defined. Max loss = wing width - net premium collected
Profit     : Net premium collected when spot stays between short strikes at expiry

Entry rules:
  - VIX < 18
  - DTE ~30 days
  - Sell ~20-delta strikes on both sides
  - Buy 500-pt wings for protection

Exit rules:
  - Close at 50% profit (standard theta decay target)
  - Close at 2x loss (stop loss)
  - Close at DTE ≤ 5 (avoid gamma risk)
"""

from datetime import datetime
from typing import List
import pandas as pd

from strategies.base import BaseStrategy, Leg, Trade
from data.processor import get_strike_by_delta, get_strike_nearest


class IronCondor(BaseStrategy):
    def should_enter(self, spot: float, vix: float, indicators: dict, dte: int) -> bool:
        # Only trade when VIX is below threshold (low volatility = premium selling is safer)
        if vix > self.config.get("vix_max", 18):
            return False
        # Need enough DTE to collect meaningful premium
        if dte < self.config.get("dte_entry", 25):
            return False
        return True

    def build_legs(self, spot: float, vix: float, expiry: datetime,
                   instruments_df: pd.DataFrame, dte: int) -> List[Leg]:
        delta   = self.config.get("short_delta", 0.20)
        width   = self.config.get("wing_width", 500)

        # Find short strikes (~20 delta)
        short_ce = get_strike_by_delta(spot, dte, vix, delta, "CE")
        short_pe = get_strike_by_delta(spot, dte, vix, delta, "PE")

        # Long strikes (wings)
        long_ce  = short_ce + width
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

        lots = 1  # Risk manager will override

        legs = [
            Leg(strike=short_ce, option_type="CE", action="SELL", lots=lots,
                entry_price=find_price(short_ce, "CE"),
                instrument_token=find_token(short_ce, "CE")),
            Leg(strike=long_ce,  option_type="CE", action="BUY",  lots=lots,
                entry_price=find_price(long_ce, "CE"),
                instrument_token=find_token(long_ce, "CE")),
            Leg(strike=short_pe, option_type="PE", action="SELL", lots=lots,
                entry_price=find_price(short_pe, "PE"),
                instrument_token=find_token(short_pe, "PE")),
            Leg(strike=long_pe,  option_type="PE", action="BUY",  lots=lots,
                entry_price=find_price(long_pe, "PE"),
                instrument_token=find_token(long_pe, "PE")),
        ]
        return legs

    def calculate_max_values(self, legs: List[Leg], lot_size: int = 75) -> tuple[float, float]:
        """Returns (max_profit, max_loss) for the condor."""
        ce_sell = next((l for l in legs if l.option_type=="CE" and l.action=="SELL"), None)
        ce_buy  = next((l for l in legs if l.option_type=="CE" and l.action=="BUY"),  None)
        pe_sell = next((l for l in legs if l.option_type=="PE" and l.action=="SELL"), None)
        pe_buy  = next((l for l in legs if l.option_type=="PE" and l.action=="BUY"),  None)

        if not all([ce_sell, ce_buy, pe_sell, pe_buy]):
            return 0, 0

        net_premium = (
            ce_sell.entry_price - ce_buy.entry_price +
            pe_sell.entry_price - pe_buy.entry_price
        ) * lot_size

        ce_width = (ce_buy.strike - ce_sell.strike) * lot_size
        max_loss = ce_width - net_premium  # symmetric condor

        return net_premium, max_loss
