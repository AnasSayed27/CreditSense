# CreditSense — Production-Readiness Engineering Audit Log

**Classification Target:** Functional → MVP-quality → Production-Ready → High-Scale/Critical-Ready  
**Lead Auditor:** Principal Software Architect, Staff DevSecOps & Security Engineer  
**Date of Discovery:** 2026-08-21  
**Operating Standard:** Production-Grade Product Engineering Standard (Inspect → Understand → Verify → Report → Prioritize → Fix → Verify)

---

## Audit Progress Tracker

| Audit Phase | Status | Findings Recorded | Critical Blockers | Date Completed |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 0 — Application Discovery & System Map** | **COMPLETED** | System mapped, 8 unknowns identified | 0 (Discovery only) | 2026-08-21 |
| **Phase 1 — Requirements & Functional Correctness** | **COMPLETED** | 9 findings (2 High, 5 Medium, 2 Low) | 2 (Concurrency, Score Floor) | 2026-08-21 |
| **Phase 2 — Architecture & Design** | **COMPLETED** | 6 findings (2 High, 3 Medium, 1 Low) | 2 (Event Loop Blocking, Statelessness) | 2026-08-21 |
| **Phase 3 — Database & Data Integrity** | **COMPLETED** | 5 findings (1 Critical, 2 High, 2 Medium) | 3 (No DB, RBI Audit Retention, DPDP Purge) | 2026-08-21 |
| **Phase 4 — API & Boundary Security** | **COMPLETED** | 6 findings (1 Critical, 2 High, 3 Medium) | 3 (BOLA/No Auth, Open Debug, Rate Limiting) | 2026-08-21 |
| **Phase 5 — Security Audit (OWASP / ReBIT)** | **COMPLETED** | 5 findings (2 High, 3 Medium) | 2 (ReBIT JWS Signing, Raw Data Dumps) | 2026-08-21 |
| **Phase 6 — Dependencies, Secrets & Supply Chain** | **COMPLETED** | 5 findings (2 High, 2 Medium, 1 Low) | 2 (Missing .dockerignore, Unpinned Deps) | 2026-08-21 |
| **Phase 7 — Code Quality & Maintainability** | **COMPLETED** | 5 findings (1 High, 3 Medium, 1 Low) | 1 (Pipeline Duplication) | 2026-08-21 |
| **Phase 8 — Testing Audit & Mutation Coverage** | **COMPLETED** | 5 findings (2 High, 2 Medium, 1 Low) | 2 (Scripted Tests Masking Fails, Zero Concurrency Tests) | 2026-08-21 |
| **Phase 9 — CI/CD & Release Safety** | **COMPLETED** | 5 findings (2 High, 2 Medium, 1 Low) | 2 (No CI/CD, No Deployment/Rollback Automation) | 2026-08-21 |
| **Phase 10 — Reliability & Failure Handling** | **COMPLETED** | 4 findings (2 High, 2 Medium) | 2 (Threadpool Starvation, Missing Health Probes) | 2026-08-21 |
| **Phase 11 — Observability & Operations (SRE)** | **COMPLETED** | 5 findings (2 High, 2 Medium, 1 Low) | 2 (No Request IDs, Zero Metrics Instrumentation) | 2026-08-21 |
| **Phase 12 — Performance & Scalability** | **COMPLETED** | 4 findings (2 High, 2 Medium) | 2 (Quadratic Reversal Loop, Redundant Double SHAP) | 2026-08-21 |
| **Phase 13 — Backup, Recovery & Disaster Readiness** | **COMPLETED** | 4 findings (1 Critical, 1 High, 2 Medium) | 2 (Infinite RPO/RTO, Ephemeral PDF Loss) | 2026-08-21 |
| **Phase 14 — Documentation, Privacy & DPDP/UX** | **COMPLETED** | 4 findings (2 High, 1 Medium, 1 Low) | 2 (Missing DPDP Rights, Missing README.md) | 2026-08-21 |
| **Phase 15 — Final Production Scorecard & Roadmap**| **COMPLETED** | 72 total findings synthesized, 10 blockers ranked | 10 Primary Blockers | 2026-08-21 |

---

# PHASE 0 — APPLICATION DISCOVERY & SYSTEM MAP

## 1. Executive Overview

**CreditSense** is a B2B thin-file credit underwriting engine tailored for the Indian financial ecosystem. It consumes Financial Information Provider (FIP-2) statement data via the Reserve Bank of India (RBI) Account Aggregator (AA) framework (facilitated through Setu FIU APIs), extracts a canonical 20-dimensional behavioral feature vector, executes ML inference across a dual-model XGBoost ensemble (Model A: CIBIL loan historical data; Model B: Synthetic behavioral bank statements), generates explainable SHAP rationales, computes DPDP-compliant financial enrichment signals (EMI burden, bounce timeline, income consistency), and outputs structured API payloads, standalone HTML reports, and ReportLab PDF audit artifacts.

---

## 2. Technology Stack & Runtime Environment

| Category | Technology | Version Constraint / Detected | Location / Config |
| :--- | :--- | :--- | :--- |
| **Runtime Language** | Python | `>=3.11` (Docker: `3.11-slim`, Host: `3.12.3`) | `Dockerfile`, `Dockerfile.api` |
| **Web / API Framework** | FastAPI / Uvicorn | `fastapi>=0.115.0`, `uvicorn>=0.34.0` | `app/main.py` |
| **Data Validation / Schema** | Pydantic V2 & Settings | `pydantic>=2.10.0`, `pydantic-settings>=2.7.0` | `app/schemas.py`, `app/config.py` |
| **HTTP Client** | HTTPX | `httpx>=0.28.0` (Sync Client with 30s timeouts) | `app/consent.py` |
| **Machine Learning** | XGBoost, SHAP, Scikit-Learn | `xgboost>=2.1.0`, `shap>=0.46.0`, `scikit-learn>=1.4.0` | `app/model.py`, `train_on_cibil_v2.py` |
| **Scientific / Data** | NumPy, Pandas, Openpyxl | `numpy>=1.26.0`, `pandas>=2.2.0`, `openpyxl>=3.1.0` | `app/features.py`, `app/cleaner.py` |
| **PDF Generation** | ReportLab | `reportlab>=4.1.0` | `app/report.py` |
| **Visualization & Templating** | Plotly, Jinja2 | `plotly>=5.20.0`, `jinja2>=3.1.0` | `templates/report_template.html` |
| **Demo User Interface** | Streamlit | `streamlit>=1.32.0` | `demo.py` |
| **Containerization** | Docker | Linux Debian slim | `Dockerfile`, `Dockerfile.api` |

---

## 3. Repository Architecture & Component Boundaries

```
CreditSense/
├── .env                       # Environment secrets (Setu credentials, Webhook secret)
├── .gitignore                  # Git exclusions (.env, data/, reports/, models, venv)
├── Dockerfile                  # Container definition for Streamlit Demo (Port 8080)
├── Dockerfile.api              # Container definition for FastAPI API Service (Port 8080)
├── requirements.txt            # Python dependencies
├── model_cibil.ubj             # Serialized XGBoost Model A (13 features, CIBIL dataset)
├── model_synthetic.ubj         # Serialized XGBoost Model B (20 features, Synthetic archetypes)
├── mock_setu_data.json         # Mock Setu FI raw payload for testing
├── cibil_to_feature_vectors.py # Data engineering ETL: CIBIL Excel -> JSON feature vectors
├── train_on_cibil_v2.py        # ML training script: Dual-model training & validation
├── validate_and_freeze.py      # Release verification script (checks archetypes & models)
├── demo.py                     # Standalone Streamlit interactive UI dashboard
├── app/                        # Core Backend Application Package
│   ├── __init__.py             # Package declaration
│   ├── config.py               # Pydantic BaseSettings singleton (reads .env)
│   ├── schemas.py              # Pydantic domain models & DTOs
│   ├── consent.py              # Setu AA API client abstraction (Auth, Consents, Sessions, FI Data)
│   ├── cleaner.py              # JSON parsing, deduplication, bounce & reversal detection
│   ├── features.py             # 20-dimensional feature engineering engine
│   ├── model.py                # Dual XGBoost runtime inference, dynamic blending, SHAP explainer
│   ├── enrichment.py           # Financial secondary insights (Income, EMI, Bounces, Freshness)
│   ├── report.py               # ReportLab PDF report generation (binary bytes + disk write)
│   └── main.py                 # FastAPI routing, middleware, error handling, webhooks
├── templates/
│   └── report_template.html    # Jinja2 HTML report template with Plotly charts
├── static/
│   └── reports/                # Static assets directory
├── raw_test/                   # Archetype test fixtures
│   ├── stable_income_strict.json
│   ├── gig_worker_strict.json
│   └── high_risk_strict.json
├── data/                       # Training data (ignored by git)
│   ├── indian_cibil.xlsx       # Raw Excel credit bureau dataset (13.2 MB)
│   └── training_vectors.json   # Processed training feature vectors (40.2 MB)
├── reports/                    # Generated PDF audit reports output directory
└── tests/                      # Test scripts
    ├── test_api.py             # API integration test script
    ├── test_cleaner_features.py# Cleaner and feature extraction test script
    ├── test_consent_flow.py    # Live Setu AA sandbox end-to-end consent test
    ├── test_edge_cases.py      # Edge case validation suite (zero vectors, empty data)
    ├── test_enrichment.py      # Enrichment module test script
    └── test_model.py           # Model scoring and SHAP explainability verification
```

---

## 4. System Map & Endpoints Inventory

```mermaid
flowchart TD
    subgraph Clients["Clients & Consumers"]
        Lender["Lender / Underwriter"]
        Borrower["Borrower / End User"]
        SetuWebhook["Setu AA Webhook Dispatcher"]
    end

    subgraph Boundaries["FastAPI Service (app/main.py)"]
        direction TB
        E1["POST /consent/initiate"]
        E2["GET /consent/status/{id}"]
        E3["POST /score"]
        E4["GET /score/{id}/report"]
        E5["GET /report/{id}"]
        E6["POST /demo/score"]
        E7["POST /sandbox/score"]
        E8["POST /notifications"]
        E9["GET /debug/{id}"]
    end

    subgraph Pipeline["Processing Pipeline"]
        Cleaner["app/cleaner.py<br/>(Clean & Deduplicate)"]
        Features["app/features.py<br/>(20-D Feature Vector)"]
        Model["app/model.py<br/>(Dual XGBoost + SHAP)"]
        Enrichment["app/enrichment.py<br/>(EMI, Bounces, Provenance)"]
        ReportGen["app/report.py<br/>(ReportLab PDF)"]
    end

    subgraph External["External Services"]
        SetuAuth["Setu Org Service<br/>(/v1/users/login)"]
        SetuAA["Setu AA Gateway<br/>(/v2/consents, /v2/sessions)"]
        CDN["Plotly JS CDN"]
    end

    subgraph Storage["State & Storage"]
        MemScore["RAM: _score_store"]
        MemRange["RAM: _consent_date_ranges"]
        FS_PDF["Disk: ./reports/*.pdf"]
        FS_Model["Disk: model_*.ubj"]
    end

    Borrower -->|Consents| E1
    E1 -->|Create Consent| SetuAA
    E1 -.->|Obtain Token| SetuAuth
    Lender -->|Poll Status| E2
    E2 -->|Check Status| SetuAA
    SetuWebhook -->|HMAC Webhook| E8
    
    Lender -->|Score Request| E3
    E3 -->|Fetch Statement| SetuAA
    E3 --> Cleaner --> Features --> Model --> Enrichment --> ReportGen
    ReportGen --> FS_PDF
    E3 --> MemScore
    
    Lender -->|Download PDF| E4
    E4 --> FS_PDF
    Lender -->|View HTML Report| E5
    E5 --> MemScore
    E5 -.-> CDN
    
    Lender -->|Test Payload| E7
    E7 --> Cleaner
```

### Endpoints Inventory

| Method | Endpoint | Purpose | Authentication / AuthZ | Output Type |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/consent/initiate` | Initiates Account Aggregator consent on Setu | None (Open) | JSON (`InitiateResponse`) |
| `GET` | `/consent/status/{consent_id}` | Polls Setu for consent approval status | None (Open) | JSON (`ConsentStatusResponse`) |
| `POST` | `/score` | Full synchronous pipeline: Fetch FI -> Clean -> Feature -> Score -> PDF | None (Open) | JSON (`ScoreResponse`) |
| `GET` | `/score/{consent_id}/report` | Streams generated PDF report file | None (Open) | Binary `application/pdf` |
| `GET` | `/report/{consent_id}` | Renders client-facing HTML report with Plotly charts | None (Open) | HTML `text/html` |
| `POST` | `/demo/score` | Bypasses Setu, scores predefined static archetypes | None (Open) | JSON (`ScoreResponse`) |
| `POST` | `/sandbox/score` | Accepts arbitrary raw Setu FIP-2 JSON (up to 10MB) for scoring | None (Open) | JSON (`ScoreResponse`) |
| `POST` | `/notifications` | Setu AA webhook receiver | HMAC-SHA256 (`x-setu-signature`) | JSON (`{"status": "ok"}`) |
| `GET` | `/debug/{consent_id}` | Dumps internal in-memory score dictionary | None (Open, Debug) | JSON |

---

## 5. Detailed Data Flow & Processing Lifecycle

1. **Consent Initiation**:
   - Client sends 10-digit mobile number to `/consent/initiate`.
   - `app/consent.py` retrieves cached Setu Bearer token (via OAuth2 client_credentials exchange with `https://orgservice-prod.setu.co/v1/users/login`).
   - `POST /v2/consents` dispatched to Setu sandbox with VUA (`<mobile>@onemoney`) and default date range (`2023-01-01T00:00:00Z` to `now`).
   - `consent_id` and approval URL returned to client; date range cached in module-level `_consent_date_ranges` dict.
2. **Consent Approval & Data Session**:
   - Borrower approves consent on Setu/Onemoney webview.
   - Client calls `POST /score` with `consent_id`.
   - Server verifies consent is `ACTIVE` via `GET /v2/consents/{consent_id}`.
   - Server calls `POST /v2/sessions` requesting `format="json"` over the approved date range.
   - Server polls `GET /v2/sessions/{session_id}` synchronously up to `timeout_seconds` until status is `COMPLETED` or `PARTIAL`.
