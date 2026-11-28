# CreditSense — Application Security Audit Report

**Application Target:** CreditSense (FastAPI + Setu Account Aggregator + XGBoost/SHAP)  
**Standard:** OWASP Top 10 (2021), OWASP API Security Top 10 (2023), RBI ReBIT Specifications, India DPDP Act  
**Audit Scope:** Full Application Surface (Scoring Pipeline, Report Retrieval, Consent Management, Webhooks, Configuration, Dependencies, Containers)  
**Date of Audit:** 2026-11-09  
**Audit Outcome:** 18 Verified Findings (1 Critical, 5 High, 10 Medium, 2 Low)

---

## Executive Summary

CreditSense is an automated thin-file credit underwriting engine designed to consume Financial Information Provider (FIP) statement data via the Reserve Bank of India (RBI) Account Aggregator (AA) framework. 

This comprehensive security audit evaluated the application against industry-standard application security guidelines. The assessment revealed **significant architectural and boundary security vulnerabilities**:
- **Broken Object-Level Authorization (BOLA):** Public scoring and reporting endpoints lack authentication and tenant ownership controls, permitting unauthorized parties to trigger scoring or retrieve sensitive borrower financial profiles.
- **Denial of Service (DoS):** Unbounded timeout loops and an unauthenticated 10MB sandbox endpoint expose worker threads and server CPU/memory to trivial exhaustion attacks.
- **Sensitive Data & Privacy Exposure:** Raw bank statements are persisted unencrypted in debug mode, and unauthenticated diagnostic routes expose in-memory calculations.
- **Regulatory Gaps:** Missing ReBIT JWS detached digital signatures (`x-jws-signature`) prevent production gateway compliance.

Conversely, strong defensive practices were observed in **constant-time webhook signature verification (`hmac.compare_digest`)**, **exemplary PII logging hygiene (phone number masking and secret redaction)**, and **comprehensive build-context exclusion (`.dockerignore`)**.

---

## Master Audit Findings Register

| Finding ID | Vulnerability / Security Control | Category | Severity | Status | OWASP / CWE Mapping |
| :---: | :--- | :--- | :---: | :---: | :--- |
| **F-01** | Broken Object-Level Authorization (BOLA) & Missing Route Auth | Access Control | **CRITICAL** | **CONFIRMED** | API1:2023 / API2:2023 / CWE-284 |
| **F-02** | Reflected XSS via Unescaped 404 HTML Error Handler | Injection | **MEDIUM** | **CONFIRMED** | A03:2021 / CWE-79 |
| **F-03** | Unbounded Timeout Parameter & Worker Thread Starvation (DoS) | Resource Exhaustion | **HIGH** | **CONFIRMED** | API4:2023 / CWE-400 |
| **F-04** | Path Traversal in PDF Report Download Endpoint | File I/O Boundary | **MEDIUM** | **CONFIRMED** | A01:2021 / CWE-22 |
| **F-05** | Template Auto-Escaping Bypass (`\| safe` filter on Plotly Chart) | Output Encoding | **LOW** | **CONFIRMED (Latent)** | A03:2021 / CWE-116 |
| **F-06** | Plaintext Storage of Raw Banking Statements in Debug Mode | Sensitive Data | **HIGH** | **CONFIRMED** | A02:2021 / CWE-312 |
| **F-07** | Unauthenticated Debug Endpoint with Logic Bypass & Crash Bug | Info Disclosure | **HIGH** | **CONFIRMED** | API3:2023 / CWE-200 / CWE-480 |
| **F-08** | Missing HTTP Security Headers & Clickjacking Risk | Transport Defense | **MEDIUM** | **CONFIRMED** | A05:2021 / CWE-1021 |
| **F-09** | Missing Webhook Replay Protection & Event Idempotency | Cryptography / Webhook | **MEDIUM** | **CONFIRMED** | API8:2023 / CWE-294 |
| **F-10** | Missing Input Validation & Permissive VUA Construction | Input Validation | **MEDIUM** | **CONFIRMED** | A04:2021 / CWE-20 |
| **F-11** | Absence of Upstream Token Invalidation on 401 (Auth Lifecycle) | Auth Lifecycle | **LOW** | **PARTIAL** | API2:2023 / CWE-384 |
| **F-12** | Missing RBI ReBIT JWS Detached Cryptographic Signing | Regulatory / ReBIT | **HIGH** | **CONFIRMED** | A02:2021 / CWE-347 |
| **F-13** | Unauthenticated 10MB Sandbox Endpoint (Asymmetric Compute DoS) | Resource Limits | **HIGH** | **CONFIRMED** | API4:2023 / CWE-770 |
| **F-14** | Low-Entropy Resource Identifier Generation (Predictable IDs) | ID Entropy / BOLA | **MEDIUM** | **CONFIRMED** | API1:2023 / CWE-330 |
| **F-15** | Unauthenticated Consent Status Probing & Approval URL Exposure | Info Exposure / BOLA | **MEDIUM** | **CONFIRMED** | API1:2023 / API3:2023 / CWE-200 |
| **F-16** | Insecure Secret Field Types (`str` vs `SecretStr`) & Fail-Open Boot | Secrets Management | **MEDIUM** | **CONFIRMED** | A05:2021 / CWE-522 |
| **F-17** | Completely Unpinned Floating Dependencies (0% Pinning) | Supply Chain | **MEDIUM** | **CONFIRMED** | A06:2021 / CWE-1104 |
| **F-18** | Container Runs as Unrestricted Root User (`UID 0`) with `sh -c` | Container Security | **MEDIUM** | **CONFIRMED** | A05:2021 / CWE-250 |

