# CreditSense — Threat Model & Security Architecture

**Application Target:** CreditSense (FastAPI + RBI Account Aggregator + XGBoost/SHAP)  
**Standard:** Microsoft STRIDE Threat Modeling Framework  
**Scope:** Consent Lifecycle, Scoring Engine, Report Store, Webhook Processing, and Storage Boundaries  
**Date:** 2026-11-09  

---

## 1. System Data Flow Diagram (DFD) & Trust Boundaries

The system processes sensitive banking statements, borrower PII, and credit decisions across three primary trust boundaries.

```mermaid
flowchart TD
    subgraph UntrustedZone["Untrusted Network (Public Internet)"]
        Client["Client / Borrower / Attacker Browser"]
    end

    TB1["== Trust Boundary 1: API Boundary =="]

    subgraph AppBoundary["CreditSense Application Boundary (FastAPI Runtime)"]
        Router["FastAPI Ingress Router (main.py)"]
        ConsentClient["Setu Client Module (consent.py)"]
        Pipeline["ML & Feature Pipeline (cleaner -> features -> model -> report)"]
    end

    TB2["== Trust Boundary 2: External Financial Network =="]

    subgraph SetuNetwork["Third-Party Financial Network"]
        SetuAA["Setu Account Aggregator Gateway (fiu-sandbox.setu.co)"]
        FIP["Bank Financial Information Providers (FIPs)"]
    end

    TB3["== Trust Boundary 3: Host & Storage Boundary =="]

    subgraph StorageLayer["Data & Persistence Layer"]
        ScoreStore[("In-Memory Score Store (_score_store)")]
        DiskPDF[("Disk Storage (reports/*.pdf)")]
        DiskDump[("Disk Storage (setu_raw_*.json)")]
        ModelFiles[("Model Artifacts (model_*.ubj)")]
    end

    %% Client Interactions
    Client -->|1. POST /score, GET /report/{id}| TB1
    TB1 --> Router

    %% Setu AA Integration
    Router -->|2. Check Consent & Fetch FI Data| ConsentClient
    ConsentClient -->|3. Outbound HTTPS + Bearer Token| TB2
    TB2 --> SetuAA
    SetuAA <-->|4. Fetch Statements| FIP
    SetuAA -->|5. POST /notifications (Webhook)| TB1
    TB1 --> Router

    %% Internal Processing
    Router -->|6. Raw JSON Statement Data| Pipeline
    Pipeline -->|7. Load XGBoost Weights| ModelFiles
    Pipeline -->|8. Store Score & Financial Intelligence| ScoreStore
    Pipeline -->|9. Write PDF Audit Artifact| TB3
    TB3 --> DiskPDF
    Router -.->|10. Debug Raw Dump (if enabled)| TB3
    TB3 -.-> DiskDump

    %% Report Retrieval
    Router -->|11. Direct ID Lookup| ScoreStore
    Router -->|12. HTML Render / FileResponse| TB1
    TB1 --> Client
```

### Trust Boundary Definitions

| Boundary | Interface / Crossing | Description & Threats |
| :--- | :--- | :--- |
| **Trust Boundary 1 (TB1)** | Internet $\rightarrow$ FastAPI Router | Unauthenticated incoming HTTP requests, webhooks, and browser interactions. Prone to Spoofing, Injection, BOLA, DoS, and Clickjacking. |
| **Trust Boundary 2 (TB2)** | CreditSense $\rightarrow$ Setu AA Gateway | Outbound financial data requests and inbound asynchronous status updates. Prone to MitM, Webhook Replay, and Regulatory Non-Compliance (ReBIT JWS). |
| **Trust Boundary 3 (TB3)** | Application Process $\rightarrow$ Filesystem / RAM | Data held in process memory and written to host disk. Prone to Plaintext PII Exposure, Path Traversal, and Container Privilege Escalation. |

---

## 2. STRIDE Threat Analysis by Flow

### Flow A: Report Scoring & Pipeline Execution (`POST /score`, `POST /sandbox/score`, `POST /demo/score`)
*Data Path: Client $\rightarrow$ API $\rightarrow$ Setu AA $\rightarrow$ Feature Engineering $\rightarrow$ Model Inference $\rightarrow$ Score Store*

| STRIDE | Threat Description | Existing Control | Security Gap | Evidence (F-ID / Bug) |
| :---: | :--- | :--- | :--- | :---: |
| **S** | Attacker initiates scoring runs for arbitrary borrower consents | `check_consent_status()` verifies status is `ACTIVE` before pulling statement | No authentication or caller identity check exists on `/score` | **F-01** (BOLA / Missing Auth) |
| **T** | Attacker tampers with request date ranges or timeout values | Pydantic types `DateRange` and `ScoreRequest` | `timeout_seconds` is unbounded (`int`), allowing malicious polling loop inflation | **F-03** (Unbounded DoS) |
| **R** | Borrower denies their account data was fetched or scored | Setu AA framework logs user approval | CreditSense logs no audit trail linking the scoring trigger to an authenticated tenant | **F-01** (No Tenant Context) |
| **I** | Plaintext financial statements saved permanently on host disk | `DEBUG_DUMP_SETU` defaults to `False` | When toggled, writes unencrypted PAN, account numbers, and salaries to `.json` files | **F-06** (Plaintext Storage) |
| **D** | Attacker floods heavy compute endpoint with large payloads | 10MB payload cap in `/sandbox/score` | 10MB JSON without authentication causes CPU exhaustion (XGBoost + SHAP) and RAM bloat | **F-13** (Sandbox Compute DoS) |
| **E** | Application process compromised via vulnerability during inference | Runs in Linux container isolation | Container runs as root (`UID 0`), allowing full container filesystem compromise | **F-18** (Container Root User) |

