"""Gold Bot dashboard (dark).

Mode 1 - PC with MetaTrader 5 installed: live tick-by-tick data, F2 signals on MT5 candles,
         real demo-account balance / equity / trades read straight from MT5.
Mode 2 - Streamlit Cloud (no MetaTrader5 package): shows the paper-trading files written by bot.py.
"""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st

try:
    import MetaTrader5 as mt5
except Exception:
    mt5 = None

st.set_page_config(page_title="Gold Bot", page_icon="🪙", layout="wide")

GOLD, GREEN, RED, MUTED = "#F5B301", "#22C55E", "#EF4444", "#8A93A6"
TZ = "Asia/Kolkata"
OZ_PER_LOT = 100
MT5_MODE = mt5 is not None
LIVE_URL = "https://api.gold-api.com/price/XAU"

st.markdown(
    """
<style>
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"],
[data-testid="stMainBlockContainer"] {background:#0B0F19 !important; color:#E6E9F0;}
[data-testid="stHeader"] {background: transparent !important;}
[data-testid="stToolbar"], #MainMenu, footer {display:none !important; visibility:hidden;}
.block-container {padding-top: 1.4rem; padding-bottom: 2rem; max-width: 1300px;}
.stTabs [data-baseweb="tab-list"] {gap:6px; border-bottom:1px solid #222c44;}
.stTabs [data-baseweb="tab"] {color:#8A93A6; background: transparent;}
.stTabs [aria-selected="true"] {color:#F5B301 !important;}
.stTabs [data-baseweb="tab-highlight"] {background-color:#F5B301 !important;}
[data-testid="stCaptionContainer"], .stCaption {color:#8A93A6 !important;}
.kpi {background: linear-gradient(160deg,#151d30,#101626); border:1px solid #222c44;
      border-radius: 14px; padding: 14px 16px; height: 100%;}
.kpi .l {color:#8A93A6; font-size:12px; letter-spacing:.08em; text-transform:uppercase;}
.kpi .v {font-size:26px; font-weight:700; margin-top:4px; line-height:1.15;}
.kpi .s {color:#8A93A6; font-size:12px; margin-top:4px;}
.pill {display:inline-block; padding:3px 12px; border-radius:999px; font-size:12px; font-weight:600;}
.head {text-align:center; margin-bottom:6px;}
.head .title {font-size:38px; font-weight:800; letter-spacing:-.02em; color:#F5B301;}
.head .sub {color:#8A93A6; font-size:14px; margin:2px 0 8px;}
.pos {border:1px solid #222c44; border-radius:14px; padding:12px 18px; margin:10px 0 0;
      background: linear-gradient(160deg,#151d30,#101626);}
.small {color:#8A93A6; font-size:13px;}
</style>
""",
    unsafe_allow_html=True,
)


# ----------------------------------------------------------------- helpers
def money(x, sign=False):
    return f"{'+' if sign and x > 0 else ''}{'-' if x < 0 else ''}${abs(x):,.2f}"


def kpi(label, value, sub="", color="#E6E9F0"):
    return (f'<div class="kpi"><div class="l">{label}</div>'
            f'<div class="v" style="color:{color}">{value}</div><div class="s">{sub}</div></div>')


def ist(s):
    """ISO strings (UTC) -> naive IST datetimes."""
    return pd.to_datetime(s, utc=True).dt.tz_convert(TZ).dt.tz_localize(None)


def ist_epoch(s):
    return pd.to_datetime(s, unit="s", utc=True).dt.tz_convert(TZ).dt.tz_localize(None)


def ist_epoch1(x):
    return pd.Timestamp(x, unit="s", tz="UTC").tz_convert(TZ).tz_localize(None)


def now_ist():
    return pd.Timestamp.now(tz=TZ).tz_localize(None)


def compute_signals(df):
    """F2 logic (same as the Pine script): Green Plus = BUY, Red Plus = SELL."""
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    n = len(df)
    bull = np.zeros(n, bool)
    bear = np.zeros(n, bool)
    bsz = np.zeros(n)
    rsz = np.zeros(n)
    for i in range(2, n):
        if h[i - 2] < l[i] and c[i - 1] > h[i - 2]:
            bull[i] = True
            bsz[i] = l[i] - h[i - 2]
        if l[i - 2] > h[i] and c[i - 1] < l[i - 2]:
            bear[i] = True
            rsz[i] = l[i - 2] - h[i]
    sig = [""] * n
    for i in range(4, n):
        if bull[i] and (bear[i - 1] or bear[i - 2]):
            prev = rsz[i - 1] if bear[i - 1] else rsz[i - 2]
            if bsz[i] > prev:
                sig[i] = "BUY"
        elif bear[i] and (bull[i - 1] or bull[i - 2]):
            prev = bsz[i - 1] if bull[i - 1] else bsz[i - 2]
            if rsz[i] > prev:
                sig[i] = "SELL"
    out = df.copy()
    out["fvg"] = np.where(bull, "BULL", np.where(bear, "BEAR", ""))
    out["signal"] = sig
    return out


