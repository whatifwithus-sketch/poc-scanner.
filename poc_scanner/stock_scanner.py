#!/usr/bin/env python3
"""
POC Scanner - NSE (free, yfinance based)

Strategy (as taught, unchanged):
  BUY : RSI(50) > 50, a GREEN candle closes above EMA(21), next candle is RED (setup).
        Mark the red candle's high/low. Break of the red high = BUY. SL = EMA(21).
  SELL: exact opposite. RSI(50) < 50, a RED candle closes below EMA(21), next candle
        is GREEN (setup). Break of the green low = SELL. SL = EMA(21).

Timeframes: 2, 3, 5 minutes (built from 1-minute data).
Signals only. This program never places orders.
"""
import argparse, csv, datetime as dt, html, io, os, sys, time, urllib.request, webbrowser
import warnings
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd

HOME = os.path.join(os.path.expanduser("~"), ".poc_scanner")
OUT_HTML = os.path.join(HOME, "dashboard.html")
UNIVERSE_CACHE = os.path.join(HOME, "universe.csv")
NSE_LIST_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
IST = "Asia/Kolkata"
TICK = 0.05

NIFTY50 = ("ADANIENT ADANIPORTS APOLLOHOSP ASIANPAINT AXISBANK BAJAJ-AUTO BAJFINANCE BAJAJFINSV BEL BHARTIARTL "
           "CIPLA COALINDIA DRREDDY EICHERMOT ETERNAL GRASIM HCLTECH HDFCBANK HDFCLIFE HEROMOTOCO HINDALCO "
           "HINDUNILVR ICICIBANK INDUSINDBK INFY ITC JSWSTEEL KOTAKBANK LT M&M MARUTI NESTLEIND NTPC ONGC "
           "POWERGRID RELIANCE SBILIFE SBIN SHRIRAMFIN SUNPHARMA TATACONSUM TATAMOTORS TATASTEEL TCS TECHM "
           "TITAN TRENT ULTRACEMCO WIPRO JIOFIN").split()
INDICES = {"^NSEI": "NIFTY 50", "^NSEBANK": "BANK NIFTY"}
TV_INDEX = {"NIFTY 50": "NIFTY", "BANK NIFTY": "BANKNIFTY"}


# ---------------------------------------------------------------- universe
def load_universe(mode):
    names = {}
    if mode == "nifty50":
        names = {s: s for s in NIFTY50}
    else:
        rows = None
        try:
            req = urllib.request.Request(NSE_LIST_URL, headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36",
                "Accept": "text/csv,*/*"})
            raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
            os.makedirs(HOME, exist_ok=True)
            open(UNIVERSE_CACHE, "w").write(raw)
            rows = raw
        except Exception as e:
            print(f"  ! Could not download NSE list ({e.__class__.__name__}).")
            if os.path.exists(UNIVERSE_CACHE):
                print("  Using cached list from last time.")
                rows = open(UNIVERSE_CACHE).read()
        if rows:
            for r in csv.DictReader(io.StringIO(rows)):
                r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
                if r.get("SERIES") == "EQ" and r.get("SYMBOL"):
                    names[r["SYMBOL"]] = r.get("NAME OF COMPANY") or r["SYMBOL"]
        if not names:
            print("  Falling back to NIFTY 50 only.")
            names = {s: s for s in NIFTY50}
    tick = {f"{s}.NS": (s, n) for s, n in names.items()}
    return tick