---

### Flow B: Report Retrieval & Visualization (`GET /report/{id}`, `GET /score/{id}/report`, `GET /debug/{id}`)
*Data Path: Client Browser $\leftrightarrow$ In-Memory Store $\leftrightarrow$ Disk Filesystem*

| STRIDE | Threat Description | Existing Control | Security Gap | Evidence (F-ID / Bug) |
| :---: | :--- | :--- | :--- | :---: |
| **S** | Unauthorized entity queries and reads a borrower's credit assessment | 404 returned if `consent_id` is missing | Any caller presenting a valid or guessed ID receives the full report | **F-01** (BOLA) |
| **T** | Predictable demo IDs allow overwriting or tampering with active records | Pre-canned profiles mapped to local files | `random.randint(100, 999)` creates low entropy (900 values), causing collisions | **F-14** (Predictable Identifiers) |
| **R** | User denies viewing or accessing another borrower's assessment | Server emits standard HTTP access logs | No user identity is recorded; access cannot be attributed to specific actors | **F-01** (Missing Auth) |
| **I** | Reflected script injection via unescaped 404 handler | Jinja2 auto-escaping on main report | 404 handler interpolates `consent_id` into raw HTML f-string without escaping | **F-02** (Reflected XSS) |
| **I** | Path traversal permits downloading arbitrary `.pdf` files from disk | Filename appended with `.pdf` | `Path("reports") / f"{id}.pdf"` fails to verify `.is_relative_to(base_dir)` | **F-04** (Path Traversal) |
| **I** | Diagnostic endpoint leaks raw feature vectors and internal weights | Gated behind `if not debug and env != development` | Flawed `and` logic allows access in production if `DEBUG=True`; crashes on `NameError` | **F-07** (Debug Leak & Crash) |
| **D** | External malicious site overlays transparent frame to hijack clicks | None | Missing `X-Frame-Options` and `Content-Security-Policy: frame-ancestors` | **F-08** (Clickjacking) |
| **E** | Malicious injection into Plotly chart template bypasses escaping | Feature keys are currently hardcoded | `{{ shap_chart_html \| safe }}` permanently disables Jinja2 escaping defense | **F-05** (Latent XSS Filter) |

---

### Flow C: Consent Management & Webhooks (`POST /consent/initiate`, `POST /notifications`, `GET /consent/status/{id}`)
*Data Path: Client $\leftrightarrow$ FastAPI Gateway $\leftrightarrow$ Setu Account Aggregator Gateway*

| STRIDE | Threat Description | Existing Control | Security Gap | Evidence (F-ID / Bug) |
| :---: | :--- | :--- | :--- | :---: |
| **S** | Attacker sends forged webhook notifications claiming consent is active | HMAC-SHA256 signature verified with `hmac.compare_digest` | Empty `setu_webhook_secret` allows forgery using empty hash key `b""` | **F-16** (Fail-Open Secret) |
| **T** | Malformed phone numbers or injected VUA handles dispatched upstream | `not mobile or not mobile.strip()` | No regex or length limits; creates VUAs like `'not-a-number@onemoney'` | **F-10** (Permissive Input) |
| **R** | Outbound inter-bank data requests rejected due to lack of non-repudiation | Bearer token authorization | Missing RBI ReBIT `x-jws-signature` detached asymmetric digital signatures | **F-12** (Missing ReBIT JWS) |
| **I** | Third party observes borrower consent lifecycle and steals approval URL | None | `GET /consent/status/{id}` returns Setu approval URL to unauthenticated callers | **F-15** (Consent Probing) |
| **D** | Intercepted webhook replayed to trigger duplicate downstream processing | HMAC signature check passes | Server does not verify `payload.timestamp` freshness or enforce event idempotency | **F-09** (Webhook Replay) |
| **E** | Token revocation causes persistent denial of all consent operations | Local token expiration cache (`_token_expires_at - 60`) | Receiving HTTP 401 from Setu does not invalidate `_cached_token` | **F-11** (Token Lifecycle) |

---

## 3. Untested Architectural Threats (Documented as Potential Bugs)

The following threats were identified during architectural review but could not be safely verified via dynamic local simulation:

| Bug ID | Threat Description | Target Component | Potential Impact | Recommended Investigation |
| :---: | :--- | :--- | :--- | :--- |
| **BUG-01** | **ML Model Artifact Poisoning / Deserialization** | `app/model.py` (`model_*.ubj`) | If an unauthorized actor alters the `.ubj` files on disk, XGBoost loads them without SHA-256 integrity verification, biasing credit underwriting. | Implement startup SHA-256 hash checking against a hardcoded manifest. |
| **BUG-02** | **Upstream MitM / Cipher Downgrade against Setu** | `app/consent.py` (`httpx.Client`) | System relies on system CA certificates without SSL certificate pinning. High-value financial data sessions could be subject to corporate proxy interception. | Evaluate certificate pinning or custom CA bundles for production FIU links. |
| **BUG-03** | **Event Loop Blocking via Synchronous HTTP in Async Routes** | `app/main.py` (`POST /sandbox/score`) | Route declared as `async def`, but invokes synchronous ML/PDF functions, potentially stalling Uvicorn's asyncio event loop under high load. | Offload CPU-heavy pipeline calls to `run_in_threadpool` or Celery task workers. |
| **BUG-04** | **Transitive Dependency Supply-Chain Ingestion** | `requirements.txt` | Unpinned dependencies (`>=`) may automatically pull compromised or breaking transitive packages during container builds. | Generate cryptographically locked dependencies with `pip-compile --generate-hashes`. |
