# AeroTrace: Mathematical Methodology & Architecture

## 1. CPCB NAQI Piecewise Linear Interpolation

For each monitored pollutant $p$ with observed concentration $C_p$, the sub-index $I_p$ is computed using piecewise linear interpolation over the CPCB breakpoint interval $[B_{\text{LO}}, B_{\text{HI}}]$ mapped to index bounds $[I_{\text{LO}}, I_{\text{HI}}]$:

$$I_p = \left(\frac{I_{\text{HI}} - I_{\text{LO}}}{B_{\text{HI}} - B_{\text{LO}}}\right)\cdot(C_p - B_{\text{LO}}) + I_{\text{LO}}$$

## 2. Overall AQI & Validity Rules

- **Minimum Data Requirement:** At least **3 pollutants** must be available, and at least one must be **$\text{PM}_{2.5}$** or **$\text{PM}_{10}$**.
- **Maximum Sub-Index Method:**

$$\text{AQI} = \max(I_1, I_2, \dots, I_n), \qquad p_{\text{dom}} = \arg\max_p I_p$$

- **Boundary Gap & Saturation Handling:**
  - CPCB's published table leaves the *Severe* band open-ended (e.g., $\text{PM}_{2.5}$ "250+"). The upper bounds used here come from the Breakpoints sheet of [CPCB's AQI calculator](https://app.cpcbccr.com/ccr_docs/AQI-Calculator.xls): PM2.5 380, PM10 510, NO2 520, SO2 2620, O3 1000, NH3 2400 and Pb 4.0 ug/m3, and CO 50 mg/m3. Higher concentrations are capped at `500.0`.
  - A reading between two bands (e.g., $\text{PM}_{2.5} = 30.5\,\mu\text{g/m}^3$, between $0\text{--}30$ and $31\text{--}60$) is interpolated on the line joining the end of the lower band (30, 50) to the start of the upper band (31, 51). The sub-index therefore never falls as concentration rises.
  - CPCB's spreadsheet extends the lower band across the gap instead, so its index can fall: $\text{PM}_{2.5}$ 60.9 gives 102 and 61 gives 101. AeroTrace gives 100.9 and 101. Outside the gaps the two agree.
- **Rounding:** The index is rounded half-up to a whole number once, from the unrounded value after removing floating-point noise, and the rounded index decides the category. The two-decimal value is for display.

## 3. US-EPA Comparison

The optional US-EPA AQI uses the 2024 PM2.5 breakpoints. CO and O3 are converted to ppm at 25 C and 1 atm, and each concentration is truncated to EPA's stated precision.

- NO2 and SO2 are excluded because EPA rates them on 1-hour values and CPCB inputs are 24-hour averages.
- O3 stops at 300 because EPA requires 1-hour O3 above that level.

## 4. GRAP Context

The Graded Response Action Plan applies only to Delhi-NCR. A stage is shown only when the entered city is in that region: Stage I 201-300, II 301-400, III 401-450, IV above 450. CAQM invokes stages on Delhi's average AQI, so a single-station reading shows only the matching band.

## 5. Grounded AI Architecture

When a user provides a Gemini API key in the AI expander of the Calculator tab:
1. `aqi_engine.py` computes all sub-indices, breakpoints, categories, and the dominant pollutant deterministically.
2. `gemini_assistant.py` serializes those verified values alongside CPCB *Good* and *Satisfactory* thresholds into a structured prompt.
3. Gemini generates qualitative diagnostics (expected vs. observed analysis, emission sources, engineering controls, GRAP only for Delhi-NCR, and Q&A) without altering any numerical AQI outputs.
