"""Data access. The model tables are rebuilt by the validated pipeline in _DaxValidation (the same Power Query
rules proven against DAX in Phase 2); notebooks read the parquet layers written by 01_data_preparation."""
from __future__ import annotations

import hashlib
import sys

import pandas as pd

from .config import DATA, OUTPUTS, VALIDATION

SCALE = 10_000  # currency columns in the pipeline are int64 ten-thousandths


def model_tables(rebuild: bool = False) -> dict[str, pd.DataFrame]:
    """All semantic-model tables, with currency converted to float dollars."""
    if str(VALIDATION) not in sys.path:
        sys.path.insert(0, str(VALIDATION))
    from pipeline import CURRENCY, load_model  # noqa: E402
    m = load_model(rebuild=rebuild, verbose=False)
    out = {}
    for name, df in m.items():
        df = df.copy()
        for t, c in CURRENCY:
            if t == name and c in df.columns:
                df[c] = df[c].astype("Float64") / SCALE
                df[c] = df[c].astype("float64")
        out[name] = df
    return out


def save_layer(df: pd.DataFrame, name: str) -> None:
    df.to_parquet(DATA / f"{name}.parquet", index=False)


def layer(name: str) -> pd.DataFrame:
    """Read a parquet layer written by 01_data_preparation."""
    return pd.read_parquet(DATA / f"{name}.parquet")


def export_csv(df: pd.DataFrame, name: str) -> dict:
    """UTF-8 CSV with ISO dates in outputs\\; returns a manifest row."""
    path = OUTPUTS / f"{name}.csv"
    df.to_csv(path, index=False, encoding="utf-8", date_format="%Y-%m-%d")
    return {"file": path.name, "rows": len(df), "columns": df.shape[1],
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest().upper()}
