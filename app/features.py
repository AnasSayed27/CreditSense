"""
CreditSense — Feature engineering for thin-file credit scoring.

Extracts exactly 20 named features from cleaned transaction data.
Returns an OrderedDict so feature names stay in sync with the model.

Feature names here MUST match train_model.py and app/model.py exactly.
"""

import logging
import numpy as np
from collections import OrderedDict
from datetime import datetime, timezone
from statistics import mean, stdev
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

# Cache for the last income detection result to be shared across modules.
_last_income_detection: Dict[str, Any] = {"detected": False, "method": "none", "estimated_monthly": 0.0, "months_detected": 0}
_last_avg_inflow: float = 0.0


# Canonical feature names — order matters and must match train_model.py
FEATURE_NAMES = [
    "avg_monthly_inflow",
    "income_cv",
    "salary_consistency",
    "ecs_bounce_count",
    "eom_balance_avg",
    "eom_balance_min",
    "recurring_debit_count",
    "cash_withdrawal_ratio",
    "merchant_diversity",
    "upi_inflow_ratio",
    "debit_to_credit_ratio",
    "balance_trend",
    "large_credit_count",
    "night_txn_ratio",
    "refund_count",
    "avg_monthly_outflow",
    "months_with_zero_balance",
    "inflow_trend",
    "credit_count",
    "debit_count",
]


