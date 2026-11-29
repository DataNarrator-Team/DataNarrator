"""
Standalone test runner for DataNarrator Final Storyboard AI Improvements.
Verifies:
1. Pure factual analytical evidence without narrative templates.
2. Beginner-friendly AI prompt with statement headlines and dynamic 1-4 insight count.
3. High-quality deterministic fallback (1 insight for parity, no jargon, actual column names, what_it_means).
4. Accurate source tracking ('AI' vs 'Rule-Based Fallback').
5. Dynamic insight extraction accepting 1 to 4 insights.
"""
import json
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.ai_service import (
    build_verified_analytical_evidence,
    build_ai_explanation_prompt,
    generate_deterministic_insights,
    extract_explanation_components,
    _deduplicate_insights,
    _sanitize_insight_title,
    _sanitize_insight_badge,
)


def test_build_verified_analytical_evidence_comparative_parity():
    print("Testing build_verified_analytical_evidence for comparative parity...")
    analysis_result = {
        "analysis_type": "comparative",
        "grouping_column": "Category",
        "measure_column": "Price",
        "aggregation_label": "Average",
        "aggregation_method": "mean",
        "total_groups": 4,
        "overall_benchmark": 44.5,
        "top_group": {"name": "Electronics", "mean": 45.2},
        "bottom_group": {"name": "Books", "mean": 44.0},
        "gap_value": 1.2,
        "gap_percent": 2.7,
        "lead_above_avg_pct": 1.6,
        "groups_above_avg": 2,
        "is_parity": True,
    }
    evidence = build_verified_analytical_evidence("comparative", ["Category", "Price"], analysis_result)

    group = json.loads(evidence)[0]
    assert group["columns"] == ["Category", "Price"]
    assert group["analysis"] == "comparative"
    assert group["findings"][0]["stage_label"] == "SIMILAR RESULTS"
    assert "Electronics" in group["findings"][0]["takeaway"]
    assert "Books" in group["findings"][0]["takeaway"]
    assert "average Price" in group["findings"][0]["takeaway"]
    print("✓ Passed!")


def test_build_verified_analytical_evidence_temporal():
    print("Testing build_verified_analytical_evidence for temporal trend...")
    analysis_result = {
        "analysis_type": "trend",
        "grouping_column": "Date",
        "measure_column": "Sales",
        "aggregation_label": "Average",
        "aggregation_method": "mean",
        "temporal_trend": {
            "pct_change": 14.5,
            "net_change": 250.0,
            "start_period": "2024-01",
            "end_period": "2024-12",
            "start_val": 1000.0,
            "end_val": 1250.0,
            "peak_period": "2024-11",
            "peak_val": 1300.0,
            "min_period": "2024-01",
            "min_val": 1000.0,
            "is_stable": False,
            "relative_volatility_pct": 5.2,
        }
    }
    evidence = build_verified_analytical_evidence("trend", ["Date", "Sales"], analysis_result)

    group = json.loads(evidence)[0]
    assert group["columns"] == ["Date", "Sales"]
    assert group["analysis"] == "trend"
    assert "between 2024-01 and 2024-12" in group["findings"][0]["takeaway"]
    assert "14.5%" in group["findings"][0]["takeaway"]
    assert group["findings"][0]["stage_label"] == "INCREASING TREND"
    print("✓ Passed!")


def test_build_ai_explanation_prompt_structure():
    print("Testing build_ai_explanation_prompt structure and instructions...")
    analysis_result = {
        "analysis_type": "comparative",
        "grouping_column": "Product_Line",
        "measure_column": "Revenue",
        "aggregation_label": "Average",
        "total_groups": 3,
        "overall_benchmark": 120.0,
        "top_group": {"name": "Alpha", "mean": 122.0},
        "bottom_group": {"name": "Beta", "mean": 118.0},
        "gap_value": 4.0,
        "gap_percent": 3.4,
        "is_parity": True,
    }
    prompt = build_ai_explanation_prompt("comparative", ["Product_Line", "Revenue"], analysis_result)

    assert "seeing a data report for the first time" in prompt
    assert "a short title that states the finding" in prompt
    assert "a single short paragraph for The Bottom Line" in prompt
    assert "to see whether" in prompt
    assert "evidence_ids" in prompt
    assert "next_step" in prompt
    assert "cover every goal" in prompt
    print("✓ Passed!")


