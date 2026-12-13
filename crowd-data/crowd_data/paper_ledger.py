"""The paper desk's own ledger (Constitution rules 4, 6, 7, 8). SQLite under data_root, outside git.
Append-only: triggers refuse every UPDATE and DELETE, so nothing is edited after the fact. State (bankroll, seats, status)
is the newest event row, never an edited row. A trade must be logged before its outcome can exist."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd

SCHEMA = {
    "chain_snapshots": "id INTEGER PRIMARY KEY, ticker TEXT NOT NULL, taken_at TEXT NOT NULL, day TEXT NOT NULL, source TEXT NOT NULL, "
                       "spot REAL, n_raw INTEGER NOT NULL, n_kept INTEGER NOT NULL, drops TEXT NOT NULL, error TEXT",
    "chain_quotes": "id INTEGER PRIMARY KEY, snapshot_id INTEGER NOT NULL REFERENCES chain_snapshots(id), expiry TEXT NOT NULL, "
                    "type TEXT NOT NULL, strike REAL NOT NULL, bid REAL NOT NULL, ask REAL NOT NULL, iv REAL, open_interest REAL, volume REAL",
    "paper_trades": "id INTEGER PRIMARY KEY, model_id TEXT NOT NULL, ticker TEXT NOT NULL, side TEXT NOT NULL CHECK (side IN ('CALL','PUT')), "
                    "strike REAL NOT NULL, expiry TEXT NOT NULL, entry_bid REAL NOT NULL, entry_ask REAL NOT NULL, contracts INTEGER NOT NULL, "
                    "costs REAL NOT NULL, logged_at TEXT NOT NULL, snapshot_id INTEGER REFERENCES chain_snapshots(id), exit_rule TEXT, why TEXT",
    "trade_outcomes": "id INTEGER PRIMARY KEY, trade_id INTEGER NOT NULL UNIQUE REFERENCES paper_trades(id), closed_at TEXT NOT NULL, "
                      "exit_price REAL NOT NULL, reason TEXT NOT NULL",
    "no_trade_calls": "id INTEGER PRIMARY KEY, model_id TEXT NOT NULL, ticker TEXT NOT NULL, day TEXT NOT NULL, logged_at TEXT NOT NULL, "
                      "reasons TEXT, UNIQUE (model_id, ticker, day)",
    "no_trade_grades": "id INTEGER PRIMARY KEY, call_id INTEGER NOT NULL UNIQUE REFERENCES no_trade_calls(id), graded_at TEXT NOT NULL, "
                       "actual_move_pct REAL NOT NULL, verdict TEXT NOT NULL",
    "bankroll_events": "id INTEGER PRIMARY KEY, model_id TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, amount REAL NOT NULL, note TEXT",
    "model_seats": "id INTEGER PRIMARY KEY, seat TEXT NOT NULL, model_id TEXT NOT NULL, status TEXT NOT NULL, at TEXT NOT NULL, note TEXT",
    "promotions": "id INTEGER PRIMARY KEY, at TEXT NOT NULL, kind TEXT NOT NULL, model_id TEXT NOT NULL, from_model_id TEXT, evidence TEXT NOT NULL",
}


def _iso(ts) -> str:
    return pd.Timestamp(ts).isoformat()


class Ledger:
    TABLES = tuple(SCHEMA)

    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.raw = sqlite3.connect(str(path))
        self.raw.execute("PRAGMA foreign_keys = ON")
        for name, cols in SCHEMA.items():
            self.raw.execute(f"CREATE TABLE IF NOT EXISTS {name} ({cols})")
            for op in ("UPDATE", "DELETE"):
                self.raw.execute(f"CREATE TRIGGER IF NOT EXISTS {name}_no_{op.lower()} BEFORE {op} ON {name} "
                                 f"BEGIN SELECT RAISE(ABORT, '{name} is append-only'); END")
        self.raw.commit()

    def count(self, table: str) -> int:
        return self.raw.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def has_snapshot(self, ticker: str, day: str) -> bool:
        """A successful snapshot for this ticker and day exists (a failed one does not block a retry)."""
        return self.raw.execute("SELECT 1 FROM chain_snapshots WHERE ticker=? AND day=? AND error IS NULL", (ticker, day)).fetchone() is not None

    def add_snapshot(self, *, ticker, taken_at, source, spot, n_raw, n_kept, drops, error=None) -> int:
        cur = self.raw.execute(
            "INSERT INTO chain_snapshots (ticker, taken_at, day, source, spot, n_raw, n_kept, drops, error) VALUES (?,?,?,?,?,?,?,?,?)",
            (ticker, _iso(taken_at), pd.Timestamp(taken_at).strftime("%Y-%m-%d"), source, spot, n_raw, n_kept, json.dumps(drops), error))
        self.raw.commit()
        return cur.lastrowid

    def add_quotes(self, snapshot_id: int, kept: pd.DataFrame) -> None:
        rows = [(snapshot_id, str(r.expiry)[:10], str(r.type).upper()[0], float(r.strike), float(r.bid), float(r.ask),
                 None if pd.isna(r.iv) else float(r.iv), None if pd.isna(r.open_interest) else float(r.open_interest),
                 None if pd.isna(r.volume) else float(r.volume)) for r in kept.itertuples()]
        self.raw.executemany("INSERT INTO chain_quotes (snapshot_id, expiry, type, strike, bid, ask, iv, open_interest, volume) VALUES (?,?,?,?,?,?,?,?,?)", rows)
        self.raw.commit()

    def add_seat(self, *, seat, model_id, status, at, note=None) -> int:
        cur = self.raw.execute("INSERT INTO model_seats (seat, model_id, status, at, note) VALUES (?,?,?,?,?)", (seat, model_id, status, _iso(at), note))
        self.raw.commit()
        return cur.lastrowid

    def seats(self) -> pd.DataFrame:
        """Newest status per model (state = the newest event row, never an edited row)."""
        return pd.read_sql_query("SELECT s.* FROM model_seats s JOIN (SELECT model_id, MAX(id) mid FROM model_seats GROUP BY model_id) m ON s.id = m.mid", self.raw)

    def add_trade(self, *, model_id, ticker, side, strike, expiry, entry_bid, entry_ask, contracts, costs, logged_at,
                  snapshot_id=None, exit_rule=None, why=None) -> int:
        cur = self.raw.execute(
            "INSERT INTO paper_trades (model_id, ticker, side, strike, expiry, entry_bid, entry_ask, contracts, costs, logged_at, snapshot_id, exit_rule, why) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (model_id, ticker, side, strike, str(expiry)[:10], entry_bid, entry_ask, contracts, costs, _iso(logged_at), snapshot_id, exit_rule, why))
        self.raw.commit()
        return cur.lastrowid

    def add_outcome(self, *, trade_id, closed_at, exit_price, reason) -> int:
        if self.raw.execute("SELECT 1 FROM paper_trades WHERE id=?", (trade_id,)).fetchone() is None:
            raise sqlite3.IntegrityError("outcome for a trade that was never logged")
        cur = self.raw.execute("INSERT INTO trade_outcomes (trade_id, closed_at, exit_price, reason) VALUES (?,?,?,?)",
                               (trade_id, _iso(closed_at), exit_price, reason))
        self.raw.commit()
        return cur.lastrowid
