"""
CreditSense — End-to-end consent flow verification script.

Runs the full pipeline against Setu's AA sandbox:
  1. Authenticate (get Bearer token)
  2. Create consent request
  3. Wait for user to approve via redirect URL
  4. Poll consent status until ACTIVE
  5. Create data session
  6. Fetch FI data
  7. Print sanitized summary (never raw JSON or sensitive data)

Usage:
    cd d:\\CreditSense
    venv\\Scripts\\activate
    python test_consent_flow.py
"""

import os
import sys
import logging

# Ensure project root is in path so we can 'from app import ...'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")
from datetime import datetime, timezone
from app.schemas import DateRange, ErrorResponse
from app.config import get_settings
from app.consent import (
    check_consent_status,
    create_consent_request,
    create_data_session,
    fetch_fi_data,
    get_access_token,
)

# Configure logging — only timestamps, IDs, status, latency, error type.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger("test_consent_flow")


def _print_separator() -> None:
    """Prints a visual separator line."""
    print(f"\n{'='*60}")


def _abort(message: str) -> None:
    """Logs error and exits with failure code."""
    logger.error(message)
    _print_separator()
    print(f"ABORTED: {message}")
    sys.exit(1)


def _print_fi_summary(fi_data: list) -> None:
    """Prints a sanitized summary of FI data — field names and counts only, never raw values."""
    print("\n--- FI Data Summary (sanitized) ---")
    print(f"  Total FIP entries: {len(fi_data)}")

    for i, fip_entry in enumerate(fi_data):
        print(f"\n  [FIP {i + 1}]")
        if isinstance(fip_entry, dict):
            # Print only structure, never raw account/transaction data.
            for key in fip_entry:
                value = fip_entry[key]
                if isinstance(value, list):
                    print(f"    {key}: {len(value)} items")
                elif isinstance(value, dict):
                    print(f"    {key}: {len(value)} fields")
                else:
                    # Only print non-sensitive metadata fields.
                    safe_keys = {"fipId", "fipName", "linkRefNumber", "maskedAccNumber", "type", "status"}
                    if key in safe_keys:
                        print(f"    {key}: {value}")
                    else:
                        print(f"    {key}: <present>")

            # Drill into accounts if present.
            accounts = fip_entry.get("Accounts", fip_entry.get("accounts", []))
            if isinstance(accounts, list):
                print(f"    Accounts found: {len(accounts)}")
                for j, acct in enumerate(accounts):
                    if isinstance(acct, dict):
                        txns = acct.get("Transactions", acct.get("transactions", {}))
                        if isinstance(txns, dict):
                            txn_list = txns.get("Transaction", txns.get("transaction", []))
                            print(f"      Account {j + 1}: {len(txn_list)} transactions")
                        elif isinstance(txns, list):
                            print(f"      Account {j + 1}: {len(txns)} transactions")
                        else:
                            print(f"      Account {j + 1}: transaction data present")
    print("--- End FI Data Summary ---\n")


