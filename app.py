import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "poc_scanner"))

import argparse

import pandas as pd
import streamlit as st

import stock_scanner as sc

st.set_page_config(page_title="POC Scanner", layout="wide", initial_sidebar_state="collapsed")
st.markdown("<style>.block-container{padding:0.8rem 0.8rem}</style>", unsafe_allow_html=True)
st.title("POC Scanner")
st.caption("NSE | RSI(50) + EMA(21) + candle breakout | signals only, no orders are placed")

mode = st.radio("Stocks to scan", ["Nifty 50 (fast)", "All NSE stocks (slow, may fail)"], horizontal=True)
universe = "nifty50" if mode.startswith("Nifty") else "all"


@st.cache_data(ttl=180, show_spinner="Scanning the market... please wait")
def scan(universe_mode):
    args = argparse.Namespace(universe=universe_mode, tf="2,3,5", wait=3, age=1, min_price=20.0,
                              min_turnover=5.0, batch=60, watch=0, no_open=True)
    results, scanned, latest = sc.run_scan(args)
    rows = []
    for r in results:
        sym = r["symbol"]
        tv = sc.TV_INDEX.get(sym, sym.replace("&", "_").replace("-", "_"))
        rows.append(dict(
            Stock=sym, Name="" if r["name"] == sym else r["name"], Signal=r["side"], Status=r["status"].title(),
            TF=f'{r["tf"]} min', Entry=round(r["entry"], 2), StopLoss=round(r["sl"], 2),
            RiskPct=round(r["risk_pct"], 2), Ref2R=round(r["target"], 2), Last=round(r["ltp"], 2),
            RSI=round(r["rsi"], 1), Time=r["time"].strftime("%H:%M"), _ts=r["time"].timestamp(),
            Chart=f"https://www.tradingview.com/chart/?symbol=NSE%3A{tv}&interval={r['tf']}"))
    return rows, scanned, (latest.tz_convert(sc.IST).isoformat() if latest is not None else None)


if st.button("Scan again"):
    st.cache_data.clear()
    st.rerun()

rows, scanned, latest = scan(universe)

if latest:
    lt = pd.Timestamp(latest).tz_localize(None)
    now = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None)
    age = (now - lt).total_seconds() / 60
    if age > 20:
        st.warning(f"Latest candle in the data is from {lt:%a %d %b, %H:%M} IST, so these are setups from the "
                   "last session or delayed data, not live signals. Try again when the market is open.")
if universe == "all" and scanned <= 60:
    st.info("NSE's full stock list could not be downloaded from this server, so only Nifty 50 was scanned.")
if not scanned:
    st.error("No data received. Yahoo may be busy or blocking this server. Tap Scan again in a few minutes.")
    st.stop()

df = pd.DataFrame(rows)
nb = int((df["Signal"] == "BUY").sum()) if len(df) else 0
ns = int((df["Signal"] == "SELL").sum()) if len(df) else 0
c1, c2, c3 = st.columns(3)
c1.metric("Buy setups", nb)
c2.metric("Sell setups", ns)
c3.metric("Stocks scanned", scanned)

f1, f2, f3 = st.columns(3)
side = f1.radio("Signal", ["All", "Buy", "Sell"], horizontal=True)
status = f2.radio("Status", ["Triggered", "Watching", "Any"], horizontal=True)
tf = f3.radio("Timeframe", ["All", "2 min", "3 min", "5 min"], horizontal=True)
q = st.text_input("Search stock name", "").strip().lower()

if len(df):
    v = df
    if side != "All":
        v = v[v["Signal"] == side.upper()]
    if status != "Any":
        v = v[v["Status"] == status]
    if tf != "All":
        v = v[v["TF"] == tf]
    if q:
        v = v[(v["Stock"] + " " + v["Name"]).str.lower().str.contains(q, regex=False)]
    v = v.sort_values(["Status", "_ts"], ascending=[False, False])

    for label, sig in (("BUY", "BUY"), ("SELL", "SELL")):
        names = list(dict.fromkeys(v[v["Signal"] == sig]["Stock"]))
        if names:
            st.markdown(f"**{label} ({len(names)}):** " + ", ".join(names))
    if len(v):
        st.dataframe(
            v[["Stock", "Signal", "Status", "TF", "Entry", "StopLoss", "RiskPct", "Ref2R", "Last", "RSI", "Time", "Chart"]],
            hide_index=True, use_container_width=True,
            column_config={"Chart": st.column_config.LinkColumn("Chart", display_text="Open"),
                           "RiskPct": st.column_config.NumberColumn("Risk %"),
                           "StopLoss": st.column_config.NumberColumn("Stop-loss (EMA21)"),
                           "Ref2R": st.column_config.NumberColumn("2R ref.")})
    else:
        st.info("No setups match these filters.")
else:
    st.info("No setups found in this scan. Try again after a few candles.")

st.caption("Triggered = the setup candle's high (buy) or low (sell) has already broken. Watching = setup candle formed, "
           "break not yet. Stop-loss is the EMA(21) at that moment; 2R is only a reference. Yahoo data is unofficial and "
           "can be delayed. Research alerts, not advice.")
