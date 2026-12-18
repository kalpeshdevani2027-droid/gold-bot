"""Gold (XAUUSD) PAPER-trading bot - F2 strategy (FVG + plus signal), 15 minute candles.
Ek baar chalta hai, trade check karta hai, data/ folder me save karta hai. Real paisa use nahi hota."""
import json
import os
from datetime import datetime, timezone

import numpy as np
import pandas as pd

# ---------- SETTINGS (yahan badal sakte ho) ----------
SYMBOL_YF = os.getenv("SYMBOL_YF", "GC=F")        # Yahoo gold futures (free, key nahi chahiye)
TD_KEY = os.getenv("TWELVEDATA_KEY", "").strip()  # optional: Twelve Data free key (XAU/USD spot)
LOT = float(os.getenv("LOT", "0.01"))             # 0.01 lot = 1 ounce
OZ_PER_LOT = 100
START_BALANCE = float(os.getenv("START_BALANCE", "1000"))
SPREAD = float(os.getenv("SPREAD", "0.35"))       # dollar spread jo har trade me kat-ta hai
RR = float(os.getenv("RR", "3.0"))                # target = SL distance x 3  (1:3)
EXTRA_SL = float(os.getenv("EXTRA_SL", "1.0"))    # SL me extra $1 (aapki Pine script jaisa)
MAX_OPEN = int(os.getenv("MAX_OPEN", "3"))        # ek time par max kitni trades khuli rahengi
BACKFILL = os.getenv("BACKFILL", "1") == "1"      # pehle run me pichle ~7 din ka mini-backtest
# ------------------------------------------------------

STRATEGY_ID = "F2_15m_v1"
DATA = "data"
STATE_F = f"{DATA}/state.json"
TRADES_F = f"{DATA}/trades.csv"
EQUITY_F = f"{DATA}/equity.csv"
CANDLES_F = f"{DATA}/candles.csv"
TRADE_COLS = ["time_open", "time_close", "side", "entry", "exit", "reason", "pnl", "balance"]


def fetch_data() -> pd.DataFrame:
    if TD_KEY:
        import requests
        r = requests.get(
            "https://api.twelvedata.com/time_series",
            params={"symbol": "XAU/USD", "interval": "15min", "outputsize": 500,
                    "timezone": "UTC", "apikey": TD_KEY},
            timeout=30,
        )
        j = r.json()
        if "values" not in j:
            raise RuntimeError(f"Twelve Data error: {j}")
        df = pd.DataFrame(j["values"])
        df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
        return df.set_index("datetime")[["open", "high", "low", "close"]].astype(float).sort_index()
    import yfinance as yf
    df = yf.download(SYMBOL_YF, period="7d", interval="15m", progress=False, auto_adjust=False)
    if df is None or df.empty:
        raise RuntimeError("Yahoo se data nahi aaya (market band ho sakta hai)")
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.columns = [str(c).lower() for c in df.columns]
    df.index = pd.to_datetime(df.index, utc=True)
    return df[["open", "high", "low", "close"]].dropna().sort_index()


def compute_signals(df: pd.DataFrame) -> pd.DataFrame:
    """Pine script F2 ka logic: Green Plus (BUY) / Red Plus (SELL)."""
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    n = len(df)
    bull = np.zeros(n, bool)
    bear = np.zeros(n, bool)
    bsz = np.zeros(n)
    rsz = np.zeros(n)
    for i in range(2, n):
        if h[i - 2] < l[i] and c[i - 1] > h[i - 2]:      # bullish FVG
            bull[i] = True
            bsz[i] = l[i] - h[i - 2]
        if l[i - 2] > h[i] and c[i - 1] < l[i - 2]:      # bearish FVG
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


def load_state():
    fresh = {"strategy": STRATEGY_ID, "balance": START_BALANCE, "positions": [],
             "checked_until": None, "price": None, "last_run": None}
    if os.path.exists(STATE_F):
        with open(STATE_F) as f:
            s = json.load(f)
        if s.get("strategy") == STRATEGY_ID:
            return s
        for p in (TRADES_F, EQUITY_F, CANDLES_F):   # purani strategy ka data saaf
            if os.path.exists(p):
                os.remove(p)
    return fresh