def build_trades(deals, off, K):
    """MT5 deal history -> one row per closed position."""
    cols = ["time_open", "time_close", "side", "lot", "entry", "exit", "reason", "pnl"]
    if deals is None or len(deals) == 0:
        return pd.DataFrame(columns=cols)
    d = deals[deals["type"].isin([K["BUY"], K["SELL"]])].copy()
    for c in ("commission", "swap", "fee"):
        if c not in d.columns:
            d[c] = 0.0
    tcol = "time_msc" if "time_msc" in d.columns else "time"
    rows = []
    for _, g in d.groupby("position_id"):
        ins = g[g["entry"] == K["IN"]]
        outs = g[g["entry"].isin([K["OUT"], K["OUT_BY"], K["INOUT"]])]
        if ins.empty or outs.empty:
            continue
        i = ins.sort_values(tcol).iloc[0]
        o = outs.sort_values(tcol).iloc[-1]
        reason = "SL" if o["reason"] == K["SL"] else "TP" if o["reason"] == K["TP"] else "Manual"
        rows.append({
            "time_open": ist_epoch1(i["time"] - off),
            "time_close": ist_epoch1(o["time"] - off),
            "side": "BUY" if i["type"] == K["BUY"] else "SELL",
            "lot": float(ins["volume"].sum()),
            "entry": float(i["price"]),
            "exit": float(o["price"]),
            "reason": reason,
            "pnl": float(g["profit"].sum() + g["commission"].sum() + g["swap"].sum() + g["fee"].sum()),
        })
    if not rows:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame(rows).sort_values("time_close").reset_index(drop=True)


# ----------------------------------------------------------------- MT5 access
def us_dst(dt):
    y = dt.year
    d = datetime(y, 3, 8)
    d += timedelta(days=(6 - d.weekday()) % 7)
    e = datetime(y, 11, 1)
    e += timedelta(days=(6 - e.weekday()) % 7)
    return (d + timedelta(hours=7)) <= dt < (e + timedelta(hours=6))


def ensure_mt5():
    if mt5 is None:
        return False
    try:
        if mt5.terminal_info() is None:
            return bool(mt5.initialize())
        return True
    except Exception:
        return False


def get_symbol():
    sym = st.session_state.get("symbol") or os.getenv("GOLD_SYMBOL")
    if not sym:
        syms = mt5.symbols_get() or []
        names = [s.name for s in syms]
        for pref in ("GOLD", "XAUUSD", "XAU"):
            m = sorted([n for n in names if n.upper().startswith(pref)], key=len)
            if m:
                sym = m[0]
                break
    if sym:
        mt5.symbol_select(sym, True)
        st.session_state["symbol"] = sym
    return sym


def server_offset(sym):
    """Broker server time minus real UTC, in seconds."""
    try:
        tk = mt5.symbol_info_tick(sym)
        if tk is not None and tk.time:
            d = tk.time - time.time()
            off = round(d / 1800) * 1800
            if abs(d - off) < 90 and -12 * 3600 <= off <= 14 * 3600:
                st.session_state["srv_off"] = off
                return off
    except Exception:
        pass
    if st.session_state.get("srv_off") is not None:
        return st.session_state["srv_off"]
    utc_now = datetime.now(timezone.utc).replace(tzinfo=None)
    return 3 * 3600 if us_dst(utc_now) else 2 * 3600


def poll_ticks(sym):
    ticks = st.session_state.setdefault("ticks", [])
    tk = mt5.symbol_info_tick(sym)
    if tk is None:
        return ticks
    last_msc = ticks[-1][0] if ticks else 0
    frm = int(last_msc / 1000) - 1 if last_msc else int(tk.time) - 120
    arr = mt5.copy_ticks_from(sym, frm, 3000, mt5.COPY_TICKS_ALL)
    if arr is not None and len(arr):
        arr = arr[arr["time_msc"] > last_msc]
        for r in arr:
            b, a = float(r["bid"]), float(r["ask"])
            if b > 0 and a > 0:
                ticks.append((int(r["time_msc"]), b, a))
    if not ticks and tk.bid > 0:
        ticks.append((int(tk.time_msc), float(tk.bid), float(tk.ask)))
    del ticks[:-3000]
    return ticks


