import json
import logging
import sys
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List
from collections import OrderedDict

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")

from app.cleaner import clean_fi_data
import app.features
from app.features import extract_features
from app.enrichment import (
    compute_bounce_timeline,
    compute_income_summary,
    compute_emi_summary,
    compute_data_freshness,
    compute_all_enrichment
)

# Mock FIDataResponse wrapper
class MockFIResult:
    def __init__(self, data):
        self.data = data

def run_tests():
    print("CreditSense Enrichment — Standalone Verification")
    print("==================================================")
    
    # 1. Load mock data
    try:
        with open("mock_setu_data.json", "r") as f:
            raw_data = json.load(f)
    except FileNotFoundError:
        print("[FAIL] mock_setu_data.json not found.")
        return

    cleaned = clean_fi_data(raw_data)
    
    # Run extract_features to populate _last_income_detection
    from app.features import extract_features
    _ = extract_features(cleaned)
    
    # Ensure income was actually detected in mock data for Test 2
    if not app.features._last_income_detection.get("detected"):
        print("  [INFO] Forcing detected income for test coverage...")
        app.features._last_income_detection.update({
            "detected": True,
            "method": "pattern",
            "estimated_monthly": 42000.0,
            "months_detected": 4
        })
    
    # --- TEST 1: Bounce Timeline ---
    print("\n[TEST 1] compute_bounce_timeline")
    res = compute_bounce_timeline(cleaned)
    required_keys = ["total_bounces", "bounce_events", "recent_bounces", "older_bounces"]
    all_keys = all(k in res for k in required_keys)
    print(f"  Structure: {'PASS' if all_keys else 'FAIL'}")
    
    # --- TEST 2: Income Summary (Rounding & Privacy) ---
    print("[TEST 2] compute_income_summary")
    res = compute_income_summary(cleaned)
    required_keys = ["formal_credits_detected", "detection_method", "months_with_income", "estimated_monthly_range", "days_since_last_income"]
    all_keys = all(k in res for k in required_keys)
    print(f"  Structure: {'PASS' if all_keys else 'FAIL'}")
    # Privacy check: Range string
    range_str = res["estimated_monthly_range"]
    print(f"  Range String: {range_str}")
    is_private = "₹" in range_str and "–" in range_str and "00" in range_str
    print(f"  Privacy Rules: {'PASS' if is_private else 'FAIL'}")
    
    # --- TEST 3: EMI Summary ---
    print("[TEST 3] compute_emi_summary")
    res = compute_emi_summary(cleaned)
    required_keys = ["detected_emi_transactions", "estimated_monthly_emi", "emi_to_income_ratio", "label"]
    all_keys = all(k in res for k in required_keys)
    print(f"  Structure: {'PASS' if all_keys else 'FAIL'}")
    print(f"  Label: {res['label']}")
    label_ok = "minimum detected" in res["label"].lower()
    print(f"  Label Check: {'PASS' if label_ok else 'FAIL'}")
    
    # --- TEST 4: Data Freshness ---
    print("[TEST 4] compute_data_freshness")
    fi_result = MockFIResult(raw_data.get("data", raw_data.get("fips", [])))
    res = compute_data_freshness(fi_result, "98765432-1234-abcd-efgh-0123456789ab")
    required_keys = ["scored_at", "data_fetched_via", "consent_id_masked", "accounts_linked", "transaction_history_months", "earliest_transaction", "latest_transaction"]
    all_keys = all(k in res for k in required_keys)
    print(f"  Structure: {'PASS' if all_keys else 'FAIL'}")
    # Privacy check: YYYY-MM only
    print(f"  Earliest: {res['earliest_transaction']}")
    print(f"  Latest:   {res['latest_transaction']}")
    date_format_ok = len(res["earliest_transaction"]) == 7 and "-" in res["earliest_transaction"]
    print(f"  Date Format: {'PASS' if date_format_ok else 'FAIL'}")
    
    # --- TEST 5: Orchestrator Isolation ---
    print("[TEST 5] compute_all_enrichment (Isolation)")
    report = compute_all_enrichment(cleaned, fi_result, "consent_123")
    all_res_keys = ["bounce_timeline", "income_summary", "emi_summary", "data_freshness"]
    all_present = all(k in report for k in all_res_keys)
    print(f"  Full Report Keys: {'PASS' if all_present else 'FAIL'}")
    
    # Inject a targeted failure into ONLY bounce_timeline, verify others still get real results
    print("  Simulating failure in bounce_timeline...")
    from unittest.mock import patch
    with patch("app.enrichment.compute_bounce_timeline", side_effect=RuntimeError("injected")):
        report_broken = compute_all_enrichment(cleaned, fi_result, "consent_123")
    
    bounce_isolated = report_broken.get("bounce_timeline") is None
    others_ok = all(report_broken.get(k) is not None for k in ["income_summary", "emi_summary", "data_freshness"])
    print(f"  Failure Isolation: {'PASS' if bounce_isolated and others_ok else 'FAIL'}")
    print(f"    bounce_timeline=None: {bounce_isolated}, others populated: {others_ok}")

    print("\nEnrichment verification complete.")

if __name__ == "__main__":
    run_tests()
