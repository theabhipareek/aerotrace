"""AeroTrace: Streamlit web application for CPCB National Air Quality Index (NAQI)."""

from __future__ import annotations

import io
from datetime import date
from typing import Dict, Optional

import altair as alt
import pandas as pd
import streamlit as st

from aqi_engine import AQIResult, CATEGORIES, POLLUTANTS, compute_aqi
from gemini_assistant import answer_station_question, generate_diagnostic_report

st.set_page_config(
    page_title="AeroTrace",
    layout="wide",
    initial_sidebar_state="collapsed",
)

CUSTOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter+Tight:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root {
  --bg: #fcfcfd;
  --surface: #ffffff;
  --surface-2: #f4f5f8;
  --border: #e6e8ee;
  --border-strong: #d5d9e2;
  --text: #101828;
  --muted: #6a7282;
  --ink: #1a1a1a;
  --accent: #155dfc;
  --accent-soft: #eaf1ff;
  --shadow: 0 1px 2px rgba(16, 24, 40, 0.04), 0 12px 32px -8px rgba(16, 24, 40, 0.08);
  --sans: 'Inter Tight', Inter, system-ui, -apple-system, 'Segoe UI', sans-serif;
  --mono: 'JetBrains Mono', ui-monospace, Consolas, monospace;
}

/* Hide sidebar completely */
[data-testid="stSidebar"], [data-testid="collapsedControl"] {
  display: none !important;
}

/* Dot-grid canvas + soft top glow */
.stApp {
  background-color: var(--bg);
  background-image:
    radial-gradient(60% 380px at 50% 0%, rgba(48, 128, 255, 0.10), transparent 70%),
    radial-gradient(circle at 1px 1px, #dde0e8 1px, transparent 0);
  background-size: 100% 100%, 24px 24px;
  color: var(--text);
  font-family: var(--sans);
}

.block-container {
  max-width: 1120px;
  padding-top: 2rem;
  padding-bottom: 4rem;
}

h1, h2, h3 {
  font-family: var(--sans);
  letter-spacing: -0.03em;
  color: var(--text);
}

/* Floating topbar header */
.at-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 20px;
  background: rgba(255, 255, 255, 0.86);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
  border: 1px solid var(--border);
  border-radius: 999px;
  box-shadow: 0 8px 28px -10px rgba(16, 24, 40, 0.12);
  margin-bottom: 24px;
}
.at-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  font-weight: 700;
  font-size: 17px;
  letter-spacing: -0.02em;
  color: var(--text);
}
.at-dot {
  width: 10px;
  height: 10px;
  border-radius: 999px;
  background: var(--accent);
  display: inline-block;
}
.at-sub {
  font-size: 13px;
  color: var(--muted);
  font-weight: 500;
}

/* Surface cards */
.at-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 20px;
  padding: 22px 24px;
  box-shadow: var(--shadow);
  margin-bottom: 16px;
}
.at-eyebrow {
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 6px;
}
.at-aqi-val {
  font-family: var(--mono);
  font-size: 40px;
  font-weight: 700;
  line-height: 1.1;
  letter-spacing: -0.03em;
  color: var(--text);
}
.at-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 600;
}
.at-meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  font-size: 13.5px;
  color: var(--muted);
}
.at-meta-row b {
  color: var(--text);
  font-weight: 600;
}

/* Pill tabs */
.stTabs [data-baseweb="tab-list"] {
  gap: 6px;
  background: var(--surface-2);
  padding: 5px;
  border-radius: 999px;
  border: 1px solid var(--border);
  width: fit-content;
  margin-bottom: 18px;
}
.stTabs [data-baseweb="tab"] {
  border-radius: 999px;
  padding: 7px 16px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--muted);
  background: transparent;
  border: none;
}
.stTabs [aria-selected="true"] {
  background: var(--ink) !important;
  color: #ffffff !important;
}
.stTabs [data-baseweb="tab-highlight"],
.stTabs [data-baseweb="tab-border"] {
  display: none;
}