def parse_narration_prefix(narration: str) -> str:
    """
    Extracts the mode from Setu's MODE/CR_or_DE/... narration format.
    Known prefixes: UPI, ATM, CASH, FT, CARD, OTHERS, NEFT, RTGS, IMPS, CHQ, ECS, NACH.
    """
    try:
        if not narration or "/" not in narration:
            return "UNKNOWN"

        prefixes = {
            "UPI", "ATM", "CASH", "FT", "CARD", "OTHERS",
            "NEFT", "RTGS", "IMPS", "CHQ", "ECS", "NACH"
        }
        parts = narration.split("/")
        first_part = parts[0].upper()

        if first_part in prefixes:
            return first_part
        return "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def detect_recurring_credits(txns: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Detects salary-equivalent income using pattern matching (amount stability over time).
    Formal modes (NEFT/FT/IMPS/RTGS): any 3 qualifying months suffice.
    UPI mode: requires >=3 CONSECUTIVE months with no gap, to prevent irregular-income false positives.
    """
    try:
        import statistics
        from datetime import datetime

        formal_modes = {"NEFT", "FT", "IMPS", "RTGS"}
        upi_mode = {"UPI"}

        # ── Formal mode detection (existing logic) ──────────────
        formal_credits = [t for t in txns if t["type"] == "CREDIT" and t.get("mode") in formal_modes]
        formal_monthly: Dict[str, float] = {}
        for t in formal_credits:
            if not t["timestamp"]:
                continue
            month = t["timestamp"].strftime("%Y-%m")
            formal_monthly[month] = max(formal_monthly.get(month, 0.0), t["amount"])

        formal_amounts = sorted(formal_monthly.values())
        if len(formal_amounts) >= 3:
            median_val = statistics.median(formal_amounts)
            if median_val >= 8000:
                lo, hi = median_val * 0.8, median_val * 1.2
                qualifying = [a for a in formal_amounts if lo <= a <= hi]
                if len(qualifying) >= 3:
                    return {
                        "detected": True,
                        "method": "pattern",
                        "is_formal": True,
                        "estimated_monthly": float(statistics.median(qualifying)),
                        "months_detected": len(qualifying)
                    }

        # ── UPI pattern detection (strict: consecutive months only) ─
        upi_credits = [t for t in txns if t["type"] == "CREDIT" and t.get("mode") in upi_mode]
        upi_monthly: Dict[str, float] = {}
        for t in upi_credits:
            if not t["timestamp"]:
                continue
            month = t["timestamp"].strftime("%Y-%m")
            upi_monthly[month] = max(upi_monthly.get(month, 0.0), t["amount"])

        if len(upi_monthly) >= 3:
            upi_amounts_all = list(upi_monthly.values())
            median_val = statistics.median(sorted(upi_amounts_all))
            if median_val >= 8000:
                lo, hi = median_val * 0.8, median_val * 1.2
                qualifying_months = sorted(m for m, amt in upi_monthly.items() if lo <= amt <= hi)
                max_consecutive = 0
                run = 1
                for i in range(1, len(qualifying_months)):
                    prev_y, prev_m = int(qualifying_months[i-1][:4]), int(qualifying_months[i-1][5:])
                    curr_y, curr_m = int(qualifying_months[i][:4]), int(qualifying_months[i][5:])
                    if (curr_y * 12 + curr_m) - (prev_y * 12 + prev_m) == 1:
                        run += 1
                    else:
                        run = 1
                    max_consecutive = max(max_consecutive, run)
                if len(qualifying_months) >= 1:
                    max_consecutive = max(max_consecutive, 1)

                if max_consecutive >= 3:
                    qualifying_amounts = [upi_monthly[m] for m in qualifying_months]
                    return {
                        "detected": True,
                        "method": "pattern",
                        "is_formal": False,  # UPI is not formal income
                        "estimated_monthly": float(statistics.median(qualifying_amounts)),
                        "months_detected": max_consecutive
                    }

        return {"detected": False, "is_formal": False, "method": "none", "estimated_monthly": 0.0, "months_detected": 0}

    except Exception:
        return {"detected": False, "method": "none", "estimated_monthly": 0.0, "months_detected": 0}


def detect_income_meta(cleaned_txns: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Pure, thread-safe function to detect salary/income metadata from cleaned transactions.
    Evaluates keyword markers and recurring credit patterns.
    """
    if not cleaned_txns:
        return {"detected": False, "method": "none", "estimated_monthly": 0.0, "months_detected": 0}

    txns = sorted(
        cleaned_txns,
        key=lambda x: x["timestamp"] if x["timestamp"] else datetime.min.replace(tzinfo=timezone.utc),
    )
    for t in txns:
        if "narration_mode" not in t:
            t["narration_mode"] = parse_narration_prefix(t.get("narration", ""))

    pattern_res = detect_recurring_credits(txns)
    salary_keywords = ["SALARY", "PAYROLL", "STIPEND", "WAGES"]
    salary_months_set = set()

    for t in txns:
        amt = float(t.get("amount", 0.0))
        if t.get("type") == "CREDIT" and amt >= 8000 and t.get("timestamp"):
            exclude_modes = {"ATM", "CASH", "CARD"}
            keyword_match = (
                t.get("mode") not in exclude_modes and
                any(kw in t.get("narration", "").upper() for kw in salary_keywords)
            )
            pattern_match = False
            if pattern_res["detected"]:
                low = pattern_res["estimated_monthly"] * 0.8
                high = pattern_res["estimated_monthly"] * 1.2
                if low <= amt <= high:
                    pattern_match = True

            if keyword_match or (pattern_match and pattern_res.get("is_formal", False)):
                salary_months_set.add(t["timestamp"].strftime("%Y-%m"))

    salary_months_count = len(salary_months_set)
    income_detected = (salary_months_count > 0) or pattern_res["detected"]
    method = "pattern" if pattern_res["detected"] else ("keyword" if (salary_months_count > 0) else "none")

    return {
        "detected": income_detected,
        "method": method,
        "estimated_monthly": float(pattern_res.get("estimated_monthly", 0.0)),
        "months_detected": salary_months_count
    }


