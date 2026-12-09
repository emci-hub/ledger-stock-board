r"""
Push option chains from this PC to the Stock Desk (Phase 6). The server never
pulls chains; this script does, and posts them to POST /api/desk/options with
the same DESK_PRICE_TOKEN as the price push. Row columns match the crowd-data
options schema (crowd-data/crowd_data/schema.py).

Usage (PowerShell, one per line):
    pip install yfinance
    $env:DESK_PRICE_TOKEN = "<value from Render>"
    python scripts/push_desk_options.py                      # yfinance, tickers with a live desk record
    python scripts/push_desk_options.py NVDA                 # or name them
    python scripts/push_desk_options.py --from-store D:\crowd-data-root   # newest day in the crowd-data store
    python scripts/push_desk_options.py --dry-run            # pull and count, push nothing

Options: --strike-band 30 (keep strikes within ±30% of the close) · --max-days 800 (expiries up to)
         --date YYYY-MM-DD (store mode: that quote date) · --site https://stocks.emgens.com
yfinance chains are delayed and personal-use only; open interest is the prior session's.
The token is read from $DESK_PRICE_TOKEN or ~/.secrets/desk_price_token and never printed.
"""
import glob
import math
import os
import sys
from datetime import date as _date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from push_desk_prices import SITE, arg_value, http, load_token  # noqa: E402

CHUNK = 5000
VALUE_FLAGS = {"--site", "--strike-band", "--max-days", "--from-store", "--date"}


def num(x):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def in_band(strike, close, band_pct):
    return close and abs(strike - close) <= close * band_pct / 100.0


def pull_yfinance(tickers, band_pct, max_days):
    import yfinance as yf

    rows = []
    for t in tickers:
        tk = yf.Ticker(t)
        hist = tk.history(period="5d", interval="1d", auto_adjust=False)
        if hist is None or hist.empty:
            print(f"WARN no price for {t}; skipped")
            continue
        quote_date = hist.index[-1].strftime("%Y-%m-%d")
        close = num(hist["Close"].iloc[-1])
        for expiry in tk.options or []:
            if (_date.fromisoformat(expiry) - _date.fromisoformat(quote_date)).days > max_days:
                continue
            ch = tk.option_chain(expiry)
            for kind, df in (("C", ch.calls), ("P", ch.puts)):
                for _, r in df.iterrows():
                    strike = num(r.get("strike"))
                    if strike is None or not in_band(strike, close, band_pct):
                        continue
                    rows.append({
                        "ticker": t, "date": quote_date, "expiry": expiry, "strike": strike, "type": kind,
                        "bid": num(r.get("bid")), "ask": num(r.get("ask")),
                        "volume": num(r.get("volume")), "open_interest": num(r.get("openInterest")),
                        "iv": num(r.get("impliedVolatility")), "underlying_close": close,
                    })
    return rows, "yfinance"


def pull_store(root, tickers, band_pct, max_days, want_date):
    import pandas as pd

    rows = []
    for t in tickers:
        files = sorted(glob.glob(os.path.join(root, "store", "options", "*", t, "*.parquet")))
        if not files:
            print(f"WARN no store files for {t}; skipped")
            continue
        df = pd.read_parquet(files[-1]) if not want_date else pd.concat(pd.read_parquet(f) for f in files)
        df["date"] = pd.to_datetime(df["date"])
        day = pd.Timestamp(want_date) if want_date else df["date"].max()
        df = df[df["date"] == day]
        if df.empty:
            print(f"WARN {t}: no rows on {day.date()}; skipped")
            continue
        df["expiry"] = pd.to_datetime(df["expiry"])
        df = df[(df["expiry"] - df["date"]).dt.days.between(1, max_days)]
        for _, r in df.iterrows():
            close = num(r.get("underlying_close"))
            strike = num(r.get("strike"))
            if strike is None or (close and not in_band(strike, close, band_pct)):
                continue
            rows.append({
                "ticker": t, "date": r["date"].strftime("%Y-%m-%d"), "expiry": r["expiry"].strftime("%Y-%m-%d"),
                "strike": strike, "type": str(r.get("type", ""))[:1].upper(),
                **{k: num(r.get(k)) for k in ("bid", "ask", "mid", "volume", "open_interest", "iv", "delta", "underlying_close")},
            })
    return rows, "crowd_store"


def main():
    site = arg_value("--site", SITE).rstrip("/")
    band = float(arg_value("--strike-band", "30"))
    max_days = int(arg_value("--max-days", "800"))
    store = arg_value("--from-store", "") or ""
    want_date = arg_value("--date", "") or None
    dry = "--dry-run" in sys.argv
    named, i = [], 1
    while i < len(sys.argv):
        a = sys.argv[i]
        if a in VALUE_FLAGS:
            i += 2
            continue
        if not a.startswith("--"):
            named.append(a.upper())
        i += 1

    token = load_token()
    if not token and not dry:
        sys.exit("No DESK_PRICE_TOKEN set (env var or ~/.secrets/desk_price_token).")
    tickers = named
    if not tickers:
        st, body = http("GET", site, "/api/desk/tickers", token)
        if st != 200:
            sys.exit(f"Could not list tickers: {st} {body.get('error', '')}")
        tickers = body.get("tickers", [])
    if not tickers:
        print("No tickers with a live desk record yet. Nothing to push.")
        return

    if store:
        rows, source = pull_store(store, tickers, band, max_days, want_date)
    else:
        rows, source = pull_yfinance(tickers, band, max_days)
    print(f"Pulled {len(rows)} option rows ({source}) for {', '.join(tickers)}")
    if dry or not rows:
        return
    for start in range(0, len(rows), CHUNK):
        st, body = http("POST", site, "/api/desk/options", token, {"source": source, "rows": rows[start:start + CHUNK]})
        iv = [x for x in body.get("iv", []) if x.get("iv30") is not None]
        print("POST", st, {"stored": body.get("stored"), "iv_points": len(iv), **({"error": body["error"]} if "error" in body else {})})
        if st != 201:
            sys.exit(1)


if __name__ == "__main__":
    main()
