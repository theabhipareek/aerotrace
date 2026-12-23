import datetime
import io
import unittest
from pathlib import Path
from unittest import mock

from streamlit.testing.v1 import AppTest

import gemini_assistant
from aqi_engine import compute_aqi
from batch import match_pollutant_col, process_batch, read_csv
from pdf_report import build_pdf_report

APP = str(Path(__file__).with_name("app.py"))
BENCHMARK = "Anand Vihar, Delhi (Benchmark)"


def run_app():
    return AppTest.from_file(APP, default_timeout=30).run()


def card(at):
    return next(m.value for m in at.markdown if 'class="at-card"' in m.value)


class TestApp(unittest.TestCase):
    def test_every_preset_renders(self):
        at = run_app()
        for preset in at.selectbox[0].options:
            at.selectbox[0].select(preset).run()
            self.assertEqual(len(at.exception), 0, preset)

    def test_clear_all_empties_every_input(self):
        at = run_app()
        at.selectbox[0].select(BENCHMARK).run()
        next(b for b in at.button if b.label == "Clear All").click().run()
        self.assertEqual([n.value for n in at.number_input], [None] * 6)

    def test_chosen_time_survives_a_later_rerun(self):
        at = run_app()
        at.selectbox[0].select(BENCHMARK).run()
        at.time_input[0].set_value(datetime.time(8, 0)).run()
        later = datetime.datetime.now() + datetime.timedelta(minutes=7)

        class Later(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return later

        with mock.patch("datetime.datetime", Later):
            at.number_input[0].set_value(120.0).run()
        self.assertEqual(at.time_input[0].value, datetime.time(8, 0))

    def test_blank_station_stays_observed_and_names_are_escaped(self):
        at = run_app()
        at.selectbox[0].select(BENCHMARK).run()
        at.text_input[0].set_value("").run()
        self.assertIn("Not specified, Delhi", card(at))
        self.assertNotIn("Hypothetical", card(at))
        at.text_input[0].set_value("<img src=x>").run()
        self.assertIn("&lt;img src=x&gt;", card(at))

    def test_capped_reading_trace(self):
        at = run_app()
        at.number_input[0].set_value(650.0).run()
        self.assertTrue(any("capped at **500.00**" in m.value for m in at.markdown))

    def test_epa_comparison(self):
        at = run_app()
        at.checkbox[0].check().run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(len(at.metric), 3)

    def test_batch_upload_renders(self):
        upload = io.BytesIO(b"Station,PM2.5,PM10,NO2\nA,110,280,95\nB,40,BDL,\n")
        with mock.patch("streamlit.file_uploader", return_value=upload):
            at = run_app()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual({m.label: m.value for m in at.metric}["Valid AQI Rows"], "1")
        self.assertTrue(any("Worst Reading" in w.value for w in at.warning))


class TestBatch(unittest.TestCase):
    def test_header_variants(self):
        for header, symbol in {
            "PM 2.5": "PM2.5", "pm2_5": "PM2.5", "PM2.5 (\u00b5g/m\u00b3)": "PM2.5",
            "CO (mg/m3)": "CO", "Pb": "Pb",
        }.items():
            self.assertEqual(match_pollutant_col(header), symbol, header)
        # Values are not converted, so another unit must not be read as the CPCB one
        self.assertIsNone(match_pollutant_col("CO (ppm)"))
        self.assertIsNone(match_pollutant_col("Station"))

    def test_rows_and_warnings(self):
        df = read_csv(b"Station,PM2.5,PM10,NO2,CO (ppm)\nA,110,280,95,1\nB,40,BDL,,1\n")
        out, warnings = process_batch(df)
        self.assertEqual(list(out["Valid_AQI"]), [True, False])
        self.assertEqual(str(out["Rounded_AQI"].dtype), "Int64")
        self.assertEqual(out["Rounded_AQI"][0], 266)
        self.assertEqual(len(warnings), 2)  # metadata such as Station is not warned about
        self.assertIn("CO (ppm)", warnings[0])
        self.assertIn("1 non-numeric", warnings[1])

    def test_excel_encoding(self):
        data = "Station,PM2.5 (\u00b5g/m\u00b3)\nA,50\n".encode("cp1252")
        self.assertEqual(match_pollutant_col(read_csv(data).columns[1]), "PM2.5")

    def test_bad_files_give_readable_errors(self):
        for data in (b"", b"PM2.5,PM10,NO2\n", b"a,b\n1,2\n", b"PM2.5,PM 2.5\n1,2\n"):
            with self.assertRaises(ValueError, msg=data):
                process_batch(read_csv(data))


class TestReportAndAssistant(unittest.TestCase):
    def setUp(self):
        self.result = compute_aqi({"PM2.5": 110, "PM10": 280, "NO2": 95})

    def test_pdf_blank_station_and_subscripts(self):
        import pandas as pd

        df = pd.DataFrame([{
            "Pollutant": "PM2.5", "Concentration": 110.0, "Unit": "ug/m3", "B_LO - B_HI": "91 - 120",
            "I_LO - I_HI": "201 - 300", "Sub-Index": 265.86, "Category": "Poor", "Dominant": "Yes",
        }])
        texts = []
        from reportlab import platypus

        class Spy(platypus.Paragraph):
            def __init__(self, text, *args, **kwargs):
                texts.append(text)
                super().__init__(text, *args, **kwargs)

        with mock.patch("pdf_report.Paragraph", Spy):
            pdf = build_pdf_report(
                self.result, df, "Observed Station Data", datetime.date(2026, 10, 22),
                ai_report="## **Cause**\n- PM\u2082.\u2085 \u2265 limit",
            )
        self.assertTrue(pdf.startswith(b"%PDF"))
        joined = "\n".join(texts)
        self.assertIn("Station: Not specified", joined)
        self.assertIn("<b>Cause</b>", joined)
        self.assertIn("PM2.5 &gt;= limit", joined)

    def test_truncated_gemini_reply_is_flagged(self):
        body = b'{"candidates":[{"finishReason":"MAX_TOKENS","content":{"parts":[{"text":"Partial"}]}}]}'
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(body)):
            self.assertIn("cut off", gemini_assistant.call_gemini("key", "prompt"))

    def test_blank_station_is_not_hypothetical(self):
        context = gemini_assistant.build_grounded_context(self.result, "", "Delhi")
        self.assertNotIn("ypothetical", context)


if __name__ == "__main__":
    unittest.main()
