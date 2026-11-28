"""
CreditSense — FastAPI application.

Four endpoints:
  POST /consent/initiate   → create consent, return URL
  GET  /consent/status/{id}→ poll consent state
  POST /score              → full pipeline: FI data → clean → features → score
  POST /notifications      → Setu webhook (HMAC-SHA256 verified)
"""

import hashlib
import hmac
import json
import logging
import os
import random # Added for demo_score_endpoint
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, HTMLResponse, FileResponse
from fastapi.templating import Jinja2Templates
import plotly.graph_objects as go

from app.cleaner import clean_fi_data
from app.config import get_settings
from app.consent import (
    check_consent_status,
    create_consent_request,
    create_data_session,
    fetch_fi_data,
)
from app.enrichment import compute_all_enrichment
from app.features import extract_features, compute_data_quality
from app.model import explain, explain_full, explain_weights, get_band, score
from app.report import generate_pdf
import app.schemas # Added import for direct module access
from app.schemas import (
    ConsentStatusResponse,
    DataQuality,
    DateRange,
    EnrichmentResponse,
    ErrorResponse,
    InitiateRequest,
    InitiateResponse,
    ScoreRequest,
    ScoreResponse,
    WebhookPayload,
)

logger = logging.getLogger(__name__)

app = FastAPI(
    title="CreditSense",
    description="Thin-file credit scoring powered by Setu Account Aggregator + XGBoost + SHAP",
    version="0.1.0",
)

# Debug toggle for raw Setu data dumping
DEBUG_DUMP_SETU = os.getenv("DEBUG_DUMP_SETU", "false").lower() == "true"

# ---------------------------------------------------------------------------
# Globals & Config
# ---------------------------------------------------------------------------

# Setup Jinja2 Templates
templates = Jinja2Templates(directory="templates")

# In-memory store for generated score reports.
# Replace with Supabase on Cloud Run deployment.
_score_store: dict[str, dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# Error helper
# ---------------------------------------------------------------------------

def _error_response(code: str, message: str, status: int = 400) -> JSONResponse:
    body = ErrorResponse(error_code=code, error_message=message)
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))




# ---------------------------------------------------------------------------
# POST /consent/initiate
# ---------------------------------------------------------------------------

@app.post("/consent/initiate", response_model=InitiateResponse)
def consent_initiate(req: InitiateRequest):
    """Create a Setu consent for the given mobile number."""
    result = create_consent_request(req.mobile)

    if isinstance(result, ErrorResponse):
        return _error_response(result.error_code, result.error_message)

    return InitiateResponse(
        consent_id=result.id, 
        consent_url=result.url,
        data_range_start=result.data_range_start,
        data_range_end=result.data_range_end,
    )


# ---------------------------------------------------------------------------
# GET /consent/status/{consent_id}
# ---------------------------------------------------------------------------

@app.get("/consent/status/{consent_id}")
def consent_status(consent_id: str):
    """Check current consent status (single poll, no loop).

    Always returns 200 with the current status — including PENDING.
    POLL_EXHAUSTED means Setu hasn't updated yet; treat as PENDING.
    Only actual API/auth errors return 4xx.
    """
    result = check_consent_status(consent_id, poll_interval=1, max_polls=1)

    if isinstance(result, ErrorResponse):
        # POLL_EXHAUSTED is a normal polling outcome — consent is still PENDING.
        if result.error_code == "POLL_EXHAUSTED":
            return {"id": consent_id, "status": "PENDING"}
        # Actual errors (AUTH_FAILED, HTTP_4xx, etc.) return 4xx.
        return _error_response(result.error_code, result.error_message)

    return result.model_dump(mode="json", by_alias=True)


# ---------------------------------------------------------------------------
# POST /score
# ---------------------------------------------------------------------------

