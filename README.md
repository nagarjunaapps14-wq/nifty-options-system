# NIFTY Systematic Options Trading System

A complete **backtest → signal → auto-execute** pipeline for NIFTY options using Zerodha Kite Connect.

## Strategies Implemented

| Strategy | Market View | Risk | Best VIX |
|---|---|---|---|
| **Iron Condor** | Neutral/Sideways | Defined | < 18 |
| **Bull Put Spread** | Bullish/Neutral | Defined | < 20 |
| **Bear Call Spread** | Bearish/Neutral | Defined | < 20 |

All strategies use **defined risk** — max loss is always known upfront.

## Risk Management Rules
- Max loss per trade: **1.5% of capital** (₹15,000 on ₹10L)
- Max monthly loss: **5% of capital** (₹50,000 on ₹10L)
- Auto-halt trading when monthly limit is hit
- Max 2 concurrent positions
- Profit target: 50% of premium collected
- Stop loss: 2x premium collected

## Setup

```bash
git clone https://github.com/nagarjunaapps14-wq/nifty-options-system.git
cd nifty-options-system
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your Kite API credentials
```

## Usage

### Backtest
```bash
# Single strategy
python main.py --strategy IronCondor --from 2024-01-01 --to 2025-03-01

# All strategies
python main.py --strategy all --from 2023-01-01 --to 2025-03-01
```

### Dashboard (Backtest + Live Monitor)
```bash
streamlit run dashboard/app.py
```

### Live Auto-Trader (paper mode by default)
```bash
DRY_RUN=true python -m executor.scheduler   # Paper trading
DRY_RUN=false python -m executor.scheduler  # Live trading ⚠️
```

## Architecture

```
nifty-options-system/
├── config.py              # All parameters (capital, risk, strategy settings)
├── main.py                # CLI backtest runner
├── data/
│   ├── fetcher.py         # Kite API data fetching
│   └── processor.py       # Technical indicators (EMA, ATR, RSI, etc.)
├── strategies/
│   ├── base.py            # Base strategy class + Trade/Leg dataclasses
│   ├── iron_condor.py     # Iron Condor
│   ├── bull_put_spread.py # Bull Put Spread
│   └── bear_call_spread.py# Bear Call Spread
├── backtester/
│   ├── engine.py          # Backtest simulation engine (uses Black-Scholes)
│   └── metrics.py         # Sharpe, drawdown, win rate, profit factor
├── risk/
│   └── manager.py         # Position sizing, monthly limits, circuit breaker
├── executor/
│   ├── signal.py          # Live signal generation
│   ├── order.py           # Kite order placement with retry logic
│   └── scheduler.py       # Live market loop (runs every 5 min)
└── dashboard/
    └── app.py             # Streamlit dashboard
```

## ⚠️ Disclaimer
This is for educational and research purposes. Options trading involves significant risk.
Always paper trade first before going live. Past backtest results do not guarantee future returns.
