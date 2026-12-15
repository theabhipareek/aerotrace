import unittest

from aqi_engine import compute_aqi, compute_sub_index, compute_us_epa_aqi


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


if __name__ == "__main__":
    unittest.main()