def append_csv(path, row: dict, cols):
    pd.DataFrame([row], columns=cols).to_csv(path, mode="a", header=not os.path.exists(path), index=False)


def run():
    os.makedirs(DATA, exist_ok=True)
    state = load_state()
    df = compute_signals(fetch_data())
    closed = df.iloc[:-1]            # aakhri candle abhi ban rahi hoti hai, isliye chhod do
    if len(closed) < 10:
        raise RuntimeError("Data kam hai")
    ts = closed.index
    H, L, C = (closed[k].to_numpy(float) for k in ("high", "low", "close"))
    SIG = closed["signal"].tolist()
    last_t = ts[-1]
    positions = state["positions"]

    if state["checked_until"]:
        start = int(ts.searchsorted(pd.Timestamp(state["checked_until"]), side="right"))
    else:
        start = 0 if BACKFILL else len(ts)

    for i in range(start, len(ts)):
        t = ts[i]
        # 1) khuli trades ka SL/TP check (dono ek hi candle me lage to SL pehle maana jata hai)
        for p in positions[:]:
            hit = None
            if p["side"] == "BUY":
                if L[i] <= p["sl"]:
                    hit = ("SL", p["sl"])
                elif H[i] >= p["tp"]:
                    hit = ("TP", p["tp"])
            else:
                if H[i] >= p["sl"]:
                    hit = ("SL", p["sl"])
                elif L[i] <= p["tp"]:
                    hit = ("TP", p["tp"])
            if hit:
                d = 1 if p["side"] == "BUY" else -1
                pnl = (hit[1] - p["entry"]) * d * LOT * OZ_PER_LOT - SPREAD * LOT * OZ_PER_LOT
                state["balance"] = round(state["balance"] + pnl, 2)
                append_csv(TRADES_F, {"time_open": p["time_open"], "time_close": t.isoformat(),
                                      "side": p["side"], "entry": p["entry"], "exit": hit[1],
                                      "reason": hit[0], "pnl": round(pnl, 2), "balance": state["balance"]},
                           TRADE_COLS)
                positions.remove(p)
        # 2) naya F2 signal -> signal candle ke close par entry
        if i >= 4 and SIG[i] and len(positions) < MAX_OPEN:
            entry = float(C[i])
            if SIG[i] == "BUY":
                sld = entry - L[i - 2] + EXTRA_SL
                sl, tp = entry - sld, entry + sld * RR
            else:
                sld = H[i - 2] - entry + EXTRA_SL
                sl, tp = entry + sld, entry - sld * RR
            positions.append({"side": SIG[i], "entry": round(entry, 2), "sl": round(sl, 2),
                              "tp": round(tp, 2), "sl_dist": round(sld, 2), "time_open": t.isoformat()})

    state["positions"] = positions
    state["checked_until"] = last_t.isoformat()

    price = float(df.iloc[-1].close)
    unreal = sum((price - p["entry"]) * (1 if p["side"] == "BUY" else -1) * LOT * OZ_PER_LOT for p in positions)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state.update({"price": round(price, 2), "last_run": now, "lot": LOT,
                  "equity": round(state["balance"] + unreal, 2)})
    with open(STATE_F, "w") as f:
        json.dump(state, f, indent=2)

    eq = pd.DataFrame([{"time": now, "price": round(price, 2), "balance": state["balance"], "equity": state["equity"]}])
    if os.path.exists(EQUITY_F):
        eq = pd.concat([pd.read_csv(EQUITY_F), eq]).tail(5000)
    eq.to_csv(EQUITY_F, index=False)

    out = df.tail(200)[["open", "high", "low", "close", "fvg", "signal"]].copy()
    out.index.name = "time"
    out.round(3).to_csv(CANDLES_F)
    print(f"{now} price={price:.2f} balance={state['balance']} open_trades={len(positions)}")


if __name__ == "__main__":
    run()