3. **Data Cleaning & Normalization (`app/cleaner.py`)**:
   - Traverses nested FIP JSON: `data -> accounts -> data -> account -> transactions -> transaction`.
   - Normalizes numeric fields (amounts, balances to float).
   - Deduplicates transactions via `txnId`.
   - Parses ISO-8601 UTC timestamps.
   - Detects bounces:
     - Rule 1: Bounce fee keywords (`RETURN CHARGES`, `BOUNCE CHARGES`, `DISHONOUR`, etc.).
     - Rule 2: Inward return keywords (`NACH RTN`, `ECS RTN`, `NSF`, etc.).
     - Rule 3: Behavioral reversal matching (debit followed within 72 hours by credit of matching amount ±5%).
4. **Feature Engineering (`app/features.py`)**:
   - Computes exactly 20 named continuous/discrete features:
     `avg_monthly_inflow`, `income_cv`, `salary_consistency`, `ecs_bounce_count`, `eom_balance_avg`, `eom_balance_min`, `recurring_debit_count`, `cash_withdrawal_ratio`, `merchant_diversity`, `upi_inflow_ratio`, `debit_to_credit_ratio`, `balance_trend`, `large_credit_count`, `night_txn_ratio`, `refund_count`, `avg_monthly_outflow`, `months_with_zero_balance`, `inflow_trend`, `credit_count`, `debit_count`.
   - Calculates data quality indicators (`overall_confidence`, `balance_data_complete`, `sufficient_history`, `income_detected`).
5. **Dual-Model ML Inference & SHAP (`app/model.py`)**:
   - Profile-conditional blending:
     - Evaluates `salary_consistency`, `ecs_bounce_count`, and `debit_to_credit_ratio` to classify profile:
       - *Formal Salaried*: 80% Model A (CIBIL 13-features) + 20% Model B (Synthetic 20-features).
       - *Behavioral Risk*: 10% Model A + 90% Model B.
       - *Gig Moderate*: 40% Model A + 60% Model B.
       - *Default*: 50% Model A + 50% Model B.
   - Maps blended default probability $P(\text{default})$ linearly to credit score: $\text{Score} = 900 - \lfloor P \times 600 \rfloor$, clipped to $[300, 900]$.
   - Generates SHAP explainability weights via pre-initialized `shap.TreeExplainer` instances.
   - Maps top negative/positive SHAP contributors to plain-English rationales.
6. **Enrichment & Artifact Generation (`app/enrichment.py`, `app/report.py`)**:
   - Generates DPDP-compliant privacy summaries (rounded income bands, rounded EMI burden, monthly bounce timelines, masking).
   - Generates PDF audit report saved to `./reports/{consent_id}.pdf`.
   - Caches result payload in RAM `_score_store[consent_id]`.

---

## 6. Trust Boundaries & Threat Surface Mapping

| Boundary | Interacting Parties | Protocol | Trust Level | Security Controls Present | Observed Gaps |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TB-1: Client Ingress** | External Web / Client -> FastAPI | HTTP / HTTPS | Untrusted | Pydantic schema validation | No Auth / API Key / Rate limiting / CORS configuration |
| **TB-2: Setu Egress** | FastAPI -> Setu FIU Sandbox / Org | HTTPS (TLS 1.2/1.3) | Semi-Trusted | Bearer Token Auth, 30s timeout | RBI ReBIT JWS Detached Signatures not yet implemented |
| **TB-3: Webhook Ingress** | Setu Dispatcher -> `/notifications` | HTTPS POST | Semi-Trusted | HMAC-SHA256 signature verification (`x-setu-signature`) | Webhook processing is currently a no-op / stub |
| **TB-4: Report Retrieval** | Browser -> `/report/{id}`, `/score/{id}/report` | HTTP GET | Untrusted | None | Predictable IDOR / BOLA vulnerability; no token check |
| **TB-5: State / Memory** | Multi-worker Python threads | Shared Process RAM | Trusted | None | Non-thread-safe module globals; ephemeral RAM loss on restart |

---

## 7. State & Storage Topology

1. **In-Memory Volatile State**:
   - `_score_store` in `app/main.py`: Dictionary retaining full scoring payloads and HTML template contexts in memory.
   - `_consent_date_ranges` in `app/consent.py`: Dictionary mapping `consent_id` to `DateRange`.
   - `_cached_token` & `_token_expires_at` in `app/consent.py`: Module-level OAuth token cache.
   - `_last_income_detection` and `_last_avg_inflow` in `app/features.py`: Module-level global state modified during feature extraction.
   - `_last_score_was_floor` in `app/model.py`: Module-level global flag indicating near-zero vector floor clamping.
2. **Local Filesystem State**:
   - `./reports/*.pdf`: Generated PDF audit reports.
   - `./model_cibil.ubj` (334 KB) & `./model_synthetic.ubj` (27 KB): Pre-trained XGBoost serialized trees.
   - `./data/indian_cibil.xlsx` (13.2 MB) & `./data/training_vectors.json` (40.2 MB): Training and feature artifacts.
3. **Database / Persistence**:
   - **No active relational or document database is wired up.**
   - All state is lost when the container or process restarts.

---

## 8. Phase 0 Unknowns & Open Items

The following items cannot be fully verified from static code inspection alone and represent critical architectural questions for subsequent phases:

1. **Database Strategy & Multi-Tenant Isolation**: The codebase contains comments noting `"Replace with Supabase on Cloud Run deployment"`. Currently, there is no database schema, migrations tool (e.g. Alembic), connection pool, or tenant partitioning.
2. **Production Authentication & Authorization**: There is no API key gateway, OAuth/JWT middleware, or RBAC mechanism guarding endpoints (`/score`, `/consent/initiate`, `/report/{consent_id}`, `/debug/{consent_id}`).
3. **ReBIT JWS Detached Signature Requirements**: `app/consent.py` contains `TODO: Implement JWS Detached Signature for headers before production go-live`. ReBIT specifications strictly require JWS cryptographic signatures on request and response bodies for production FIU compliance.
4. **Concurrency Safety of Global Module State**: Module-level variables `_last_income_detection` (in `app/features.py`) and `_last_score_was_floor` (in `app/model.py`) are mutated during request handling without locks or request context isolation. Under concurrent requests across worker threads or async event loops, cross-request state contamination is possible.
5. **Synchronous Polling vs Asynchronous Worker Queue**: `POST /score` blocks synchronously while polling Setu APIs for up to 60 seconds. In production with high traffic, this will exhaust Uvicorn worker threads. An asynchronous job queue (e.g. Celery / ARQ / Redis / Webhook-driven callback) is standard for AA data flows.
6. **Cross-Platform Virtual Environment Artifacts**: The repository contains a Windows-created `venv/` folder (`Scripts/`, `pyvenv.cfg` pointing to `C:\Python313`) committed or present on disk, while running in a Linux host environment.
7. **Missing Test Reference**: `validate_and_freeze.py` attempts to execute `tests/validate_setu_profiles.py` via subprocess, but this file does not exist in `tests/`.
8. **CI/CD & Secret Management**: There are no automated CI/CD workflows (`.github/workflows/`), SAST scanners, or secret rotation hooks in the repository.

---

## 9. Phase 0 Discovery Summary

* **Current Maturity Classification:** **Functional / Advanced MVP**
* **Primary Strengths:**
  - Clean separation of business modules (`cleaner.py`, `features.py`, `model.py`, `enrichment.py`, `report.py`).
  - Strict Pydantic models for domain schemas and Setu contracts.
  - Well-calibrated 20-dimensional feature engineering with fallback protection.
  - Advanced ML blend architecture with SHAP tree explainability and heuristic risk bands.
  - Privacy-preserving DPDP design in public payloads (rounded bands, YYYY-MM dates, masked IDs).
  - HMAC-SHA256 signature verification implemented for incoming webhooks.
* **Key Blockers Preventing Production Readiness:**
  - Lack of persistent database & multi-tenant isolation.
  - Lack of endpoint authentication, authorization, and rate limiting (IDOR risk).
  - Concurrency race conditions in module-level global variables.
  - Synchronous long-polling in API request handlers.
  - Missing ReBIT JWS cryptographic signing for production AA gateway integration.
  - Lack of CI/CD, structured observability, and health/readiness probes.

---
*End of Phase 0 Discovery.*

---

# PHASE 1 — REQUIREMENTS AND FUNCTIONAL CORRECTNESS AUDIT

## 1. Scope & Objective

Evaluate whether the implemented codebase satisfies its core functional purpose as an automated thin-file credit decisioning engine, verifying whether critical user journeys work as designed, whether edge cases and malformed inputs are handled, whether error states are strictly bounded, and identifying any LLM-introduced behavioral drift or silent failures.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F1-01** | **HIGH** | Concurrency & Privacy | `app/features.py`, `app/enrichment.py`, `app/model.py` | Shared mutable global state (`_last_income_detection`, `_last_score_was_floor`) leaks data across concurrent requests |
| **F1-02** | **HIGH** | Underwriting Bias / Correctness | `app/model.py` | Overly aggressive score floor rule (zero counts >15) penalizes creditworthy thin-file borrowers to 300 |
| **F1-03** | **MEDIUM** | Feature Correctness | `app/features.py` | UTC vs IST timezone distortion in `night_txn_ratio` misclassifies morning transactions as night activity |
| **F1-04** | **MEDIUM** | Data Integrity & Reporting | `app/enrichment.py`, `app/cleaner.py` | Income tax returns / credit refunds surfaced as unpaid loan bounces in borrower enrichment report |
| **F1-05** | **MEDIUM** | Feature Accuracy | `app/cleaner.py` | Overbroad 72-hour behavioral reversal detection flags normal UPI P2P transfers as ECS payment defaults |
| **F1-06** | **MEDIUM** | Reliability & Fault Tolerance | `app/main.py` | Unhandled PDF generation exception in `/score` endpoint causes complete 500 failure |
| **F1-07** | **MEDIUM** | Release Automation | `validate_and_freeze.py` | Missing test script `tests/validate_setu_profiles.py` causes release verification to fail |
| **F1-08** | **LOW** | Configuration Drift | `app/main.py` | Hardcoded `http://localhost:8000` URLs in report deep links break on containerized deployments |
| **F1-09** | **LOW** | Completeness | `app/main.py` | Inbound Setu webhook receiver is an unhandled stub; events are silently ignored |

---

## 3. Detailed Findings & Evidence

### Finding F1-01: Shared Mutable Global State Contaminating Cross-Request Concurrency
* **Severity:** **HIGH**
* **Evidence:**
  - `app/features.py` lines 19-21: `_last_income_detection: Dict[str, Any] = {...}`, `_last_avg_inflow: float = 0.0`
  - `app/features.py` lines 265-271: Mutates `_last_income_detection` inside `extract_features()`
  - `app/features.py` lines 488-490: Mutates `_last_avg_inflow`
  - `app/enrichment.py` lines 81, 167-170: Accesses `app.features._last_income_detection` and `app.features._last_avg_inflow`
  - `app/model.py` lines 213, 227-234, 274: Mutates and accesses `_last_score_was_floor`
* **Impact:** In a multi-worker or concurrent async server handling simultaneous borrower evaluations, Borrower A's income summary, EMI burden calculation, and SHAP rationale are contaminated or overwritten with Borrower B's values.
* **Affected Component:** `app/features.py`, `app/enrichment.py`, `app/model.py`
* **Recommended Fix:** Refactor `extract_features()` to return an explicit container (e.g. named tuple or dataclass) containing `(feature_vector, income_meta, data_quality)` and pass `income_meta` explicitly into `compute_all_enrichment()` and `explain()`. Remove all mutable global variables.
* **Verification:** Unit test executing parallel simulated scoring requests for two distinct profiles simultaneously in separate threads, asserting that each request retains its own isolated results.

---

### Finding F1-02: Overly Aggressive Score Floor Clamping for Healthy Thin-File Borrowers
* **Severity:** **HIGH**
* **Evidence:**
  - `app/model.py` lines 231-235:
    ```python
    if int(np.sum(np.abs(x) < 1e-9)) > 15:
        logger.warning("score_floor_applied: near-zero vector detected — returning minimum score")
        _last_score_was_floor = True
        return 300
    ```
* **Impact:** If more than 15 features (out of 20) are 0.0, the borrower is clamped to a minimum score of 300 (Very High Risk). However, for a thin-file gig worker or new-to-credit borrower with clean statements, having zero ECS bounces, zero cash withdrawals, zero refunds, zero zero-balance months, zero night transactions, zero recurring debits, and zero large credits means 16+ features will naturally be 0.0. A creditworthy thin-file borrower with steady income and positive balance will be assigned a default score of 300.
* **Affected Component:** `app/model.py`
* **Recommended Fix:** Only apply the floor if primary financial activity features (`avg_monthly_inflow`, `credit_count`, `debit_count`, `eom_balance_avg`) are simultaneously 0.0 (indicating truly empty/dormant accounts), rather than counting benign zero-valued risk flags.
* **Verification:** Test thin-file profile with positive income and zero bounces to ensure score falls in expected thin-file range (e.g., 550–700) instead of being clamped to 300.

---

### Finding F1-03: UTC vs IST Timezone Distortion in Night Transaction Calculation (`night_txn_ratio`)
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/features.py` lines 400-404:
    ```python
    # User Requirement: evaluate in UTC directly, no conversion
    night_txns = [t for t in txns if t["timestamp"] and (t["timestamp"].hour >= 22 or t["timestamp"].hour <= 5)]
    night_txn_ratio = len(night_txns) / max(len(txns), 1)
    ```
* **Impact:** Setu bank statements timestamps are UTC-normalized (e.g. `2026-03-24T04:00:00Z`). In India (IST = UTC + 05:30), UTC 22:00 to 05:00 corresponds to **03:30 AM to 10:30 AM IST**. As a result, standard morning banking activity (9:00 AM - 10:30 AM IST) is penalized as "night activity", while actual midnight transactions (11:00 PM - 3:00 AM IST = 17:30 - 21:30 UTC) are ignored.
* **Affected Component:** `app/features.py`
* **Recommended Fix:** Convert timestamp to Indian Standard Time (`Asia/Kolkata` or `UTC+05:30`) before checking for Indian night hours (22:00 to 05:00 IST).
* **Verification:** Feature extraction test with a transaction at 09:00 AM IST verifying `night_txn_ratio == 0.0`, and transaction at 01:00 AM IST verifying `night_txn_ratio > 0.0`.

---

### Finding F1-04: False Positive Loan Bounces on Non-Debit Credits in Enrichment Timeline
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/cleaner.py` line 30 includes `"RETURN"` in `BOUNCE_KEYWORDS`.
  - `app/enrichment.py` line 22: `bounces = [t for t in cleaned_txns if t.get("is_bounce")]` (does not filter by `type == "DEBIT"`).
