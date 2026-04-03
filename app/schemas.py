"""Pydantic models for all Setu API request/response payloads — no raw dicts cross file boundaries."""

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field, field_serializer


# ---------------------------------------------------------------------------
# Consent Request Models (matches Setu V2 API body)
# ---------------------------------------------------------------------------

class ConsentDuration(BaseModel):
    """Duration for which the consent remains valid."""

    unit: str = Field(default="MONTH", description="Time unit — MONTH, YEAR, DAY.")
    value: str = Field(default="24", description="Numeric value as string (Setu API requirement).")


class DataLife(BaseModel):
    """How long Setu can store the fetched data — INF/0 means no storage."""

    unit: str = Field(default="INF", description="Time unit — INF, MONTH, YEAR, DAY.")
    value: int = Field(default=0, description="Numeric value — 0 for INF unit.")


class DateRange(BaseModel):
    """ISO-8601 date range for financial data or data sessions."""

    from_date: datetime = Field(
        ..., alias="from", description="Start of date range."
    )
    to_date: datetime = Field(
        ..., alias="to", description="End of date range."
    )

    @field_serializer("from_date", "to_date")
    def serialize_datetime(self, dt: datetime, _info):
        """Force strict ISO-8601 without fractional seconds + 'Z' suffix for Setu API."""
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    model_config = {"populate_by_name": True}


class ConsentRequest(BaseModel):
    """Request body for Setu's Create Consent API (POST /v2/consents)."""

    consentDuration: ConsentDuration = Field(
        default_factory=ConsentDuration,
        description="How long the consent stays valid.",
    )
    vua: str = Field(
        ..., description="Virtual User Address — mobile or mobile@handle.",
    )
    dataRange: DateRange = Field(
        ..., description="Financial data date range to fetch.",
    )
    dataLife: DataLife = Field(
        default_factory=DataLife,
        description="How long fetched data can be stored — INF/0 for no storage.",
    )
    context: list[dict[str, str]] = Field(
        default_factory=list, description="Optional context key-value pairs.",
    )


# ---------------------------------------------------------------------------
# Consent Response Models
# ---------------------------------------------------------------------------

class ConsentResponse(BaseModel):
    """Response from Setu's Create Consent API."""

    id: str = Field(..., description="Unique consent ID assigned by Setu.")
    url: str = Field(..., description="Redirect URL for user to approve consent.")
    status: str = Field(..., description="Initial consent status — typically PENDING.")
    data_range_start: str = Field(default="", description="Approved start date.")
    data_range_end: str = Field(default="", description="Approved end date.")


class ConsentStatusResponse(BaseModel):
    """Response from Setu's Get Consent Status API (GET /v2/consents/:id)."""

    id: str = Field(..., description="Consent ID.")
    status: str = Field(
        ..., description="Current status — PENDING, ACTIVE, REJECTED, REVOKED, EXPIRED.",
    )
    url: str = Field(default="", description="Consent approval URL.")
    dataRange: DateRange | None = Field(
        default=None, description="The approved data range from the consent."
    )


# ---------------------------------------------------------------------------
# Data Session Models (matches Setu V2 API)
# ---------------------------------------------------------------------------

class DataSessionRequest(BaseModel):
    """Request body for Setu's Create Data Session API (POST /v2/sessions)."""

    consentId: str = Field(..., description="Approved consent ID.")
    dataRange: DateRange = Field(
        ..., description="Date range for the data to fetch.",
    )
    format: str = Field(
        default="json", description="Response format — json or xml.",
    )


class DataSessionResponse(BaseModel):
    """Response from Setu's Create / Get Data Session API."""

    id: str = Field(..., description="Data session ID.")
    consentId: str = Field(default="", description="Associated consent ID.")
    status: str = Field(
        ..., description="Session status — PENDING, PARTIAL, COMPLETED, EXPIRED, FAILED.",
    )
    format: str = Field(default="json", description="Requested data format.")


# ---------------------------------------------------------------------------
# FI Data Response Models
# ---------------------------------------------------------------------------

class FIDataResponse(BaseModel):
    """Wrapper for the fetched Financial Information data from Setu."""

    session_id: str = Field(..., description="Data session ID this data belongs to.")
    status: str = Field(
        ..., description="Fetch status — PENDING, PARTIAL, COMPLETED.",
    )
    data: list[dict[str, Any]] = Field(
        default_factory=list,
        description="List of FI account data objects (profile, summary, transactions).",
    )


# ---------------------------------------------------------------------------
# Feature Vector Model (matches features.py output exactly)
# ---------------------------------------------------------------------------

