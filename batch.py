"""Batch CSV processing for AeroTrace, kept free of Streamlit so it can be tested."""

from __future__ import annotations

import io
import re
from typing import Dict, List, Optional, Tuple

import pandas as pd

from aqi_engine import POLLUTANTS, compute_aqi

_COLUMN_NAMES = {symbol.upper().replace(".", ""): symbol for symbol in POLLUTANTS}


def match_pollutant_col(col_name: str) -> Optional[str]:
    """Map a CSV header such as "PM 2.5" or "CO (mg/m3)" to a pollutant symbol.

    A bracketed unit is accepted only if it is the CPCB unit, because values are not converted.
    """
    name, unit = re.fullmatch(r"\s*(.*?)\s*(?:[(\[](.*?)[)\]])?\s*", str(col_name), re.S).groups()
    symbol = _COLUMN_NAMES.get(re.sub(r"[\s._-]", "", name).upper())
    if symbol and unit:
        unit = unit.lower().replace(" ", "").replace("\u00b5", "u").replace("\u03bc", "u")
        if unit.replace("\u00b3", "3").replace("^", "") != POLLUTANTS[symbol].unit:
            return None
    return symbol


def read_csv(data: bytes) -> pd.DataFrame:
    """Read an uploaded CSV. Raises ValueError with a readable message."""
    try:
        try:
            return pd.read_csv(io.BytesIO(data), encoding="utf-8-sig")
        except UnicodeDecodeError:
            return pd.read_csv(io.BytesIO(data), encoding="cp1252")  # Excel on Windows
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError) as exc:
        raise ValueError(f"Could not read this CSV file: {exc}") from exc


def process_batch(df_in: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
    """Compute NAQI for every row and return (annotated rows, warnings)."""
    if df_in.empty:
        raise ValueError("The CSV file has no data rows.")

    matched: Dict[str, str] = {}
    for col in df_in.columns:
        symbol = match_pollutant_col(col)
        if symbol is None:
            continue
        if symbol in matched:
            raise ValueError(f"Columns '{matched[symbol]}' and '{col}' both look like {symbol}. Keep one.")
        matched[symbol] = col
    if not matched:
        raise ValueError(
            "No recognized pollutant columns found. Expected names like PM2.5, PM10, NO2, SO2, CO, O3, "
            "with CPCB units if a unit is given."
        )

    records = []
    ignored = 0
    for _, row in df_in.iterrows():
        conc: Dict[str, float] = {}
        for symbol, col in matched.items():
            val = pd.to_numeric(row[col], errors="coerce")
            if pd.notna(val):
                conc[symbol] = float(val)
            elif pd.notna(row[col]) and str(row[col]).strip():
                ignored += 1
        res = compute_aqi(conc)
        record = row.to_dict()
        record["Valid_AQI"] = res.valid
        record["Overall_AQI"] = res.overall_aqi
        record["Rounded_AQI"] = res.rounded_aqi
        record["Category"] = res.category if res.valid else f"Invalid: {res.error}"
        record["Dominant_Pollutant"] = res.dominant_pollutant
        records.append(record)

    out = pd.DataFrame(records)
    out["Overall_AQI"] = out["Overall_AQI"].astype("float64")
    out["Rounded_AQI"] = out["Rounded_AQI"].astype("Int64")

    warnings = []
    # Station, Date and other metadata are expected; a skipped pollutant column is not
    skipped = [
        str(c) for c in df_in.columns
        if c not in matched.values() and match_pollutant_col(re.sub(r"[(\[].*", "", str(c)))
    ]
    if skipped:
        warnings.append(f"Not used because the unit differs from CPCB's: {', '.join(skipped)}.")
    if ignored:
        warnings.append(f"{ignored} non-numeric value(s) were treated as not measured.")
    return out, warnings
