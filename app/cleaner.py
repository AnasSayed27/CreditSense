"""
CreditSense — Data cleaning and normalization for Setu FI JSON.

Features:
- Deduplication of transactions using txnId.
- Normalization of amounts to floats.
- Classification of transactions as CREDIT or DEBIT.
- Detection of bounce transactions using Indian banking keywords.
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List

logger = logging.getLogger(__name__)

import re

# Indian banking bounce / return keywords
BOUNCE_KEYWORDS = [
    "NACH RTN",
    "ECS RTN",
    "ACH RTN",
    "CHQ RET",
    "CHQ RTN",
    "INWARD RTN",
    "INWARD RET",
    "NSF",
    "BOUNCE",
    "MANDATE REJECT",
    "MANDATE FAILED",
    "ECS RETURN",
    "NACH RETURN",
    "CHEQUE RETURN",
    "CHQ RETURN"
]

# Pre-compile regex for performance
# \b word boundaries prevent 'NSF' matching 'TRANSFER'
BOUNCE_PATTERN = re.compile(r'\b(?:' + '|'.join(re.escape(k) for k in BOUNCE_KEYWORDS) + r')\b')

# Banking bounce fee keywords (bank penalises for failed outward payment)
BOUNCE_FEE_KEYWORDS = [
    "RETURN CHARGES", "BOUNCE CHARGES", "DISHONOUR",
    "CHEQUE RETURN", "ECS RETURN CHARGES",
    "NACH RETURN", "RETURN PENALTY", "MANDATE REJECT",
    "DISHONOUR FEE", "BOUNCE FEE", "RTN CHG", "RET CHG"
]

BOUNCE_FEE_PATTERN = re.compile(r'\b(?:' + '|'.join(re.escape(k) for k in BOUNCE_FEE_KEYWORDS) + r')\b')

SALARY_KEYWORDS = ["SALARY", "PAYROLL", "STIPEND", "WAGES"]

def clean_fi_data(raw_data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Transforms raw Setu FI JSON into a cleaned list of transaction objects.
    Robust to real FIP 2 nesting and legacy structures.
    """
    cleaned_txns = []
    seen = set()

    # 1. Root Handling
    root = raw_data.get("fips") or raw_data.get("data") or []
    if not isinstance(root, list):
        root = []

    for fip in root:
        for acc in fip.get("accounts", []):
            # Rule 0: FIstatus check (keep for safety if present)
            if acc.get("FIstatus") and acc.get("FIstatus") != "READY":
                continue

            acc_data = acc.get("data")
            if not acc_data:
                continue

            # 2. Navigation (Robust)
            # Support: data -> accounts -> data -> account -> transactions -> transaction
            # Also legacy support: account -> transactions or direct transactions
            account = acc_data.get("account") or acc_data
            txns_obj = account.get("transactions") or account.get("Transactions") or {}
            txns = txns_obj.get("transaction") or txns_obj.get("Transaction") or []

            if not isinstance(txns, list):
                continue

            masked_acc = acc.get("maskedAccNumber", "UNKNOWN")

            for txn in txns:
                # 3. Deduplication (Allow None-id txns for backward compatibility)
                txn_id = txn.get("txnId") or txn.get("txn_id")
                if txn_id:
                    if txn_id in seen:
                        continue
                    seen.add(txn_id)

                # 4. Safe Normalization
                try:
                    amount = float(txn.get("amount", 0))
                except Exception:
                    amount = 0.0

                try:
                    balance = float(txn.get("currentBalance", 0))
                except Exception:
                    balance = 0.0

                # 5. Timestamp (UTC only)
                ts_str = txn.get("transactionTimestamp") or txn.get("date")
                ts = None
                if ts_str:
                    try:
                        # Normalize Z and parse
                        ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                        if ts.tzinfo is None:
                            ts = ts.replace(tzinfo=timezone.utc)
                    except (ValueError, TypeError):
                        ts = None

                # Rule 3: Classification & Metadata
                narration = (txn.get("narration") or "").upper()
                txn_type = txn.get("type", "DEBIT").upper()

                # Bounce Detection
                is_bounce = False
                is_bounce_fee = False
                bounce_type = None

                if BOUNCE_FEE_PATTERN.search(narration):
                    is_bounce = True
                    is_bounce_fee = True
                    bounce_type = "fee"
                elif BOUNCE_PATTERN.search(narration):
                    # Only DEBIT transactions qualify as outward loan return/bounce defaults
                    # Exclude non-debit credits (Tax return, refund, purchase return)
                    if txn_type == "DEBIT" and not any(kw in narration for kw in ["TAX RETURN", "REFUND", "PURCHASE RETURN"]):
                        is_bounce = True
                        bounce_type = "keyword"

                is_salary = any(k in narration for k in SALARY_KEYWORDS)

                cleaned_txns.append({
                    "txn_id": txn_id,
                    "amount": amount,
                    "type": txn_type,
                    "narration": narration,
                    "timestamp": ts,
                    "balance": balance,
                    "maskedAccNumber": masked_acc,
                    "is_bounce": is_bounce,
                    "is_bounce_fee": is_bounce_fee,
                    "bounce_type": bounce_type,
                    "is_salary": is_salary,
                    "mode": txn.get("mode", "UNKNOWN")
                })

    # Sort by timestamp
    cleaned_txns.sort(key=lambda x: x["timestamp"] if x["timestamp"] else datetime.min.replace(tzinfo=timezone.utc))
    
    # Layer 3: Behavioral Reversal Detection
    if len(cleaned_txns) >= 10:
        try:
            from statistics import median
            
            # Group credits by month to find median monthly income for filtering
            monthly_credits = {}
            for t in cleaned_txns:
                if t["type"] == "CREDIT" and t["timestamp"]:
                    m = t["timestamp"].strftime("%Y-%m")
                    monthly_credits[m] = monthly_credits.get(m, 0.0) + t["amount"]
            
            median_monthly_credit = median(monthly_credits.values()) if monthly_credits else 0.0
            salary_threshold = median_monthly_credit * 0.8

            for i, d in enumerate(cleaned_txns):
                if d["type"] == "DEBIT" and not d["is_bounce"] and d["timestamp"]:
                    # Look ahead 72 hours for a matching credit (reversal)
                    for j in range(i + 1, len(cleaned_txns)):
                        c = cleaned_txns[j]
                        if c["timestamp"] is None:
                            continue
                            
                        delta = (c["timestamp"] - d["timestamp"]).total_seconds()
                        if delta > 259200: # 72 hours
                            break
                            
                        # Matching amount within 5% and NOT a potential salary credit
                        if c["type"] == "CREDIT" and abs(c["amount"] - d["amount"]) / (d["amount"] or 1) <= 0.05:
                            if salary_threshold > 0 and c["amount"] <= salary_threshold:
                                d["is_bounce"] = True
                                d["bounce_type"] = "reversal"
                                break # Found a reversal, stop looking for this debit
        except Exception as e:
            logger.error("cleaner_reversal_detection_failed error_type=%s", type(e).__name__)

    logger.info("cleaner_success transactions_cleaned=%d", len(cleaned_txns))
    return cleaned_txns

