import contextlib
import io
import math
import runpy
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

from aqi_engine import (
    POLLUTANTS,
    compute_aqi,
    compute_sub_index,
    compute_us_epa_aqi,
    get_category,
    grap_stage,
)


def load_cli():
    """Load aqi.py with every prompt skipped and return its functions and tables."""
    path = str(Path(__file__).with_name("aqi.py"))
    with mock.patch("builtins.input", return_value=""), contextlib.redirect_stdout(io.StringIO()):
        return runpy.run_path(path)


class TestAQIEngine(unittest.TestCase):
    def test_anand_vihar_benchmark(self):
        res = compute_aqi({"PM2.5": 110, "PM10": 280, "NO2": 95, "CO": 1.8})
        self.assertTrue(res.valid)
        self.assertEqual(res.sub_indices["PM2.5"].sub_index, 265.86)
        self.assertEqual(res.sub_indices["PM10"].sub_index, 230.0)
        self.assertEqual(res.sub_indices["NO2"].sub_index, 115.0)
        self.assertEqual(res.sub_indices["CO"].sub_index, 89.11)
        self.assertEqual(res.overall_aqi, 265.86)
        self.assertEqual(res.rounded_aqi, 266)
        self.assertEqual(res.category, "Poor")
        self.assertEqual(res.dominant_pollutant, "PM2.5")

    def test_minimum_pollutant_rules(self):
        # Fewer than 3 pollutants
        r1 = compute_aqi({"PM2.5": 50, "NO2": 40})
        self.assertFalse(r1.valid)

        # 3 pollutants, but neither PM2.5 nor PM10
        r2 = compute_aqi({"NO2": 40, "SO2": 30, "CO": 1.0})
        self.assertFalse(r2.valid)

    def test_fractional_gap_and_cap(self):
        # 30.5 lies between Good (0-30 -> 0-50) and Satisfactory (31-60 -> 51-100)
        s_gap = compute_sub_index("PM2.5", 30.5)
        self.assertGreaterEqual(s_gap.sub_index, 50.0)
        self.assertLessEqual(s_gap.sub_index, 51.0)

        # Exceeding max breakpoint caps at 500
        s_cap = compute_sub_index("PM2.5", 650.0)
        self.assertEqual(s_cap.sub_index, 500.0)
        self.assertEqual(s_cap.category, "Severe")

    def test_severe_bounds_match_cpcb_calculator(self):
        # Conc_High of band 6 on the Breakpoints sheet of CPCB's AQI-Calculator.xls
        bounds = {
            "PM2.5": 380, "PM10": 510, "NO2": 520, "SO2": 2620,
            "CO": 50, "O3": 1000, "NH3": 2400, "Pb": 4.0,
        }
        for p, hi in bounds.items():
            self.assertEqual(POLLUTANTS[p].breakpoints[-1][1], hi, p)
            self.assertEqual(compute_sub_index(p, hi).sub_index, 500.0, p)
            self.assertLess(compute_sub_index(p, hi * 0.99).sub_index, 500.0, p)

    def test_matches_cpcb_spreadsheet_formula(self):
        # CPCB's sheet picks the last band with Conc_Low <= C, interpolates, then uses ROUND(x, 0).
        # Compare at the resolution of the published table: 0.1 for CO and Pb, 1 for the rest.
        # Exact fractions keep float error out of the expected values.
        points = 0
        for p, spec in POLLUTANTS.items():
            per_unit = 10 if p in ("CO", "Pb") else 1
            for i in range(int(spec.breakpoints[-1][1] * per_unit) + 1):
                exact = Fraction(i, per_unit)
                bands = [[Fraction(str(v)) for v in b] for b in spec.breakpoints]
                b_lo, b_hi, i_lo, i_hi = [b for b in bands if b[0] <= exact][-1]
                value = (i_hi - i_lo) / (b_hi - b_lo) * (exact - b_lo) + i_lo
                expected = math.floor(value + Fraction(1, 2))
                conc = i / per_unit
                self.assertEqual(compute_sub_index(p, conc).rounded_index, expected, f"{p} at {conc}")
                points += 1
        self.assertEqual(points, 7978)

    def test_sub_index_never_falls_as_concentration_rises(self):
        for p, spec in POLLUTANTS.items():
            step = 0.01 if spec.breakpoints[0][1] <= 1 else 0.1
            count = int(spec.breakpoints[-1][1] * 1.05 / step)
            prev = 0.0
            for i in range(count + 1):
                conc = round(i * step, 2)
                cur = compute_sub_index(p, conc).sub_index
                self.assertGreaterEqual(cur, prev, f"{p} at {conc}")
                prev = cur

    def test_cli_matches_engine(self):
        cli = load_cli()
        for p, bps in cli["BP"].items():
            self.assertEqual([tuple(map(float, b)) for b in bps],
                             [tuple(map(float, b)) for b in POLLUTANTS[p].breakpoints])
            top = bps[-1][1] * 1.05
            for i in range(2001):
                conc = top * i / 2000
                res = compute_sub_index(p, conc)
                value = cli["sub_index"](conc, bps)
                self.assertAlmostEqual(value, res.sub_index, delta=0.0051)

    def test_cli_skips_non_finite_input(self):
        for bad in ("nan", "inf", "-inf"):
            answers = iter(["50", "", bad, "", "1", ""])
            out = io.StringIO()
            path = str(Path(__file__).with_name("aqi.py"))
            with mock.patch("builtins.input", lambda _: next(answers)), contextlib.redirect_stdout(out):
                runpy.run_path(path)
            self.assertIn("Invalid number, skipped NO2", out.getvalue(), bad)
            self.assertNotIn("Severe", out.getvalue(), bad)

    def test_category_uses_rounded_index(self):
        self.assertEqual(get_category(100.4)[0], "Satisfactory")
        self.assertEqual(get_category(100.5)[0], "Moderate")

    def test_index_is_rounded_only_once(self):
        # PM10 177 gives 151.4966: 151, not 151.50 and then 152
        res = compute_aqi({"PM10": 177, "NO2": 10, "CO": 0.5})
        self.assertEqual(res.overall_aqi, 151.5)
        self.assertEqual(res.rounded_aqi, 151)

    def test_exact_half_rounds_up(self):
        # Both are exactly .5, but plain float arithmetic lands just below it
        self.assertEqual(compute_sub_index("Pb", 3.3).rounded_index, 351)
        self.assertEqual(compute_sub_index("Pb", 3.8).rounded_index, 451)

    def test_grap_stage(self):
        cases = {200: None, 201: "I", 300: "I", 301: "II", 400: "II", 401: "III", 450: "III", 451: "IV"}
        for aqi, stage in cases.items():
            self.assertEqual(grap_stage(aqi, "New Delhi"), stage, aqi)
        self.assertEqual(grap_stage(350, "Greater Noida"), "II")
        self.assertIsNone(grap_stage(460, "Pune"))
        self.assertIsNone(grap_stage(460, None))

    def test_nan_is_treated_as_missing(self):
        nan = float("nan")
        # NaN PM10 is dropped: only 2 pollutants remain, so the index is invalid, not 500
        res = compute_aqi({"PM2.5": 50, "PM10": nan, "NO2": 40})
        self.assertFalse(res.valid)
        self.assertIsNone(res.overall_aqi)
        # With 3 real pollutants left, NaN changes nothing
        with_nan = compute_aqi({"PM2.5": 50, "PM10": nan, "NO2": 40, "CO": 1.0})
        without = compute_aqi({"PM2.5": 50, "NO2": 40, "CO": 1.0})
        self.assertTrue(with_nan.valid)
        self.assertEqual(with_nan.overall_aqi, without.overall_aqi)
        self.assertNotIn("PM10", with_nan.sub_indices)

    def test_infinite_concentration_is_invalid(self):
        for bad in (float("inf"), float("-inf")):
            res = compute_aqi({"PM2.5": bad, "NO2": 40, "CO": 1.0})
            self.assertFalse(res.valid, bad)
            self.assertIn("PM2.5", res.error)

    def test_sub_index_rejects_non_finite(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                compute_sub_index("PM2.5", bad)

    def test_us_epa_skips_non_finite(self):
        nan, inf = float("nan"), float("inf")
        self.assertFalse(compute_us_epa_aqi({"PM2.5": nan})["valid"])
        self.assertFalse(compute_us_epa_aqi({"PM2.5": inf})["valid"])
        res = compute_us_epa_aqi({"PM2.5": nan, "PM10": 100})
        self.assertTrue(res["valid"])
        self.assertEqual(res["dominant_pollutant"], "PM10")

    def test_all_eight_pollutants(self):
        res = compute_aqi(
            {
                "PM2.5": 25,
                "PM10": 45,
                "NO2": 30,
                "SO2": 20,
                "CO": 0.8,
                "O3": 40,
                "NH3": 150,
                "Pb": 0.4,
            }
        )
        self.assertTrue(res.valid)
        self.assertEqual(len(res.sub_indices), 8)
        self.assertEqual(res.category, "Good")

    def test_us_epa_comparison(self):
        epa = compute_us_epa_aqi({"PM2.5": 110, "PM10": 280, "NO2": 95, "CO": 1.8})
        self.assertTrue(epa["valid"])
        self.assertEqual(epa["dominant_pollutant"], "PM2.5")
        self.assertEqual(epa["category"], "Unhealthy")
        self.assertGreater(epa["overall_aqi"], 150)
        # 24-hour NO2 cannot be rated on EPA's 1-hour scale
        self.assertEqual(epa["excluded"], ["NO2"])

    def test_us_epa_ozone_stops_at_300(self):
        self.assertEqual(compute_us_epa_aqi({"O3": 392})["overall_aqi"], 300.0)
        self.assertEqual(compute_us_epa_aqi({"O3": 800})["overall_aqi"], 300.0)

    def test_us_epa_truncates_concentration(self):
        # 9.05 truncates to 9.0 (Good, 50), and 35.5 must stay 35.5 (101)
        self.assertEqual(compute_us_epa_aqi({"PM2.5": 9.05})["overall_aqi"], 50.0)
        self.assertEqual(compute_us_epa_aqi({"PM2.5": 35.5})["overall_aqi"], 101.0)


if __name__ == "__main__":
    unittest.main()