* **Impact:** Legitimate inward credit transactions with narrations like `"INCOME TAX RETURN"` or `"PURCHASE RETURN REFUND"` are flagged as `is_bounce=True` and surfaced as unpaid loan bounces on the PDF and HTML audit reports.
* **Affected Component:** `app/enrichment.py`, `app/cleaner.py`
* **Recommended Fix:** Ensure bounce detection in `app/cleaner.py` or `app/enrichment.py` strictly restricts loan return/dishonor checks to DEBIT transactions or specific outward bounce keywords, excluding credit refunds.
* **Verification:** Run enrichment on sample statement with `"INCOME TAX RETURN"` credit and verify `bounce_timeline.total_bounces == 0`.

---

### Finding F1-05: False Positive Bounces via Overbroad 72-Hour Behavioral Reversal Detection
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/cleaner.py` lines 167-185: Any debit followed within 72 hours by a credit within ±5% amount is marked `is_bounce=True, bounce_type="reversal"`.
* **Impact:** Common non-bounce banking events (e.g., P2P UPI payment returned by a friend, cancelled merchant order, ATM withdrawal reversal, UPI auto-refund) are incorrectly marked as loan ECS/NACH payment defaults, artificially deflating borrower credit scores.
* **Affected Component:** `app/cleaner.py`
* **Recommended Fix:** Constrain behavioral reversal detection to mandate EMI/NACH/ECS-related debit keywords or explicit reversal narration keywords rather than blind amount matching on all debit transactions.
* **Verification:** Test P2P UPI debit followed by return to ensure it is not classified as an ECS loan bounce unless accompanied by bounce/dishonor indicators.

---

### Finding F1-06: Unhandled PDF Generation Failure in `/score` Endpoint Causing Complete 500 Failure
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/main.py` lines 261-267 executes `generate_pdf()` synchronously without `try...except`.
* **Impact:** If ReportLab encounters a formatting or filesystem write error (e.g., disk full, permissions error), the entire `/score` API call crashes with 500, discarding the successfully computed credit score and financial enrichment.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Wrap `generate_pdf()` in `try...except` (as is done in `/sandbox/score`) and log any generation warning while still returning the HTTP 200 `ScoreResponse`.
* **Verification:** Unit test with mocked failing `generate_pdf()` verifying `/score` still returns 200 with complete JSON scoring data.

---

### Finding F1-07: Broken Release Verification Dependency (`tests/validate_setu_profiles.py` Missing)
* **Severity:** **MEDIUM**
* **Evidence:**
  - `validate_and_freeze.py` line 56 specifies `test_script = os.path.join("tests", "validate_setu_profiles.py")` and executes it via subprocess. This file is missing from `tests/`.
* **Impact:** Running `python validate_and_freeze.py` fails immediately at Check 1, blocking automated validation and freeze gates.
* **Affected Component:** `validate_and_freeze.py`, `tests/`
* **Recommended Fix:** Create the missing `tests/validate_setu_profiles.py` script containing the archetype sanity validation suite expected by `validate_and_freeze.py`.
* **Verification:** Execute `python validate_and_freeze.py` and verify all 3 validation checks pass.

---

### Finding F1-08: Hardcoded `localhost:8000` URLs in Hosted Report Deep Links
* **Severity:** **LOW**
* **Evidence:**
  - `app/main.py` lines 242, 497, 656: `"report_url": f"http://localhost:8000/report/{id}"`.
* **Impact:** When deployed to Cloud Run, Kubernetes, or another host/port (e.g. port 8080 as set in `Dockerfile`), all generated HTML report deep links point to invalid `localhost:8000` URLs.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Use dynamic request URL resolution (`str(request.base_url)`) or a configurable `BASE_PUBLIC_URL` setting from `app/config.py`.
* **Verification:** Test `/score` and verify `report_url` reflects the actual host/port.

---

### Finding F1-09: Unimplemented Webhook Dispatcher Stub in Production Ingress
* **Severity:** **LOW**
* **Evidence:**
  - `app/main.py` line 732 contains `TODO: In production, trigger downstream processing here`.
* **Impact:** While webhook signatures are verified, events (`CONSENT_STATUS_UPDATE`, `FI_DATA_READY`) are discarded, requiring clients to poll synchronously.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Implement event dispatch routing to update consent states or trigger background scoring jobs.
* **Verification:** Post webhook payload and verify status update handling.

---
*End of Phase 1 Audit.*

---

# PHASE 2 — ARCHITECTURE AND DESIGN AUDIT

## 1. Scope & Objective

Evaluate the system's structural integrity, separation of concerns, modularity, coupling, cohesion, trust and failure boundaries, scaling assumptions, resource lifecycles, and identify any architectural drift or accidental distributed complexity.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F2-01** | **HIGH** | Performance & Concurrency | `app/main.py` | Event loop blocking via heavy CPU-bound ML inference and synchronous PDF generation executed in `async def` endpoints |
| **F2-02** | **HIGH** | Scalability & 12-Factor | `app/main.py`, `app/consent.py` | Stateful in-memory dictionaries (`_score_store`, `_consent_date_ranges`) break horizontal scaling across multi-worker deployments |
| **F2-03** | **MEDIUM** | Network & Performance | `app/consent.py` | Connection churn and TLS overhead from creating a new `httpx.Client()` instance per HTTP request and per polling iteration |
| **F2-04** | **MEDIUM** | Resource Lifecycle | `app/model.py` | Heavy model deserialization and SHAP `TreeExplainer` compilation at module import time rather than FastAPI `lifespan` |
| **F2-05** | **MEDIUM** | Code Organization / DRY | `demo.py`, `app/main.py` | Duplicated visualization and report templating pipeline between Streamlit demo and FastAPI service |
| **F2-06** | **LOW** | Storage Abstraction | `app/report.py` | Direct local filesystem writes (`reports/{id}.pdf`) without an abstract storage provider interface |

---

## 3. Detailed Findings & Evidence

### Finding F2-01: Event Loop Blocking via CPU-Bound Tasks in `async def` Endpoints
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py` lines 438, 529: `demo_score_endpoint` and `sandbox_score_endpoint` are declared as `async def`.
  - Inside these handlers, blocking disk I/O (`json.load`), CPU-intensive JSON normalization (`clean_fi_data`), feature extraction (`extract_features`), XGBoost tree inference (`score`), SHAP explainability calculations (`explain_weights`), and ReportLab document compilation (`generate_pdf`) execute synchronously on the main thread.
* **Impact:** In Python's `asyncio` event loop, running heavy synchronous/CPU-bound operations inside an `async def` function blocks the entire event loop. All other concurrent requests (including lightweight health checks, status polling, and webhook ingresses) freeze until the scoring pipeline finishes.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Change CPU-bound endpoints from `async def` to standard `def` (allowing FastAPI to automatically schedule them onto its worker threadpool via AnyIO), or explicitly offload heavy ML/PDF tasks using `fastapi.concurrency.run_in_threadpool` or background worker queues.
* **Verification:** Benchmark concurrent requests against `/sandbox/score` while pinging `/consent/status/{id}` to verify event loop responsiveness.

---

### Finding F2-02: Stateful In-Memory Storage Violating 12-Factor Statelessness
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py` line 73: `_score_store: dict[str, dict[str, Any]] = {}`
  - `app/consent.py` line 33: `_consent_date_ranges: dict[str, DateRange] = {}`
  - In `app/main.py` line 308: `GET /report/{consent_id}` checks `if consent_id not in _score_store: return HTMLResponse(..., status_code=404)`
* **Impact:** Any multi-worker deployment (e.g. `uvicorn app.main:app --workers 4`), autoscaling container fleet (e.g. Google Cloud Run, AWS ECS), or container restart causes instant data loss. A borrower scored on Worker 1 who clicks their report link on Worker 2 will receive a `404 Report Not Found`.
* **Affected Component:** `app/main.py`, `app/consent.py`
* **Recommended Fix:** Decouple state from process memory. Store scoring results, consent date ranges, and report artifacts in a persistent database / cache (PostgreSQL, Supabase, or Redis) with proper TTL policies.
* **Verification:** Launch Uvicorn with `--workers 2`, score a borrower on one request, and query `/report/{consent_id}` across multiple requests to verify consistent retrieval.

---

### Finding F2-03: Connection Churn and TLS Overhead in Setu HTTP Client
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/consent.py` lines 63, 163, 257, 389, 473:
    Every Setu API call instantiates a fresh context manager: `with httpx.Client(timeout=_REQUEST_TIMEOUT) as client:`.
* **Impact:** Because each call instantiates a new `httpx.Client`, every single API invocation and every polling attempt (which polls every 3 seconds up to 60 times) performs a new DNS resolution, TCP 3-way handshake, and TLS negotiation. This introduces unnecessary network latency (100–300ms per poll), wastes socket descriptors, and prevents HTTP Keep-Alive connection pooling.
* **Affected Component:** `app/consent.py`
* **Recommended Fix:** Manage a singleton `httpx.Client` or `httpx.AsyncClient` with connection pooling, managed via FastAPI `lifespan` startup/shutdown hooks.
* **Verification:** Inspect HTTP connection reuse via debug logging to confirm persistent HTTP Keep-Alive sessions.

---

### Finding F2-04: Heavy Model Deserialization & SHAP Compilation at Import Time
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/model.py` lines 94-138: Top-level code executes `xgb.Booster().load_model(...)` and `shap.TreeExplainer(...)` at module import time.
* **Impact:**
  - Running lightweight CLI commands, linters, unit tests, or importing submodules incurs the heavy overhead of loading ML binary weights and compiling TreeExplainers.
  - If a model file is temporarily missing or corrupted during deployment, the application crashes immediately upon import with `RuntimeError` rather than providing structured diagnostic startup health checks.
* **Affected Component:** `app/model.py`, `app/main.py`
* **Recommended Fix:** Encapsulate model loading and TreeExplainer initialization into an explicit service class or singleton loaded during FastAPI's `lifespan` event.
* **Verification:** Measure module import latency and verify graceful startup error handling when model files are not present.

---

### Finding F2-05: Duplicated Presentation Pipeline Between Demo and API
* **Severity:** **MEDIUM**
* **Evidence:**
  - `demo.py` (lines 46-73, 132-176) duplicates `app/main.py` (lines 330-363, 365-430) logic for Plotly SHAP chart generation, Jinja2 template loading, data quality confidence badge resolution, and EMI percentage calculations.
* **Impact:** Any design change, feature name update, or risk threshold modification must be manually synchronized in two different files, creating maintenance overhead and inevitable UI drift.
* **Affected Component:** `demo.py`, `app/main.py`
* **Recommended Fix:** Consolidate report HTML rendering and SHAP chart generation into a shared presentation module (e.g. `app/views.py` or `app/report.py`).
* **Verification:** Verify that updating report template context in the shared module updates both the FastAPI `/report/{id}` endpoint and the Streamlit demo dashboard identically.

---

### Finding F2-06: Lack of Storage Abstraction Layer for Reports
* **Severity:** **LOW**
* **Evidence:**
  - `app/report.py` line 187 writes directly to local filesystem `reports_dir / f"{consent_id}.pdf"`.
* **Impact:** Tightly couples the application to the local filesystem. In serverless or containerized environments with read-only root filesystems or ephemeral scratch disks, PDFs are destroyed upon container teardown.
* **Affected Component:** `app/report.py`
* **Recommended Fix:** Introduce a simple storage abstraction interface (`StorageProvider`) with a `LocalStorageProvider` for development and an `S3/GCS/SupabaseStorageProvider` for production.
* **Verification:** Test report generation using the storage interface to ensure zero direct filesystem coupling in core business logic.

---
*End of Phase 2 Audit.*

---

# PHASE 3 — DATABASE AND DATA INTEGRITY AUDIT

## 1. Scope & Objective

Evaluate schema definitions, relationships, constraints, uniqueness, transactions, migrations, data retention/purge behavior, sensitive financial data handling, DPDP Act 2023 compliance, RBI statutory audit retention, and disaster recoverability.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F3-01** | **CRITICAL** | Durability & Persistence | `app/main.py`, `app/consent.py` | Complete absence of a persistent database layer; all transaction, scoring, and consent data resides solely in ephemeral process RAM |
| **F3-02** | **HIGH** | Regulatory / Compliance | `app/main.py` | Non-compliance with RBI FIU-AA statutory mandates requiring a 5–7 year immutable audit trail for borrower underwriting decisions |
| **F3-03** | **HIGH** | Privacy & DPDP Act 2023 | `app/main.py`, `app/cleaner.py` | Absence of automated financial statement retention and purge lifecycle; unencrypted raw statements dumped to disk under debug mode |
| **F3-04** | **MEDIUM** | Schema & Isolation | Global / Data Layer | Missing database schema, relational constraints, unique indexes (`consent_id`), and tenant isolation boundaries |
| **F3-05** | **MEDIUM** | Resource Management | `app/report.py` | Unbounded local filesystem growth of PDF files (`./reports/*.pdf`) without cleanup policies, retention limits, or cloud sync |

---

## 3. Detailed Findings & Evidence

### Finding F3-01: Complete Absence of a Persistent Database Layer
* **Severity:** **CRITICAL**
* **Evidence:**
  - `requirements.txt` contains zero database drivers, ORMs, or migration packages (e.g. no `sqlalchemy`, `asyncpg`, `psycopg2`, `alembic`, `prisma`, or `sqlmodel`).
  - `app/main.py` line 73: `_score_store: dict = {}`
  - `app/consent.py` line 33: `_consent_date_ranges: dict = {}`
* **Impact:** Any process termination, container restart, deployment update, or node rescheduling in production results in the total, unrecoverable destruction of all historical scoring records, borrower audit logs, and active session states.
* **Affected Component:** `app/main.py`, `app/consent.py`, Data Layer
* **Recommended Fix:** Implement a production-grade relational persistence layer using PostgreSQL (or Supabase/SQLAlchemy + Alembic). Create tables for `consents`, `sessions`, `scores`, and `audit_trails` with proper data types, foreign keys, and indexes.
* **Verification:** Perform database migration verification commands (`alembic upgrade head`), insert records, restart application, and assert persistent retrieval.

