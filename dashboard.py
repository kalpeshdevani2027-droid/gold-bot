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
except Exception as _e:
    mt5 = None
    MT5_ERR = f"{type(_e).__name__}: {_e}"

st.set_page_config(page_title="Gold Bot", page_icon="🪙", layout="wide")


def password_gate():
    """Optional login: set the DASH_PASSWORD environment variable to protect the dashboard."""
    pw = os.getenv("DASH_PASSWORD", "")
    if not pw or st.session_state.get("authed"):
        return
    st.markdown('<div style="text-align:center;margin-top:14vh;font-size:34px;font-weight:800;color:#F5B301">'
                'Gold Bot</div>', unsafe_allow_html=True)
    entered = st.text_input("Password", type="password")
    if entered and entered == pw:
        st.session_state["authed"] = True
        st.rerun()
    elif entered:
        st.error("Wrong password")
    st.stop()


password_gate()

GOLD, MUTED = "#F5B301", "#787B86"
UP, DN = "#26A69A", "#EF5350"          # TradingView candle colors
GREEN, RED, CYAN, VIOLET = UP, DN, "#22D3EE", "#8B5CF6"
TZ = "Asia/Kolkata"
OZ_PER_LOT = 100
MT5_MODE = mt5 is not None
if mt5 is not None:
    MT5_ERR = ""
