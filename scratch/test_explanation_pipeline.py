import sys
import os
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.abspath("backend"))

from services.analysis_service import (
    execute_descriptive_analysis,
    execute_comparative_analysis,
    execute_relationship_analysis,
    execute_distribution_analysis,
    execute_outlier_analysis,
)
from services.ai_service import (
    generate_deterministic_insights,
    extract_explanation_components,
    generate_fallback_ai_explanation,
    build_ai_explanation_prompt
)

def verify_explanation(title, analysis_type, cols, df):
    print(f"\n{'='*70}")
    print(f"TEST: {title} ({analysis_type}) on columns: {cols}")
    print(f"{'='*70}")
    
    # 1. Execute analysis
    if analysis_type == "comparative" or analysis_type == "trend":
        res = execute_comparative_analysis(df, cols)
    elif analysis_type == "relationship":
        res = execute_relationship_analysis(df, cols)
    elif analysis_type == "distribution":
        res = execute_distribution_analysis(df, cols)
    elif analysis_type == "outlier":
        res = execute_outlier_analysis(df, cols)
    else:
        res = execute_descriptive_analysis(df, cols)
        
    # 2. Extract explanation components (test fallback / deterministic)
    comp = extract_explanation_components(None, analysis_type, cols, res)
    
    print("\n--- IN SIMPLE WORDS (SUMMARY) ---")
    print(comp["summary"])
    
    print(f"\n--- INSIGHTS ({len(comp['insights'])} findings) ---")
    for i, ins in enumerate(comp["insights"], 1):
        print(f"\n[{i}] {ins.get('stage_label', 'FINDING')} | Metric: {ins.get('highlight_metric')} ({ins.get('highlight_sub', '')})")
        print(f"    Question: {ins.get('title')}")
        print(f"    Finding:  {ins.get('takeaway')}")
        
    print("\n--- RECOMMENDED NEXT STEP ---")
    print(comp["recommended_action"])
    
    # 3. Check for forbidden generic phrases
    full_text = f"{comp['summary']} {' '.join(i['takeaway'] + ' ' + i.get('title', '') for i in comp['insights'])} {comp['recommended_action']}".lower()
    
    import re
    forbidden_patterns = [
        r"analyzed\s+[\d,]+\s+verified records",
        r"verified records across the dataset",
        r"operational patterns",
        r"mathematical baselines",
        r"core finding #",
        r"overall pattern",
        r"how reliable are the numbers"
    ]
    
    violations = [p for p in forbidden_patterns if re.search(p, full_text)]
    print(f"\nForbidden Filler Check: {violations}")
    assert len(violations) == 0, f"Found forbidden filler phrases: {violations}"
    
    # 4. Ensure each insight has a question title with a question mark
    for ins in comp["insights"]:
        title_q = ins.get("title", "")
        assert title_q.endswith("?"), f"Title should be an analytical question: {title_q}"
        assert len(ins.get("highlight_metric", "")) > 0, "Metric must not be empty"
        assert len(ins.get("takeaway", "")) > 20, "Takeaway must be substantive"
        
    print("STATUS: ALL CHECKS PASSED!")
    return comp

# =========================================================================
# DATASET 1: Temporal / Trend (Sales over time)
# =========================================================================
np.random.seed(42)
dates = pd.date_range("2024-01-01", periods=6, freq="MS").strftime("%Y-%m").tolist()
trend_df = pd.DataFrame({
    "month": dates * 10,
    "revenue": np.random.uniform(100, 300, size=60).round(2)
})
verify_explanation("Temporal Sales Trend", "comparative", ["month", "revenue"], trend_df)

# =========================================================================
# DATASET 2: Category Comparison (Academic class level vs score)
# =========================================================================
student_df = pd.DataFrame({
    "class_level": np.random.choice(["Grade 10", "Grade 11", "Grade 12"], size=120),
    "exam_score": np.random.normal(75, 10, size=120).clip(40, 100).round(1)
})
verify_explanation("Academic Class Performance", "comparative", ["class_level", "exam_score"], student_df)

# =========================================================================
# DATASET 3: Frequency & Share (Payment methods)
# =========================================================================
cat_df = pd.DataFrame({
    "payment_method": ["Credit Card"] * 52 + ["PayPal"] * 28 + ["Apple Pay"] * 14 + ["Bank Transfer"] * 6
})
verify_explanation("Payment Channels", "descriptive", ["payment_method"], cat_df)

# =========================================================================
# DATASET 4: Distribution & Spread (Sensor temperature)
# =========================================================================
dist_df = pd.DataFrame({
    "temperature": np.random.normal(36.5, 2.5, size=200).round(2)
})
verify_explanation("Sensor Temperature Distribution", "distribution", ["temperature"], dist_df)

# =========================================================================
# DATASET 5: Relationship & Correlation (Temp vs Pressure)
# =========================================================================
t = np.random.uniform(20, 80, size=100)
p = 1.5 * t + np.random.normal(0, 5, size=100)
rel_df = pd.DataFrame({
    "temperature": t.round(2),
    "pressure": p.round(2)
})
verify_explanation("Thermal Pressure Relationship", "relationship", ["temperature", "pressure"], rel_df)

print("\n\n" + "#"*70)
print("SUCCESS: ALL 5 ANALYTICAL APPROACHES VERIFIED WITH ZERO FILLER AND HIGH-QUALITY EVIDENCE!")
print("#"*70)