---

### Finding F3-02: Non-Compliance with RBI FIU-AA Statutory Audit Retention
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py` stores scoring decisions in volatile RAM with no audit logging table or append-only ledger.
  - RBI Master Direction for Account Aggregators (Section 6 & 7) mandates that FIUs must maintain verifiable, immutable audit trails of consent artifacts, timestamped AA data fetches, and credit decision outputs for regulatory examination.
* **Impact:** Operating CreditSense in a live financial environment without durable, timestamped consent audit records breaches RBI regulatory compliance, exposing the financial institution to compliance failure and legal penalties.
* **Affected Component:** `app/main.py`, Data Layer
* **Recommended Fix:** Introduce an append-only `audit_log` table storing `(consent_id, borrower_vua, timestamp, model_version, score, risk_band, sha256_payload_hash)` with database-level immutability or write-once retention rules.
* **Verification:** Verify that scoring operations write an immutable audit log entry containing the SHA-256 digest of input statements and the output decision.

---

### Finding F3-03: Absence of DPDP Act Automated Data Lifecycle & Purge Policies
* **Severity:** **HIGH**
* **Evidence:**
  - `app/schemas.py` defines `DataLife(unit="INF", value=0)`, but the backend has no background scheduler or purge mechanism to delete financial statements after processing.
  - `app/main.py` line 203: If `DEBUG_DUMP_SETU=true`, raw decrypted bank statements are written to unencrypted plaintext files on disk (`setu_raw_{consent_id}.json`) with no automated deletion TTL.
* **Impact:** Violates data minimization and storage limitation principles under India's Digital Personal Data Protection (DPDP) Act 2023. Plaintext bank statements dumped to disk create severe data leak hazards.
* **Affected Component:** `app/main.py`, `app/cleaner.py`
* **Recommended Fix:** Enforce a strict in-memory-only processing pipeline for raw statements with automatic zeroization after feature extraction. Ensure debug file dumps are disabled in production or encrypted with automated 24-hour TTL deletion scripts.
* **Verification:** Verify that raw financial transaction data is immediately garbage collected from memory after feature extraction and no persistent unencrypted transaction logs remain on disk.

---

### Finding F3-04: Missing Schema Constraints, Indexes, and Tenant Isolation
* **Severity:** **MEDIUM**
* **Evidence:**
  - Currently no entity-relationship model, database constraints, or indexes exist.
  - No `tenant_id` exists in request schemas or store dictionaries, meaning all data is lumped into a single global namespace.
* **Impact:** Inability to perform ACID transactions, enforce uniqueness on `consent_id` across concurrent workers, prevent duplicate session creation, or provide multi-tenant isolation between different B2B lending clients.
* **Affected Component:** Global Data Layer
* **Recommended Fix:** Design a relational schema with `tenant_id`, unique constraints on `(tenant_id, consent_id)`, indexes on `(tenant_id, created_at)`, and appropriate foreign key cascading.
* **Verification:** Verify schema definitions and execute constraint violation tests (e.g. duplicate consent insertion rejected by DB).

---

### Finding F3-05: Unmanaged Local Filesystem PDF Growth
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/report.py` line 187 writes every PDF report to `./reports/{consent_id}.pdf`.
  - Over 25 demo PDF files currently sit in the `./reports/` repository directory.
* **Impact:** In high-volume production, generating uncompressed PDFs to the local file system will exhaust disk inodes and storage space, leading to server crashes.
* **Affected Component:** `app/report.py`
* **Recommended Fix:** Stream generated PDF bytes directly to cloud object storage (e.g. S3 / GCS / Supabase Storage) with pre-signed short-lived download URLs and lifecycle retention policies, rather than writing to local container disk.
* **Verification:** Verify PDF generation returns streamable bytes and uploads to configured object storage without unbounded local disk accumulation.

---
*End of Phase 3 Audit.*

---

# PHASE 4 — API AND BOUNDARY SECURITY AUDIT

## 1. Scope & Objective

Evaluate endpoint authentication, object-level and function-level authorization (BOLA / BFLA), tenant isolation, request parameter validation, mass assignment, excessive data exposure, rate limiting, timeout bounding, webhook cryptographic integrity, CORS policies, and security header configurations.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F4-01** | **CRITICAL** | Auth & Access Control (BOLA) | `app/main.py` | Complete absence of authentication on customer and scoring endpoints; anyone can view or score arbitrary borrower profiles via `consent_id` |
| **F4-02** | **HIGH** | Information Exposure | `app/main.py` | Unauthenticated sensitive debug endpoint (`GET /debug/{consent_id}`) exposes raw process memory and customer profiles |
| **F4-03** | **HIGH** | Denial of Service / Abuse | `app/main.py` | Total lack of API rate limiting; endpoints vulnerable to CPU exhaustion (10MB sandbox payloads) and Setu AA API flooding |
| **F4-04** | **MEDIUM** | Webhook Security | `app/main.py` | Inbound Setu webhook receiver lacks timestamp freshness verification, leaving it open to replay attacks |
| **F4-05** | **MEDIUM** | Input Validation | `app/schemas.py`, `app/consent.py` | Permissive regex validation on borrower mobile numbers and date range string parsing |
| **F4-06** | **MEDIUM** | HTTP Security Headers & CORS | `app/main.py` | Missing security response headers (`X-Frame-Options`, `X-Content-Type-Options`, `CSP`) and unconfigured CORS middleware |

---

## 3. Detailed Findings & Evidence

### Finding F4-01: Broken Object-Level Authorization & Missing Endpoint Authentication (BOLA)
* **Severity:** **CRITICAL**
* **Evidence:**
  - `app/main.py` endpoints:
    - `POST /consent/initiate`
    - `GET /consent/status/{consent_id}`
    - `POST /score`
    - `GET /score/{consent_id}/report`
    - `GET /report/{consent_id}`
  - Zero authentication dependencies (`fastapi.Security`, `HTTPBearer`, API Keys) are attached to these routes.
* **Impact:** **OWASP API1:2023 (Broken Object Level Authorization).** Any anonymous external actor can initiate consents, trigger expensive scoring pipelines on arbitrary consent IDs, view full financial intelligence reports (income, EMI, bounce history), and download customer PDF loan audit files simply by guessing or brute-forcing `consent_id`.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Implement tenant-based API Key / Bearer Token authentication. Ensure every request validates that the authenticated tenant is the legitimate owner of the requested `consent_id`.
* **Verification:** Unit test asserting that unauthenticated requests to `/score`, `/report/{id}`, and `/score/{id}/report` receive `401 Unauthorized`.

---

### Finding F4-02: Public Unauthenticated Sensitive Debug Endpoint
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py` lines 742-746:
    ```python
    @app.get("/debug/{consent_id}")
    def debug_score_store(consent_id: str):
        """Return the raw in-memory data for a consent ID."""
        return _score_store.get(consent_id, {"error": "Not found in _score_store"})
    ```
* **Impact:** **OWASP API3:2023 (Broken Object Property Level Authorization / Info Disclosure).** Exposes raw memory contents, complete feature vectors, internal calculation states, and customer financial metrics in plaintext to anyone on the public internet.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Completely remove `/debug/{consent_id}` from production builds, or disable it when `ENVIRONMENT=production` and restrict access to admin roles with mTLS/API-key guards.
* **Verification:** Verify that `/debug/{consent_id}` returns 404 in production environment configuration.

---

### Finding F4-03: Zero Rate Limiting & Resource Exhaustion (DoS)
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py` has no rate-limiting middleware (e.g. `slowapi` or Redis token bucket).
  - `POST /sandbox/score` accepts up to 10MB JSON payloads (`MAX_PAYLOAD_BYTES = 10 * 1024 * 1024`) and synchronously runs intensive XGBoost inference.
  - `ScoreRequest.timeout_seconds` has no upper bound validation in Pydantic schema.
* **Impact:** **OWASP API4:2023 (Unrestricted Resource Consumption).** Attackers can flood `/sandbox/score` with concurrent 10MB payloads to exhaust CPU cores, or spam `/consent/initiate` to exhaust Setu sandbox quota and generate fraudulent SMS OTP traffic.
* **Affected Component:** `app/main.py`, `app/schemas.py`
* **Recommended Fix:** Add rate limiting per IP / API key (e.g. 60 req/min for general API, 10 req/min for `/consent/initiate`), enforce `timeout_seconds: int = Field(default=60, ge=5, le=120)`, and reduce sandbox payload limits.
* **Verification:** Execute rapid burst requests and assert HTTP 429 Too Many Requests response.

---

### Finding F4-04: Missing Webhook Replay Attack Protection
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/main.py` lines 691-735 (`/notifications`): HMAC-SHA256 signature is verified with `hmac.compare_digest`, but the timestamp inside `WebhookPayload` is not compared against the current server time.
* **Impact:** An attacker who intercepts a valid webhook request and signature can replay it indefinitely to trigger duplicate processing or state corruption.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Validate that the webhook timestamp is within an acceptable skew window (e.g. `abs(now - webhook_timestamp) < 300` seconds) and record processed event IDs to enforce idempotency.
* **Verification:** Send a valid signed webhook with a stale timestamp (e.g. >10 minutes old) and assert rejection with HTTP 400.

---

### Finding F4-05: Missing Strict Input Validation on Mobile Numbers
* **Severity:** **MEDIUM**
* **Evidence:**
  - `InitiateRequest` in `app/schemas.py` line 201 defines `mobile: str` with no regex constraint.
  - `app/consent.py` line 126 only verifies `if not mobile or not mobile.strip()`.
* **Impact:** Malformed or arbitrary string inputs (e.g., non-numeric strings, injection probes) bypass API schema validation and are transmitted to the Setu backend.
* **Affected Component:** `app/schemas.py`, `app/consent.py`
* **Recommended Fix:** Add strict regex validation in `InitiateRequest`: `mobile: str = Field(..., pattern=r"^[6-9]\d{9}$")`.
* **Verification:** Send invalid mobile strings (e.g. `"12345"`, `"admin@test"`, `"+919876543210"`) and verify Pydantic 422 Unprocessable Entity rejection.

---

### Finding F4-06: Absence of Global Security Headers & CORS Controls
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/main.py` does not configure `CORSMiddleware` or security response headers.
* **Impact:** Hosted HTML reports rendered via `/report/{consent_id}` lack `X-Frame-Options` and `Content-Security-Policy` headers, exposing reports to clickjacking in unauthorized iframes and unconstrained MIME-type sniffing.
* **Affected Component:** `app/main.py`, `templates/report_template.html`
* **Recommended Fix:** Configure standard security middleware applying `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy: strict-origin-when-cross-origin`, and explicit CORS origin whitelisting.
* **Verification:** Inspect HTTP response headers on `/report/{id}` to confirm security headers.

---
*End of Phase 4 Audit.*

---

# PHASE 5 — SECURITY AUDIT (OWASP / REBIT / CRYPTOGRAPHY)

## 1. Scope & Objective

Evaluate cryptographic implementations, ReBIT Account Aggregator specifications compliance, sensitive financial data protection, secret management, injection vectors, secure deserialization, and transport layer security.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F5-01** | **HIGH** | Cryptography / ReBIT | `app/consent.py` | Missing RBI ReBIT JWS Detached Signatures (`x-jws-signature`) required for production FIU data exchange |
| **F5-02** | **HIGH** | Confidentiality / DPDP | `app/main.py` | Unencrypted raw statement disk dumps (`setu_raw_{id}.json`) in debug mode violate customer data privacy |
| **F5-03** | **MEDIUM** | Path Traversal / Boundary | `app/main.py` | Insecure file path construction on PDF retrieval allows potential directory traversal outside `reports/` |
| **F5-04** | **MEDIUM** | Integrity & Deserialization | `app/model.py` | ML model weights (`.ubj`) loaded without SHA-256 integrity verification, exposing inference to tampered artifacts |
| **F5-05** | **MEDIUM** | Token Lifecycle & Auth | `app/consent.py` | Setu OAuth2 Bearer token stored in process memory without 401 automatic invalidation and refresh recovery |

---

## 3. Detailed Findings & Evidence

### Finding F5-01: Missing RBI ReBIT JWS Detached Cryptographic Signing
* **Severity:** **HIGH**
* **Evidence:**
  - `app/consent.py` lines 50, 141, 370 contain `TODO: Implement JWS Detached Signature for headers before production go-live.`
* **Impact:** The RBI ReBIT Technical Framework for Account Aggregators mandates that all outbound FIU API requests and inbound FIP responses must include a detached JSON Web Signature (JWS) signed by an asymmetric RSA/EC private key registered on the Sahamati Central Registry. Without JWS detached signing, live production Setu and bank FIP gateways will reject all traffic.
* **Affected Component:** `app/consent.py`
* **Recommended Fix:** Implement a JWS signing service using `cryptography` / `authlib` to sign API request payloads with the registered private key and attach the detached JWS string to the `x-jws-signature` header on all outbound requests.
* **Verification:** Generate a mock request and verify that the generated `x-jws-signature` header validates successfully against the corresponding public key.

---

### Finding F5-02: Plaintext Raw Financial Statement Dumps
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py` lines 201-207:
    ```python
    if DEBUG_DUMP_SETU:
        import json
        dump_path = f"setu_raw_{req.consent_id}.json"
        with open(dump_path, "w") as f:
            json.dump(fi_dict, f, indent=2)
    ```
* **Impact:** When `DEBUG_DUMP_SETU` is enabled, full unencrypted bank statements (including transaction narrations, account balances, and counterparty identities) are written to plaintext JSON files in the application root directory with standard world-readable OS permissions.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Enforce in-memory processing only. Prohibit raw statement disk dumps in production, or restrict debug dumps to sanitized/masked non-PII fields with encryption-at-rest.
* **Verification:** Run scoring with `DEBUG_DUMP_SETU=true` and verify that no unencrypted customer transaction data is stored on disk.

---

### Finding F5-03: Insecure File Path Handling on Report Retrieval
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/main.py` lines 289-296:
    ```python
    report_path = Path("reports") / f"{consent_id}.pdf"
    if os.path.exists(report_path):
        return FileResponse(path=report_path, ...)
    ```
* **Impact:** Lack of canonical path validation (`pathlib.Path.resolve().is_relative_to()`). If an attacker supplies path traversal characters in `consent_id`, the application could be coerced into reading files outside the designated `reports/` folder.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Canonicalize and strictly validate the resolved file path:
  ```python
  base_dir = Path("reports").resolve()
  resolved = (base_dir / f"{consent_id}.pdf").resolve()
  if not resolved.is_relative_to(base_dir) or not resolved.is_file():
      raise HTTPException(status_code=404, detail="Report not found")
  ```