# ----------------------------------------------------------------- data loaders
@st.cache_data(ttl=60)
def read_paper_files():
    state = None
    if os.path.exists("data/state.json"):
        with open("data/state.json") as f:
            state = json.load(f)

    def rd(p):
        return pd.read_csv(p) if os.path.exists(p) and os.path.getsize(p) > 0 else pd.DataFrame()

    return state, rd("data/trades.csv"), rd("data/candles.csv")


def load_paper():
    state, trades, candles = read_paper_files()
    if not state:
        return {"error": "No data yet. Wait for the first bot run in GitHub Actions."}
    lot = state.get("lot", 0.01)
    price = state["price"]
    pos = []
    for p in state.get("positions", []):
        d = 1 if p["side"] == "BUY" else -1
        pos.append({"side": p["side"], "lot": lot, "entry": p["entry"], "sl": p["sl"], "tp": p["tp"],
                    "pnl": (price - p["entry"]) * d * lot * OZ_PER_LOT,
                    "time_open": ist(pd.Series([p["time_open"]])).iloc[0]})
    if len(trades):
        tr = pd.DataFrame({
            "time_open": ist(trades["time_open"]), "time_close": ist(trades["time_close"]),
            "side": trades["side"], "lot": lot, "entry": trades["entry"], "exit": trades["exit"],
            "reason": trades["reason"], "pnl": trades["pnl"]})
    else:
        tr = pd.DataFrame(columns=["time_open", "time_close", "side", "lot", "entry", "exit", "reason", "pnl"])
    cd = candles.copy()
    if len(cd):
        cd["t"] = ist(cd["time"])
        cd["fvg"] = cd["fvg"].fillna("")
        cd["signal"] = cd["signal"].fillna("")
        cd.loc[cd.index[-1], ["fvg", "signal"]] = ""        # last candle is still forming
    age = (pd.Timestamp.now(tz="UTC") - pd.Timestamp(state["last_run"])).total_seconds() / 60
    last_run = ist(pd.Series([state["last_run"]])).iloc[0]
    return {
        "mode": "paper", "label": "XAU/USD", "price": price, "lot": lot,
        "balance": state["balance"], "equity": state.get("equity", state["balance"]),
        "floating": state.get("equity", state["balance"]) - state["balance"],
        "positions": pos, "trades": tr, "candles": cd,
        "updated": f"last run {last_run:%d %b, %H:%M} IST",
        "ok": age < 30, "pill": "BOT ACTIVE" if age < 30 else f"LAST UPDATE {int(age)} MIN AGO",
    }


def load_mt5():
    if not ensure_mt5():
        return {"error": "MetaTrader 5 is not running or not logged in. Open MT5, log in to the demo account, "
                         "then wait a few seconds."}
    acc = mt5.account_info()
    sym = get_symbol()
    if acc is None or not sym:
        return {"error": "Could not read the account or find the gold symbol (GOLD / XAUUSD) in MT5."}
    off = server_offset(sym)
    rates = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_M15, 0, 400)
    if rates is None or len(rates) < 20:
        return {"error": f"No candle data for {sym}. Open a {sym} chart in MT5 once."}
    df = pd.DataFrame(rates)
    cd = compute_signals(df[["open", "high", "low", "close"]])
    cd["t"] = ist_epoch(df["time"] - off)
    cd.loc[cd.index[-1], ["fvg", "signal"]] = ""            # forming candle: no signals (no repainting)
    cd = cd.tail(160).reset_index(drop=True)

    tk = mt5.symbol_info_tick(sym)
    price = float(tk.bid) if tk else float(df["close"].iloc[-1])

    pos = []
    for p in (mt5.positions_get(symbol=sym) or []):
        pos.append({"side": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL", "lot": p.volume,
                    "entry": p.price_open, "sl": p.sl, "tp": p.tp, "pnl": p.profit + p.swap,
                    "time_open": ist_epoch1(p.time - off)})

    now = datetime.now()
    deals = mt5.history_deals_get(now - timedelta(days=365), now + timedelta(days=2))
    ddf = pd.DataFrame(list(deals), columns=deals[0]._asdict().keys()) if deals else None
    K = {"BUY": mt5.DEAL_TYPE_BUY, "SELL": mt5.DEAL_TYPE_SELL, "IN": mt5.DEAL_ENTRY_IN,
         "OUT": mt5.DEAL_ENTRY_OUT, "OUT_BY": mt5.DEAL_ENTRY_OUT_BY, "INOUT": mt5.DEAL_ENTRY_INOUT,
         "SL": mt5.DEAL_REASON_SL, "TP": mt5.DEAL_REASON_TP}
    tr = build_trades(ddf, off, K)

    lot = pos[0]["lot"] if pos else (float(tr["lot"].iloc[-1]) if len(tr) else 0.01)
    ti = mt5.terminal_info()
    connected = bool(ti and ti.connected)
    return {
        "mode": "mt5", "label": sym, "price": price, "lot": lot,
        "balance": acc.balance, "equity": acc.equity, "floating": acc.profit,
        "positions": pos, "trades": tr, "candles": cd,
        "updated": f"updated {now_ist():%d %b, %H:%M:%S} IST",
        "ok": connected, "pill": "MT5 CONNECTED" if connected else "MT5 DISCONNECTED",
        "algo": bool(ti and ti.trade_allowed),
    }


