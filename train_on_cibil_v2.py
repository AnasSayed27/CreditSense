import os
import sys
import json
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score

# Step 0: Single source of truth for features
try:
    from app.features import FEATURE_NAMES
except ImportError:
    print("ERROR: Could not import FEATURE_NAMES from app.features.")
    print("Ensure you are running this from the project root.")
    sys.exit(1)

# Configuration
VECTORS_PATH = "data/training_vectors.json"
MODEL_CIBIL_PATH = "model_cibil.ubj"
MODEL_SYNTHETIC_PATH = "model_synthetic.ubj"
MIN_AUC_THRESHOLD = 0.67
RANDOM_SEED = 42

# 13 CIBIL-derivable features for Model A
# high_value_txn_ratio maps to large_credit_count in FEATURE_NAMES
CIBIL_FEATURE_NAMES = [
    "avg_monthly_inflow",
    "avg_monthly_outflow",
    "salary_consistency",
    "ecs_bounce_count",
    "eom_balance_avg",
    "eom_balance_min",
    "recurring_debit_count",
    "debit_to_credit_ratio",
    "large_credit_count",
    "months_with_zero_balance",
    "credit_count",
    "debit_count",
]

def generate_inline_synthetic(n_requested, feature_names):
    from app.cleaner import clean_fi_data
    from app.features import extract_features
    import random
    from datetime import datetime, timezone, timedelta

    # 1. Define the 10 Archetypes with specific rules
    # Types: 0=Safe, 1=Risky
    # 'income_mode': 'NEFT' or 'UPI'
    # 'cash_heavy': True/False (ATM withdrawals)
    # 'night_txns': True/False (22-05 UTC debits)
    # 'recent_bounces': True/False (Bounces concentrated in last 3 months)
    # 'thin_file': True/False (Max 8 txns/month)

    archetype_configs = [
        {"name": "stable_salaried_high", "label": 0, "income": 55000, "emi": 8000, "bounces": 0, "months": 14, "income_mode": "NEFT", "cash_heavy": False, "night_txns": False, "recent_bounces": False, "thin_file": False, "target": 1200},
        {"name": "stable_salaried_mid",  "label": 0, "income": 32000, "emi": 5000, "bounces": 0, "months": 12, "income_mode": "NEFT", "cash_heavy": False, "night_txns": False, "recent_bounces": False, "thin_file": False, "target": 1200},
        {"name": "gig_safe_high",        "label": 0, "income": 28000, "emi": 2000, "bounces": 0, "months": 12, "income_mode": "UPI",  "cash_heavy": True,  "night_txns": False, "recent_bounces": False, "thin_file": False, "target": 1200},
        {"name": "gig_safe_low",         "label": 0, "income": 14000, "emi": 0,    "bounces": 0, "months": 10, "income_mode": "UPI",  "cash_heavy": True,  "night_txns": False, "recent_bounces": False, "thin_file": False, "target": 1200},
        {"name": "kirana_safe",          "label": 0, "income": 22000, "emi": 3000, "bounces": 1, "months": 12, "income_mode": "MIX",  "cash_heavy": True,  "night_txns": False, "recent_bounces": False, "thin_file": False, "target": 1200},
        
        {"name": "high_emi_burden",      "label": 1, "income": 25000, "emi": 18000,"bounces": 2, "months": 10, "income_mode": "NEFT", "cash_heavy": False, "night_txns": False, "recent_bounces": False, "thin_file": False, "target": 1800},
        {"name": "bounce_heavy",         "label": 1, "income": 20000, "emi": 10000,"bounces": 6, "months": 12, "income_mode": "NEFT", "cash_heavy": False, "night_txns": False, "recent_bounces": True,  "thin_file": False, "target": 1800},
        {"name": "thin_file_risky",      "label": 1, "income": 10000, "emi": 3000, "bounces": 1, "months": 6,  "income_mode": "UPI",  "cash_heavy": False, "night_txns": False, "recent_bounces": False, "thin_file": True,  "target": 1800},
        {"name": "declining_balance",    "label": 1, "income": 18000, "emi": 12000,"bounces": 2, "months": 10, "income_mode": "NEFT", "cash_heavy": False, "night_txns": True,  "recent_bounces": False, "thin_file": False, "target": 1800},
        {"name": "distressed_gig",       "label": 1, "income": 15000, "emi": 5000, "bounces": 3, "months": 8,  "income_mode": "UPI",  "cash_heavy": True,  "night_txns": True,  "recent_bounces": True,  "thin_file": False, "target": 1800},
    ]

    results_X, results_y = [], []
    distribution_counts = {cfg["name"]: 0 for cfg in archetype_configs}
    
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)
    
    # 2. Iterate through archetypes and generate target counts
    profile_id = 0
    total_hardcoded = sum(cfg["target"] for cfg in archetype_configs)
    scale_factor = n_requested / total_hardcoded

    for cfg in archetype_configs:
        count = int(cfg["target"] * scale_factor)
        for _ in range(count):
            txns = []
            # Start balance based on income trend
            if cfg["name"] == "declining_balance":
                # Start high and drain
                balance = cfg["income"] * 6.0
            else:
                balance = cfg["income"] * 2.0
                
            for m in range(cfg["months"]):
                m_base = base - timedelta(days=30 * m)
                m_count = 0 
                
                # A. Income (NEFT vs UPI vs MIX)
                # For thin file, we keep it sparse
                if not (cfg["thin_file"] and m % 2 == 1):
                    mode = cfg["income_mode"]
                    if mode == "MIX":
                        mode = "UPI" if random.random() > 0.5 else "NEFT"
                    
                    narration = ""
                    if mode == "NEFT":
                        narration = f"NEFT/CR/REF/EMPLOYER/HDFC/TXN{profile_id}{m}"
                    else:
                        narration = f"UPI/CR/REF{profile_id}{m}/SENDER NAME/GPAY/TXN{profile_id}{m}"
                    
                    balance += cfg["income"]
                    txns.append({
                        "amount": str(round(cfg["income"], 2)),
                        "currentBalance": str(round(balance, 2)),
                        "mode": mode,
                        "narration": narration,
                        "reference": f"REF{profile_id}{m}",
                        "transactionTimestamp": m_base.strftime("%Y-%m-%dT09:00:00+00:00"),
                        "txnId": f"ABCD{profile_id:04d}{m:04d}000001",
                        "type": "CREDIT",
                        "valueDate": (m_base + timedelta(days=1)).strftime("%Y-%m-%d")
                    })
                    m_count += 1

                # B. EMI Payment
                if cfg["emi"] > 0:
                    emi_val = cfg["emi"]
                    balance -= emi_val
                    txns.append({
                        "amount": str(round(emi_val, 2)),
                        "currentBalance": str(round(max(0, balance), 2)),
                        "mode": "NACH",
                        "narration": f"NACH/DE/REF/LOAN EMI/BANK/TXN{profile_id}{m}",
                        "reference": f"EMI{profile_id}{m}",
                        "transactionTimestamp": m_base.strftime("%Y-%m-%dT10:00:00+00:00"),
                        "txnId": f"ABCD{profile_id:04d}{m:04d}000002",
                        "type": "DEBIT",
                        "valueDate": (m_base + timedelta(days=1)).strftime("%Y-%m-%d")
                    })
                    m_count += 1

                # C. Bounces (NACH RTN)
                # Distribution logic: concentrated in last 3 months for some
                is_bounce_month = False
                if cfg["bounces"] > 0:
                    if cfg["recent_bounces"]:
                        if m < 3: # months 0, 1, 2 (most recent)
                            is_bounce_month = True
                    else:
                        if m < cfg["bounces"]:
                            is_bounce_month = True

                if is_bounce_month:
                    balance += cfg["emi"] # Return matching credit
                    txns.append({
                        "amount": str(round(cfg["emi"], 2)),
                        "currentBalance": str(round(max(0, balance), 2)),
                        "mode": "NACH",
                        "narration": f"NACH RTN/REF{profile_id}{m}/LOAN RETURN/BANK/TXN{profile_id}{m}",
                        "reference": f"BNC{profile_id}{m}",
                        "transactionTimestamp": m_base.strftime("%Y-%m-%dT11:00:00+00:00"),
                        "txnId": f"ABCD{profile_id:04d}{m:04d}000003",
                        "type": "CREDIT",
                        "valueDate": (m_base + timedelta(days=1)).strftime("%Y-%m-%d")
                    })
                    m_count += 1

                # D. ATM (Cash Heavy)
                if cfg["cash_heavy"]:
                    for atm_idx in range(random.randint(2, 4)):
                        atm_amt = min(2000, balance * 0.1)
                        if atm_amt < 100: continue
                        balance -= atm_amt
                        txns.append({
                            "amount": str(round(atm_amt, 2)),
                            "currentBalance": str(round(max(0, balance), 2)),
                            "mode": "ATM",
                            "narration": f"ATM/DE/REF{profile_id}{m}{atm_idx}/CASH WITHDRAWAL/ATM/TXN{profile_id}{m}{atm_idx}",
                            "reference": f"ATM{profile_id}{m}{atm_idx}",
                            "transactionTimestamp": (m_base + timedelta(days=atm_idx+2)).strftime("%Y-%m-%dT14:00:00+00:00"),
                            "txnId": f"ABCD{profile_id:04d}{m:04d}00000{atm_idx+4}",
                            "type": "DEBIT",
                            "valueDate": (m_base + timedelta(days=atm_idx+3)).strftime("%Y-%m-%d")
                        })
                        m_count += 1

                # E. Night Transactions & Spend
                spend_count = 3 if cfg["thin_file"] else random.randint(5, 12)
                for spend_idx in range(spend_count):
                    if cfg["thin_file"] and m_count >= 8: break
                    
                    spend_amt = random.uniform(50, 500)
                    balance -= spend_amt
                    
                    hour = random.randint(9, 21) # Normal
                    if cfg["night_txns"] and random.random() < 0.3:
                        hour = random.choice([22, 23, 0, 1, 2, 3, 4])
                        
                    tx_dt = m_base + timedelta(days=random.randint(1, 25), hours=hour)
                    
                    txns.append({
                        "amount": str(round(spend_amt, 2)),
                        "currentBalance": str(round(max(0, balance), 2)),
                        "mode": "UPI",
                        "narration": f"UPI/DE/REF{profile_id}{m}{spend_idx}/PAYMENT/UPI/TXN{profile_id}{m}{spend_idx}",
                        "reference": f"SPND{profile_id}{m}{spend_idx}",
                        "transactionTimestamp": tx_dt.strftime("%Y-%m-%dT%H:00:00+00:00"),
                        "txnId": f"ABCD{profile_id:04d}{m:04d}10000{spend_idx:02d}",
                        "type": "DEBIT",
                        "valueDate": (tx_dt + timedelta(days=1)).strftime("%Y-%m-%d")
                    })
                    m_count += 1

            # 3. Process the profile
            fi_data = {
                "status": "FAILED",
                "data": [{"fipID": "setu-fip-2", "accounts": [{
                    "data": {"account": {
                        "linkedAccRef": f"REF-SYN-{profile_id}",
                        "maskedAccNumber": "XXXXXXXX3014",
                        "type": "deposit",
                        "version": "2.0.0",
                        "transactions": {
                            "startDate": "2025-01-01",
                            "endDate": "2026-01-01",
                            "transaction": sorted(txns, key=lambda t: t["transactionTimestamp"])
                        }
                    }},
                    "linkRefNumber": f"LNK-SYN-{profile_id}",
                    "maskedAccNumber": "XXXXXXXX3014",
                    "FIstatus": "READY"
                }]}]
            }

            try:
                cleaned = clean_fi_data(fi_data)
                feature_dict = extract_features(cleaned)
                vec = [feature_dict.get(f, 0.0) for f in feature_names]
                if not all(v == 0.0 for v in vec):
                    results_X.append(vec)
                    results_y.append(cfg["label"])
                    distribution_counts[cfg["name"]] += 1
            except Exception:
                pass
            
            profile_id += 1
            if profile_id % 5000 == 0:
                print(f"Generated {profile_id} profiles...")

    # Print distribution
    print("\n── Synthetic Profile Distribution ──")
    safe_total = 0
    risky_total = 0
    for cfg in archetype_configs:
        count = distribution_counts[cfg["name"]]
        print(f"{cfg['name']:<22}:  {count}")
        if cfg["label"] == 0: safe_total += count
        else: risky_total += count
    print(f"\nTotal safe:     {safe_total}")
    print(f"Total default:  {risky_total}")

    return np.array(results_X, dtype=np.float32), np.array(results_y, dtype=np.int32)

