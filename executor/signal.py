"""
Signal Generator
────────────────
Evaluates all strategies against current market conditions and
returns actionable signals (ENTER / EXIT / HOLD).
"""

import logging
import pandas as pd
from datetime import datetime
from typing import List

from strategies.base import BaseStrategy, Trade
from strategies.iron_condor import IronCondor
from strategies.bull_put_spread import BullPutSpread
from strategies.bear_call_spread import BearCallSpread
from data.fetcher import get_live_quote, get_live_option_chain, get_kite, fetch_instruments
from data.fetcher import fetch_spot_history, fetch_vix_history
from data.processor import add_indicators
from risk.manager import RiskManager
import config

logger = logging.getLogger(__name__)


def build_strategies() -> List[BaseStrategy]:
    return [
        IronCondor(config.IRON_CONDOR),
        BullPutSpread(config.BULL_PUT_SPREAD),
        BearCallSpread(config.BEAR_CALL_SPREAD),
    ]


def get_current_state() -> dict:
    """Fetch live market state: spot, VIX, indicators."""
    quote = get_live_quote("NSE:NIFTY 50")
    spot  = quote.get("last_price", 0)

    # Recent spot history for indicators
    end   = datetime.now().strftime("%Y-%m-%d")
    start = (datetime.now() - pd.Timedelta(days=60)).strftime("%Y-%m-%d")
    spot_df = fetch_spot_history(start, end)
    vix_df  = fetch_vix_history(start, end)

    spot_df = add_indicators(spot_df)
    latest  = spot_df.iloc[-1]

    vix = float(vix_df.iloc[-1]["vix"]) if not vix_df.empty else 15.0

    return {
        "spot"      : spot,
        "vix"       : vix,
        "indicators": {k: float(latest[k]) for k in
                       ["ema_20", "ema_50", "ema_200", "rsi_14",
                        "atr_14", "bb_upper", "bb_lower"]},
    }


def get_next_expiry_dte() -> tuple[datetime, int]:
    """Get next monthly expiry and DTE."""
    from backtester.engine import BacktestEngine
    dummy = BacktestEngine.__new__(BacktestEngine)
    expiry = dummy._next_monthly_expiry(datetime.now())
    dte    = (expiry - datetime.now()).days
    return expiry, dte


def generate_signals(open_trades: List[Trade] | None = None) -> List[dict]:
    """
    Evaluate all strategies and return a list of signals:
    [{ "action": "ENTER"|"EXIT", "strategy": ..., "legs": ..., "reason": ... }]
    """
    signals = []
    state   = get_current_state()
    spot    = state["spot"]
    vix     = state["vix"]
    indic   = state["indicators"]
    expiry, dte = get_next_expiry_dte()

    logger.info(f"Signal scan | spot={spot} vix={vix:.1f} dte={dte} expiry={expiry.date()}")

    rm = RiskManager(
        capital             = config.TOTAL_CAPITAL,
        max_monthly_loss_pct= config.MAX_MONTHLY_LOSS_PCT,
        max_risk_per_trade_pct = config.MAX_RISK_PER_TRADE_PCT,
        max_positions       = config.MAX_CONCURRENT_POSITIONS,
    )

    strategies = build_strategies()

    # ── EXIT signals for open trades ──────────────────────────────────────
    if open_trades:
        instruments = fetch_instruments()
        for trade in open_trades:
            dte_left = max(0, (trade.expiry - datetime.now()).days)
            chain = get_live_option_chain(trade.expiry, spot)
            current_val = 0.0
            for leg in trade.legs:
                row = chain[
                    (chain["strike"] == leg.strike) &
                    (chain["type"]   == leg.option_type)
                ]
                price = float(row["last_price"].values[0]) if not row.empty else 0
                current_val += price * (-1 if leg.action == "BUY" else 1)

            strat = next((s for s in strategies if s.name == trade.strategy_name), None)
            if strat:
                should_exit, reason = strat.should_exit(trade, current_val, dte_left)
                if should_exit:
                    signals.append({
                        "action"  : "EXIT",
                        "strategy": trade.strategy_name,
                        "trade"   : trade,
                        "reason"  : reason,
                    })

    # ── ENTRY signals ─────────────────────────────────────────────────────
    allowed, reason = rm.is_trading_allowed()
    if not allowed:
        logger.warning(f"Entry blocked: {reason}")
        signals.append({"action": "BLOCKED", "reason": reason})
        return signals

    instruments = None  # Lazy load
    for strat in strategies:
        if strat.should_enter(spot, vix, indic, dte):
            if instruments is None:
                instruments = fetch_instruments()

            chain = get_live_option_chain(expiry, spot)
            legs  = strat.build_legs(spot, vix, expiry, chain, dte)
            if not legs:
                continue

            valid, msg = rm.validate_trade(legs)
            if valid:
                max_loss = rm.calculate_max_loss(legs)
                lots     = rm.calculate_lots(max_loss)
                for leg in legs:
                    leg.lots = lots

                signals.append({
                    "action"   : "ENTER",
                    "strategy" : strat.name,
                    "legs"     : legs,
                    "expiry"   : expiry,
                    "spot"     : spot,
                    "vix"      : vix,
                    "lots"     : lots,
                    "max_risk" : round(max_loss * lots, 2),
                    "reason"   : msg,
                })
                logger.info(f"ENTRY signal: {strat.name} | lots={lots} | risk=₹{max_loss*lots:,.0f}")
            else:
                logger.info(f"Entry rejected for {strat.name}: {msg}")

    return signals
