"""AeroTrace: Streamlit web application for CPCB National Air Quality Index (NAQI)."""

from __future__ import annotations

import html
import re
from datetime import datetime, time
from typing import Dict, Optional

import altair as alt
import pandas as pd
import streamlit as st

from aqi_engine import IST, AQIResult, CATEGORIES, POLLUTANTS, compute_aqi, compute_us_epa_aqi, grap_stage
from batch import process_batch, read_csv
from gemini_assistant import answer_station_question, generate_diagnostic_report
from pdf_report import build_pdf_report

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
  max-width: 1080px;
  padding: 1.75rem 1.25rem 3rem;
}
.at-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  padding-bottom: 12px;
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
  padding: 18px 20px;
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
  gap: 10px;
}
.at-aqi-num {
  font-size: 36px;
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
  gap: 14px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid #e6e8ee;
  font-size: 13px;
  color: #6a7282;
}
.at-meta b {
  color: #101828;
}
@media (max-width: 768px) {
  .block-container {
    padding: 1rem 0.75rem 2.5rem;
  }
  .at-title {
    font-size: 24px;
  }
  .at-aqi-num {
    font-size: 30px;
  }
  .at-card {
    padding: 14px 16px;
  }
  .at-meta {
    gap: 8px 14px;
    font-size: 12.5px;
  }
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
    "Poor": "Step up road sweeping and water sprinkling, curb diesel generator use, and stop open burning.",
    "Very Poor": "Tighten dust and diesel generator controls, increase public transit frequency, and limit prolonged outdoor exertion.",
    "Severe": "Pause non-essential construction, restrict high-emission vehicles, and avoid outdoor exertion.",
}


def mitigation_text(result: AQIResult, city: Optional[str]) -> str:
    """Return category advice, plus the matching GRAP stage for Delhi-NCR locations."""
    text = MITIGATION_SUGGESTIONS.get(result.category or "", "")
    stage = grap_stage(result.rounded_aqi or 0, city)
    if stage:
        text += (
            f" This AQI falls in the GRAP Stage {stage} band. CAQM invokes stages on Delhi's "
            "average AQI, not a single station; see caqm.nic.in for current measures."
        )
    return text


def _scale_bar_html(aqi_value: float) -> str:
    pct = max(0.0, min(100.0, (aqi_value / 500.0) * 100.0))
    return (
        '<div class="at-scale-wrap">'
        '<div class="at-scale-bar">'
        '<div style="width:10%; background:#00B050;"></div>'
        '<div style="width:10%; background:#92D050;"></div>'
        '<div style="width:20%; background:#E6B800;"></div>'
        '<div style="width:20%; background:#FF9900;"></div>'
        '<div style="width:20%; background:#FF0000;"></div>'
        '<div style="width:20%; background:#C00000;"></div>'
        '</div>'
        f'<div class="at-scale-marker"><div class="at-scale-dot" style="left:{pct:.2f}%;"></div></div>'
        '<div class="at-scale-labels">'
        '<span>0 Good</span><span>100</span><span>200</span><span>300</span><span>400</span><span>500 Severe</span>'
        '</div>'
        '</div>'
    )


