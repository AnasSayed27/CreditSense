"""
CreditSense — Phase 2 Verification Script.

Feeds mock Setu FI JSON through cleaner.py and features.py.
Tests both happy path and malformed input.
"""

import json
import logging
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")

from app.cleaner import clean_fi_data
from app.features import extract_features, FEATURE_NAMES

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S"
)
logger = logging.getLogger("verification")

def run_happy_path():
    print("\n--- [TEST 1] Happy Path Verification ---")
    try:
        with open("mock_setu_data.json", "r") as f:
            raw_data = json.load(f)
        
        cleaned = clean_fi_data(raw_data)
        print(f"  Cleaned Transactions: {len(cleaned)}")
        
        vector = extract_features(cleaned)
        print(f"  Feature Vector Length: {len(vector)}")
        print(f"  Feature Vector Type : {type(vector).__name__}")
        
        print("\n  [Feature Values]")
        for i, (name, val) in enumerate(vector.items(), 1):
            print(f"    {i:02d}. {name:<26}: {val:,.4f}")
        
        # Validate names match canonical list
        names_match = list(vector.keys()) == FEATURE_NAMES
        print(f"\n  Names match FEATURE_NAMES: {names_match}")
            
        if len(vector) == 20 and names_match:
            print("  [PASS] Exactly 20 named features extracted.")
        else:
            print(f"  [FAIL] Expected 20 named features, got {len(vector)}, names_match={names_match}")

    except Exception as e:
        print(f"  [ERROR] Happy path failed: {e}")
        import traceback
        traceback.print_exc()

def run_malformed_path():
    print("\n--- [TEST 2] Malformed Input Verification ---")
    malformed_cases = [
        ({}, "Empty dict"),
        ({"data": []}, "Missing accounts"),
        ({"data": [{"fipID": "setu-fip-2", "accounts": [{"data": {}}]}]}, "Missing Transactions"),
        ({"data": [{"fipID": "setu-fip-2", "accounts": [{"data": {"account": {"transactions": {"transaction": [{"amount": "invalid"}]}}}}]}]}, "Invalid amount")
    ]
    
    for data, desc in malformed_cases:
        try:
            cleaned = clean_fi_data(data)
            vector = extract_features(cleaned)
            if len(vector) == 20 and list(vector.keys()) == FEATURE_NAMES:
                print(f"  [PASS] {desc}: Handled gracefully, 20 named features.")
            else:
                print(f"  [FAIL] {desc}: Unexpected output.")
        except Exception as e:
            print(f"  [FAIL] {desc}: Raised exception: {e}")

if __name__ == "__main__":
    print("CreditSense Phase 2 — Feature Engine Verification")
    run_happy_path()
    run_malformed_path()
    print("\nVerification Complete.")
