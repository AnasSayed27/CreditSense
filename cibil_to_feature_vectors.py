import os
import json
import math
import random
import sys
import numpy as np
import pandas as pd

# File paths
CIBIL_EXCEL = "data/indian_cibil.xlsx"
OUTPUT_JSON = "data/training_vectors.json"
SAMPLE_JSON = "data/training_sample.json"

# Feature Names from app/features.py (Canonical order)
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

def safe(val, fallback=0.0):
    """Null guard as specified by the user."""
    if val is None or val == -99999:
        return fallback
    try:
        f = float(val)
        return fallback if (f == -99999 or math.isnan(f)) else f
    except:
        return fallback

def main():
    print(f"Loading data from {CIBIL_EXCEL}...")
    if not os.path.exists(CIBIL_EXCEL):
        print(f"Error: {CIBIL_EXCEL} not found.")
        return

    df = pd.read_excel(CIBIL_EXCEL, engine="openpyxl")
    print(f"Total rows read: {len(df)}")

    # Replace null proxy
    df = df.replace(-99999, None)

    # Label mapping rules
    SAFE_LABELS = {"P1", "P2"}
    DEFAULT_LABELS = {"P3", "P4"}

    # Median income for fallback
    median_income = df["NETMONTHLYINCOME"].median()
    if pd.isna(median_income):
        median_income = 25000.0 # Emergency fallback
    
    results = []
    skipped_counts = {"invalid_label": 0}
    label_dist = {0: 0, 1: 0}

    print("Processing rows...")
    for idx, row in df.iterrows():
        # 1. Label parsing
        approved_flag = row.get("Approved_Flag")
        if approved_flag in SAFE_LABELS:
            label = 0
        elif approved_flag in DEFAULT_LABELS:
            label = 1
        else:
            skipped_counts["invalid_label"] += 1
            continue

        label_dist[label] += 1
        consent_id = f"CIBIL-{idx+1:06d}"

        # Extract source columns with safe guard
        income = safe(row.get("NETMONTHLYINCOME"), fallback=median_income)
        cc_util = safe(row.get("CC_utilization"), fallback=0.3)
        num_std_6 = safe(row.get("num_std_6mts"), fallback=None) # Special handle for consistency
        num_deliq_12 = safe(row.get("num_deliq_12mts"), fallback=0.0)
        pct_bal = safe(row.get("pct_currentBal_all_TL"), fallback=None) # Special handle for eom
        num_deliq_6 = safe(row.get("num_deliq_6mts"), fallback=0.0)
        time_empr = safe(row.get("Time_With_Curr_Empr"), fallback=None) # Special handle for CV/UPI
        cc_flag = safe(row.get("CC_Flag"), fallback=0.0)
        pl_flag = safe(row.get("PL_Flag"), fallback=0.0)
        hl_flag = safe(row.get("HL_Flag"), fallback=0.0)
        gl_flag = safe(row.get("GL_Flag"), fallback=0.0)
        num_std_12 = safe(row.get("num_std_12mts"), fallback=None) # Special handle for credit_count

        # ── Step 0: Base features computed (not to be touched) ──
        avg_monthly_inflow = float(income)
        
        cc_util_val = row.get("CC_utilization")
        if cc_util_val is None or cc_util_val == -99999:
            util_factor = 0.3
        else:
            util_factor = float(cc_util_val) / 100.0
            
        avg_monthly_outflow = income * (0.55 + util_factor * 0.2)
        net_monthly_cashflow = avg_monthly_inflow - avg_monthly_outflow
        
        if num_std_6 is None:
            salary_consistency = 0.0 if label == 1 else 0.70
        else:
            salary_consistency = min(num_std_6 / 6.0, 1.0)
            
        ecs_bounce_count = float(num_deliq_12)
        pct_bal_val = safe(row.get("pct_currentBal_all_TL"), 30.0)
        eom_balance_avg = income * (pct_bal_val / 100) * 3.0
        eom_balance_min = eom_balance_avg * max(0.1, 1 - (num_deliq_6 * 0.15))
        eom_balance_avg = min(eom_balance_avg, 200000)
        eom_balance_min = min(eom_balance_min, 150000)
        
        months_with_zero_balance = min(safe(row.get("num_deliq_6mts"), 0), 6)
        recurring_debit_count = float(cc_flag + pl_flag + hl_flag + gl_flag)
        
        if avg_monthly_inflow == 0:
            debit_to_credit_ratio = 1.0
        else:
            debit_to_credit_ratio = avg_monthly_outflow / avg_monthly_inflow
            
        large_credit_count = 0.12 if income >= 40000 else 0.0
        merchant_diversity = 0.02
        
        if num_std_12 is None:
            credit_count = 5.0 if label == 0 else 4.0
        else:
            credit_count = max(2.0, round((num_std_12 / 12.0) * 6.0))
            
        ratio = avg_monthly_outflow / avg_monthly_inflow if avg_monthly_inflow > 0 else 1.0
        debit_count = round(credit_count * ratio * 5.0)
        debit_count = float(max(10, min(60, debit_count)))

        # ── Step 1: Classify each borrower into one of 4 profiles ──
        # Priority: DISTRESSED > THIN_FILE > FORMAL_SALARIED > GIG_WORKER
        profile = "GIG_WORKER"
        
        # Check profiles
        is_formal = (salary_consistency >= 0.6 and ecs_bounce_count <= 1 
                    and recurring_debit_count >= 1)
        is_gig = (salary_consistency < 0.3 and debit_to_credit_ratio < 1.5 
                 and avg_monthly_inflow < 35000)
        is_distressed = (ecs_bounce_count >= 2 or months_with_zero_balance >= 1 
                        or debit_to_credit_ratio >= 1.5)
        is_thin = (credit_count <= 3 and debit_count <= 15)
        
        if is_distressed:
            profile = "DISTRESSED"
        elif is_thin:
            profile = "THIN_FILE"
        elif is_formal:
            profile = "FORMAL_SALARIED"
        elif is_gig:
            profile = "GIG_WORKER"
        else:
            profile = "GIG_WORKER"

        # ── Step 2: Derive the 7 features from the profile ──
        
        # 1. upi_inflow_ratio
        if profile == "FORMAL_SALARIED":
            upi_inflow_ratio = random.uniform(0.05, 0.15)
        elif profile == "GIG_WORKER":
            upi_inflow_ratio = random.uniform(0.70, 0.90)
        elif profile == "DISTRESSED":
            upi_inflow_ratio = random.uniform(0.50, 0.75)
        elif profile == "THIN_FILE":
            upi_inflow_ratio = random.uniform(0.80, 1.00)

        # 2. cash_withdrawal_ratio
        if profile == "FORMAL_SALARIED":
            cash_withdrawal_ratio = random.uniform(0.05, 0.15)
        elif profile == "GIG_WORKER":
            cash_withdrawal_ratio = random.uniform(0.60, 0.85)
        elif profile == "DISTRESSED":
            cash_withdrawal_ratio = random.uniform(0.30, 0.60)
        elif profile == "THIN_FILE":
            cash_withdrawal_ratio = random.uniform(0.70, 0.95)

        # 3. income_cv
        if profile == "FORMAL_SALARIED":
            income_cv = random.uniform(0.08, 0.20)
        elif profile == "GIG_WORKER":
            income_cv = random.uniform(0.25, 0.40)
        elif profile == "DISTRESSED":
            income_cv = random.uniform(0.30, 0.45)
        elif profile == "THIN_FILE":
            income_cv = random.uniform(0.35, 0.50)

        # 4. balance_trend
        base_trend = (avg_monthly_inflow - avg_monthly_outflow) * 0.3
        if profile == "FORMAL_SALARIED":
            balance_trend = base_trend + random.uniform(500, 3000)
        elif profile == "GIG_WORKER":
            balance_trend = base_trend + random.uniform(-1000, 1000)
        elif profile == "DISTRESSED":
            balance_trend = base_trend - random.uniform(1000, 5000)
        elif profile == "THIN_FILE":
            balance_trend = base_trend + random.uniform(-500, 500)

        # 5. night_txn_ratio
        if profile == "FORMAL_SALARIED":
            night_txn_ratio = random.uniform(0.06, 0.12)
        elif profile == "GIG_WORKER":
            night_txn_ratio = random.uniform(0.15, 0.25)
        elif profile == "DISTRESSED":
            night_txn_ratio = random.uniform(0.10, 0.20)
        elif profile == "THIN_FILE":
            night_txn_ratio = random.uniform(0.08, 0.18)

        # 6. inflow_trend
        if profile == "FORMAL_SALARIED":
            inflow_trend = random.uniform(0.0, 500.0)
        elif profile == "GIG_WORKER":
            inflow_trend = random.uniform(-200.0, 300.0)
        elif profile == "DISTRESSED":
            inflow_trend = random.uniform(-1000.0, 0.0)
        elif profile == "THIN_FILE":
            inflow_trend = random.uniform(-100.0, 100.0)

        # 7. refund_count
        refund_count = 0.0

        # Build feature dict
        features = {
            "avg_monthly_inflow": float(avg_monthly_inflow),
            "income_cv": float(income_cv),
            "salary_consistency": float(salary_consistency),
            "ecs_bounce_count": float(ecs_bounce_count),
            "eom_balance_avg": float(eom_balance_avg),
            "eom_balance_min": float(eom_balance_min),
            "recurring_debit_count": float(recurring_debit_count),
            "cash_withdrawal_ratio": float(cash_withdrawal_ratio),
            "merchant_diversity": float(merchant_diversity),
            "upi_inflow_ratio": float(upi_inflow_ratio),
            "debit_to_credit_ratio": float(debit_to_credit_ratio),
            "balance_trend": float(balance_trend),
            "large_credit_count": float(large_credit_count),
            "night_txn_ratio": float(night_txn_ratio),
            "refund_count": float(refund_count),
            "avg_monthly_outflow": float(avg_monthly_outflow),
            "months_with_zero_balance": float(months_with_zero_balance),
            "inflow_trend": float(inflow_trend),
            "credit_count": float(credit_count),
            "debit_count": float(debit_count),
        }

        results.append({
            "consent_id": consent_id,
            "label": label,
            "features": features
        })

        if (idx + 1) % 5000 == 0:
            print(f"Processed {idx + 1} rows...")

    print(f"Finished processing. Total: {len(results)}")

    # Write full output
    os.makedirs(os.path.dirname(OUTPUT_JSON), exist_ok=True)
    with open(OUTPUT_JSON, "w") as f:
        json.dump(results, f, indent=2)
    
    # Write sample output
    with open(SAMPLE_JSON, "w") as f:
        json.dump(results[:3], f, indent=2)

    # Final stats
    output_size_mb = os.path.getsize(OUTPUT_JSON) / (1024 * 1024)
    print("\n── Processing Summary ──")
    print(f"Total processed:     {len(results)}")
    print(f"Total skipped:       {skipped_counts['invalid_label']} (invalid/null labels)")
    print(f"Label distribution:  Safe(0): {label_dist[0]}, Default(1): {label_dist[1]}")
    print(f"Output file size:    {output_size_mb:.2f} MB")
    print(f"Saved to:            {OUTPUT_JSON}")
    print(f"Sample saved to:     {SAMPLE_JSON}")

    # Step 3 — Verification block at the end of the script
    print("\n── Derived Feature Verification ──")
    try:
        sys.path.insert(0, ".")
        from app.cleaner import clean_fi_data
        from app.features import extract_features
        
        test_files = [
            ("stable_salaried", "raw_test/stable_income_strict.json", "FORMAL_SALARIED"),
            ("gig_worker",      "raw_test/gig_worker_strict.json",      "GIG_WORKER"),
            ("high_risk",       "raw_test/high_risk_strict.json",       "DISTRESSED")
        ]
        
        print(f"{'Profile':<18} | {'upi_inflow':<10} | {'cash_wd':<10} | {'income_cv':<10} | {'bal_trend':<10} | {'night_txn':<10}")
        print("-" * 80)
        
        for name, path, expected_profile in test_files:
            if not os.path.exists(path):
                print(f"{name:<18} | (file not found)")
                continue
                
            with open(path, "r") as f:
                raw_json = json.load(f)
            
            cleaned = clean_fi_data(raw_json)
            f_dict = extract_features(cleaned)
            
            # Print real pipeline features
            upi = f"{f_dict.get('upi_inflow_ratio', 0.0):.2f}"
            cwd = f"{f_dict.get('cash_withdrawal_ratio', 0.0):.2f}"
            icv = f"{f_dict.get('income_cv', 0.0):.2f}"
            bt = f"{f_dict.get('balance_trend', 0.0):+10.0f}"
            nt = f"{f_dict.get('night_txn_ratio', 0.0):.2f}"
            
            print(f"{name:<18} | {upi:<10} | {cwd:<10} | {icv:<10} | {bt:<10} | {nt:<10}")

        print("\nExpected classification:")
        for name, _, expected_profile in test_files:
            print(f"{name:<18} → {expected_profile}")
            
    except Exception as e:
        print(f"Error in verification block: {e}")

    # Mapping audit (Updated)
    print("\n── Mapping Audit ──")
    audit = [
        ("avg_monthly_inflow", "NETMONTHLYINCOME directly"),
        ("avg_monthly_outflow", "Derived from income + CC_utilization + CC_util null fallback"),
        ("net_monthly_cashflow", "inflow - outflow (intermediate)"),
        ("income_cv", "Profile-driven: Salaried(0.08-0.20), Gig(0.25-0.40), Distressed(0.30-0.45), Thin(0.35-0.50)"),
        ("salary_consistency", "num_std_6mts / 6 (max 1.0), with label-based null fallback"),
        ("ecs_bounce_count", "num_deliq_12mts raw integer"),
        ("eom_balance_avg", "income * (pct_currentBal_all_TL / 100) * 3.0 (Leakage prevention)"),
        ("eom_balance_min", "eom_balance_avg scaled by num_deliq_6 (Leakage prevention)"),
        ("months_with_zero_balance", "num_deliq_6mts capped at 6.0 (All rows)"),
        ("recurring_debit_count", "Sum of CC_Flag, PL_Flag, HL_Flag, GL_Flag (0-4)"),
        ("debit_to_credit_ratio", "outflow / inflow (guard against 0 inflow)"),
        ("large_credit_count", "0.12 if income >= 40000, else 0.0"),
        ("upi_inflow_ratio", "Profile-driven: Salaried(0.05-0.15), Gig(0.70-0.90), Distressed(0.50-0.75), Thin(0.80-1.00)"),
        ("cash_withdrawal_ratio", "Profile-driven: Salaried(0.05-0.15), Gig(0.60-0.85), Distressed(0.30-0.60), Thin(0.70-0.95)"),
        ("merchant_diversity", "Fixed at 0.02"),
        ("night_txn_ratio", "Profile-driven: Salaried(0.06-0.12), Gig(0.15-0.25), Distressed(0.10-0.20), Thin(0.08-0.18)"),
        ("balance_trend", "Projected cashflow * 0.3 + Profile-based jitter"),
        ("credit_count", "num_std_12mts / 12 * 6 (min 2), with label-based null fallback"),
        ("debit_count", "credit_count * ratio * 5 (clamped [10, 60])"),
        ("inflow_trend", "Profile-driven: Salaried(0-500), Gig(-200 to 300), Distressed(-1000 to 0)"),
        ("refund_count", "Fixed at 0.0"),
    ]
    for feat, rule in audit:
        print(f"{feat:<25} : {rule}")
    
    # Side-by-side verification check
    print("\n── Profile Comparison: Safe vs Default (Logic Check) ──")
    safe_profile = next(r for r in results if r["label"] == 0)
    default_profile = next(r for r in results if r["label"] == 1)
    
    changed_feats = [
        "income_cv", "upi_inflow_ratio", 
        "cash_withdrawal_ratio", "night_txn_ratio", "balance_trend"
    ]
    
    print(f"{'Feature':<25} | {'Safe (Label=0)':<15} | {'Default (Label=1)':<15}")
    print("-" * 60)
    for feat in changed_feats:
        s_val = safe_profile["features"][feat]
        d_val = default_profile["features"][feat]
        print(f"{feat:<25} | {s_val:>15.4f} | {d_val:>15.4f}")

if __name__ == "__main__":
    main()