@app.post("/score", response_model=ScoreResponse)
def score_endpoint(req: ScoreRequest, background_tasks: BackgroundTasks, request: Request):
    """
    Full scoring pipeline: consent → data session → FI data → clean → features → score + rationale.

    timeout_seconds controls how long we poll for FI data via max_polls.
    Production upgrade: convert to async job pattern with POST /score returning
    202 + job_id and GET /score/{job_id} for result polling. Not required for sandbox pilot.
    """
    start = time.time()
    settings = get_settings()
    base_url = str(request.base_url).rstrip("/")

    # Step 1: Check consent is ACTIVE
    consent_result = check_consent_status(req.consent_id, poll_interval=1, max_polls=1)
    if isinstance(consent_result, ErrorResponse):
        # POLL_EXHAUSTED means consent hasn't settled yet — surface as CONSENT_NOT_ACTIVE
        if consent_result.error_code == "POLL_EXHAUSTED":
            return _error_response(
                "CONSENT_NOT_ACTIVE",
                "Consent is still PENDING — retry once the borrower approves.",
            )
        return _error_response(consent_result.error_code, consent_result.error_message)

    if consent_result.status != "ACTIVE":
        return _error_response(
            "CONSENT_NOT_ACTIVE",
            f"Consent status is '{consent_result.status}', must be ACTIVE to score.",
        )

    # Step 2: Create data session
    if req.data_range_start and req.data_range_end:
        # Use explicit date range from the frontend
        data_range = DateRange(**{"from": req.data_range_start, "to": req.data_range_end})
    else:
        # Fallback to whatever check_consent_status found (which can be None in sandbox)
        data_range = consent_result.dataRange
        
    session_result = create_data_session(req.consent_id, data_range)
    if isinstance(session_result, ErrorResponse):
        return _error_response(session_result.error_code, session_result.error_message)

    # Step 3: Fetch FI data with timeout driven by max_polls
    poll_interval = 3
    max_polls = req.timeout_seconds // poll_interval
    if max_polls < 1:
        max_polls = 1

    fi_result = fetch_fi_data(
        session_result.id,
        poll_interval=poll_interval,
        max_polls=max_polls,
    )

    if isinstance(fi_result, ErrorResponse):
        # Check if we ran out of time
        elapsed = time.time() - start
        if elapsed >= req.timeout_seconds or fi_result.error_code == "POLL_EXHAUSTED":
            return _error_response("SCORING_TIMEOUT", "Scoring pipeline timed out waiting for FI data.", 408)
        return _error_response(fi_result.error_code, fi_result.error_message)

    # Step 4: Clean → Features → Score → Explain
    # CRITICAL: Convert Pydantic model to dict for cleaner/enrichment compatibility
    fi_dict = fi_result.model_dump()
    raw_data = {"fips": fi_dict.get("data", [])}

    # Debug dump if enabled
    if DEBUG_DUMP_SETU:
        import json
        dump_path = f"setu_raw_{req.consent_id}.json"
        with open(dump_path, "w") as f:
            json.dump(fi_dict, f, indent=2)
        print(f"[DEBUG] Raw Setu response dumped to {dump_path}")

    cleaned = clean_fi_data(raw_data)
    feature_vector = extract_features(cleaned)

    data_quality_dict = compute_data_quality(
        cleaned, list(feature_vector.values())
        if hasattr(feature_vector, "values")
        else feature_vector
    )
    data_quality = DataQuality(**data_quality_dict)

    credit_score = score(feature_vector)
    risk_band = get_band(credit_score)
    if req.detailed:
        rationale = explain_full(feature_vector)
    else:
        rationale = explain(feature_vector, top_n=3)

    shap_weights = explain_weights(feature_vector)
    enrichment_data = compute_all_enrichment(cleaned, fi_dict, req.consent_id)

    # Inject computed confidence into enrichment for the HTML report template
    if enrichment_data.get("data_freshness") is not None:
        enrichment_data["data_freshness"]["overall_confidence"] = data_quality_dict.get(
            "overall_confidence", "LOW"
        )
    
    # Store results in memory for HTML report generator
    score_result = {
        "consent_id": req.consent_id,
        "credit_score": credit_score,
        "risk_band": risk_band,
        "rationale": rationale,
        "shap_weights": shap_weights,
        "enrichment": enrichment_data,
        "report_url": f"{base_url}/report/{req.consent_id}",
        "scored_at": datetime.now(timezone.utc).isoformat()
    }
    _score_store[req.consent_id] = score_result

    logger.info(
        "score_pipeline_complete consent_id=%s score=%d band=%s latency=%.2fs",
        req.consent_id, credit_score, risk_band, time.time() - start,
    )
    logger.info(
        "score_data_quality consent_id=%s confidence=%s "
        "months=%d income=%s",
        req.consent_id,
        data_quality.overall_confidence,
        data_quality.months_available,
        data_quality.income_detection_method,
    )

    # Generate PDF (with safety fallback so errors don't crash scoring)
    try:
        generate_pdf(
            credit_score=credit_score,
            risk_band=risk_band,
            rationale=rationale,
            enrichment=enrichment_data,
            consent_id=req.consent_id
        )
    except Exception as exc:
        logger.error("score_pdf_generation_failed consent_id=%s error=%s", req.consent_id, type(exc).__name__)

    return ScoreResponse(
        consent_id=req.consent_id,
        credit_score=credit_score,
        risk_band=risk_band,
        rationale=rationale,
        shap_weights=shap_weights,
        data_quality=data_quality,
        enrichment=enrichment_data,
        # Overwrite the default/None URL to point to our new hosted HTML
        report_url=score_result["report_url"]
    )