# ---------------------------------------------------------------- data
def candles(df1m, n):
    """Resample 1-minute data to n-minute candles aligned to the 9:15 open."""
    d = df1m.dropna(subset=["Open", "High", "Low", "Close"])
    if d.empty:
        return d
    if d.index.tz is None:
        d.index = d.index.tz_localize("UTC")
    d.index = d.index.tz_convert(IST)
    if n == 1:
        return d
    out = d.resample(f"{n}min", origin="start_day", offset="9h15min", label="left", closed="left").agg(
        {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
    return out.dropna(subset=["Open"])


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(close, n):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(100)


# ---------------------------------------------------------------- strategy
def detect(df, side, max_wait=3, max_age=2, rsi_len=50, ema_len=21):
    """Return the latest BUY/SELL setup for one candle series, or None.
    status TRIGGERED = setup candle high/low already broken (entry happened)
    status WATCHING  = setup candle formed, waiting for the break."""
    n = len(df)
    if n < rsi_len + 5:
        return None
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    e = ema(df["Close"], ema_len).to_numpy()
    r = rsi(df["Close"], rsi_len).to_numpy()
    day = df.index.date
    buy = side == "BUY"
    for s in range(n - 1, max(rsi_len, n - 2 - max_wait - max_age), -1):
        p = s - 1
        if day[p] != day[s]:
            continue
        if buy:
            ok = c[p] > o[p] and c[p] > e[p] and r[p] > 50 and c[s] < o[s]
        else:
            ok = c[p] < o[p] and c[p] < e[p] and r[p] < 50 and c[s] > o[s]
        if not ok:
            continue
        level = h[s] if buy else l[s]
        trig = None
        dead = False
        for j in range(s + 1, min(s + max_wait, n - 1) + 1):
            if day[j] != day[s]:
                dead = True
                break
            if (buy and c[j] < e[j]) or (not buy and c[j] > e[j]):  # lost the EMA before trigger
                dead = True
                break
            if (buy and h[j] > level) or (not buy and l[j] < level):
                trig = j
                break
        if dead:
            continue
        if trig is not None:
            if n - 1 - trig > max_age:
                continue
            entry = level + TICK if buy else level - TICK
            sl = e[trig]
            when = df.index[trig]
            status = "TRIGGERED"
        else:
            if n - 1 - s > max_wait:
                continue
            entry = level + TICK if buy else level - TICK
            sl = e[n - 1]
            when = df.index[s]
            status = "WATCHING"
        risk = entry - sl if buy else sl - entry
        if risk <= 0:
            continue
        return dict(side=side, status=status, entry=entry, sl=sl, risk=risk,
                    risk_pct=risk / entry * 100,
                    target=entry + 2 * risk if buy else entry - 2 * risk,
                    setup_high=h[s], setup_low=l[s], rsi=r[-1], ema=e[-1], ltp=c[-1], time=when)
    return None


def scan_symbol(df1m, tfs, wait, age):
    found = []
    for tf in tfs:
        d = candles(df1m, tf)
        for side in ("BUY", "SELL"):
            res = detect(d, side, wait, age)
            if res:
                res["tf"] = tf
                found.append(res)
    return found


# ---------------------------------------------------------------- run
def fetch(yf, chunk, threads):
    out = {}
    try:
        data = yf.download(chunk, period="5d", interval="1m", group_by="ticker",
                           threads=threads, progress=False, auto_adjust=False)
    except Exception:
        return out
    if data is None or data.empty:
        return out
    for t in chunk:
        try:
            d = data[t] if len(chunk) > 1 else data
            d = d.dropna(subset=["Close"])
            if len(d) >= 300:
                out[t] = d
        except Exception:
            pass
    return out


def run_scan(args):
    import logging
    import yfinance as yf
    logging.getLogger("yfinance").setLevel(logging.CRITICAL)
    uni = load_universe(args.universe)
    tick = dict(uni)
    for t, nm in INDICES.items():
        tick[t] = (nm, nm)
    tickers = list(tick)
    tfs = [int(x) for x in args.tf.split(",")]
    print(f"  Scanning {len(tickers)} symbols on {tfs} minute charts ...")
    frames = {}
    t0 = time.time()
    B = args.batch
    for i in range(0, len(tickers), B):
        frames.update(fetch(yf, tickers[i:i + B], 4))
        print(f"  Downloaded {min(i + B, len(tickers))}/{len(tickers)}  (got data for {len(frames)})", end="\r")
        time.sleep(1.0)
    missing = [t for t in tickers if t not in frames]
    if missing:
        print(f"\n  Retrying {len(missing)} symbols that returned no data ...")
        for i in range(0, len(missing), 40):
            frames.update(fetch(yf, missing[i:i + 40], 2))
            time.sleep(1.5)
    print(" " * 70, end="\r")
    results, ok_count, latest = [], 0, None
    for t, d in frames.items():
        try:
            last_day = d.index[-1].date()
            dd = d[d.index.date == last_day]
            if t not in INDICES:
                if d["Close"].iloc[-1] < args.min_price:
                    continue
                if (dd["Close"] * dd["Volume"]).sum() < args.min_turnover * 1e7:
                    continue
            ok_count += 1
            lt = d.index[-1]
            latest = lt if latest is None or lt > latest else latest
            for res in scan_symbol(d, tfs, args.wait, args.age):
                sym, nm = tick[t]
                res.update(symbol=sym, name=nm)
                results.append(res)
        except Exception:
            continue
    # if the market is closed / data is old, "watching" setups are meaningless
    if latest is not None:
        lt = latest.tz_convert(IST).to_pydatetime().replace(tzinfo=None)
        now_ist = dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)
        if (now_ist - lt).total_seconds() / 60 > 20:
            results = [r for r in results if r["status"] == "TRIGGERED"]
    print(f"  Done in {time.time() - t0:.0f}s. Data for {len(frames)} of {len(tickers)} symbols, "
          f"{ok_count} liquid ones scanned, {len(results)} setups.")
    return results, ok_count, latest


# ---------------------------------------------------------------- dashboard
CSS = """
:root{--bg:#f2f4f6;--panel:#fff;--ink:#14202b;--mute:#5d6b78;--line:#dde2e7;--buy:#0a7d4f;--buyb:#e3f4ec;--sell:#c2332b;--sellb:#fbe9e7;--watch:#7a5c00;--watchb:#fff4cc;--warn:#fff4cc}
@media(prefers-color-scheme:dark){:root{--bg:#0f151b;--panel:#17202a;--ink:#e6ebf0;--mute:#93a1ae;--line:#26323d;--buy:#4cd08e;--buyb:#12372a;--sell:#ff7b72;--sellb:#3d1b19;--watch:#f0c545;--watchb:#3a3010;--warn:#3a3010}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 -apple-system,BlinkMacSystemFont,"SF Pro Text","Helvetica Neue",sans-serif}
.wrap{max-width:1240px;margin:0 auto;padding:24px 20px 48px}
h1{font-size:22px;margin:0 0 2px;font-weight:650;letter-spacing:-.01em}.sub{color:var(--mute);margin:0 0 16px}
.stats{display:flex;gap:28px;flex-wrap:wrap;margin:0 0 16px}.stats div{display:flex;flex-direction:column}
.stats b{font-size:26px;font-weight:650;font-variant-numeric:tabular-nums;line-height:1.1}.stats span{color:var(--mute);font-size:12px}
.buy b{color:var(--buy)}.sell b{color:var(--sell)}
.note{background:var(--warn);border:1px solid var(--line);border-radius:6px;padding:10px 12px;margin:0 0 16px;color:var(--ink)}
.bar{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px;align-items:center}
.bar input{flex:1;min-width:180px;padding:8px 10px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--ink);font:inherit}
.chip{padding:7px 12px;border:1px solid var(--line);border-radius:6px;background:var(--panel);color:var(--ink);font:inherit;cursor:pointer}
.chip[aria-pressed=true]{background:var(--ink);color:var(--bg);border-color:var(--ink)}
.chip:focus-visible,.bar input:focus-visible,a:focus-visible{outline:2px solid var(--buy);outline-offset:2px}
.tw{overflow-x:auto;background:var(--panel);border:1px solid var(--line);border-radius:8px}
table{border-collapse:collapse;width:100%;min-width:880px;font-variant-numeric:tabular-nums}
th,td{padding:9px 12px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
th:first-child,td:first-child,th:nth-child(2),td:nth-child(2){text-align:left}
th{font-weight:600;color:var(--mute);font-size:12px;cursor:pointer;user-select:none;position:sticky;top:0;background:var(--panel)}
tr:last-child td{border-bottom:0}
.tag{display:inline-block;padding:2px 8px;border-radius:4px;font-weight:650;font-size:12px}
.BUY{background:var(--buyb);color:var(--buy)}.SELL{background:var(--sellb);color:var(--sell)}
.WATCHING{background:var(--watchb);color:var(--watch)}.TRIGGERED{background:var(--line);color:var(--ink)}
td a{color:inherit;font-weight:600;text-decoration:none;border-bottom:1px solid var(--line)}td a:hover{border-color:var(--ink)}
.sym small{display:block;color:var(--mute);font-weight:400;max-width:230px;overflow:hidden;text-overflow:ellipsis}
.empty{padding:40px;text-align:center;color:var(--mute)}
footer{color:var(--mute);font-size:12px;margin-top:16px;max-width:820px}
"""
JS = """
const rows=[...document.querySelectorAll('#t tbody tr')];const f={side:'ALL',status:'TRIGGERED',tf:'ALL',q:''};
function apply(){let n=0;rows.forEach(r=>{const ok=(f.side=='ALL'||r.dataset.side==f.side)&&(f.status=='ALL'||r.dataset.status==f.status)&&(f.tf=='ALL'||r.dataset.tf==f.tf)&&r.dataset.q.includes(f.q);r.hidden=!ok;if(ok)n++});document.getElementById('none').hidden=n>0}
document.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{const k=b.dataset.f;f[k]=b.dataset.v;document.querySelectorAll('[data-f="'+k+'"]').forEach(x=>x.setAttribute('aria-pressed',x===b));apply()});
apply();document.getElementById('q').oninput=e=>{f.q=e.target.value.toLowerCase();apply()};
document.querySelectorAll('th').forEach((th,i)=>th.onclick=()=>{const tb=document.querySelector('#t tbody');const d=th.dataset.d=th.dataset.d=='1'?-1:1;
[...tb.rows].sort((a,b)=>{const x=a.cells[i].dataset.v??a.cells[i].innerText,y=b.cells[i].dataset.v??b.cells[i].innerText;const nx=parseFloat(x),ny=parseFloat(y);return(isNaN(nx)||isNaN(ny)?x.localeCompare(y):nx-ny)*d}).forEach(r=>tb.appendChild(r))});
"""


def chip(label, k, v, on=False):
    return f'<button class="chip" data-f="{k}" data-v="{v}" aria-pressed="{str(on).lower()}">{label}</button>'


def write_dashboard(results, scanned, latest, args):
    now = dt.datetime.now()
    nb = sum(r["side"] == "BUY" for r in results)
    ns = len(results) - nb
    order = {"TRIGGERED": 0, "WATCHING": 1}
    results = sorted(results, key=lambda r: (order[r["status"]], r["time"]), reverse=False)
    results.sort(key=lambda r: (order[r["status"]], -r["time"].timestamp()))
    note = ""
    if latest is not None:
        lt = latest.tz_convert(IST).to_pydatetime().replace(tzinfo=None)
        age_min = (dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30) - lt).total_seconds() / 60
        if age_min > 20:
            note = (f'<div class="note">Latest candle in the data is from <b>{lt:%a %d %b, %H:%M}</b> IST, so these are '
                    f'setups from the last session or from delayed data, not live signals.</div>')
    rows = []
    for r in results:
        sym = r["symbol"]
        tv = TV_INDEX.get(sym, sym.replace("&", "_").replace("-", "_"))
        link = f"https://www.tradingview.com/chart/?symbol=NSE%3A{tv}&interval={r['tf']}"
        q = html.escape(f"{sym} {r['name']}".lower())
        nm = html.escape(r["name"]) if r["name"] != sym else ""
        rows.append(
            f'<tr data-side="{r["side"]}" data-status="{r["status"]}" data-tf="{r["tf"]}" data-q="{q}">'
            f'<td class="sym"><a href="{link}" target="_blank" rel="noopener">{html.escape(sym)}</a><small>{nm}</small></td>'
            f'<td data-v="{r["side"]}"><span class="tag {r["side"]}">{r["side"]}</span> <span class="tag {r["status"]}">{r["status"].title()}</span></td>'
            f'<td>{r["tf"]} min</td>'
            f'<td data-v="{r["entry"]:.2f}">{r["entry"]:.2f}</td><td data-v="{r["sl"]:.2f}">{r["sl"]:.2f}</td>'
            f'<td data-v="{r["risk_pct"]:.3f}">{r["risk_pct"]:.2f}%</td><td data-v="{r["target"]:.2f}">{r["target"]:.2f}</td>'
            f'<td>{r["setup_high"]:.2f} / {r["setup_low"]:.2f}</td><td>{r["rsi"]:.1f}</td>'
            f'<td data-v="{r["ltp"]:.2f}">{r["ltp"]:.2f}</td>'
            f'<td data-v="{r["time"].timestamp()}">{r["time"]:%H:%M}</td></tr>')
    refresh = f'<meta http-equiv="refresh" content="{args.watch * 60 if args.watch else 0}">' if args.watch else ""
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>POC Scanner</title>{refresh}<style>{CSS}</style></head><body><div class="wrap">
<h1>POC Scanner</h1><p class="sub">RSI(50) + EMA(21) + candle breakout &middot; scanned {now:%a %d %b %Y, %H:%M:%S}</p>
<div class="stats"><div class="buy"><b>{nb}</b><span>Buy setups</span></div><div class="sell"><b>{ns}</b><span>Sell setups</span></div><div><b>{scanned}</b><span>Liquid symbols scanned</span></div></div>
{note}
<div class="bar"><input id="q" placeholder="Search stock name" aria-label="Search stock name">
{chip("All","side","ALL",True)}{chip("Buy","side","BUY")}{chip("Sell","side","SELL")}
{chip("Any status","status","ALL")}{chip("Triggered","status","TRIGGERED",True)}{chip("Watching","status","WATCHING")}
{chip("All timeframes","tf","ALL",True)}{chip("2 min","tf","2")}{chip("3 min","tf","3")}{chip("5 min","tf","5")}</div>
<div class="tw"><table id="t"><thead><tr><th>Stock</th><th>Signal</th><th>Timeframe</th><th>Entry</th><th>Stop-loss (EMA 21)</th><th>Risk</th><th>2R ref.</th><th>Setup high / low</th><th>RSI(50)</th><th>Last</th><th>Time</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table><div class="empty" id="none" hidden>No setups match these filters.</div></div>
{'' if rows else '<div class="empty">No setups found in this scan. Try again after a few candles.</div>'}
<footer><b>Triggered</b>: the setup candle's high (buy) or low (sell) has already broken. <b>Watching</b>: the setup candle has formed and the break has not happened yet; entry is the level shown. Stop-loss is the EMA(21) value at that moment; trail it yourself as the trade moves. 2R is only a reference level. Yahoo Finance data is unofficial and can be delayed or incomplete, so confirm on your chart before acting. These are research alerts, not advice, and the program places no orders.</footer>
</div><script>{JS}</script></body></html>"""
    os.makedirs(HOME, exist_ok=True)
    open(OUT_HTML, "w", encoding="utf-8").write(page)


def main():
    ap = argparse.ArgumentParser(prog="stock", description="POC scanner for NSE stocks")
    ap.add_argument("--universe", choices=["all", "nifty50"], default="all")
    ap.add_argument("--tf", default="2,3,5", help="timeframes in minutes, comma separated")
    ap.add_argument("--wait", type=int, default=3, help="candles to wait for the break after the setup candle")
    ap.add_argument("--age", type=int, default=1, help="show triggers up to this many candles old")
    ap.add_argument("--min-price", type=float, default=20, help="skip stocks priced below this")
    ap.add_argument("--min-turnover", type=float, default=5, help="skip stocks with last-session turnover below this many crore")
    ap.add_argument("--batch", type=int, default=60)
    ap.add_argument("--watch", type=int, default=0, metavar="MIN", help="rescan every MIN minutes")
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args()
    print("\n  POC Scanner - NSE\n")
    opened = False
    while True:
        res, scanned, latest = run_scan(args)
        write_dashboard(res, scanned, latest, args)
        if not args.no_open and not opened:
            webbrowser.open("file://" + OUT_HTML)
            opened = True
        print(f"  Dashboard: {OUT_HTML}")
        if not args.watch:
            break
        print(f"  Next scan in {args.watch} min. Press Ctrl+C to stop.")
        try:
            time.sleep(args.watch * 60)
        except KeyboardInterrupt:
            break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n  Stopped.")