# ----------------------------------------------------------------- rendering
def render(data):
    tr = data["trades"]
    total = float(tr["pnl"].sum()) if len(tr) else 0.0
    wins = tr[tr["pnl"] > 0]["pnl"] if len(tr) else pd.Series(dtype=float)
    losses = tr[tr["pnl"] <= 0]["pnl"] if len(tr) else pd.Series(dtype=float)
    winrate = len(wins) / len(tr) * 100 if len(tr) else 0.0
    pf = f"{wins.sum() / abs(losses.sum()):.2f}" if len(losses) and losses.sum() != 0 else "-"
    start = data["balance"] - total
    curve = start + tr["pnl"].cumsum() if len(tr) else pd.Series(dtype=float)
    mdd = float((pd.concat([pd.Series([start]), curve], ignore_index=True)
                 - pd.concat([pd.Series([start]), curve], ignore_index=True).cummax()).min()) if len(tr) else 0.0

    # header (centered)
    pc = GREEN if data["ok"] else "#F59E0B"
    extra = ""
    if data.get("algo") is False:
        extra = ' <span class="pill" style="background:#F59E0B22;color:#F59E0B">ALGO TRADING OFF</span>'
    st.markdown(
        f'<div class="head"><div class="title">Gold Bot</div>'
        f'<div class="sub">{data["label"]} · 15m · lot {data["lot"]:g} · {data["updated"]}</div>'
        f'<span class="pill" style="background:{pc}22;color:{pc}">● {data["pill"]}</span>{extra}</div>',
        unsafe_allow_html=True,
    )
    st.write("")

    cards = [
        kpi("Equity", money(data["equity"]), f"Balance {money(data['balance'])}"),
        kpi("Total P&L", money(total, True), f"{total / start * 100:+.2f}% of start" if start > 0 else "",
            GREEN if total >= 0 else RED),
        kpi("Floating P&L", money(data["floating"], True), f"{len(data['positions'])} open trade(s)",
            GREEN if data["floating"] >= 0 else RED),
        kpi("Win rate", f"{winrate:.0f}%", f"{len(wins)}W / {len(losses)}L · {len(tr)} trades"),
        kpi("Profit factor", pf, "gross profit / gross loss"),
        kpi("Max drawdown", money(mdd), "closed trades", RED if mdd < 0 else "#E6E9F0"),
    ]
    for col, html in zip(st.columns(6), cards):
        col.markdown(html, unsafe_allow_html=True)

    # open trades
    if data["positions"]:
        for k, p in enumerate(data["positions"], 1):
            sc = GREEN if p["side"] == "BUY" else RED
            fc = GREEN if p["pnl"] >= 0 else RED
            sl = f'{p["sl"]:.2f}' if p["sl"] else "-"
            tp = f'{p["tp"]:.2f}' if p["tp"] else "-"
            st.markdown(
                f'<div class="pos"><b style="color:{sc}">#{k} {p["side"]}</b> &nbsp; lot {p["lot"]:g}'
                f' &nbsp;·&nbsp; entry <b>{p["entry"]:.2f}</b>'
                f' &nbsp;·&nbsp; SL <b style="color:{RED}">{sl}</b>'
                f' &nbsp;·&nbsp; TP <b style="color:{GREEN}">{tp}</b>'
                f' &nbsp;·&nbsp; P&amp;L <b style="color:{fc}">{money(p["pnl"], True)}</b>'
                f' &nbsp;·&nbsp; <span class="small">opened {p["time_open"]:%d %b %H:%M} IST</span></div>',
                unsafe_allow_html=True)
    else:
        st.markdown('<div class="pos small">No open trades. Waiting for the next F2 signal.</div>',
                    unsafe_allow_html=True)

    cd = data["candles"]
    if len(cd):
        sg = cd[cd["signal"] != ""]
        if len(sg):
            r = sg.iloc[-1]
            name = "Green +  (BUY)" if r["signal"] == "BUY" else "Red +  (SELL)"
            st.markdown(f'<div class="small" style="margin-top:8px">Last F2 signal: <b>{name}</b> on the '
                        f'{r["t"]:%d %b %H:%M} IST candle</div>', unsafe_allow_html=True)
    st.write("")

    tab1, tab2, tab3 = st.tabs(["Chart", "Equity", "Trades"])

    with tab1:
        if len(cd):
            fig = go.Figure()
            fig.add_trace(go.Candlestick(x=cd["t"], open=cd["open"], high=cd["high"], low=cd["low"],
                                         close=cd["close"], name="15m",
                                         increasing_line_color=GREEN, decreasing_line_color=RED))
            for i in range(2, len(cd)):
                f = cd["fvg"].iat[i]
                if f == "BULL":
                    y0, y1, col = cd["high"].iat[i - 2], cd["low"].iat[i], "rgba(34,197,94,0.20)"
                elif f == "BEAR":
                    y0, y1, col = cd["high"].iat[i], cd["low"].iat[i - 2], "rgba(239,68,68,0.20)"
                else:
                    continue
                fig.add_shape(type="rect", x0=cd["t"].iat[i - 2], x1=cd["t"].iat[i], y0=y0, y1=y1,
                              fillcolor=col, line=dict(width=0), layer="below")
            buy, sell = cd[cd["signal"] == "BUY"], cd[cd["signal"] == "SELL"]
            fig.add_trace(go.Scatter(x=buy["t"], y=buy["low"] - 1.5, mode="markers", name="Green +",
                                     marker=dict(symbol="cross", size=11, color=GREEN)))
            fig.add_trace(go.Scatter(x=sell["t"], y=sell["high"] + 1.5, mode="markers", name="Red +",
                                     marker=dict(symbol="cross", size=11, color=RED)))
            fig.add_hline(y=data["price"], line_dash="dot", line_color=GOLD,
                          annotation_text=f"{data['price']:.2f}", annotation_position="right")
            for k, p in enumerate(data["positions"], 1):
                for lvl, col, txt in ((p["entry"], MUTED, "EP"), (p["sl"], "#F59E0B", "SL"), (p["tp"], GREEN, "TP")):
                    if lvl:
                        fig.add_hline(y=lvl, line_dash="dot", line_color=col,
                                      annotation_text=f"#{k} {txt} {lvl:.2f}", annotation_position="right")
            fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                              height=600, xaxis_rangeslider_visible=False, hovermode="x unified",
                              margin=dict(l=0, r=90, t=10, b=0), legend=dict(orientation="h", y=1.04, x=0))
            fig.update_xaxes(showgrid=False)
            fig.update_yaxes(gridcolor="#1b2338")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.write("No chart data yet.")

    with tab2:
        if len(tr):
            xs = [tr["time_open"].iloc[0]] + tr["time_close"].tolist() + [now_ist()]
            ys = [start] + curve.tolist() + [data["equity"]]
            fig2 = go.Figure(go.Scatter(x=xs, y=ys, mode="lines+markers", fill="tozeroy",
                                        line=dict(color=GOLD, width=2), fillcolor="rgba(245,179,1,0.10)",
                                        marker=dict(size=5), name="Balance"))
            lo, hi = min(ys), max(ys)
            pad = max((hi - lo) * 0.3, 2)
            fig2.update_yaxes(range=[lo - pad, hi + pad], gridcolor="#1b2338")
            fig2.update_xaxes(showgrid=False)
            fig2.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                               height=420, margin=dict(l=0, r=0, t=10, b=0), hovermode="x unified")
            st.plotly_chart(fig2, use_container_width=True)
            st.caption("Balance after each closed trade, ending at the current equity.")
        else:
            st.write("No closed trades yet.")

    with tab3:
        if len(tr):
            t = tr.iloc[::-1].copy()
            t["time_open"] = t["time_open"].dt.strftime("%d %b %H:%M")
            t["time_close"] = t["time_close"].dt.strftime("%d %b %H:%M")
            t["reason"] = t["reason"].map({"TP": "TP", "SL": "SL"}).fillna(t["reason"])
            st.dataframe(
                t, use_container_width=True, hide_index=True,
                column_config={
                    "time_open": "Opened (IST)", "time_close": "Closed (IST)", "side": "Side",
                    "lot": st.column_config.NumberColumn("Lot", format="%.2f"),
                    "entry": st.column_config.NumberColumn("Entry", format="%.2f"),
                    "exit": st.column_config.NumberColumn("Exit", format="%.2f"),
                    "reason": "Result",
                    "pnl": st.column_config.NumberColumn("P&L", format="$%.2f"),
                })
        else:
            st.write("No closed trades yet.")

    if data["mode"] == "paper":
        st.caption("Simulated results from the paper-trading bot. Not real account numbers.")


