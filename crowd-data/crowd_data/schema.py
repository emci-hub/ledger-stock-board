"""One clean options schema for every source. Missing values stay null; nothing is guessed."""
from __future__ import annotations

import pandas as pd

OPTIONS_COLUMNS: dict[str, str] = {
    "date": "datetime64[ns]",
    "ticker": "string",
    "expiry": "datetime64[ns]",
    "strike": "float64",
    "type": "string",           # "C" or "P"
    "bid": "float64",
    "ask": "float64",
    "mid": "float64",
    "volume": "float64",        # float so a missing value stays null instead of 0
    "open_interest": "float64",
    "iv": "float64",
    "delta": "float64",
    "underlying_close": "float64",
    "dte": "Int64",
    "source": "string",
}

REQUIRED_NOT_NULL = ("date", "ticker", "expiry", "strike", "type", "source")


def add_mid(df: pd.DataFrame) -> pd.Series:
    """Mid only when both sides are real: bid >= 0, ask > 0 and ask >= bid. Otherwise null."""
    ok = df["bid"].notna() & df["ask"].notna() & (df["bid"] >= 0) & (df["ask"] > 0) & (df["ask"] >= df["bid"])
    return ((df["bid"] + df["ask"]) / 2).where(ok)


def add_dte(df: pd.DataFrame) -> pd.Series:
    """Calendar days from quote date to expiry."""
    return (df["expiry"] - df["date"]).dt.days.astype("Int64")


def to_clean(df: pd.DataFrame, source: str) -> pd.DataFrame:
    """Shape an adapter's frame into the clean schema. Columns the source lacks become null."""
    out = pd.DataFrame(index=df.index)
    for col in OPTIONS_COLUMNS:
        out[col] = df[col] if col in df.columns else pd.NA
    out["source"] = source
    out["date"] = pd.to_datetime(out["date"])
    out["expiry"] = pd.to_datetime(out["expiry"])
    out["ticker"] = out["ticker"].astype("string").str.upper()
    out["type"] = out["type"].astype("string").str.upper().str[0]
    for col, dtype in OPTIONS_COLUMNS.items():
        if dtype == "float64":
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("float64")
    out["mid"] = add_mid(out)
    out["dte"] = add_dte(out)
    for col, dtype in OPTIONS_COLUMNS.items():
        if dtype == "string":
            out[col] = out[col].astype("string")
    return out[list(OPTIONS_COLUMNS)].reset_index(drop=True)


def validate(df: pd.DataFrame) -> list[str]:
    """Return a list of problems; empty means the frame matches the schema."""
    problems: list[str] = []
    if list(df.columns) != list(OPTIONS_COLUMNS):
        problems.append(f"columns {list(df.columns)} != {list(OPTIONS_COLUMNS)}")
        return problems
    for col, dtype in OPTIONS_COLUMNS.items():
        if str(df[col].dtype) != dtype:
            problems.append(f"{col}: dtype {df[col].dtype}, expected {dtype}")
    for col in REQUIRED_NOT_NULL:
        if df[col].isna().any():
            problems.append(f"{col}: {int(df[col].isna().sum())} null values")
    bad_type = ~df["type"].isin(["C", "P"])
    if bad_type.any():
        problems.append(f"type: {int(bad_type.sum())} values not C/P")
    if (df["expiry"] < df["date"]).any():
        problems.append("expiry before quote date")
    return problems


def conform(df: pd.DataFrame) -> pd.DataFrame:
    """Re-apply schema dtypes after a Parquet round trip (which reads strings back as object)."""
    out = df[list(OPTIONS_COLUMNS)].copy()
    for col, dtype in OPTIONS_COLUMNS.items():
        out[col] = out[col].astype(dtype)
    return out
