"""
CreditSense — Streamlit Demo Dashboard.

Connects to the CreditSense FastAPI server for live demos.
Set CREDITSENSE_API_URL to point to the deployed API (default: http://localhost:8000).

Run:  streamlit run demo.py
"""

import os

import requests
import streamlit as st

API_URL = os.getenv("CREDITSENSE_API_URL", "http://localhost:8000")

# ── Page config ────────────────────────────────────────────────
st.set_page_config(page_title="CreditSense", page_icon="📊", layout="centered")

st.markdown(
    """
    <style>
    .score-box {
        font-size: 4rem;
        font-weight: 800;
        text-align: center;
        padding: 0.5rem;
        border-radius: 1rem;
        margin: 1rem 0;
    }
    .band-badge {
        text-align: center;
        font-size: 1.3rem;
        font-weight: 600;
        padding: 0.3rem 1rem;
        border-radius: 0.5rem;
        display: inline-block;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("📊 CreditSense")
st.caption("Thin-file credit scoring powered by Setu Account Aggregator + XGBoost + SHAP")

# ── Demo Profiles (Bypass Setu) ──────────────────────────────
st.info("💡 **Quick Demo:** Load a synthetic profile to bypass the Setu AA flow.")
col1, col2, col3 = st.columns(3)

with col1:
    if st.button("👤 Load Stable Borrower", use_container_width=True):
        with st.spinner("Simulating scoring pipeline..."):
            resp = requests.post(f"{API_URL}/demo/score", json={"profile": "stable"})
            if resp.status_code == 200:
                data = resp.json()
                st.session_state.consent_id = data.get("consent_id", "")
                st.session_state.report_url = data.get("report_url", "")
                st.session_state.demo_loaded = True
                st.rerun()
            else:
                st.error("Demo failed to load.")

with col2:
    if st.button("🚜 Load Gig Worker", use_container_width=True):
        with st.spinner("Simulating scoring pipeline..."):
            resp = requests.post(f"{API_URL}/demo/score", json={"profile": "gig_worker"})
            if resp.status_code == 200:
                data = resp.json()
                st.session_state.consent_id = data.get("consent_id", "")
                st.session_state.report_url = data.get("report_url", "")
                st.session_state.demo_loaded = True
                st.rerun()
            else:
                st.error("Demo failed to load.")

with col3:
    if st.button("⚠️ Load High Risk Borrower", use_container_width=True):
        with st.spinner("Simulating scoring pipeline..."):
            resp = requests.post(f"{API_URL}/demo/score", json={"profile": "high_risk"})
            if resp.status_code == 200:
                data = resp.json()
                st.session_state.consent_id = data.get("consent_id", "")
                st.session_state.report_url = data.get("report_url", "")
                st.session_state.demo_loaded = True
                st.rerun()
            else:
                st.error("Demo failed to load.")

st.markdown("---")
if st.button("💾 Score Live Sandbox Dump (setu_raw_fip2.json)", use_container_width=True):
    with st.spinner("Processing live dump through full pipeline..."):
        resp = requests.post(f"{API_URL}/demo/score", json={"profile": "live_dump"})
        if resp.status_code == 200:
            data = resp.json()
            st.session_state.consent_id = data.get("consent_id", "")
            st.session_state.report_url = data.get("report_url", "")
            st.session_state.demo_loaded = True
            st.rerun()
        else:
            st.error("Live dump failed to load. Ensure setu_raw_fip2.json exists in root.")

if "demo_loaded" in st.session_state and st.session_state.demo_loaded:
    st.success(f"✅ Demo Profile Loaded (ID: {st.session_state.consent_id})")
    if st.session_state.report_url:
        st.markdown(
            f"""
            <a href="{st.session_state.report_url}" target="_blank" style="text-decoration:none;">
                <div style="background-color:#6366f1;color:white;padding:15px;border-radius:8px;text-align:center;font-weight:bold;font-size:18px;margin-top:10px;margin-bottom:20px;transition:0.3s;box-shadow:0 4px 6px rgba(0,0,0,0.1);">
                    📊 Open Full Report
                </div>
            </a>
            """,
            unsafe_allow_html=True
        )
    if st.button("Clear Demo"):
        del st.session_state.demo_loaded
        st.session_state.consent_id = ""
        st.session_state.report_url = ""
        st.rerun()

st.divider()

# ── Session state ──────────────────────────────────────────────
if "consent_id" not in st.session_state:
    st.session_state.consent_id = ""
if "consent_url" not in st.session_state:
    st.session_state.consent_url = ""
if "consent_status" not in st.session_state:
    st.session_state.consent_status = "PENDING"
if "report_url" not in st.session_state:
    st.session_state.report_url = ""


# ── Section 1: Consent ─────────────────────────────────────────
st.header("1. Initiate Live Consent")

mobile = st.text_input("Mobile Number", placeholder="9999999999", max_chars=13)

if st.button("🚀 Initiate Consent", disabled=not mobile):
    with st.spinner("Creating consent..."):
        try:
            resp = requests.post(f"{API_URL}/consent/initiate", json={"mobile": mobile}, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                st.session_state.consent_id = data["consent_id"]
                st.session_state.consent_url = data["consent_url"]
                st.session_state.data_range_start = data["data_range_start"]
                st.session_state.data_range_end = data["data_range_end"]
                st.session_state.consent_status = "PENDING"  # Reset for new ID
                st.success(f"Consent created: `{data['consent_id']}`")
            else:
                st.error(f"Error: {resp.json()}")
        except Exception as e:
            st.error(f"Connection error: {e}")

if st.session_state.consent_url:
    st.markdown(f"**Approval URL:** [Click to approve]({st.session_state.consent_url})")

# ── Section 2: Status ──────────────────────────────────────────
st.header("2. Check Consent Status")

consent_id_input = st.text_input("Consent ID", value=st.session_state.consent_id)

if st.button("🔍 Check Status", disabled=not consent_id_input):
    with st.spinner("Checking..."):
        try:
            resp = requests.get(f"{API_URL}/consent/status/{consent_id_input}", timeout=10)
            data = resp.json()
            status = data.get("status", "UNKNOWN")
            st.session_state.consent_status = status  # Update state
            st.session_state.consent_id = consent_id_input # Ensure sync
            color = {"ACTIVE": "🟢", "PENDING": "🟡", "REJECTED": "🔴"}.get(status, "⚪")
            st.info(f"{color} Status: **{status}**")
        except Exception as e:
            st.error(f"Connection error: {e}")


# ── Section 3: Score ────────────────────────────────────────────
if st.session_state.consent_status == "ACTIVE":
    st.divider()
    st.header("3. Generate Credit Score")
    st.info(f"Using Active Consent: `{st.session_state.consent_id}`")

    if st.button("⚡ Generate Score"):
        with st.spinner("Scoring pipeline running... (this may take up to 60s)"):
            try:
                resp = requests.post(
                    f"{API_URL}/score",
                    json={
                        "consent_id": st.session_state.consent_id,
                        "timeout_seconds": 60,
                        "detailed": False, # Core requirement: top 3 rationale
                        "data_range_start": st.session_state.get("data_range_start"),
                        "data_range_end": st.session_state.get("data_range_end"),
                    },
                    timeout=75,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    credit_score = data["credit_score"]
                    risk_band = data["risk_band"]
                    rationale = data["rationale"]

                    # Color code
                    if credit_score >= 750:
                        color = "#22c55e"  # green
                    elif credit_score >= 600:
                        color = "#eab308"  # yellow
                    elif credit_score >= 450:
                        color = "#f97316"  # orange
                    else:
                        color = "#ef4444"  # red

                    st.markdown(
                        f'<div class="score-box" style="color:{color}">{credit_score}</div>',
                        unsafe_allow_html=True,
                    )
                    st.markdown(
                        f'<p style="text-align:center"><span class="band-badge" '
                        f'style="background:{color}22;color:{color}">{risk_band}</span></p>',
                        unsafe_allow_html=True,
                    )

                    st.divider()
                    st.success("✅ Engine Scoring Complete")
                    
                    report_url = data.get("report_url", "")
                    if report_url:
                        st.markdown(
                            f"""
                            <a href="{report_url}" target="_blank" style="text-decoration:none;">
                                <div style="background-color:#6366f1;color:white;padding:15px;border-radius:8px;text-align:center;font-weight:bold;font-size:18px;margin-top:20px;transition:0.3s;box-shadow:0 4px 6px rgba(0,0,0,0.1);">
                                    📊 Open Full Report
                                </div>
                            </a>
                            """,
                            unsafe_allow_html=True
                        )
                else:
                    st.error(f"Scoring failed: {resp.json()}")
            except requests.exceptions.Timeout:
                st.error("Scoring timed out. Try again or increase timeout.")
            except Exception as e:
                st.error(f"Connection error: {e}")
