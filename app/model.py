"""
CreditSense — Runtime credit scoring and SHAP explainability.

Loads two pre-trained XGBoost models ONCE at module import.
Provides score() (60/40 blended probability) and explain() for inference.
NO training at runtime.
"""

import logging
import os
import sys
from collections import OrderedDict
from typing import List, Union

import numpy as np
import shap
import xgboost as xgb

from app.config import get_settings

logger = logging.getLogger(__name__)

# ── Single source of truth for feature ordering ───────────────
# Must match features.py FEATURE_NAMES and train_model.py columns exactly.
FEATURE_ORDER = [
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

# 13 CIBIL-derivable features for Model A — must match train_on_cibil_v2.py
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
# Precompute slice indices once at import
_CIBIL_INDICES = [FEATURE_ORDER.index(f) for f in CIBIL_FEATURE_NAMES]

# Features that should be hidden from client rationales (optional)
ZERO_FILLED_FEATURES = frozenset({})

# ── SHAP Rationale Map (all 20 features) ──────────────────────
# (positive_shap_msg, negative_shap_msg)
RATIONALE_MAP = {
    "avg_monthly_inflow":       ("Consistent income detected",                              "Low or irregular income"),
    "income_cv":                ("Stable monthly income",                                  "High income volatility"),
    "salary_consistency":       ("Regular salaried income detected",                       "Irregular or missing salary"),
    "ecs_bounce_count":         ("No outward bounces recorded",                            "Outward cheque/ECS bounces found"),
    "eom_balance_avg":          ("Healthy end-of-month balance",                           "Low end-of-month balance"),
    "eom_balance_min":          ("Balance never went critically low",                      "Balance dropped very low"),
    "recurring_debit_count":    ("Low recurring obligations",                              "High recurring EMI/debit burden"),
    "cash_withdrawal_ratio":    ("Low cash dependency",                                    "High cash withdrawal usage"),
    "merchant_diversity":       ("Varied spending pattern across multiple merchants",      "Spending concentrated in few transaction types"),
    "upi_inflow_ratio":         ("Healthy UPI inflows",                                    "Low or no UPI inflows"),
    "debit_to_credit_ratio":    ("Spending within income limits",                          "Spending exceeds income"),
    "balance_trend":            ("Account balance is growing",                             "Account balance is declining"),
    "large_credit_count":       ("Income credits within normal expected range",            "Irregular large credit events — income pattern unclear"),
    "night_txn_ratio":          ("Normal transaction timing",                              "High proportion of night transactions"),
    "refund_count":             ("Few refunds or reversals",                               "Frequent refunds detected"),
    "avg_monthly_outflow":      ("Monthly spending well within income range",              "Monthly outflows elevated relative to detected income"),
    "months_with_zero_balance": ("No months with zero balance",                           "Balance hit zero in some months"),
    "inflow_trend":             ("Income trending upward recently",                        "Income declining recently"),
    "credit_count":             ("Regular inbound transaction activity detected",          "Few inbound transactions — limited income visibility"),
    "debit_count":              ("Transaction frequency consistent with income level",     "High volume of outgoing transactions relative to credits"),
}

# ── Module-level singletons — loaded ONCE at import ───────────
_settings = get_settings()

# Model A: CIBIL (13 features)
_model_cibil = None
if os.path.exists(_settings.model_cibil_path):
    try:
        _m = xgb.Booster()
        _m.load_model(_settings.model_cibil_path)
        _model_cibil = _m
        logger.info("model_cibil_loaded path=%s", _settings.model_cibil_path)
    except Exception as _e:
        logger.warning("model_cibil_load_failed path=%s error=%s", _settings.model_cibil_path, _e)
else:
    logger.warning("model_cibil_missing path=%s", _settings.model_cibil_path)

# Model B: Synthetic behavioral (20 features)
_model_synthetic = None
if os.path.exists(_settings.model_synthetic_path):
    try:
        _m = xgb.Booster()
        _m.load_model(_settings.model_synthetic_path)
        _model_synthetic = _m
        logger.info("model_synthetic_loaded path=%s", _settings.model_synthetic_path)
    except Exception as _e:
        logger.warning("model_synthetic_load_failed path=%s error=%s", _settings.model_synthetic_path, _e)
else:
    logger.warning("model_synthetic_missing path=%s", _settings.model_synthetic_path)

if _model_cibil is None and _model_synthetic is None:
    raise RuntimeError(
        "Neither model_cibil.ubj nor model_synthetic.ubj found. "
        "Run python train_on_cibil_v2.py first."
    )

# SHAP explainers for both models. Build only if available.
_explainer_cibil = None
if _model_cibil is not None:
    _explainer_cibil = shap.TreeExplainer(_model_cibil)

_explainer_synthetic = None
if _model_synthetic is not None:
    _explainer_synthetic = shap.TreeExplainer(_model_synthetic)


# ── Internal helpers ──────────────────────────────────────────

def _to_array(feature_vector: Union[List[float], OrderedDict, dict]) -> np.ndarray:
    """Convert any accepted input to a (1, 20) numpy array in FEATURE_ORDER."""
    if isinstance(feature_vector, (OrderedDict, dict)):
        values = [float(feature_vector.get(name, 0.0)) for name in FEATURE_ORDER]
    else:
        values = [float(v) for v in feature_vector]
    return np.array(values, dtype=np.float64).reshape(1, -1)


def _get_blending_weights(x: np.ndarray) -> tuple[float, float, str]:
    """
    Returns (blend_a, blend_b, category) based on profile logic.
    x must be (1, 20) array.
    """
    idx_salary_consistency = FEATURE_ORDER.index("salary_consistency")
    idx_ecs_bounce_count = FEATURE_ORDER.index("ecs_bounce_count")
    idx_dti_ratio = FEATURE_ORDER.index("debit_to_credit_ratio")

    # Tier 1: Formal Salaried (Stable, low bounces)
    is_formal_salaried = (
        x[0, idx_salary_consistency] >= 0.6 and
        x[0, idx_ecs_bounce_count] <= 1.0
    )

    # Tier 2: Behavioral Risk (Actual repayment issues or extreme burden)
    is_behavioral_risk = (
        x[0, idx_ecs_bounce_count] >= 3.0 or
        x[0, idx_dti_ratio] >= 1.8 or
        (x[0, idx_salary_consistency] < 0.2 and x[0, idx_ecs_bounce_count] >= 2.0)
    )

    # Tier 3: Gig Moderate (Low consistency but safe repayment)
    is_gig_moderate = (
        not is_formal_salaried and
        not is_behavioral_risk and
        x[0, idx_salary_consistency] < 0.5 and
        x[0, idx_ecs_bounce_count] <= 1.0 and
        x[0, idx_dti_ratio] < 1.3
    )

    if is_formal_salaried:
        blend_a, blend_b = 0.80, 0.20
    elif is_behavioral_risk:
        blend_a, blend_b = 0.10, 0.90
    elif is_gig_moderate:
        blend_a, blend_b = 0.40, 0.60
    else:
        blend_a, blend_b = 0.50, 0.50

    category = (
        "formal" if is_formal_salaried 
        else "behavioral" if is_behavioral_risk 
        else "gig" if is_gig_moderate 
        else "default"
    )
    return blend_a, blend_b, category


# ── Public API ────────────────────────────────────────────────

def get_band(credit_score: int) -> str:
    """Map a 300–900 score to a risk band label."""
    if credit_score >= 750:
        return "Low Risk"
    elif credit_score >= 600:
        return "Medium Risk"
    elif credit_score >= 450:
        return "High Risk"
    else:
        return "Very High Risk"


# ---------------------------------------------------------------------------
# THREAD SAFETY & FLOOR VECTOR UTILITIES
# ---------------------------------------------------------------------------

# DEPRECATION / THREAD-SAFETY NOTE:
# _last_score_was_floor is maintained only for legacy backward compatibility.
# In concurrent environments, explain() and explain_full() directly call is_zero_floor_vector()
# on the input vector to guarantee 100% thread-safe isolation.
_last_score_was_floor = False


def is_zero_floor_vector(feature_vector: Union[List[float], OrderedDict, dict, np.ndarray]) -> bool:
    """
    Check if the input feature vector is completely zero (all 20 features near zero).
    Only vectors where all 20 features are zero (empty/dormant statements) are clamped to 300.
    Thin-file borrowers with 15-19 zeroes who have clean positive inflow/balance are NOT clamped.
    """
    x = _to_array(feature_vector) if not isinstance(feature_vector, np.ndarray) else feature_vector
    return bool(int(np.sum(np.abs(x) < 1e-9)) == 20)


def score(feature_vector: Union[List[float], OrderedDict, dict]) -> int:
    """
    Score a 20-feature vector → credit score in [300, 900].

    Uses profile-conditional blended probability from two XGBoost models:
      - Model A (CIBIL, 13 features)
      - Model B (Synthetic, 20 feats)

    Falls back to whichever model is available if one is missing.
    Maps final P(default) linearly:  score = 900 - int(p * 600).
    Clips to max(300, min(900, result)).
    """
    global _last_score_was_floor
    _last_score_was_floor = False

    x = _to_array(feature_vector)  # shape (1, 20)
    if is_zero_floor_vector(x):
        logger.warning("score_floor_applied: all-zero vector detected (20/20 zero) — returning minimum score 300")
        _last_score_was_floor = True
        return 300

    blend_a, blend_b, category = _get_blending_weights(x)
    logger.info("blend_category=%s blend_a=%.2f blend_b=%.2f",
                category, blend_a, blend_b)

    prob_a: float | None = None
    prob_b: float | None = None

    if _model_cibil is not None:
        x_13 = x[:, _CIBIL_INDICES]  # (1, 13)
        prob_a = float(_model_cibil.predict(xgb.DMatrix(x_13, feature_names=CIBIL_FEATURE_NAMES))[0])

    if _model_synthetic is not None:
        prob_b = float(_model_synthetic.predict(xgb.DMatrix(x, feature_names=FEATURE_ORDER))[0])

    if prob_a is not None and prob_b is not None:
        final_prob = (prob_a * blend_a) + (prob_b * blend_b)
    elif prob_a is not None:
        final_prob = prob_a
    else:
        final_prob = prob_b  # type: ignore[assignment]

    raw_score = 900 - int(final_prob * 600)
    clipped = max(300, min(900, raw_score))
    logger.info("score_computed raw=%d clipped=%d prob_a=%s prob_b=%s",
                raw_score, clipped,
                f"{prob_a:.4f}" if prob_a is not None else "N/A",
                f"{prob_b:.4f}" if prob_b is not None else "N/A")
    return clipped


def explain(
    feature_vector: Union[List[float], OrderedDict, dict],
    top_n: int = 3,
) -> List[str]:
    """
    Return plain-English rationale for the top N SHAP contributors.
    Uses blended SHAP from both models for consistency with score.
    Thread-safe: checks vector directly via is_zero_floor_vector().
    """
    if is_zero_floor_vector(feature_vector):
        return [
            "Insufficient transaction history to assess creditworthiness",
            "No financial activity detected in the linked accounts",
            "Please link active bank accounts for accurate scoring"
        ]

    weights = explain_weights(feature_vector)
    if not weights:
        return ["Model explainer not available."]

    # Rank all features by absolute blended SHAP value (descending)
    ranked_features = sorted(weights.items(), key=lambda x: abs(x[1]), reverse=True)

    reasons: List[str] = []
    for name, shap_val in ranked_features:
        if len(reasons) >= top_n:
            break

        if name in ZERO_FILLED_FEATURES:
            continue

        if name in RATIONALE_MAP:
            pos_msg, neg_msg = RATIONALE_MAP[name]
            reasons.append(pos_msg if shap_val <= 0 else neg_msg)
        else:
            reasons.append(f"Feature {name} contributed to this score.")

    return reasons


def explain_full(
    feature_vector: Union[List[float], OrderedDict, dict]
) -> List[str]:
    """
    Return plain-English rationale for ALL features with non-zero blended SHAP values.
    Thread-safe: checks vector directly via is_zero_floor_vector().
    """
    if is_zero_floor_vector(feature_vector):
        return [
            "Insufficient transaction history to assess creditworthiness",
            "No financial activity detected in the linked accounts",
            "Please link active bank accounts for accurate scoring"
        ]

    weights = explain_weights(feature_vector)
    if not weights:
        return ["Model explainer not available."]

    # Rank all features by absolute SHAP value (descending)
    ranked_features = sorted(weights.items(), key=lambda x: abs(x[1]), reverse=True)

    reasons: List[str] = []
    for name, shap_val in ranked_features:
        if name in ZERO_FILLED_FEATURES:
            continue
        
        # Only include if there is a noticeable contribution
        if abs(shap_val) < 1e-4:
            continue

        if name in RATIONALE_MAP:
            pos_msg, neg_msg = RATIONALE_MAP[name]
            reasons.append(pos_msg if shap_val <= 0 else neg_msg)
        else:
            reasons.append(f"Feature {name} contributed to this score.")

    return reasons


def explain_weights(
    feature_vector: Union[List[float], OrderedDict, dict]
) -> dict[str, float]:
    """
    Return blended SHAP values for all 20 features.
    Used for generating bar charts and granular audit trails.
    """
    x = _to_array(feature_vector)
    blend_a, blend_b, _ = _get_blending_weights(x)

    combined_vals = np.zeros(20)

    # Model A SHAP (13 features)
    if _explainer_cibil is not None and blend_a > 0:
        x_13 = x[:, _CIBIL_INDICES]
        shap_a = _explainer_cibil.shap_values(x_13)
        vals_a = shap_a[1][0] if isinstance(shap_a, list) else shap_a[0]
        # Map values back to 20-feature space
        for i, idx_in_20 in enumerate(_CIBIL_INDICES):
            combined_vals[idx_in_20] += vals_a[i] * blend_a

    # Model B SHAP (20 features)
    if _explainer_synthetic is not None and blend_b > 0:
        shap_b = _explainer_synthetic.shap_values(x)
        vals_b = shap_b[1][0] if isinstance(shap_b, list) else shap_b[0]
        combined_vals += vals_b * blend_b

    weights = {}
    for idx, name in enumerate(FEATURE_ORDER):
        if name in ZERO_FILLED_FEATURES:
            continue
        weights[name] = float(combined_vals[idx])

    return weights
