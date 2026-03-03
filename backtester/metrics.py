"""
Performance Metrics for Backtesting Results.
"""

import numpy as np
import pandas as pd
from typing import List
from strategies.base import Trade

LOT_SIZE = 75


def compute_metrics(trades: List[Trade], equity_curve: list, capital: float) -> dict:
    if not trades:
        return {"error": "No trades generated in the backtest period."}

    closed = [t for t in trades if t.status == "CLOSED"]
    if not closed:
        return {"error": "No closed trades found."}

    pnls = []
    for t in closed:
        pnl = sum(
            (leg.entry_price - leg.exit_price) * leg.lots * LOT_SIZE *
            (-1 if leg.action == "BUY" else 1)
            for leg in t.legs
        )
        pnls.append(pnl)

    pnls = np.array(pnls)
    winners = pnls[pnls > 0]
    losers  = pnls[pnls < 0]

    eq_df = pd.DataFrame(equity_curve).set_index("date")
    eq_df["returns"] = eq_df["equity"].pct_change().fillna(0)

    # Drawdown
    eq_df["peak"]     = eq_df["equity"].cummax()
    eq_df["drawdown"] = (eq_df["equity"] - eq_df["peak"]) / eq_df["peak"] * 100
    max_drawdown      = float(eq_df["drawdown"].min())

    # Sharpe (annualized, daily returns)
    mean_ret  = eq_df["returns"].mean()
    std_ret   = eq_df["returns"].std()
    sharpe    = (mean_ret / std_ret * np.sqrt(252)) if std_ret > 0 else 0

    # Monthly P&L
    eq_df["month"] = eq_df.index.to_period("M")
    monthly_pnl = eq_df.groupby("month")["cumulative_pnl"].last().diff().fillna(
        eq_df.groupby("month")["cumulative_pnl"].last().iloc[0]
    )

    # Exit reason breakdown
    reasons = {}
    for t in closed:
        r = t.exit_reason
        reasons[r] = reasons.get(r, 0) + 1

    return {
        "summary": {
            "total_trades"       : len(closed),
            "winners"            : len(winners),
            "losers"             : len(losers),
            "win_rate_pct"       : round(len(winners) / len(closed) * 100, 1),
            "total_pnl"          : round(float(pnls.sum()), 2),
            "total_pnl_pct"      : round(float(pnls.sum()) / capital * 100, 2),
            "avg_pnl_per_trade"  : round(float(pnls.mean()), 2),
            "avg_winner"         : round(float(winners.mean()), 2) if len(winners) else 0,
            "avg_loser"          : round(float(losers.mean()), 2)  if len(losers)  else 0,
            "best_trade"         : round(float(pnls.max()), 2),
            "worst_trade"        : round(float(pnls.min()), 2),
            "profit_factor"      : round(float(winners.sum() / abs(losers.sum())), 2)
                                   if len(losers) else float("inf"),
            "max_drawdown_pct"   : round(max_drawdown, 2),
            "sharpe_ratio"       : round(sharpe, 2),
        },
        "monthly_pnl"   : monthly_pnl.to_dict(),
        "exit_reasons"  : reasons,
        "equity_curve"  : eq_df[["equity", "drawdown"]].reset_index().to_dict("records"),
        "trades"        : [_trade_to_dict(t, pnl)
                           for t, pnl in zip(closed, pnls.tolist())],
    }


def _trade_to_dict(trade: Trade, pnl: float) -> dict:
    return {
        "strategy"    : trade.strategy_name,
        "entry_date"  : str(trade.entry_date.date()),
        "exit_date"   : str(trade.exit_date.date()) if trade.exit_date else "",
        "expiry"      : str(trade.expiry.date()),
        "spot_entry"  : trade.spot_at_entry,
        "vix_entry"   : trade.vix_at_entry,
        "exit_reason" : trade.exit_reason,
        "pnl"         : round(pnl, 2),
        "legs"        : [
            {
                "strike"      : l.strike,
                "type"        : l.option_type,
                "action"      : l.action,
                "lots"        : l.lots,
                "entry_price" : l.entry_price,
                "exit_price"  : l.exit_price,
            }
            for l in trade.legs
        ],
    }
