"""
CreditSense — Automated Post-Remediation Verification Test Suite.
Validates all pilot remediations using standard library unit testing.
"""

import sys
import os
import types
import unittest
from datetime import datetime, timezone, timedelta
from collections import OrderedDict
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# ---------------------------------------------------------------------------
# Lightweight test stubs for C-extension dependencies if not installed
# ---------------------------------------------------------------------------
try:
    import numpy as np
except ImportError:
    class DummyArray(list):
        def __init__(self, data):
            super().__init__(data)
            self.shape = (1, len(data)) if isinstance(data, list) and (not data or not isinstance(data[0], list)) else (len(data), len(data[0]) if data else 0)
        def reshape(self, *a):
            return self
        def __abs__(self):
            return DummyArray([abs(x) for x in self])
        def __lt__(self, other):
            return DummyArray([x < other for x in self])
        def __getitem__(self, item):
            if isinstance(item, tuple):
                cols = item[1]
                return DummyArray([self[0][c] for c in cols])
            return super().__getitem__(item)

    mock_np = types.ModuleType("numpy")
    mock_np.float64 = float
    mock_np.ndarray = DummyArray
    mock_np.array = lambda x, **kw: DummyArray(x)
    mock_np.zeros = lambda n: DummyArray([0.0] * (n if isinstance(n, int) else n[0]))
    mock_np.sum = lambda x: sum(x) if isinstance(x, (list, DummyArray)) else x
    mock_np.abs = lambda x: DummyArray([abs(v) for v in x]) if isinstance(x, (list, DummyArray)) else abs(x)
    mock_np.all = lambda x: all(x) if isinstance(x, (list, DummyArray)) else bool(x)
    mock_np.mean = lambda x: sum(x) / len(x) if x else 0.0
    mock_np.std = lambda x: 0.0
    mock_np.arange = lambda n: list(range(n))
    mock_np.polyfit = lambda x, y, deg: [0.0, 0.0]
    sys.modules["numpy"] = mock_np

try:
    import xgboost as xgb
except ImportError:
    mock_xgb = types.ModuleType("xgboost")
    class MockBooster:
        def load_model(self, *a, **k): pass
        def predict(self, *a, **k): return [0.5]
    mock_xgb.Booster = MockBooster
    mock_xgb.DMatrix = lambda *a, **k: None
    sys.modules["xgboost"] = mock_xgb

try:
    import shap
except ImportError:
    mock_shap = types.ModuleType("shap")
    class MockTreeExplainer:
        def __init__(self, *a, **k): pass
        def shap_values(self, *a, **k): return [[0.0] * 20]
    mock_shap.TreeExplainer = MockTreeExplainer
    sys.modules["shap"] = mock_shap

try:
    import pydantic_settings
except ImportError:
    mock_ps = types.ModuleType("pydantic_settings")
    class MockBaseSettings:
        setu_client_id: str = "test-id"
        setu_client_secret: str = "test-secret"
        setu_product_instance_id: str = "test-prod"
        setu_webhook_secret: str = "test-webhook"
        setu_base_url: str = "https://fiu-sandbox.setu.co"
        model_cibil_path: str = "model_cibil.ubj"
        model_synthetic_path: str = "model_synthetic.ubj"
        blend_weight_cibil: float = 0.6
        blend_weight_synthetic: float = 0.4
        environment: str = "production"
        debug: bool = False
        def __init__(self, **kw):
            for k, v in kw.items():
                setattr(self, k, v)
    mock_ps.BaseSettings = MockBaseSettings
    sys.modules["pydantic_settings"] = mock_ps