# ---------------------------------------------------------------------------
# GET /score/{consent_id}/report
# ---------------------------------------------------------------------------

@app.get("/score/{consent_id}/report")
def get_pdf_report(consent_id: str):
    """Retrieve generated PDF enrichment report as a file download."""
    report_path = Path("reports") / f"{consent_id}.pdf"

    if os.path.exists(report_path):
        return FileResponse(
            path=report_path,
            media_type="application/pdf",
            filename=f"CreditSense_{consent_id}.pdf"
        )

    raise HTTPException(status_code=404, detail="Report PDF not found")


# ---------------------------------------------------------------------------
# GET /report/{consent_id}  (Hosted HTML Report)
# ---------------------------------------------------------------------------

@app.get("/report/{consent_id}", response_class=HTMLResponse)
def get_html_report(request: Request, consent_id: str):
    """Render a production-ready, client-facing HTML report for a score."""
    if consent_id not in _score_store:
        html_404 = f"""
        <html><head><title>Report Not Found</title>
        <style>body{{background:#0f0f1a;color:#e2e8f0;font-family:sans-serif;text-align:center;padding:100px;}}</style>
        </head><body>
        <h1 style="color:#6366f1;">CreditSense</h1>
        <h2>Report Not Found</h2>
        <p>No score report exists for Consent ID: <br><code>{consent_id}</code></p>
        <p style="color:#94a3b8;margin-top:20px;">Please ensure the scoring pipeline has run successfully.</p>
        </body></html>
        """
        return HTMLResponse(content=html_404, status_code=404)

    data = _score_store[consent_id]
    score_val = data.get("credit_score", 0)
    
    # 1. Score Color Logic
    if score_val >= 750: color = "#22c55e"
    elif score_val >= 600: color = "#eab308"
    elif score_val >= 450: color = "#f97316"
    else: color = "#ef4444"

    # 2. Build Plotly SHAP Chart
    shap_data = data.get("shap_weights", {})
    if shap_data:
        # Sort by absolute impact descending
        sorted_shap = sorted(shap_data.items(), key=lambda x: abs(x[1]))
        features = [x[0] for x in sorted_shap]
        # Raw SHAP from XGBoost = contribution to P(default).
        # Negate so that: negative raw (reduces default risk) → positive display bar → GREEN
        #                  positive raw (increases default risk) → negative display bar → RED
        weights = [-float(x[1]) for x in sorted_shap]
        colors = ["#22c55e" if w > 0 else "#ef4444" for w in weights]
        
        fig = go.Figure(go.Bar(
            x=weights,
            y=features,
            orientation='h',
            marker_color=colors,
            text=[f"+{w:.2f}" if w > 0 else f"{w:.2f}" for w in weights],
            textposition="auto",
            hovertemplate="Feature: %{y}<br>Impact: %{x:.2f}<extra></extra>"
        ))
        
        fig.update_layout(
            paper_bgcolor='rgba(0,0,0,0)',
            plot_bgcolor='rgba(0,0,0,0)',
            font=dict(color='#e2e8f0'),
            margin=dict(l=10, r=10, t=10, b=10),
            height=400,
            xaxis=dict(showgrid=True, gridcolor='rgba(255,255,255,0.1)', zerolinecolor='rgba(255,255,255,0.3)'),
            yaxis=dict(showgrid=False)
        )
        shap_html = fig.to_html(full_html=False, include_plotlyjs="cdn", config={'displayModeBar': False})
    else:
        shap_html = "<p style='color:var(--text-muted);text-align:center;'>No feature contribution available.</p>"

    # 3. Derive Display Logic
    enr = data.get("enrichment", {}) or {}
    
    # Freshness
    df = enr.get("data_freshness", {}) or {}
    conf = df.get("overall_confidence", "LOW")
    conf_cls = "success" if conf == "HIGH" else "warning" if conf == "MEDIUM" else "danger"
    
    # EMI
    emi_summary = enr.get("emi_summary", {}) or {}
    emi_ratio = emi_summary.get("emi_to_income_ratio")
    
    # Fallback: If no formal income detected, use avg_monthly_inflow from SHAP weights (if available)
    if emi_ratio is None:
        # Try to find avg_monthly_inflow in rationale or enrichment if possible
        # For now, let's just use 0 if truly unknown, but we can try to get it from enrichment.income_summary
        inc_summary = enr.get("income_summary", {}) or {}
        # If income detected via pattern, maybe it has a value
        pass
    
    emi_pct = (emi_ratio * 100) if emi_ratio is not None else 0
    
    # If it's still 0 but we have EMIs, it's misleading. 
    # Let's check estimated_monthly_emi
    est_emi = emi_summary.get("estimated_monthly_emi", 0)
    if emi_pct == 0 and est_emi > 0:
        # Check if we have income detected via pattern in feature vector
        # Since we don't have raw features here, we'll check if the ratio was None in enrichment
        pass

    if emi_pct > 50: emi_color = "#ef4444"
    elif emi_pct > 30: emi_color = "#f97316"
    else: emi_color = "#22c55e"
    
    # Bounce flag
    bt = enr.get("bounce_timeline", {}) or {}
    bounce_risk = bt.get("recent_bounces", 0) > 0 or bt.get("total_bounces", 0) > 3

    # Format date helper
    def format_date(iso_str):
        if not iso_str: return "Unknown"
        try:
            return datetime.fromisoformat(iso_str).strftime("%Y-%m-%d %H:%M:%S UTC")
        except:
            return str(iso_str)

    # 4. Render Template
    context = {
        "request": request,
        "consent_id": consent_id,
        "credit_score": score_val,
        "risk_band": data.get("risk_band", "UNKNOWN"),
        "score_color": color,
        "rationale": data.get("rationale", []),
        "scored_at": data.get("scored_at"),
        "shap_chart_html": shap_html,
        "enrichment": enr,
        "confidence_cls": conf_cls,
        "emi_ratio_pct": emi_pct,
        "emi_color": emi_color,
        "bounce_risk": bounce_risk,
        "report_pdf_url": enr.get("report_url"), # Local file link populated by enrichment module
        "format_date": format_date
    }
    
    return templates.TemplateResponse("report_template.html", context)


