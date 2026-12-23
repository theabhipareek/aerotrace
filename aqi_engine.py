"""CPCB National Air Quality Index (NAQI) calculation engine.

Implements piecewise linear interpolation for all 8 CPCB NAQI pollutants
(PM2.5, PM10, NO2, SO2, CO, O3, NH3, Pb), minimum-data validation rules,
category classification, and health advisories.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import timedelta, timezone
from typing import Dict, List, Optional, Tuple


Breakpoint = Tuple[float, float, int, int]

# CPCB stations report in Indian Standard Time; a hosted server's clock is usually UTC
IST = timezone(timedelta(hours=5, minutes=30), "IST")


@dataclass(frozen=True)
class PollutantSpec:
    symbol: str
    name: str
    unit: str
    averaging_period: str
    breakpoints: List[Breakpoint]


# Official CPCB NAQI breakpoints: (B_LO, B_HI, I_LO, I_HI)
# CPCB's published table leaves the Severe band open-ended (e.g. PM2.5 "250+").
# The Severe upper bounds below come from the Breakpoints sheet of CPCB's calculator:
# https://app.cpcbccr.com/ccr_docs/AQI-Calculator.xls
POLLUTANTS: Dict[str, PollutantSpec] = {
    "PM2.5": PollutantSpec(
        symbol="PM2.5",
        name="Fine Particulate Matter",
        unit="ug/m3",
        averaging_period="24-hour",
        breakpoints=[
            (0.0, 30.0, 0, 50),
            (31.0, 60.0, 51, 100),
            (61.0, 90.0, 101, 200),
            (91.0, 120.0, 201, 300),
            (121.0, 250.0, 301, 400),
            (251.0, 380.0, 401, 500),
        ],
    ),
    "PM10": PollutantSpec(
        symbol="PM10",
        name="Particulate Matter",
        unit="ug/m3",
        averaging_period="24-hour",
        breakpoints=[
            (0.0, 50.0, 0, 50),
            (51.0, 100.0, 51, 100),
            (101.0, 250.0, 101, 200),
            (251.0, 350.0, 201, 300),
            (351.0, 430.0, 301, 400),
            (431.0, 510.0, 401, 500),
        ],
    ),
    "NO2": PollutantSpec(
        symbol="NO2",
        name="Nitrogen Dioxide",
        unit="ug/m3",
        averaging_period="24-hour",
        breakpoints=[
            (0.0, 40.0, 0, 50),
            (41.0, 80.0, 51, 100),
            (81.0, 180.0, 101, 200),
            (181.0, 280.0, 201, 300),
            (281.0, 400.0, 301, 400),
            (401.0, 520.0, 401, 500),
        ],
    ),
    "SO2": PollutantSpec(
        symbol="SO2",
        name="Sulfur Dioxide",
        unit="ug/m3",
        averaging_period="24-hour",
        breakpoints=[
            (0.0, 40.0, 0, 50),
            (41.0, 80.0, 51, 100),
            (81.0, 380.0, 101, 200),
            (381.0, 800.0, 201, 300),
            (801.0, 1600.0, 301, 400),
            (1601.0, 2620.0, 401, 500),
        ],
    ),
    "CO": PollutantSpec(
        symbol="CO",
        name="Carbon Monoxide",
        unit="mg/m3",
        averaging_period="8-hour",
        breakpoints=[
            (0.0, 1.0, 0, 50),
            (1.1, 2.0, 51, 100),
            (2.1, 10.0, 101, 200),
            (10.1, 17.0, 201, 300),
            (17.1, 34.0, 301, 400),
            (34.1, 50.0, 401, 500),
        ],
    ),
    "O3": PollutantSpec(
        symbol="O3",
        name="Ozone",
        unit="ug/m3",
        averaging_period="8-hour",
        breakpoints=[
            (0.0, 50.0, 0, 50),
            (51.0, 100.0, 51, 100),
            (101.0, 168.0, 101, 200),
            (169.0, 208.0, 201, 300),
            (209.0, 748.0, 301, 400),
            (749.0, 1000.0, 401, 500),
        ],
    ),
    "NH3": PollutantSpec(
        symbol="NH3",
        name="Ammonia",
        unit="ug/m3",
        averaging_period="24-hour",
        breakpoints=[
            (0.0, 200.0, 0, 50),
            (201.0, 400.0, 51, 100),
            (401.0, 800.0, 101, 200),
            (801.0, 1200.0, 201, 300),
            (1201.0, 1800.0, 301, 400),
            (1801.0, 2400.0, 401, 500),
        ],
    ),
    "Pb": PollutantSpec(
        symbol="Pb",
        name="Lead",
        unit="ug/m3",
        averaging_period="24-hour",
        breakpoints=[
            (0.0, 0.5, 0, 50),
            (0.6, 1.0, 51, 100),
            (1.1, 2.0, 101, 200),
            (2.1, 3.0, 201, 300),
            (3.1, 3.5, 301, 400),
            (3.6, 4.0, 401, 500),
        ],
    ),
}


CATEGORIES: List[Tuple[int, str, str, str]] = [
    (
        50,
        "Good",
        "#00B050",
        "Minimal impact.",
    ),
    (
        100,
        "Satisfactory",
        "#92D050",
        "May cause minor breathing discomfort to sensitive people.",
    ),
    (
        200,
        "Moderate",
        "#E6B800",
        "May cause breathing discomfort to people with lung disease such as asthma, "
        "and discomfort to people with heart disease, children and older adults.",
    ),
    (
        300,
        "Poor",
        "#FF9900",
        "May cause breathing discomfort to people on prolonged exposure, "
        "and discomfort to people with heart disease with short exposure.",
    ),
    (
        400,
        "Very Poor",
        "#FF0000",
        "May cause respiratory illness to people on prolonged exposure. "
        "Effect may be more pronounced in people with lung and heart diseases.",
    ),
    (
        500,
        "Severe",
        "#C00000",
        "May cause respiratory effects even on healthy people and serious health "
        "impacts on people with lung/heart diseases.",
    ),
]


@dataclass(frozen=True)
class SubIndexResult:
    pollutant: str
    concentration: float
    unit: str
    b_lo: float
    b_hi: float
    i_lo: int
    i_hi: int
    sub_index: float  # rounded to 2 decimals for display
    rounded_index: int  # rounded once, from the exact value
    category: str
    color: str


@dataclass(frozen=True)
class AQIResult:
    valid: bool
    error: Optional[str]
    sub_indices: Dict[str, SubIndexResult]
    overall_aqi: Optional[float]
    rounded_aqi: Optional[int]
    category: Optional[str]
    color: Optional[str]
    dominant_pollutant: Optional[str]
    health_advisory: Optional[str]


def round_index(value: float) -> int:
    """Round an index half-up to the nearest integer."""
    # The inner round() stops float noise from turning an exact 350.5 into 350
    return math.floor(round(value, 6) + 0.5)


def get_category(aqi_value: float) -> Tuple[str, str, str]:
    """Return (category_name, hex_color, health_advisory) for an AQI value.

    CPCB categories are integer ranges, so the rounded index decides the category.
    """
    rounded = round_index(aqi_value)
    for upper, name, color, advisory in CATEGORIES:
        if rounded <= upper:
            return name, color, advisory
    _, name, color, advisory = CATEGORIES[-1]
    return name, color, advisory


def compute_sub_index(pollutant: str, concentration: float) -> SubIndexResult:
    """Compute CPCB sub-index using piecewise linear interpolation."""
    if pollutant not in POLLUTANTS:
        raise ValueError(f"Unsupported pollutant: {pollutant}")
    if not math.isfinite(concentration):
        raise ValueError(f"Concentration for {pollutant} must be a finite number.")
    if concentration < 0:
        raise ValueError(f"Concentration for {pollutant} cannot be negative.")

    spec = POLLUTANTS[pollutant]
    bps = spec.breakpoints

    for idx, (b_lo, b_hi, i_lo, i_hi) in enumerate(bps):
        if concentration <= b_hi:
            if idx > 0 and concentration < b_lo:
                # Gap between two published bands: join the end of the previous band
                # to the start of this one, so the index never falls as pollution rises.
                _, prev_b_hi, _, prev_i_hi = bps[idx - 1]
                b_lo, b_hi, i_lo, i_hi = prev_b_hi, b_lo, prev_i_hi, i_lo
            value = ((i_hi - i_lo) / (b_hi - b_lo)) * (concentration - b_lo) + i_lo
            cat_name, color, _ = get_category(value)
            return SubIndexResult(
                pollutant=pollutant,
                concentration=concentration,
                unit=spec.unit,
                b_lo=b_lo,
                b_hi=b_hi,
                i_lo=i_lo,
                i_hi=i_hi,
                sub_index=round(value, 2),
                rounded_index=round_index(value),
                category=cat_name,
                color=color,
            )

    # Exceeds highest defined breakpoint: cap at 500
    b_lo, b_hi, i_lo, i_hi = bps[-1]
    cat_name, color, _ = get_category(500.0)
    return SubIndexResult(
        pollutant=pollutant,
        concentration=concentration,
        unit=spec.unit,
        b_lo=b_lo,
        b_hi=b_hi,
        i_lo=i_lo,
        i_hi=i_hi,
        sub_index=500.0,
        rounded_index=500,
        category=cat_name,
        color=color,
    )


def compute_aqi(concentrations: Dict[str, float]) -> AQIResult:
    """Compute overall CPCB NAQI from a mapping of pollutant -> concentration.

    None and NaN mean "not measured" and are skipped, so they count toward neither
    the 3-pollutant minimum nor the index. An infinite or negative value is invalid.
    """
    cleaned: Dict[str, float] = {}
    for p, val in concentrations.items():
        if val is None or math.isnan(val):
            continue
        if math.isinf(val):
            return AQIResult(
                valid=False,
                error=f"Non-finite concentration for {p}: {val}",
                sub_indices={},
                overall_aqi=None,
                rounded_aqi=None,
                category=None,
                color=None,
                dominant_pollutant=None,
                health_advisory=None,
            )
        if val < 0:
            return AQIResult(
                valid=False,
                error=f"Negative concentration for {p}: {val}",
                sub_indices={},
                overall_aqi=None,
                rounded_aqi=None,
                category=None,
                color=None,
                dominant_pollutant=None,
                health_advisory=None,
            )
        cleaned[p] = float(val)

    if len(cleaned) < 3 or not ("PM2.5" in cleaned or "PM10" in cleaned):
        return AQIResult(
            valid=False,
            error="CPCB NAQI requires at least 3 pollutants, including PM2.5 or PM10.",
            sub_indices={},
            overall_aqi=None,
            rounded_aqi=None,
            category=None,
            color=None,
            dominant_pollutant=None,
            health_advisory=None,
        )

    sub_results = {p: compute_sub_index(p, c) for p, c in cleaned.items()}
    dom = max(sub_results, key=lambda k: sub_results[k].sub_index)
    overall = sub_results[dom].sub_index
    rounded = sub_results[dom].rounded_index
    cat_name, color, advisory = get_category(rounded)

    return AQIResult(
        valid=True,
        error=None,
        sub_indices=sub_results,
        overall_aqi=overall,
        rounded_aqi=rounded,
        category=cat_name,
        color=color,
        dominant_pollutant=dom,
        health_advisory=advisory,
    )


# Delhi and the National Capital Region districts, where CAQM's GRAP applies
DELHI_NCR_PLACES = (
    "delhi", "ncr", "faridabad", "gurugram", "gurgaon", "nuh", "rohtak", "sonipat",
    "sonepat", "rewari", "jhajjar", "bahadurgarh", "panipat", "palwal", "bhiwani",
    "charkhi dadri", "mahendragarh", "jind", "karnal", "meerut", "ghaziabad", "noida",
    "gautam buddha nagar", "gautam buddh nagar", "bulandshahr", "baghpat", "bagpat",
    "hapur", "shamli", "muzaffarnagar", "alwar", "bharatpur",
)


def grap_stage(aqi_value: float, city: Optional[str]) -> Optional[str]:
    """Return the GRAP stage whose AQI band matches, or None outside Delhi-NCR or below 201."""
    name = (city or "").lower()
    if not any(re.search(rf"\b{place}\b", name) for place in DELHI_NCR_PLACES):
        return None
    aqi = round_index(aqi_value)
    if aqi > 450:
        return "IV"
    if aqi > 400:
        return "III"
    if aqi > 300:
        return "II"
    if aqi > 200:
        return "I"
    return None


# US-EPA AQI breakpoints (2024 PM2.5 update) in native EPA units.
# NO2 and SO2 are left out: EPA rates them on 1-hour values, and CPCB inputs are
# 24-hour averages. 8-hour O3 stops at 300: EPA needs 1-hour O3 above 0.200 ppm.
US_EPA_BREAKPOINTS: Dict[str, List[Breakpoint]] = {
    "PM2.5": [
        (0.0, 9.0, 0, 50),
        (9.1, 35.4, 51, 100),
        (35.5, 55.4, 101, 150),
        (55.5, 125.4, 151, 200),
        (125.5, 225.4, 201, 300),
        (225.5, 325.4, 301, 500),
    ],
    "PM10": [
        (0.0, 54.0, 0, 50),
        (55.0, 154.0, 51, 100),
        (155.0, 254.0, 101, 150),
        (255.0, 354.0, 151, 200),
        (355.0, 424.0, 201, 300),
        (425.0, 604.0, 301, 500),
    ],
    "CO": [
        (0.0, 4.4, 0, 50),
        (4.5, 9.4, 51, 100),
        (9.5, 12.4, 101, 150),
        (12.5, 15.4, 151, 200),
        (15.5, 30.4, 201, 300),
        (30.5, 50.4, 301, 500),
    ],
    "O3": [
        (0.000, 0.054, 0, 50),
        (0.055, 0.070, 51, 100),
        (0.071, 0.085, 101, 150),
        (0.086, 0.105, 151, 200),
        (0.106, 0.200, 201, 300),
    ],
}

# Decimal places EPA truncates each concentration to before the table lookup
US_EPA_DECIMALS: Dict[str, int] = {"PM2.5": 1, "PM10": 0, "CO": 1, "O3": 3}

US_EPA_CATEGORIES: List[Tuple[int, str, str]] = [
    (50, "Good", "#00E400"),
    (100, "Moderate", "#FFFF00"),
    (150, "Unhealthy for Sensitive Groups", "#FF7E00"),
    (200, "Unhealthy", "#FF0000"),
    (300, "Very Unhealthy", "#8F3F97"),
    (500, "Hazardous", "#7E0023"),
]


def _to_us_epa_unit(pollutant: str, cpcb_value: float) -> float:
    """Convert CPCB units (ug/m3, or mg/m3 for CO) to US-EPA units at 25 C, 1 atm."""
    if pollutant == "CO":
        return cpcb_value / 1.145
    if pollutant == "O3":
        return cpcb_value / 1960.0
    return cpcb_value


def _us_epa_category(aqi_val: float) -> Tuple[str, str]:
    rounded = round_index(aqi_val)
    for upper, name, color in US_EPA_CATEGORIES:
        if rounded <= upper:
            return name, color
    _, name, color = US_EPA_CATEGORIES[-1]
    return name, color


def compute_us_epa_aqi(concentrations: Dict[str, float]) -> Dict[str, object]:
    """Compute US-EPA AQI from CPCB-unit concentrations for side-by-side comparison.

    "excluded" lists supplied pollutants that cannot be rated from CPCB averages.
    """
    sub_scores: Dict[str, float] = {}
    excluded: List[str] = []
    for p, val in concentrations.items():
        if val is None or not math.isfinite(val) or val < 0:
            continue
        if p not in US_EPA_BREAKPOINTS:
            excluded.append(p)
            continue
        scale = 10 ** US_EPA_DECIMALS[p]
        # The inner round() stops float noise from truncating e.g. 35.5 to 35.4
        conv = math.floor(round(_to_us_epa_unit(p, float(val)) * scale, 6)) / scale
        bps = US_EPA_BREAKPOINTS[p]
        score = float(bps[-1][3])
        for b_lo, b_hi, i_lo, i_hi in bps:
            if conv <= b_hi:
                score = ((i_hi - i_lo) / (b_hi - b_lo)) * (conv - b_lo) + i_lo
                break
        sub_scores[p] = score

    if not sub_scores:
        return {"valid": False, "excluded": excluded}

    dom = max(sub_scores, key=sub_scores.get)
    overall = sub_scores[dom]
    cat_name, color = _us_epa_category(overall)
    return {
        "valid": True,
        "overall_aqi": round(overall, 2),
        "rounded_aqi": round_index(overall),
        "category": cat_name,
        "color": color,
        "dominant_pollutant": dom,
        "sub_indices": {p: round(s, 2) for p, s in sub_scores.items()},
        "excluded": excluded,
    }