class FeatureVector(BaseModel):
    """20-dimensional named feature vector for credit scoring.

    Feature names MUST stay in sync with features.py FEATURE_NAMES
    and train_model.py column mapping.
    """

    avg_monthly_inflow: float = 0.0
    income_cv: float = 0.0
    salary_consistency: float = 0.0
    ecs_bounce_count: float = 0.0
    eom_balance_avg: float = 0.0
    eom_balance_min: float = 0.0
    recurring_debit_count: float = 0.0
    cash_withdrawal_ratio: float = 0.0
    merchant_diversity: float = 0.0      # NO HOME CREDIT PROXY
    upi_inflow_ratio: float = 0.0        # NO HOME CREDIT PROXY
    debit_to_credit_ratio: float = 0.0
    balance_trend: float = 0.0
    large_credit_count: float = 0.0
    night_txn_ratio: float = 0.0         # NO HOME CREDIT PROXY
    refund_count: float = 0.0
    avg_monthly_outflow: float = 0.0
    months_with_zero_balance: float = 0.0
    inflow_trend: float = 0.0
    credit_count: float = 0.0
    debit_count: float = 0.0


# ---------------------------------------------------------------------------
# Token Response Model
# ---------------------------------------------------------------------------

class TokenResponse(BaseModel):
    """Response from Setu's token exchange endpoint."""

    access_token: str = Field(..., description="Bearer token for API authorization.")
    expires_in: int = Field(default=1800, description="Token validity in seconds.")


# ---------------------------------------------------------------------------
# Error Response Model (used across all endpoints)
# ---------------------------------------------------------------------------

class ErrorResponse(BaseModel):
    """Structured error response — never expose raw stack traces to clients."""

    error_code: str = Field(..., description="Machine-readable error code.")
    error_message: str = Field(..., description="Human-readable error description.")
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="ISO-8601 timestamp when the error occurred.",
    )


# ---------------------------------------------------------------------------
# API Request/Response Models (used by app/main.py)
# ---------------------------------------------------------------------------

class InitiateRequest(BaseModel):
    """POST /consent/initiate request body."""

    mobile: str = Field(..., description="10-digit mobile number.")


class InitiateResponse(BaseModel):
    """POST /consent/initiate response body."""

    consent_id: str = Field(..., description="Setu consent ID.")
    consent_url: str = Field(..., description="URL for user to approve consent.")
    data_range_start: str = Field(..., description="Approved start date for data fetch (Setu ISO-8601 strict).")
    data_range_end: str = Field(..., description="Approved end date for data fetch (Setu ISO-8601 strict).")


class ScoreRequest(BaseModel):
    """POST /score request body."""

    consent_id: str = Field(..., description="Approved consent ID.")
    data_range_start: str | None = Field(default=None, description="Start date matching original consent request.")
    data_range_end: str | None = Field(default=None, description="End date matching original consent request.")
    timeout_seconds: int = Field(
        default=60,
        description="Max seconds to wait for FI data before returning SCORING_TIMEOUT.",
    )
    detailed: bool = Field(
        default=False,
        description="If true, returns full SHAP-based rationale for all features.",
    )


class DataQuality(BaseModel):
    """Reliability indicators for the credit score."""
    months_available: int = 0
    balance_data_complete: bool = False
    income_detected: bool = False
    income_detection_method: str = "none"
    sufficient_history: bool = False
    overall_confidence: str = "LOW"


class ScoreResponse(BaseModel):
    """POST /score response body — DPDP compliant (no raw features exposed)."""

    consent_id: str = Field(..., description="Unique ID for this scoring run (Setu or Demo).")
    credit_score: int = Field(..., description="Credit score in the 300–900 range.")
    risk_band: str = Field(..., description="Risk band: Low / Medium / High / Very High Risk.")
    rationale: list[str] = Field(..., description="Top 3 SHAP-based plain-English reasons.")
    shap_weights: dict[str, float] = Field(default_factory=dict, description="SHAP values for bar charts.")
    data_quality: DataQuality = Field(
        default_factory=DataQuality,
        description="Reliability indicators for this score."
    )
    enrichment: "EnrichmentResponse" = Field(
        default=None,
        description="Secondary financial insights (synchronous)."
    )
    report_url: str | None = Field(
        default=None,
        description="Hosted HTML report deep link."
    )


class WebhookPayload(BaseModel):
    """POST /notifications — Setu webhook event payload."""

    event_type: str = Field(..., alias="type", description="Event type from Setu.")
    consentId: str | None = None
    sessionId: str | None = None
    status: str | None = None
    timestamp: str | None = None

    model_config = {"populate_by_name": True}


class EnrichmentResponse(BaseModel):
    """Secondary financial data insights — separate from core scoring."""
    consent_id: str
    bounce_timeline: dict | None = None
    income_summary: dict | None = None
    emi_summary: dict | None = None
    data_freshness: dict | None = None
    report_url: str | None = None
    # YYYY-MM only — never expose full timestamps in API responses (privacy rule)
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m")
    )