class TestPilotRemediation(unittest.TestCase):

    def test_01_thin_file_score_floor_logic(self):
        """P-02: Test that 16-zero thin-file vectors are NOT clamped to 300."""
        from app.model import is_zero_floor_vector

        # All 20 zeros -> Floor clamped
        all_zero_vector = [0.0] * 20
        self.assertTrue(
            is_zero_floor_vector(all_zero_vector),
            "All-zero vector must be detected as floor vector.",
        )

        # Thin-file borrower: 16 zeros, 4 positive features (inflow, balance, counts)
        thin_file_vector = [
            45000.0,  # avg_monthly_inflow
            0.0,      # income_cv
            0.0,      # salary_consistency
            0.0,      # ecs_bounce_count
            12000.0,  # eom_balance_avg
            0.0,      # eom_balance_min
            0.0,      # recurring_debit_count
            0.0,      # cash_withdrawal_ratio
            0.0,      # merchant_diversity
            0.0,      # upi_inflow_ratio
            0.0,      # debit_to_credit_ratio
            0.0,      # balance_trend
            0.0,      # large_credit_count
            0.0,      # night_txn_ratio
            0.0,      # refund_count
            0.0,      # avg_monthly_outflow
            0.0,      # months_with_zero_balance
            0.0,      # inflow_trend
            5.0,      # credit_count
            12.0,     # debit_count
        ]
        # Total zeros = 16 out of 20
        self.assertFalse(
            is_zero_floor_vector(thin_file_vector),
            "Thin-file borrower with 16 zeros and positive inflow must NOT be clamped.",
        )

    def test_02_thread_safe_explanations(self):
        """P-03: Test that explain() and explain_full() check the vector directly."""
        from app.model import explain, explain_full

        all_zero_vector = [0.0] * 20
        reasons = explain(all_zero_vector, top_n=3)
        self.assertEqual(len(reasons), 3)
        self.assertIn("Insufficient transaction history", reasons[0])

        full_reasons = explain_full(all_zero_vector)
        self.assertEqual(len(full_reasons), 3)
        self.assertIn("Insufficient transaction history", full_reasons[0])

    def test_03_bounce_detection_excludes_refunds_and_tax_returns(self):
        """P-04: Test that credit refunds and tax returns are never flagged as bounces."""
        from app.cleaner import clean_fi_data

        mock_payload = {
            "data": [
                {
                    "fipID": "FIP-TEST",
                    "accounts": [
                        {
                            "maskedAccNumber": "XXXX1234",
                            "data": {
                                "account": {
                                    "transactions": {
                                        "transaction": [
                                            {
                                                "txnId": "TXN-001",
                                                "amount": "15000.00",
                                                "type": "CREDIT",
                                                "narration": "INCOME TAX RETURN REFUND AY 2024-25",
                                                "transactionTimestamp": "2026-03-01T10:00:00Z",
                                                "currentBalance": "50000.00",
                                            },
                                            {
                                                "txnId": "TXN-002",
                                                "amount": "2500.00",
                                                "type": "CREDIT",
                                                "narration": "AMAZON PURCHASE RETURN REFUND",
                                                "transactionTimestamp": "2026-03-05T12:00:00Z",
                                                "currentBalance": "52500.00",
                                            },
                                            {
                                                "txnId": "TXN-003",
                                                "amount": "450.00",
                                                "type": "DEBIT",
                                                "narration": "NACH RTN CHARGES / DISHONOUR PENALTY",
                                                "transactionTimestamp": "2026-03-10T09:00:00Z",
                                                "currentBalance": "52050.00",
                                            },
                                        ]
                                    }
                                }
                            },
                        }
                    ],
                }
            ]
        }

        cleaned = clean_fi_data(mock_payload)
        self.assertEqual(len(cleaned), 3)

        # TXN-001 (Income Tax Return Credit) -> Must NOT be bounce
        tax_txn = next(t for t in cleaned if t["txn_id"] == "TXN-001")
        self.assertFalse(
            tax_txn["is_bounce"],
            "Income tax return credit must NOT be flagged as bounce.",
        )

        # TXN-002 (Purchase Return Refund Credit) -> Must NOT be bounce
        refund_txn = next(t for t in cleaned if t["txn_id"] == "TXN-002")
        self.assertFalse(
            refund_txn["is_bounce"],
            "Purchase return refund credit must NOT be flagged as bounce.",
        )

        # TXN-003 (NACH Return Fee Debit) -> MUST be flagged as bounce fee
        bounce_txn = next(t for t in cleaned if t["txn_id"] == "TXN-003")
        self.assertTrue(
            bounce_txn["is_bounce"],
            "NACH return charges debit MUST be flagged as bounce.",
        )
        self.assertEqual(bounce_txn["bounce_type"], "fee")

    def test_04_timezone_conversion_ist_for_night_transactions(self):
        """P-05: Test that night_txn_ratio converts UTC to IST properly."""
        from app.features import extract_features

        # 03:30 UTC = 09:00 AM IST (Morning) -> Must NOT be night txn
        # 17:30 UTC = 11:00 PM IST (Night)   -> MUST be night txn
        morning_txn = {
            "txn_id": "TXN-MORN",
            "amount": 250.0,
            "type": "DEBIT",
            "narration": "UPI/SWIGGY/BREAKFAST",
            "timestamp": datetime(2026, 3, 15, 3, 30, 0, tzinfo=timezone.utc),  # 9:00 AM IST
            "balance": 10000.0,
            "is_bounce": False,
            "is_salary": False,
            "mode": "UPI",
        }

        night_txn = {
            "txn_id": "TXN-NIGHT",
            "amount": 500.0,
            "type": "DEBIT",
            "narration": "UPI/LATE_NIGHT/ORDER",
            "timestamp": datetime(2026, 3, 15, 17, 30, 0, tzinfo=timezone.utc),  # 11:00 PM IST
            "balance": 9500.0,
            "is_bounce": False,
            "is_salary": False,
            "mode": "UPI",
        }

        # Statement with only morning transaction
        features_morning = extract_features([morning_txn])
        self.assertEqual(
            features_morning["night_txn_ratio"],
            0.0,
            "09:00 AM IST transaction must have night_txn_ratio == 0.0",
        )

        # Statement with only night transaction
        features_night = extract_features([night_txn])
        self.assertEqual(
            features_night["night_txn_ratio"],
            1.0,
            "11:00 PM IST transaction must have night_txn_ratio == 1.0",
        )

    def test_05_thread_safe_income_and_emi_detection(self):
        """P-06: Test pure detect_income_meta and enrichment calculations."""
        from app.features import detect_income_meta
        from app.enrichment import compute_income_summary, compute_emi_summary

        salaried_txns = [
            {
                "txn_id": f"SAL-{i}",
                "amount": 50000.0,
                "type": "CREDIT",
                "narration": "SALARY CREDIT INFOSYS LTD",
                "timestamp": datetime(2026, i, 1, 10, 0, tzinfo=timezone.utc),
                "balance": 60000.0,
                "is_bounce": False,
                "is_salary": True,
                "mode": "NEFT",
            }
            for i in range(1, 4)
        ]

        # Add EMI debit
        salaried_txns.append({
            "txn_id": "EMI-01",
            "amount": 15000.0,
            "type": "DEBIT",
            "narration": "NACH HDFC HOME LOAN EMI",
            "timestamp": datetime(2026, 3, 5, 10, 0, tzinfo=timezone.utc),
            "balance": 45000.0,
            "is_bounce": False,
            "is_salary": False,
            "mode": "NACH",
        })

        income_meta = detect_income_meta(salaried_txns)
        self.assertTrue(income_meta["detected"])
        self.assertIn(income_meta["method"], ["keyword", "pattern"])
        self.assertEqual(income_meta["months_detected"], 3)

        income_summary = compute_income_summary(salaried_txns)
        self.assertTrue(income_summary["formal_credits_detected"])
        self.assertEqual(income_summary["months_with_income"], 3)

        emi_summary = compute_emi_summary(salaried_txns)
        self.assertEqual(emi_summary["detected_emi_transactions"], 1)
        self.assertEqual(emi_summary["estimated_monthly_emi"], 15000.0)

    def test_06_dockerignore_created(self):
        """P-08: Verify .dockerignore exists and excludes secrets."""
        dockerignore_path = Path(__file__).resolve().parent.parent / ".dockerignore"
        self.assertTrue(dockerignore_path.exists(), ".dockerignore must exist on disk.")
        content = dockerignore_path.read_text(encoding="utf-8")
        self.assertIn(".env", content)
        self.assertIn("data/", content)
        self.assertIn("reports/*.pdf", content)


if __name__ == "__main__":
    unittest.main(verbosity=2)
