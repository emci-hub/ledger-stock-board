"""DoltHub SQL API client: windowed by date, rate-limited, retried. Read-only queries on public databases.

Big DoltHub tables are keyed (date, act_symbol). A query that filters only by symbol scans the whole
table and times out, so every big-table read here is a date window plus a symbol list.
"""
from __future__ import annotations

import csv
import io
import subprocess
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

import requests

# get_json(url, params) -> dict. Injected so tests never touch the network.
JsonGetter = Callable[[str, dict], dict]


class DoltHubRefused(IOError):
    """HTTP 401/403 from DoltHub: never retried."""


class QueryTooBig(IOError):
    """The API cut the result short or timed out: ask for a smaller window."""


def http_json(cfg: dict, log: Callable[[str], None] = print) -> JsonGetter:
    """Every request has a timeout (download.timeout_seconds), so a dead connection can't hang forever.
    Each retry prints a line, so a slow DoltHub is visible instead of silent."""
    d = cfg["dolthub"]
    ua = cfg["download"]["user_agent"]

    def get(url: str, params: dict) -> dict:
        wait = d["backoff_seconds"]
        for attempt in range(d["retries"] + 1):
            try:
                r = requests.get(url, params=params, timeout=cfg["download"]["timeout_seconds"],
                                 headers={"User-Agent": ua})
            except (requests.ConnectionError, requests.Timeout) as exc:
                if attempt == d["retries"]:
                    raise
                log(f"  DoltHub not answering ({type(exc).__name__}); retry {attempt + 1}/{d['retries']} in {wait}s")
                time.sleep(wait)
                wait *= 2
                continue
            if r.status_code in (429, 500, 502, 503, 504) and attempt < d["retries"]:
                log(f"  DoltHub HTTP {r.status_code}; retry {attempt + 1}/{d['retries']} in {wait}s")
                time.sleep(wait)
                wait *= 2
                continue
            if r.status_code in (401, 403):
                # Refused, not busy: retrying would only make it worse. Stop and say what to do instead.
                raise DoltHubRefused(f"DoltHub refused the request (HTTP {r.status_code}), likely a rate limit on its "
                                     "SQL API. Stop for now; try again later or use a local clone (--clone-dir).")
            r.raise_for_status()
            return r.json()
        raise IOError(f"DoltHub kept failing: {url}")

    return get


def local_json(cfg: dict, folder: str | Path, run=subprocess.run) -> JsonGetter:
    """Same answers as http_json, but from a local `dolt clone` folder via the dolt CLI.
    No network, no rate limit, no server timeout: big windows are fine."""
    exe = cfg["dolthub"]["dolt_exe"]

    def get(url: str, params: dict) -> dict:
        out = run([exe, "sql", "-r", "csv", "-q", params["q"]], cwd=str(folder), capture_output=True, text=True)
        if out.returncode != 0:
            return {"query_execution_status": "Error", "query_execution_message": (out.stderr or out.stdout).strip()}
        rows = [{k: (v if v != "" else None) for k, v in r.items()} for r in csv.DictReader(io.StringIO(out.stdout))]
        return {"query_execution_status": "Success", "rows": rows}

    get.local = True
    return get


def use_local_windows(dolt: "Dolt") -> None:
    """A local clone has no row limit or timeout: query a year at a time and don't pause between queries."""
    dolt.cfg = {**dolt.cfg, "window_days": dolt.cfg["local_window_days"], "delay_seconds": 0}


def _quote_list(symbols: list[str]) -> str:
    return ",".join("'" + s.replace("'", "") + "'" for s in symbols)


class Dolt:
    def __init__(self, cfg: dict, repo: str, get: JsonGetter, sleep: Callable[[float], None] = time.sleep):
        self.cfg = cfg["dolthub"]
        self.url = f"{self.cfg['api'].rstrip('/')}/{repo}/{self.cfg['branch']}"
        self.get, self.sleep = get, sleep
        self.calls = 0

    def query(self, sql: str) -> list[dict]:
        if self.calls:
            self.sleep(self.cfg["delay_seconds"])
        self.calls += 1
        body = self.get(self.url, {"q": sql})
        status = body.get("query_execution_status")
        if status == "Success":
            return body.get("rows", [])
        msg = str(body.get("query_execution_message", ""))
        if status == "RowLimit" or "deadline" in msg.lower() or "timeout" in msg.lower():
            raise QueryTooBig(f"{status}: {msg}")
        raise IOError(f"DoltHub query failed ({status}): {msg} | {sql}")

    def window(self, table: str, symbols: list[str], start: date, end: date, columns: str = "*") -> list[dict]:
        """Rows for these symbols with start <= date <= end. Splits the window in half if it is too big."""
        sql = (f"SELECT {columns} FROM `{table}` WHERE date >= '{start}' AND date <= '{end}' "
               f"AND act_symbol IN ({_quote_list(symbols)})")
        try:
            return self.query(sql)
        except QueryTooBig:
            if (end - start).days + 1 <= self.cfg["min_window_days"]:
                if len(symbols) == 1:
                    raise
                half = len(symbols) // 2
                return (self.window(table, symbols[:half], start, end, columns)
                        + self.window(table, symbols[half:], start, end, columns))
            mid = start + timedelta(days=((end - start).days + 1) // 2 - 1)
            return self.window(table, symbols, start, mid, columns) + self.window(table, symbols, mid + timedelta(days=1), end, columns)

    def range(self, table: str, symbols: list[str], start: date, end: date, columns: str = "*",
              progress: Callable[[date, list[dict]], None] | None = None) -> list[dict]:
        """All rows in [start, end], walked in config-sized windows and ticker batches.
        progress(window_end, rows_of_that_window) runs after each finished window."""
        rows: list[dict] = []
        step = timedelta(days=self.cfg["window_days"])
        n = self.cfg["tickers_per_request"]
        cur = start
        while cur <= end:
            stop = min(cur + step - timedelta(days=1), end)
            got: list[dict] = []
            for i in range(0, len(symbols), n):
                got += self.window(table, symbols[i:i + n], cur, stop, columns)
            rows += got
            if progress:
                progress(stop, got)
            cur = stop + timedelta(days=1)
        return rows

    def small_table(self, table: str, symbols: list[str]) -> list[dict]:
        """Whole rows for these symbols from a symbol-keyed table (split, dividend, earnings).
        Halves the symbol list whenever a result is too big."""
        rows: list[dict] = []
        n = self.cfg["tickers_per_request"]
        for i in range(0, len(symbols), n):
            rows += self._symbols(table, symbols[i:i + n])
        return rows

    def _symbols(self, table: str, symbols: list[str]) -> list[dict]:
        try:
            return self.query(f"SELECT * FROM `{table}` WHERE act_symbol IN ({_quote_list(symbols)})")
        except QueryTooBig:
            if len(symbols) == 1:
                raise
            half = len(symbols) // 2
            return self._symbols(table, symbols[:half]) + self._symbols(table, symbols[half:])
