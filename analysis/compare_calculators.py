"""Compare three NAQI calculators over each pollutant's full concentration range.

1. The script in the MITAoE ESS laboratory manual (PM2.5, PM10, NO2 and CO only).
2. The formula in CPCB's AQI-Calculator.xls, reimplemented here (the spreadsheet is not run).
3. AeroTrace (aqi_engine).

Run from the repository root:  python analysis/compare_calculators.py
Add --figures DIR to also write the comparison figures (needs matplotlib).
"""

from __future__ import annotations

import argparse
import math
import sys
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aqi_engine import POLLUTANTS, compute_sub_index, get_category, round_index  # noqa: E402

# Breakpoint tables exactly as printed in the laboratory manual's appendix
MANUAL = {
    "PM2.5": [(0, 30, 0, 50), (30, 60, 51, 100), (60, 90, 101, 200), (90, 120, 201, 300),
              (120, 250, 301, 400), (250, 500, 401, 500)],
    "PM10": [(0, 50, 0, 50), (50, 100, 51, 100), (100, 250, 101, 200), (250, 350, 201, 300),
             (350, 430, 301, 400), (430, 600, 401, 500)],
    "NO2": [(0, 40, 0, 50), (40, 80, 51, 100), (80, 180, 101, 200), (180, 280, 201, 300),
            (280, 400, 301, 400), (400, 800, 401, 500)],
    "CO": [(0, 1.0, 0, 50), (1.0, 2.0, 51, 100), (2.0, 10.0, 101, 200), (10.0, 17.0, 201, 300),
           (17.0, 34.0, 301, 400), (34.0, 50.0, 401, 500)],
}


def manual_index(pollutant: str, c: float) -> float:
    for lo, hi, i_lo, i_hi in MANUAL[pollutant]:
        if lo <= c <= hi:
            return (i_hi - i_lo) / (hi - lo) * (c - lo) + i_lo
    return 500.0


def spreadsheet_index(pollutant: str, c: float) -> float:
    """Last band whose lower limit is <= c, interpolated, capped at 500."""
    exact = Fraction(str(c))
    bands = [[Fraction(str(v)) for v in b] for b in POLLUTANTS[pollutant].breakpoints]
    lo, hi, i_lo, i_hi = [b for b in bands if b[0] <= exact][-1]
    return float(min((i_hi - i_lo) / (hi - lo) * (exact - lo) + i_lo, 500))


def engine_index(pollutant: str, c: float) -> float:
    return compute_sub_index(pollutant, c).sub_index


def grid(pollutant: str) -> list[float]:
    """0 to the AeroTrace Severe bound, ten times finer than the published table."""
    decimals = 2 if pollutant in ("CO", "Pb") else 1
    top = POLLUTANTS[pollutant].breakpoints[-1][1]
    return [round(i / 10**decimals, decimals) for i in range(int(round(top * 10**decimals)) + 1)]


def compare(pollutant: str, other) -> dict:
    """Differences in the rounded index and category between another calculator and AeroTrace."""
    diffs, categories = [], 0
    for c in grid(pollutant):
        ours = compute_sub_index(pollutant, c).rounded_index
        theirs = round_index(other(pollutant, c))
        if ours != theirs:
            diffs.append(abs(ours - theirs))
        categories += get_category(ours)[0] != get_category(theirs)[0]
    return {
        "points": len(grid(pollutant)),
        "differ": len(diffs),
        "max": max(diffs, default=0),
        "mean": sum(diffs) / len(diffs) if diffs else 0.0,
        "category": categories,
    }


def falls(pollutant: str, calculator) -> int:
    values = [calculator(pollutant, c) for c in grid(pollutant)]
    return sum(b < a - 1e-9 for a, b in zip(values, values[1:]))


def table(title: str, pollutants, other) -> None:
    print(f"\n{title}")
    print("| Pollutant | Points | Rounded index differs | Max difference | Mean difference | Category differs |")
    print("| :--- | ---: | ---: | ---: | ---: | ---: |")
    totals = [0, 0, 0]
    for p in pollutants:
        r = compare(p, other)
        print(f"| {p} | {r['points']} | {r['differ']} | {r['max']} | {r['mean']:.2f} | {r['category']} |")
        totals = [totals[0] + r["points"], totals[1] + r["differ"], totals[2] + r["category"]]
    print(f"| Total | {totals[0]} | {totals[1]} | | | {totals[2]} |")


def rounding_checks() -> None:
    """Count the errors made by rounding twice, and by plain floating point in the reference."""
    twice, floating = 0, []
    for p, spec in POLLUTANTS.items():
        per_unit = 10 if p in ("CO", "Pb") else 1
        for i in range(int(round(spec.breakpoints[-1][1] * per_unit)) + 1):
            c = i / per_unit
            lo, hi, i_lo, i_hi = [b for b in spec.breakpoints if b[0] <= c][-1]
            plain = (i_hi - i_lo) / (hi - lo) * (c - lo) + i_lo
            expected = math.floor(spreadsheet_index_exact(p, Fraction(i, per_unit)) + Fraction(1, 2))
            result = compute_sub_index(p, c)
            twice += math.floor(result.sub_index + 0.5) != expected
            if math.floor(plain + 0.5) != expected:
                floating.append(f"{p}={c:g}")
    print(f"\nRounding twice (2 decimals, then integer) is wrong at {twice} table-resolution points.")
    print(f"Plain floating-point reference is wrong at {len(floating)}: {', '.join(floating)}")


def spreadsheet_index_exact(pollutant: str, exact: Fraction) -> Fraction:
    bands = [[Fraction(str(v)) for v in b] for b in POLLUTANTS[pollutant].breakpoints]
    lo, hi, i_lo, i_hi = [b for b in bands if b[0] <= exact][-1]
    return (i_hi - i_lo) / (hi - lo) * (exact - lo) + i_lo


def figures(folder: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    folder.mkdir(parents=True, exist_ok=True)
    series = [("Manual script", manual_index, "--"), ("CPCB spreadsheet formula", spreadsheet_index, ":"),
              ("AeroTrace", engine_index, "-")]
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, (lo, hi), title in zip(axes, [(59.5, 62.0), (240, 400)],
                                   ["(a) Gap between two bands", "(b) Severe band"]):
        xs = [lo + i * (hi - lo) / 1000 for i in range(1001)]
        for label, calculator, style in series:
            ax.plot(xs, [calculator("PM2.5", round(x, 4)) for x in xs], style, label=label, linewidth=2)
        ax.set(title=title, xlabel="PM2.5 (ug/m3)", ylabel="Sub-index")
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(folder / "fig2_calculators.png", dpi=300)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--figures", type=Path, help="folder for the comparison figure")
    args = parser.parse_args()

    table("CPCB spreadsheet formula vs AeroTrace", POLLUTANTS, spreadsheet_index)
    table("Laboratory manual script vs AeroTrace", MANUAL, manual_index)
    print("\nSteps where the index falls as concentration rises:")
    for p in POLLUTANTS:
        print(f"  {p}: spreadsheet {falls(p, spreadsheet_index)}, AeroTrace {falls(p, engine_index)}")
    rounding_checks()
    if args.figures:
        figures(args.figures)


if __name__ == "__main__":
    main()