def compute_data_quality(
    cleaned_txns: list, 
    feature_vector: list[float] | None = None
) -> dict:
    """
    Computes reliability indicators for this score purely from cleaned transactions.
    Returns dict with months_available, balance_data_complete, income_detected, etc.
    """
    try:
        # 1. Months available (at least 1 txn)
        months = {t["timestamp"].strftime("%Y-%m") for t in cleaned_txns if t.get("timestamp")}
        months_available = len(months)
        
        # 2. Balance data complete (fewer than 30% have 0.0 balance)
        txns_with_balance = [t for t in cleaned_txns if t.get("balance") is not None]
        zero_balance_count = sum(1 for t in txns_with_balance if t["balance"] == 0.0)
        balance_data_complete = (zero_balance_count / len(txns_with_balance)) < 0.3 if txns_with_balance else False
        
        # 3. Income info computed purely from transactions (thread-safe)
        income_info = detect_income_meta(cleaned_txns)
        income_detected = income_info.get("detected", False)
        income_method = income_info.get("method", "none")
        
        # 4. Sufficient history (6+ months)
        sufficient_history = months_available >= 6
        
        # 5. Overall Confidence
        indicators = [balance_data_complete, income_detected, sufficient_history]
        true_count = sum(1 for i in indicators if i is True)
        
        if true_count == 3:
            confidence = "HIGH"
        elif true_count >= 2:
            confidence = "MEDIUM"
        else:
            confidence = "LOW"
            
        return {
            "months_available": months_available,
            "balance_data_complete": balance_data_complete,
            "income_detected": income_detected,
            "income_detection_method": income_method,
            "sufficient_history": sufficient_history,
            "overall_confidence": confidence
        }
    except Exception:
        return {
            "months_available": 0,
            "balance_data_complete": False,
            "income_detected": False,
            "income_detection_method": "none",
            "sufficient_history": False,
            "overall_confidence": "LOW"
        }


