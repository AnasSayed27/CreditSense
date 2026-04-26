"""
CreditSense — Streamlit Demo Dashboard.

Calls pipeline functions directly — no HTTP dependency on a running API server.
Renders the HTML report template inline using Jinja2.

Run:  streamlit run demo.py
"""

import json
import os
import random
import sys
from datetime import datetime, timezone, timedelta

import streamlit as st
import streamlit.components.v1 as components
import plotly.graph_objects as go
from jinja2 import Environment, FileSystemLoader

# Ensure project root is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.cleaner import clean_fi_data
from app.features import extract_features, compute_data_quality
from app.model import score, explain, explain_full, explain_weights, get_band
from app.enrichment import compute_all_enrichment
from app.report import generate_pdf

# Jinja2 environment pointing at the same templates/ folder FastAPI uses
_jinja_env = Environment(loader=FileSystemLoader("templates"), autoescape=True)

# ── Page config ────────────────────────────────────────────────
st.set_page_config(page_title="CreditSense", page_icon="◆", layout="centered")

st.title("◆ CreditSense")
st.caption("Thin-file credit scoring powered by Setu Account Aggregator + XGBoost + SHAP")

PROFILE_FILES = {
    "stable":     "raw_test/stable_income_strict.json",
    "gig_worker": "raw_test/gig_worker_strict.json",
    "high_risk":  "raw_test/high_risk_strict.json",
}


def build_shap_html(shap_weights: dict) -> str:
    """Build the same Plotly SHAP bar chart as the FastAPI HTML report."""
    if not shap_weights:
        return "<p style='color:#94a3b8;text-align:center;'>No feature contribution available.</p>"

    sorted_shap = sorted(shap_weights.items(), key=lambda x: abs(x[1]))
    features = [x[0] for x in sorted_shap]
    weights = [-float(x[1]) for x in sorted_shap]      # negate: green = good
    bar_colors = ["#22c55e" if w > 0 else "#ef4444" for w in weights]

    fig = go.Figure(go.Bar(
        x=weights, y=features, orientation="h",
        marker_color=bar_colors,
        text=[f"+{w:.3f}" if w > 0 else f"{w:.3f}" for w in weights],
        textposition="auto",
        hovertemplate="Feature: %{y}<br>Impact: %{x:.3f}<extra></extra>",
    ))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#e2e8f0"), margin=dict(l=180, r=10, t=10, b=40),
        height=420,
        xaxis=dict(showgrid=True, gridcolor="rgba(255,255,255,0.1)",
                   zerolinecolor="rgba(255,255,255,0.3)"),
        yaxis=dict(showgrid=False),
    )
    return fig.to_html(full_html=False, include_plotlyjs="cdn",
                       config={"displayModeBar": False})


def format_date(iso_str):
    if not iso_str:
        return "Unknown"
    try:
        return datetime.fromisoformat(iso_str).strftime("%Y-%m-%d %H:%M:%S UTC")
    except Exception:
        return str(iso_str)


def run_pipeline(profile_name: str) -> dict:
    """Run the full scoring pipeline and return all data needed to render the report."""
    profile_path = PROFILE_FILES[profile_name]
    with open(profile_path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)

    consent_id = f"DEMO-{profile_name.upper()}-{random.randint(100, 999)}"
    IST = timezone(timedelta(hours=5, minutes=30))
    scored_at = datetime.now(IST).isoformat()

    cleaned = clean_fi_data(raw_data)
    feature_vector = extract_features(cleaned)
    credit_score = score(feature_vector)
    risk_band = get_band(credit_score)
    rationale = explain(feature_vector, top_n=3)
    shap_weights = explain_weights(feature_vector)
    enrichment_data = compute_all_enrichment(cleaned, raw_data, consent_id)

    # Compute data quality and inject confidence into enrichment for the report template
    data_quality = compute_data_quality(
        cleaned,
        list(feature_vector.values()) if hasattr(feature_vector, "values") else feature_vector,
    )
    if enrichment_data.get("data_freshness") is not None:
        enrichment_data["data_freshness"]["overall_confidence"] = data_quality.get(
            "overall_confidence", "LOW"
        )

    pdf_bytes = generate_pdf(
        credit_score=credit_score,
        risk_band=risk_band,
        rationale=rationale,
        enrichment=enrichment_data,
        consent_id=consent_id,
    )

    return {
        "consent_id": consent_id,
        "credit_score": credit_score,
        "risk_band": risk_band,
        "rationale": rationale,
        "shap_weights": shap_weights,
        "enrichment": enrichment_data,
        "scored_at": scored_at,
        "pdf_bytes": pdf_bytes,
    }