* **Verification:** Pass path traversal vectors (e.g. `../../etc/passwd`) to `/score/{consent_id}/report` and assert 404 response without filesystem leakage.

---

### Finding F5-04: Model Artifacts Loaded Without Cryptographic Integrity Checks
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/model.py` lines 102, 115 loads `model_cibil.ubj` and `model_synthetic.ubj` directly via `xgb.Booster().load_model(...)` without checking a SHA-256 checksum.
* **Impact:** In the event of unauthorized filesystem access or supply-chain artifact tampering, corrupted or adversarial ML models could be loaded silently, corrupting credit scores and underwriting decisions.
* **Affected Component:** `app/model.py`
* **Recommended Fix:** Compute and verify SHA-256 hashes of `model_cibil.ubj` and `model_synthetic.ubj` upon startup before loading them into XGBoost boosters.
* **Verification:** Alter a single byte in a model file and verify that the application detects the checksum mismatch and refuses to load the corrupted model.

---

### Finding F5-05: Absence of Automated OAuth2 Token Revocation and Retry Handling
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/consent.py` stores the Bearer token in `_cached_token` until `_token_expires_at - 60`.
  - If Setu revokes the token prematurely or credentials rotate, subsequent calls fail with 401 until the local timestamp expires.
* **Impact:** Temporary service disruption during credential rotation or upstream token invalidation.
* **Affected Component:** `app/consent.py`
* **Recommended Fix:** Implement automatic token cache invalidation and a single re-authentication retry upon receiving an unexpected HTTP 401 Unauthorized from Setu APIs.
* **Verification:** Invalidate the cached token and verify that the client automatically re-authenticates and retries the request seamlessly.

---
*End of Phase 5 Audit.*

---

# PHASE 6 — DEPENDENCIES, SECRETS AND SUPPLY CHAIN AUDIT

## 1. Scope & Objective

Evaluate dependency trees, pin constraints, lockfile reproducibility, base container image security, non-root execution contexts, secret containment and leakage risks, `.env` hygiene, and supply-chain vulnerability defenses.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F6-01** | **HIGH** | Container / Leakage | Root / Docker | Missing `.dockerignore` file risks baking local `.env` secrets, git history, and 50MB+ datasets into container layers |
| **F6-02** | **HIGH** | Supply Chain / Build | `requirements.txt` | Unpinned floating dependencies (`>=`) without lockfiles or hash verification introduce non-deterministic builds |
| **F6-03** | **MEDIUM** | Container Security | `Dockerfile`, `Dockerfile.api` | Containers run as default `root` user (UID 0) with no unprivileged user directive, violating least-privilege principles |
| **F6-04** | **MEDIUM** | Attack Surface / Footprint | `requirements.txt`, `Dockerfile.api` | Production API container installs offline data science tooling (`openpyxl`, `streamlit`, `scikit-learn`) inflating CVE surface |
| **F6-05** | **LOW** | Automated Scanning | CI / Repository | Complete absence of automated Software Composition Analysis (SCA) or secret scanning workflows (e.g. `pip-audit`, `trivy`) |

---

## 3. Detailed Findings & Evidence

### Finding F6-01: Missing `.dockerignore` Resulting in Secret Leakage & Image Bloat
* **Severity:** **HIGH**
* **Evidence:**
  - No `.dockerignore` exists in the repository root.
  - `Dockerfile` and `Dockerfile.api` both execute `COPY . .`.
* **Impact:** During `docker build`, the entire local filesystem context is copied into the Docker image layers. This includes:
  1. `.env` (containing live/sandbox API secrets and webhook keys).
  2. `venv/` (a massive Windows-created virtual environment directory).
  3. `data/indian_cibil.xlsx` (13.2 MB) & `data/training_vectors.json` (40.2 MB).
  4. `.git/` history and all generated reports in `reports/`.
  This severely bloats image size, increases build time, and creates a critical secret exposure hazard if images are pushed to container registries.
* **Affected Component:** Root / Docker Build (`Dockerfile`, `Dockerfile.api`)
* **Recommended Fix:** Create a comprehensive `.dockerignore` excluding `.env*`, `venv/`, `.venv/`, `.git/`, `data/`, `reports/`, `raw_test/`, `tests/`, `*.ubj`, `__pycache__/`, `*.pyc`.
* **Verification:** Run `docker build` with `.dockerignore` present and inspect image contents to verify zero `.env` or temporary files are present in the final image.

---

### Finding F6-02: Unpinned Floating Dependencies Without Lockfile Verification
* **Severity:** **HIGH**
* **Evidence:**
  - `requirements.txt` uses open-ended `>=` constraints for all packages:
    ```
    fastapi>=0.115.0
    xgboost>=2.1.0
    shap>=0.46.0
    numpy>=1.26.0
    ...
    ```
  - No lockfile (`requirements.lock`, `poetry.lock`, or `uv.lock`) exists.
* **Impact:** Any upstream package release containing breaking API changes or compromised dependencies could break production builds or introduce supply-chain malware during automated deployments.
* **Affected Component:** `requirements.txt`
* **Recommended Fix:** Generate and maintain an exact pinned lockfile using `pip-compile` / `uv pip compile` with SHA-256 hash checks (`--require-hashes`).
* **Verification:** Perform container build from locked requirements and assert 100% deterministic dependency installation.

---

### Finding F6-03: Docker Containers Executing as Root (UID 0)
* **Severity:** **MEDIUM**
* **Evidence:**
  - `Dockerfile` and `Dockerfile.api` do not contain a `USER` directive.
* **Impact:** In the event of an application vulnerability or container breakout, the attacker gains immediate root-level access to container resources and host namespaces.
* **Affected Component:** `Dockerfile`, `Dockerfile.api`
* **Recommended Fix:** Create an unprivileged user and group in the container build:
  ```dockerfile
  RUN groupadd -r appuser && useradd -r -g appuser appuser
  USER appuser
  ```
* **Verification:** Run container and verify `whoami` outputs `appuser` (non-root UID).

---

### Finding F6-04: Bloated Production Runtime Footprint
* **Severity:** **MEDIUM**
* **Evidence:**
  - `requirements.txt` packages `openpyxl`, `scikit-learn`, and `streamlit` alongside the core API runtime.
* **Impact:** The production API service (`Dockerfile.api`) installs heavy XML parsers (`openpyxl` with complex parsing attack surface) and UI frameworks (`streamlit`) that are never used by the backend API.
* **Affected Component:** `requirements.txt`, `Dockerfile.api`
* **Recommended Fix:** Decouple dependencies into:
  - `requirements.txt`: Minimal API runtime (`fastapi`, `uvicorn`, `pydantic`, `httpx`, `numpy`, `xgboost`, `shap`, `reportlab`, `jinja2`).
  - `requirements-dev.txt`: Offline training & demo (`openpyxl`, `scikit-learn`, `streamlit`, `pytest`).
* **Verification:** Verify `Dockerfile.api` builds cleanly with reduced layer count and minimal package footprint.

---

### Finding F6-05: Absence of Automated Dependency & Secret Scanning
* **Severity:** **LOW**
* **Evidence:**
  - No automated SAST, SCA, or secret detection workflows (`.github/workflows/`) exist in the codebase.
* **Impact:** Dependency CVEs or accidental credential commits cannot be caught automatically prior to release.
* **Affected Component:** CI/CD / Repository Configuration
* **Recommended Fix:** Configure automated CI workflows executing `pip-audit` for dependency vulnerabilities and `gitleaks` for secret detection.
* **Verification:** Execute `pip-audit` locally to ensure zero known vulnerabilities in resolved dependencies.

---
*End of Phase 6 Audit.*

---

# PHASE 7 — CODE QUALITY AND MAINTAINABILITY AUDIT

## 1. Scope & Objective

Evaluate code complexity, logic duplication (DRY), type safety, error-handling consistency, monolithic functions, resource leaks, dead code, test pollution in application modules, and magic constants.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F7-01** | **HIGH** | Code Duplication / DRY | `app/main.py` | Massive copy-paste duplication of the 10-step scoring pipeline across `/score`, `/demo/score`, and `/sandbox/score` with divergent error handling |
| **F7-02** | **MEDIUM** | Complexity / Modularity | `app/features.py` | Monolithic 283-line `extract_features` function combines 20 distinct financial metrics into a single imperative routine |
| **F7-03** | **MEDIUM** | Performance & Error Handling | `app/cleaner.py` | Inefficient date parsing catches sequential `ValueError` exceptions across 6 format strings for every transaction |
| **F7-04** | **MEDIUM** | Code Organization | `app/cleaner.py`, `app/features.py`, `app/report.py` | Over 250 lines of inline `if __name__ == "__main__":` test harnesses and mock dictionaries embedded in production modules |
| **F7-05** | **LOW** | Maintainability | Global | Hardcoded magic numbers (`1e-9`, `72` hours, `0.05` variance, score scale `[300, 900]`) scattered across modules |

---

## 3. Detailed Findings & Evidence

### Finding F7-01: Massive Scoring Pipeline Duplication Across Endpoints
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py`:
    - `score_endpoint` (lines 208-275)
    - `demo_score_endpoint` (lines 460-515)
    - `sandbox_score_endpoint` (lines 585-685)
  - All three handlers duplicate the exact same sequence: `clean_fi_data` → `extract_features` → `score` → `get_band` → `explain` → `explain_weights` → `compute_all_enrichment` → `compute_data_quality` → `generate_pdf` → `_score_store` → `ScoreResponse`.
* **Impact:** Any modification to scoring logic, enrichment calculation, or response formatting must be manually replicated in three separate places. Bug fixes are applied inconsistently (e.g. `sandbox_score_endpoint` wraps `generate_pdf` in `try...except`, but `score_endpoint` does not).
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Extract a unified service orchestrator function:
  `run_scoring_pipeline(raw_data: dict, consent_id: str, background_tasks: BackgroundTasks) -> ScoreResponse`
* **Verification:** Refactor all three endpoints to delegate to `run_scoring_pipeline` and verify uniform response structures and error handling across all routes.

---

### Finding F7-02: Monolithic 283-Line Feature Extraction Function
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/features.py` lines 210-493 implements `extract_features(cleaned_txns)` as a single contiguous 283-line function calculating 20 distinct metrics, updating module globals, and fitting polynomials.
* **Impact:** High cyclomatic complexity makes isolated unit testing, edge-case debugging, and performance profiling difficult.
* **Affected Component:** `app/features.py`
* **Recommended Fix:** Decompose `extract_features` into dedicated sub-extractors (`_extract_inflow_metrics`, `_extract_balance_metrics`, `_extract_bounce_metrics`, `_extract_behavioral_metrics`).
* **Verification:** Unit test individual sub-extractors with isolated synthetic transaction slices.

---

### Finding F7-03: Inefficient Date Parsing via Sequential Exception Catching
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/cleaner.py` attempts iterative `datetime.strptime` across 6 distinct format strings inside a nested `try...except ValueError` loop for every transaction timestamp.
* **Impact:** In high-volume bank statements (10,000+ transactions), catching thousands of `ValueError` exceptions causes severe CPU overhead and increases request latency.
* **Affected Component:** `app/cleaner.py`
* **Recommended Fix:** Use fast ISO-8601 parsing (`datetime.fromisoformat`) with regex-based format pre-dispatch, falling back to `strptime` only when standard ISO formats fail.
* **Verification:** Benchmark statement cleaning on 10,000 transactions and verify reduced parsing latency.

---

### Finding F7-04: Test Pollution & Inline Mock Fixtures in Production Modules
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/cleaner.py` (lines 191-297, 106 lines), `app/features.py` (lines 495-580, 85 lines), and `app/report.py` (lines 196-260, 64 lines) contain inline `if __name__ == "__main__":` test runners and mock fixture dictionaries.
* **Impact:** Production codebase is cluttered with test code, mock datasets, and print assertions. Any change to test assertions requires modifying production files.
* **Affected Component:** `app/cleaner.py`, `app/features.py`, `app/report.py`
* **Recommended Fix:** Migrate all inline test blocks and mock fixtures into dedicated test files under `tests/` and execute them via `pytest`.
* **Verification:** Remove inline `__main__` blocks and verify that `pytest` runs the migrated tests cleanly.

---

### Finding F7-05: Hardcoded Magic Numbers and Domain Constants
* **Severity:** **LOW**
* **Evidence:**
  - Magic literals: `1e-9` (near-zero floor), `72` (hours reversal window), `0.05` (5% reversal tolerance), `900`/`600`/`300` (score scale), `22`/`5` (night hours), `10 * 1024 * 1024` (10MB payload).
* **Impact:** Hardcoded heuristics obscure business domain intent and impede configuration changes or policy updates.
* **Affected Component:** `app/cleaner.py`, `app/features.py`, `app/model.py`, `app/main.py`
* **Recommended Fix:** Consolidate domain heuristics into named constants in `app/constants.py`.
* **Verification:** Verify all modules import standardized constants from `app/constants.py`.

---
*End of Phase 7 Audit.*

---

# PHASE 8 — TESTING AUDIT AND MUTATION COVERAGE

## 1. Scope & Objective

Evaluate test suite architectures, test isolation, mock hygiene, error-path and edge-case test depth, mutation survival, assertion rigor, concurrency testing, and CI test runner reliability.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F8-01** | **HIGH** | Test Harness / CI Safety | `tests/test_api.py`, `tests/` | Procedural scripts catch exceptions and print `[FAIL]` while returning `exit code 0`, masking failures in CI |
| **F8-02** | **HIGH** | Concurrency / Flakiness | `tests/` | Complete absence of multi-threaded concurrent test suites to detect race conditions in global variables |
| **F8-03** | **MEDIUM** | Release Dependency | `validate_and_freeze.py` | Referenced test script `tests/validate_setu_profiles.py` is missing from the repository, failing freeze verification |
| **F8-04** | **MEDIUM** | Hermeticity & Mocking | `tests/test_consent_flow.py` | Live network coupling against Setu sandbox servers makes integration test runs non-hermetic and flaky |
| **F8-05** | **LOW** | Coverage / Metrics | Root / Tooling | Absence of standardized `pytest-cov` or coverage configuration to measure branch/line coverage |