def _xgb_params(scale_pos_weight: float) -> dict:
    """Shared XGBoost hyperparameters."""
    return {
        "objective": "binary:logistic",
        "eval_metric": "auc",
        "max_depth": 6,
        "eta": 0.05,
        "subsample": 0.8,
        "colsample_bytree": 0.6,
        "min_child_weight": 5,
        "scale_pos_weight": scale_pos_weight,
        "tree_method": "hist",
        "seed": RANDOM_SEED
    }


def main():
    # ── Step 1: Load CIBIL vectors ──────────────────────────────
    if not os.path.exists(VECTORS_PATH):
        print(f"ERROR: {VECTORS_PATH} not found. Please run the mapping script first.")
        sys.exit(1)

    print(f"Loading data from {VECTORS_PATH}...")
    with open(VECTORS_PATH, "r") as f:
        data = json.load(f)

    print(f"Loaded {len(data)} CIBIL vectors")

    X_list, y_list = [], []
    for entry in data:
        label = entry["label"]
        features_dict = entry["features"]
        vector = [float(features_dict.get(name, 0.0)) for name in FEATURE_NAMES]
        X_list.append(vector)
        y_list.append(label)

    X_real = np.array(X_list, dtype=np.float32)
    y_real = np.array(y_list, dtype=np.int32)

    # ── Step 2: Train Model A — CIBIL (13 features) ─────────────
    print("\n" + "=" * 55)
    print("Training Model A — CIBIL (12 features)")
    print("=" * 55)

    # Slice to 12 CIBIL columns by index position in FEATURE_NAMES
    cibil_indices = [FEATURE_NAMES.index(f) for f in CIBIL_FEATURE_NAMES]
    X_cibil_13 = X_real[:, cibil_indices]
    y_cibil = y_real

    safe_count_a = int(np.sum(y_cibil == 0))
    default_count_a = int(np.sum(y_cibil == 1))
    spw_a = safe_count_a / max(default_count_a, 1)
    print(f"CIBIL samples: {len(X_cibil_13)}  (Safe: {safe_count_a}, Default: {default_count_a})")
    print(f"scale_pos_weight: {spw_a:.2f}")

    Xa_train, Xa_hold, ya_train, ya_hold = train_test_split(
        X_cibil_13, y_cibil, test_size=0.20, stratify=y_cibil, random_state=RANDOM_SEED
    )

    wa_train = np.ones(len(Xa_train), dtype=np.float32)
    dta = xgb.DMatrix(Xa_train, label=ya_train, weight=wa_train, feature_names=CIBIL_FEATURE_NAMES)
    dha = xgb.DMatrix(Xa_hold, label=ya_hold, feature_names=CIBIL_FEATURE_NAMES)

    print("Training XGBoost Model A...")
    booster_a = xgb.train(
        _xgb_params(spw_a), dta,
        num_boost_round=500,
        evals=[(dta, "train"), (dha, "holdout")],
        early_stopping_rounds=30,
        verbose_eval=50
    )

    probs_a = booster_a.predict(dha)
    auc_a = roc_auc_score(ya_hold, probs_a)
    print(f"\nModel A Holdout AUC: {auc_a:.4f}")
    if auc_a < MIN_AUC_THRESHOLD:
        print(f"WARNING: Model A AUC {auc_a:.4f} below threshold {MIN_AUC_THRESHOLD}.")

    booster_a.save_model(MODEL_CIBIL_PATH)
    print(f"Model A saved → {MODEL_CIBIL_PATH}")

    # CIBIL band calibration (Model A)
    income_idx_13 = CIBIL_FEATURE_NAMES.index("avg_monthly_inflow")
    incomes_a = Xa_hold[:, income_idx_13]
    scores_a = np.clip(900 - (probs_a * 600).astype(int), 300, 900)
    cal_df_a = pd.DataFrame({"income": incomes_a, "score": scores_a, "label": ya_hold})
    bins = [0, 15000, 30000, 50000, 100000, 1_000_000]
    band_labels = ["0-15k", "15k-30k", "30k-50k", "50k-100k", "100k+"]
    cal_df_a["income_band"] = pd.cut(cal_df_a["income"], bins=bins, labels=band_labels)
    print("\n── Model A: CIBIL Band Calibration ──")
    print(f"{'Income Band':<15} {'Avg Score':>12} {'Count':>10} {'Def Rate':>12}")
    print("-" * 55)
    for _, row in cal_df_a.groupby("income_band", observed=True).agg(
        avg_score=("score", "mean"), count=("score", "count"), default_rate=("label", "mean")
    ).reset_index().iterrows():
        print(f"{row['income_band']:<15} {row['avg_score']:>12.1f} {row['count']:>10.0f} {row['default_rate']:>12.2%}")

    # ── Step 3: Generate synthetic data for Model B ──────────────
    print("\n" + "=" * 55)
    print("Generating Synthetic Profiles for Model B")
    print("=" * 55)

    X_synthetic, y_synthetic = generate_inline_synthetic(15000, FEATURE_NAMES)
    print(f"Generated {len(X_synthetic)} synthetic profiles via inline generator.")

    # ── Step 4: Train Model B — Synthetic (20 features) ─────────
    print("\n" + "=" * 55)
    print("Training Model B — Synthetic (20 features)")
    print("=" * 55)

    safe_count_b = int(np.sum(y_synthetic == 0))
    default_count_b = int(np.sum(y_synthetic == 1))
    spw_b = safe_count_b / max(default_count_b, 1)
    print(f"Synthetic samples: {len(X_synthetic)}  (Safe: {safe_count_b}, Default: {default_count_b})")
    print(f"scale_pos_weight: {spw_b:.2f}")

    Xb_train, Xb_hold, yb_train, yb_hold = train_test_split(
        X_synthetic, y_synthetic, test_size=0.20, stratify=y_synthetic, random_state=RANDOM_SEED
    )

    wb_train = np.ones(len(Xb_train), dtype=np.float32)
    dtb = xgb.DMatrix(Xb_train, label=yb_train, weight=wb_train, feature_names=FEATURE_NAMES)
    dhb = xgb.DMatrix(Xb_hold, label=yb_hold, feature_names=FEATURE_NAMES)

    print("Training XGBoost Model B...")
    booster_b = xgb.train(
        _xgb_params(spw_b), dtb,
        num_boost_round=500,
        evals=[(dtb, "train"), (dhb, "holdout")],
        early_stopping_rounds=30,
        verbose_eval=50
    )

    probs_b = booster_b.predict(dhb)
    auc_b = roc_auc_score(yb_hold, probs_b)
    print(f"\nModel B Holdout AUC: {auc_b:.4f}")
    if auc_b < MIN_AUC_THRESHOLD:
        print(f"WARNING: Model B AUC {auc_b:.4f} below threshold {MIN_AUC_THRESHOLD}.")

    booster_b.save_model(MODEL_SYNTHETIC_PATH)
    print(f"Model B saved → {MODEL_SYNTHETIC_PATH}")

    # Model B top features
    importance_b = booster_b.get_score(importance_type="weight")
    sorted_imp_b = sorted(importance_b.items(), key=lambda x: x[1], reverse=True)
    print("\nTop 10 features — Model B (Weight):")
    for feat, sc in sorted_imp_b[:10]:
        print(f"  {feat}: {sc}")

    # ── Final Summary ────────────────────────────────────────────
    print("\n── Two-Model Training Summary ──")
    print(f"Model A (CIBIL):      AUC = {auc_a:.4f}  →  {MODEL_CIBIL_PATH}")
    print(f"Model B (Synthetic):  AUC = {auc_b:.4f}  →  {MODEL_SYNTHETIC_PATH}")
    print("\nMODEL TRAINING COMPLETE")

if __name__ == "__main__":
    main()