---

## Detailed Findings

---

### Finding F-01: Broken Object-Level Authorization (BOLA) & Missing Route Authentication
* **Severity:** **CRITICAL**
* **OWASP / CWE:** OWASP API1:2023 (BOLA), API2:2023 (Broken Authentication), CWE-284, CWE-285
* **Locations:**
  - `POST /score` (`app/main.py:135`)
  - `GET /score/{consent_id}/report` (`app/main.py:290`)
  - `GET /report/{consent_id}` (`app/main.py:309`)
* **Evidence:**
  - Route handlers declare zero authentication dependencies (`fastapi.Security`, `HTTPBearer`, API Keys).
  - Any caller providing a valid `consent_id` receives the complete financial assessment, credit score, risk band, bounce events, and PDF files.
* **Impact:** Unrestricted disclosure of private borrower financial profiles; violation of India's Digital Personal Data Protection (DPDP) Act.
* **Remediation:** Enforce API key or Bearer token authentication via FastAPI dependencies. Associate records in `_score_store` with tenant IDs and verify caller ownership before returning reports.

---

### Finding F-02: Reflected Cross-Site Scripting (XSS) via Unescaped 404 HTML Error Handler
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP A03:2021 (Injection), CWE-79, CAPEC-591
* **Locations:**
  - `app/main.py:312-323` in function `get_html_report`
* **Evidence:**
  - When `consent_id` is missing, the endpoint constructs an inline HTML string via Python f-string: `<p>...<code>{consent_id}</code></p>` and returns it as `HTMLResponse(status_code=404)`.
  - Testing confirmed that inputs containing `<script>` tags reflect unencoded in the browser DOM.
* **Impact:** Attackers can craft links executing arbitrary JavaScript in the victim's session, leading to token theft or phishing overlays.
* **Remediation:** Return standard JSON error structures (`_error_response("NOT_FOUND", ...)`), or pass the value through `html.escape()` or a Jinja2 template.

---

### Finding F-03: Unbounded Parameter Validation & Worker Thread Starvation (DoS)
* **Severity:** **HIGH**
* **OWASP / CWE:** OWASP API4:2023 (Unrestricted Resource Consumption), CWE-400, CWE-1284
* **Locations:**
  - Schema: `app/schemas.py:222-225` (`ScoreRequest.timeout_seconds`)
  - Execution loop: `app/main.py:178-187`
  - Polling loop: `app/consent.py:380-420` (`fetch_fi_data`)
* **Evidence:**
  - `timeout_seconds` is an unbounded `int`. Setting `timeout_seconds: 36000` causes `max_polls = 12000`, locking a worker thread in a 10-hour synchronous polling loop against Setu APIs.
* **Impact:** Concurrent high-timeout requests tie up all FastAPI worker threads, causing a full service outage for legitimate users.
* **Remediation:** Enforce strict boundary constraints in Pydantic (`timeout_seconds: int = Field(default=60, ge=5, le=120)`) and hard-clamp loop iterations in `main.py`.

---

### Finding F-04: Path Traversal in PDF Report Download Endpoint
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP A01:2021 (Broken Access Control), CWE-22
* **Locations:**
  - `app/main.py:290-303` in function `get_pdf_report`