def live_card(bid, ask, prev_bid, ticks_df, ok, tick_label, source):
    d = bid - prev_bid
    color = GREEN if d > 0 else RED if d < 0 else GOLD
    arrow = "▲" if d > 0 else "▼" if d < 0 else "●"
    c1, c2 = st.columns([1, 2])
    spread = f" · Ask {ask:,.2f} · Spread {ask - bid:.2f}" if ask else ""
    c1.markdown(
        f'<div class="kpi"><div class="l">LIVE · {source}</div>'
        f'<div class="v" style="color:{color};font-size:38px">{arrow} ${bid:,.2f}</div>'
        f'<div class="s">{tick_label}{spread}</div></div>',
        unsafe_allow_html=True)
    if ticks_df is not None and len(ticks_df) > 1:
        fig = go.Figure(go.Scatter(x=ticks_df["t"], y=ticks_df["p"], mode="lines", line=dict(color=GOLD, width=1.6)))
        fig.update_layout(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                          height=118, margin=dict(l=0, r=0, t=4, b=0), xaxis=dict(visible=False),
                          yaxis=dict(showgrid=False, tickformat=",.2f"))
        c2.plotly_chart(fig, use_container_width=True)


@st.fragment(run_every=1 if MT5_MODE else 5)
def live_ticker():
    if MT5_MODE:
        if not ensure_mt5():
            return
        sym = get_symbol()
        if not sym:
            return
        ticks = poll_ticks(sym)
        if not ticks:
            return
        off = server_offset(sym)
        last = ticks[-1]
        prev = ticks[-2][1] if len(ticks) > 1 else last[1]
        age = time.time() - (last[0] / 1000 - off)
        t_ist = pd.Timestamp(last[0] - off * 1000, unit="ms", tz="UTC").tz_convert(TZ)
        label = f"tick {t_ist:%H:%M:%S}.{t_ist.microsecond // 1000:03d} IST"
        if age > 120:
            label = f"no new ticks (market may be closed) · last {t_ist:%H:%M:%S} IST"
        sub = ticks[-300:]
        tdf = pd.DataFrame({"t": pd.to_datetime([x[0] - off * 1000 for x in sub], unit="ms"),
                            "p": [x[1] for x in sub]})
        live_card(last[1], last[2], prev, tdf, age < 120, label, f"{sym} · MT5 tick by tick")
    else:
        try:
            r = requests.get(LIVE_URL, timeout=6)
            r.raise_for_status()
            px = float(r.json()["price"])
        except Exception:
            px = None
        hist = st.session_state.setdefault("spot", [])
        if px is not None:
            hist.append((now_ist(), px))
            del hist[:-240]
        if not hist:
            st.warning("Live spot price is not available right now.")
            return
        prev = hist[-2][1] if len(hist) > 1 else hist[-1][1]
        tdf = pd.DataFrame(hist, columns=["t", "p"])
        live_card(hist[-1][1], None, prev, tdf, px is not None, f"{hist[-1][0]:%H:%M:%S} IST",
                  "XAU/USD spot · every 5 s")


@st.fragment(run_every=5 if MT5_MODE else 60)
def main_view():
    data = load_mt5() if MT5_MODE else load_paper()
    if "error" in data:
        st.info(data["error"])
        return
    render(data)


live_ticker()
main_view()
