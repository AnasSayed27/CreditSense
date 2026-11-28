"""
CreditSense — Validation of Archetype Profiles (Setu FIP-2 Format).
Used as a verification check in validate_and_freeze.py.
"""

import os
import sys
import json
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.cleaner import clean_fi_data
from app.features import extract_features
from app.model import score, get_risk_band, explain


def main():
    print("=" * 60)
    print("Setu Archetype Profile Validation")
    print("=" * 60)

    fixtures = [
        {
            "name": "Stable Salaried",
            "path": "raw_test/stable_income_strict.json",
            "min_score": 750,
            "max_score": 900,
            "expected_band": "Very Low Risk",
        },
        {
            "name": "Gig Worker",
            "path": "raw_test/gig_worker_strict.json",
            "min_score": 550,
            "max_score": 720,
            "expected_band": "Moderate Risk",
        },
        {
            "name": "Bounce-Heavy Defaulter",
            "path": "raw_test/high_risk_strict.json",
            "min_score": 300,
            "max_score": 350,
            "expected_band": "Very High Risk",
        },
    ]

    all_passed = True
    pass_count = 0

    for fixture in fixtures:
        filepath = fixture["path"]
        if not os.path.exists(filepath):
            print(f"[FAIL] Fixture not found: {filepath}")
            all_passed = False
            continue

        try:
            with open(filepath, "r", encoding="utf-8") as f:
                raw_data = json.load(f)

            cleaned = clean_fi_data(raw_data)
            features = extract_features(cleaned)
            s = score(features)
            band = get_risk_band(s)
            rationale = explain(features, top_n=2)

            print(f"\nProfile: {fixture['name']}")
            print(f"  Transactions cleaned: {len(cleaned)}")
            print(f"  Computed Score:       {s} ({band})")
            print(f"  Top Rationale:        {rationale}")

            # Check 1: Score range
            if fixture["min_score"] <= s <= fixture["max_score"]:
                print(f"  [PASS] Score {s} within [{fixture['min_score']}, {fixture['max_score']}]")
                pass_count += 1
            else:
                print(f"  [FAIL] Score {s} out of bounds [{fixture['min_score']}, {fixture['max_score']}]")
                all_passed = False

            # Check 2: Transactions valid
            if len(cleaned) > 0:
                print(f"  [PASS] Cleaned transactions valid ({len(cleaned)} txns)")
                pass_count += 1
            else:
                print(f"  [FAIL] Zero cleaned transactions")
                all_passed = False

        except Exception as exc:
            print(f"[FAIL] Exception testing {fixture['name']}: {exc}")
            all_passed = False

    print("\n" + "=" * 60)
    print(f"Summary: {fixture['name']} validation complete. Passes: {pass_count}")
    print("=" * 60)

    # Summary table formatted for regex parsing by validate_and_freeze.py
    print("\nArchetype Summary Table:")
    for fixture in fixtures:
        if os.path.exists(fixture["path"]):
            with open(fixture["path"], "r", encoding="utf-8") as f:
                raw = json.load(f)
            c = clean_fi_data(raw)
            feat = extract_features(c)
            sc = score(feat)
            print(f"{fixture['name']:<25} Score: {sc}  Band: {get_risk_band(sc)}")

    if not all_passed or pass_count < 6:
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
