"""
CreditSense — Data Enrichment Path.
Provides secondary insights separate from the core scoring pipeline.
Rules:
- Round amounts to nearest ₹500/₹1000.
- Timestamps as YYYY-MM only.
- No "verified" labels.
- Isolated errors (never propagates to score).
"""

import logging
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional
import app.features

logger = logging.getLogger(__name__)

def compute_bounce_timeline(cleaned_txns: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Analyzes bounce events over time without exposing exact dates."""
    try:
        now = datetime.now(timezone.utc)
        bounces = [t for t in cleaned_txns if t.get("is_bounce")]
        
        monthly_events = {}
        recent_count = 0
        older_count = 0
        
        # Use latest transaction as reference point (not today's date)
        # to avoid stale demo profiles showing 0 recent bounces.
        data_end = max(
            (t["timestamp"] for t in cleaned_txns if t.get("timestamp")),
            default=now,
        )
        
        for b in bounces:
            ts = b.get("timestamp")
            if not ts:
                continue
            
            month_str = ts.strftime("%Y-%m")
            b_type = b.get("bounce_type") or "unknown"
            
            if month_str not in monthly_events:
                monthly_events[month_str] = {"month": month_str, "count": 0, "types": set()}
            
            monthly_events[month_str]["count"] += 1
            monthly_events[month_str]["types"].add(b_type)
            
            # Period check relative to data window, not today
            if (data_end - ts).days <= 90:
                recent_count += 1
            else:
                older_count += 1
        
        # Convert types set to list for JSON serialization
        events_list = []
        for m in sorted(monthly_events.keys(), reverse=True):
            entry = monthly_events[m]
            entry["types"] = list(entry["types"])
            events_list.append(entry)
            
        logger.info("compute_bounce_timeline success count=%d", len(bounces))
        return {
            "total_bounces": len(bounces),
            "bounce_events": events_list,
            "recent_bounces": recent_count,
            "older_bounces": older_count
        }
    except Exception as e:
        logger.error("compute_bounce_timeline failure error=%s", type(e).__name__)
        return {
            "total_bounces": 0,
            "bounce_events": [],
            "recent_bounces": 0,
            "older_bounces": 0
        }

def compute_income_summary(cleaned_txns: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Provides high-level income overview with rounded ranges."""
    try:
        from app.features import detect_income_meta
        res = detect_income_meta(cleaned_txns)
        detected = res.get("detected", False)
        median_val = res.get("estimated_monthly", 0.0)
        
        # Round to nearest 500
        rounded_median = round(median_val / 500) * 500
        
        range_str = "None detected"
        if detected and rounded_median > 0:
            low = round((rounded_median * 0.9) / 500) * 500
            high = round((rounded_median * 1.1) / 500) * 500
            range_str = f"₹{low:,}–₹{high:,}"
            
        # Last income date
        last_ts = None
        income_txns = [t for t in cleaned_txns if t.get("is_salary")]
        # Also check pattern matches if no keywords found
        if not income_txns and detected:
            income_txns = [t for t in cleaned_txns if t["type"] == "CREDIT" and abs(t["amount"] - median_val)/ (median_val or 1) <= 0.25]
            
        months_with_income = res.get("months_detected", 0)
        if income_txns:
            last_ts = max(t["timestamp"] for t in income_txns if t.get("timestamp"))
            if detected:
                distinct_months = set()
                for t in income_txns:
                    ts = t.get("timestamp")
                    if ts:
                        distinct_months.add(ts.strftime("%Y-%m"))
                months_with_income = max(months_with_income, len(distinct_months), 1)
            
        # Calculate days relative to the most recent transaction in the dataset,
        # not today's date — avoids stale results when data isn't real-time.
        data_end = max(
            (t["timestamp"] for t in cleaned_txns if t.get("timestamp")),
            default=None,
        )
        reference_date = data_end or datetime.now(timezone.utc)
        days_since = (reference_date - last_ts).days if last_ts else None
        
        logger.info("compute_income_summary success detected=%s", detected)
        return {
            "formal_credits_detected": detected,
            "detection_method": res.get("method", "none"),
            "months_with_income": months_with_income,
            "estimated_monthly_range": range_str,
            "days_since_last_income": days_since
        }
    except Exception as e:
        logger.error("compute_income_summary failure error=%s", type(e).__name__)
        return {
            "formal_credits_detected": False,
            "detection_method": "none",
            "months_with_income": 0,
            "estimated_monthly_range": "Unknown",
            "days_since_last_income": None
        }

def compute_emi_summary(cleaned_txns: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Estimates monthly EMI burden using reliable Setu prefixes."""
    try:
        from app.features import detect_income_meta
        emi_txns = []
        for t in cleaned_txns:
            if t["type"] != "DEBIT":
                continue
            narration = t.get("narration", "").upper()
            # Reliable prefixes in real Setu format
            if narration.startswith("NACH") or narration.startswith("ECS"):
                emi_txns.append(t)
            elif any(k in narration for k in ["EMI", "LOAN"]):
                emi_txns.append(t)
                
        # Group by month to find average burden
        monthly_burden = {}
        for t in emi_txns:
            m = t["timestamp"].strftime("%Y-%m") if t.get("timestamp") else "unknown"
            monthly_burden[m] = monthly_burden.get(m, 0.0) + t["amount"]
            
        avg_emi = 0.0
        if monthly_burden:
            avg_emi = sum(monthly_burden.values()) / len(monthly_burden)
            
        # Round to nearest 100
        rounded_emi = round(avg_emi / 100) * 100
            
        # Ratio
        income_info = detect_income_meta(cleaned_txns)
        income_detected = income_info.get("detected", False)
        median_income = income_info.get("estimated_monthly", 0.0)
        
        # Calculate avg inflow purely from credits
        credits = [float(t.get("amount", 0)) for t in cleaned_txns if t.get("type") == "CREDIT"]
        credit_months = len({t["timestamp"].strftime("%Y-%m") for t in cleaned_txns if t.get("timestamp")}) or 1
        avg_inflow = sum(credits) / credit_months
        
        ratio = None
        ratio_basis = "none"  # Tracks what the denominator actually was
        if income_detected and median_income > 0:
            ratio = float(rounded_emi / median_income)
            ratio_basis = "income"
        elif avg_inflow > 0:
            # Fallback to total monthly inflow if no "formal" salary detected
            ratio = float(rounded_emi / avg_inflow)
            ratio_basis = "inflow"
            
        # Label is dynamic — only show caveat when EMIs were actually found
        label = (
            "Minimum detected — informal obligations may be higher"
            if len(emi_txns) > 0
            else "No EMI or loan repayments detected"
        )
        logger.info("compute_emi_summary success count=%d", len(emi_txns))
        return {
            "detected_emi_transactions": len(emi_txns),
            "estimated_monthly_emi": float(rounded_emi),
            "emi_to_income_ratio": ratio,
            "emi_ratio_basis": ratio_basis,
            "label": label
        }
    except Exception as e:
        logger.error("compute_emi_summary failure error=%s", type(e).__name__)
        return {
            "detected_emi_transactions": 0,
            "estimated_monthly_emi": 0.0,
            "emi_to_income_ratio": None,
            "emi_ratio_basis": "none",
            "label": "No EMI or loan repayments detected"
        }

def compute_data_freshness(fi_result: Any, consent_id: str) -> Dict[str, Any]:
    """Captures history depth and source metadata with masked identifiers."""
    try:
        # Always treat fi_result as a plain dict
        # Try "data" key first (real Setu FIP 2 format)
        # Fall back to "fips" key (legacy format)
        if isinstance(fi_result, dict):
            fips_list = fi_result.get("data") or fi_result.get("fips") or []
        else:
            fips_list = []
            
        logger.info("compute_data_freshness fips_count=%d", len(fips_list))
        account_count = 0
        all_timestamps = []
        global_start_dates = []
        global_end_dates = []

        for fip_entry in fips_list:
            if not isinstance(fip_entry, dict):
                continue
            accounts = fip_entry.get("accounts") or fip_entry.get("Accounts") or []
            account_count += len(accounts)
            for acc in accounts:
                if not isinstance(acc, dict):
                    continue
                # Handle both real Setu FIP 2 format and legacy format
                # Nested: acc -> data -> account -> transactions
                data_block = acc.get("data") or {}
                account_inner = data_block.get("account") or data_block.get("Account") or {}
                
                # If nested 'account' is missing, try flat block (legacy fallback)
                if not account_inner:
                    account_inner = data_block
                    
                txns_block = (
                    account_inner.get("transactions") or
                    account_inner.get("Transactions") or {}
                )
                
                # Collect startDate and endDate if present
                sd = txns_block.get("startDate")
                if sd: global_start_dates.append(sd)
                ed = txns_block.get("endDate")
                if ed: global_end_dates.append(ed)
                
                txn_list = (
                    txns_block.get("transaction") or
                    txns_block.get("Transaction") or []
                )
                
                for t in txn_list:
                    if not isinstance(t, dict):
                        continue
                    ts_str = t.get("transactionTimestamp") or t.get("date")
                    if ts_str:
                        all_timestamps.append(ts_str)
                        
        earliest = "Unknown"
        latest = "Unknown"
        months_history = 0
        
        # Primary: Use startDate / endDate from the payload
        start_dates_parsed = []
        for d_str in global_start_dates:
            try: start_dates_parsed.append(datetime.fromisoformat(d_str.replace("Z", "+00:00")))
            except: pass
            
        end_dates_parsed = []
        for d_str in global_end_dates:
            try: end_dates_parsed.append(datetime.fromisoformat(d_str.replace("Z", "+00:00")))
            except: pass

        if start_dates_parsed and end_dates_parsed:
            min_d = min(start_dates_parsed)
            max_d = max(end_dates_parsed)
            earliest = min_d.strftime("%Y-%m")
            latest = max_d.strftime("%Y-%m")
            months_history = (max_d.year - min_d.year) * 12 + (max_d.month - min_d.month)
        elif all_timestamps:
            # Fallback: Parse to find min/max from individual transactions
            dates = []
            for ts_str in all_timestamps:
                try:
                    d = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    dates.append(d)
                except: continue
            
            if dates:
                min_d = min(dates)
                max_d = max(dates)
                earliest = min_d.strftime("%Y-%m")
                latest = max_d.strftime("%Y-%m")
                months_history = (max_d.year - min_d.year) * 12 + (max_d.month - min_d.month)
                
        masked_consent = f"{consent_id[:8]}..." if consent_id else "unknown"
        
        logger.info("compute_data_freshness success accounts=%d", account_count)
        return {
            "scored_at": datetime.now(timezone.utc).strftime("%Y-%m"),
            "data_fetched_via": "RBI Account Aggregator — Setu",
            "consent_id_masked": masked_consent,
            "accounts_linked": account_count,
            "transaction_history_months": months_history,
            "earliest_transaction": earliest,
            "latest_transaction": latest
        }
    except Exception as e:
        logger.error("compute_data_freshness failure error=%s, type=%s", str(e), type(fi_result).__name__)
        return {
            "scored_at": datetime.now(timezone.utc).strftime("%Y-%m"),
            "data_fetched_via": "RBI Account Aggregator — Setu",
            "consent_id_masked": "unknown",
            "accounts_linked": 0,
            "transaction_history_months": 0,
            "earliest_transaction": "Unknown",
            "latest_transaction": "Unknown"
        }

def compute_all_enrichment(cleaned_txns: List[Dict[str, Any]], fi_result: Any, consent_id: str) -> Dict[str, Any]:
    """Orchestrates all enrichment functions with strict isolation."""
    report = {"consent_id": consent_id}
    
    try:
        report["bounce_timeline"] = compute_bounce_timeline(cleaned_txns)
    except Exception as e:
        import traceback
        logger.error("enrichment_wrapper_failed func=compute_bounce_timeline error=%s trace=%s", type(e).__name__, traceback.format_exc())
        report["bounce_timeline"] = None
        
    try:
        report["income_summary"] = compute_income_summary(cleaned_txns)
    except Exception as e:
        logger.error("enrichment_wrapper_failed func=compute_income_summary error=%s", type(e).__name__)
        report["income_summary"] = None
        
    try:
        report["emi_summary"] = compute_emi_summary(cleaned_txns)
    except Exception as e:
        logger.error("enrichment_wrapper_failed func=compute_emi_summary error=%s", type(e).__name__)
        report["emi_summary"] = None
        
    try:
        report["data_freshness"] = compute_data_freshness(fi_result, consent_id)
    except Exception as e:
        logger.error("enrichment_wrapper_failed func=compute_data_freshness error=%s", type(e).__name__)
        report["data_freshness"] = None
        
    return report
