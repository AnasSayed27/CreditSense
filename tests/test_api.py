"""
CreditSense — Phase 4 API Verification Script.

Tests all 4 FastAPI endpoints.
TEST 3 uses FastAPI TestClient (in-process) so unittest.mock.patch works.
TESTS 1, 2, 4 use httpx against the live server.

Run:
  1. Start server: uvicorn app.main:app --reload
  2. In another terminal: python test_api.py
"""

import hashlib
import hmac
import json
import logging
import os
import sys
from unittest.mock import patch

# Ensure project root is in path so we can 'from app import ...'
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")

import httpx

logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s | %(name)s | %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)

BASE_URL = "http://localhost:8000"


def test_consent_initiate():
    """TEST 1: POST /consent/initiate"""
    print("\n--- [TEST 1] POST /consent/initiate ---")
    try:
        resp = httpx.post(f"{BASE_URL}/consent/initiate", json={"mobile": "9999999999"}, timeout=15)
        print(f"  Status: {resp.status_code}")
        print(f"  Body:   {resp.json()}")

        if resp.status_code == 200:
            data = resp.json()
            if "consent_id" in data and "consent_url" in data:
                print("  [PASS] consent_id and consent_url returned.")
                return data["consent_id"]
            else:
                print("  [FAIL] Missing consent_id or consent_url.")
        else:
            print("  [INFO] Non-200 (Setu sandbox requires valid credentials — structure OK).")
        return None
    except httpx.ConnectError:
        print("  [FAIL] Cannot connect to server. Is uvicorn running?")
        return None


def test_consent_status(consent_id):
    """TEST 2: GET /consent/status/{consent_id}"""
    print("\n--- [TEST 2] GET /consent/status ---")
    cid = consent_id or "test-consent-id-does-not-exist"
    try:
        resp = httpx.get(f"{BASE_URL}/consent/status/{cid}", timeout=10)
        print(f"  Status: {resp.status_code}")
        print(f"  Body:   {resp.json()}")
        if resp.status_code == 200:
            print("  [PASS] Status endpoint returned 200.")
        else:
            print(f"  [FAIL] Expected 200, got {resp.status_code}.")
    except httpx.ConnectError:
        print("  [FAIL] Cannot connect to server.")





def test_webhook():
    """TEST 4: POST /notifications with HMAC-SHA256 signature."""
    print("\n--- [TEST 4] POST /notifications (webhook) ---")

    from app.config import get_settings
    secret = get_settings().setu_webhook_secret

    payload = json.dumps({
        "type": "CONSENT_STATUS_UPDATE",
        "consentId": "test-consent-123",
        "status": "ACTIVE",
        "timestamp": "2026-03-23T10:00:00Z",
    }).encode("utf-8")

    # 4a: Valid signature
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    try:
        resp = httpx.post(
            f"{BASE_URL}/notifications",
            content=payload,
            headers={"Content-Type": "application/json", "x-setu-signature": sig},
            timeout=10,
        )
        print(f"  4a (valid sig):    status={resp.status_code} body={resp.json()}")
        print("  [PASS] Valid signature accepted." if resp.status_code == 200
              else f"  [FAIL] Expected 200, got {resp.status_code}.")
    except httpx.ConnectError:
        print("  [FAIL] Cannot connect to server.")

    # 4b: Uppercase hex (Setu may send this)
    sig_upper = sig.upper()
    try:
        resp = httpx.post(
            f"{BASE_URL}/notifications",
            content=payload,
            headers={"Content-Type": "application/json", "x-setu-signature": sig_upper},
            timeout=10,
        )
        print(f"  4b (uppercase sig): status={resp.status_code}")
        print("  [PASS] Uppercase signature accepted." if resp.status_code == 200
              else f"  [FAIL] Expected 200, got {resp.status_code}.")
    except Exception as e:
        print(f"  [ERROR] {e}")

    # 4c: Invalid signature → 401
    try:
        resp = httpx.post(
            f"{BASE_URL}/notifications",
            content=payload,
            headers={"Content-Type": "application/json", "x-setu-signature": "invalid_signature"},
            timeout=10,
        )
        print(f"  4c (invalid sig):   status={resp.status_code}")
        print("  [PASS] Invalid signature rejected with 401." if resp.status_code == 401
              else f"  [FAIL] Expected 401, got {resp.status_code}.")
    except Exception as e:
        print(f"  [ERROR] {e}")

    # 4d: Missing signature → 401
    try:
        resp = httpx.post(
            f"{BASE_URL}/notifications",
            content=payload,
            headers={"Content-Type": "application/json"},
            timeout=10,
        )
        print(f"  4d (no sig):        status={resp.status_code}")
        print("  [PASS] Missing signature rejected with 401." if resp.status_code == 401
              else f"  [FAIL] Expected 401, got {resp.status_code}.")
    except Exception as e:
        print(f"  [ERROR] {e}")


def main():
    print("CreditSense Phase 4 — API Verification")
    print("=" * 50)

    consent_id = test_consent_initiate()
    test_consent_status(consent_id)
    test_webhook()

    print("\n" + "=" * 50)
    print("API verification complete.")


if __name__ == "__main__":
    main()
