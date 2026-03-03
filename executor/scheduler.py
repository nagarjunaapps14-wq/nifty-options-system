"""
Scheduler / Live Runner
────────────────────────
Runs the strategy loop at market open each day.
Checks for entry signals at 09:45 and monitors exits throughout the day.

Run with: python -m executor.scheduler
"""

import time
import json
import logging
import os
from datetime import datetime, time as dtime
from pathlib import Path

from executor.signal import generate_signals
from executor.order import execute_entry, execute_exit
from risk.manager import RiskManager
from strategies.base import Trade
import config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler(f"logs/live_{datetime.now().strftime('%Y%m%d')}.log"),
    ]
)
logger = logging.getLogger(__name__)

TRADE_STATE_FILE = "logs/open_trades.json"
DRY_RUN = os.getenv("DRY_RUN", "true").lower() == "true"


def save_trades(trades: list):
    with open(TRADE_STATE_FILE, "w") as f:
        json.dump(trades, f, default=str, indent=2)


def load_trades() -> list:
    if not Path(TRADE_STATE_FILE).exists():
        return []
    with open(TRADE_STATE_FILE) as f:
        return json.load(f)


def is_market_open() -> bool:
    now = datetime.now().time()
    return dtime(9, 15) <= now <= dtime(15, 30)


def is_entry_window() -> bool:
    now = datetime.now().time()
    return dtime(9, 45) <= now <= dtime(10, 15)


def is_eod_exit() -> bool:
    now = datetime.now().time()
    return now >= dtime(15, 20)


def is_weekend() -> bool:
    return datetime.now().weekday() >= 5


def run_live():
    logger.info(f"=== NIFTY Systematic Options Trader STARTING {'[DRY RUN]' if DRY_RUN else '[LIVE]'} ===")
    rm = RiskManager(
        capital              = config.TOTAL_CAPITAL,
        max_monthly_loss_pct = config.MAX_MONTHLY_LOSS_PCT,
        max_risk_per_trade_pct = config.MAX_RISK_PER_TRADE_PCT,
        max_positions        = config.MAX_CONCURRENT_POSITIONS,
    )

    open_trades_raw = load_trades()
    # Simplified: just track as dicts (full Trade objects need serialisation)
    open_trades = []

    while True:
        try:
            if is_weekend():
                logger.info("Weekend — sleeping 1 hour.")
                time.sleep(3600)
                continue

            if not is_market_open():
                logger.info("Market closed — sleeping 5 minutes.")
                time.sleep(300)
                continue

            signals = generate_signals(open_trades or None)

            for sig in signals:
                if sig["action"] == "EXIT":
                    logger.info(f"EXIT signal: {sig['strategy']} | reason={sig['reason']}")
                    results = execute_exit(sig["trade"], dry_run=DRY_RUN)
                    # Update PnL in risk manager
                    # (simplified — in prod, fetch actual fill prices)
                    rm.close_position()
                    logger.info(f"  Exit orders: {results}")

                elif sig["action"] == "ENTER" and is_entry_window():
                    logger.info(
                        f"ENTER signal: {sig['strategy']} | lots={sig['lots']} "
                        f"| risk=₹{sig['max_risk']:,.0f} | vix={sig['vix']:.1f}"
                    )
                    results = execute_entry(sig["legs"], sig["expiry"], dry_run=DRY_RUN)
                    rm.open_position()
                    logger.info(f"  Entry orders: {results}")

                elif sig["action"] == "BLOCKED":
                    logger.warning(f"BLOCKED: {sig['reason']}")

            # Risk status log every cycle
            status = rm.get_status()
            logger.info(
                f"Risk | monthly_loss=₹{status['monthly_loss_so_far']:,.0f} "
                f"({status['monthly_loss_pct']:.1f}%) | positions={status['open_positions']}"
            )

            # Sleep 5 minutes between scans
            time.sleep(300)

        except KeyboardInterrupt:
            logger.info("Shutdown requested.")
            break
        except Exception as e:
            logger.error(f"Unhandled error: {e}", exc_info=True)
            time.sleep(60)


if __name__ == "__main__":
    run_live()
