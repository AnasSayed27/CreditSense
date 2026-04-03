"""All Setu Account Aggregator API calls — no other file touches Setu directly."""

import time
import logging
from datetime import datetime, timezone

import httpx

from app.config import get_settings
from app.schemas import (
    ConsentRequest,
    ConsentResponse,
    ConsentStatusResponse,
    DataSessionRequest,
    DataSessionResponse,
    DateRange,
    ErrorResponse,
    FIDataResponse,
    TokenResponse,
)

logger = logging.getLogger(__name__)

# Explicit timeout for all external calls (seconds).
_REQUEST_TIMEOUT: int = 30

# Module-level token cache for Setu auth.
_cached_token: str | None = None
_token_expires_at: float = 0.0

# In-memory cache to store the exact DateRange used during consent creation.
# Setu Sandbox GET endpoint doesn't return the FIDataRange, so we must remember it.
_consent_date_ranges: dict[str, DateRange] = {}


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

def get_access_token() -> str | None:
    """Exchanges client_id and secret for a Bearer token, returns None on failure."""
    global _cached_token, _token_expires_at

    # Return cached token if still valid (with 60s buffer).
    if _cached_token and time.time() < (_token_expires_at - 60):
        return _cached_token

    settings = get_settings()

    # TODO: Implement JWS Detached Signature for headers before production go-live.
    # RBI ReBIT specifications strictly require cryptographic signing for production.
    # Sandbox may relax this requirement.

    payload = {
        "clientID": settings.setu_client_id,
        "secret": settings.setu_client_secret,
        "grant_type": "client_credentials",
    }

    start = time.time()
    try:
        with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:
            response = client.post(
                settings.setu_token_url,
                json=payload,
                headers={"Content-Type": "application/json"},
            )
            response.raise_for_status()
    except httpx.TimeoutException:
        logger.error(
            "setu_auth_timeout latency=%.2fs", time.time() - start,
        )
        return None
    except httpx.HTTPStatusError as exc:
        logger.error(
            "setu_auth_error status=%d latency=%.2fs",
            exc.response.status_code,
            time.time() - start,
        )
        return None

    data = response.json()
    _cached_token = data.get("access_token") or data.get("token")
    if not _cached_token:
        logger.error("setu_auth_null_token response_keys=%s", list(data.keys()))
        return None

    expires_in = data.get("expiresIn", data.get("expires_in", 1800))
    try:
        expires_in_sec = int(expires_in)
    except (TypeError, ValueError):
        expires_in_sec = 1800
        logger.warning("setu_auth_invalid_expires_in value=%r defaulting to 1800", expires_in)
    
    _token_expires_at = time.time() + expires_in_sec

    logger.info(
        "setu_auth_ok latency=%.2fs expires_in=%ss", time.time() - start, expires_in,
    )
    return _cached_token


def _build_headers() -> dict[str, str] | None:
    """Builds authorization headers for Setu API calls, returns None on auth failure."""
    token = get_access_token()
    if not token:
        return None

    settings = get_settings()
    return {
        "Authorization": f"Bearer {token}",
        "x-product-instance-id": settings.setu_product_instance_id,
        "Content-Type": "application/json",
    }


# ---------------------------------------------------------------------------
# Consent Flow
# ---------------------------------------------------------------------------