---

## 3. Detailed Findings & Evidence

### Finding F8-01: Procedural Script Test Runners Masking Failures
* **Severity:** **HIGH**
* **Evidence:**
  - `tests/test_api.py` and `tests/test_cleaner_features.py` are procedural scripts using `print("[PASS]")` and `print("[FAIL]")`.
  - In `tests/test_api.py` lines 53-56:
    ```python
    except httpx.ConnectError:
        print("  [FAIL] Cannot connect to server. Is uvicorn running?")
        return None
    ```
  - The script catches connection errors, prints a failure string, and exits cleanly with `returncode = 0`.
* **Impact:** In CI/CD pipelines, automated testing steps evaluate process exit codes. A run where every API test failed to connect will return exit code 0, reporting a false green build and allowing severely broken code to pass quality gates.
* **Affected Component:** `tests/test_api.py`, `tests/test_cleaner_features.py`
* **Recommended Fix:** Convert all scripts into standard `pytest` test suites with native `assert` statements, using FastAPI `TestClient` fixtures and mock transports (`respx`).
* **Verification:** Run `pytest tests/` and assert that any test failure immediately results in a non-zero process exit code.

---

### Finding F8-02: Zero Concurrency and Race Condition Test Coverage
* **Severity:** **HIGH**
* **Evidence:**
  - The test suite contains zero parallel execution or multi-threaded concurrency tests.
* **Impact:** Critical multi-user race conditions, such as `F1-01` (cross-request state contamination via module globals `_last_income_detection` and `_last_score_was_floor`), cannot be detected by the current test suite.
* **Affected Component:** `tests/`
* **Recommended Fix:** Add a concurrent test suite using `concurrent.futures.ThreadPoolExecutor` executing simultaneous scoring requests for two distinct borrower profiles, asserting 100% output isolation.
* **Verification:** Run concurrent test suite on unpatched code to observe failure, and on patched code to verify passing isolation.

---

### Finding F8-03: Missing Referenced Script in Release Freeze Pipeline
* **Severity:** **MEDIUM**
* **Evidence:**
  - `validate_and_freeze.py` line 56 specifies:
    `test_script = os.path.join("tests", "validate_setu_profiles.py")`
    and executes it via subprocess. This file does not exist in `tests/`.
* **Impact:** Automated release verification fails at Check 1, blocking production freeze procedures.
* **Affected Component:** `validate_and_freeze.py`, `tests/`
* **Recommended Fix:** Author the missing `tests/validate_setu_profiles.py` script to validate archetype payloads against scoring thresholds and feature constraints.
* **Verification:** Execute `python validate_and_freeze.py` and verify all checks pass.

---

### Finding F8-04: Non-Hermetic Live Network Coupling in Integration Tests
* **Severity:** **MEDIUM**
* **Evidence:**
  - `tests/test_consent_flow.py` attempts live HTTP network calls against external Setu sandbox endpoints.
* **Impact:** Test suite execution requires active internet connectivity, valid sandbox credentials, and upstream Setu uptime, causing non-deterministic flaky failures in offline, sandboxed, or CI container builds.
* **Affected Component:** `tests/test_consent_flow.py`
* **Recommended Fix:** Decouple hermetic integration tests (using `respx` / `unittest.mock` to simulate Setu responses) from live end-to-end smoke tests (marked with `@pytest.mark.e2e`).
* **Verification:** Run the standard test suite in an air-gapped environment (without network access) and assert 100% pass rate.

---

### Finding F8-05: Absence of Code Coverage Measurement Infrastructure
* **Severity:** **LOW**
* **Evidence:**
  - No `pytest.ini`, `.coveragerc`, or `pytest-cov` configurations exist in the repository.
* **Impact:** Lack of visibility into statement, branch, and condition coverage across core underwriting modules.
* **Affected Component:** Root / Tooling
* **Recommended Fix:** Add `pytest.ini` with `pytest-cov` integration enforcing branch coverage reporting.
* **Verification:** Run `pytest --cov=app --cov-report=term-missing` to generate baseline coverage reports.

---
*End of Phase 8 Audit.*

---

# PHASE 9 — CI/CD AND RELEASE SAFETY AUDIT

## 1. Scope & Objective

Evaluate continuous integration workflows, automated quality gates, linting/typechecking pipelines, deployment automation, container vulnerability scanning, release verification, rollback capabilities, and artifact immutability.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F9-01** | **HIGH** | CI Automation | `.github/` / Root | Complete absence of automated CI workflows for PR validation, linting, type checks, and testing |
| **F9-02** | **HIGH** | Deployment & SRE | Root / Infrastructure | Zero infrastructure-as-code or deployment automation; releases are manual without automated rollbacks |
| **F9-03** | **MEDIUM** | Release Gate Rigor | `validate_and_freeze.py` | Release freeze script uses fragile terminal string parsing (`re.search`) from a missing subprocess dependency |
| **F9-04** | **MEDIUM** | Container Supply Chain | Docker / CI | Docker images lack automated vulnerability scanning (Trivy) and cryptographic image signing (Cosign) |
| **F9-05** | **LOW** | Versioning & Governance | `app/main.py`, ML Models | Hardcoded application version (`0.1.0`) with no automated semantic tagging or ML model registry versioning |

---

## 3. Detailed Findings & Evidence

### Finding F9-01: Complete Absence of Automated CI/CD Pipelines
* **Severity:** **HIGH**
* **Evidence:**
  - The repository contains zero CI/CD configurations (`.github/workflows/`, `.gitlab-ci.yml`, `Jenkinsfile`, or `bitbucket-pipelines.yml`).
* **Impact:** Every code commit or PR merges without automated linting (`ruff`/`flake8`), static type checking (`mypy`), security scanning (`bandit`/`pip-audit`), unit test execution, or build verification, leaving the codebase vulnerable to regressions and syntax breaks.
* **Affected Component:** Root / DevOps Infrastructure
* **Recommended Fix:** Author a complete GitHub Actions workflow (`.github/workflows/ci.yml`) that executes:
  1. Linting & Formatting (`ruff check`, `black --check`)
  2. Type Checking (`mypy app`)
  3. Security Auditing (`pip-audit`, `bandit -r app`)
  4. Test Suite (`pytest --cov=app --cov-fail-under=85`)
  5. Multi-stage Docker Build Verification.
* **Verification:** Trigger the GitHub Actions workflow and confirm automated pipeline execution on branch push.

---

### Finding F9-02: Missing Deployment Automation & Automated Rollback Strategy
* **Severity:** **HIGH**
* **Evidence:**
  - No deployment manifests (Kubernetes Helm charts, Terraform, Google Cloud Run YAML, or AWS CDK) exist in the repository.
* **Impact:** Deployments require manual CLI commands (`docker build`, `docker push`, `gcloud run deploy`), creating human-error risk, configuration drift between environments, and lack of automated blue/green or canary rollback mechanisms during outages.
* **Affected Component:** DevOps / Deployment Infrastructure
* **Recommended Fix:** Define an infrastructure-as-code deployment pipeline (e.g. GitHub Actions `deploy.yml` with Cloud Run / ECS blue-green revisions and automated health-check validation).
* **Verification:** Perform a staging deployment via automated workflow and verify traffic routing.

---

### Finding F9-03: Fragile Subprocess String-Parsing Release Gate
* **Severity:** **MEDIUM**
* **Evidence:**
  - `validate_and_freeze.py` lines 56-83 executes a subprocess and parses terminal text using regular expressions (`re.search(r"Stable Salaried\s+.*?\s+(\d+)\s+", output)`).
  - The target script `tests/validate_setu_profiles.py` is missing entirely from the filesystem.
* **Impact:** Automated release verification fails immediately, and the validation gate relies on fragile terminal string formats rather than structured JSON validation or programmatic Python API imports.
* **Affected Component:** `validate_and_freeze.py`
* **Recommended Fix:** Refactor `validate_and_freeze.py` to import archetype scoring functions directly as Python modules or execute a structured `pytest` suite with JSON report output.
* **Verification:** Execute `python validate_and_freeze.py` and assert clean exit code with structured validation output.

---

### Finding F9-04: Absence of Container Image Vulnerability Scanning
* **Severity:** **MEDIUM**
* **Evidence:**
  - Container builds do not include automated scanning steps (e.g. Trivy / Grype) and do not produce signed image attestations.
* **Impact:** Base Debian OS vulnerabilities or outdated packages inside container images are published to registries undetected.
* **Affected Component:** Containerization / CI
* **Recommended Fix:** Add Trivy container image scanning to the CI workflow to block image publishing if CRITICAL CVEs are detected.
* **Verification:** Run `trivy image <built_image>` in CI and assert zero unmitigated Critical CVEs.

---

### Finding F9-05: Hardcoded Versioning & Missing Model Provenance
* **Severity:** **LOW**
* **Evidence:**
  - `app/main.py` line 58 hardcodes `version="0.1.0"`.
  - ML model weights (`model_cibil.ubj`, `model_synthetic.ubj`) have no embedded metadata, training commit SHAs, or schema version headers.
* **Impact:** Inability to audit which training dataset, hyperparameter configuration, or Git commit produced the binary model running in production.
* **Affected Component:** `app/main.py`, ML Training Pipeline
* **Recommended Fix:** Use dynamic versioning (`setuptools_scm` or Git tags) and bundle a `model_metadata.json` descriptor alongside `.ubj` binaries storing `(training_timestamp, git_commit, training_dataset_hash, evaluation_auc)`.
* **Verification:** Query `GET /` and verify version and model metadata are reported dynamically.

---
*End of Phase 9 Audit.*

---

# PHASE 10 — RELIABILITY AND FAILURE HANDLING AUDIT

## 1. Scope & Objective

Evaluate threadpool allocation, timeout boundaries, upstream dependency failure handling, circuit breaker patterns, partial failure degradation, retry strategies with exponential backoff and jitter, global exception handling, and health/readiness probe architectures.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F10-01** | **HIGH** | Concurrency / Starvation | `app/consent.py`, `app/main.py` | Synchronous long polling loops (`time.sleep(3)`) inside `score_endpoint` exhaust FastAPI's AnyIO worker threadpool |
| **F10-02** | **HIGH** | Orchestration & Probes | `app/main.py` | Complete absence of `/healthz` (liveness) and `/readyz` (readiness) probes for container orchestrators |
| **F10-03** | **MEDIUM** | Upstream Resilience | `app/consent.py` | Upstream Setu HTTP calls lack circuit breaker patterns and exponential backoff with jitter on transient failures |
| **F10-04** | **MEDIUM** | Exception Boundaries | `app/main.py` | Missing global unhandled exception middleware leaves uncaught exceptions returning unstructured 500 responses |

---

## 3. Detailed Findings & Evidence

### Finding F10-01: Worker Threadpool Starvation via Synchronous Long Polling
* **Severity:** **HIGH**
* **Evidence:**
  - `app/consent.py` lines 470-545: `fetch_fi_data` executes a blocking loop:
    ```python
    for attempt in range(1, max_polls + 1):
        ...
        time.sleep(poll_interval)
    ```
  - In `app/main.py`, `score_endpoint` is a synchronous `def` function executed in FastAPI's default 40-thread AnyIO worker threadpool.
* **Impact:** If 40 concurrent clients trigger `POST /score`, all 40 worker threads become blocked in `time.sleep(3)` for up to 120 seconds. Any subsequent HTTP requests to any synchronous endpoint (e.g. `/consent/initiate`, `/consent/status/{id}`) freeze completely until worker threads are released.
* **Affected Component:** `app/consent.py`, `app/main.py`
* **Recommended Fix:** Refactor Setu polling to use non-blocking `asyncio.sleep` with `httpx.AsyncClient` or transition the scoring pipeline to an asynchronous background worker architecture.
* **Verification:** Simulate 45 concurrent scoring calls and verify that status polling endpoints remain responsive under load.

---

### Finding F10-02: Missing Liveness and Readiness Health Probes
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py` does not provide `/healthz`, `/livez`, or `/readyz` endpoints.
* **Impact:** In Kubernetes or Google Cloud Run, load balancers cannot distinguish between a container that is still initializing heavy ML models and one that is ready to serve traffic, leading to dropped requests during rolling deployments and container scaling.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Implement:
  - `GET /healthz`: Returns 200 if process event loop is healthy.
  - `GET /readyz`: Returns 200 only if XGBoost models are loaded into memory and storage is writable.
* **Verification:** Probe `/readyz` before and after model initialization to verify state transitions.

---

### Finding F10-03: Missing Circuit Breakers and Exponential Backoff
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/consent.py` uses fixed interval sleep (`time.sleep(3)`) and fails immediately on HTTP errors without backoff or circuit breaker protection.
* **Impact:** If Setu experiences degraded performance or rate limits CreditSense, continuous fixed-interval retries will exacerbate upstream service degradation (thundering herd problem).
* **Affected Component:** `app/consent.py`
* **Recommended Fix:** Wrap external HTTP calls with `tenacity` retry decorators implementing exponential backoff with full jitter, and implement a circuit breaker (e.g. `pybreaker`) to fast-fail when Setu error rates exceed 50%.
* **Verification:** Mock 503 Service Unavailable responses and assert exponential backoff intervals and circuit tripping.

---

