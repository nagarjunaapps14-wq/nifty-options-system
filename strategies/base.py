"""
Base Strategy class — all strategies inherit from this.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, List


@dataclass
class Leg:
    strike: float
    option_type: str      # "CE" or "PE"
    action: str           # "BUY" or "SELL"
    lots: int
    entry_price: float = 0.0
    exit_price: float  = 0.0
    tradingsymbol: str = ""
    instrument_token: int = 0


@dataclass
class Trade:
    strategy_name: str
    entry_date: datetime
    expiry: datetime
    legs: List[Leg] = field(default_factory=list)
    exit_date: Optional[datetime] = None
    exit_reason: str = ""           # "profit_target" | "stop_loss" | "dte_exit" | "manual"
    status: str = "OPEN"            # "OPEN" | "CLOSED"
    spot_at_entry: float = 0.0
    vix_at_entry: float  = 0.0
    max_profit: float    = 0.0      # Max possible profit (premium collected net)
    max_loss: float      = 0.0      # Max possible loss (defined risk)

    @property
    def net_premium(self) -> float:
        total = 0.0
        for leg in self.legs:
            sign = -1 if leg.action == "BUY" else 1
            total += sign * leg.entry_price * leg.lots * 75  # lot size
        return total

    @property
    def pnl(self) -> float:
        total = 0.0
        for leg in self.legs:
            sign = -1 if leg.action == "BUY" else 1
            ep = leg.exit_price if self.status == "CLOSED" else leg.entry_price
            total += sign * (leg.entry_price - ep) * leg.lots * 75
        return total

    @property
    def pnl_pct(self) -> float:
        if self.max_profit == 0:
            return 0
        return (self.pnl / self.max_profit) * 100


class BaseStrategy(ABC):
    def __init__(self, config: dict):
        self.config = config
        self.name   = self.__class__.__name__

    @abstractmethod
    def should_enter(self, spot: float, vix: float, indicators: dict, dte: int) -> bool:
        """Return True if entry conditions are met."""

    @abstractmethod
    def build_legs(self, spot: float, vix: float, expiry: datetime,
                   instruments_df, dte: int) -> List[Leg]:
        """Return the list of option legs for this trade."""

    def should_exit(self, trade: Trade, current_premium: float, dte: int) -> tuple[bool, str]:
        """
        Returns (should_exit, reason).
        current_premium: current value of the spread (positive = good for seller).
        """
        if trade.max_profit <= 0:
            return False, ""

        profit_pct = ((trade.net_premium - current_premium) / trade.net_premium) * 100

        if profit_pct >= self.config.get("profit_target", 50):
            return True, "profit_target"

        loss_pct = ((current_premium - trade.net_premium) / trade.net_premium) * 100
        if loss_pct >= self.config.get("stop_loss", 100):
            return True, "stop_loss"

        if dte <= self.config.get("dte_exit", 5):
            return True, "dte_exit"

        return False, ""
