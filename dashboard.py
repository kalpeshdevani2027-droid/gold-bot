"""Gold bot dashboard (Streamlit). Chalane ke liye: streamlit run dashboard.py"""
import json
import os

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Gold Bot", page_icon="🪙", layout="wide")
st.title("🪙 Gold Paper-Trading Bot")
st.caption("Ye sirf demo/paper trading hai - isme real paisa use nahi hota.")


@st.cache_data(ttl=60)
def load():
    state = json.load(open("data/state.json")) if os.path.exists("data/state.json") else None
    rd = lambda p: pd.read_csv(p) if os.path.exists(p) else pd.DataFrame()
    return state, rd("data/trades.csv"), rd("data/equity.csv"), rd("data/candles.csv")


state, trades, equity, candles = load()
if st.button("🔄 Refresh"):
    st.cache_data.clear()
    st.rerun()
if not state:
    st.info("Abhi data nahi aaya. Bot ka pehla run hone ka wait karo.")
    st.stop()

start = 1000.0
pnl_total = float(trades["pnl"].sum()) if len(trades) else 0.0
wins = int((trades["pnl"] > 0).sum()) if len(trades) else 0
winrate = (wins / len(trades) * 100) if len(trades) else 0.0
c = st.columns(5)
c[0].metric("Gold price", f"${state['price']:,.2f}")
c[1].metric("Balance", f"${state['balance']:,.2f}")
c[2].metric("Equity", f"${state.get('equity', state['balance']):,.2f}")
c[3].metric("Total P&L", f"${pnl_total:,.2f}")
c[4].metric("Win rate", f"{winrate:.0f}%  ({len(trades)} trades)")
st.caption(f"Last bot run (UTC): {state['last_run']}")

pos = state.get("position")
if pos:
    st.success(f"Open position: **{pos['side']}** @ {pos['entry']}  |  SL {pos['sl']}  |  TP {pos['tp']}  |  lot {state.get('lot', 0.01)}")
else:
    st.info("Abhi koi position khuli nahi hai - bot signal ka wait kar raha hai.")

if len(candles):
    fig = go.Figure()
    fig.add_trace(go.Candlestick(x=candles["time"], open=candles["open"], high=candles["high"],
                                 low=candles["low"], close=candles["close"], name="Gold 5m"))
    fig.add_trace(go.Scatter(x=candles["time"], y=candles["ema_fast"], name="EMA fast", line=dict(width=1)))
    fig.add_trace(go.Scatter(x=candles["time"], y=candles["ema_slow"], name="EMA slow", line=dict(width=1)))
    if pos:
        for lvl, col in ((pos["entry"], "gray"), (pos["sl"], "red"), (pos["tp"], "green")):
            fig.add_hline(y=lvl, line_dash="dot", line_color=col)
    fig.update_layout(height=480, xaxis_rangeslider_visible=False, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, use_container_width=True)

if len(equity):
    st.subheader("Equity curve")
    st.line_chart(equity.set_index("time")["equity"])
st.subheader("Trade history")
if len(trades):
    st.dataframe(trades.iloc[::-1], use_container_width=True, hide_index=True)
else:
    st.write("Abhi koi trade close nahi hui.")
