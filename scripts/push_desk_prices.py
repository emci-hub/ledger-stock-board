"""
Push end-of-day closes from this PC to the Stock Desk (Phase 3, ruling B5).

The server never runs yfinance; this script does, on the owner's machine, and
pushes the closes to POST /api/desk/prices with the DESK_PRICE_TOKEN.

Usage (PowerShell, one per line):
    pip install yfinance
    $env:DESK_PRICE_TOKEN = "<value from Render>"
    python scripts/push_desk_prices.py              # tickers = those with a live desk record
    python scripts/push_desk_prices.py NVDA TSLA    # or name them
    python scripts/push_desk_prices.py --dry-run    # pull and print, push nothing

Options: --period 6mo (yfinance period, default 6mo) · --site https://stocks.emgens.com
The token is read from $DESK_PRICE_TOKEN or ~/.secrets/desk_price_token and never printed.
"""
import json
import os
import sys
import urllib.error
import urllib.request

SITE = "https://stocks.emgens.com"
SOURCE = "yfinance"


def arg_value(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return default


def load_token():
    tok = os.environ.get("DESK_PRICE_TOKEN", "").strip()
    if tok:
        return tok
    path = os.path.expanduser("~/.secrets/desk_price_token")
    if os.path.exists(path):
        return open(path).read().strip()
    return ""


def http(method, site, path, token, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(site + path, data=data, method=method, headers={
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "desk-price-push",
        "Authorization": "Bearer " + token,
    })
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except ValueError:
            return e.code, {}
    except Exception as e:  # site asleep, network down
        return None, {"error": str(e)}


def pull_closes(tickers, period):
    import yfinance as yf  # imported here so --help works without it

    out = []
    for t in tickers:
        hist = yf.Ticker(t).history(period=period, interval="1d", auto_adjust=False)
        if hist is None or hist.empty:
            print(f"WARN no data for {t} (left out, the card will show it as stale)")
            continue
        for idx, row in hist.iterrows():
            close = row.get("Close")
            if close is None or close != close or close <= 0:  # skip NaN / bad rows
                continue
            out.append({"ticker": t, "date": idx.strftime("%Y-%m-%d"), "close": round(float(close), 4)})
    return out


def main():
    site = arg_value("--site", SITE).rstrip("/")
    period = arg_value("--period", "6mo")
    dry = "--dry-run" in sys.argv
    skip = {"--site", "--period"}
    named, i = [], 1
    while i < len(sys.argv):
        a = sys.argv[i]
        if a in skip:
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
        if st is None or st >= 500:
            print("Site may be asleep, retrying in 60s")
            import time
            time.sleep(60)
            st, body = http("GET", site, "/api/desk/tickers", token)
        if st != 200:
            sys.exit(f"Could not list tickers: {st} {body.get('error', '')}")
        tickers = body.get("tickers", [])
    if not tickers:
        print("No tickers with a live desk record yet. Nothing to push.")
        return

    closes = pull_closes(tickers, period)
    print(f"Pulled {len(closes)} closes for {len(tickers)} ticker(s): {', '.join(tickers)}")
    if dry:
        print(json.dumps(closes[-5:], indent=1))
        return
    for start in range(0, len(closes), 5000):
        chunk = closes[start:start + 5000]
        st, body = http("POST", site, "/api/desk/prices", token, {"source": SOURCE, "closes": chunk})
        print("POST", st, {k: body.get(k) for k in ("stored", "tickers", "error", "fields") if k in body})
        if st != 201:
            sys.exit(1)


if __name__ == "__main__":
    main()
