"""Gold (XAUUSD) PAPER-trading bot. Ek baar chalta hai, trade check karta hai, data/ folder me save karta hai.
Koi real paisa use nahi hota - ye sirf strategy test karne ke liye hai."""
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
FAST, SLOW, RSI_P, ATR_P = 20, 50, 14, 14
SL_ATR, TP_ATR = 1.5, 3.0                         # stop loss / take profit = ATR ke multiple
# ------------------------------------------------------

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
            params={"symbol": "XAU/USD", "interval": "5min", "outputsize": 300,
                    "timezone": "UTC", "apikey": TD_KEY},
            timeout=30,
        )
        j = r.json()
        if "values" not in j:
            raise RuntimeError(f"Twelve Data error: {j}")
        df = pd.DataFrame(j["values"])
        df["datetime"] = pd.to_datetime(df["datetime"], utc=True)
        df = df.set_index("datetime")[["open", "high", "low", "close"]].astype(float).sort_index()
        return df
    import yfinance as yf
    df = yf.download(SYMBOL_YF, period="5d", interval="5m", progress=False, auto_adjust=False)
    if df is None or df.empty:
        raise RuntimeError("Yahoo se data nahi aaya (market band ho sakta hai)")
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df.columns = [str(c).lower() for c in df.columns]
    df.index = pd.to_datetime(df.index, utc=True)
    return df[["open", "high", "low", "close"]].dropna().sort_index()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ema_fast"] = df["close"].ewm(span=FAST, adjust=False).mean()
    df["ema_slow"] = df["close"].ewm(span=SLOW, adjust=False).mean()
    delta = df["close"].diff()
    up = delta.clip(lower=0).ewm(alpha=1 / RSI_P, adjust=False).mean()
    dn = (-delta.clip(upper=0)).ewm(alpha=1 / RSI_P, adjust=False).mean()
    df["rsi"] = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / ATR_P, adjust=False).mean()
    return df


def find_signal(candles: pd.DataFrame):
    """Candles me EMA cross dhundta hai. BUY: fast slow ke upar gaya aur RSI>50. SELL: ulta."""
    sig = None
    for i in range(1, len(candles)):
        p, c = candles.iloc[i - 1], candles.iloc[i]
        if p.ema_fast <= p.ema_slow and c.ema_fast > c.ema_slow and c.rsi > 50:
            sig = "BUY"
        elif p.ema_fast >= p.ema_slow and c.ema_fast < c.ema_slow and c.rsi < 50:
            sig = "SELL"
    return sig


def load_state():
    if os.path.exists(STATE_F):
        with open(STATE_F) as f:
            return json.load(f)
    return {"balance": START_BALANCE, "position": None, "checked_until": None,
            "last_signal_time": None, "price": None, "last_run": None}


def append_csv(path, row: dict, cols):
    pd.DataFrame([row], columns=cols).to_csv(path, mode="a", header=not os.path.exists(path), index=False)


def run():
    os.makedirs(DATA, exist_ok=True)
    state = load_state()
    df = add_indicators(fetch_data())
    closed = df.iloc[:-1].dropna()  # aakhri candle abhi ban rahi hoti hai, isliye chhod do
    if len(closed) < SLOW + 5:
        raise RuntimeError("Indicators ke liye data kam hai")
    last_t = closed.index[-1]
    pos = state["position"]

    # 1) khuli position ka SL/TP check
    if pos:
        since = pd.Timestamp(state["checked_until"] or pos["time_open"])
        for t, c in closed[closed.index > since].iterrows():
            hit = None
            if pos["side"] == "BUY":
                if c.low <= pos["sl"]:
                    hit = ("SL", pos["sl"])
                elif c.high >= pos["tp"]:
                    hit = ("TP", pos["tp"])
            else:
                if c.high >= pos["sl"]:
                    hit = ("SL", pos["sl"])
                elif c.low <= pos["tp"]:
                    hit = ("TP", pos["tp"])
            if hit:
                d = 1 if pos["side"] == "BUY" else -1
                pnl = (hit[1] - pos["entry"]) * d * LOT * OZ_PER_LOT - SPREAD * LOT * OZ_PER_LOT
                state["balance"] = round(state["balance"] + pnl, 2)
                append_csv(TRADES_F, {"time_open": pos["time_open"], "time_close": t.isoformat(),
                                      "side": pos["side"], "entry": pos["entry"], "exit": hit[1],
                                      "reason": hit[0], "pnl": round(pnl, 2), "balance": state["balance"]}, TRADE_COLS)
                state["position"] = pos = None
                break
        state["checked_until"] = last_t.isoformat()

    # 2) naya signal (sirf jab koi position khuli nahi)
    last_sig = pd.Timestamp(state["last_signal_time"]) if state["last_signal_time"] else None
    fresh = closed.tail(4)
    if last_sig is not None:
        fresh = fresh[fresh.index > last_sig]
    if not pos and len(fresh) > 0:
        window = closed.loc[: fresh.index[-1]].tail(len(fresh) + 1)
        sig = find_signal(window)
        if sig:
            c = closed.iloc[-1]
            entry = float(c.close)
            atr = float(c.atr)
            sl = entry - SL_ATR * atr if sig == "BUY" else entry + SL_ATR * atr
            tp = entry + TP_ATR * atr if sig == "BUY" else entry - TP_ATR * atr
            state["position"] = pos = {"side": sig, "entry": round(entry, 2), "sl": round(sl, 2),
                                       "tp": round(tp, 2), "time_open": last_t.isoformat()}
            state["checked_until"] = last_t.isoformat()
    state["last_signal_time"] = last_t.isoformat()

    # 3) save
    price = float(df.iloc[-1].close)
    unreal = 0.0
    if pos:
        d = 1 if pos["side"] == "BUY" else -1
        unreal = (price - pos["entry"]) * d * LOT * OZ_PER_LOT
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    state.update({"price": round(price, 2), "last_run": now, "lot": LOT,
                  "equity": round(state["balance"] + unreal, 2)})
    with open(STATE_F, "w") as f:
        json.dump(state, f, indent=2)
    eq = pd.DataFrame([{"time": now, "price": round(price, 2), "balance": state["balance"], "equity": state["equity"]}])
    if os.path.exists(EQUITY_F):
        eq = pd.concat([pd.read_csv(EQUITY_F), eq]).tail(5000)
    eq.to_csv(EQUITY_F, index=False)
    out = df.tail(200).copy()
    out.index.name = "time"
    out.round(3).to_csv(CANDLES_F)
    print(f"{now} price={price:.2f} balance={state['balance']} position={pos}")


if __name__ == "__main__":
    run()