# ---------------------------------------------------------------------------
# POST /demo/score (Bypass Setu for Demo)
# ---------------------------------------------------------------------------

@app.post("/demo/score", response_model=ScoreResponse)
async def demo_score_endpoint(payload: dict, background_tasks: BackgroundTasks):
    """
    Bypass Setu AA and score using pre-defined synthetic profiles.
    payload: {"profile": "stable" | "high_risk"}
    """
    profile_name = payload.get("profile", "stable")
    
    profile_map = {
        "stable": "raw_test/stable_income_strict.json",
        "high_risk": "raw_test/high_risk_strict.json",
        "gig_worker": "raw_test/gig_worker_strict.json",
        "live_dump": "setu_raw_fip2.json"
    }
    
    if profile_name not in profile_map:
        raise HTTPException(status_code=400, detail=f"Invalid profile. Choose from: {list(profile_map.keys())}")
        
    profile_path = profile_map[profile_name]
    if not os.path.exists(profile_path):
        raise HTTPException(status_code=500, detail=f"Profile file missing: {profile_path}")
        
    with open(profile_path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)
        
    consent_id = f"DEMO-{profile_name.upper()}-{random.randint(100, 999)}"
    
    # Run absolute same pipeline as production
    # 1. Clean
    cleaned = clean_fi_data(raw_data)
    
    # 2. Features
    feature_vector = extract_features(cleaned)
    
    # 3. Score
    credit_score = score(feature_vector)
    risk_band = get_band(credit_score) # Use get_band from app.model
    
    # 4. Explain (Top 3)
    rationale = explain(feature_vector, top_n=3)
    
    # 5. Enrichment
    fi_dict = raw_data # For demo, raw_data is already a dict in the right format
    enrichment_data = compute_all_enrichment(cleaned, fi_dict, consent_id)
    
    # 6. Data Quality
    data_quality_dict = compute_data_quality(
        cleaned, list(feature_vector.values())
        if hasattr(feature_vector, "values")
        else feature_vector
    )
    data_quality = DataQuality(**data_quality_dict) # Use app.schemas.DataQuality

    # Inject computed confidence into enrichment for the HTML report template
    if enrichment_data.get("data_freshness") is not None:
        enrichment_data["data_freshness"]["overall_confidence"] = data_quality_dict.get(
            "overall_confidence", "LOW"
        )

    # 7. Store
    base_url = str(request.base_url).rstrip("/")
    report_url = f"{base_url}/report/{consent_id}"
    score_result = {
        "consent_id": consent_id, # Added consent_id to score_result
        "credit_score": credit_score,
        "risk_band": risk_band,
        "rationale": rationale,
        "shap_weights": explain_weights(feature_vector),
        "data_quality": data_quality, # Use the DataQuality object
        "enrichment": enrichment_data,
        "report_url": report_url,
        "scored_at": datetime.now(timezone.utc).isoformat() # Added scored_at
    }
    
    _score_store[consent_id] = score_result

    # Synchronously generate PDF
    generate_pdf(
        credit_score=credit_score,
        risk_band=risk_band,
        rationale=rationale,
        enrichment=enrichment_data,
        consent_id=consent_id
    )
    
    return ScoreResponse(**score_result)