def render_html_report(result: dict) -> str:
    """Render the Jinja2 report template exactly as the FastAPI endpoint does."""
    score_val = result["credit_score"]

    if score_val >= 750:   color = "#22c55e"
    elif score_val >= 600: color = "#eab308"
    elif score_val >= 450: color = "#f97316"
    else:                  color = "#ef4444"

    shap_html = build_shap_html(result["shap_weights"])

    enr = result.get("enrichment") or {}
    df = enr.get("data_freshness") or {}
    conf = df.get("overall_confidence", "LOW")
    conf_cls = "success" if conf == "HIGH" else "warning" if conf == "MEDIUM" else "danger"

    emi_summary = enr.get("emi_summary") or {}
    emi_ratio = emi_summary.get("emi_to_income_ratio")
    emi_pct = (emi_ratio * 100) if emi_ratio is not None else 0

    if emi_pct > 50:    emi_color = "#ef4444"
    elif emi_pct > 30:  emi_color = "#f97316"
    else:               emi_color = "#22c55e"

    bt = enr.get("bounce_timeline") or {}
    bounce_risk = bt.get("recent_bounces", 0) > 0 or bt.get("total_bounces", 0) > 3

    template = _jinja_env.get_template("report_template.html")
    return template.render(
        consent_id=result["consent_id"],
        credit_score=score_val,
        risk_band=result["risk_band"],
        score_color=color,
        rationale=result["rationale"],
        scored_at=result["scored_at"],
        shap_chart_html=shap_html,
        enrichment=enr,
        confidence_cls=conf_cls,
        emi_ratio_pct=emi_pct,
        emi_color=emi_color,
        bounce_risk=bounce_risk,
        report_pdf_url=None,
        format_date=format_date,
    )


# ── Profile Buttons ────────────────────────────────────────────
st.info("**Demo Environment** — Full scoring pipeline running on pre-built Setu FIP-2 transaction profiles with known risk outcomes.")
col1, col2, col3 = st.columns(3)

with col1:
    if st.button("👤 Stable Borrower", use_container_width=True):
        with st.spinner("Running scoring pipeline..."):
            st.session_state.result = run_pipeline("stable")
        st.rerun()

with col2:
    if st.button("🛵 Gig Worker", use_container_width=True):
        with st.spinner("Running scoring pipeline..."):
            st.session_state.result = run_pipeline("gig_worker")
        st.rerun()

with col3:
    if st.button("⚠ High Risk Borrower", use_container_width=True):
        with st.spinner("Running scoring pipeline..."):
            st.session_state.result = run_pipeline("high_risk")
        st.rerun()

# ── Report Display ─────────────────────────────────────────────
if "result" in st.session_state and st.session_state.result:
    result = st.session_state.result

    st.success(f"Pipeline complete — Consent ID: `{result['consent_id']}`")

    # Render the full HTML report template inline
    html_report = render_html_report(result)
    components.html(html_report, height=1400, scrolling=True)

    # PDF download button below the report
    if result.get("pdf_bytes"):
        st.download_button(
            label="Download PDF Report",
            data=result["pdf_bytes"],
            file_name=f"CreditSense_{result['consent_id']}.pdf",
            mime="application/pdf",
            use_container_width=True,
        )

    if st.button("Clear"):
        del st.session_state.result
        st.rerun()
