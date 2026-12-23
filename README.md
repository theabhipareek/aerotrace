# AeroTrace

[![tests](https://github.com/theabhipareek/aerotrace/actions/workflows/tests.yml/badge.svg)](https://github.com/theabhipareek/aerotrace/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**AeroTrace** is an interactive computational platform for India's **Central Pollution Control Board National Air Quality Index (CPCB NAQI)**, built for Environmental Science & Sustainability (ESS) laboratory instruction, multi-station air quality analysis, and grounded AI-assisted diagnostics.

## Features

- **Full 8-Pollutant CPCB NAQI Engine (`aqi_engine.py`)**
  - Supports `PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`, `NH3`, and `Pb` with official CPCB averaging periods (24-hour / 8-hour) and units (`ug/m3`, `mg/m3`).
  - Enforces CPCB's minimum-data validity rule: at least **3 pollutants**, including **`PM2.5` or `PM10`**.
  - Joins the gaps between discrete CPCB table bands, so the index never falls as concentration rises, and caps readings above CPCB's *Severe* limit at `500.0`.
- **Interactive Streamlit Web Studio (`app.py`)**
  - **Single Station Calculator**: Presets (*Anand Vihar, Delhi* benchmark; *Pune Station* sample; *Severe Pollution Episode*) and custom inputs, CPCB color-coded AQI card, health advisories, mitigation context (with the GRAP stage for Delhi-NCR only), optional US-EPA comparison, Altair sub-index chart, **step-by-step LaTeX formula trace**, and PDF and CSV export. Takes the 6 core pollutants; use Batch CSV for `NH3` and `Pb`.
  - **Batch CSV Analysis**: Upload multi-station or time-series CSV files, validate each row against CPCB rules, view summary statistics and category distributions, and download annotated CSV results. Headers may carry a unit, for example `CO (mg/m3)`; a column in another unit is left out and reported, not converted.
  - **AI Diagnostics & Q&A (BYOK Gemini)**: Optional **Gemini API Key** (`gemini_assistant.py`) in the Calculator tab that uses the deterministic CPCB calculations as grounded context to generate *Expected vs. Observed* comparisons, emission-source explanations, engineering control solutions (GRAP for Delhi-NCR only), and interactive Q&A.
  - **CPCB Reference & Theory**: Built-in 8-pollutant breakpoint matrix and health impact reference.
- **Standalone Zero-Dependency CLI (`aqi.py`)**
  - Lightweight terminal calculator for 6 core pollutants (`PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`) with ASCII sub-index bar visualization.

## Project Structure

```text
aerotrace/
├── app.py                # Streamlit web application
├── aqi_engine.py         # Modular 8-pollutant CPCB NAQI calculation engine
├── gemini_assistant.py   # Grounded Gemini BYOK diagnostic & Q&A helper
├── aqi.py                # Standalone pure-Python CLI calculator
├── batch.py              # Batch CSV parsing and per-row calculation
├── pdf_report.py         # PDF report builder
├── test_aqi_engine.py    # Unit tests (including the lab manual's Anand Vihar example)
├── test_app.py           # App, batch, PDF and assistant tests
├── requirements.txt      # Python dependencies for Streamlit Cloud
├── analysis/
│   └── compare_calculators.py  # Manual script vs CPCB formula vs AeroTrace
├── docs/
│   └── METHODOLOGY.md    # CPCB NAQI mathematical model & architecture notes
└── README.md
```

## Quick Start

### 1. Run the Streamlit Web App Locally
```bash
pip install -r requirements.txt
streamlit run app.py
```

### 2. Run the CLI Version
```bash
python aqi.py
```

### 3. Run Unit Tests
```bash
python -m unittest -v test_aqi_engine test_app
```

### 4. Compare the Calculators
```bash
python analysis/compare_calculators.py
```

## Deploy on Streamlit Community Cloud

1. Push this repository to GitHub.
2. Open [share.streamlit.io](https://share.streamlit.io/) and select `theabhipareek/aerotrace`.
3. Set **Main file path** to `app.py` and click **Deploy**.
4. *(Optional)* Enter a Gemini API key in the Calculator tab's AI expander at runtime to enable AI Diagnostics & Q&A. Keys are sent to the app server, held in session memory only and never saved.

## Worked Example (Anand Vihar, Delhi)

These inputs and results come from the MITAoE ESS lab manual.

| Pollutant | Observed Conc. | Unit | Computed Sub-Index | Category |
| :--- | :---: | :---: | :---: | :--- |
| `PM2.5` | 110 | ug/m3 | **265.86** | Poor |
| `PM10` | 280 | ug/m3 | 230.00 | Poor |
| `NO2` | 95 | ug/m3 | 115.00 | Moderate |
| `CO` | 1.8 | mg/m3 | 89.11 | Satisfactory |

- **Overall AQI:** `265.86` (`~266`)
- **Category:** `Poor`
- **Dominant Pollutant:** `PM2.5`

## Citation

See [`CITATION.cff`](CITATION.cff), or use **Cite this repository** on GitHub.

## License

[MIT](LICENSE)

## References

- Central Pollution Control Board (CPCB) & IIT Kanpur: [National Air Quality Index (NAQI)](https://cpcb.gov.in/National-Air-Quality-Index/)
- CPCB AQI calculator (source of the *Severe* upper bounds): [AQI-Calculator.xls](https://app.cpcbccr.com/ccr_docs/AQI-Calculator.xls)
- CPCB Air Quality Portal: [airquality.cpcb.gov.in](https://airquality.cpcb.gov.in/AQI_India/)