/* Buttons & Inputs */
.stButton > button, .stDownloadButton > button {
  border-radius: 999px !important;
  font-weight: 600 !important;
  font-size: 13.5px !important;
  padding: 0.45rem 1.1rem !important;
  border: 1px solid var(--border-strong) !important;
}
.stButton > button[kind="primary"] {
  background-color: var(--ink) !important;
  border-color: var(--ink) !important;
  color: #ffffff !important;
}
div[data-baseweb="input"] > div, div[data-baseweb="select"] > div {
  border-radius: 12px !important;
  border-color: var(--border-strong) !important;
}
</style>
"""

PRESETS: Dict[str, Dict[str, float]] = {
    "Custom Input": {"PM2.5": 60.0, "PM10": 100.0, "NO2": 45.0, "CO": 1.0},
    "Anand Vihar, Delhi (Benchmark)": {
        "PM2.5": 110.0,
        "PM10": 280.0,
        "NO2": 95.0,
        "CO": 1.8,
    },
    "Pune Station (Sample)": {
        "PM2.5": 48.0,
        "PM10": 92.0,
        "NO2": 36.0,
        "SO2": 14.0,
        "CO": 0.9,
        "O3": 42.0,
    },
    "Severe Pollution Episode": {
        "PM2.5": 285.0,
        "PM10": 460.0,
        "NO2": 145.0,
        "SO2": 52.0,
        "CO": 3.4,
        "O3": 175.0,
    },
}

CATEGORY_BADGE_STYLES: Dict[str, tuple[str, str]] = {
    "Good": ("#e7f8ee", "#067647"),
    "Satisfactory": ("#eefbe6", "#2b6e12"),
    "Moderate": ("#fff4dc", "#b54708"),
    "Poor": ("#ffedd5", "#c2410c"),
    "Very Poor": ("#fee9e7", "#d92d20"),
    "Severe": ("#fde2e2", "#991b1b"),
}

MITIGATION_SUGGESTIONS: Dict[str, str] = {
    "Good": "Maintain routine ambient monitoring and promote sustainable urban mobility.",
    "Satisfactory": "Encourage public transit and monitor sensitive-group advisories during peak traffic.",
    "Moderate": "Restrict open waste burning, enforce construction dust suppression, and promote carpooling.",
    "Poor": "Activate GRAP Stage I-II measures: mechanized road sweeping, water sprinkling, and DG-set curbs.",
    "Very Poor": "Activate GRAP Stage III measures: halt non-essential construction, increase public transit frequency, and issue school outdoor advisories.",
    "Severe": "Activate GRAP Stage IV emergency measures: restrict heavy diesel vehicles, consider odd-even or remote work advisories, and minimize outdoor exertion.",
}


def render_single_station_tab() -> None:
    col_left, col_right = st.columns([1.0, 1.45], gap="large")

    with col_left:
        st.markdown("#### Station & Pollutant Inputs")
        preset_name = st.selectbox("Preset Scenario", list(PRESETS.keys()))
        preset_vals = PRESETS[preset_name]

        with st.expander("Station Metadata (Optional)", expanded=False):
            station_name = st.text_input("Station Name", value="Station 01")
            city_name = st.text_input("City / Location", value="Pune")
            obs_date = st.date_input("Observation Date", value=date.today())

        st.caption(
            "Select at least **3 pollutants**, including **PM2.5** or **PM10** (CPCB NAQI rule)."
        )

        selected_concentrations: Dict[str, float] = {}
        for symbol, spec in POLLUTANTS.items():
            default_enabled = symbol in preset_vals
            default_val = float(preset_vals.get(symbol, 0.0))

            c1, c2 = st.columns([0.48, 0.52])
            with c1:
                enabled = st.checkbox(
                    f"{spec.symbol} ({spec.averaging_period})",
                    value=default_enabled,
                    key=f"en_{preset_name}_{symbol}",
                    help=f"{spec.name} in {spec.unit}",
                )
            with c2:
                val = st.number_input(
                    f"{spec.symbol} ({spec.unit})",
                    min_value=0.0,
                    step=1.0 if spec.unit == "ug/m3" else 0.1,
                    value=default_val,
                    disabled=not enabled,
                    label_visibility="collapsed",
                    key=f"val_{preset_name}_{symbol}",
                )
            if enabled:
                selected_concentrations[symbol] = float(val)

    with col_right:
        st.markdown("#### Results & Diagnostics")
        result = compute_aqi(selected_concentrations)
        st.session_state["last_result"] = result
        st.session_state["last_station"] = station_name
        st.session_state["last_city"] = city_name

        if not result.valid:
            st.warning(result.error or "Invalid input.")
            return

        assert result.overall_aqi is not None
        assert result.category is not None
        assert result.color is not None
        assert result.dominant_pollutant is not None
        assert result.health_advisory is not None

        badge_bg, badge_fg = CATEGORY_BADGE_STYLES.get(result.category, ("#f4f5f8", "#101828"))
        st.markdown(
            f"""
            <div class="at-card">
                <div class="at-eyebrow">CPCB National Air Quality Index</div>
                <div style="display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:12px;">
                    <div class="at-aqi-val">{result.overall_aqi:.2f} <span style="font-size:18px; color:#6a7282; font-weight:500;">(~{result.rounded_aqi})</span></div>
                    <span class="at-badge" style="background:{badge_bg}; color:{badge_fg};">{result.category}</span>
                </div>
                <div class="at-meta-row">
                    <div>Dominant Pollutant: <b>{result.dominant_pollutant}</b></div>
                    <div>Station: <b>{station_name}, {city_name}</b></div>
                    <div>Date: <b>{obs_date}</b></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.info(f"**Health Advisory:** {result.health_advisory}")
        st.caption(f"**Mitigation Context:** {MITIGATION_SUGGESTIONS.get(result.category, '')}")

        rows = []
        for p, sub in result.sub_indices.items():
            rows.append(
                {
                    "Pollutant": sub.pollutant,
                    "Concentration": sub.concentration,
                    "Unit": sub.unit,
                    "B_LO - B_HI": f"{sub.b_lo:g} - {sub.b_hi:g}",
                    "I_LO - I_HI": f"{sub.i_lo} - {sub.i_hi}",
                    "Sub-Index": sub.sub_index,
                    "Category": sub.category,
                    "Color": sub.color,
                    "Dominant": "Yes" if p == result.dominant_pollutant else "",
                }
            )
        df_res = pd.DataFrame(rows)

        bar_chart = (
            alt.Chart(df_res)
            .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
            .encode(
                x=alt.X("Pollutant:N", sort=None, title="Pollutant"),
                y=alt.Y(
                    "Sub-Index:Q",
                    scale=alt.Scale(domain=[0, max(500, result.overall_aqi + 20)]),
                    title="Sub-Index (Ip)",
                ),
                color=alt.Color("Color:N", scale=None, legend=None),
                tooltip=["Pollutant", "Concentration", "Unit", "Sub-Index", "Category"],
            )
            .properties(height=280, title="Sub-Index Breakdown")
        )
        rule = (
            alt.Chart(pd.DataFrame({"aqi": [result.overall_aqi]}))
            .mark_rule(color="#101828", strokeDash=[6, 4], strokeWidth=1.5)
            .encode(y="aqi:Q")
        )
        st.altair_chart(bar_chart + rule, use_container_width=True)

        st.dataframe(
            df_res.drop(columns=["Color"]),
            use_container_width=True,
            hide_index=True,
        )

        with st.expander("Step-by-Step Mathematical Formula Trace"):
            st.latex(
                r"I_p = \left(\frac{I_{\text{HI}} - I_{\text{LO}}}{B_{\text{HI}} - B_{\text{LO}}}\right)\cdot(C_p - B_{\text{LO}}) + I_{\text{LO}}"
            )
            for p, sub in result.sub_indices.items():
                st.markdown(
                    f"- **{p}** ($C_p = {sub.concentration:g}\\,\\text{{{sub.unit}}}$): "
                    f"$B_{{LO}}={sub.b_lo:g},\\ B_{{HI}}={sub.b_hi:g},\\ I_{{LO}}={sub.i_lo},\\ I_{{HI}}={sub.i_hi}$ "
                    f"$\\Rightarrow I_{{{p}}} = \\frac{{{sub.i_hi}-{sub.i_lo}}}{{{sub.b_hi:g}-{sub.b_lo:g}}}\\cdot({sub.concentration:g}-{sub.b_lo:g})+{sub.i_lo} = \\mathbf{{{sub.sub_index:.2f}}}$ ({sub.category})"
                )

        csv_buf = df_res.drop(columns=["Color"]).to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download Observation Table (CSV)",
            data=csv_buf,
            file_name=f"aerotrace_{station_name.replace(' ', '_').lower()}_{obs_date}.csv",
            mime="text/csv",
        )


