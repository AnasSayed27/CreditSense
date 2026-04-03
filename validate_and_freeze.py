import os
import sys
import json
import subprocess
import re
from datetime import datetime

# Ensure project root is in path
sys.path.insert(0, os.getcwd())

# Import project components
try:
    from app.cleaner import clean_fi_data
    from app.features import extract_features
    from app.model import score, get_band
except ImportError as e:
    print(f"ERROR: Could not import app components: {e}")
    print("Ensure you are running this from the project root and the virtual env is active.")
    sys.exit(1)

# Configuration
TEST_PROFILES = [
    {
        "name": "stable_income_strict.json",
        "path": "raw_test/stable_income_strict.json",
        "min": 750,
        "max": 901,
        "desc": "stable_salaried"
    },
    {
        "name": "gig_worker_strict.json",
        "path": "raw_test/gig_worker_strict.json",
        "min": 550,
        "max": 700,
        "desc": "gig_worker"
    },
    {
        "name": "high_risk_strict.json",
        "path": "raw_test/high_risk_strict.json",
        "min": 0,
        "max": 450,
        "desc": "high_risk"
    }
]

def main():
    print("=" * 60)
    print("CreditSense — Final Validation & Freeze")
    print("=" * 60)

    pass_all = True

    # ── Check 1: validate_setu_profiles.py ──
    print("\n[CHECK 1] Running validate_setu_profiles.py...")
    try:
        test_script = os.path.join("tests", "validate_setu_profiles.py")
        result = subprocess.run([sys.executable, test_script], 
                                capture_output=True, text=True, check=False)
        output = result.stdout
        
        check1_passed = True
        if result.returncode != 0:
            print("CHECK 1 FAILED: Subprocess returned error code.")
            print(output)
            check1_passed = False
        else:
            pass_count = len(re.findall(r"\[PASS\]", output))
            fail_count = len(re.findall(r"\[FAIL\]", output))

            if fail_count > 0 or pass_count < 6:
                print(f"CHECK 1 FAILED: Validation script reported {fail_count} failures.")
                print(output)
                check1_passed = False
            else:
                stable_match = re.search(r"Stable Salaried\s+.*?\s+(\d+)\s+", output)
                bounce_match = re.search(r"Bounce-Heavy Defaulter\s+.*?\s+(\d+)\s+", output)

                if not stable_match or not bounce_match:
                    print("CHECK 1 FAILED: Could not parse archetype scores from output.")
                    check1_passed = False
                else:
                    stable_score = int(stable_match.group(1))
                    bounce_score = int(bounce_match.group(1))

                    if stable_score < 750:
                        print(f"CHECK 1 FAILED: Stable Salaried score {stable_score} < 750.")
                        check1_passed = False
                    if bounce_score > 350:
                        print(f"CHECK 1 FAILED: Bounce Heavy score {bounce_score} > 350.")
                        check1_passed = False

        if check1_passed:
            print("✓ Check 1 PASSED")
        else:
            pass_all = False

    except Exception as e:
        print(f"CHECK 1 FAILED: Unexpected error: {e}")
        pass_all = False

    # ── Check 2: Run 3 test profiles through full pipeline ──
    print("\n[CHECK 2] Validating production test profiles...")
    check2_passed = True
    for profile in TEST_PROFILES:
        path = profile["path"]
        if not os.path.exists(path):
            print(f"  [FAIL] Test profile {path} not found.")
            check2_passed = False
            continue
        
        with open(path, "r") as f:
            raw_data = json.load(f)
        
        cleaned = clean_fi_data(raw_data)
        features = extract_features(cleaned)
        s = score(features)
        band = get_band(s)
        
        if profile["min"] <= s <= profile["max"]:
            print(f"  [PASS] Profile: {profile['desc']:<15} | Score: {s:>4} | Band: {band}")
        else:
            print(f"  [FAIL] Profile: {profile['desc']:<15} | Score: {s:>4} | Band: {band} (Expected {profile['min']}-{profile['max']})")
            check2_passed = False
            
    if check2_passed:
        print("✓ Check 2 PASSED")
    else:
        pass_all = False

    # ── Check 3: Verify both models exist ──
    print("\n[CHECK 3] Verifying model files...")
    check3_passed = True

    for model_file in ["model_cibil.ubj", "model_synthetic.ubj"]:
        if not os.path.exists(model_file):
            print(f"  [FAIL] {model_file} — FILE NOT FOUND")
            check3_passed = False
        else:
            mtime = os.path.getmtime(model_file)
            size_kb = os.path.getsize(model_file) / 1024
            dt = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
            print(f"  [OK]   {model_file}")
            print(f"         Size:     {size_kb:.1f} KB")
            print(f"         Modified: {dt}")

    if check3_passed:
        print("✓ Check 3 PASSED")
    else:
        pass_all = False

    if pass_all:
        print("\n" + "=" * 60)
        print("MODEL READY FOR PILOT")
        print("=" * 60)
    else:
        print("\n" + "!" * 60)
        print("VALIDATION FAILED")
        print("!" * 60)
        sys.exit(1)

if __name__ == "__main__":
    main()