* **Evidence:**
  - `report_path = Path("reports") / f"{consent_id}.pdf"`. Testing with `consent_id = "../dummy_outside"` proved `report_path.resolve()` climbed out of `reports/` and `os.path.exists()` returned `True`.
* **Impact:** Attackers can download arbitrary `.pdf` files from outside the `reports/` directory if accessible to the process.
* **Remediation:** Canonicalize the path and enforce containment:
  ```python
  base_dir = Path("reports").resolve()
  safe_path = (base_dir / f"{consent_id}.pdf").resolve()
  if not safe_path.is_relative_to(base_dir) or not safe_path.is_file():
      raise HTTPException(status_code=404)
  ```

---

### Finding F-05: Template Auto-Escaping Bypass (`| safe` filter) on Plotly Chart Container
* **Severity:** **LOW / INFORMATIONAL (Latent Risk)**
* **OWASP / CWE:** OWASP A03:2021 (Injection), CWE-116
* **Locations:**
  - Template: `templates/report_template.html:337`
  - Backend assembly: `app/main.py:334-366`
* **Evidence:**
  - `{{ shap_chart_html | safe }}` explicitly disables Jinja2 auto-escaping.
  - While currently unexploitable because feature labels are hardcoded in `model.py`, any future dynamic label incorporation will immediately introduce XSS.
* **Impact:** Latent vulnerability; breaks defense-in-depth at the presentation layer.
* **Remediation:** Decouple chart data from HTML. Pass `fig.to_json()` to the frontend and render client-side using standard Plotly.js DOM bindings without `| safe`.

---

### Finding F-06: Plaintext Storage of Raw Banking Statements in Debug Mode
* **Severity:** **HIGH**
* **OWASP / CWE:** OWASP A02:2021 (Cryptographic Failures / Sensitive Data Exposure), CWE-312, CWE-532
* **Locations:**
  - Toggle: `app/main.py:61-63`
  - File dump: `app/main.py:201-208`
* **Evidence:**
  - Setting `DEBUG_DUMP_SETU=true` triggers `json.dump(fi_dict, f, indent=2)`, creating `setu_raw_{consent_id}.json` files on the local filesystem.
  - Testing confirmed PAN numbers, bank account numbers, and complete salary transactions were written in unencrypted plaintext with standard OS read permissions.
* **Impact:** Persistent, unencrypted customer financial data on disk; violation of DPDP storage limitation rules; risk of PII leakage into git or container backups.
* **Remediation:** Remove filesystem dumping entirely. Process all data in volatile memory only. If diagnostics are needed in development, sanitize/mask PII before writing.

---

### Finding F-07: Unauthenticated Sensitive Debug Endpoint with Logic Bypass & Crash Bug
* **Severity:** **HIGH**
* **OWASP / CWE:** OWASP API3:2023 (Excessive Data Exposure), OWASP A05:2021 (Security Misconfiguration), CWE-200, CWE-480, CWE-396
* **Locations:**
  - `app/main.py:748-758` in function `debug_score_store`
* **Evidence:**
  - Gated by `if not settings.debug and settings.environment != "development": raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, ...)`.
  - Testing proved that when `DEBUG=True` in production, the condition evaluates to `False`, bypassing the 404 gate and exposing raw memory.
  - Testing proved that when `DEBUG=False`, calling the route raises `NameError: name 'status' is not defined`, crashing with HTTP 500.
* **Impact:** Complete exposure of internal calculation states, raw feature vectors, and credit scores; unhandled server crashes leaking internal traces.
* **Remediation:** Remove the endpoint from production builds, or correct the gating logic (`if settings.environment == "production" or not settings.debug: raise HTTPException(404)`) and import `status` from `fastapi`.

---

### Finding F-08: Missing HTTP Security Headers & Cross-Origin Clickjacking Exposure
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP A05:2021 (Security Misconfiguration), CWE-1021, CWE-693
* **Locations:**
  - `app/main.py:55-60`
  - `templates/report_template.html:1-30`
* **Evidence:**
  - FastAPI is initialized without security middleware. Inspection confirmed zero occurrences of `X-Frame-Options`, `Content-Security-Policy`, or `X-Content-Type-Options`.
* **Impact:** Malicious third-party websites can embed borrower credit reports inside transparent `<iframe>` layers to execute Clickjacking attacks.
* **Remediation:** Add global HTTP middleware setting `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Content-Security-Policy: frame-ancestors 'none'`.

---