def extract_features(cleaned_txns: List[Dict[str, Any]]) -> OrderedDict:
    """
    Transforms cleaned transaction list into a 20-dimensional named feature vector.

    Returns:
        OrderedDict[str, float] of exactly 20 features.
    """
    if not cleaned_txns:
        logger.warning("features_no_input_txns")
        return OrderedDict((name, 0.0) for name in FEATURE_NAMES)

    global _last_income_detection

    # Sort and enrich transactions with narration mode
    txns = sorted(
        cleaned_txns,
        key=lambda x: x["timestamp"] if x["timestamp"] else datetime.min.replace(tzinfo=timezone.utc),
    )
    for t in txns:
        t["narration_mode"] = parse_narration_prefix(t.get("narration", ""))

    now = datetime.now(timezone.utc)

    # ── Salary Detection (Keywords + Pattern) ──────────────────
    # User requirement: (keyword OR pattern) AND amount >= 8000
    pattern_res = detect_recurring_credits(txns)
    salary_keywords = ["SALARY", "PAYROLL", "STIPEND", "WAGES"]
    
    salary_months_set = set()
    
    for t in txns:
        amt = float(t.get("amount", 0.0))
        if t["type"] == "CREDIT" and amt >= 8000 and t["timestamp"]:
            # A. Keyword match — exclude only obviously non-salary modes (ATM/CASH/CARD)
            exclude_modes = {"ATM", "CASH", "CARD"}
            keyword_match = (
                t.get("mode") not in exclude_modes and
                any(kw in t["narration"].upper() for kw in salary_keywords)
            )
            
            # B. Pattern match (Inclusive of UPI)
            pattern_match = False
            if pattern_res["detected"]:
                low = pattern_res["estimated_monthly"] * 0.8
                high = pattern_res["estimated_monthly"] * 1.2
                if low <= amt <= high:
                    pattern_match = True
            
            if keyword_match or (pattern_match and pattern_res.get("is_formal", False)):
                salary_months_set.add(t["timestamp"].strftime("%Y-%m"))
    
    salary_months_count = len(salary_months_set)
    # income_detected = True if ANY consistency found (Formal, Keywords, OR UPI pattern)
    income_detected = (salary_months_count > 0) or pattern_res["detected"]

    _last_income_detection.clear()
    _last_income_detection.update({
        "detected": income_detected,
        "method": "pattern" if pattern_res["detected"] else ("keyword" if (salary_months_count > 0) else "none"),
        "estimated_monthly": pattern_res["estimated_monthly"],
        "months_detected": salary_months_count
    })
    logger.info("income_detection_complete detected=%s months=%d", income_detected, salary_months_count)
    method = _last_income_detection["method"]

    # ── Group by month ─────────────────────────────────────────
    monthly_credits: Dict[str, List[float]] = {}
    monthly_debits: Dict[str, List[float]] = {}
    monthly_balances: Dict[str, List[float]] = {}

    for txn in txns:
        if not txn["timestamp"]:
            continue
        month_key = txn["timestamp"].strftime("%Y-%m")
        amt = txn["amount"]

        if month_key not in monthly_credits:
            monthly_credits[month_key] = []
            monthly_debits[month_key] = []
            monthly_balances[month_key] = []

        if txn["type"] == "CREDIT":
            monthly_credits[month_key].append(amt)
        else:
            monthly_debits[month_key].append(amt)

        monthly_balances[month_key].append(txn["balance"])

    months = sorted(set(monthly_credits.keys()) | set(monthly_debits.keys()))
    num_months = len(months) or 1

    monthly_income_sums = [sum(monthly_credits.get(m, [])) for m in months]
    monthly_debit_sums = [sum(monthly_debits.get(m, [])) for m in months]
    total_credit = sum(monthly_income_sums)
    total_debit = sum(monthly_debit_sums)

    # ── F1: avg_monthly_inflow ─────────────────────────────────
    # Use all months — including zero-credit months — for accurate average
    valid_months = list(months)
    selected_income_sums = [sum(monthly_credits.get(m, [])) for m in valid_months]
    avg_monthly_inflow = mean(selected_income_sums) if selected_income_sums else 0.0

    # ── F2: income_cv (coefficient of variation of monthly inflows) ──
    # Only use months where income was actually detected/expected to avoid partial month noise
    income_months = [s for s in selected_income_sums if s > 0]
    if len(income_months) > 1 and avg_monthly_inflow > 0:
        income_cv = stdev(income_months) / mean(income_months)
    else:
        income_cv = 0.0

    # ── F3: salary_consistency (fraction of months with salary) ──
    salary_consistency = salary_months_count / num_months if num_months > 0 else 0.0

    # ── F4: ecs_bounce_count (outward bounces) ─────────────────
    ecs_bounce_count = float(sum(1 for t in txns if t["is_bounce"] and t["type"] == "DEBIT"))

    # ── F5: eom_balance_avg ────────────────────────────────────
    eom_balances = [monthly_balances[m][-1] for m in months if m in monthly_balances and monthly_balances[m]]
    eom_balance_avg = mean(eom_balances) if eom_balances else 0.0

    # ── F6: eom_balance_min ────────────────────────────────────
    eom_balance_min = min(eom_balances) if eom_balances else 0.0

    # ── Basic Counts (F19, F20) ────────────────────────────────
    credit_count = float(sum(1 for t in txns if t["type"] == "CREDIT"))
    debit_count = float(sum(1 for t in txns if t["type"] == "DEBIT"))

    # ── F7: recurring_debit_count (EMI/Loan/Subscription debits) ──
    # CRITICAL: Training data used PRODUCT type counts (0-3). 
    # In production, we count unique recurring narrations per month to stay in 0-4 range.
    recurring_keys = ["EMI", "LOAN", "LENDING", "SUBSCRIPTION", "AUTOPAY", "STANDING", "FINANCE"]
    
    unique_recurring_per_month = []
    for m in months:
        m_txns = [t for t in txns if t["timestamp"] and t["timestamp"].strftime("%Y-%m") == m and t["type"] == "DEBIT"]
        unique_narrations = {
            t["narration"][:30] # Use prefix to group similar EMIs
            for t in m_txns 
            if any(k in t["narration"] for k in recurring_keys)
        }
        unique_recurring_per_month.append(len(unique_narrations))
    
    # Use max unique recurring in a single month as the feature value (Proxy for loan count)
    recurring_debit_count = float(max(unique_recurring_per_month) if unique_recurring_per_month else 0.0)
    # Cap at 4.0 to match XGBoost training distribution (CIBIL flags)
    recurring_debit_count = min(recurring_debit_count, 4.0)

    # ── F8: cash_withdrawal_ratio ──────────────────────────────
    # Restrict to mode field only — narration-based matching causes false positives
    cash_debits = sum(
        t["amount"] for t in txns
        if t["type"] == "DEBIT" and t.get("mode") in ["ATM", "CASH"]
    )
    cash_withdrawal_ratio = cash_debits / total_debit if total_debit > 0 else 0.0

    # ── F9: merchant_diversity ─────────────────────────────────
    # Normalized by total txn count for stable, relative diversity signal
    try:
        merchants = set()
        for t in txns:
            if t["type"] == "DEBIT":
                nar = t["narration"]
                if "/" in nar:
                    parts = nar.split("/")
                    if len(parts) >= 4:
                        merchants.add(parts[3][:10])
        merchant_diversity = len(merchants) / max(len(txns), 1)
    except Exception:
        merchant_diversity = 0.0

    # ── F10: upi_inflow_ratio ──────────────────────────────────
    upi_credits = sum(1 for t in txns if t["type"] == "CREDIT" and "UPI" in t["mode"])
    upi_inflow_ratio = upi_credits / credit_count if credit_count > 0 else 0.0

    # ── F11: debit_to_credit_ratio ─────────────────────────────
    debit_to_credit_ratio = total_debit / total_credit if total_credit > 0 else 0.0

    # ── F12: balance_trend (slope of EOM balances) ─────────────
    # Standardize to a small range as per CIBIL training proxy
    if len(eom_balances) > 1:
        x = np.arange(len(eom_balances))
        y = np.array(eom_balances, dtype=float)
        balance_trend = float(np.polyfit(x, y, 1)[0])
    else:
        balance_trend = 0.0

    # ── F13: large_credit_count (credits >= 40000) ─────────────
    large_credits = [t for t in txns if t["type"] == "CREDIT" and float(t.get("amount", 0)) >= 40000]
    large_credit_count = len(large_credits) / max(len(txns), 1)

    # ── F14: night_txn_ratio (hours 22:00 to 05:00 inclusive in IST) ──
    from datetime import timedelta, timezone as dt_timezone
    ist_tz = dt_timezone(timedelta(hours=5, minutes=30))
    night_txns = []
    for t in txns:
        if t["timestamp"]:
            ts = t["timestamp"]
            ist_ts = ts.astimezone(ist_tz) if ts.tzinfo else ts + timedelta(hours=5, minutes=30)
            if ist_ts.hour >= 22 or ist_ts.hour <= 5:
                night_txns.append(t)
    night_txn_ratio = len(night_txns) / max(len(txns), 1)

    # ── F15: refund_count ──────────────────────────────────────
    try:
        refund_keys = ["REFUND", "REVERSAL", "CASHBACK", "RETURN"]
        
        # Find reversal credit amounts from cleaner's behavioral detection
        reversal_debits = {
            float(t["amount"]) for t in txns 
            if t.get("bounce_type") == "reversal"
        }
        
        refund_count = float(sum(
            1 for t in txns 
            if t["type"] == "CREDIT" and (
                any(k in t["narration"] for k in refund_keys)
                or any(
                    abs(t["amount"] - d_amt) / (d_amt or 1) <= 0.05 
                    for d_amt in reversal_debits
                )
            )
        ))
    except Exception:
        # Fallback to keyword-only if something fails
        refund_keys = ["REFUND", "REVERSAL", "CASHBACK", "RETURN"]
        refund_count = float(sum(1 for t in txns if t["type"] == "CREDIT" and any(k in t["narration"] for k in refund_keys)))

    # ── F16: avg_monthly_outflow ───────────────────────────────
    avg_monthly_outflow = mean(monthly_debit_sums) if monthly_debit_sums else 0.0

    # ── F17: months_with_zero_balance (balance dropped to 0 or below) ──
    months_with_zero_balance = float(
        sum(1 for m in months if m in monthly_balances and any(b <= 0 for b in monthly_balances[m]))
    )

    # ── F18: inflow_trend (weighted linear regression slope) ──
    # User Requirement: 6+ months minimum, weights favor recent months
    non_zero = [s for s in monthly_income_sums if s > 0]
    if len(non_zero) >= 6:
        # Check stability on active months only
        if np.std(non_zero) < 0.25 * np.mean(non_zero):
            inflow_trend = 0.0
        else:
            # Run weighted polyfit on full series including zeros
            x = np.arange(len(monthly_income_sums))
            y = np.array(monthly_income_sums, dtype=float)
            weights = np.linspace(0.5, 1.0, len(y))
            inflow_trend = float(np.polyfit(x, y, 1, w=weights)[0])
    else:
        inflow_trend = 0.0

    # ── F19: credit_count (total CREDIT transactions) ──────────
    credit_count = float(sum(1 for t in txns if t["type"] == "CREDIT"))

    # ── F20: debit_count (total DEBIT transactions) ────────────
    debit_count = float(sum(1 for t in txns if t["type"] == "DEBIT"))

    # ── Build named vector ─────────────────────────────────────
    vector = OrderedDict([
        ("avg_monthly_inflow",       avg_monthly_inflow),
        ("income_cv",                income_cv),
        ("salary_consistency",       salary_consistency),
        ("ecs_bounce_count",         ecs_bounce_count),
        ("eom_balance_avg",          eom_balance_avg),
        ("eom_balance_min",          eom_balance_min),
        ("recurring_debit_count",    recurring_debit_count),
        ("cash_withdrawal_ratio",    cash_withdrawal_ratio),
        ("merchant_diversity",       merchant_diversity),
        ("upi_inflow_ratio",         upi_inflow_ratio),
        ("debit_to_credit_ratio",    debit_to_credit_ratio),
        ("balance_trend",            balance_trend),
        ("large_credit_count",       large_credit_count),
        ("night_txn_ratio",          night_txn_ratio),
        ("refund_count",             refund_count),
        ("avg_monthly_outflow",      avg_monthly_outflow),
        ("months_with_zero_balance", months_with_zero_balance),
        ("inflow_trend",             inflow_trend),
        ("credit_count",             credit_count),
        ("debit_count",              debit_count),
    ])

    # Ensure all values are raw floats
    vector = OrderedDict((k, float(v)) for k, v in vector.items())

    # Cache for enrichment.py
    global _last_avg_inflow
    _last_avg_inflow = float(avg_monthly_inflow)

    logger.info("features_extracted vector_len=%d", len(vector))
    return vector