def test_generate_deterministic_insights_parity_returns_single_insight():
    print("Testing generate_deterministic_insights parity produces single clean insight...")
    analysis_result = {
        "analysis_type": "comparative",
        "grouping_column": "Category",
        "measure_column": "Price",
        "aggregation_label": "Average",
        "total_groups": 4,
        "overall_benchmark": 44.5,
        "top_group": {"name": "Electronics", "mean": 45.2},
        "bottom_group": {"name": "Books", "mean": 44.0},
        "gap_value": 1.2,
        "gap_percent": 2.7,
        "lead_above_avg_pct": 1.6,
        "groups_above_avg": 2,
        "is_parity": True,
    }
    comp = generate_deterministic_insights("comparative", ["Category", "Price"], analysis_result)

    # In parity, there must be EXACTLY 1 unified insight
    assert len(comp["insights"]) == 1, f"Expected 1 insight in parity, got {len(comp['insights'])}"
    ins = comp["insights"][0]
    assert "values were close" in ins["title"]
    assert ins["stage_label"] == "SIMILAR RESULTS"
    assert ins["highlight_metric"] == "1.2"
    assert "what_it_means" in ins
    assert "2.7%" in ins["takeaway"]

    # Ensure forbidden jargon is absent
    full_text = f"{comp['summary']} {ins['takeaway']} {ins['what_it_means']} {comp['recommended_action']}"
    assert "performance parity" not in full_text.lower()
    assert "statistically meaningful dominance" not in full_text.lower()
    assert "operational allocation" not in full_text.lower()
    assert "average price" in ins["takeaway"].lower()
    print("✓ Passed!")


def test_generate_deterministic_insights_large_gap_returns_multiple_distinct_insights():
    print("Testing generate_deterministic_insights large gap produces multiple distinct insights...")
    analysis_result = {
        "analysis_type": "comparative",
        "grouping_column": "Department",
        "measure_column": "Salary",
        "aggregation_label": "Average",
        "total_groups": 4,
        "overall_benchmark": 60000,
        "top_group": {"name": "Engineering", "mean": 85000},
        "bottom_group": {"name": "Support", "mean": 45000},
        "gap_value": 40000,
        "gap_percent": 88.9,
        "lead_above_avg_pct": 41.7,
        "groups_above_avg": 2,
        "is_parity": False,
        "gap_magnitude": "large",
    }
    comp = generate_deterministic_insights("comparative", ["Department", "Salary"], analysis_result)

    assert len(comp["insights"]) >= 2
    assert any("highest average Salary" in i["title"] for i in comp["insights"])
    assert any("40,000" in i["takeaway"] for i in comp["insights"])
    for i in comp["insights"]:
        assert not i["title"].endswith("?")
        assert "what_it_means" in i
        assert i["takeaway"]
    print("✓ Passed!")


def test_extract_explanation_components_dynamic_single_insight():
    print("Testing extract_explanation_components accepts 1 insight for parity...")
    gemini_single_insight_response = '{"summary": {"text": "Average Price values were similar.", "evidence_ids": ["1.1"]}, "insights": [{"title": "Average Price values were similar", "text": "The gap was 1.2.", "meaning": "The groups were close on this measure.", "evidence_ids": ["1.1"]}], "next_step": {"text": "Check how many records are in each group.", "evidence_ids": ["1.1"]}}'
    result = {
        "analysis_type": "comparative",
        "grouping_column": "Category",
        "measure_column": "Price",
        "total_groups": 4,
        "overall_benchmark": 44.5,
        "top_group": {"name": "Electronics", "mean": 45.2},
        "bottom_group": {"name": "Books", "mean": 44.0},
        "gap_percent": 2.7,
        "gap_value": 1.2,
        "is_parity": True,
    }

    comp = extract_explanation_components(gemini_single_insight_response, "comparative", ["Category", "Price"], result)

    assert comp["explanation_source"] == "AI"
    assert len(comp["insights"]) == 1, f"Expected 1 insight, got {len(comp['insights'])}"
    ins = comp["insights"][0]
    assert ins["title"] == "Average Price values were similar"
    assert ins["takeaway"] == "The gap was 1.2."
    print("✓ Passed!")