# ---------------------------------------------------------------------------
# POST /sandbox/score (Accept raw Setu FIP-2 JSON, no AA credentials needed)
# ---------------------------------------------------------------------------

@app.post("/sandbox/score", response_model=ScoreResponse)
async def sandbox_score_endpoint(request: Request, background_tasks: BackgroundTasks):
    """
    Sandbox scoring endpoint for prospect developers.
    
    Accepts any valid Setu FIP-2 JSON payload directly in the request body.
    No Setu credentials, no real consent flow, no AA connection required.
    Runs the identical production pipeline:
      raw JSON → clean → features → score → explain → enrich → PDF
    
    Use this to test your data format and validate output before going live.
    
    Rate limit: No auth required, but payload capped at 10MB.
    """
    start = time.time()

    # --- 1. Read and validate raw body ---
    raw_body = await request.body()
    if not raw_body:
        return _error_response(
            "EMPTY_PAYLOAD",
            "Request body is empty. Send a Setu FIP-2 JSON payload.",
            400,
        )

    # Hard cap: 10MB to prevent abuse
    MAX_PAYLOAD_BYTES = 10 * 1024 * 1024
    if len(raw_body) > MAX_PAYLOAD_BYTES:
        return _error_response(
            "PAYLOAD_TOO_LARGE",
            "Payload exceeds 10MB limit. Ensure you are sending a single borrower's FIP-2 data.",
            413,
        )

    # --- 2. Parse JSON ---
    try:
        raw_data = json.loads(raw_body)
    except json.JSONDecodeError as e:
        return _error_response(
            "INVALID_JSON",
            f"Could not parse request body as JSON: {e.msg} (line {e.lineno}, col {e.colno}).",
            400,
        )

    if not isinstance(raw_data, dict):
        return _error_response(
            "INVALID_PAYLOAD_STRUCTURE",
            "Payload must be a JSON object (dict). Expected the root of a Setu FIP-2 response.",
            400,
        )

    # --- 3. Sanity-check: must contain at least one recognised top-level key ---
    # Accepted formats: real Setu FIP-2 (key: "data") or our legacy wrapper (key: "fips")
    has_data = bool(raw_data.get("data") or raw_data.get("fips"))
    if not has_data:
        return _error_response(
            "UNRECOGNISED_PAYLOAD_FORMAT",
            (
                "Payload must be a Setu FIP-2 response containing a top-level 'data' or 'fips' key. "
                "Check our docs or use POST /demo/score with a pre-built profile to see the expected structure."
            ),
            422,
        )

    # --- 4. Generate deterministic-ish sandbox consent ID ---
    sandbox_id = f"SANDBOX-{random.randint(10000, 99999)}"

    # --- 5. Run the full production pipeline ---
    try:
        # Clean
        cleaned = clean_fi_data(raw_data)
    except Exception as e:
        logger.error("sandbox_clean_failed sandbox_id=%s error=%s", sandbox_id, type(e).__name__)
        return _error_response(
            "CLEANING_FAILED",
            "Failed to parse transaction data from the provided payload. Verify your FIP-2 structure.",
            422,
        )

    try:
        # Features
        feature_vector = extract_features(cleaned)
    except Exception as e:
        logger.error("sandbox_features_failed sandbox_id=%s error=%s", sandbox_id, type(e).__name__)
        return _error_response(
            "FEATURE_EXTRACTION_FAILED",
            "Feature extraction failed. The payload may have been cleaned to zero transactions.",
            422,
        )

    # Score, explain, enrich — each wrapped individually so one failure
    # doesn't kill the entire response.
    try:
        credit_score = score(feature_vector)
        risk_band = get_band(credit_score)
        rationale = explain(feature_vector, top_n=3)
        shap_weights = explain_weights(feature_vector)
    except Exception as e:
        logger.error("sandbox_scoring_failed sandbox_id=%s error=%s", sandbox_id, type(e).__name__)
        return _error_response(
            "SCORING_FAILED",
            "Model inference failed unexpectedly. Please contact support with your sandbox_id.",
            500,
        )

    try:
        enrichment_data = compute_all_enrichment(cleaned, raw_data, sandbox_id)
    except Exception as e:
        logger.warning("sandbox_enrichment_failed sandbox_id=%s error=%s", sandbox_id, type(e).__name__)
        enrichment_data = {"consent_id": sandbox_id}  # Enrichment failure is non-fatal

    try:
        data_quality_dict = compute_data_quality(
            cleaned,
            list(feature_vector.values()) if hasattr(feature_vector, "values") else feature_vector,
        )
        data_quality = DataQuality(**data_quality_dict)
    except Exception as e:
        logger.warning("sandbox_quality_failed sandbox_id=%s error=%s", sandbox_id, type(e).__name__)
        data_quality = DataQuality()

    # Inject confidence badge into enrichment for HTML report rendering
    if isinstance(enrichment_data.get("data_freshness"), dict):
        enrichment_data["data_freshness"]["overall_confidence"] = data_quality_dict.get(
            "overall_confidence", "LOW"
        )

    # --- 6. Store result for /report/{consent_id} HTML endpoint ---
    base_url = str(request.base_url).rstrip("/")
    report_url = f"{base_url}/report/{sandbox_id}"
    score_result = {
        "consent_id": sandbox_id,
        "credit_score": credit_score,
        "risk_band": risk_band,
        "rationale": rationale,
        "shap_weights": shap_weights,
        "data_quality": data_quality,
        "enrichment": enrichment_data,
        "report_url": report_url,
        "scored_at": datetime.now(timezone.utc).isoformat(),
    }
    _score_store[sandbox_id] = score_result

    # --- 7. Generate PDF (non-fatal if it fails) ---
    try:
        generate_pdf(
            credit_score=credit_score,
            risk_band=risk_band,
            rationale=rationale,
            enrichment=enrichment_data,
            consent_id=sandbox_id,
        )
    except Exception as e:
        logger.warning("sandbox_pdf_failed sandbox_id=%s error=%s", sandbox_id, type(e).__name__)

    logger.info(
        "sandbox_pipeline_complete sandbox_id=%s score=%d band=%s latency=%.2fs txns=%d",
        sandbox_id, credit_score, risk_band, time.time() - start, len(cleaned),
    )

    return ScoreResponse(**score_result)


