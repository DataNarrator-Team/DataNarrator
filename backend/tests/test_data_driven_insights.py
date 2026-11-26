import os
import sys
import unittest
import pandas as pd
import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.analysis_service import (
    execute_comparative_analysis,
    execute_relationship_analysis,
    determine_measure_aggregation,
)
from services.visualization_service import execute_line_chart
from services.ai_service import (
    generate_deterministic_insights,
    build_ai_explanation_prompt,
    extract_explanation_components,
)


class TestDataDrivenInsights(unittest.TestCase):
    """
    Test suite for data-driven insight selection, magnitude-aware findings,
    appropriate temporal aggregation, and dynamic insight structures.
    """

    def test_comparison_near_equal_parity(self):
        """
        Scenario 1: Comparison Analysis with nearly equal category averages.
        Example: Smoothie (3.06), Coffee (3.04), Juice (3.01), Tea (2.98).
        Total gap = 2.7% (below 5% parity threshold).
        """
        # Exactly mirror the user's dataset: Smoothie (3.06), Coffee (3.04), Juice (3.01), Tea (2.98)
        df = pd.DataFrame({
            "Category": ["Smoothie"] * 100 + ["Coffee"] * 100 + ["Juice"] * 100 + ["Tea"] * 100,
            "Quantity": [3.06] * 100 + [3.04] * 100 + [3.01] * 100 + [2.98] * 100
        })

        res = execute_comparative_analysis(df, ["Category", "Quantity"])
        self.assertFalse(res.get("is_temporal"))
        self.assertTrue(res.get("is_parity"))
        self.assertEqual(res.get("gap_magnitude"), "parity")
        self.assertLess(res.get("gap_percent"), 5.0)

        insights_data = generate_deterministic_insights("comparative", ["Category", "Quantity"], res)
        insights = insights_data["insights"]

        # Dynamic insight count: exactly 1 unified card for parity (no repetition)
        self.assertEqual(len(insights), 1)

        # First insight MUST be SIMILAR RESULTS, NOT LEADERSHIP
        self.assertEqual(insights[0]["stage_label"], "SIMILAR RESULTS")
        self.assertIn("Spread", insights[0]["highlight_metric"])
        self.assertIn("identical", insights[0]["takeaway"].lower())
        self.assertNotIn("dominance", insights[0]["takeaway"].lower())

        # Check what_it_means is present
        self.assertIn("what_it_means", insights[0])
        self.assertIn("balanced", insights[0]["what_it_means"].lower())

        # Recommendation must advise treating categories similarly without shifting focus
        self.assertIn("similar", insights_data["recommended_action"].lower())

        # Verify prompt communicates parity to Gemini
        prompt = build_ai_explanation_prompt("comparative", ["Category", "Quantity"], res)
        self.assertIn("HIGH PARITY", prompt)
        self.assertIn("AVOID EXAGGERATING SMALL DIFFERENCES", prompt)

    def test_comparison_large_differences(self):
        """
        Scenario 2: Comparison Analysis with large category differences.
        Example: Electronics (5000), Fashion (1500), Books (300).
        Gap is substantial (> 25%).
        """
        df = pd.DataFrame({
            "Category": ["Electronics"] * 20 + ["Fashion"] * 20 + ["Books"] * 20,
            "Sales": [5000] * 20 + [1500] * 20 + [300] * 20
        })

        res = execute_comparative_analysis(df, ["Category", "Sales"])
        self.assertEqual(res.get("gap_magnitude"), "large")
        self.assertFalse(res.get("is_parity"))
        self.assertGreater(res.get("gap_percent"), 25.0)

        insights_data = generate_deterministic_insights("comparative", ["Category", "Sales"], res)
        insights = insights_data["insights"]

        # When a true gap exists, HIGHEST AVERAGE and WIDE GAP are appropriate
        self.assertEqual(insights[0]["stage_label"], "HIGHEST AVERAGE")
        self.assertEqual(insights[1]["stage_label"], "WIDE GAP")
        self.assertIn("5,000", insights[0]["highlight_metric"])
        self.assertIn("Electronics", insights[0]["takeaway"])

    def test_temporal_stable_trend_unit_price(self):
        """
        Scenario 3: Temporal Analysis with stable unit price.
        Prices hover around $10.00 across 6 dates (net change < 3%).
        Must use MEAN aggregation, not SUM.
        Must report STEADY BASELINE, not upward/downward growth.
        """
        dates = pd.date_range("2024-01-01", periods=6, freq="D")
        df = pd.DataFrame({
            "Transaction_Date": list(dates) * 2,  # Multiple records per date
            "Price_Per_Unit": [10.00, 10.05, 9.98, 10.02, 10.01, 10.04, 10.00, 10.03, 9.99, 10.01, 10.02, 10.03]
        })

        # Aggregation check
        agg = determine_measure_aggregation("Price_Per_Unit")
        self.assertEqual(agg, "mean")

        res = execute_comparative_analysis(df, ["Transaction_Date", "Price_Per_Unit"])
        self.assertTrue(res.get("is_temporal"))
        self.assertEqual(res.get("aggregation_method"), "mean")

        tt = res.get("temporal_trend")
        self.assertTrue(tt.get("is_stable"))
        self.assertEqual(tt.get("trend_magnitude"), "stable")
        self.assertLess(abs(tt.get("pct_change")), 3.0)

        insights_data = generate_deterministic_insights("comparative", ["Transaction_Date", "Price_Per_Unit"], res)
        insights = insights_data["insights"]

        # Primary finding must be STEADY BASELINE, NOT upward growth
        self.assertEqual(insights[0]["stage_label"], "STEADY BASELINE")
        self.assertIn("Shift", insights[0]["highlight_metric"])
        self.assertIn("steady", insights[0]["takeaway"].lower())
        self.assertNotIn("upward growth", insights[0]["takeaway"].lower())

        # Must describe average price per unit, not sum
        self.assertIn("average", insights[0]["takeaway"].lower())

    def test_temporal_strong_fluctuations_volatility(self):
        """
        Scenario 4: Temporal Analysis with strong fluctuations / high volatility.
        """
        dates = pd.date_range("2024-01-01", periods=6, freq="D")
        df = pd.DataFrame({
            "Order_Date": dates,
            "Sales_Volume": [100, 950, 120, 890, 110, 920]
        })

        res = execute_comparative_analysis(df, ["Order_Date", "Sales_Volume"])
        self.assertTrue(res.get("is_temporal"))
        tt = res.get("temporal_trend")
        self.assertTrue(tt.get("is_volatile"))

        insights_data = generate_deterministic_insights("comparative", ["Order_Date", "Sales_Volume"], res)
        labels = [i["stage_label"] for i in insights_data["insights"]]
        self.assertTrue(any(l in ["BIGGEST SHIFT", "PEAK VALUE", "TEMPORARY SWINGS"] for l in labels))

    def test_temporal_overall_decline(self):
        """
        Scenario 5: Temporal Analysis with an overall decline (> 15% drop).
        """
        dates = pd.date_range("2024-01-01", periods=5, freq="MS")
        df = pd.DataFrame({
            "Date": dates,
            "Active_Users": [10000, 8500, 7200, 6100, 5000]
        })

        res = execute_comparative_analysis(df, ["Date", "Active_Users"])
        tt = res.get("temporal_trend")
        self.assertEqual(tt.get("trend_magnitude"), "strong")
        self.assertLess(tt.get("pct_change"), -15.0)

        insights_data = generate_deterministic_insights("comparative", ["Date", "Active_Users"], res)
        insights = insights_data["insights"]
        self.assertEqual(insights[0]["stage_label"], "DECREASING TREND")
        self.assertIn("-50", insights[0]["highlight_metric"])

    def test_relationship_no_correlation(self):
        """
        Scenario 6: Relationship Analysis where r is near zero (|r| < 0.20).
        Must highlight NO CORRELATION and INDEPENDENT VARIABLES.
        """
        np.random.seed(42)
        x = np.random.normal(50, 10, 100)
        y = np.random.normal(100, 15, 100)
        df = pd.DataFrame({"Advertising_Spend": x, "Customer_Age": y})

        res = execute_relationship_analysis(df, ["Advertising_Spend", "Customer_Age"])
        self.assertLess(abs(res.get("correlation", 1.0)), 0.20)

        insights_data = generate_deterministic_insights("relationship", ["Advertising_Spend", "Customer_Age"], res)
        insights = insights_data["insights"]

        # Must report NO CORRELATION rather than claiming variables move together
        self.assertEqual(insights[0]["stage_label"], "NO CORRELATION")
        self.assertEqual(insights[1]["stage_label"], "INDEPENDENT VARIABLES")
        self.assertIn("no meaningful linear association", insights[0]["takeaway"])
        self.assertIn("Avoid using", insights_data["recommended_action"])

    def test_line_chart_aggregation_unit_price_mean(self):
        """
        Scenario 7: Line chart aggregation for unit price metrics.
        Multiple records sharing the same date must be averaged (mean), NOT summed.
        """
        df = pd.DataFrame({
            "Date": pd.to_datetime(["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02"]),
            "Price_Per_Unit": [15.0, 25.0, 20.0, 20.0]
        })

        chart, err = execute_line_chart(df, ["Date", "Price_Per_Unit"])
        self.assertIsNone(err)
        self.assertEqual(chart["aggregation_method"], "mean")
        self.assertEqual(chart["aggregation_label"], "Average")

        # Date 1 mean must be (15 + 25) / 2 = 20.0, NOT sum = 40.0
        self.assertEqual(chart["data"][0]["value"], 20.0)
        self.assertEqual(chart["data"][1]["value"], 20.0)

    def test_dynamic_insight_parsing_two_cards(self):
        """
        Scenario 8: Dynamic AI explanation parsing with 2 genuinely distinct insights.
        """
        ai_text = """
SUMMARY: Revenue increased substantially over time with peak performance in Q4.

INSIGHT:
TITLE: Total Revenue Increased Steadily Over Time
LABEL: INCREASING TREND
METRIC: +24.5% Growth
EXPLANATION: Revenue rose steadily from $10,000 to $12,450 across the four quarters.
MEANING: Sales momentum was maintained throughout the fiscal year.

INSIGHT:
TITLE: Performance Reached Its Highest Level in Q4
LABEL: PEAK VALUE
METRIC: $13,200 Peak
EXPLANATION: Q4 recorded the highest revenue mark at $13,200, exceeding the baseline by 32%.
MEANING: The final quarter was the most productive period in the dataset.

RECOMMENDED_ACTION: Investigate the drivers of Q4 growth to plan for future quarters.
"""
        res = {
            "grouping_column": "Quarter",
            "measure_column": "Revenue",
            "is_temporal": True,
            "temporal_trend": {
                "pct_change": 24.5,
                "net_change": 2450.0,
                "peak_period": "Q4",
                "peak_val": 13200.0,
            }
        }
        parsed = extract_explanation_components(ai_text, "trend", ["Quarter", "Revenue"], res)

        # Must parse exactly 2 distinct insights without fabricating a 3rd
        self.assertEqual(len(parsed["insights"]), 2)
        self.assertEqual(parsed["insights"][0]["stage_label"], "INCREASING TREND")
        self.assertEqual(parsed["insights"][1]["stage_label"], "PEAK VALUE")
        self.assertEqual(parsed["insights"][0]["highlight_metric"], "+24.5% Growth")


if __name__ == "__main__":
    unittest.main()