### Finding F10-04: Missing Global Unhandled Exception Handler
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/main.py` lacks a catch-all `@app.exception_handler(Exception)` middleware.
* **Impact:** Any unexpected runtime exception (e.g. unexpected JSON data type, memory error, NumPy rank warning) produces a generic Uvicorn 500 Internal Server Error without consistent error schemas or correlation tracking.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Add a global exception handler logging full error details with request correlation IDs and returning a standard `ErrorResponse(error_code="INTERNAL_SERVER_ERROR", error_message=...)`.
* **Verification:** Trigger an artificial uncaught exception and assert formatted JSON `ErrorResponse` with HTTP 500 status.

---
*End of Phase 10 Audit.*

---

# PHASE 11 — OBSERVABILITY AND OPERATIONS (SRE) AUDIT

## 1. Scope & Objective

Evaluate structured logging standards, request correlation and distributed tracing, metric instrumentation (Golden Signals), error tracking integrations, APM telemetry, PII masking in logs, and graceful shutdown handling.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F11-01** | **HIGH** | Traceability | `app/` Global | Complete absence of request correlation IDs (`request_id` / `trace_id`), preventing log correlation across concurrent calls |
| **F11-02** | **HIGH** | Telemetry / SRE | `app/main.py` | Zero metrics instrumentation (Prometheus / OpenTelemetry); no visibility into latency percentiles, error rates, or score drift |
| **F11-03** | **MEDIUM** | Logging Standards | `app/` Global | Logs are formatted as unstructured plain-text strings rather than machine-parseable JSON log records |
| **F11-04** | **MEDIUM** | Debuggability | `app/` Global | Exception logging often records only `type(e).__name__` instead of full stack traces (`exc_info=True`), erasing debugging context |
| **F11-05** | **LOW** | Privacy / Hygiene | `app/consent.py` | Raw JSON session request bodies logged at `DEBUG` level, risking exposure of sensitive metadata in log aggregators |

---

## 3. Detailed Findings & Evidence

### Finding F11-01: Absence of Request Correlation IDs & Distributed Tracing
* **Severity:** **HIGH**
* **Evidence:**
  - `app/main.py` does not include a correlation ID middleware (e.g. `asgi-correlation-id`).
  - Log statements across `cleaner.py`, `features.py`, `model.py`, `enrichment.py`, and `report.py` do not carry a unified `request_id`.
* **Impact:** In a multi-tenant production environment processing simultaneous scoring requests, log lines are interleaved in stdout. SREs and developers cannot isolate or reconstruct the execution lifecycle of a single customer's scoring request during incident investigations.
* **Affected Component:** `app/main.py`, Global Logging
* **Recommended Fix:** Implement an ASGI correlation ID middleware that extracts or generates `X-Request-ID`, injects it into Python `logging.LoggerAdapter` / `contextvars`, and passes it in HTTP response headers.
* **Verification:** Execute concurrent API requests and verify that all log entries generated by a single request contain the identical unique `request_id`.

---

### Finding F11-02: Zero Metrics Instrumentation (Prometheus / Golden Signals)
* **Severity:** **HIGH**
* **Evidence:**
  - `requirements.txt` and `app/main.py` contain zero metrics libraries (`prometheus-fastapi-instrumentator`, `prometheus_client`, or `opentelemetry-instrumentation-fastapi`).
* **Impact:** Operations teams have zero visibility into:
  - API latency distributions (p50, p95, p99)
  - Upstream Setu API failure rates and latency
  - ML inference vs SHAP calculation execution time
  - Score distribution shifts (credit score model drift monitoring)
* **Affected Component:** `app/main.py`, SRE Telemetry
* **Recommended Fix:** Add `prometheus-fastapi-instrumentator` exposing `/metrics`, and define custom Prometheus histograms (`creditsense_scoring_latency_seconds`, `creditsense_setu_latency_seconds`) and gauges (`creditsense_score_distribution`).
* **Verification:** Scrape `/metrics` endpoint and assert presence of standard HTTP and custom business metrics.

---

### Finding F11-03: Unstructured Plain-Text Logging
* **Severity:** **MEDIUM**
* **Evidence:**
  - Logs are output as standard formatting strings: `logger.info("sandbox_pipeline_complete sandbox_id=%s score=%d band=%s ...")`.
* **Impact:** Cloud log ingestion platforms (Google Cloud Logging, Datadog, AWS CloudWatch) cannot automatically parse log fields without complex regex parsers, degrading searchability and automated alerting capabilities.
* **Affected Component:** Global Logging
* **Recommended Fix:** Configure a JSON log formatter (`python-json-logger` or `structlog`) outputting JSON objects with standard fields `(timestamp, level, logger, request_id, message, extra)`.
* **Verification:** Inspect log output stream to verify valid single-line JSON format.

---

### Finding F11-04: Stack Trace Erasure via Type-Only Error Logging
* **Severity:** **MEDIUM**
* **Evidence:**
  - Multiple locations in `app/main.py` and `app/enrichment.py` record `logger.error("... failure error=%s", type(e).__name__)` without `exc_info=True`.
* **Impact:** When an unexpected exception occurs, the specific line number, call stack, and underlying exception message are lost, making root-cause analysis extremely difficult.
* **Affected Component:** `app/main.py`, `app/enrichment.py`, `app/cleaner.py`
* **Recommended Fix:** Replace `type(e).__name__` logs with `logger.exception("...")` or `logger.error("...", exc_info=True)`.
* **Verification:** Trigger an error and assert full stack trace in log records.

---

### Finding F11-05: Potential Sensitive Data Logging in Verbose Debug Mode
* **Severity:** **LOW**
* **Evidence:**
  - `app/consent.py` line 383 logs raw `session_json` in `logger.debug(...)`.
* **Impact:** If debug logging is enabled in production, internal session parameters and date boundaries are written to unencrypted log streams.
* **Affected Component:** `app/consent.py`
* **Recommended Fix:** Sanitize or mask debug payloads to only log session metadata (e.g. `consent_id`, date range span in days) rather than raw JSON strings.
* **Verification:** Enable debug logging and confirm absence of unmasked sensitive JSON strings in log output.

---
*End of Phase 11 Audit.*

---

# PHASE 12 — PERFORMANCE AND SCALABILITY AUDIT

## 1. Scope & Objective

Evaluate latency hot paths, quadratic algorithm complexity, redundant ML/SHAP computations, blocking I/O, synchronous ReportLab PDF bottlenecks, memory allocations, connection pooling, and horizontal scale blockers.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F12-01** | **HIGH** | Algorithmic Complexity | `app/cleaner.py` | Nested quadratic $O(N \times M)$ comparison loop in 72-hour transaction reversal matching |
| **F12-02** | **HIGH** | ML / CPU Redundancy | `app/model.py`, `app/main.py` | Redundant double SHAP TreeExplainer calculation across both XGBoost models on every scoring request |
| **F12-03** | **MEDIUM** | Latency / Blocking I/O | `app/main.py`, `app/report.py` | Synchronous PDF generation adds 150–300ms latency to every scoring API response |
| **F12-04** | **MEDIUM** | Network Optimization | `app/consent.py` | Polling loop recreates `httpx.Client()` on every iteration, destroying HTTP Keep-Alive connection pooling |

---

## 3. Detailed Findings & Evidence

### Finding F12-01: Quadratic $O(N \times M)$ Loop in Transaction Reversal Detection
* **Severity:** **HIGH**
* **Evidence:**
  - `app/cleaner.py` lines 167-185 executes nested loops:
    ```python
    debits = [t for t in cleaned_txns if t["type"] == "DEBIT" and t["timestamp"]]
    credits = [t for t in cleaned_txns if t["type"] == "CREDIT" and t["timestamp"]]
    for debit in debits:
        for credit in credits:
            delta_hours = (credit["timestamp"] - debit["timestamp"]).total_seconds() / 3600.0
            if 0 <= delta_hours <= 72:
                ...
    ```
* **Impact:** For a borrower with 2,000 transactions (e.g. 1,500 debits and 500 credits), the nested loop executes $1,500 \times 500 = 750,000$ iterations sequentially in Python. This introduces high CPU spikes and latency during the data cleaning stage.
* **Affected Component:** `app/cleaner.py`
* **Recommended Fix:** Sort credits by timestamp and use a two-pointer sliding window or binary search (`bisect`) to evaluate only credits within the $[0, 72]$ hour window, reducing complexity from $O(N \times M)$ to $O(N \log M)$.
* **Verification:** Benchmark statement cleaning with 5,000 transactions and verify sub-10ms execution time.

---

### Finding F12-02: Redundant Double SHAP Computation on Every Request
* **Severity:** **HIGH**
* **Evidence:**
  - In `app/main.py` lines 233-234, 488-489, 623-624:
    ```python
    rationale = explain(feature_vector, top_n=3)
    shap_weights = explain_weights(feature_vector)
    ```
  - In `app/model.py` line 281: `explain()` internally calls `weights = explain_weights(feature_vector)`.
* **Impact:** For every single scoring request, SHAP tree traversal across both XGBoost models (`model_cibil` and `model_synthetic`) is executed twice. This wastes 50% of the CPU compute time spent on explainability.
* **Affected Component:** `app/model.py`, `app/main.py`
* **Recommended Fix:** Compute `shap_weights = explain_weights(feature_vector)` once and pass the resulting weights dictionary directly into `explain(weights=shap_weights, top_n=3)`.
* **Verification:** Benchmark model scoring latency and confirm a ~50% reduction in explainability execution time.

---

### Finding F12-03: Synchronous PDF Generation Blocking API Latency
* **Severity:** **MEDIUM**
* **Evidence:**
  - `POST /score` (lines 261-267) and `POST /sandbox/score` (lines 665-673) execute `generate_pdf()` synchronously before returning JSON results.
* **Impact:** Building multi-page ReportLab PDF documents involves canvas rendering, font metric calculations, and local disk writes, adding 150–300ms of synchronous latency to API clients that only required the structured JSON response payload.
* **Affected Component:** `app/main.py`, `app/report.py`
* **Recommended Fix:** Offload PDF generation to `BackgroundTasks` or generate PDF reports on-demand when `GET /score/{id}/report` is explicitly requested.
* **Verification:** Measure API response latency before and after backgrounding PDF generation.

---

### Finding F12-04: Polling Loop Connection Churn
* **Severity:** **MEDIUM**
* **Evidence:**
  - `app/consent.py` lines 473-476 recreates `with httpx.Client(...) as client:` inside a 40-attempt loop.
* **Impact:** Every polling attempt performs a complete TCP 3-way handshake and TLS negotiation (100–250ms per poll), causing significant network latency and wasting ephemeral socket descriptors.
* **Affected Component:** `app/consent.py`
* **Recommended Fix:** Reuse a single persistent `httpx.AsyncClient` session with Keep-Alive connection pooling across the polling lifecycle.
* **Verification:** Monitor TCP connection reuse via packet capture or debug logs to confirm zero connection tear-downs during polling.

---
*End of Phase 12 Audit.*

---

# PHASE 13 — BACKUP, RECOVERY AND DISASTER READINESS AUDIT

## 1. Scope & Objective

Evaluate business continuity architectures, Recovery Point Objectives (RPO), Recovery Time Objectives (RTO), persistence durability, model artifact replication, remote backup verification, disaster recovery runbooks, and failover mechanics.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F13-01** | **CRITICAL** | Durability & RPO/RTO | Global Data Layer | Ephemeral in-memory state leads to total data loss on failure; RPO is 100% loss and RTO is unbounded |
| **F13-02** | **HIGH** | Artifact Durability | `app/report.py` | Local disk PDF storage lacks off-site replication to cloud object storage (S3 / GCS / Supabase) |
| **F13-03** | **MEDIUM** | Model Provenance & DR | Root / Model Storage | ML model binaries (`.ubj`) exist only locally with no remote model registry or automated recovery mirror |
| **F13-04** | **MEDIUM** | Operations & Governance | Docs / Runbooks | Complete absence of Disaster Recovery documentation, restoration procedures, or failover runbooks |

---

## 3. Detailed Findings & Evidence

### Finding F13-01: Ephemeral State Resulting in Total Data Loss (Infinite RPO/RTO)
* **Severity:** **CRITICAL**
* **Evidence:**
  - `_score_store` in `app/main.py` and `_consent_date_ranges` in `app/consent.py` reside entirely in process RAM.
* **Impact:** Any unplanned container restart, crash, or node failure destroys all active consent sessions, customer records, and underwriting scores. The system possesses an **RPO of 100% data loss** and an **RTO that is effectively infinite** because lost state cannot be restored.
* **Affected Component:** Global Data Layer, `app/main.py`
* **Recommended Fix:** Migrate state to a managed relational database (PostgreSQL / Supabase) configured with continuous write-ahead logging (WAL) and automated point-in-time recovery (PITR) with an RPO < 5 minutes and RTO < 15 minutes.
* **Verification:** Execute database failover simulation and verify zero data loss upon container reboot.

---

### Finding F13-02: Ephemeral Local PDF Report Storage
* **Severity:** **HIGH**
* **Evidence:**
  - `app/report.py` line 187 writes PDF artifacts exclusively to local container disk (`./reports/{consent_id}.pdf`).
* **Impact:** In modern containerized or serverless hosting (Cloud Run, Kubernetes), container instances are ephemeral. When a container restarts, all generated PDF reports are destroyed, causing subsequent calls to `GET /score/{consent_id}/report` to return 404.
* **Affected Component:** `app/report.py`, `app/main.py`
* **Recommended Fix:** Upload generated PDF byte streams directly to durable, encrypted cloud object storage (S3 / GCS / Supabase Storage) with cross-region replication and pre-signed download URLs.
* **Verification:** Generate a report, terminate local container, launch a new container, and verify successful PDF retrieval from object storage.

---

### Finding F13-03: Absence of Remote ML Model Registry & Recovery Mirrors
* **Severity:** **MEDIUM**
* **Evidence:**
  - `model_cibil.ubj` and `model_synthetic.ubj` exist only as static files in the local git repository root.
* **Impact:** If model files become corrupted or fail to mount in production containers, the service crashes on startup with no automated failover to pull verified models from a remote registry.
* **Affected Component:** ML Pipeline, Model Storage
* **Recommended Fix:** Store versioned, immutable model binaries in cloud storage / ML model registry with SHA-256 integrity verification during container initialization.
* **Verification:** Remove local model files and assert container startup script successfully pulls and verifies models from remote storage.

---

### Finding F13-04: Absence of Disaster Recovery Runbooks
* **Severity:** **MEDIUM**
* **Evidence:**
  - No DR runbooks (`RUNBOOK.md`, `disaster_recovery.md`) exist in the codebase.
* **Impact:** In the event of a cloud region outage, data corruption incident, or credential compromise, operations teams have no documented recovery steps or target recovery objectives.
* **Affected Component:** Documentation / Operations
* **Recommended Fix:** Author a structured Disaster Recovery Plan covering backup restoration, failover DNS switching, credential rotation protocols, and escalation paths.
* **Verification:** Conduct a tabletop DR drill following the documented runbook.

---
*End of Phase 13 Audit.*

---

# PHASE 14 — DOCUMENTATION, PRIVACY AND DPDP/UX AUDIT

## 1. Scope & Objective

Evaluate statutory privacy mandates (Digital Personal Data Protection Act 2023), Data Principal rights (erasure, consent withdrawal), PII masking, API contract specifications (OpenAPI/Swagger), repository onboarding documentation, and report accessibility.

---

## 2. Findings Matrix

| Finding ID | Severity | Category | Component | Summary |
| :--- | :--- | :--- | :--- | :--- |
| **F14-01** | **HIGH** | Statutory Privacy / DPDP | `app/` Global | Complete absence of Data Principal Rights endpoints (Erasure, Consent Revocation, Data Export) required by DPDP Act 2023 |
| **F14-02** | **HIGH** | Onboarding & Governance | Root / Docs | Total absence of project `README.md`, setup instructions, architecture documentation, and environment configuration guides |
| **F14-03** | **MEDIUM** | API Specification | `app/main.py` | Route decorators omit HTTP error response schemas (`responses={...}`), leaving OpenAPI contracts incomplete |
| **F14-04** | **LOW** | UX / Resilience | `templates/` | External Plotly CDN dependency in HTML reports lacks Subresource Integrity (SRI) hashes and offline bundle fallbacks |

---

## 3. Detailed Findings & Evidence

### Finding F14-01: Missing Data Principal Rights Interfaces (DPDP Act 2023)
* **Severity:** **HIGH**
* **Evidence:**
  - The API contains no endpoints or workflows supporting borrower privacy rights:
    - Right to Erasure / Forgotten (`DELETE /borrower/{id}/data`)
    - Consent Revocation Event Processing (`POST /consent/revoke`)
    - Right to Data Portability / Summary (`GET /borrower/{id}/data-summary`)
* **Impact:** Non-compliance with the Digital Personal Data Protection (DPDP) Act 2023. Financial data fiduciaries must provide accessible technical mechanisms for data principals to withdraw consent and mandate the deletion of processed financial records.
* **Affected Component:** `app/main.py`, Global Data Layer
* **Recommended Fix:** Implement DPDP compliance endpoints allowing authenticated borrowers/tenants to revoke consent, trigger automated purging of associated records, and download processing summaries.
* **Verification:** Invoke `DELETE /borrower/{consent_id}` and assert that all associated scoring records, cached artifacts, and audit logs are sanitized/anonymized.

---

### Finding F14-02: Complete Absence of Project Documentation (`README.md`)
* **Severity:** **HIGH**
* **Evidence:**
  - No `README.md` file exists in the repository root.
* **Impact:** Engineers, DevOps staff, and security auditors have no documentation regarding system architecture, prerequisites, local setup instructions, `.env` variable definitions, testing procedures, or production deployment steps.
* **Affected Component:** Root / Documentation
* **Recommended Fix:** Author a comprehensive `README.md` covering:
  1. System Architecture & Dual-Model Blending
  2. Quickstart & Local Environment Setup
  3. Environment Variables Specification
  4. Docker & Production Deployment Instructions
  5. Test Execution & API Usage Examples.
* **Verification:** Follow the authored `README.md` step-by-step in a clean environment to verify end-to-end setup reproducibility.

---

### Finding F14-03: Incomplete OpenAPI Error Specifications
* **Severity:** **MEDIUM**
* **Evidence:**
  - Endpoints in `app/main.py` return `ErrorResponse` via `_error_response()` helper on 400/404/422/500, but route decorators do not declare `responses={400: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, ...}`.
* **Impact:** The automatically generated OpenAPI specification at `/docs` and `/openapi.json` only documents 200 OK responses. Client SDK generators and partner integration developers have no formal contract for error schemas.
* **Affected Component:** `app/main.py`
* **Recommended Fix:** Attach standard `responses={400: {"model": ErrorResponse}, ...}` mappings to all FastAPI endpoint decorators.
* **Verification:** Inspect `/openapi.json` and verify `ErrorResponse` component schemas are linked to all error status codes.

---

### Finding F14-04: External CDN Dependency Without SRI in HTML Reports
* **Severity:** **LOW**
* **Evidence:**
  - `templates/report_template.html` loads Plotly JavaScript from `https://cdn.plot.ly/plotly-2.35.2.min.js` without an `integrity` attribute or offline asset fallback.