BUILD = "v5 - 19 Dec 2026"
LIVE_URL = "https://api.gold-api.com/price/XAU"

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;800&family=JetBrains+Mono:wght@500;700&display=swap');
html, body, [class*="css"], .stApp {font-family: 'Inter', sans-serif;}
html, body, .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {
  background: radial-gradient(1100px 520px at 8% -8%, rgba(245,179,1,0.10), transparent 60%),
              radial-gradient(900px 480px at 100% 0%, rgba(34,211,238,0.09), transparent 55%),
              radial-gradient(800px 500px at 50% 120%, rgba(139,92,246,0.08), transparent 60%),
              #090C14 !important; color:#D1D4DC;}
[data-testid="stHeader"] {background: transparent !important;}
[data-testid="stToolbar"], #MainMenu, footer {display:none !important; visibility:hidden;}
.block-container {padding-top: 1.2rem; padding-bottom: 2.5rem; max-width: 1340px;}
.stTabs [data-baseweb="tab-list"] {gap:4px; border-bottom:1px solid #1E222D;}
.stTabs [data-baseweb="tab"] {color:#787B86; background: transparent; font-weight:600; letter-spacing:.04em;}
.stTabs [aria-selected="true"] {color:#F5B301 !important;}
.stTabs [data-baseweb="tab-highlight"] {background-color:#F5B301 !important; height:2px;}
[data-testid="stCaptionContainer"], .stCaption {color:#787B86 !important;}
[data-testid="stPlotlyChart"] {border:1px solid #1E222D; border-radius:14px; overflow:hidden;
  box-shadow: 0 10px 40px rgba(0,0,0,.35);}
[data-testid="stDataFrame"] {border:1px solid #1E222D; border-radius:14px; overflow:hidden;}
.mono {font-family:'JetBrains Mono', monospace;}
.head {text-align:center; padding:6px 0 0;}
.head .title {font-size:46px; font-weight:800; letter-spacing:.02em;
  background: linear-gradient(90deg,#FFD66B,#F5B301 45%,#FF8A00); -webkit-background-clip:text;
  background-clip:text; color:transparent; text-shadow:0 0 40px rgba(245,179,1,.25);}
.head .line {width:90px; height:3px; margin:6px auto 10px; border-radius:3px;
  background: linear-gradient(90deg,transparent,#F5B301,transparent);}
.sub {text-align:center; color:#787B86; font-size:14px; margin:0 0 8px; letter-spacing:.03em;}
.pillrow {text-align:center; margin-bottom:14px;}
.pill {display:inline-block; padding:4px 14px; border-radius:999px; font-size:11px; font-weight:700;
  letter-spacing:.1em; margin:0 4px; border:1px solid currentColor;}
.dot {display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:7px; vertical-align:middle;
  background:currentColor; animation:pulse 1.6s infinite;}
@keyframes pulse {0%{box-shadow:0 0 0 0 currentColor;} 70%{box-shadow:0 0 0 8px transparent;} 100%{box-shadow:0 0 0 0 transparent;}}
.kpi {position:relative; overflow:hidden; background: linear-gradient(160deg, rgba(25,31,48,.92), rgba(15,19,31,.92));
  border:1px solid rgba(120,130,160,.16); border-radius:16px; padding:16px 18px; height:100%;
  box-shadow: 0 8px 30px rgba(0,0,0,.30);}
.kpi:before {content:""; position:absolute; left:0; top:0; bottom:0; width:3px; background:var(--ac,#F5B301);
  box-shadow:0 0 14px var(--ac,#F5B301);}
.kpi .l {color:#787B86; font-size:11px; letter-spacing:.14em; text-transform:uppercase; font-weight:600;}
.kpi .v {font-family:'JetBrains Mono', monospace; font-size:25px; font-weight:700; margin-top:6px; line-height:1.15;}
.kpi .s {color:#787B86; font-size:12px; margin-top:6px;}
.pgrid {display:flex; flex-wrap:wrap; gap:12px; margin:14px 0 4px;}
.pcard {flex:1 1 360px; border:1px solid rgba(120,130,160,.16); border-radius:14px; padding:12px 16px;
  background: linear-gradient(160deg, rgba(25,31,48,.92), rgba(15,19,31,.92));}
.pcard .tag {font-weight:800; letter-spacing:.08em;}
.pcard .row {display:flex; gap:18px; flex-wrap:wrap; margin-top:6px; font-size:13px; color:#B2B5BE;}
.pcard .row b {font-family:'JetBrains Mono', monospace; color:#D1D4DC;}
.empty {border:1px dashed #2A2E39; border-radius:14px; padding:12px 18px; color:#787B86; font-size:13px;
  margin:14px 0 4px; text-align:center;}
.small {color:#787B86; font-size:13px;}
</style>
""",
    unsafe_allow_html=True,
)
st.markdown('<div class="head"><div class="title">Gold Bot</div><div class="line"></div></div>',
            unsafe_allow_html=True)


# ----------------------------------------------------------------- helpers
def money(x, sign=False):
    return f"{'+' if sign and x > 0 else ''}{'-' if x < 0 else ''}${abs(x):,.2f}"


def kpi(label, value, sub="", color="#D1D4DC", accent=None):
    return (f'<div class="kpi" style="--ac:{accent or color}"><div class="l">{label}</div>'
            f'<div class="v" style="color:{color}">{value}</div><div class="s">{sub}</div></div>')


def market_open(dt_utc):
    """Approximate gold market hours (closed from Friday night to Sunday night)."""
    dst = us_dst(dt_utc)
    close_h, open_h = (21, 22) if dst else (22, 23)
    wd = dt_utc.weekday()
    if wd == 5:
        return False
    if wd == 4 and dt_utc.hour >= close_h:
        return False
    if wd == 6 and dt_utc.hour < open_h:
        return False
    return True


def utc_now_naive():
    return datetime.now(timezone.utc).replace(tzinfo=None)



def safe(label):
    """If one section fails, show the error text instead of a blank page."""
    def deco(fn):
        def wrapper(*a, **k):
            try:
                return fn(*a, **k)
            except Exception as e:      # control-flow exceptions (rerun/stop) are not caught here
                st.error(f"{label} failed: {type(e).__name__}: {e}")
        wrapper.__name__ = fn.__name__
        wrapper.__doc__ = fn.__doc__
        return wrapper
    return deco


def show_plot(fig, key):
    cfg = {"displaylogo": False, "scrollZoom": True,
           "modeBarButtonsToRemove": ["lasso2d", "select2d", "autoScale2d"]}
    try:
        st.plotly_chart(fig, width="stretch", config=cfg, key=key)
    except TypeError:
        try:
            st.plotly_chart(fig, use_container_width=True, config=cfg, key=key)
        except Exception:
            st.plotly_chart(fig)


def show_table(df, **kw):
    try:
        st.dataframe(df, width="stretch", hide_index=True, **kw)
    except TypeError:
        st.dataframe(df, use_container_width=True, hide_index=True, **kw)


def gap_breaks(t, step=pd.Timedelta(minutes=15)):
    """Hide weekend / daily-break gaps so candles sit side by side like TradingView."""
    vals, ts = [], t.tolist()
    for a, b in zip(ts[:-1], ts[1:]):
        if b - a > step:
            x = a + step
            while x < b and len(vals) < 4000:
                vals.append(x.strftime("%Y-%m-%d %H:%M:%S"))
                x += step
    return vals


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
    cols = ["time_open", "time_close", "symbol", "side", "lot", "entry", "exit", "reason", "pnl"]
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
            "symbol": str(i["symbol"]) if "symbol" in g.columns else "",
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
    sym = st.session_state.get("symbol_pick") or st.session_state.get("symbol") or os.getenv("GOLD_SYMBOL")
    if not sym:
        syms = mt5.symbols_get() or []
        names = [x.name for x in syms]
        for pref in ("GOLD", "XAUUSD", "XAU"):
            m = sorted([n for n in names if n.upper().startswith(pref)], key=len)
            if m:
                sym = m[0]
                break
    if sym:
        mt5.symbol_select(sym, True)
        st.session_state["symbol"] = sym
    return sym


def symbol_picker():
    """Dropdown to switch the chart/live price to any symbol from MT5 Market Watch (e.g. GOLD, BTCUSD)."""
    if not MT5_MODE or not ensure_mt5():
        return
    try:
        names = sorted(x.name for x in (mt5.symbols_get() or []) if x.visible)
    except Exception:
        names = []
    cur = get_symbol()
    if cur and cur not in names:
        names.insert(0, cur)
    if not names:
        return
    if st.session_state.get("symbol_pick") not in names:
        st.session_state["symbol_pick"] = cur if cur in names else names[0]
    _, mid, _ = st.columns([3, 2, 3])
    mid.selectbox("Chart symbol (from MT5 Market Watch)", names, key="symbol_pick")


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
    if st.session_state.get("ticks_sym") != sym:
        ticks.clear()
        st.session_state["ticks_sym"] = sym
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
        pos.append({"symbol": "XAU/USD", "side": p["side"], "lot": lot, "entry": p["entry"], "sl": p["sl"], "tp": p["tp"],
                    "pnl": (price - p["entry"]) * d * lot * OZ_PER_LOT,
                    "time_open": ist(pd.Series([p["time_open"]])).iloc[0]})
    if len(trades):
        tr = pd.DataFrame({
            "time_open": ist(trades["time_open"]), "time_close": ist(trades["time_close"]),
            "symbol": "XAU/USD", "side": trades["side"], "lot": lot, "entry": trades["entry"], "exit": trades["exit"],
            "reason": trades["reason"], "pnl": trades["pnl"]})
    else:
        tr = pd.DataFrame(columns=["time_open", "time_close", "symbol", "side", "lot", "entry", "exit", "reason", "pnl"])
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
        try:
            why = str(mt5.last_error())
        except Exception:
            why = ""
        return {"error": "MetaTrader 5 is not running or not logged in. Open MT5, log in to the demo account, "
                         f"then wait a few seconds. {why}"}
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
    for p in (mt5.positions_get() or []):
        pos.append({"symbol": p.symbol, "side": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL", "lot": p.volume,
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
def build_chart(data):
    cd = data["candles"]
    t = cd["t"]
    step = pd.Timedelta(minutes=15)
    n_view = min(110, len(cd))
    vis = cd.iloc[-n_view:]

    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=t, open=cd["open"], high=cd["high"], low=cd["low"], close=cd["close"], name=data["label"],
        increasing_line_color=UP, increasing_fillcolor=UP, decreasing_line_color=DN, decreasing_fillcolor=DN,
        line=dict(width=1), showlegend=False))

    for i in range(2, len(cd)):                                   # Fair Value Gap boxes
        f = cd["fvg"].iat[i]
        if f == "BULL":
            y0, y1, col = cd["high"].iat[i - 2], cd["low"].iat[i], "rgba(38,166,154,0.22)"
        elif f == "BEAR":
            y0, y1, col = cd["high"].iat[i], cd["low"].iat[i - 2], "rgba(239,83,80,0.22)"
        else:
            continue
        fig.add_shape(type="rect", x0=t.iat[i - 2], x1=t.iat[i], y0=y0, y1=y1,
                      fillcolor=col, line=dict(width=0), layer="below")

    buy, sell = cd[cd["signal"] == "BUY"], cd[cd["signal"] == "SELL"]
    mk = dict(size=12, line=dict(width=1, color="#090C14"))
    fig.add_trace(go.Scatter(x=buy["t"], y=buy["low"] - 1.2, mode="markers", hoverinfo="skip", showlegend=False,
                             marker=dict(symbol="cross", color=UP, **mk)))
    fig.add_trace(go.Scatter(x=sell["t"], y=sell["high"] + 1.2, mode="markers", hoverinfo="skip", showlegend=False,
                             marker=dict(symbol="cross", color=DN, **mk)))

    levels = []
    x_end = t.iloc[-1] + step * 8
    for k, p in enumerate(data["positions"], 1):                  # TradingView-style position zones
        if p.get("symbol", data["label"]) != data["label"]:
            continue
        x0 = max(p["time_open"], t.iloc[0])
        if p["tp"]:
            fig.add_shape(type="rect", x0=x0, x1=x_end, y0=p["entry"], y1=p["tp"],
                          fillcolor="rgba(38,166,154,0.14)", line=dict(width=0), layer="below")
            fig.add_hline(y=p["tp"], line=dict(color=UP, width=1, dash="dot"), annotation_text=f"TP {p['tp']:.2f}",
                          annotation_position="right", annotation_font=dict(color="#fff", size=11),
                          annotation_bgcolor=UP)
            levels.append(p["tp"])
        if p["sl"]:
            fig.add_shape(type="rect", x0=x0, x1=x_end, y0=p["entry"], y1=p["sl"],
                          fillcolor="rgba(239,83,80,0.14)", line=dict(width=0), layer="below")
            fig.add_hline(y=p["sl"], line=dict(color=DN, width=1, dash="dot"), annotation_text=f"SL {p['sl']:.2f}",
                          annotation_position="right", annotation_font=dict(color="#fff", size=11),
                          annotation_bgcolor=DN)
            levels.append(p["sl"])
        fig.add_hline(y=p["entry"], line=dict(color="#B2B5BE", width=1, dash="dash"),
                      annotation_text=f"{p['side']} {p['entry']:.2f}", annotation_position="right",
                      annotation_font=dict(color="#fff", size=11), annotation_bgcolor="#434651")
        levels.append(p["entry"])

    last_up = cd["close"].iloc[-1] >= cd["open"].iloc[-1]
    pc = UP if last_up else DN
    fig.add_hline(y=data["price"], line=dict(color=pc, width=1, dash="dot"),
                  annotation_text=f"{data['price']:.2f}", annotation_position="right",
                  annotation_font=dict(color="#fff", size=12), annotation_bgcolor=pc)

    lo = min([vis["low"].min()] + levels)
    hi = max([vis["high"].max()] + levels)
    pad = max((hi - lo) * 0.06, 0.5)
    fig.add_annotation(text=f"<b>{data['label']}</b>  ·  15m", xref="paper", yref="paper", x=0.006, y=0.985,
                       showarrow=False, font=dict(color="#D1D4DC", size=13), xanchor="left", yanchor="top")
    fig.update_layout(
        height=640, paper_bgcolor="#131722", plot_bgcolor="#131722", showlegend=False, dragmode="pan",
        font=dict(family="Inter, sans-serif", color="#787B86", size=12), hovermode="x",
        hoverlabel=dict(bgcolor="#1E222D", font_color="#D1D4DC", bordercolor="#2A2E39"),
        margin=dict(l=8, r=78, t=8, b=8), xaxis_rangeslider_visible=False,
        uirevision=str(t.iloc[-1]))
    spike = dict(showspikes=True, spikemode="across", spikesnap="cursor", spikethickness=1,
                 spikedash="dot", spikecolor="#787B86")
    fig.update_xaxes(showgrid=True, gridcolor="#1E222D", zeroline=False, rangebreaks=[dict(values=gap_breaks(t), dvalue=900000)],
                     range=[t.iloc[-n_view], x_end], **spike)
    fig.update_yaxes(side="right", showgrid=True, gridcolor="#1E222D", zeroline=False, tickformat=",.2f",
                     range=[lo - pad, hi + pad], **spike)
    return fig


def render(data):
    st.session_state["lot"] = data["lot"]
    tr = data["trades"]
    total = float(tr["pnl"].sum()) if len(tr) else 0.0
    wins = tr[tr["pnl"] > 0]["pnl"] if len(tr) else pd.Series(dtype=float)
    losses = tr[tr["pnl"] <= 0]["pnl"] if len(tr) else pd.Series(dtype=float)
    winrate = len(wins) / len(tr) * 100 if len(tr) else 0.0
    pf = f"{wins.sum() / abs(losses.sum()):.2f}" if len(losses) and losses.sum() != 0 else "-"
    start = data["balance"] - total
    curve = start + tr["pnl"].cumsum() if len(tr) else pd.Series(dtype=float)
    mdd = 0.0
    if len(tr):
        full = pd.concat([pd.Series([start]), curve], ignore_index=True)
        mdd = float((full - full.cummax()).min())

    cards = [
        kpi("Equity", money(data["equity"]), f"Balance {money(data['balance'])}", "#D1D4DC", GOLD),
        kpi("Total P&L", money(total, True), f"{total / start * 100:+.2f}% of start" if start > 0 else "",
            GREEN if total >= 0 else RED),
        kpi("Floating P&L", money(data["floating"], True), f"{len(data['positions'])} open trade(s)",
            GREEN if data["floating"] >= 0 else RED, CYAN),
        kpi("Win rate", f"{winrate:.0f}%", f"{len(wins)}W / {len(losses)}L · {len(tr)} trades", "#D1D4DC", VIOLET),
        kpi("Profit factor", pf, "gross profit / gross loss", "#D1D4DC", CYAN),
        kpi("Max drawdown", money(mdd), "closed trades", RED if mdd < 0 else "#D1D4DC", RED),
    ]
    for col, html in zip(st.columns(6), cards):
        col.markdown(html, unsafe_allow_html=True)

    if data["positions"]:
        html = '<div class="pgrid">'
        for k, p in enumerate(data["positions"], 1):
            sc = GREEN if p["side"] == "BUY" else RED
            fc = GREEN if p["pnl"] >= 0 else RED
            sl = f'{p["sl"]:.2f}' if p["sl"] else "-"
            tp = f'{p["tp"]:.2f}' if p["tp"] else "-"
            html += (f'<div class="pcard"><span class="tag" style="color:{sc}">#{k} {p.get("symbol", "")} {p["side"]}</span>'
                     f' <span class="small">· lot {p["lot"]:g} · opened {p["time_open"]:%d %b %H:%M} IST</span>'
                     f'<div class="row"><span>Entry <b>{p["entry"]:.2f}</b></span>'
                     f'<span>SL <b style="color:{RED}">{sl}</b></span>'
                     f'<span>TP <b style="color:{GREEN}">{tp}</b></span>'
                     f'<span>P&amp;L <b style="color:{fc}">{money(p["pnl"], True)}</b></span></div></div>')
        st.markdown(html + "</div>", unsafe_allow_html=True)
    else:
        st.markdown('<div class="empty">No open trades. Waiting for the next F2 signal.</div>', unsafe_allow_html=True)

    cd = data["candles"]
    if len(cd):
        sg = cd[cd["signal"] != ""]
        if len(sg):
            r = sg.iloc[-1]
            name = "Green +  (BUY)" if r["signal"] == "BUY" else "Red +  (SELL)"
            st.markdown(f'<div class="small" style="margin:10px 0 2px">Last F2 signal: <b>{name}</b> · '
                        f'{r["t"]:%d %b %H:%M} IST candle</div>', unsafe_allow_html=True)
    st.write("")

    tab1, tab2, tab3 = st.tabs(["CHART", "EQUITY", "TRADES"])

    with tab1:
        if len(cd):
            try:
                show_plot(build_chart(data), "price_chart")
            except Exception as e:
                st.error(f"Chart failed: {type(e).__name__}: {e}")
        else:
            st.write("No chart data yet.")

    with tab2:
        if len(tr):
            xs = [tr["time_open"].iloc[0]] + tr["time_close"].tolist() + [now_ist()]
            ys = [start] + curve.tolist() + [data["equity"]]
            fig2 = go.Figure(go.Scatter(x=xs, y=ys, mode="lines+markers", fill="tozeroy",
                                        line=dict(color=CYAN, width=2), fillcolor="rgba(34,211,238,0.10)",
                                        marker=dict(size=5, color=CYAN), name="Balance"))
            lo, hi = min(ys), max(ys)
            pad = max((hi - lo) * 0.3, 2)
            fig2.update_yaxes(range=[lo - pad, hi + pad], gridcolor="#1E222D", side="right", tickformat=",.2f")
            fig2.update_xaxes(gridcolor="#1E222D")
            fig2.update_layout(paper_bgcolor="#131722", plot_bgcolor="#131722", height=420,
                               font=dict(family="Inter, sans-serif", color="#787B86"),
                               margin=dict(l=8, r=8, t=10, b=8), hovermode="x unified", showlegend=False)
            try:
                show_plot(fig2, "equity_chart")
            except Exception as e:
                st.error(f"Equity chart failed: {type(e).__name__}: {e}")
            st.caption("Balance after each closed trade, ending at the current equity.")
        else:
            st.write("No closed trades yet.")

    with tab3:
        if len(tr):
            t = tr.iloc[::-1].copy()
            t["time_open"] = t["time_open"].dt.strftime("%d %b %H:%M")
            t["time_close"] = t["time_close"].dt.strftime("%d %b %H:%M")
            show_table(t, column_config={
                "time_open": "Opened (IST)", "time_close": "Closed (IST)", "symbol": "Symbol", "side": "Side",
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


def live_card(bid, ask, prev_bid, ticks_df, tick_label, source):
    d = bid - prev_bid
    color = UP if d > 0 else DN if d < 0 else GOLD
    arrow = "▲" if d > 0 else "▼" if d < 0 else "●"
    c1, c2 = st.columns([1, 2])
    spread = f" · Ask {ask:,.2f} · Spread {ask - bid:.2f}" if ask else ""
    c1.markdown(
        f'<div class="kpi" style="--ac:{CYAN}"><div class="l"><span class="dot" style="color:{CYAN}"></span>LIVE · {source}</div>'
        f'<div class="v" style="color:{color};font-size:40px;text-shadow:0 0 24px {color}55">{arrow} ${bid:,.2f}</div>'
        f'<div class="s">{tick_label}{spread}</div></div>',
        unsafe_allow_html=True)
    if ticks_df is not None and len(ticks_df) > 1:
        lo, hi = ticks_df["p"].min(), ticks_df["p"].max()
        pad = max((hi - lo) * 0.15, 0.05)
        fig = go.Figure(go.Scatter(x=ticks_df["t"], y=ticks_df["p"], mode="lines", fill="tozeroy",
                                   line=dict(color=CYAN, width=1.6), fillcolor="rgba(34,211,238,0.08)"))
        fig.update_layout(paper_bgcolor="#131722", plot_bgcolor="#131722", height=130,
                          margin=dict(l=0, r=0, t=4, b=0), xaxis=dict(visible=False), showlegend=False,
                          yaxis=dict(showgrid=False, tickformat=",.2f", range=[lo - pad, hi + pad],
                                     side="right", tickfont=dict(color="#787B86", size=10)))
        with c2:
            show_plot(fig, "tick_chart")


@st.fragment(run_every=5 if MT5_MODE else 30)
@safe("Status")
def status_line():
    utc = utc_now_naive()
    is_open = market_open(utc)
    pills = []
    if MT5_MODE:
        ok = ensure_mt5()
        sym = get_symbol() if ok else None
        ti = mt5.terminal_info() if ok else None
        label = sym or "GOLD"
        sub = f"{label} · 15m · lot {st.session_state.get('lot', 0.01):g} · updated {now_ist():%d %b, %H:%M:%S} IST"
        if not (ok and ti and ti.connected):
            pills.append((RED, "MT5 DISCONNECTED"))
        elif is_open:
            pills.append((UP, "MT5 CONNECTED"))
        else:
            pills.append((CYAN, "MT5 CONNECTED · MARKET CLOSED"))
        if ok and ti and not ti.trade_allowed:
            pills.append(("#F59E0B", "ALGO TRADING OFF"))
    else:
        state, _, _ = read_paper_files()
        pills.append((VIOLET, "PAPER MODE · NOT CONNECTED TO MT5"))
        if os.name == "nt":
            pills.append(("#F59E0B", "MT5 MODULE NOT LOADED"))
        if not state:
            sub, pills = "XAU/USD · 15m · lot 0.01", pills + [("#F59E0B", "WAITING FOR FIRST BOT RUN")]
        else:
            last_run = ist(pd.Series([state["last_run"]])).iloc[0]
            age = (pd.Timestamp.now(tz="UTC") - pd.Timestamp(state["last_run"])).total_seconds() / 60
            sub = f"XAU/USD · 15m · lot {state.get('lot', 0.01):g} · last run {last_run:%d %b, %H:%M} IST"
            if not is_open:
                pills.append((CYAN, "MARKET CLOSED"))
            elif age < 30:
                pills.append((UP, "BOT ACTIVE"))
            else:
                pills.append(("#F59E0B", f"BOT DELAYED · {int(age)} MIN"))
    html = "".join(f'<span class="pill" style="color:{c}"><span class="dot" style="color:{c}"></span>{t}</span>'
                   for c, t in pills)
    st.markdown(f'<div class="sub">{sub}</div><div class="pillrow">{html}</div>', unsafe_allow_html=True)
    if not MT5_MODE and os.name == "nt" and MT5_ERR:
        st.caption(f"MetaTrader5 Python package could not be loaded: {MT5_ERR}")


@st.fragment(run_every=1 if MT5_MODE else 5)
@safe("Live price")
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
            label = f"no new ticks (market closed) · last tick {t_ist:%d %b %H:%M:%S} IST"
        sub = ticks[-300:]
        tdf = pd.DataFrame({"t": pd.to_datetime([x[0] - off * 1000 for x in sub], unit="ms"),
                            "p": [x[1] for x in sub]})
        live_card(last[1], last[2], prev, tdf, label, f"{sym} · MT5 tick by tick")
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
        live_card(hist[-1][1], None, prev, tdf, f"{hist[-1][0]:%H:%M:%S} IST", "XAU/USD spot · every 5 s")


@st.fragment(run_every=5 if MT5_MODE else 60)
@safe("Dashboard")
def main_view():
    data = load_mt5() if MT5_MODE else load_paper()
    if "error" in data:
        st.info(data["error"])
        return
    render(data)
    st.caption(f"build {BUILD}")


symbol_picker()
status_line()
live_ticker()
main_view()