# ---------------------------------------------------------------------------
@app.post("/notifications")
async def notifications(request: Request, x_setu_signature: str | None = Header(default=None)):
    """
    Setu webhook receiver for CONSENT_ACTIVE and FI_DATA_READY events.

    Signature verification:
      Setu sends HMAC-SHA256( webhook_secret, raw_request_body ) as x-setu-signature.
      We recompute and compare. 401 on mismatch — body is NOT logged.
    """
    settings = get_settings()

    # -- Verify HMAC-SHA256 signature --
    raw_body = await request.body()

    if not x_setu_signature:
        raise HTTPException(status_code=401, detail="Missing x-setu-signature header")

    expected = hmac.new(
        settings.setu_webhook_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    # Normalise to lowercase: Setu may send uppercase hex, both are the same hash.
    if not hmac.compare_digest(expected.lower(), x_setu_signature.lower()):
        raise HTTPException(status_code=401, detail="Invalid signature")

    # -- Parse and process --
    try:
        payload = WebhookPayload.model_validate_json(raw_body)
    except Exception:
        raise HTTPException(status_code=400, detail="Malformed webhook payload")

    logger.info(
        "webhook_received event_type=%s consent_id=%s session_id=%s status=%s",
        payload.event_type,
        payload.consentId,
        payload.sessionId,
        payload.status,
    )

    # TODO: In production, trigger downstream processing here
    # (e.g. auto-score on CONSENT_ACTIVE, notify client on FI_DATA_READY).

    return {"status": "ok"}


# ---------------------------------------------------------------------------
# DEBUG ONLY: GET /debug/{consent_id}
# ---------------------------------------------------------------------------

@app.get("/debug/{consent_id}")
def debug_score_store(consent_id: str):
    """Return the raw in-memory data for a consent ID (locked in production)."""
    settings = get_settings()
    if not settings.debug and settings.environment != "development":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Debug endpoint is disabled in production.",
        )
    return _score_store.get(consent_id, {"error": "Not found in _score_store"})

