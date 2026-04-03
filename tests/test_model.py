"""
CreditSense — Phase 3 Model Verification Script.

Verifies model.ubj loads correctly, produces valid credit scores,
SHAP rationale excludes zero-filled features, and edge cases are handled.

Run:  python test_model.py
"""

import json
import logging
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + "/..")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger("test_model")

# Zero-filled features that must never appear in explanation
ZERO_FILLED = {"merchant_diversity", "upi_inflow_ratio", "night_txn_ratio"}


def main():
    from app.config import get_settings
    settings = get_settings()

    # ── Imports that trigger model loading ─────────────────────
    # app.model raises RuntimeError at import time if model.ubj is missing —
    # no need for a redundant os.path.exists check here.
    from app.cleaner import clean_fi_data
    from app.features import extract_features
    from app.model import score, explain, get_band, RATIONALE_MAP, FEATURE_ORDER

    # ══════════════════════════════════════════════════════════
    # TEST 1: Happy path — Mock Setu Data
    # ══════════════════════════════════════════════════════════
    print("\n--- [TEST 1] Happy Path — Mock Setu Data ---")
    try:
        with open("mock_setu_data.json", "r") as f:
            raw_data = json.load(f)

        cleaned = clean_fi_data(raw_data)
        vector = extract_features(cleaned)  # OrderedDict — model.py handles conversion

        credit_score = score(vector)
        band = get_band(credit_score)
        reasons = explain(vector, top_n=3)

        print(f"  Credit Score : {credit_score}")
        print(f"  Risk Band    : {band}")
        print(f"  Rationale ({len(reasons)} reasons):")
        for i, r in enumerate(reasons, 1):
            print(f"    {i}. {r}")

        # Assertions
        ok = True
        if not (300 <= credit_score <= 900):
            print(f"  [FAIL] Score {credit_score} out of 300–900 range.")
            ok = False
        if len(reasons) != 3:
            print(f"  [FAIL] Expected 3 reasons, got {len(reasons)}.")
            ok = False
        if any(r is None for r in reasons):
            print("  [FAIL] One or more reasons is None.")
            ok = False
        if ok:
            print("  [PASS] Score in range, 3 non-None reasons returned.")

    except Exception as e:
        print(f"  [ERROR] {e}")
        import traceback
        traceback.print_exc()

    # ══════════════════════════════════════════════════════════
    # TEST 2: Zero-filled features must not appear in explanation
    # ══════════════════════════════════════════════════════════
    print("\n--- [TEST 2] Zero-Filled Feature Exclusion ---")
    try:
        # Re-use vector from TEST 1
        reasons = explain(vector, top_n=3)

        # Map reason text back to feature names to check exclusion
        reason_set = set(reasons)
        leaked = []
        for feat_name in ZERO_FILLED:
            if feat_name in RATIONALE_MAP:
                pos_msg, neg_msg = RATIONALE_MAP[feat_name]
                if pos_msg in reason_set or neg_msg in reason_set:
                    leaked.append(feat_name)

        if leaked:
            print(f"  [FAIL] Zero-filled features leaked into rationale: {leaked}")
        else:
            print("  [PASS] No zero-filled features in explanation.")

    except Exception as e:
        print(f"  [ERROR] {e}")

    # ══════════════════════════════════════════════════════════
    # TEST 3: Zero vector (edge case)
    # ══════════════════════════════════════════════════════════
    print("\n--- [TEST 3] Zero Vector (edge case) ---")
    try:
        zero_vector = [0.0] * 20
        credit_score = score(zero_vector)
        band = get_band(credit_score)
        reasons = explain(zero_vector, top_n=3)

        print(f"  Credit Score : {credit_score}")
        print(f"  Risk Band    : {band}")
        print(f"  Rationale ({len(reasons)} reasons):")
        for i, r in enumerate(reasons, 1):
            print(f"    {i}. {r}")

        ok = True
        if not (300 <= credit_score <= 900):
            print(f"  [FAIL] Score {credit_score} out of 300–900 range.")
            ok = False
        if band != "Very High Risk":
            print(f"  [FAIL] Zero vector must score Very High Risk, got: {band}")
            ok = False
        if len(reasons) != 3:
            print(f"  [FAIL] Expected 3 reasons, got {len(reasons)}.")
            ok = False
        if any(r is None for r in reasons):
            print("  [FAIL] One or more reasons is None.")
            ok = False
        if ok:
            print("  [PASS] Zero vector handled gracefully.")

    except Exception as e:
        print(f"  [ERROR] Zero vector crashed: {e}")
        import traceback
        traceback.print_exc()

    print("\nModel verification complete.")


if __name__ == "__main__":
    main()