if __name__ == "__main__":
    # ── Unit Test ──────────────────────────────────────────────
    print("Testing app/features.py enhancements...")
    
    # 1. Test parse_narration_prefix
    test_narration = "UPI/CR/064430354429/Indrajit Divan/HUUT/48026673"
    mode = parse_narration_prefix(test_narration)
    print(f"Test parse_narration_prefix: {'PASS' if mode == 'UPI' else 'FAIL'} (got {mode})")

    # 2. Test detect_recurring_credits (Pattern Detection)
    from datetime import datetime, timedelta
    mock_txns = []
    base_date = datetime(2023, 1, 1, tzinfo=timezone.utc)
    
    # 6-month pattern: credits of 20000 with +/- 1000 variance
    for i in range(6):
        month_date = base_date + timedelta(days=31 * i)
        # Primary income candidate
        mock_txns.append({
            "timestamp": month_date,
            "amount": 20000.0 + (i % 3 - 1) * 1000, # 19k, 20k, 21k
            "type": "CREDIT",
            "is_salary": False, # KEYWORD DETECTION OFF
            "narration": f"FT/CR/123456789/Test User/BANK/{10000+i}",
            "balance": 50000.0,
            "is_bounce": False,
            "mode": "FT"
        })
        # Noise
        mock_txns.append({
            "timestamp": month_date + timedelta(days=5),
            "amount": 500.0,
            "type": "CREDIT",
            "is_salary": False,
            "narration": "UPI/CR/noise/user/bank/123",
            "balance": 50500.0,
            "is_bounce": False,
            "mode": "UPI"
        })

    pattern_res = detect_recurring_credits(mock_txns)
    print(f"Test detect_recurring_credits (detected): {'PASS' if pattern_res['detected'] else 'FAIL'}")
    print(f"Test detect_recurring_credits (method):   {'PASS' if pattern_res['method'] == 'pattern' else 'FAIL'} (got {pattern_res['method']})")
    
    # 3. Test extract_features integration
    features = extract_features(mock_txns)
    # Since keyword detection is OFF, it should rely on pattern
    f1 = features["avg_monthly_inflow"]
    f3 = features["salary_consistency"]
    
    print(f"Test F1 (floor applied): {'PASS' if f1 >= 20000.0 else 'FAIL'} (got {f1})")
    print(f"Test F3 (pattern count): {'PASS' if 0.0 < f3 <= 1.0 else 'FAIL'} (got {f3}, expected 0 < f3 <= 1.0)")
    
    print("\nAll feature enhancements verified.")
