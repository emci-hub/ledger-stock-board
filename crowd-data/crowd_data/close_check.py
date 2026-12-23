"""Did the stock store get the last session's close? Used by daily_run.ps1 to retry the price fetch when the
provider posts the day's close late (Dec 21: the 6 PM run logged 'no stock price' for all 75 tickers).
Prints the number of names still missing and exits 1 when any are; the caller retries, then carries on (never fails the run).
Holidays are not known here: a holiday looks like a missing session, so the caller only retries a few times."""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

CLOSE_ET_HOUR = 17          # after 5 PM New York the day's close should be posted


def expected_session(now_utc: pd.Timestamp) -> pd.Timestamp:
    et = pd.Timestamp(now_utc).tz_convert("America/New_York")
    day = pd.Timestamp(et.date())
    if et.weekday() < 5 and et.hour >= CLOSE_ET_HOUR:
        return day
    return (day - pd.offsets.BDay(1)).normalize()


def missing(stock_dir: Path, session: pd.Timestamp) -> list[str]:
    out = []
    for f in sorted(Path(stock_dir).glob("*.parquet")):
        if f.name.endswith((".splits.parquet", ".all.parquet")):
            continue
        d = pd.to_datetime(pd.read_parquet(f, columns=["date"])["date"])
        if not len(d) or d.max() < session:
            out.append(f.stem)
    return out


def main() -> int:
    from crowd_data.config import data_root, load_config
    root = data_root(load_config())
    session = expected_session(pd.Timestamp.now(tz="UTC"))
    gone = missing(root / "store" / "stocks", session)
    print(f"{len(gone)} names without the {session.date()} close" + (f": {', '.join(gone[:8])}" if gone else ""))
    return 1 if gone else 0


if __name__ == "__main__":
    sys.exit(main())