def render_ai_section(
    result: AQIResult,
    case_type: str,
    station: Optional[str],
    city: Optional[str],
) -> Optional[str]:
    with st.expander("AI Diagnostic Report & Q&A (Optional Gemini Key)", expanded=False):
        st.caption(
            "AQI values are computed deterministically above. Enter a Gemini API key "
            "to generate a formal diagnostic report and ask follow-up questions."
        )
        api_key = st.text_input(
            "Gemini API Key",
            type="password",
            key="gemini_key",
            help="Sent to the app server and held in session memory only. Never saved to disk.",
        )

        # Drop AI text written for earlier inputs, so it cannot reach this station's PDF
        ai_inputs = (
            case_type, station, city,
            tuple((p, sub.concentration) for p, sub in result.sub_indices.items()),
        )
        if st.session_state.get("ai_inputs") != ai_inputs:
            st.session_state["ai_inputs"] = ai_inputs
            st.session_state.pop("ai_report", None)
            st.session_state.pop("ai_answer", None)

        c_diag, c_qa = st.columns(2, gap="medium")
        with c_diag:
            if st.button(
                "Generate Diagnostic Report",
                type="primary",
                disabled=not api_key.strip(),
                width="stretch",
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
                width="stretch",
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
    # 1. Top Section: Inputs
    top_c1, top_c2, top_c3, top_c4 = st.columns([0.36, 0.32, 0.18, 0.14])
    with top_c1:
        preset_name = st.selectbox("Preset Scenario", list(PRESETS.keys()))
    with top_c2:
        default_case_idx = 0 if "Benchmark" in preset_name or "Pune" in preset_name else 1
        case_type = st.radio(
            "Case Type",
            ["Observed Station Data", "Hypothetical Case"],
            index=default_case_idx,
            horizontal=True,
        )
    with top_c3:
        st.write("")
        compare_epa = st.checkbox("Compare US-EPA AQI", value=False)
    with top_c4:
        st.write("")
        if st.button("Clear All", width="stretch"):
            for symbol in CORE_POLLUTANTS:
                st.session_state[f"inp_{preset_name}_{symbol}"] = None
            st.rerun()

    station_name: Optional[str] = None
    city_name: Optional[str] = None
    obs_time: Optional[time] = None
    now = datetime.now(IST)
    if case_type == "Observed Station Data":
        m1, m2, m3, m4 = st.columns([0.30, 0.28, 0.22, 0.20])
        with m1:
            station_name = st.text_input(
                "Station Name",
                value="Anand Vihar" if "Anand Vihar" in preset_name else "Station 01",
            )
        with m2:
            city_name = st.text_input(
                "City / Location",
                value="Delhi" if "Delhi" in preset_name else "Pune",
            )
        with m3:
            # Seed once: a default that follows the clock would reset the user's choice
            st.session_state.setdefault("obs_date", now.date())
            st.session_state["obs_date"] = st.session_state["obs_date"]
            obs_date = st.date_input("Observation Date", key="obs_date")
        with m4:
            st.session_state.setdefault("obs_time", now.time().replace(second=0, microsecond=0))
            st.session_state["obs_time"] = st.session_state["obs_time"]
            obs_time = st.time_input("Observation Time (IST)", key="obs_time")
    else:
        obs_date = now.date()

    preset_vals = PRESETS[preset_name]
    st.caption("Enter at least **3 pollutants**, including **PM2.5** or **PM10**. Clear a field to skip.")

    # 3-column x 2-row grid on desktop (stacks cleanly to 1 column on mobile)
    selected_concentrations: Dict[str, float] = {}
    cols = st.columns(3, gap="medium")
    for idx, symbol in enumerate(CORE_POLLUTANTS):
        spec = POLLUTANTS[symbol]
        default_val = float(preset_vals[symbol]) if symbol in preset_vals else None
        key = f"inp_{preset_name}_{symbol}"
        st.session_state.setdefault(key, default_val)
        with cols[idx % 3]:
            val = st.number_input(
                f"{spec.symbol} ({spec.unit}, {spec.averaging_period})",
                min_value=0.0,
                step=1.0 if spec.unit == "ug/m3" else 0.1,
                value=None,
                placeholder="Skip",
                key=key,
            )
            if val is not None:
                selected_concentrations[symbol] = float(val)

    result = compute_aqi(selected_concentrations)
    if not result.valid:
        st.warning(result.error or "Invalid input.")
        return

    assert result.overall_aqi is not None
    assert result.category is not None
    assert result.dominant_pollutant is not None
    assert result.health_advisory is not None

    st.divider()

    # 2. Middle Section: Balanced 2-Column Output Grid
    out_left, out_right = st.columns(2, gap="large")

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
    epa_data = compute_us_epa_aqi(selected_concentrations) if compare_epa else None

    with out_left:
        badge_bg, badge_fg = CATEGORY_BADGE_STYLES.get(result.category, ("#f4f5f8", "#101828"))
        time_part = f" {obs_time.strftime('%H:%M')}" if obs_time else ""
        station_label = html.escape(station_name or "Not specified")
        city_label = html.escape(city_name or "city not specified")
        location_meta = (
            f"<div>Station: <b>{station_label}, {city_label}</b></div><div>Observed: <b>{obs_date}{time_part} IST</b></div>"
            if case_type == "Observed Station Data"
            else f"<div>Scenario: <b>Hypothetical</b></div><div>Date: <b>{obs_date}</b></div>"
        )
        card_html = (
            '<div class="at-card">'
            f'<div class="at-eyebrow">Overall CPCB NAQI ({case_type})</div>'
            '<div class="at-aqi-row">'
            f'<div class="at-aqi-num">{result.overall_aqi:.2f} <span style="font-size:18px; color:#6a7282; font-weight:500;">(~{result.rounded_aqi})</span></div>'
            f'<span class="at-badge" style="background:{badge_bg}; color:{badge_fg};">{result.category}</span>'
            '</div>'
            f'{_scale_bar_html(result.overall_aqi)}'
            '<div class="at-meta">'
            f'<div>Dominant: <b>{result.dominant_pollutant}</b></div>'
            f'{location_meta}'
            '</div>'
            '</div>'
        )
        st.markdown(card_html, unsafe_allow_html=True)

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
            .properties(height=260, title="Sub-Index Breakdown")
        )
        rule = (
            alt.Chart(pd.DataFrame({"aqi": [result.overall_aqi]}))
            .mark_rule(color="#101828", strokeDash=[5, 4], strokeWidth=1.5)
            .encode(y="aqi:Q")
        )
        st.altair_chart(bar_chart + rule, width="stretch")

    with out_right:
        if epa_data and epa_data.get("valid"):
            e1, e2, e3 = st.columns(3)
            # The category is a label, not a change, so no arrow or good/bad colour
            e1.metric("CPCB NAQI", f"{result.rounded_aqi}", result.category, delta_color="off", delta_arrow="off")
            e2.metric("US-EPA AQI", f"{epa_data['rounded_aqi']}", str(epa_data["category"]), delta_color="off", delta_arrow="off")
            e3.metric("US-EPA Dominant", str(epa_data["dominant_pollutant"]))
            epa_note = "US-EPA uses 2024 PM2.5 breakpoints; CO and O3 are converted at 25 C, 1 atm."
            if epa_data["excluded"]:
                epa_note += (
                    f" Not compared: {', '.join(epa_data['excluded'])}"
                    " (US-EPA rates NO2 and SO2 on 1-hour values, not 24-hour averages)."
                )
            st.caption(epa_note)

        st.info(f"**Health Advisory:** {result.health_advisory}")
        st.caption(f"**Mitigation Context:** {mitigation_text(result, city_name)}")
        st.dataframe(
            df_res.drop(columns=["Color"]),
            width="stretch",
            hide_index=True,
        )

    # 3. Bottom Section: Formula Trace, AI Report & Q&A, PDF & CSV Downloads
    with st.expander("Step-by-Step Mathematical Formula Trace"):
        st.latex(
            r"I_p = \left(\frac{I_{\text{HI}} - I_{\text{LO}}}{B_{\text{HI}} - B_{\text{LO}}}\right)\cdot(C_p - B_{\text{LO}}) + I_{\text{LO}}"
        )
        for p, sub in result.sub_indices.items():
            if sub.concentration > sub.b_hi:
                st.markdown(
                    f"- **{p}** ($C_p = {sub.concentration:g}\\,\\text{{{sub.unit}}}$): "
                    f"above the Severe upper bound of {sub.b_hi:g}, so $I_p$ is capped at **500.00** ({sub.category})"
                )
                continue
            st.markdown(
                f"- **{p}** ($C_p = {sub.concentration:g}\\,\\text{{{sub.unit}}}$): "
                f"$B_{{LO}}={sub.b_lo:g},\\ B_{{HI}}={sub.b_hi:g},\\ I_{{LO}}={sub.i_lo},\\ I_{{HI}}={sub.i_hi}$ "
                f"$\\Rightarrow I_{{{p}}} = \\frac{{{sub.i_hi}-{sub.i_lo}}}{{{sub.b_hi:g}-{sub.b_lo:g}}}\\cdot({sub.concentration:g}-{sub.b_lo:g})+{sub.i_lo} = \\mathbf{{{sub.sub_index:.2f}}}$ ({sub.category})"
            )

    ai_report = render_ai_section(result, case_type, station_name, city_name)

    pdf_bytes = build_pdf_report(
        result=result,
        df_res=df_res,
        case_type=case_type,
        obs_date=obs_date,
        obs_time=obs_time,
        station_name=station_name,
        city_name=city_name,
        mitigation_text=mitigation_text(result, city_name),
        epa_data=epa_data,
        ai_report=ai_report,
    )
    if case_type == "Observed Station Data":
        station_slug = re.sub(r"\W+", "_", station_name or "").strip("_").lower()
        slug = f"{station_slug or 'station'}_{obs_date}"
    else:
        slug = f"hypothetical_{obs_date}"

    dl1, dl2 = st.columns(2, gap="medium")
    with dl1:
        st.download_button(
            "Download Full Report (PDF)",
            data=pdf_bytes,
            file_name=f"aerotrace_report_{slug}.pdf",
            mime="application/pdf",
            width="stretch",
        )
    with dl2:
        csv_rows = df_res.drop(columns=["Color"]).copy()
        csv_rows.insert(0, "Case_Type", case_type)
        if case_type == "Observed Station Data":
            csv_rows.insert(1, "Station", ", ".join(n for n in (station_name, city_name) if n))
        csv_rows["Date"] = str(obs_date)
        if obs_time:
            csv_rows["Time"] = obs_time.strftime("%H:%M IST")
        csv_rows["Source_Citation"] = f"Generated from AeroTrace at {datetime.now(IST).strftime('%Y-%m-%d %H:%M:%S IST')}"
        st.download_button(
            "Download Readings (CSV)",
            data=csv_rows.to_csv(index=False).encode("utf-8"),
            file_name=f"aerotrace_readings_{slug}.csv",
            mime="text/csv",
            width="stretch",
        )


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

    try:
        df_out, warnings = process_batch(read_csv(uploaded.getvalue()))
    except ValueError as exc:
        st.error(str(exc))
        return
    for message in warnings:
        st.warning(message)

    valid_df = df_out[df_out["Valid_AQI"]]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Rows", len(df_out))
    c2.metric("Valid AQI Rows", len(valid_df))
    c3.metric("Mean AQI", f"{valid_df['Overall_AQI'].mean():.1f}" if not valid_df.empty else "N/A")
    top_dom = valid_df["Dominant_Pollutant"].mode()[0] if not valid_df.empty else "N/A"
    c4.metric("Top Dominant Pollutant", str(top_dom))

    if not valid_df.empty:
        worst_idx = valid_df["Overall_AQI"].idxmax()
        worst_row = valid_df.loc[worst_idx]
        worst_parts = []
        if "Station" in valid_df.columns and pd.notna(worst_row.get("Station")):
            worst_parts.append(str(worst_row["Station"]))
        if "Date" in valid_df.columns and pd.notna(worst_row.get("Date")):
            worst_parts.append(str(worst_row["Date"]))
        worst_label = " | ".join(worst_parts) if worst_parts else f"Row {int(worst_idx) + 1}"
        st.warning(
            f"**Worst Reading:** {worst_label} - AQI **{worst_row['Overall_AQI']:.2f}** "
            f"({worst_row['Category']}, Dominant: **{worst_row['Dominant_Pollutant']}**)"
        )

        cat_counts = valid_df["Category"].value_counts().reset_index()
        cat_counts.columns = ["Category", "Count"]
        chart = (
            alt.Chart(cat_counts)
            .mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
            .encode(
                x=alt.X("Category:N", sort=[name for _, name, _, _ in CATEGORIES]),
                y="Count:Q",
                color=alt.Color(
                    "Category:N",
                    scale=alt.Scale(
                        domain=[name for _, name, _, _ in CATEGORIES],
                        range=[color for _, _, color, _ in CATEGORIES],
                    ),
                    legend=None,
                ),
                tooltip=["Category", "Count"],
            )
            .properties(height=240, title="AQI Category Distribution")
        )
        st.altair_chart(chart, width="stretch")

    st.dataframe(df_out, width="stretch", hide_index=True)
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
                "Severe (401-500)": f"{spec.breakpoints[5][0]:g}-{spec.breakpoints[5][1]:g} (500 above)",
            }
        )
    st.dataframe(pd.DataFrame(bp_rows), width="stretch", hide_index=True)

    st.markdown("##### Health Impact Categories")
    cat_rows = [
        {"Category": name, "AQI Range": f"{'0' if idx == 0 else CATEGORIES[idx - 1][0] + 1}-{upper}", "Health Impact": adv}
        for idx, (upper, name, _, adv) in enumerate(CATEGORIES)
    ]
    st.dataframe(pd.DataFrame(cat_rows), width="stretch", hide_index=True)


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