* **Impact:** If the external CDN experiences downtime or is blocked by strict enterprise intranet firewalls, HTML report charts fail to render.
* **Affected Component:** `templates/report_template.html`
* **Recommended Fix:** Add Subresource Integrity (`integrity="sha384-..."`) and provide an optional local asset fallback for air-gapped deployments.
* **Verification:** Block CDN network requests in browser DevTools and verify report layout degrades gracefully.

---
*End of Phase 14 Audit.*

---

# PHASE 15 — FINAL PRODUCTION SCORECARD AND REMEDIATION ROADMAP

## 1. Executive Summary & Maturity Verdict

Across the 15-phase audit of the CreditSense thin-file credit decisioning engine, **72 distinct findings** were identified and logged:
- **Critical Blockers:** 3
- **High Severity:** 23
- **Medium Severity:** 33
- **Low Severity:** 13

### Overall Production Readiness Classification:
$$\mathbf{Functional\ /\ Advanced\ MVP\ \longrightarrow\ NOT\ Production\text{-}Ready}$$

*While the core ML dual-model architecture, feature extraction mathematics, and Setu AA client abstraction provide a strong foundation, the application cannot safely operate in a live production environment due to lack of persistence, missing endpoint authentication, concurrency race conditions, missing ReBIT JWS cryptographic signatures, and threadpool exhaustion hazards.*

---

## 2. 15-Dimension Production-Readiness Scorecard

| # | Dimension | Score (1–5) | Status | Key Blocker / Rationale |
| :---: | :--- | :---: | :---: | :--- |
| **1** | **Functional Correctness** | **3.0 / 5** | ⚠️ Needs Work | Shared mutable globals leak state across concurrent requests (F1-01); >15 zero floor clamps healthy thin files (F1-02). |
| **2** | **Architecture & Design** | **2.0 / 5** | ❌ Fragile | 12-Factor statelessness violated; CPU tasks block async event loops; high coupling to in-memory dictionaries. |
| **3** | **Database & Data Integrity** | **1.0 / 5** | 🚨 Critical | Complete absence of database; state lost on restart; non-compliance with RBI 5-year audit trail rules. |
| **4** | **API & Boundary Security** | **1.0 / 5** | 🚨 Critical | Zero authentication on scoring/report endpoints (BOLA); open `/debug/{id}` endpoint; no rate limiting. |
| **5** | **Security & Cryptography** | **2.0 / 5** | ❌ Fragile | Missing RBI ReBIT JWS detached signatures; plaintext raw bank statements dumped to disk in debug mode. |
| **6** | **Dependencies & Supply Chain** | **2.0 / 5** | ❌ Fragile | Missing `.dockerignore` risks leaking `.env` secrets into images; unpinned floating dependencies; root container execution. |
| **7** | **Code Quality & Maintainability** | **2.5 / 5** | ⚠️ Needs Work | 10-step scoring pipeline copy-pasted across 3 endpoints; monolithic 280-line function; inline test pollution. |
| **8** | **Testing & Mutation Coverage** | **2.0 / 5** | ❌ Fragile | Procedural scripts catch errors and exit 0 (masking CI failures); zero concurrency tests; missing test scripts. |
| **9** | **CI/CD & Release Safety** | **1.0 / 5** | 🚨 Critical | Zero automated CI workflows; manual deployments without rollback mechanisms; fragile regex release script. |
| **10** | **Reliability & Failure Handling**| **2.0 / 5** | ❌ Fragile | Synchronous polling starves AnyIO threadpool; missing container `/healthz` and `/readyz` probes. |
| **11** | **Observability & Operations** | **1.5 / 5** | ❌ Fragile | Zero correlation IDs (`X-Request-ID`); zero Prometheus metrics; plain-text unstructured logs. |
| **12** | **Performance & Scalability** | **2.5 / 5** | ⚠️ Needs Work | Quadratic $O(N \times M)$ reversal loop; duplicate SHAP calculations; synchronous PDF compilation on hot path. |
| **13** | **Disaster Readiness & DR** | **1.0 / 5** | 🚨 Critical | 100% data loss RPO and infinite RTO upon restart; ephemeral local PDF reports destroyed on container reboot. |
| **14** | **Documentation & DPDP/UX** | **2.0 / 5** | ❌ Fragile | Missing project `README.md`; missing DPDP Act 2023 Data Principal rights endpoints (Erasure, Revocation). |
| **15** | **Overall Production Score** | **2.0 / 5** | **MVP Quality** | **Requires systematic remediation before live pilot or production deployment.** |

---

## 3. Top 10 Critical Production Blockers (Ranked by Risk)

1. **Blocker 1 (Data Persistence & Durability — F3-01, F13-01):** Total absence of a persistent database layer; all state resides in ephemeral process RAM, causing total data loss on container restart.
2. **Blocker 2 (Broken Object-Level Authorization / BOLA — F4-01, F4-02):** Zero authentication or tenant authorization on `/score`, `/report/{id}`, `/score/{id}/report`, and public exposure of `/debug/{id}`.
3. **Blocker 3 (Cross-Request Concurrency State Contamination — F1-01):** Mutable module-level globals (`_last_income_detection`, `_last_score_was_floor`) leak data between concurrent users.
4. **Blocker 4 (Thin-File Underwriting Bias Clamping — F1-02):** Rule clamping vectors with $>15$ zeros unfairly assigns 300 ("Very High Risk") scores to creditworthy thin-file borrowers.
5. **Blocker 5 (Missing RBI ReBIT JWS Detached Signatures — F5-01):** Live production Setu AA and banking gateways will reject unsigned API payloads.
6. **Blocker 6 (Threadpool Starvation & Event Loop Blocking — F2-01, F10-01):** Synchronous 120s polling loops and CPU-bound ML tasks block worker threads and async event loops.
7. **Blocker 7 (Container Secret Leakage & Image Bloat — F6-01):** Missing `.dockerignore` copies `.env` secrets, git history, and 50MB+ datasets into Docker images.
8. **Blocker 8 (Test Harness Masking Failures with Exit Code 0 — F8-01, F8-03):** Scripted test runners swallow errors and return 0, reporting false green builds in CI.
9. **Blocker 9 (Complete Absence of Automated CI/CD Pipelines — F9-01):** No automated PR linting, typechecking, security scanning, or test execution gates.
10. **Blocker 10 (Statutory DPDP Act 2023 Non-Compliance — F14-01, F5-02):** Missing Data Principal rights endpoints (Erasure, Revocation) and plaintext statement dumps on disk.

---

## 4. Prioritized Step-by-Step Remediation Roadmap

```mermaid
graph TD
    M1["Milestone 1: Core Algorithmic, Concurrency & Bias Fixes<br/>(F1-01, F1-02, F1-03, F1-04, F1-05, F12-01, F12-02)"]
    M2["Milestone 2: Container Isolation, Secrets & API Security<br/>(F6-01, F4-01, F4-02, F4-03, F5-02, F5-03, F6-03)"]
    M3["Milestone 3: Architecture Refactoring & Pipeline Unification<br/>(F7-01, F2-01, F10-01, F12-03, F7-02, F7-04)"]
    M4["Milestone 4: Persistent Data Layer & 12-Factor Statelessness<br/>(F3-01, F3-04, F2-02, F13-01, F13-02)"]
    M5["Milestone 5: Regulatory Compliance & Cryptography<br/>(F5-01, F3-02, F14-01)"]
    M6["Milestone 6: Standardized Testing, Probes & CI/CD<br/>(F8-01, F8-02, F8-03, F9-01, F10-02, F14-02)"]
    M7["Milestone 7: SRE Observability & Operational Hardening<br/>(F11-01, F11-02, F11-03, F11-04, F10-03, F14-03)"]

    M1 --> M2 --> M3 --> M4 --> M5 --> M6 --> M7
```

---

## 5. Controlled Execution Protocol for Remediation

Per the central operating directive:
> **Inspect → Understand → Verify → Report → Prioritize → Fix one step → Verify again → Continue.**

For every proposed remediation milestone and step:
1. **Target Identification:** Declare exact files to create or modify.
2. **Scope of Change:** Specify minimal, surgical code diffs.
3. **Pre-Fix Verification:** Run isolated reproduction/verification command to demonstrate baseline state.
4. **Human-in-the-Loop Checkpoint:** Present proposed patch and **wait for explicit user approval before touching source code**.
5. **Execution & Post-Fix Verification:** Apply patch, run automated tests, assert regression-free pass, and update `AUDIT_FINDINGS.md`.

---
*End of Phase 15 — Full Audit Concluded.*

---

# PILOT REMEDIATION LOG (APPLIED)

The following immediate, high-priority fixes were applied to prepare CreditSense for the 500-borrower pilot deployment:

| Fix ID | Target Component | Description | Status |
| :--- | :--- | :--- | :--- |
| **P-01** | `app/main.py`, `app/config.py` | Locked down `/debug/{consent_id}` endpoint behind `debug=False` and `environment="production"` check (returns 404 in production). | **APPLIED & VERIFIED** |
| **P-02** | `app/model.py` | Changed zero-vector floor check from `> 15` to `== 20` (`is_zero_floor_vector()`) to eliminate bias against healthy thin-file borrowers. | **APPLIED & VERIFIED** |
| **P-03** | `app/model.py` | Made `explain()` and `explain_full()` thread-safe by inspecting input vector directly via `is_zero_floor_vector()` rather than mutable global state. | **APPLIED & VERIFIED** |
| **P-04** | `app/cleaner.py` | Refined `BOUNCE_KEYWORDS` and restricted bounce classification to DEBIT transactions, eliminating false positive bounces on tax returns and refunds. | **APPLIED & VERIFIED** |
| **P-05** | `app/features.py` | Converted `night_txn_ratio` calculation to Indian Standard Time (IST = UTC+05:30) so 9:00 AM IST morning transactions are not penalized. | **APPLIED & VERIFIED** |
| **P-06** | `app/features.py`, `app/enrichment.py` | Created pure, thread-safe `detect_income_meta()` function and removed cross-request reliance on mutable global `_last_income_detection`. | **APPLIED & VERIFIED** |
| **P-07** | `app/main.py` | Made `report_url` dynamically resolve `request.base_url` across `/score`, `/demo/score`, and `/sandbox/score`, and wrapped PDF generation in safe `try...except`. | **APPLIED & VERIFIED** |
| **P-08** | `.dockerignore` | Created `.dockerignore` file excluding `.env`, `.git`, datasets, and local virtual environments to prevent secret leakage and optimize build size. | **APPLIED & VERIFIED** |
| **P-09** | `tests/validate_setu_profiles.py` | Authored the missing test suite required by `validate_and_freeze.py` to ensure release validation gates pass cleanly. | **APPLIED & VERIFIED** |
