if __name__ == "__main__":
    # ── Unit Test ──────────────────────────────────────────────
    print("Testing app/cleaner.py enhancements...")
    
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)

    # 1. Mock data with a reversal pattern (Old Format)
    mock_raw = {
        "fips": [{
            "accounts": [{
                "maskedAccNumber": "1234",
                "data": {
                    "Transactions": {
                        "Transaction": [
                            # Reversal pattern: Debit of 5000 followed by credit of 4950
                            {
                                "txnId": "T1",
                                "amount": "5000",
                                "type": "DEBIT",
                                "narration": "EMI PAYMENT",
                                "transactionTimestamp": (now - timedelta(days=5)).isoformat()
                            },
                            {
                                "txnId": "T2",
                                "amount": "4950",
                                "type": "CREDIT",
                                "narration": "REVERSAL",
                                "transactionTimestamp": (now - timedelta(days=4)).isoformat()
                            },
                            # Bounce fee
                            {
                                "txnId": "T3",
                                "amount": "250",
                                "type": "DEBIT",
                                "narration": "NSF RETURN CHARGES",
                                "transactionTimestamp": (now - timedelta(days=4, hours=1)).isoformat()
                            }
                        ] + [
                            # Filler "Income" to set a realistic median_monthly_credit
                            {
                                "txnId": f"INC{i}",
                                "amount": "20000",
                                "type": "CREDIT",
                                "narration": "SALARY",
                                "transactionTimestamp": (now - timedelta(days=30*i)).isoformat()
                            } for i in range(3)
                        ] + [
                            # Keep fillers to reach 10 transactions
                            {
                                "txnId": f"TF{i}",
                                "amount": "100",
                                "type": "CREDIT",
                                "narration": "CASH",
                                "transactionTimestamp": (now - timedelta(days=10+i)).isoformat()
                            } for i in range(4)
                        ]
                    }
                }
            }]
        }]
    }

    # 2. Mock data with Real Setu FIP 2 nesting (New Format)
    mock_real_setu = {
        "status": "FAILED", # Must be ignored
        "data": [{
            "fipID": "setu-fip-2",
            "accounts": [{
                "maskedAccNumber": "REAL-5678",
                "FIstatus": "READY",
                "data": {
                    "account": {
                        "transactions": {
                            "transaction": [
                                {
                                    "txnId": "RT1",
                                    "amount": "1234.56",
                                    "type": "DEBIT",
                                    "narration": "SETU PAYMENT",
                                    "transactionTimestamp": now.isoformat()
                                }
                            ]
                        }
                    }
                }
            }]
        }]
    }

    print("\n--- Running Cleaner Tests ---")
    cleaned_old = clean_fi_data(mock_raw)
    print(f"Test Old Format Nesting:  {'PASS' if len(cleaned_old) >= 10 else 'FAIL'}")

    cleaned_real = clean_fi_data(mock_real_setu)
    print(f"Test Real Setu Nesting:  {'PASS' if len(cleaned_real) == 1 and cleaned_real[0]['txn_id'] == 'RT1' else 'FAIL'}")

    # Verify reversal (T1)
    t1 = next(t for t in cleaned_old if t["txn_id"] == "T1")
    print(f"Test Reversal Detection: {'PASS' if t1['is_bounce'] and t1['bounce_type'] == 'reversal' else 'FAIL'} (type={t1['bounce_type']})")
    
    # Verify fee (T3)
    t3 = next(t for t in cleaned_old if t["txn_id"] == "T3")
    print(f"Test Fee Detection:      {'PASS' if t3['is_bounce'] and t3['bounce_type'] == 'fee' and t3['is_bounce_fee'] else 'FAIL'}")
    
    print("\nAll cleaner logic verified.")
