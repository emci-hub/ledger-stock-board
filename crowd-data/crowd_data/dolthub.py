"""DoltHub SQL API client: paged, rate-limited, retried. Read-only queries against public databases."""
from __future__ import annotations

import time
from typing import Callable

import requests

# get_json(url, params) -> dict. Injected so tests never touch the network.
JsonGetter = Callable[[str, dict], dict]


def http_json(cfg: dict) -> JsonGetter:
    d = cfg["dolthub"]
    ua = cfg["download"]["user_agent"]

    def get(url: str, params: dict) -> dict:
        wait = d["backoff_seconds"]
        for attempt in range(d["retries"] + 1):
            r = requests.get(url, params=params, timeout=cfg["download"]["timeout_seconds"],
                             headers={"User-Agent": ua})
            if r.status_code in (429, 500, 502, 503, 504) and attempt < d["retries"]:
                time.sleep(wait)
                wait *= 2
                continue
            r.raise_for_status()
            return r.json()
        raise IOError(f"DoltHub kept failing: {url}")

    return get


class Dolt:
    def __init__(self, cfg: dict, repo: str, get: JsonGetter, sleep: Callable[[float], None] = time.sleep):
        d = cfg["dolthub"]
        self.url = f"{d['api'].rstrip('/')}/{repo}/{d['branch']}"
        self.get, self.sleep, self.delay = get, sleep, d["delay_seconds"]
        self.page_rows = d["page_rows"]
        self.calls = 0

    def query(self, sql: str) -> list[dict]:
        if self.calls:
            self.sleep(self.delay)
        self.calls += 1
        body = self.get(self.url, {"q": sql})
        status = body.get("query_execution_status")
        if status != "Success":
            raise IOError(f"DoltHub query not complete ({status}): {body.get('query_execution_message')} | {sql}")
        return body.get("rows", [])

    def paged_by_date(self, table: str, symbol: str, start: str, date_col: str = "date") -> list[dict]:
        """All rows for one symbol from start, paged by date so no page can hit the API's row cap."""
        sym = symbol.replace("'", "")
        rows, after = [], None
        while True:
            cond = f"{date_col} > '{after}'" if after else f"{date_col} >= '{start}'"
            page = self.query(f"SELECT * FROM `{table}` WHERE act_symbol = '{sym}' AND {cond} "
                              f"ORDER BY {date_col} LIMIT {self.page_rows}")
            rows.extend(page)
            if len(page) < self.page_rows:
                return rows
            after = page[-1][date_col]

    def all_for(self, table: str, symbol: str) -> list[dict]:
        sym = symbol.replace("'", "")
        return self.query(f"SELECT * FROM `{table}` WHERE act_symbol = '{sym}'")
