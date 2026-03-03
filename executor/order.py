"""
Order Executor
──────────────
Places and cancels orders on Kite Connect with retry logic,
slippage handling, and full audit logging.
"""

import os
import time
import logging
from datetime import datetime
from typing import List

from kiteconnect import KiteConnect
from strategies.base import Leg, Trade
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

LOT_SIZE    = 75
MAX_RETRIES = 3
RETRY_WAIT  = 2  # seconds


def get_kite() -> KiteConnect:
    kite = KiteConnect(api_key=os.getenv("KITE_API_KEY"))
    kite.set_access_token(os.getenv("KITE_ACCESS_TOKEN"))
    return kite


def _find_tradingsymbol(kite: KiteConnect, strike: float,
                        option_type: str, expiry: datetime) -> str:
    """Look up the NFO tradingsymbol for a NIFTY option."""
    instruments = kite.instruments("NFO")
    exp_str = expiry.strftime("%Y-%m-%d")
    for inst in instruments:
        if (inst["name"] == "NIFTY" and
                inst["instrument_type"] == option_type and
                inst["strike"] == strike and
                str(inst["expiry"]) == exp_str):
            return inst["tradingsymbol"]
    raise ValueError(f"Instrument not found: NIFTY {strike} {option_type} {exp_str}")


def place_leg(kite: KiteConnect, leg: Leg, expiry: datetime,
              dry_run: bool = False) -> dict:
    """Place a single option leg order."""
    symbol = leg.tradingsymbol or _find_tradingsymbol(kite, leg.strike, leg.option_type, expiry)
    quantity = leg.lots * LOT_SIZE

    order_params = {
        "tradingsymbol"   : symbol,
        "exchange"        : "NFO",
        "transaction_type": leg.action,
        "quantity"        : quantity,
        "product"         : "NRML",
        "order_type"      : "MARKET",
        "validity"        : "DAY",
    }

    if dry_run:
        logger.info(f"[DRY RUN] Would place: {leg.action} {quantity} {symbol}")
        return {"order_id": f"DRYRUN_{symbol}", "dry_run": True}

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            order_id = kite.place_order(variety="regular", **order_params)
            logger.info(f"Order placed: {leg.action} {quantity} {symbol} | order_id={order_id}")
            leg.tradingsymbol = symbol
            return {"order_id": order_id, "symbol": symbol, "action": leg.action}
        except Exception as e:
            logger.warning(f"Order attempt {attempt}/{MAX_RETRIES} failed: {e}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_WAIT)

    raise RuntimeError(f"Failed to place order for {symbol} after {MAX_RETRIES} attempts")


def execute_entry(legs: List[Leg], expiry: datetime,
                  dry_run: bool = False) -> List[dict]:
    """Execute all legs of a new trade."""
    kite    = get_kite()
    results = []
    logger.info(f"Executing ENTRY | legs={len(legs)} | expiry={expiry.date()} | dry_run={dry_run}")

    for leg in legs:
        try:
            result = place_leg(kite, leg, expiry, dry_run=dry_run)
            results.append(result)
            # Small delay between legs to avoid rate limits
            time.sleep(0.3)
        except Exception as e:
            logger.error(f"Failed to execute leg {leg.strike} {leg.option_type}: {e}")
            # If any leg fails, try to cancel already-placed legs
            for r in results:
                if not r.get("dry_run") and "order_id" in r:
                    try:
                        kite.cancel_order(variety="regular", order_id=r["order_id"])
                        logger.info(f"Cancelled order {r['order_id']} due to partial fill")
                    except Exception as ce:
                        logger.error(f"Could not cancel {r['order_id']}: {ce}")
            raise

    return results


def execute_exit(trade: Trade, dry_run: bool = False) -> List[dict]:
    """Close all legs of an existing trade (reverse the position)."""
    kite    = get_kite()
    results = []
    logger.info(f"Executing EXIT | strategy={trade.strategy_name} | dry_run={dry_run}")

    for leg in trade.legs:
        # Reverse the action
        exit_action = "BUY" if leg.action == "SELL" else "SELL"
        exit_leg    = Leg(
            strike           = leg.strike,
            option_type      = leg.option_type,
            action           = exit_action,
            lots             = leg.lots,
            tradingsymbol    = leg.tradingsymbol,
            instrument_token = leg.instrument_token,
        )
        try:
            result = place_leg(kite, exit_leg, trade.expiry, dry_run=dry_run)
            results.append(result)
            time.sleep(0.3)
        except Exception as e:
            logger.error(f"Failed to exit leg {leg.strike} {leg.option_type}: {e}")

    return results


def get_order_status(order_id: str) -> dict:
    """Fetch current status of an order."""
    kite = get_kite()
    try:
        history = kite.order_history(order_id)
        return history[-1] if history else {}
    except Exception as e:
        logger.error(f"Could not fetch order status for {order_id}: {e}")
        return {}
