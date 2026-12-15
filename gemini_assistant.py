"""Grounded Gemini BYOK assistant for AeroTrace CPCB NAQI diagnostics and Q&A."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Optional

from aqi_engine import AQIResult, POLLUTANTS


DEFAULT_MODEL = "gemini-3.8-flash"

# Upper bound of CPCB "Good" (0-50) and "Satisfactory" (51-100) bands for reference
GOOD_LIMITS = {sym: spec.breakpoints[0][1] for sym, spec in POLLUTANTS.items()}
SATISFACTORY_LIMITS = {sym: spec.breakpoints[1][1] for sym, spec in POLLUTANTS.items()}


def build_grounded_context(
    result: AQIResult,
    station_name: str = "Station 01",
    city_name: str = "Pune",
    case_type: str = "Observed Station Data",
) -> str:
    """Serialize deterministic CPCB NAQI results into a grounded prompt context."""
    lines = [
        f"Case Type: {case_type}",
        f"Station: {station_name} ({city_name})",
        f"Overall CPCB NAQI: {result.overall_aqi:.2f} (Rounded: {result.rounded_aqi})",
        f"Category: {result.category}",
        f"Dominant Pollutant: {result.dominant_pollutant}",
        f"Official Health Advisory: {result.health_advisory}",
        "",
        "Observed Pollutants vs. CPCB Expected Good/Satisfactory Thresholds:",
    ]
    for sym, sub in result.sub_indices.items():
        good_hi = GOOD_LIMITS[sym]
        sat_hi = SATISFACTORY_LIMITS[sym]
        lines.append(
            f"- {sym}: Observed = {sub.concentration:g} {sub.unit} | "
            f"Sub-Index = {sub.sub_index:.2f} ({sub.category}) | "
            f"CPCB Good <= {good_hi:g} {sub.unit}, Satisfactory <= {sat_hi:g} {sub.unit}"
        )
    return "\n".join(lines)


def call_gemini(
    api_key: str,
    prompt: str,
    model: str = DEFAULT_MODEL,
    timeout: int = 90,
) -> str:
    """Call Gemini generateContent REST API using a user-supplied API key."""
    cleaned_key = api_key.strip()
    if not cleaned_key:
        raise ValueError("Please enter a valid Gemini API key.")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 1500,
            "thinkingConfig": {"thinkingLevel": "low"},
        },
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": cleaned_key,
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="replace")
        try:
            err_json = json.loads(err_text)
            msg = err_json.get("error", {}).get("message", err_text)
        except json.JSONDecodeError:
            msg = err_text
        raise RuntimeError(f"Gemini API error ({exc.code}): {msg}") from exc
    except TimeoutError as exc:
        raise RuntimeError("Gemini API timed out while generating a response. Please try again.") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error contacting Gemini API: {exc.reason}") from exc

    candidates = body.get("candidates", [])
    if not candidates:
        raise RuntimeError("Gemini returned no candidates. Check API key or safety filters.")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(part.get("text", "") for part in parts).strip()
    if not text:
        raise RuntimeError("Gemini returned an empty response.")
    return text


def generate_diagnostic_report(
    api_key: str,
    result: AQIResult,
    station_name: str,
    city_name: str,
    case_type: str = "Observed Station Data",
    model: str = DEFAULT_MODEL,
) -> str:
    """Generate a structured diagnostic report grounded in computed AQI results."""
    context = build_grounded_context(result, station_name, city_name, case_type)
    prompt = f"""You are an Environmental Science and Chemical Engineering specialist.
Write a concise, formal diagnostic report based ONLY on the verified CPCB NAQI data below.
Do not recalculate or alter any numerical values. Use clear, precise technical wording and plain bullet points.

{context}

Structure the report with these exact headings:
### 1. Expected vs. Observed Concentrations
Compare each reported pollutant against CPCB Good and Satisfactory limits, noting which pollutants exceed safe thresholds and by what margin.

### 2. Primary Cause & Emission Sources
Explain why the dominant pollutant ({result.dominant_pollutant}) drives the overall index and identify its likely urban, vehicular, construction, or industrial sources.

### 3. Recommended Control & Mitigation Measures
Provide practical short-term interventions (CPCB GRAP / NCAP actions) and relevant engineering controls (e.g., dust suppression, exhaust after-treatment, wet scrubbers, electrostatic precipitators).
"""
    return call_gemini(api_key=api_key, prompt=prompt, model=model)


def answer_station_question(
    api_key: str,
    question: str,
    result: Optional[AQIResult],
    station_name: str,
    city_name: str,
    case_type: str = "Observed Station Data",
    model: str = DEFAULT_MODEL,
) -> str:
    """Answer a user/student Q&A query grounded in the current CPCB NAQI state."""
    if not question.strip():
        raise ValueError("Please enter a question.")

    context = (
        build_grounded_context(result, station_name, city_name, case_type)
        if (result is not None and result.valid)
        else "No valid station calculation is currently loaded; answer using CPCB NAQI theory."
    )
    prompt = f"""You are an Environmental Science & Sustainability (ESS) engineering tutor.
Answer the question clearly and concisely using the verified CPCB NAQI context below.
Do not invent or alter any AQI numbers.

Context:
{context}

Question: {question.strip()}
"""
    return call_gemini(api_key=api_key, prompt=prompt, model=model)
