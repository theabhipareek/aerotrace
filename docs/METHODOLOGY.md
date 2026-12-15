# AeroTrace — Mathematical Methodology & Architecture

## 1. CPCB NAQI Piecewise Linear Interpolation

For each monitored pollutant $p$ with observed concentration $C_p$, the sub-index $I_p$ is computed using piecewise linear interpolation over the CPCB breakpoint interval $[B_{\text{LO}}, B_{\text{HI}}]$ mapped to index bounds $[I_{\text{LO}}, I_{\text{HI}}]$:

$$I_p = \left(\frac{I_{\text{HI}} - I_{\text{LO}}}{B_{\text{HI}} - B_{\text{LO}}}\right)\cdot(C_p - B_{\text{LO}}) + I_{\text{LO}}$$

## 2. Overall AQI & Validity Rules

- **Minimum Data Requirement:** At least **3 pollutants** must be available, and at least one must be **$\text{PM}_{2.5}$** or **$\text{PM}_{10}$**.
- **Maximum Sub-Index Method:**

$$\text{AQI} = \max(I_1, I_2, \dots, I_n), \qquad p_{\text{dom}} = \arg\max_p I_p$$

- **Boundary Gap & Saturation Handling:**
  - Fractional readings falling between consecutive discrete CPCB table bands (e.g., $\text{PM}_{2.5} = 30.5\,\mu\text{g/m}^3$ between $0\text{--}30$ and $31\text{--}60$) are interpolated smoothly from the previous band's upper bound to avoid sub-index dips.
  - Concentrations exceeding the highest CPCB breakpoint are capped at `500.0` (*Severe*).

## 3. Grounded AI Architecture

When a user provides a Gemini API key in the Streamlit sidebar:
1. `aqi_engine.py` computes all sub-indices, breakpoints, categories, and the dominant pollutant deterministically.
2. `gemini_assistant.py` serializes those verified values alongside CPCB *Good* and *Satisfactory* thresholds into a structured prompt.
3. Gemini generates qualitative diagnostics (expected vs. observed analysis, emission sources, GRAP/engineering controls, and Q&A) without altering any numerical AQI outputs.
