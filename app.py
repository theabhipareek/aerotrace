"""Streamlit web application for CPCB National Air Quality Index (NAQI) analysis."""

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
    page_title="AeroTrace — CPCB NAQI Computational Lab",
    page_icon="🌬️",
    layout="wide",
)

PRESETS: Dict[str, Dict[str, float]] = {
    "Custom Input": {"PM2.5": 60.0, "PM10": 100.0, "NO2": 45.0, "CO": 1.0},
    "Anand Vihar, Delhi (Lab Manual Benchmark)": {
        "PM2.5": 110.0,
        "PM10": 280.0,
        "NO2": 95.0,
        "CO": 1.8,
    },
    "MITAoE, Pune (Sample Satisfactory/Moderate Day)": {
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

MITIGATION_SUGGESTIONS: Dict[str, str] = {
    "Good": "Maintain routine ambient monitoring and promote sustainable urban mobility.",
    "Satisfactory": "Encourage public transit and monitor sensitive-group advisories during peak traffic.",
    "Moderate": "Restrict open waste burning, enforce construction dust suppression, and promote carpooling.",
    "Poor": "Activate GRAP Stage I-II measures: mechanized road sweeping, water sprinkling, and DG-set curbs.",
    "Very Poor": "Activate GRAP Stage III measures: halt non-essential construction, increase public transit frequency, and issue school outdoor advisories.",
    "Severe": "Activate GRAP Stage IV emergency measures: restrict heavy diesel vehicles, consider odd-even/work-from-home advisories, and minimize outdoor exertion.",
}


def _text_color_for_bg(hex_color: str) -> str:
    return "#111111" if hex_color.upper() in {"#E6B800", "#92D050", "#FFFF00"} else "#FFFFFF"


def render_single_station_tab() -> None:
    col_left, col_right = st.columns([1.05, 1.45], gap="large")

    with col_left:
        st.subheader("1. Station & Pollutant Inputs")
        preset_name = st.selectbox("Load Preset Scenario", list(PRESETS.keys()))
        preset_vals = PRESETS[preset_name]

        with st.expander("Station Metadata (Optional for Lab Report)", expanded=False):
            station_name = st.text_input("Station Name", value="MITAOE / Custom Station")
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
        st.subheader("2. Computational Results & Diagnostics")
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

        fg = _text_color_for_bg(result.color)
        st.markdown(
            f"""
            <div style="background-color:{result.color}; color:{fg}; padding:18px 22px; border-radius:10px; margin-bottom:16px;">
                <div style="font-size:0.9rem; opacity:0.9; font-weight:600;">OVERALL CPCB NAQI</div>
                <div style="font-size:2.3rem; font-weight:800; line-height:1.15;">
                    {result.overall_aqi:.2f} <span style="font-size:1.15rem; font-weight:600;">(~{result.rounded_aqi}) — {result.category}</span>
                </div>
                <div style="margin-top:6px; font-size:0.95rem;">
                    <strong>Dominant Pollutant:</strong> {result.dominant_pollutant}
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        m1, m2, m3 = st.columns(3)
        m1.metric("Final AQI", f"{result.rounded_aqi}", f"Exact: {result.overall_aqi:.2f}")
        m2.metric("Category", result.category)
        m3.metric("Dominant Pollutant", result.dominant_pollutant)

        st.info(f"**Health Advisory:** {result.health_advisory}")
        st.caption(f"**Mitigation / GRAP Context:** {MITIGATION_SUGGESTIONS.get(result.category, '')}")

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
            .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
            .encode(
                x=alt.X("Pollutant:N", sort=None, title="Pollutant"),
                y=alt.Y("Sub-Index:Q", scale=alt.Scale(domain=[0, max(500, result.overall_aqi + 20)]), title="Sub-Index (Ip)"),
                color=alt.Color("Color:N", scale=None, legend=None),
                tooltip=["Pollutant", "Concentration", "Unit", "Sub-Index", "Category"],
            )
            .properties(height=300, title="Sub-Index Comparison by Pollutant")
        )
        rule = (
            alt.Chart(pd.DataFrame({"aqi": [result.overall_aqi]}))
            .mark_rule(color="#222222", strokeDash=[6, 4], strokeWidth=2)
            .encode(y="aqi:Q")
        )
        st.altair_chart(bar_chart + rule, use_container_width=True)

        st.dataframe(
            df_res.drop(columns=["Color"]),
            use_container_width=True,
            hide_index=True,
        )

        with st.expander("Step-by-Step Mathematical Formula Trace (For Lab Verification)"):
            st.latex(r"I_p = \left(\frac{I_{\text{HI}} - I_{\text{LO}}}{B_{\text{HI}} - B_{\text{LO}}}\right)\cdot(C_p - B_{\text{LO}}) + I_{\text{LO}}")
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
            file_name=f"aqi_observation_{station_name.replace(' ', '_').lower()}_{obs_date}.csv",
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
    st.subheader("Batch CSV Analysis for Multi-Station / Time-Series Data")
    st.write(
        "Upload a CSV file containing pollutant columns (`PM2.5`, `PM10`, `NO2`, `SO2`, `CO`, `O3`, `NH3`, `Pb`). "
        "Optional metadata columns such as `Station` or `Date` are preserved."
    )

    sample_df = pd.DataFrame(
        [
            {"Station": "Anand Vihar, Delhi", "Date": "2026-10-22", "PM2.5": 110, "PM10": 280, "NO2": 95, "CO": 1.8, "SO2": None, "O3": None},
            {"Station": "MITAoE, Pune", "Date": "2026-10-22", "PM2.5": 48, "PM10": 92, "NO2": 36, "CO": 0.9, "SO2": 14, "O3": 42},
            {"Station": "Shivajinagar, Pune", "Date": "2026-10-22", "PM2.5": 68, "PM10": 135, "NO2": 54, "CO": 1.2, "SO2": 18, "O3": 58},
        ]
    )
    st.download_button(
        "Download Sample CSV Template",
        data=sample_df.to_csv(index=False).encode("utf-8"),
        file_name="cpcb_aqi_template.csv",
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
            .mark_bar()
            .encode(x="Category:N", y="Count:Q", color="Category:N", tooltip=["Category", "Count"])
            .properties(height=250, title="AQI Category Distribution")
        )
        st.altair_chart(chart, use_container_width=True)

    st.dataframe(df_out, use_container_width=True, hide_index=True)
    st.download_button(
        "Download Processed Results (CSV)",
        data=df_out.to_csv(index=False).encode("utf-8"),
        file_name="cpcb_aqi_batch_results.csv",
        mime="text/csv",
    )


def render_reference_tab() -> None:
    st.subheader("CPCB National Air Quality Index (NAQI) Reference")
    st.markdown(
        """
        The Indian National Air Quality Index (NAQI), established by the Central Pollution Control Board (CPCB)
        with technical guidance from IIT Kanpur, aggregates up to **8 pollutants** into a single **0–500** scale
        using **piecewise linear interpolation** and the **Maximum Sub-Index Method**:
        """
    )
    st.latex(r"I_p = \left(\frac{I_{\text{HI}} - I_{\text{LO}}}{B_{\text{HI}} - B_{\text{LO}}}\right)\cdot(C_p - B_{\text{LO}}) + I_{\text{LO}}, \qquad \text{AQI} = \max(I_1, I_2, \dots, I_n)")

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

    st.subheader("Health Impact Categories")
    cat_rows = [
        {"Category": name, "AQI Range": f"{'0' if idx == 0 else CATEGORIES[idx-1][0]+1}-{upper}", "Health Impact": adv}
        for idx, (upper, name, _, adv) in enumerate(CATEGORIES)
    ]
    st.dataframe(pd.DataFrame(cat_rows), use_container_width=True, hide_index=True)


def render_ai_tab(api_key: str, model_name: str) -> None:
    st.subheader("AeroTrace AI Diagnostics & Lab Tutor (Grounded in Gemini)")
    st.caption(
        "All AQI numbers are computed deterministically by CPCB piecewise linear interpolation. "
        "Gemini analyzes those verified results to explain anomalies, expected readings, control strategies, and Q&A."
    )

    result: Optional[AQIResult] = st.session_state.get("last_result")
    station = st.session_state.get("last_station", "Custom Station")
    city = st.session_state.get("last_city", "Pune")

    if not api_key.strip():
        st.info(
            "Enter your **Gemini API Key** in the left sidebar to unlock AI diagnostics, "
            "expected vs. observed analysis, control solutions, and interactive Q&A."
        )

    if result is not None and result.valid:
        st.success(
            f"Active Station Context: **{station} ({city})** — "
            f"AQI **{result.overall_aqi:.2f}** ({result.category}), Dominant: **{result.dominant_pollutant}**"
        )
    else:
        st.warning("No valid station calculation is active in Tab 1 yet. Calculate an AQI first for station-specific diagnostics.")

    col_diag, col_qa = st.columns([1.05, 0.95], gap="large")

    with col_diag:
        st.markdown("#### 1. Automated Station Diagnostic Report")
        st.write("Generates: **Expected vs. Observed Readings**, **What Is Wrong & Sources**, and **Control Solutions**.")
        if st.button("Generate Diagnostic Report", type="primary", disabled=not (api_key.strip() and result and result.valid)):
            with st.spinner("Analyzing CPCB readings with Gemini..."):
                try:
                    report = generate_diagnostic_report(api_key, result, station, city, model=model_name)
                    st.session_state["ai_report"] = report
                except Exception as exc:
                    st.error(str(exc))

        if "ai_report" in st.session_state:
            st.markdown(st.session_state["ai_report"])

    with col_qa:
        st.markdown("#### 2. Interactive ESS & AQI Q&A Tutor")
        sample_q = st.selectbox(
            "Quick Lab / Viva Questions (or type your own below)",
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
            with st.spinner("Generating grounded answer..."):
                try:
                    ans = answer_station_question(api_key, user_q, result, station, city, model=model_name)
                    st.session_state["ai_answer"] = ans
                except Exception as exc:
                    st.error(str(exc))

        if "ai_answer" in st.session_state:
            st.markdown(st.session_state["ai_answer"])


def main() -> None:
    st.title("AeroTrace — CPCB National Air Quality Index (NAQI) Studio")
    st.caption(
        "Environmental Science & Sustainability (ESS) Computational Lab — "
        "Department of Chemical Engineering, MITAoE, Pune"
    )

    with st.sidebar:
        st.header("AeroTrace AI Settings")
        gemini_key = st.text_input(
            "Gemini API Key (BYOK)",
            type="password",
            help="Stored only in your current browser session memory. Never saved to disk or sent anywhere except Google's Gemini API.",
        )
        gemini_model = st.selectbox(
            "Gemini Model",
            ["gemini-2.5-flash", "gemini-2.0-flash"],
            index=0,
        )
        st.caption("Leave blank to use AeroTrace purely with deterministic CPCB calculations.")

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Single Station Calculator",
            "Batch CSV Analysis",
            "AI Diagnostics & Q&A",
            "CPCB Breakpoints & Theory",
        ]
    )
    with tab1:
        render_single_station_tab()
    with tab2:
        render_batch_tab()
    with tab3:
        render_ai_tab(gemini_key, gemini_model)
    with tab4:
        render_reference_tab()


if __name__ == "__main__":
    main()
