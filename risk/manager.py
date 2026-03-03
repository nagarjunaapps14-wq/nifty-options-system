"""
Risk Manager
────────────
Enforces:
  1. Max loss per trade (1.5% of capital)
  2. Max monthly loss (5% of capital = ₹50,000 on ₹10L)
  3. Max concurrent positions (2)
  4. Monthly loss circuit breaker (auto-stop when limit hit)
  5. Lot sizing based on defined risk per trade
"""

import logging
from datetime import datetime
from typing import List
from strategies.base import Leg, Trade

logger = logging.getLogger(__name__)

LOT_SIZE = 75


class RiskManager:
    def __init__(self, capital: float, max_monthly_loss_pct: float = 5.0,
                 max_risk_per_trade_pct: float = 1.5, max_positions: int = 2):
        self.capital              = capital
        self.max_monthly_loss     = capital * max_monthly_loss_pct / 100
        self.max_risk_per_trade   = capital * max_risk_per_trade_pct / 100
        self.max_positions        = max_positions

        self._monthly_loss        = 0.0
        self._current_month       = datetime.now().month
        self._trading_halted      = False
        self._open_positions      = 0

    # ── Monthly loss tracker ──────────────────────────────────────────────────
    def record_trade_pnl(self, pnl: float, trade_date: datetime):
        if trade_date.month != self._current_month:
            self._monthly_loss  = 0.0
            self._current_month = trade_date.month
            self._trading_halted = False
            logger.info("New month — monthly loss counter reset.")

        if pnl < 0:
            self._monthly_loss += abs(pnl)
            logger.info(f"Monthly loss updated: ₹{self._monthly_loss:,.0f} / ₹{self.max_monthly_loss:,.0f}")
            if self._monthly_loss >= self.max_monthly_loss:
                self._trading_halted = True
                logger.warning("⛔ MONTHLY LOSS LIMIT REACHED. Trading halted for this month.")

    def is_trading_allowed(self) -> tuple[bool, str]:
        if self._trading_halted:
            return False, f"Monthly loss limit (₹{self.max_monthly_loss:,.0f}) reached. Trading halted."
        if self._open_positions >= self.max_positions:
            return False, f"Max concurrent positions ({self.max_positions}) reached."
        return True, "OK"

    def open_position(self):
        self._open_positions += 1

    def close_position(self):
        self._open_positions = max(0, self._open_positions - 1)

    # ── Position sizing ───────────────────────────────────────────────────────
    def calculate_max_loss(self, legs: List[Leg], lot_size: int = LOT_SIZE) -> float:
        """
        For defined-risk strategies (spreads/condors), max loss per lot =
        (wing_width - net_premium) * lot_size.
        For each leg we compute the worst-case scenario.
        """
        sells = [l for l in legs if l.action == "SELL"]
        buys  = [l for l in legs if l.action == "BUY"]

        net_premium = sum(l.entry_price for l in sells) - sum(l.entry_price for l in buys)

        # Width of the widest spread
        if sells and buys:
            widths = []
            for s in sells:
                for b in buys:
                    if s.option_type == b.option_type:
                        widths.append(abs(s.strike - b.strike))
            wing_width = max(widths) if widths else 0
        else:
            wing_width = 0

        max_loss_per_lot = max(0, wing_width - net_premium) * lot_size
        return max_loss_per_lot if max_loss_per_lot > 0 else net_premium * lot_size * 2

    def calculate_lots(self, max_loss_per_lot: float) -> int:
        """Calculate number of lots so total risk <= max_risk_per_trade."""
        if max_loss_per_lot <= 0:
            return 1
        lots = int(self.max_risk_per_trade // max_loss_per_lot)
        return max(1, lots)

    def validate_trade(self, legs: List[Leg], lot_size: int = LOT_SIZE) -> tuple[bool, str]:
        """Full pre-trade validation."""
        allowed, reason = self.is_trading_allowed()
        if not allowed:
            return False, reason

        max_loss = self.calculate_max_loss(legs, lot_size)
        lots     = self.calculate_lots(max_loss)
        total_risk = max_loss * lots

        if total_risk > self.max_risk_per_trade:
            return False, f"Trade risk ₹{total_risk:,.0f} exceeds limit ₹{self.max_risk_per_trade:,.0f}"

        # Check monthly headroom
        if self._monthly_loss + total_risk > self.max_monthly_loss:
            remaining = self.max_monthly_loss - self._monthly_loss
            return False, f"Trade would exceed monthly limit. Remaining budget: ₹{remaining:,.0f}"

        return True, f"Trade validated. Lots: {lots}, Max risk: ₹{total_risk:,.0f}"

    def get_status(self) -> dict:
        return {
            "capital"             : self.capital,
            "max_monthly_loss"    : self.max_monthly_loss,
            "monthly_loss_so_far" : round(self._monthly_loss, 2),
            "monthly_loss_pct"    : round(self._monthly_loss / self.max_monthly_loss * 100, 1),
            "trading_halted"      : self._trading_halted,
            "open_positions"      : self._open_positions,
            "max_positions"       : self.max_positions,
            "max_risk_per_trade"  : self.max_risk_per_trade,
        }
