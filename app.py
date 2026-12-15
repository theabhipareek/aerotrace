"""AeroTrace: Streamlit web application for CPCB National Air Quality Index (NAQI)."""

from __future__ import annotations

import io
from datetime import date, datetime
from typing import Dict, Optional

import altair as alt
import pandas as pd
import streamlit as st

from aqi_engine import AQIResult, CATEGORIES, POLLUTANTS, compute_aqi, compute_us_epa_aqi
from gemini_assistant import answer_station_question, generate_diagnostic_report

st.set_page_config(
    page_title="AeroTrace",
    layout="wide",
    initial_sidebar_state="collapsed",
)

CORE_POLLUTANTS = ["PM2.5", "PM10", "NO2", "SO2", "CO", "O3"]

CUSTOM_CSS = """
<style>
[data-testid="stSidebar"], [data-testid="collapsedControl"] {
  display: none !important;
}
.block-container {
  max-width: 1120px;
  padding-top: 2rem;
  padding-bottom: 3rem;
}
.at-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding-bottom: 14px;
  border-bottom: 1px solid #e6e8ee;
  margin-bottom: 18px;
}
.at-title {
  font-size: 28px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #101828;
  margin: 0;
}
.at-subtitle {
  font-size: 13.5px;
  color: #6a7282;
}
.at-card {
  background: #ffffff;
  border: 1px solid #e6e8ee;
  border-radius: 14px;
  padding: 20px 22px;
  box-shadow: 0 2px 10px rgba(16, 24, 40, 0.04);
  margin-bottom: 14px;
}
.at-eyebrow {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.07em;
  text-transform: uppercase;
  color: #155dfc;
  margin-bottom: 4px;
}
.at-aqi-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}
.at-aqi-num {
  font-size: 38px;
  font-weight: 700;
  line-height: 1.1;
  color: #101828;
}
.at-badge {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
}
.at-scale-wrap {
  margin-top: 14px;
}
.at-scale-bar {
  position: relative;
  height: 10px;
  border-radius: 999px;
  display: flex;
  overflow: hidden;
  background: #eceef3;
}
.at-scale-marker {
  position: relative;
  height: 12px;
  margin-top: -11px;
}
.at-scale-dot {
  position: absolute;
  top: 0;
  transform: translateX(-50%);
  width: 14px;
  height: 14px;
  border-radius: 999px;
  background: #101828;
  border: 2.5px solid #ffffff;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35);
}
.at-scale-labels {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: #6a7282;
  margin-top: 4px;
}
.at-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid #e6e8ee;
  font-size: 13px;
  color: #6a7282;
}
.at-meta b {
  color: #101828;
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
    "Severe": "Activate GRAP Stage IV emergency measures: restrict heavy diesel vehicles, consider remote work advisories, and minimize outdoor exertion.",
}


def _scale_bar_html(aqi_value: float) -> str:
    pct = max(0.0, min(100.0, (aqi_value / 500.0) * 100.0))
    return f"""
    <div class="at-scale-wrap">
        <div class="at-scale-bar">
            <div style="width:10%; background:#00B050;"></div>
            <div style="width:10%; background:#92D050;"></div>
            <div style="width:20%; background:#E6B800;"></div>
            <div style="width:20%; background:#FF9900;"></div>
            <div style="width:20%; background:#FF0000;"></div>
            <div style="width:20%; background:#C00000;"></div>
        </div>
        <div class="at-scale-marker">
            <div class="at-scale-dot" style="left:{pct:.2f}%;"></div>
        </div>
        <div class="at-scale-labels">
            <span>0 Good</span>
            <span>100</span>
            <span>200</span>
            <span>300</span>
            <span>400</span>
            <span>500 Severe</span>
        </div>
    </div>
    """


def _build_markdown_report(
    result: AQIResult,
    df_res: pd.DataFrame,
    station_name: str,
    city_name: str,
    obs_date: date,
    case_type: str,
    epa_data: Optional[Dict[str, object]] = None,
    ai_report: Optional[str] = None,
) -> str:
    generated_ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# AeroTrace Air Quality Assessment Report",
        "",
        "## 1. Station & Case Details",
        f"- **Case Type:** {case_type}",
        f"- **Station:** {station_name}",
        f"- **City / Location:** {city_name}",
        f"- **Observation Date:** {obs_date}",
        "",
        "## 2. Overall CPCB NAQI Summary",
        f"- **Overall AQI:** {result.overall_aqi:.2f} (~{result.rounded_aqi})",
        f"- **Category:** {result.category}",
        f"- **Dominant Pollutant:** {result.dominant_pollutant}",
        f"- **Health Advisory:** {result.health_advisory}",
        f"- **Mitigation Context:** {MITIGATION_SUGGESTIONS.get(result.category or '', '')}",
        "",
    ]

    if epa_data and epa_data.get("valid"):
        lines.extend(
            [
                "## 3. US-EPA AQI Comparison",
                f"- **US-EPA AQI:** {epa_data['rounded_aqi']} ({epa_data['category']})",
                f"- **US-EPA Dominant Pollutant:** {epa_data['dominant_pollutant']}",
                "",
            ]
        )

    lines.append("## Pollutant Readings & Sub-Indices")
    lines.append("| Pollutant | Concentration | Unit | B_LO - B_HI | I_LO - I_HI | Sub-Index | Category | Dominant |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :--- | :---: |")
    for _, r in df_res.iterrows():
        lines.append(
            f"| {r['Pollutant']} | {r['Concentration']} | {r['Unit']} | "
            f"{r['B_LO - B_HI']} | {r['I_LO - I_HI']} | {r['Sub-Index']} | {r['Category']} | {r['Dominant']} |"
        )
    lines.append("")

    if ai_report:
        lines.extend(["## AI Diagnostic Analysis", ai_report.strip(), ""])

    lines.extend(
        [
            "---",
            f"**Citation:** Generated at {generated_ts} from **AeroTrace** (CPCB NAQI Simulator) | "
            f"Case: {case_type} | Station: {station_name}, {city_name} (Date: {obs_date}).",
        ]
    )
    return "\n".join(lines)


def render_ai_section(result: AQIResult, station: str, city: str, case_type: str) -> Optional[str]:
    with st.expander("AI Diagnostic Report & Q&A (Optional Gemini Key)", expanded=False):
        st.caption(
            "AQI values are computed deterministically above. Enter a Gemini API key "
            "to generate a formal diagnostic report and ask follow-up questions."
        )
        api_key = st.text_input(
            "Gemini API Key",
            type="password",
            key="gemini_key",
            help="Held only in your current browser session memory. Never saved to disk.",
        )

        c_diag, c_qa = st.columns(2, gap="medium")
        with c_diag:
            if st.button(
                "Generate Diagnostic Report",
                type="primary",
                disabled=not api_key.strip(),
                use_container_width=True,
            ):
                with st.spinner("Generating report..."):
                    try:
                        report = generate_diagnostic_report(
                            api_key, result, station, city, case_type=case_type
                        )
                        st.session_state["ai_report"] = report
                    except Exception as exc:
                        st.error(str(exc))
            if "ai_report" in st.session_state:
                st.markdown(st.session_state["ai_report"])

        with c_qa:
            user_q = st.text_input(
                "Ask a question about these readings or CPCB NAQI:",
                placeholder="e.g. Why is PM2.5 dominant here?",
                key="ai_question_input",
            )
            if st.button(
                "Ask AeroTrace AI",
                disabled=not (api_key.strip() and user_q.strip()),
                use_container_width=True,
            ):
                with st.spinner("Generating answer..."):
                    try:
                        ans = answer_station_question(
                            api_key, user_q, result, station, city, case_type=case_type
                        )
                        st.session_state["ai_answer"] = ans
                    except Exception as exc:
                        st.error(str(exc))
            if "ai_answer" in st.session_state:
                st.markdown(st.session_state["ai_answer"])

    return st.session_state.get("ai_report")


def render_calculator_tab() -> None:
    col_left, col_right = st.columns([0.95, 1.35], gap="large")

    with col_left:
        st.markdown("#### Inputs")
        preset_name = st.selectbox("Preset Scenario", list(PRESETS.keys()))
        preset_vals = PRESETS[preset_name]

        default_case_idx = 0 if preset_name == "Custom Input" else 1
        with st.expander("Station / Case Information", expanded=False):
            case_type = st.radio(
                "Case Type",
                ["Observed Station Data", "Hypothetical Case"],
                index=default_case_idx,
                horizontal=True,
            )
            station_name = st.text_input(
                "Station / Case Name",
                value="Anand Vihar" if "Anand Vihar" in preset_name else "Station 01",
            )
            city_name = st.text_input(
                "City / Location",
                value="Delhi" if "Delhi" in preset_name else "Pune",
            )
            obs_date = st.date_input("Observation Date", value=date.today())

        compare_epa = st.checkbox("Compare with US-EPA AQI", value=False)
        st.caption("Enter at least **3 pollutants**, including **PM2.5** or **PM10**. Clear a field to skip.")

        # Clean 2-column x 3-row grid for the 6 core pollutants
        selected_concentrations: Dict[str, float] = {}
        cols = st.columns(2, gap="small")
        for idx, symbol in enumerate(CORE_POLLUTANTS):
            spec = POLLUTANTS[symbol]
            default_val = float(preset_vals[symbol]) if symbol in preset_vals else None
            with cols[idx % 2]:
                val = st.number_input(
                    f"{spec.symbol} ({spec.unit}, {spec.averaging_period})",
                    min_value=0.0,
                    step=1.0 if spec.unit == "ug/m3" else 0.1,
                    value=default_val,
                    placeholder="Skip",
                    key=f"inp_{preset_name}_{symbol}",
                )
                if val is not None:
                    selected_concentrations[symbol] = float(val)

    result = compute_aqi(selected_concentrations)

    with col_right:
        st.markdown("#### Results & Graphs")
        if not result.valid:
            st.warning(result.error or "Invalid input.")
            return

        assert result.overall_aqi is not None
        assert result.category is not None
        assert result.dominant_pollutant is not None
        assert result.health_advisory is not None

        badge_bg, badge_fg = CATEGORY_BADGE_STYLES.get(result.category, ("#f4f5f8", "#101828"))
        st.markdown(
            f"""
            <div class="at-card">
                <div class="at-eyebrow">Overall CPCB NAQI ({case_type})</div>
                <div class="at-aqi-row">
                    <div class="at-aqi-num">{result.overall_aqi:.2f} <span style="font-size:18px; color:#6a7282; font-weight:500;">(~{result.rounded_aqi})</span></div>
                    <span class="at-badge" style="background:{badge_bg}; color:{badge_fg};">{result.category}</span>
                </div>
                {_scale_bar_html(result.overall_aqi)}
                <div class="at-meta">
                    <div>Dominant: <b>{result.dominant_pollutant}</b></div>
                    <div>Station: <b>{station_name}, {city_name}</b></div>
                    <div>Date: <b>{obs_date}</b></div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        epa_data = compute_us_epa_aqi(selected_concentrations) if compare_epa else None
        if epa_data and epa_data.get("valid"):
            e1, e2, e3 = st.columns(3)
            e1.metric("CPCB NAQI", f"{result.rounded_aqi}", result.category)
            e2.metric("US-EPA AQI", f"{epa_data['rounded_aqi']}", str(epa_data["category"]))
            e3.metric("US-EPA Dominant", str(epa_data["dominant_pollutant"]))
            st.caption("US-EPA uses 2024 PM2.5 breakpoints and 1-hr NO2/SO2 conversions at 25 C, 1 atm.")

        st.info(f"**Health Advisory:** {result.health_advisory}")
        st.caption(f"**Mitigation Context:** {MITIGATION_SUGGESTIONS.get(result.category, '')}")

        rows = [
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
            for p, sub in result.sub_indices.items()
        ]
        df_res = pd.DataFrame(rows)

        bar_chart = (
            alt.Chart(df_res)
            .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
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
            .properties(height=250, title="Sub-Index Breakdown")
        )
        rule = (
            alt.Chart(pd.DataFrame({"aqi": [result.overall_aqi]}))
            .mark_rule(color="#101828", strokeDash=[5, 4], strokeWidth=1.5)
            .encode(y="aqi:Q")
        )
        st.altair_chart(bar_chart + rule, use_container_width=True)

        st.dataframe(
            df_res.drop(columns=["Color"]),
            use_container_width=True,
            hide_index=True,
        )

    # Full-width section below: Formula Trace, AI Report & Q&A, and Downloads with Citation
    st.divider()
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

    ai_report = render_ai_section(result, station_name, city_name, case_type)

    st.markdown("#### Export Readings & Report")
    full_report_md = _build_markdown_report(
        result=result,
        df_res=df_res,
        station_name=station_name,
        city_name=city_name,
        obs_date=obs_date,
        case_type=case_type,
        epa_data=epa_data,
        ai_report=ai_report,
    )
    slug = f"{station_name.replace(' ', '_').lower()}_{obs_date}"

    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            "Download Full Report (.md)",
            data=full_report_md.encode("utf-8"),
            file_name=f"aerotrace_report_{slug}.md",
            mime="text/markdown",
            use_container_width=True,
        )
    with dl2:
        csv_rows = df_res.drop(columns=["Color"]).copy()
        csv_rows.insert(0, "Case_Type", case_type)
        csv_rows.insert(1, "Station", f"{station_name}, {city_name}")
        csv_rows.insert(2, "Date", str(obs_date))
        csv_rows["Source_Citation"] = f"Generated from AeroTrace at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
        st.download_button(
            "Download Readings (.csv)",
            data=csv_rows.to_csv(index=False).encode("utf-8"),
            file_name=f"aerotrace_readings_{slug}.csv",
            mime="text/csv",
            use_container_width=True,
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
        st.error("No recognized pollutant columns found. Expected names like PM2.5, PM10, NO2, SO2, CO, O3.")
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
            .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
            .encode(x="Category:N", y="Count:Q", color="Category:N", tooltip=["Category", "Count"])
            .properties(height=240, title="AQI Category Distribution")
        )
        st.altair_chart(chart, use_container_width=True)

    st.dataframe(df_out, use_container_width=True, hide_index=True)
    st.download_button(
        "Download Processed Results (CSV)",
        data=df_out.to_csv(index=False).encode("utf-8"),
        file_name="aerotrace_batch_results.csv",
        mime="text/csv",
    )


def render_reference_tab() -> None:
    st.markdown(
        """
        The Indian National Air Quality Index (NAQI) aggregates pollutants into a **0 to 500** scale
        using **piecewise linear interpolation** and the **Maximum Sub-Index Method**:
        """
    )
    st.latex(
        r"I_p = \left(\frac{I_{\text{HI}} - I_{\text{LO}}}{B_{\text{HI}} - B_{\text{LO}}}\right)\cdot(C_p - B_{\text{LO}}) + I_{\text{LO}}, \qquad \text{AQI} = \max(I_1, I_2, \dots, I_n)"
    )

    bp_rows = []
    for sym in CORE_POLLUTANTS:
        spec = POLLUTANTS[sym]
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
        <div class="at-header">
            <h1 class="at-title">AeroTrace</h1>
            <div class="at-subtitle">CPCB National Air Quality Index (NAQI)</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab1, tab2, tab3 = st.tabs(["Calculator", "Batch CSV", "CPCB Reference"])
    with tab1:
        render_calculator_tab()
    with tab2:
        render_batch_tab()
    with tab3:
        render_reference_tab()


if __name__ == "__main__":
    main()
