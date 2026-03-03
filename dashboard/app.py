"""
Streamlit Dashboard
────────────────────
Run with: streamlit run dashboard/app.py
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import json
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timedelta

st.set_page_config(
    page_title="NIFTY Options System",
    page_icon="📈",
    layout="wide",
)

# ── Sidebar ────────────────────────────────────────────────────────────────
st.sidebar.title("⚙️ Configuration")
mode = st.sidebar.radio("Mode", ["Backtest", "Live Monitor"])
capital = st.sidebar.number_input("Capital (₹)", value=1_000_000, step=100_000)

# ── Header ──────────────────────────────────────────────────────────────────
st.title("📈 NIFTY Systematic Options Trading System")
st.caption(f"As of {datetime.now().strftime('%d %b %Y %H:%M')}")

# ════════════════════════════════════════════════════════════════════════════
# BACKTEST TAB
# ════════════════════════════════════════════════════════════════════════════
if mode == "Backtest":
    st.header("🔬 Backtest Strategy")

    col1, col2, col3 = st.columns(3)
    with col1:
        strategy = st.selectbox("Strategy", ["IronCondor", "BullPutSpread", "BearCallSpread", "All"])
    with col2:
        from_date = st.date_input("From", value=datetime.now() - timedelta(days=365))
    with col3:
        to_date = st.date_input("To", value=datetime.now())

    if st.button("▶ Run Backtest", type="primary"):
        with st.spinner("Running backtest... (fetching data from Kite)"):
            try:
                from data.fetcher import fetch_spot_history, fetch_vix_history
                from data.processor import add_indicators
                from backtester.engine import BacktestEngine
                from strategies.iron_condor import IronCondor
                from strategies.bull_put_spread import BullPutSpread
                from strategies.bear_call_spread import BearCallSpread
                import config

                spot_df = fetch_spot_history(str(from_date), str(to_date))
                vix_df  = fetch_vix_history(str(from_date), str(to_date))

                strat_map = {
                    "IronCondor"    : IronCondor(config.IRON_CONDOR),
                    "BullPutSpread" : BullPutSpread(config.BULL_PUT_SPREAD),
                    "BearCallSpread": BearCallSpread(config.BEAR_CALL_SPREAD),
                }

                strategies_to_run = list(strat_map.values()) if strategy == "All" \
                    else [strat_map[strategy]]

                all_results = {}
                for strat in strategies_to_run:
                    engine = BacktestEngine(strat, spot_df, vix_df, capital)
                    result = engine.run(str(from_date), str(to_date))
                    all_results[strat.name] = result

                st.session_state["backtest_results"] = all_results
                st.success("Backtest complete!")

            except Exception as e:
                st.error(f"Backtest failed: {e}")
                st.info("Make sure your .env file has KITE_API_KEY and KITE_ACCESS_TOKEN set.")

    # ── Display results ──────────────────────────────────────────────────
    if "backtest_results" in st.session_state:
        results = st.session_state["backtest_results"]

        for strat_name, result in results.items():
            st.subheader(f"📊 {strat_name}")

            if "error" in result:
                st.warning(result["error"])
                continue

            s = result["summary"]
            c1, c2, c3, c4, c5, c6 = st.columns(6)
            c1.metric("Total Trades",   s["total_trades"])
            c2.metric("Win Rate",       f"{s['win_rate_pct']}%")
            c3.metric("Total P&L",      f"₹{s['total_pnl']:,.0f}",
                      f"{s['total_pnl_pct']}% of capital")
            c4.metric("Profit Factor",  s["profit_factor"])
            c5.metric("Max Drawdown",   f"{s['max_drawdown_pct']}%")
            c6.metric("Sharpe Ratio",   s["sharpe_ratio"])

            # Equity curve
            eq_df = pd.DataFrame(result["equity_curve"])
            if not eq_df.empty and "date" in eq_df.columns:
                eq_df["date"] = pd.to_datetime(eq_df["date"])
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=eq_df["date"], y=eq_df["equity"],
                    name="Equity", line=dict(color="#00C853", width=2)
                ))
                fig.add_hline(y=capital, line_dash="dash", line_color="gray",
                              annotation_text="Starting Capital")
                fig.update_layout(title="Equity Curve", height=300,
                                  xaxis_title="Date", yaxis_title="Portfolio Value (₹)")
                st.plotly_chart(fig, use_container_width=True)

            # Monthly P&L bar chart
            monthly = result.get("monthly_pnl", {})
            if monthly:
                m_df = pd.DataFrame(list(monthly.items()), columns=["Month", "P&L"])
                m_df["Color"] = m_df["P&L"].apply(lambda x: "green" if x >= 0 else "red")
                fig2 = px.bar(m_df, x="Month", y="P&L", color="Color",
                              color_discrete_map={"green": "#00C853", "red": "#FF3D00"},
                              title="Monthly P&L")
                fig2.update_layout(height=280, showlegend=False)
                st.plotly_chart(fig2, use_container_width=True)

            # Trade table
            trades_df = pd.DataFrame(result.get("trades", []))
            if not trades_df.empty:
                display_cols = ["entry_date", "exit_date", "spot_entry",
                                "vix_entry", "exit_reason", "pnl"]
                trades_df["pnl"] = trades_df["pnl"].apply(
                    lambda x: f"{'▲' if x >= 0 else '▼'} ₹{abs(x):,.0f}"
                )
                st.dataframe(trades_df[display_cols], use_container_width=True)

            # Exit reason pie
            reasons = result.get("exit_reasons", {})
            if reasons:
                fig3 = px.pie(
                    values=list(reasons.values()),
                    names=list(reasons.keys()),
                    title="Exit Reasons"
                )
                fig3.update_layout(height=250)
                st.plotly_chart(fig3, use_container_width=True)

            st.divider()

# ════════════════════════════════════════════════════════════════════════════
# LIVE MONITOR TAB
# ════════════════════════════════════════════════════════════════════════════
else:
    st.header("🔴 Live Monitor")

    col1, col2 = st.columns([2, 1])
    with col1:
        if st.button("🔄 Refresh Signals", type="primary"):
            with st.spinner("Scanning market..."):
                try:
                    from executor.signal import generate_signals, get_current_state
                    state   = get_current_state()
                    signals = generate_signals()
                    st.session_state["live_state"]   = state
                    st.session_state["live_signals"] = signals
                except Exception as e:
                    st.error(f"Error: {e}")

    with col2:
        dry_run = st.checkbox("Dry Run (no real orders)", value=True)

    # Market state
    if "live_state" in st.session_state:
        state = st.session_state["live_state"]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("NIFTY Spot",  f"₹{state['spot']:,.2f}")
        m2.metric("India VIX",   f"{state['vix']:.2f}")
        m3.metric("EMA 20",      f"₹{state['indicators']['ema_20']:,.2f}")
        m4.metric("RSI 14",      f"{state['indicators']['rsi_14']:.1f}")

    # Signals
    if "live_signals" in st.session_state:
        signals = st.session_state["live_signals"]
        st.subheader("📡 Signals")

        if not signals:
            st.info("No signals at this time. Market conditions don't meet entry criteria.")

        for sig in signals:
            action = sig["action"]
            if action == "ENTER":
                with st.expander(f"🟢 ENTER — {sig['strategy']} | Lots: {sig['lots']} | Risk: ₹{sig['max_risk']:,.0f}", expanded=True):
                    legs_df = pd.DataFrame([
                        {"Strike": l.strike, "Type": l.option_type,
                         "Action": l.action, "Price": f"₹{l.entry_price:.2f}", "Lots": l.lots}
                        for l in sig["legs"]
                    ])
                    st.dataframe(legs_df, use_container_width=True)
                    st.caption(f"Expiry: {sig['expiry'].date()} | VIX: {sig['vix']:.1f}")

                    if st.button(f"✅ Execute {sig['strategy']}", key=f"exec_{sig['strategy']}"):
                        from executor.order import execute_entry
                        results = execute_entry(sig["legs"], sig["expiry"], dry_run=dry_run)
                        st.success(f"Orders placed: {results}")

            elif action == "EXIT":
                st.warning(f"🟡 EXIT — {sig['strategy']} | Reason: {sig['reason']}")
                if st.button(f"Close {sig['strategy']}", key=f"exit_{sig['strategy']}"):
                    from executor.order import execute_exit
                    results = execute_exit(sig["trade"], dry_run=dry_run)
                    st.success(f"Exit orders: {results}")

            elif action == "BLOCKED":
                st.error(f"⛔ {sig['reason']}")

    # Risk Status
    st.subheader("🛡️ Risk Status")
    try:
        from risk.manager import RiskManager
        import config
        rm = RiskManager(config.TOTAL_CAPITAL, config.MAX_MONTHLY_LOSS_PCT,
                         config.MAX_RISK_PER_TRADE_PCT, config.MAX_CONCURRENT_POSITIONS)
        status = rm.get_status()
        r1, r2, r3, r4 = st.columns(4)
        r1.metric("Capital",          f"₹{status['capital']:,.0f}")
        r2.metric("Monthly Loss",     f"₹{status['monthly_loss_so_far']:,.0f}",
                  f"{status['monthly_loss_pct']}% used")
        r3.metric("Open Positions",   f"{status['open_positions']} / {status['max_positions']}")
        r4.metric("Status",           "⛔ HALTED" if status["trading_halted"] else "✅ ACTIVE")
    except Exception as e:
        st.warning(f"Could not load risk status: {e}")
