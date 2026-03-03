"""
Backtesting Engine
──────────────────
Simulates strategy performance on historical NIFTY options data.
Uses simplified premium estimation (Black-Scholes) when live option prices
are unavailable for past dates (Kite only stores ~1 yr of options history).
"""

import logging
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
from typing import List, Type

from strategies.base import BaseStrategy, Trade, Leg
from data.processor import add_indicators, get_strike_by_delta
from backtester.metrics import compute_metrics

logger = logging.getLogger(__name__)

LOT_SIZE = 75


def bs_price(spot: float, strike: float, T: float, sigma: float,
             r: float, option_type: str) -> float:
    """Black-Scholes option price."""
    from scipy.stats import norm
    if T <= 0 or sigma <= 0:
        intrinsic = max(0, spot - strike) if option_type == "CE" else max(0, strike - spot)
        return intrinsic
    d1 = (np.log(spot / strike) + (r + 0.5 * sigma**2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)
    if option_type == "CE":
        return spot * norm.cdf(d1) - strike * np.exp(-r * T) * norm.cdf(d2)
    else:
        return strike * np.exp(-r * T) * norm.cdf(-d2) - spot * norm.cdf(-d1)


class BacktestEngine:
    def __init__(self, strategy: BaseStrategy, spot_df: pd.DataFrame,
                 vix_df: pd.DataFrame, capital: float = 1_000_000):
        self.strategy  = strategy
        self.spot_df   = add_indicators(spot_df)
        self.vix_df    = vix_df
        self.capital   = capital
        self.trades: List[Trade] = []
        self.equity_curve: List[dict] = []

    def _get_vix(self, date: pd.Timestamp) -> float:
        try:
            return float(self.vix_df.loc[:date].iloc[-1]["vix"])
        except Exception:
            return 15.0

    def _get_indicators(self, date: pd.Timestamp) -> dict:
        row = self.spot_df.loc[:date].iloc[-1]
        return {k: float(row[k]) for k in ["ema_20", "ema_50", "ema_200",
                                            "rsi_14", "atr_14", "bb_upper",
                                            "bb_lower", "hist_vol_20"]}

    def _next_monthly_expiry(self, from_date: datetime) -> datetime:
        """Return the last Thursday of the month >= from_date + dte days."""
        target = from_date + timedelta(days=25)
        # Move to last Thursday of that month
        year, month = target.year, target.month
        # Find last Thursday
        last_day = datetime(year, month % 12 + 1, 1) - timedelta(days=1) \
            if month < 12 else datetime(year + 1, 1, 1) - timedelta(days=1)
        offset = (last_day.weekday() - 3) % 7
        last_thu = last_day - timedelta(days=offset)
        return last_thu

    def _estimate_premium(self, spot: float, strike: float, dte: int,
                          vix: float, option_type: str) -> float:
        """Estimate option premium using BS."""
        sigma = vix / 100
        T = dte / 365
        return bs_price(spot, strike, T, sigma, 0.065, option_type)

    def _simulate_leg_exit(self, leg: Leg, spot: float, dte_left: int,
                           vix: float) -> float:
        """Estimate exit price for a leg."""
        return self._estimate_premium(spot, leg.strike, dte_left, vix, leg.option_type)

    def run(self, from_date: str, to_date: str) -> dict:
        logger.info(f"Backtesting {self.strategy.name} from {from_date} to {to_date}")

        dates = self.spot_df.loc[from_date:to_date].index
        open_trade: Trade | None = None
        cumulative_pnl = 0.0
        max_capital = self.capital

        for date in dates:
            row  = self.spot_df.loc[date]
            spot = float(row["close"])
            vix  = self._get_vix(date)
            indic = self._get_indicators(date)

            # ── Manage open trade ──────────────────────────────────────────
            if open_trade:
                dte_left = max(0, (open_trade.expiry - date.to_pydatetime()).days)
                current_val = sum(
                    self._simulate_leg_exit(leg, spot, dte_left, vix)
                    for leg in open_trade.legs
                )
                net_entry = sum(
                    leg.entry_price * (-1 if leg.action == "BUY" else 1)
                    for leg in open_trade.legs
                )
                should_exit, reason = self.strategy.should_exit(
                    open_trade, current_val, dte_left
                )
                if should_exit or date >= pd.Timestamp(open_trade.expiry):
                    for leg in open_trade.legs:
                        leg.exit_price = self._simulate_leg_exit(leg, spot, dte_left, vix)
                    open_trade.exit_date   = date.to_pydatetime()
                    open_trade.exit_reason = reason or "expiry"
                    open_trade.status      = "CLOSED"
                    trade_pnl = sum(
                        (leg.entry_price - leg.exit_price) * leg.lots * LOT_SIZE *
                        (-1 if leg.action == "BUY" else 1)
                        for leg in open_trade.legs
                    )
                    cumulative_pnl += trade_pnl
                    self.trades.append(open_trade)
                    open_trade = None
                    logger.debug(f"  Closed trade on {date.date()} | reason={reason} | PnL=₹{trade_pnl:,.0f}")

            # ── Check for new entry ────────────────────────────────────────
            if not open_trade:
                expiry = self._next_monthly_expiry(date.to_pydatetime())
                dte    = (expiry - date.to_pydatetime()).days
                if self.strategy.should_enter(spot, vix, indic, dte):
                    legs = self._build_simulated_legs(spot, vix, expiry, dte)
                    if legs:
                        # Position size from risk manager
                        from risk.manager import RiskManager
                        rm = RiskManager(self.capital)
                        max_loss = rm.calculate_max_loss(legs, LOT_SIZE)
                        lots     = rm.calculate_lots(max_loss)
                        for leg in legs:
                            leg.lots = lots

                        open_trade = Trade(
                            strategy_name = self.strategy.name,
                            entry_date    = date.to_pydatetime(),
                            expiry        = expiry,
                            legs          = legs,
                            spot_at_entry = spot,
                            vix_at_entry  = vix,
                        )
                        open_trade.max_profit = sum(
                            leg.entry_price * leg.lots * LOT_SIZE *
                            (-1 if leg.action == "BUY" else 1)
                            for leg in legs
                        )
                        logger.debug(f"  Entered {self.strategy.name} on {date.date()} | spot={spot} | vix={vix:.1f}")

            self.equity_curve.append({
                "date": date,
                "cumulative_pnl": cumulative_pnl,
                "equity": self.capital + cumulative_pnl,
                "spot": spot,
                "vix": vix,
            })
            max_capital = max(max_capital, self.capital + cumulative_pnl)

        return compute_metrics(self.trades, self.equity_curve, self.capital)

    def _build_simulated_legs(self, spot: float, vix: float,
                              expiry: datetime, dte: int) -> list:
        """Build legs using BS-estimated prices (no live chain needed for backtesting)."""
        config = self.strategy.config
        legs = []

        if self.strategy.name == "IronCondor":
            d = config.get("short_delta", 0.20)
            w = config.get("wing_width", 500)
            sc = get_strike_by_delta(spot, dte, vix, d, "CE")
            lc = sc + w
            sp = get_strike_by_delta(spot, dte, vix, d, "PE")
            lp = sp - w
            legs = [
                Leg(sc, "CE", "SELL", 1, self._estimate_premium(spot, sc, dte, vix, "CE")),
                Leg(lc, "CE", "BUY",  1, self._estimate_premium(spot, lc, dte, vix, "CE")),
                Leg(sp, "PE", "SELL", 1, self._estimate_premium(spot, sp, dte, vix, "PE")),
                Leg(lp, "PE", "BUY",  1, self._estimate_premium(spot, lp, dte, vix, "PE")),
            ]
        elif self.strategy.name == "BullPutSpread":
            d = config.get("short_delta", 0.30)
            w = config.get("width", 200)
            sp = get_strike_by_delta(spot, dte, vix, d, "PE")
            lp = sp - w
            legs = [
                Leg(sp, "PE", "SELL", 1, self._estimate_premium(spot, sp, dte, vix, "PE")),
                Leg(lp, "PE", "BUY",  1, self._estimate_premium(spot, lp, dte, vix, "PE")),
            ]
        elif self.strategy.name == "BearCallSpread":
            d = config.get("short_delta", 0.30)
            w = config.get("width", 200)
            sc = get_strike_by_delta(spot, dte, vix, d, "CE")
            lc = sc + w
            legs = [
                Leg(sc, "CE", "SELL", 1, self._estimate_premium(spot, sc, dte, vix, "CE")),
                Leg(lc, "CE", "BUY",  1, self._estimate_premium(spot, lc, dte, vix, "CE")),
            ]

        # Filter out legs with zero/negative premium
        min_prem = config.get("min_premium", 10)
        net = sum(l.entry_price * (-1 if l.action=="BUY" else 1) for l in legs)
        if net < min_prem:
            return []
        return legs