def test_extract_explanation_components_dynamic_multi_insights():
    print("Testing extract_explanation_components with multi-insight response...")
    gemini_multi_response = '{"summary": {"text": "Sales finished higher.", "evidence_ids": ["1.1"]}, "insights": [{"title": "Sales finished higher", "text": "Sales increased by 25.4%.", "meaning": "This compares the first and last periods.", "evidence_ids": ["1.1"]}, {"title": "Sales reached a peak", "text": "The peak was 1,320 in November.", "meaning": "Take a closer look at that period.", "evidence_ids": ["1.1"]}], "next_step": {"text": "Review the intervening periods.", "evidence_ids": ["1.1"]}}'
    result = {
        "analysis_type": "trend",
        "grouping_column": "Date",
        "measure_column": "Sales",
        "temporal_trend": {
            "pct_change": 25.4,
            "net_change": 254.0,
            "start_period": "January",
            "end_period": "December",
            "peak_period": "November",
            "peak_val": 1320.0,
        }
    }

    comp = extract_explanation_components(gemini_multi_response, "trend", ["Date", "Sales"], result)

    assert comp["explanation_source"] == "AI"
    assert len(comp["insights"]) == 2
    assert comp["insights"][0]["title"] == "Sales finished higher"
    assert comp["insights"][0]["what_it_means"] == "This compares the first and last periods."
    assert "1,320 in November" in comp["insights"][1]["takeaway"]
    print("✓ Passed!")


def test_extract_explanation_components_fallback_tracking():
    print("Testing fallback source tracking when AI response fails...")
    unusable_response = "I am an AI model and here is an essay without any structured tags..."
    result = {
        "analysis_type": "comparative",
        "grouping_column": "Category",
        "measure_column": "Price",
        "total_groups": 4,
        "overall_benchmark": 44.5,
        "top_group": {"name": "Electronics", "mean": 45.2},
        "bottom_group": {"name": "Books", "mean": 44.0},
        "gap_percent": 2.7,
        "gap_value": 1.2,
        "is_parity": True,
    }

    comp = extract_explanation_components(unusable_response, "comparative", ["Category", "Price"], result)

    assert comp["explanation_source"] == "Rule-Based Fallback"
    assert len(comp["insights"]) == 1
    assert "values were close" in comp["insights"][0]["title"]
    print("✓ Passed!")


def test_deduplicate_insights_does_not_force_duplicate_injection():
    print("Testing _deduplicate_insights does not force injection when single insight...")
    single_insight = [
        {
            "title": "Categories Have Very Similar Averages",
            "stage_label": "SIMILAR RESULTS",
            "takeaway": "All categories perform identically within 2%.",
            "what_it_means": "Balanced distribution.",
        }
    ]
    base_insights = [
        {
            "title": "Categories Have Very Similar Averages",
            "stage_label": "SIMILAR RESULTS",
            "takeaway": "All categories perform identically within 2%.",
        },
        {
            "title": "Top Category Holds Minor Edge",
            "stage_label": "TOP CATEGORY",
            "takeaway": "Top category is slightly ahead.",
        }
    ]

    deduped = _deduplicate_insights(single_insight, base_insights)
    assert len(deduped) == 1
    assert deduped[0]["title"] == "Categories Have Very Similar Averages"
    print("✓ Passed!")


if __name__ == "__main__":
    print("=================================================================")
    print("RUNNING FINAL STORYBOARD AI IMPROVEMENTS TESTS")
    print("=================================================================\n")
    test_build_verified_analytical_evidence_comparative_parity()
    test_build_verified_analytical_evidence_temporal()
    test_build_ai_explanation_prompt_structure()
    test_generate_deterministic_insights_parity_returns_single_insight()
    test_generate_deterministic_insights_large_gap_returns_multiple_distinct_insights()
    test_extract_explanation_components_dynamic_single_insight()
    test_extract_explanation_components_dynamic_multi_insights()
    test_extract_explanation_components_fallback_tracking()
    test_deduplicate_insights_does_not_force_duplicate_injection()
    print("\n=================================================================")
    print("ALL TESTS PASSED SUCCESSFULLY! (9/9)")
    print("=================================================================")
