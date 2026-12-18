"""Gold Bot dashboard - F2 strategy (15m), dark theme. Chalane ke liye: streamlit run dashboard.py"""
import json
import os

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(page_title="Gold Bot F2", page_icon="🪙", layout="wide")

GOLD, GREEN, RED, MUTED = "#F5B301", "#22C55E", "#EF4444", "#8A93A6"
OZ_PER_LOT = 100
TZ = "Asia/Kolkata"

st.markdown(
    """
<style>
#MainMenu, footer {visibility: hidden;}
.block-container {padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1300px;}
.kpi {background: linear-gradient(160deg,#151d30,#101626); border:1px solid #222c44;
      border-radius: 14px; padding: 14px 16px; height: 100%;}
.kpi .l {color:#8A93A6; font-size:12px; letter-spacing:.08em; text-transform:uppercase;}
.kpi .v {font-size:26px; font-weight:700; margin-top:4px; line-height:1.15;}
.kpi .s {color:#8A93A6; font-size:12px; margin-top:4px;}
.pill {display:inline-block; padding:3px 12px; border-radius:999px; font-size:12px; font-weight:600;}
.title {font-size:30px; font-weight:800; letter-spacing:-.02em;}
.title span.g {color:#F5B301;}
.pos {border:1px solid #222c44; border-radius:14px; padding:12px 18px; margin:10px 0 0;
      background: linear-gradient(160deg,#151d30,#101626);}
.small {color:#8A93A6; font-size:13px;}
</style>
""",
    unsafe_allow_html=True,
)


@st.cache_data(ttl=60)
def load():
    state = None
    if os.path.exists("data/state.json"):
        with open("data/state.json") as f:
            state = json.load(f)

    def rd(p):
        return pd.read_csv(p) if os.path.exists(p) and os.path.getsize(p) > 0 else pd.DataFrame()

    return state, rd("data/trades.csv"), rd("data/equity.csv"), rd("data/candles.csv")


def ist(s):
    return pd.to_datetime(s, utc=True).dt.tz_convert(TZ).dt.tz_localize(None)


def kpi(label, value, sub="", color="#E6E9F0"):
    return (f'<div class="kpi"><div class="l">{label}</div>'
            f'<div class="v" style="color:{color}">{value}</div><div class="s">{sub}</div></div>')


def money(x, sign=False):
    return f"{'+' if sign and x > 0 else ''}{'-' if x < 0 else ''}${abs(x):,.2f}"


