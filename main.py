"""
Main entry point — run backtest from CLI.

Usage:
  python main.py --strategy IronCondor --from 2024-01-01 --to 2025-01-01
  python main.py --strategy all --from 2023-01-01 --to 2025-01-01
"""

import argparse
import json
import logging
from datetime import datetime

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger(__name__)


def run_backtest(strategy_name: str, from_date: str, to_date: str, capital: float):
    from data.fetcher import fetch_spot_history, fetch_vix_history
    from backtester.engine import BacktestEngine
    from strategies.iron_condor import IronCondor
    from strategies.bull_put_spread import BullPutSpread
    from strategies.bear_call_spread import BearCallSpread
    import config

    logger.info(f"Fetching NIFTY spot data {from_date} → {to_date}...")
    spot_df = fetch_spot_history(from_date, to_date)
    vix_df  = fetch_vix_history(from_date, to_date)

    strat_map = {
        "IronCondor"    : IronCondor(config.IRON_CONDOR),
        "BullPutSpread" : BullPutSpread(config.BULL_PUT_SPREAD),
        "BearCallSpread": BearCallSpread(config.BEAR_CALL_SPREAD),
    }

    strategies = list(strat_map.values()) if strategy_name.lower() == "all" \
        else [strat_map[strategy_name]]

    for strat in strategies:
        logger.info(f"\n{'='*60}")
        logger.info(f"Strategy: {strat.name}")
        logger.info(f"{'='*60}")
        engine = BacktestEngine(strat, spot_df.copy(), vix_df.copy(), capital)
        result = engine.run(from_date, to_date)

        if "error" in result:
            logger.error(f"  {result['error']}")
            continue

        s = result["summary"]
        logger.info(f"  Total Trades   : {s['total_trades']}")
        logger.info(f"  Win Rate       : {s['win_rate_pct']}%")
        logger.info(f"  Total P&L      : ₹{s['total_pnl']:,.2f} ({s['total_pnl_pct']}%)")
        logger.info(f"  Profit Factor  : {s['profit_factor']}")
        logger.info(f"  Max Drawdown   : {s['max_drawdown_pct']}%")
        logger.info(f"  Sharpe Ratio   : {s['sharpe_ratio']}")
        logger.info(f"  Best Trade     : ₹{s['best_trade']:,.2f}")
        logger.info(f"  Worst Trade    : ₹{s['worst_trade']:,.2f}")
        logger.info(f"  Exit Reasons   : {result['exit_reasons']}")

        # Save report
        report_file = f"reports/{strat.name}_{from_date}_{to_date}.json"
        with open(report_file, "w") as f:
            json.dump(result, f, default=str, indent=2)
        logger.info(f"  Report saved   : {report_file}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NIFTY Systematic Options Backtester")
    parser.add_argument("--strategy", default="IronCondor",
                        choices=["IronCondor", "BullPutSpread", "BearCallSpread", "all"])
    parser.add_argument("--from", dest="from_date", default="2024-01-01")
    parser.add_argument("--to",   dest="to_date",   default=datetime.now().strftime("%Y-%m-%d"))
    parser.add_argument("--capital", type=float, default=1_000_000)
    args = parser.parse_args()

    run_backtest(args.strategy, args.from_date, args.to_date, args.capital)