def _match_pollutant_col(col_name: str) -> Optional[str]:
    norm = col_name.strip().upper().replace(".", "").replace("_", "")
    mapping = {
        "PM25": "PM2.5",
        "PM10": "PM10",
        "NO2": "NO2",
        "SO2": "SO2",
        "CO": "CO",
        "O3": "O3",
        "NH3": "NH3",
        "PB": "Pb",
    }
    return mapping.get(norm)


def render_batch_tab() -> None:
    st.markdown("#### Batch CSV Analysis")
    st.write(
        "Upload a CSV file containing pollutant columns (`PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`, `NH3`, `Pb`). "
        "Metadata columns such as `Station` or `Date` are preserved."
    )

    sample_df = pd.DataFrame(
        [
            {"Station": "Anand Vihar, Delhi", "Date": "2026-10-22", "PM2.5": 110, "PM10": 280, "NO2": 95, "CO": 1.8, "SO2": None, "O3": None},
            {"Station": "Shivajinagar, Pune", "Date": "2026-10-22", "PM2.5": 48, "PM10": 92, "NO2": 36, "CO": 0.9, "SO2": 14, "O3": 42},
            {"Station": "Karve Road, Pune", "Date": "2026-10-22", "PM2.5": 68, "PM10": 135, "NO2": 54, "CO": 1.2, "SO2": 18, "O3": 58},
        ]
    )
    st.download_button(
        "Download Sample CSV Template",
        data=sample_df.to_csv(index=False).encode("utf-8"),
        file_name="aerotrace_template.csv",
        mime="text/csv",
    )

    uploaded = st.file_uploader("Upload Pollutant CSV", type=["csv"])
    if uploaded is None:
        return

    df_in = pd.read_csv(io.BytesIO(uploaded.getvalue()))
    col_map = {col: _match_pollutant_col(col) for col in df_in.columns}
    matched = {col: p for col, p in col_map.items() if p is not None}

    if not matched:
        st.error("No recognized pollutant columns found. Expected names like PM2.5, PM10, NO2, SO2, CO, O3, NH3, Pb.")
        return

    out_records = []
    for _, row in df_in.iterrows():
        conc: Dict[str, float] = {}
        for orig_col, p in matched.items():
            val = pd.to_numeric(row[orig_col], errors="coerce")
            if pd.notna(val):
                conc[p] = float(val)
        res = compute_aqi(conc)
        record = row.to_dict()
        record["Valid_AQI"] = res.valid
        record["Overall_AQI"] = res.overall_aqi
        record["Rounded_AQI"] = res.rounded_aqi
        record["Category"] = res.category if res.valid else "Invalid (<3 pollutants or missing PM)"
        record["Dominant_Pollutant"] = res.dominant_pollutant
        out_records.append(record)

    df_out = pd.DataFrame(out_records)
    valid_df = df_out[df_out["Valid_AQI"]]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Rows", len(df_out))
    c2.metric("Valid AQI Rows", len(valid_df))
    c3.metric("Mean AQI", f"{valid_df['Overall_AQI'].mean():.1f}" if not valid_df.empty else "N/A")
    top_dom = valid_df["Dominant_Pollutant"].mode()[0] if not valid_df.empty else "N/A"
    c4.metric("Top Dominant Pollutant", str(top_dom))

    if not valid_df.empty:
        cat_counts = valid_df["Category"].value_counts().reset_index()
        cat_counts.columns = ["Category", "Count"]
        chart = (
            alt.Chart(cat_counts)
            .mark_bar(cornerRadiusTopLeft=6, cornerRadiusTopRight=6)
            .encode(x="Category:N", y="Count:Q", color="Category:N", tooltip=["Category", "Count"])
            .properties(height=250, title="AQI Category Distribution")
        )
        st.altair_chart(chart, use_container_width=True)

    st.dataframe(df_out, use_container_width=True, hide_index=True)
    st.download_button(
        "Download Processed Results (CSV)",
        data=df_out.to_csv(index=False).encode("utf-8"),
        file_name="aerotrace_batch_results.csv",
        mime="text/csv",
    )