def create_consent_request(
    mobile: str,
    data_range: DateRange | None = None,
) -> ConsentResponse | ErrorResponse:
    """Creates a consent request for a mobile number, returns ConsentResponse or ErrorResponse."""
    if not mobile or not mobile.strip():
        return ErrorResponse(
            error_code="INVALID_INPUT",
            error_message="Mobile number cannot be empty.",
        )

    headers = _build_headers()
    if not headers:
        return ErrorResponse(
            error_code="AUTH_FAILED",
            error_message="Failed to obtain Setu access token.",
        )

    settings = get_settings()

    # TODO: Implement JWS Detached Signature for headers before production go-live.
    # RBI ReBIT specifications strictly require cryptographic signing for production.
    # Sandbox may relax this requirement.

    # Ensure vua has an AA handle suffix for sandbox.
    vua = mobile if "@" in mobile else f"{mobile}@onemoney"

    if not data_range:
        now = datetime.now(timezone.utc)
        data_range = DateRange(
            **{"from": "2023-01-01T00:00:00Z", "to": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
        )

    consent_body = ConsentRequest(
        vua=vua,
        dataRange=data_range,
    )

    url = f"{settings.setu_base_url}/v2/consents"
    start = time.time()

    try:
        with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:
            response = client.post(
                url,
                content=consent_body.model_dump_json(by_alias=True),
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        logger.error(
            "create_consent_timeout mobile_suffix=...%s latency=%.2fs",
            mobile[-4:],
            time.time() - start,
        )
        return ErrorResponse(
            error_code="TIMEOUT",
            error_message="Setu consent creation timed out.",
        )
    except httpx.HTTPStatusError as exc:
        logger.error(
            "create_consent_error status=%d latency=%.2fs",
            exc.response.status_code,
            time.time() - start,
        )
        return ErrorResponse(
            error_code=f"HTTP_{exc.response.status_code}",
            error_message="Setu consent creation failed.",
        )
    except Exception as exc:
        logger.error(
            "create_consent_unexpected error_type=%s latency=%.2fs",
            type(exc).__name__,
            time.time() - start,
        )
        return ErrorResponse(
            error_code="UNEXPECTED_ERROR",
            error_message="An unexpected error occurred during consent creation.",
        )

    consent_id = data.get("id", "")
    if not consent_id:
        logger.warning(
            "create_consent_invalid_response error_type=MissingID latency=%.2fs",
            time.time() - start,
        )
        return ErrorResponse(
            error_code="INVALID_RESPONSE",
            error_message="Setu returned a consent response with no ID.",
        )

    logger.info(
        "consent_created consent_id=%s status=%s latency=%.2fs",
        consent_id,
        data.get("status"),
        time.time() - start,
    )

    # Store exact DateRange for session creation later
    _consent_date_ranges[consent_id] = data_range

    return ConsentResponse(
        id=consent_id,
        url=data.get("url", ""),
        status=data.get("status", "PENDING"),
        data_range_start=data_range.from_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
        data_range_end=data_range.to_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def check_consent_status(
    consent_id: str,
    poll_interval: int = 5,
    max_polls: int = 60,
) -> ConsentStatusResponse | ErrorResponse:
    """Polls consent status until ACTIVE or REJECTED — sandbox-only shortcut, production uses webhooks."""
    if not consent_id or not consent_id.strip():
        return ErrorResponse(
            error_code="INVALID_INPUT",
            error_message="Consent ID cannot be empty.",
        )

    headers = _build_headers()
    if not headers:
        return ErrorResponse(
            error_code="AUTH_FAILED",
            error_message="Failed to obtain Setu access token.",
        )

    settings = get_settings()
    url = f"{settings.setu_base_url}/v2/consents/{consent_id}"

    for attempt in range(1, max_polls + 1):
        start = time.time()
        try:
            with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:
                response = client.get(url, headers=headers)
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException:
            logger.error(
                "consent_status_timeout consent_id=%s attempt=%d latency=%.2fs",
                consent_id, attempt, time.time() - start,
            )
            time.sleep(poll_interval)
            continue
        except httpx.HTTPStatusError as exc:
            logger.error(
                "consent_status_error consent_id=%s status=%d attempt=%d",
                consent_id, exc.response.status_code, attempt,
            )
            return ErrorResponse(
                error_code=f"HTTP_{exc.response.status_code}",
                error_message="Failed to check consent status.",
            )
        except Exception as exc:
            logger.error(
                "consent_status_unexpected consent_id=%s error_type=%s latency=%.2fs",
                consent_id, type(exc).__name__, time.time() - start,
            )
            return ErrorResponse(
                error_code="UNEXPECTED_ERROR",
                error_message="An unexpected error occurred while checking consent status.",
            )

        status = data.get("status", "PENDING")

        logger.info(
            "consent_status consent_id=%s status=%s attempt=%d latency=%.2fs",
            consent_id, status, attempt, time.time() - start,
        )

        if status in ("ACTIVE", "REJECTED", "REVOKED", "EXPIRED"):
            # Extract dataRange from consentDetail if present
            # Setu Sandbox structure: data.ConsentDetail.FIDataRange
            consent_detail = data.get("ConsentDetail", data.get("consentDetail", {}))
            data_range_raw = consent_detail.get("FIDataRange", consent_detail.get("fiDataRange", {}))
            data_range = None
            if data_range_raw and isinstance(data_range_raw, dict):
                try:
                    # Normalise keys to lowercase for Pydantic (handles "From"/"To" variants)
                    normalized = {
                        "from": data_range_raw.get("from", data_range_raw.get("From")),
                        "to": data_range_raw.get("to", data_range_raw.get("To")),
                    }
                    data_range = DateRange(**normalized)
                except Exception as exc:
                    logger.warning(
                        "consent_status_daterange_parse_error consent_id=%s error_type=%s latency=%.2fs",
                        consent_id,
                        type(exc).__name__,
                        time.time() - start,
                    )
                    data_range = None

            return ConsentStatusResponse(
                id=consent_id,
                status=status,
                url=data.get("url", ""),
                dataRange=data_range,
            )

        time.sleep(poll_interval)

    return ErrorResponse(
        error_code="POLL_EXHAUSTED",
        error_message=f"Consent {consent_id} did not reach terminal status after {max_polls} attempts.",
    )


# ---------------------------------------------------------------------------
# Data Session Flow
# ---------------------------------------------------------------------------

def create_data_session(
    consent_id: str,
    data_range: DateRange | None = None,
) -> DataSessionResponse | ErrorResponse:
    """Creates a data fetch session for an approved consent, returns session details or error."""
    if not consent_id or not consent_id.strip():
        return ErrorResponse(
            error_code="INVALID_INPUT",
            error_message="Consent ID cannot be empty.",
        )

    headers = _build_headers()
    if not headers:
        return ErrorResponse(
            error_code="AUTH_FAILED",
            error_message="Failed to obtain Setu access token.",
        )

    settings = get_settings()

    # Setu API requirement: Session request must be strictly within approved FIDataRange.
    # Because sandbox GET consent status omits dataRange, we pull from memory first.
    if not data_range:
        data_range = _consent_date_ranges.get(consent_id)
        
    if not data_range:
        now = datetime.now(timezone.utc)
        data_range = DateRange(
            **{
                "from": "2023-01-01T00:00:00Z",
                "to": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
        )

    # TODO: Implement JWS Detached Signature for headers before production go-live.
    # RBI ReBIT specifications strictly require cryptographic signing for production.
    # Sandbox may relax this requirement.

    session_body = DataSessionRequest(
        consentId=consent_id,
        dataRange=data_range,
        format="json",
    )
    # Setu V2 requirement: exact string match or within approved range. 
    # Ensure ISO-8601 with Z suffix and NO milliseconds to avoid rejection.
    session_json = session_body.model_dump_json(by_alias=True)
    
    logger.debug("create_session_request consent_id=%s body=%s", consent_id, session_json)

    url = f"{settings.setu_base_url}/v2/sessions"
    start = time.time()

    try:
        with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:
            response = client.post(
                url,
                content=session_json,
                headers=headers,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.TimeoutException:
        logger.error(
            "create_session_timeout consent_id=%s latency=%.2fs",
            consent_id, time.time() - start,
        )
        return ErrorResponse(
            error_code="TIMEOUT",
            error_message="Setu data session creation timed out.",
        )
    except httpx.HTTPStatusError as exc:
        logger.error(
            "create_session_error consent_id=%s status=%d body=%s latency=%.2fs",
            consent_id, exc.response.status_code, exc.response.text, time.time() - start,
        )
        return ErrorResponse(
            error_code=f"HTTP_{exc.response.status_code}",
            error_message="Setu data session creation failed.",
        )
    except Exception as exc:
        logger.error(
            "create_session_unexpected consent_id=%s error_type=%s latency=%.2fs",
            consent_id, type(exc).__name__, time.time() - start,
        )
        return ErrorResponse(
            error_code="UNEXPECTED_ERROR",
            error_message="An unexpected error occurred during session creation.",
        )

    session_id = data.get("id", "")
    if not session_id:
        logger.warning(
            "create_session_invalid_response consent_id=%s latency=%.2fs",
            consent_id, time.time() - start,
        )
        return ErrorResponse(
            error_code="INVALID_RESPONSE",
            error_message="Setu returned a session response with no ID.",
        )
    logger.info(
        "session_created session_id=%s consent_id=%s status=%s latency=%.2fs",
        session_id, consent_id, data.get("status"), time.time() - start,
    )

    return DataSessionResponse(
        id=session_id,
        consentId=data.get("consentId", consent_id),
        status=data.get("status", "PENDING"),
        format=data.get("format", "json"),
    )


def fetch_fi_data(
    session_id: str,
    poll_interval: int = 3,
    max_polls: int = 40,
) -> FIDataResponse | ErrorResponse:
    """Polls data session until FI data is ready — sandbox-only shortcut, production uses webhooks."""
    if not session_id or not session_id.strip():
        return ErrorResponse(
            error_code="INVALID_INPUT",
            error_message="Session ID cannot be empty.",
        )

    headers = _build_headers()
    if not headers:
        return ErrorResponse(
            error_code="AUTH_FAILED",
            error_message="Failed to obtain Setu access token.",
        )

    settings = get_settings()
    url = f"{settings.setu_base_url}/v2/sessions/{session_id}"

    for attempt in range(1, max_polls + 1):
        start = time.time()
        try:
            with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:
                response = client.get(url, headers=headers)
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException:
            logger.error(
                "fetch_fi_timeout session_id=%s attempt=%d latency=%.2fs",
                session_id, attempt, time.time() - start,
            )
            time.sleep(poll_interval)
            continue
        except httpx.HTTPStatusError as exc:
            logger.error(
                "fetch_fi_error session_id=%s status=%d attempt=%d",
                session_id, exc.response.status_code, attempt,
            )
            return ErrorResponse(
                error_code=f"HTTP_{exc.response.status_code}",
                error_message="Failed to fetch FI data.",
            )
        except Exception as exc:
            logger.error(
                "fetch_fi_unexpected session_id=%s error_type=%s latency=%.2fs",
                session_id, type(exc).__name__, time.time() - start,
            )
            return ErrorResponse(
                error_code="UNEXPECTED_ERROR",
                error_message="An unexpected error occurred while fetching FI data.",
            )

        status = data.get("status", "PENDING")

        logger.info(
            "fetch_fi_status session_id=%s status=%s attempt=%d latency=%.2fs",
            session_id, status, attempt, time.time() - start,
        )

        if status in ("COMPLETED", "PARTIAL", "FAILED"):
            fi_data = data.get("data", data.get("fips", []))
            # If we have data, return it even if session is marked as FAILED (partial success).
            if fi_data and isinstance(fi_data, list) and len(fi_data) > 0:
                logger.debug("fi_data_present status=%s session_id=%s", status, session_id)
                return FIDataResponse(
                    session_id=session_id,
                    status=status,
                    data=fi_data,
                )

            if status == "FAILED":
                return ErrorResponse(
                    error_code="SESSION_FAILED",
                    error_message=f"Data session {session_id} failed with no data returned.",
                )

            if status == "COMPLETED":
                return ErrorResponse(
                    error_code="EMPTY_DATA",
                    error_message=f"Session {session_id} completed but returned no FI data.",
                )
            
            if status == "PARTIAL":
                return ErrorResponse(
                    error_code="PARTIAL_EMPTY",
                    error_message=f"Session {session_id} is PARTIAL but returned no FI data.",
                )

        if status == "EXPIRED":
            return ErrorResponse(
                error_code="SESSION_EXPIRED",
                error_message=f"Data session {session_id} has expired.",
            )

        time.sleep(poll_interval)

    return ErrorResponse(
        error_code="POLL_EXHAUSTED",
        error_message=f"Session {session_id} did not complete after {max_polls} attempts.",
    )