### Finding F-09: Missing Webhook Replay Protection & Event Idempotency
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP API8:2023 (Security Misconfiguration), CWE-294, CWE-924
* **Locations:**
  - Endpoint: `app/main.py:697-742` (`POST /notifications`)
  - Schema: `app/schemas.py:264-274` (`WebhookPayload`)
* **Evidence:**
  - Verification validates HMAC signatures, but completely ignores `payload.timestamp`.
  - Testing proved that a 3-year-old webhook with a valid signature was accepted with HTTP 200, and immediately replaying the identical message succeeded a second time.
* **Impact:** Attackers intercepting valid webhook signatures can replay them indefinitely to re-trigger downstream scoring jobs, skew analytics, or disrupt consent state machines.
* **Remediation:** Parse `payload.timestamp` and reject requests older than 300 seconds. Maintain a cache (Redis/database) of processed event IDs to enforce idempotency.

---

### Finding F-10: Missing Input Validation & Permissive VUA Construction on Consent Initiation
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP A04:2021 (Insecure Design), OWASP API8:2023, CWE-20, CWE-1287
* **Locations:**
  - Schema: `app/schemas.py:201-205` (`InitiateRequest.mobile`)
  - Logic: `app/consent.py:121-147` (`create_consent_request`)
* **Evidence:**
  - `InitiateRequest.mobile` lacks regex and length limits.
  - Testing confirmed inputs like `'123'`, `'not-a-number'`, and `'admin@bank\r\nX-Injected: true'` pass schema validation and generate malformed VUAs (`'not-a-number@onemoney'`).
* **Impact:** Allows attackers to flood `/consent/initiate`, generating upstream gateway errors and exhausting prepaid SMS OTP quotas.
* **Remediation:** Enforce Indian mobile regex validation in Pydantic: `mobile: str = Field(..., pattern=r"^[6-9]\d{9}$", min_length=10, max_length=10)`.

---

### Finding F-11: Absence of Upstream Token Invalidation on 401 (Auth Lifecycle Defect)
* **Severity:** **LOW / OPERATIONAL RESILIENCE**
* **OWASP / CWE:** OWASP API2:2023 (Broken Authentication), CWE-384, CWE-755
* **Locations:**
  - Cache: `app/consent.py:27-46` (`get_access_token`)
  - Error handlers: `app/consent.py:181-190`, `L268-L276`
* **Evidence:**
  - `_cached_token` is reused until `_token_expires_at - 60`. If Setu revokes the token early, receiving an HTTP 401 does not clear the local cache, causing all subsequent calls to fail for up to 30 minutes.
* **Positive Note:** Logging hygiene is exemplary: mobile numbers are masked to the last 4 digits (`mobile[-4:]`), secrets are excluded from log strings, and failed webhook bodies are not logged.
* **Remediation:** Add a token invalidation hook that clears `_cached_token = None` upon receiving an unexpected 401 from Setu.

---

### Finding F-12: Missing RBI ReBIT JWS Detached Cryptographic Signing (`x-jws-signature`)
* **Severity:** **HIGH (Production Go-Live Blocker)**
* **OWASP / Regulatory:** ReBIT FIU Technical Specifications (RFC 7515), OWASP A02:2021, CWE-347
* **Locations:**
  - Header builder: `app/consent.py:103-115` (`_build_headers`)
  - Postponement comments: `app/consent.py:50`, `L141`, `L370`
* **Evidence:**
  - `_build_headers` completely omits the mandatory `x-jws-signature` header.
  - Three inline comments confirm that cryptographic asymmetric signing was deferred during sandbox prototyping.
* **Impact:** Live production Setu gateways and bank FIPs enforce RFC 7515 detached JWS signatures and will reject all unsigned outbound traffic with HTTP 401/400.
* **Remediation:** Implement an asymmetric JWS signing service using `cryptography` or `authlib`, signing outbound payloads with the Sahamati-registered private key.

---

### Finding F-13: Unauthenticated Heavy Compute Endpoint with Excessive Payload Cap (DoS)
* **Severity:** **HIGH**
* **OWASP / CWE:** OWASP API4:2023 (Unrestricted Resource Consumption), OWASP A05:2021, CWE-400, CWE-770
* **Locations:**
  - Route: `app/main.py:533-546` (`POST /sandbox/score`)
  - Execution: `app/main.py:559-685`
* **Evidence:**
  - Accepts raw JSON payloads up to 10MB without authentication or rate limiting, synchronously running feature extraction, dual XGBoost models, SHAP explanations, and PDF disk writes.