def render_ai_tab() -> None:
    st.markdown("#### AI Diagnostics & Q&A")
    st.caption(
        "All AQI values are computed deterministically by CPCB piecewise linear interpolation. "
        "Provide a Gemini API key below to generate grounded diagnostics, control measures, and Q&A."
    )

    with st.expander("Gemini API Settings (Session Only)", expanded=not bool(st.session_state.get("gemini_key"))):
        k1, k2 = st.columns([0.65, 0.35])
        with k1:
            api_key = st.text_input(
                "Gemini API Key",
                type="password",
                key="gemini_key",
                help="Held only in your current browser session memory. Never saved to disk.",
            )
        with k2:
            model_name = st.selectbox(
                "Model",
                ["gemini-2.5-flash", "gemini-2.0-flash"],
                index=0,
                key="gemini_model",
            )

    result: Optional[AQIResult] = st.session_state.get("last_result")
    station = st.session_state.get("last_station", "Station 01")
    city = st.session_state.get("last_city", "Pune")

    if result is not None and result.valid:
        st.success(
            f"Active Context: {station} ({city}) | "
            f"AQI {result.overall_aqi:.2f} ({result.category}) | Dominant: {result.dominant_pollutant}"
        )
    else:
        st.warning("Calculate a valid station AQI in the Calculator tab first for station-specific diagnostics.")

    col_diag, col_qa = st.columns([1.05, 0.95], gap="large")

    with col_diag:
        st.markdown("##### Diagnostic Report")
        st.write("Generates expected vs. observed readings, likely sources, and control solutions.")
        if st.button("Generate Diagnostic Report", type="primary", disabled=not (api_key.strip() and result and result.valid)):
            with st.spinner("Analyzing CPCB readings..."):
                try:
                    report = generate_diagnostic_report(api_key, result, station, city, model=model_name)
                    st.session_state["ai_report"] = report
                except Exception as exc:
                    st.error(str(exc))

        if "ai_report" in st.session_state:
            st.markdown(st.session_state["ai_report"])

    with col_qa:
        st.markdown("##### Interactive Q&A")
        sample_q = st.selectbox(
            "Sample Questions",
            [
                "Custom question...",
                "Why is the dominant pollutant driving the overall AQI even if another pollutant has a higher concentration?",
                "What engineering and GRAP control measures would reduce the dominant pollutant here?",
                "Why does CPCB use the maximum sub-index method instead of averaging all pollutants?",
                "Why are CO and O3 averaged over 8 hours while PM2.5 and PM10 are averaged over 24 hours?",
            ],
        )
        default_q = "" if sample_q == "Custom question..." else sample_q
        user_q = st.text_area("Ask a question about these readings or CPCB NAQI theory:", value=default_q, height=100)

        if st.button("Ask AeroTrace AI", disabled=not api_key.strip()):
            with st.spinner("Generating answer..."):
                try:
                    ans = answer_station_question(api_key, user_q, result, station, city, model=model_name)
                    st.session_state["ai_answer"] = ans
                except Exception as exc:
                    st.error(str(exc))

        if "ai_answer" in st.session_state:
            st.markdown(st.session_state["ai_answer"])


