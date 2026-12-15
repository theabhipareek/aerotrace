# AeroTrace

**AeroTrace** is an interactive computational platform for India's **Central Pollution Control Board National Air Quality Index (CPCB NAQI)**, built for Environmental Science & Sustainability (ESS) laboratory instruction, multi-station air quality analysis, and grounded AI-assisted diagnostics.

## Features

- **Full 8-Pollutant CPCB NAQI Engine (`aqi_engine.py`)**
  - Supports `PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`, `NH3`, and `Pb` with official CPCB averaging periods (24-hour / 8-hour) and units (`ug/m3`, `mg/m3`).
  - Enforces CPCB's minimum-data validity rule: at least **3 pollutants**, including **`PM2.5` or `PM10`**.
  - Handles fractional concentrations falling between discrete CPCB table bands and caps extreme readings at `500.0` (*Severe*).
- **Interactive Streamlit Web Studio (`app.py`)**
  - **Single Station Calculator**: Presets (*Anand Vihar, Delhi* benchmark; *MITAoE, Pune* sample; *Severe Pollution Episode*) and custom inputs, CPCB color-coded AQI card, health advisories, GRAP mitigation context, Altair sub-index chart, **step-by-step LaTeX formula trace**, and CSV export.
  - **Batch CSV Analysis**: Upload multi-station or time-series CSV files, validate each row against CPCB rules, view summary statistics and category distributions, and download annotated CSV results.
  - **AI Diagnostics & Q&A (BYOK Gemini)**: Optional sidebar **Gemini API Key** (`gemini_assistant.py`) that uses the deterministic CPCB calculations as grounded context to generate *Expected vs. Observed* comparisons, emission-source explanations, engineering/GRAP control solutions, and interactive lab Q&A.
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
├── test_aqi_engine.py    # Unit tests (including CPCB Anand Vihar benchmark)
├── requirements.txt      # Python dependencies for Streamlit Cloud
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
python -m unittest -v test_aqi_engine.py
```

## Deploy on Streamlit Community Cloud

1. Push this repository to GitHub.
2. Open [share.streamlit.io](https://share.streamlit.io/) and select `theabhipareek/aerotrace`.
3. Set **Main file path** to `app.py` and click **Deploy**.
4. *(Optional)* Enter a Gemini API key in the app's left sidebar at runtime to enable AI Diagnostics & Q&A. Keys are held only in browser session state and are never saved.

## Validation Benchmark (Anand Vihar, Delhi)

| Pollutant | Observed Conc. | Unit | Computed Sub-Index | Category |
| :--- | :---: | :---: | :---: | :--- |
| `PM2.5` | 110 | ug/m3 | **265.86** | Poor |
| `PM10` | 280 | ug/m3 | 230.00 | Poor |
| `NO2` | 95 | ug/m3 | 115.00 | Moderate |
| `CO` | 1.8 | mg/m3 | 89.11 | Satisfactory |

- **Overall AQI:** `265.86` (`~266`)
- **Category:** `Poor`
- **Dominant Pollutant:** `PM2.5`

## References

- Central Pollution Control Board (CPCB) & IIT Kanpur — [National Air Quality Index (NAQI)](https://cpcb.gov.in/National-Air-Quality-Index/)
- CPCB Air Quality Portal — [airquality.cpcb.gov.in](https://airquality.cpcb.gov.in/AQI_India/)
- Department of Chemical Engineering, MIT Academy of Engineering (MITAoE), Pune — Environmental Science & Sustainability (ESS) Lab.