def render():
    state, trades, equity, candles = load()
    if not state:
        st.info("Abhi data nahi aaya. GitHub Actions me bot ka pehla run hone ka wait karo.")
        return

    price, balance = state["price"], state["balance"]
    equity_now = state.get("equity", balance)
    lot = state.get("lot", 0.01)
    positions = state.get("positions", [])

    pnl_total = float(trades["pnl"].sum()) if len(trades) else 0.0
    wins = trades[trades["pnl"] > 0]["pnl"] if len(trades) else pd.Series(dtype=float)
    losses = trades[trades["pnl"] <= 0]["pnl"] if len(trades) else pd.Series(dtype=float)
    winrate = len(wins) / len(trades) * 100 if len(trades) else 0.0
    pf = f"{wins.sum() / abs(losses.sum()):.2f}" if len(losses) and losses.sum() != 0 else "—"
    mdd = 0.0
    if len(trades):
        bal = pd.concat([pd.Series([balance - pnl_total]), trades["balance"]], ignore_index=True)
        mdd = float((bal - bal.cummax()).min())
    start = balance - pnl_total

    # ---- header ----
    age = (pd.Timestamp.now(tz="UTC") - pd.Timestamp(state["last_run"])).total_seconds() / 60
    live = age < 30
    pill_c = GREEN if live else "#F59E0B"
    pill_t = "● BOT ACTIVE" if live else f"● LAST UPDATE {int(age)} MIN AGO"
    last_run = ist(pd.Series([state["last_run"]])).iloc[0]
    st.markdown(
        f'<div class="title">🪙 Gold <span class="g">Bot</span> · F2 '
        f'<span class="pill" style="background:{pill_c}22;color:{pill_c};vertical-align:middle">{pill_t}</span></div>'
        f'<div class="small">Paper trading (demo) · XAU/USD · 15m · lot {lot} · '
        f'last run {last_run:%d %b, %H:%M} IST</div>',
        unsafe_allow_html=True,
    )
    st.write("")

    # ---- KPI cards ----
    cols = st.columns(6)
    cards = [
        kpi("Gold price", f"${price:,.2f}", "latest candle", GOLD),
        kpi("Equity", money(equity_now), f"Balance {money(balance)}"),
        kpi("Total P&L", money(pnl_total, True), f"{pnl_total / start * 100:+.2f}% of start" if start else "",
            GREEN if pnl_total >= 0 else RED),
        kpi("Win rate", f"{winrate:.0f}%", f"{len(wins)}W / {len(losses)}L · {len(trades)} trades"),
        kpi("Profit factor", pf, "profit ÷ loss"),
        kpi("Max drawdown", money(mdd), "closed trades", RED if mdd < 0 else "#E6E9F0"),
    ]
    for c, html in zip(cols, cards):
        c.markdown(html, unsafe_allow_html=True)

    # ---- open trades ----
    if positions:
        for k, p in enumerate(positions, 1):
            d = 1 if p["side"] == "BUY" else -1
            floating = (price - p["entry"]) * d * lot * OZ_PER_LOT
            sc = GREEN if p["side"] == "BUY" else RED
            fc = GREEN if floating >= 0 else RED
            opened = ist(pd.Series([p["time_open"]])).iloc[0]
            st.markdown(
                f'<div class="pos"><b style="color:{sc}">#{k} {p["side"]}</b> &nbsp; entry <b>{p["entry"]}</b>'
                f' &nbsp;·&nbsp; SL <b style="color:{RED}">{p["sl"]}</b>'
                f' &nbsp;·&nbsp; TP <b style="color:{GREEN}">{p["tp"]}</b>'
                f' &nbsp;·&nbsp; floating P&amp;L <b style="color:{fc}">{money(floating, True)}</b>'
                f' &nbsp;·&nbsp; <span class="small">opened {opened:%d %b %H:%M} IST</span></div>',
                unsafe_allow_html=True,
            )
    else:
        st.markdown('<div class="pos small">⏳ Abhi koi trade khuli nahi hai — bot F2 signal ka wait kar raha hai.</div>',
                    unsafe_allow_html=True)
    st.write("")

    tab1, tab2, tab3 = st.tabs(["📈 Chart", "💰 Equity", "🧾 Trades"])

    # ---- chart ----
    with tab1:
        if len(candles):
            cd = candles.copy()
            cd["fvg"] = cd["fvg"].fillna("")
            cd["signal"] = cd["signal"].fillna("")
            cd["t"] = ist(cd["time"])
            fig = go.Figure()
            fig.add_trace(go.Candlestick(x=cd["t"], open=cd["open"], high=cd["high"], low=cd["low"],
                                         close=cd["close"], name="Gold 15m",
                                         increasing_line_color=GREEN, decreasing_line_color=RED))
            for i in range(2, len(cd)):          # FVG boxes
                f = cd["fvg"].iat[i]
                if f == "BULL":
                    y0, y1, col = cd["high"].iat[i - 2], cd["low"].iat[i], "rgba(34,197,94,0.20)"
                elif f == "BEAR":
                    y0, y1, col = cd["high"].iat[i], cd["low"].iat[i - 2], "rgba(239,68,68,0.20)"
                else:
                    continue
                fig.add_shape(type="rect", x0=cd["t"].iat[i - 2], x1=cd["t"].iat[i], y0=y0, y1=y1,
                              fillcolor=col, line=dict(width=0), layer="below")
            buy = cd[cd["signal"] == "BUY"]
            sell = cd[cd["signal"] == "SELL"]
            fig.add_trace(go.Scatter(x=buy["t"], y=buy["low"] - 1.5, mode="markers", name="Green +",
                                     marker=dict(symbol="cross", size=11, color=GREEN)))
            fig.add_trace(go.Scatter(x=sell["t"], y=sell["high"] + 1.5, mode="markers", name="Red +",
                                     marker=dict(symbol="cross", size=11, color=RED)))
            for k, p in enumerate(positions, 1):
                for lvl, col, txt in ((p["entry"], MUTED, "EP"), (p["sl"], "#F59E0B", "SL"), (p["tp"], GREEN, "TP")):
                    fig.add_hline(y=lvl, line_dash="dot", line_color=col,
                                  annotation_text=f"#{k} {txt} {lvl}", annotation_position="right")
            fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                              height=600, xaxis_rangeslider_visible=False, hovermode="x unified",
                              margin=dict(l=0, r=90, t=10, b=0), legend=dict(orientation="h", y=1.04, x=0))
            fig.update_xaxes(showgrid=False)
            fig.update_yaxes(gridcolor="#1b2338")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.write("Chart data abhi nahi aaya.")

    # ---- equity ----
    with tab2:
        if len(equity):
            eq = equity.copy()
            eq["time"] = ist(eq["time"])
            fig2 = go.Figure(go.Scatter(x=eq["time"], y=eq["equity"], mode="lines", fill="tozeroy",
                                        line=dict(color=GOLD, width=2), fillcolor="rgba(245,179,1,0.10)", name="Equity"))
            lo, hi = eq["equity"].min(), eq["equity"].max()
            pad = max((hi - lo) * 0.3, 2)
            fig2.update_yaxes(range=[lo - pad, hi + pad], gridcolor="#1b2338")
            fig2.update_xaxes(showgrid=False)
            fig2.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                               height=420, margin=dict(l=0, r=0, t=10, b=0), hovermode="x unified")
            st.plotly_chart(fig2, use_container_width=True)
            st.caption("Equity line har bot run par ek point jodti hai, isliye shuru me chhoti dikhegi.")
        else:
            st.write("Equity data abhi nahi aaya.")

    # ---- trades ----
    with tab3:
        if len(trades):
            t = trades.iloc[::-1].copy()
            t["time_open"] = ist(t["time_open"]).dt.strftime("%d %b %H:%M")
            t["time_close"] = ist(t["time_close"]).dt.strftime("%d %b %H:%M")
            t["reason"] = t["reason"].map({"TP": "✅ TP", "SL": "❌ SL"}).fillna(t["reason"])
            st.dataframe(
                t, use_container_width=True, hide_index=True,
                column_config={
                    "time_open": "Open (IST)", "time_close": "Close (IST)", "side": "Side",
                    "entry": st.column_config.NumberColumn("Entry", format="%.2f"),
                    "exit": st.column_config.NumberColumn("Exit", format="%.2f"),
                    "reason": "Result",
                    "pnl": st.column_config.NumberColumn("P&L", format="$%.2f"),
                    "balance": st.column_config.NumberColumn("Balance", format="$%.2f"),
                },
            )
        else:
            st.write("Abhi koi trade close nahi hui.")

    st.caption("⚠️ Ye sirf paper/demo trading hai. Past results future ki guarantee nahi hote.")


top = st.columns([6, 1])
if top[1].button("🔄 Refresh", use_container_width=True):
    st.cache_data.clear()
    st.rerun()


@st.fragment(run_every=60)
def live():
    render()


live()