def main() -> None:
    """Runs the full consent flow end-to-end and prints results to terminal."""
    _print_separator()
    print("CreditSense — Consent Flow Verification")
    print("Target: Setu AA Sandbox")
    _print_separator()

    # ------------------------------------------------------------------
    # Step 1: Load settings and verify .env
    # ------------------------------------------------------------------
    print("\n[1/7] Loading settings from .env ...")
    settings = get_settings()
    print(f"  Base URL : {settings.setu_base_url}")
    print(f"  Token URL: {settings.setu_token_url}")
    print(f"  Client ID: {'*' * (len(settings.setu_client_id) - 4)}{settings.setu_client_id[-4:]}")
    print("  [OK] Settings loaded.")

    # ------------------------------------------------------------------
    # Step 2: Authenticate
    # ------------------------------------------------------------------
    print("\n[2/7] Authenticating with Setu ...")
    token = get_access_token()
    if not token:
        _abort("Failed to obtain access token. Check credentials in .env.")
    print(f"  Token: {'*' * 20}...{token[-6:]}")
    print("  [OK] Authenticated successfully.")

    # ------------------------------------------------------------------
    # Step 3: Create consent request
    # ------------------------------------------------------------------
    print("\n[3/7] Creating consent request ...")
    print("  NOTE: Onemoney AA will send a REAL OTP to this number.")
    print("  After approval, use Setu FIP-2 for linking (static OTP: 123456).\n")
    mobile = input("  Enter your mobile number (10 digits): ").strip()

    if not mobile or len(mobile) < 10 or not mobile.isdigit():
        _abort("Invalid mobile number. Must be exactly 10 digits and contain only numbers.")

    now = datetime.now(timezone.utc)
    # We define the range once and reuse it for the data session.
    data_range = DateRange(
        **{"from": "2023-01-01T00:00:00Z", "to": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    )

    print(f"  Creating consent for mobile ending ...{mobile[-4:]}")
    consent_result = create_consent_request(mobile, data_range=data_range)

    if isinstance(consent_result, ErrorResponse):
        _abort(f"Consent creation failed: {consent_result.error_code} — {consent_result.error_message}")

    print(f"  Consent ID: {consent_result.id}")
    print(f"  Status    : {consent_result.status}")
    print(f"  [OK] Consent created.")

    # ------------------------------------------------------------------
    # Step 4: User approval
    # ------------------------------------------------------------------
    print("\n[4/7] Requesting user approval ...")
    _print_separator()
    print("ACTION REQUIRED — Approve the consent in your browser:\n")
    print(f"  {consent_result.url}\n")
    print("  Step A: Enter the REAL OTP sent to your phone by Onemoney AA")
    print("  Step B: Select 'Setu FIP-2' (NOT 'Setu FIP')")
    print("  Step C: Enter static OTP: 123456 for Setu FIP-2")
    print("  Step D: Link accounts and approve the consent")
    _print_separator()
    input("\nPress ENTER after approving the consent in the browser ...")

    # ------------------------------------------------------------------
    # Step 5: Poll consent status
    # ------------------------------------------------------------------
    print("\n[5/7] Polling consent status (sandbox-only shortcut) ...")
    status_result = check_consent_status(
        consent_result.id, poll_interval=3, max_polls=100,
    )

    if isinstance(status_result, ErrorResponse):
        _abort(f"Consent status check failed: {status_result.error_code} — {status_result.error_message}")

    print(f"  Status: {status_result.status}")

    if status_result.status != "ACTIVE":
        _abort(f"Consent was not approved. Final status: {status_result.status}")
    print("  [OK] Consent is ACTIVE.")

    # ------------------------------------------------------------------
    # Step 6: Create data session
    # ------------------------------------------------------------------
    print("\n[6/7] Creating data session ...")
    # Use the EXACT range requested in the consent to avoid 400 Out of Range errors.
    session_result = create_data_session(
        consent_result.id, data_range=data_range
    )

    if isinstance(session_result, ErrorResponse):
        _abort(f"Session creation failed: {session_result.error_code} — {session_result.error_message}")

    print(f"  Session ID: {session_result.id}")
    print(f"  Status    : {session_result.status}")
    print("  [OK] Data session created.")

    # ------------------------------------------------------------------
    # Step 7: Fetch FI data
    # ------------------------------------------------------------------
    print("\n[7/7] Fetching FI data (sandbox-only polling) ...")
    fi_result = fetch_fi_data(session_result.id, poll_interval=3, max_polls=60)

    if isinstance(fi_result, ErrorResponse):
        _abort(f"FI data fetch failed: {fi_result.error_code} — {fi_result.error_message}")

    print(f"  Fetch status: {fi_result.status}")
    print(f"  Data entries: {len(fi_result.data)}")
    print("  [OK] FI data received.")

    # ------------------------------------------------------------------
    # Print sanitized summary
    # ------------------------------------------------------------------
    _print_fi_summary(fi_result.data)

    _print_separator()
    print("CONSENT FLOW VERIFICATION COMPLETE")
    print("All 7 steps passed. Mock bank statement data fetched successfully.")
    print("No sensitive data was logged and no files were written to disk.")
    _print_separator()


if __name__ == "__main__":
    main()