def render_reference_tab() -> None:
    st.markdown("#### CPCB National Air Quality Index (NAQI) Reference")
    st.markdown(
        """
        The Indian National Air Quality Index (NAQI) aggregates up to **8 pollutants** into a **0 to 500** scale
        using **piecewise linear interpolation** and the **Maximum Sub-Index Method**:
        """
    )
    st.latex(
        r"I_p = \left(\frac{I_{\text{HI}} - I_{\text{LO}}}{B_{\text{HI}} - B_{\text{LO}}}\right)\cdot(C_p - B_{\text{LO}}) + I_{\text{LO}}, \qquad \text{AQI} = \max(I_1, I_2, \dots, I_n)"
    )

    bp_rows = []
    for sym, spec in POLLUTANTS.items():
        bp_rows.append(
            {
                "Pollutant": f"{sym} ({spec.name})",
                "Period": spec.averaging_period,
                "Unit": spec.unit,
                "Good (0-50)": f"{spec.breakpoints[0][0]:g}-{spec.breakpoints[0][1]:g}",
                "Satisfactory (51-100)": f"{spec.breakpoints[1][0]:g}-{spec.breakpoints[1][1]:g}",
                "Moderate (101-200)": f"{spec.breakpoints[2][0]:g}-{spec.breakpoints[2][1]:g}",
                "Poor (201-300)": f"{spec.breakpoints[3][0]:g}-{spec.breakpoints[3][1]:g}",
                "Very Poor (301-400)": f"{spec.breakpoints[4][0]:g}-{spec.breakpoints[4][1]:g}",
                "Severe (401-500)": f"{spec.breakpoints[5][0]:g}+",
            }
        )
    st.dataframe(pd.DataFrame(bp_rows), use_container_width=True, hide_index=True)

    st.markdown("##### Health Impact Categories")
    cat_rows = [
        {"Category": name, "AQI Range": f"{'0' if idx == 0 else CATEGORIES[idx - 1][0] + 1}-{upper}", "Health Impact": adv}
        for idx, (upper, name, _, adv) in enumerate(CATEGORIES)
    ]
    st.dataframe(pd.DataFrame(cat_rows), use_container_width=True, hide_index=True)


def main() -> None:
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    st.markdown(
        """
        <div class="at-topbar">
            <div class="at-brand"><span class="at-dot"></span> AeroTrace</div>
            <div class="at-sub">CPCB National Air Quality Index (NAQI)</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Calculator",
            "Batch CSV",
            "AI Diagnostics",
            "CPCB Reference",
        ]
    )
    with tab1:
        render_single_station_tab()
    with tab2:
        render_batch_tab()
    with tab3:
        render_ai_tab()
    with tab4:
        render_reference_tab()


if __name__ == "__main__":
    main()
