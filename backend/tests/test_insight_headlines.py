import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from services.ai_service import (
    generate_deterministic_insights,
    build_ai_explanation_prompt,
    extract_explanation_components,
    _sanitize_insight_title,
    _sanitize_insight_badge,
    _deduplicate_insights
)

def run_tests():
    print("=== 1. Testing Title & Badge Sanitizer ===")
    t1 = _sanitize_insight_title("Are Differences Across Categories Meaningful?")
    print("Converted t1:", t1)
    assert "?" not in t1
    assert t1 == "Product Categories Have Very Similar Averages"

    t2 = _sanitize_insight_title("Has the Average Price Increased Over Time?")
    print("Converted t2:", t2)
    assert "?" not in t2
    assert t2 == "Average Prices Increased Over Time"

    b1 = _sanitize_insight_badge("PARITY")
    assert b1 == "SIMILAR RESULTS"
    b2 = _sanitize_insight_badge("LEADERSHIP")
    assert b2 == "HIGHEST AVERAGE"
    print("Badges sanitized correctly:", b1, b2)

    print("\n=== 2. Testing Comparison Analysis - Parity (No Duplicates) ===")
    res_parity = {
        "grouping_column": "Category",
        "measure_column": "Sales",
        "aggregation_label": "Average",
        "top_group": {"name": "Electronics", "mean": 102.5},
        "bottom_group": {"name": "Clothing", "mean": 99.8},
        "overall_benchmark": 101.0,
        "gap_value": 2.7,
        "gap_percent": 2.7,
        "lead_above_avg_pct": 1.5,
        "total_groups": 4,
        "groups_above_avg": 2,
        "is_parity": True
    }
    det_comp = generate_deterministic_insights("comparative", ["Category", "Sales"], res_parity)
    print("Parity Insights Count:", len(det_comp["insights"]))
    for i in det_comp["insights"]:
        print(f"[{i['stage_label']}] {i['title']}")
        assert "?" not in i["title"]
        assert "?" not in i["takeaway"]
    assert len(det_comp["insights"]) == 1
    assert det_comp["insights"][0]["stage_label"] == "SIMILAR RESULTS"

    print("\n=== 3. Testing Comparison Analysis - Large Gap ===")
    res_gap = {
        "grouping_column": "Department",
        "measure_column": "Salary",
        "aggregation_label": "Average",
        "top_group": {"name": "Engineering", "mean": 120000},
        "bottom_group": {"name": "Support", "mean": 60000},
        "overall_benchmark": 85000,
        "gap_value": 60000,
        "gap_percent": 100.0,
        "lead_above_avg_pct": 41.2,
        "total_groups": 4,
        "groups_above_avg": 1,
        "is_parity": False,
        "is_large_gap": True
    }
    det_gap = generate_deterministic_insights("comparative", ["Department", "Salary"], res_gap)
    print("Large Gap Insights Count:", len(det_gap["insights"]))
    for i in det_gap["insights"]:
        print(f"[{i['stage_label']}] {i['title']}")
        assert "?" not in i["title"]
    assert len(det_gap["insights"]) == 3
    assert det_gap["insights"][0]["stage_label"] == "HIGHEST AVERAGE"
    assert det_gap["insights"][1]["stage_label"] == "WIDE GAP"

    print("\n=== 4. Testing Temporal Analysis (Trend vs Stable) ===")
    res_trend = {
        "grouping_column": "Year",
        "measure_column": "Revenue",
        "aggregation_label": "Total",
        "temporal_trend": {
            "pct_change": 15.4,
            "net_change": 500000,
            "start_period": "2020",
            "end_period": "2024",
            "start_val": 3240000,
            "end_val": 3740000,
            "peak_period": "2024",
            "peak_val": 3740000,
            "min_period": "2020",
            "min_val": 3240000,
            "peak_to_min_gap": 500000,
            "peak_to_min_pct": 15.4,
            "is_stable": False
        }
    }
    det_trend = generate_deterministic_insights("trend", ["Year", "Revenue"], res_trend)
    for i in det_trend["insights"]:
        print(f"[{i['stage_label']}] {i['title']}")
        assert "?" not in i["title"]
    assert det_trend["insights"][0]["stage_label"] == "INCREASING TREND"

    print("\n=== 5. Testing Relationship Analysis ===")
    res_rel = {
        "x_column": "Tenure",
        "y_column": "Performance",
        "correlation": 0.74,
        "r_squared": 0.55,
        "r_squared_pct": 54.8,
        "strength": "strong",
        "direction": "positive"
    }
    det_rel = generate_deterministic_insights("relationship", ["Tenure", "Performance"], res_rel)
    for i in det_rel["insights"]:
        print(f"[{i['stage_label']}] {i['title']}")
        assert "?" not in i["title"]

    print("\n=== 6. Testing extract_explanation_components with Mocked Gemini Output ===")
    mocked_gemini = """SUMMARY: Performance across all product categories demonstrates remarkable parity with minimal variation.

INSIGHT:
TITLE: Are Differences Across Categories Meaningful?
LABEL: PARITY
METRIC: 2.7% Spread
FINDING: All product categories perform within a narrow 2.7% margin around the benchmark average of $101.0, showing balanced performance across all lines.

INSIGHT:
TITLE: Categories Are Close to the Overall Average
LABEL: BENCHMARK CLUSTERING
METRIC: $101.0 Baseline
FINDING: The four categories closely flank the group baseline with minimal variation between individual segments.

INSIGHT:
TITLE: Electronics Recorded the Highest Average
LABEL: HIGHEST AVERAGE
METRIC: $102.5
FINDING: Electronics holds a modest edge at $102.5, exceeding the overall baseline by just 1.5%.

RECOMMENDED_ACTION: Maintain balanced operational allocation across categories as differences remain negligible."""

    parsed = extract_explanation_components(mocked_gemini, "comparative", ["Category", "Sales"], res_parity)
    print("Parsed Insights Count (after deduplication):", len(parsed["insights"]))
    for i in parsed["insights"]:
        print(f"[{i['stage_label']}] {i['title']}")
        assert "?" not in i["title"]

    # Verify duplicate clustering insight was merged/removed and question was converted to headline
    assert len(parsed["insights"]) == 2
    assert parsed["insights"][0]["stage_label"] == "SIMILAR RESULTS"
    assert parsed["insights"][0]["title"] == "Product Categories Have Very Similar Averages"
    assert parsed["insights"][1]["stage_label"] == "HIGHEST AVERAGE"

    print("\n=== 7. Testing Prompt Construction ===")
    prompt = build_ai_explanation_prompt("comparative", ["Category", "Sales"], res_parity)
    assert "INSIGHT HEADLINES (STATEMENTS, NEVER QUESTIONS)" in prompt
    assert "AVOID DUPLICATE INSIGHTS" in prompt
    assert "SIMPLE, MEANINGFUL BADGES" in prompt
    print("Prompt correctly includes headline, deduplication, and badge guidelines.")

    print("\n>>> ALL TESTS PASSED SUCCESSFULLY! <<<")

if __name__ == "__main__":
    run_tests()
