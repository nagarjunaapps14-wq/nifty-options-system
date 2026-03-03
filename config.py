"""
Central configuration for the NIFTY Systematic Options Trading System.
Tune these parameters to match your risk tolerance and capital.
"""

# ─── Capital & Risk ──────────────────────────────────────────────────────────
TOTAL_CAPITAL       = 1_000_000   # ₹10 Lakhs
MAX_MONTHLY_LOSS_PCT = 5          # Stop trading if monthly loss > 5%
MAX_MONTHLY_LOSS    = TOTAL_CAPITAL * MAX_MONTHLY_LOSS_PCT / 100  # ₹50,000
MAX_RISK_PER_TRADE_PCT = 1.5      # Risk max 1.5% per trade = ₹15,000
MAX_CONCURRENT_POSITIONS = 2      # Max 2 open positions at a time
PROFIT_TARGET_PCT   = 50          # Exit at 50% of max profit
STOP_LOSS_PCT       = 100         # Exit at 2x premium collected (100% loss on premium)

# ─── Instrument ──────────────────────────────────────────────────────────────
INDEX               = "NIFTY"
EXCHANGE            = "NFO"
SPOT_EXCHANGE       = "NSE"
SPOT_SYMBOL         = "NIFTY 50"
LOT_SIZE            = 75          # NIFTY lot size (update if changed by NSE)

# ─── Strategy Parameters ─────────────────────────────────────────────────────
IRON_CONDOR = {
    "short_delta"   : 0.20,   # Sell strikes near 20 delta (~1 SD)
    "wing_width"    : 500,    # Buy wings 500 pts away from short strikes
    "min_premium"   : 100,    # Min combined premium to enter (in ₹ per lot)
    "dte_entry"     : 30,     # Enter 30 days before expiry
    "dte_exit"      : 5,      # Exit at 5 DTE if not already closed
    "profit_target" : 50,     # Close at 50% profit
    "stop_loss"     : 100,    # Close at 2x loss
}

BULL_PUT_SPREAD = {
    "short_delta"   : 0.30,   # Sell ~30 delta PE
    "width"         : 200,    # Buy 200 pts lower PE
    "min_premium"   : 50,     # Min net premium
    "dte_entry"     : 21,
    "dte_exit"      : 5,
    "profit_target" : 50,
    "stop_loss"     : 100,
    "trend_filter"  : True,   # Only enter in uptrend (price > 20 EMA)
}

BEAR_CALL_SPREAD = {
    "short_delta"   : 0.30,   # Sell ~30 delta CE
    "width"         : 200,    # Buy 200 pts higher CE
    "min_premium"   : 50,
    "dte_entry"     : 21,
    "dte_exit"      : 5,
    "profit_target" : 50,
    "stop_loss"     : 100,
    "trend_filter"  : True,   # Only enter in downtrend (price < 20 EMA)
}

SHORT_STRANGLE = {
    "short_delta"   : 0.15,   # Sell 15 delta on both sides
    "min_premium"   : 150,
    "dte_entry"     : 30,
    "dte_exit"      : 5,
    "profit_target" : 40,
    "stop_loss"     : 150,    # 2.5x premium (tighter for undefined risk)
    "vix_max"       : 18,     # Only sell when VIX < 18
}

# ─── VIX Thresholds ──────────────────────────────────────────────────────────
VIX_LOW     = 13   # Below this: sell premium (strangles/condors preferred)
VIX_MEDIUM  = 18   # Between low & medium: spreads preferred
VIX_HIGH    = 25   # Above this: avoid selling, only buy/hedge

# ─── Scheduler ───────────────────────────────────────────────────────────────
ENTRY_TIME  = "09:45"   # Enter 15 min after market open
EXIT_TIME   = "15:20"   # Force exit 10 min before close
MARKET_OPEN = "09:15"
MARKET_CLOSE= "15:30"

# ─── Kite API ────────────────────────────────────────────────────────────────
# Set in .env file
KITE_API_KEY    = ""
KITE_API_SECRET = ""
ACCESS_TOKEN    = ""