* **Impact:** Trivial Denial of Service via asymmetric workload: concurrent 5–10MB requests peg server CPU at 100%, flood disk storage with PDFs, and exhaust RAM via `_score_store`.
* **Remediation:** Lower `MAX_PAYLOAD_BYTES` to 1MB or 2MB; enforce IP rate limiting (e.g. 5 req/min); add TTL expiration to `_score_store`; gate behind non-production checks.

---

### Finding F-14: Insecure Low-Entropy Resource Identifier Generation (Predictable IDs)
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP API1:2023 (BOLA), OWASP A02:2021, CWE-330, CWE-340
* **Locations:**
  - Route: `app/main.py:441-466` (`POST /demo/score`)
* **Evidence:**
  - `consent_id = f"DEMO-{profile_name.upper()}-{random.randint(100, 999)}"`.
  - Keyspace is capped at exactly 900 values using a non-cryptographic PRNG.
  - Existing files in `reports/` confirm this predictable pattern (`DEMO-STABLE-174.pdf`).
* **Impact:** Attackers can scrape all generated demo reports and PDFs within seconds; concurrent runs frequently collide and overwrite data.
* **Remediation:** Generate high-entropy UUIDv4 identifiers (`uuid.uuid4()`) and disable demo endpoints in production.

---

### Finding F-15: Unauthenticated Consent Status Probing & Approval URL Exposure
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP API1:2023 (BOLA), API3:2023, CWE-284, CWE-200
* **Locations:**
  - Route: `app/main.py:111-129` (`GET /consent/status/{consent_id}`)
  - Schema: `app/schemas.py:81-92` (`ConsentStatusResponse`)
* **Evidence:**
  - Requires no authentication or tenant ownership check.
  - Testing confirmed that querying pending consent IDs discloses the borrower's private Setu approval webview URL (`url`) and approved date range (`dataRange`).
* **Impact:** Enables third parties to intercept approval links, track borrower loan statuses, and detect when consents become `ACTIVE` to launch unauthorized scoring calls.
* **Remediation:** Enforce tenant authentication and ownership checks; strip sensitive approval URLs from status polling responses.

---

### Finding F-16: Insecure Secret Field Types (`str` vs `SecretStr`) & Fail-Open Boot
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP A05:2021 (Security Misconfiguration), CWE-522, CWE-532
* **Locations:**
  - Settings class: `app/config.py:12-39`
  - Boot check: `app/config.py:56-63`
* **Evidence:**
  - Credentials (`setu_client_secret`, `setu_webhook_secret`) are typed as plain `str`. Testing confirmed `repr(settings)` outputs cleartext secrets into strings.
  - Setting `SETU_WEBHOOK_SECRET=""` logs a warning but allows the service to boot, enabling webhook forgery with empty keys.
* **Positive Note:** `.gitignore` correctly ignores `.env`.
* **Remediation:** Use Pydantic `SecretStr` for all credentials; enforce fail-closed startup validation raising a fatal error if secrets are empty.

---

### Finding F-17: Completely Unpinned Floating Dependencies (0% Pinning)
* **Severity:** **MEDIUM**
* **OWASP / CWE:** OWASP A06:2021 (Vulnerable and Outdated Components), CWE-1104, CWE-829
* **Locations:**
  - Manifest: `requirements.txt:1-27`
* **Evidence:**
  - 100% of declared packages (16 of 16) specify loose `>=` version constraints. Zero lockfiles exist.
* **Impact:** Non-deterministic builds across staging and production; vulnerability to supply-chain attacks or unexpected breaking changes from upstream libraries.
* **Remediation:** Generate a pinned lockfile (`pip-compile --generate-hashes`) and pin exact versions in `requirements.txt`.

---

### Finding F-18: Container Runs as Unrestricted Root User (`UID 0`) with `sh -c`
* **Severity:** **MEDIUM**
* **OWASP / CIS:** CIS Docker Benchmark 4.1, OWASP A05:2021, CWE-250
* **Locations:**
  - Manifests: `Dockerfile.api:1-24`, `Dockerfile:1-23`
* **Evidence:**
  - Zero `USER` instructions exist in the container files, running all processes as `root`.
  - Uses `CMD sh -c "..."`, which traps PID 1 in the shell and prevents clean `SIGTERM` signal propagation.
* **Positive Note:** `.dockerignore` properly excludes `.env`, secrets, `.git`, and large data files.
* **Remediation:** Add an unprivileged user (`RUN useradd -u 10001 appuser ... USER appuser`) and use exec-form `CMD ["uvicorn", ...]`.
