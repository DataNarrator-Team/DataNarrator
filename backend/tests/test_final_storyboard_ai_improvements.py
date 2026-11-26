"""
Standalone test runner for DataNarrator Final Storyboard AI Improvements.
Verifies:
1. Pure factual analytical evidence without narrative templates.
2. Beginner-friendly AI prompt with statement headlines and dynamic 1-4 insight count.
3. High-quality deterministic fallback (1 insight for parity, no jargon, actual column names, what_it_means).
4. Accurate source tracking ('AI' vs 'Rule-Based Fallback').
5. Dynamic insight extraction accepting 1 to 4 insights.
"""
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

    assert "Grouping / Categorical Column: Category" in evidence
    assert "Measure / Value Column: Price" in evidence
    assert "Average (mean)" in evidence
    assert "Electronics" in evidence
    assert "Books" in evidence
    assert "HIGH PARITY" in evidence
    # Ensure NO pre-written narrative paragraphs or banned jargon in evidence
    assert "performance parity" not in evidence.lower()
    assert "statistically meaningful dominance" not in evidence.lower()
    assert "maintain balanced operational allocation" not in evidence.lower()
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

    assert "Timeline Column: Date" in evidence
    assert "Measure Column: Sales" in evidence
    assert "2024-01 to 2024-12" in evidence
    assert "+14.5%" in evidence
    assert "STRONG UPWARD GROWTH" in evidence
    # Ensure NO narrative template paragraphs
    assert "Across the observed timeline" not in evidence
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

    # Check audience instructions
    assert "Target Audience & Tone" in prompt
    assert "students, beginners, and non-technical stakeholders" in prompt
    assert "INSIGHT HEADLINES (STATEMENTS, NEVER QUESTIONS)" in prompt
    assert "DYNAMIC INSIGHT COUNT & AVOID DUPLICATE INSIGHTS" in prompt
    assert "STRUCTURE OF EACH INSIGHT:" in prompt
    assert "EXPLANATION:" in prompt
    assert "MEANING:" in prompt
    assert "AVOID EXAGGERATING SMALL DIFFERENCES & UNSUPPORTED CLAIMS" in prompt
    assert "NEVER claim 'statistical significance'" in prompt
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
    assert ins["title"] == "Category Categories Have Very Similar Averages"
    assert ins["stage_label"] == "SIMILAR RESULTS"
    assert ins["highlight_metric"] == "2.7% Spread"
    assert "what_it_means" in ins
    assert len(ins["what_it_means"]) > 20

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
    assert any("Leads All" in i["title"] for i in comp["insights"])
    assert any("Wide Gap" in i["title"] for i in comp["insights"])
    for i in comp["insights"]:
        assert not i["title"].endswith("?")
        assert "what_it_means" in i
        assert len(i["what_it_means"]) > 10
    print("✓ Passed!")


def test_extract_explanation_components_dynamic_single_insight():
    print("Testing extract_explanation_components accepts 1 insight for parity...")
    gemini_single_insight_response = """
SUMMARY: All product categories recorded nearly identical average prices within a narrow 2.7% spread.

INSIGHT:
TITLE: Product Categories Have Very Similar Averages
LABEL: SIMILAR RESULTS
METRIC: 2.7% Spread
EXPLANATION: All 4 categories in Category show nearly identical average prices, spanning from 44.0 in Books to 45.2 in Electronics around the benchmark of 44.5.
MEANING: Differences across categories are minimal, indicating that product category does not significantly alter pricing.

RECOMMENDED_ACTION: Treat all categories as having comparable pricing levels and look into product volume or discounts for further differentiation.
"""
    result = {
        "analysis_type": "comparative",
        "grouping_column": "Category",
        "measure_column": "Price",
        "total_groups": 4,
        "overall_benchmark": 44.5,
        "top_group": {"name": "Electronics", "mean": 45.2},
        "bottom_group": {"name": "Books", "mean": 44.0},
        "gap_percent": 2.7,
        "is_parity": True,
    }

    comp = extract_explanation_components(gemini_single_insight_response, "comparative", ["Category", "Price"], result)

    assert comp["explanation_source"] == "AI"
    assert len(comp["insights"]) == 1, f"Expected 1 insight, got {len(comp['insights'])}"
    ins = comp["insights"][0]
    assert ins["title"] == "Product Categories Have Very Similar Averages"
    assert ins["stage_label"] == "SIMILAR RESULTS"
    assert ins["highlight_metric"] == "2.7% Spread"
    assert "what_it_means" in ins
    assert "Differences across categories are minimal" in ins["what_it_means"]
    print("✓ Passed!")


def test_extract_explanation_components_dynamic_multi_insights():
    print("Testing extract_explanation_components with multi-insight response...")
    gemini_multi_response = """
SUMMARY: Sales expanded significantly by 25.4% over the observation period with peak performance in Q4.

INSIGHT:
TITLE: Average Sales Increased Steadily Over Time
LABEL: INCREASING TREND
METRIC: +25.4% Growth
EXPLANATION: Average Sales rose from 1,000 in January to 1,254 in December, representing a net gain of 254 units.
MEANING: The business experienced sustained growth in sales volume across the entire calendar year.

INSIGHT:
TITLE: Sales Reached an All-Time High in November
LABEL: PEAK VALUE
METRIC: 1,320 Units
EXPLANATION: The highest sales level occurred in November at 1,320 units, outperforming the year-start baseline by 32%.
MEANING: November represented the highest seasonal demand period in the dataset.

RECOMMENDED_ACTION: Analyze the marketing campaigns active in November to determine if peak sales can be replicated in other quarters.
"""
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
    assert comp["insights"][0]["title"] == "Average Sales Increased Steadily Over Time"
    assert comp["insights"][0]["stage_label"] == "INCREASING TREND"
    assert comp["insights"][0]["what_it_means"] == "The business experienced sustained growth in sales volume across the entire calendar year."
    assert comp["insights"][1]["title"] == "Sales Reached an All-Time High in November"
    assert comp["insights"][1]["stage_label"] == "PEAK VALUE"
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
        "is_parity": True,
    }

    comp = extract_explanation_components(unusable_response, "comparative", ["Category", "Price"], result)

    assert comp["explanation_source"] == "Rule-Based Fallback"
    assert len(comp["insights"]) == 1
    assert "Have Very Similar Averages" in comp["insights"][0]["title"]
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
