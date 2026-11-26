import sys
import os
import unittest
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from services.ai_service import (
    determine_compatible_analysis_options,
    build_analysis_recommendation_prompt,
    parse_ai_analysis_recommendation,
    validate_ai_analysis_recommendation,
    generate_fallback_analysis_recommendation,
    ANALYSIS_ID_TO_BACKEND_TYPE
)


class TestAiRecommendation(unittest.TestCase):
    def setUp(self):
        self.df = pd.DataFrame({
            "Order_Date": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-03-01", "2024-04-01"]),
            "Category": ["Electronics", "Fashion", "Electronics", "Home"],
            "Sales": [150.0, 200.5, 310.2, 85.0],
            "Discount": [0.1, 0.15, 0.05, 0.2]
        })

    def test_determine_compatible_date_and_numeric(self):
        compat = determine_compatible_analysis_options(self.df, ["Order_Date", "Sales"])
        self.assertIn("trend", compat["compatible_ids"])
        self.assertNotIn("desc_numeric", compat["compatible_ids"])
        self.assertNotIn("comparison", compat["compatible_ids"])
        self.assertNotIn("correlation", compat["compatible_ids"])

    def test_determine_compatible_categorical_and_numeric(self):
        compat = determine_compatible_analysis_options(self.df, ["Category", "Sales"])
        self.assertIn("comparison", compat["compatible_ids"])
        self.assertIn("desc_freq", compat["compatible_ids"])
        self.assertNotIn("desc_numeric", compat["compatible_ids"])
        self.assertNotIn("trend", compat["compatible_ids"])
        self.assertNotIn("correlation", compat["compatible_ids"])

    def test_determine_compatible_single_numeric(self):
        compat = determine_compatible_analysis_options(self.df, ["Sales"])
        self.assertIn("desc_numeric", compat["compatible_ids"])
        self.assertNotIn("trend", compat["compatible_ids"])
        self.assertNotIn("comparison", compat["compatible_ids"])
        self.assertNotIn("correlation", compat["compatible_ids"])
        self.assertNotIn("desc_freq", compat["compatible_ids"])

    def test_determine_compatible_two_numerics(self):
        compat = determine_compatible_analysis_options(self.df, ["Sales", "Discount"])
        self.assertIn("correlation", compat["compatible_ids"])
        self.assertIn("desc_numeric", compat["compatible_ids"])
        self.assertNotIn("trend", compat["compatible_ids"])
        self.assertNotIn("comparison", compat["compatible_ids"])

    def test_determine_compatible_single_categorical(self):
        compat = determine_compatible_analysis_options(self.df, ["Category"])
        self.assertIn("desc_freq", compat["compatible_ids"])
        self.assertNotIn("trend", compat["compatible_ids"])
        self.assertNotIn("comparison", compat["compatible_ids"])
        self.assertNotIn("correlation", compat["compatible_ids"])
        self.assertNotIn("desc_numeric", compat["compatible_ids"])

    def test_fallback_matches_trend_goal(self):
        goals = [{"label": "Sales Trend over Time", "hint": "Track progression", "columns": ["Order_Date", "Sales"]}]
        res = generate_fallback_analysis_recommendation(
            self.df, ["Order_Date", "Sales"], goals, ["trend", "desc_numeric"]
        )
        self.assertEqual(res["recommended_analysis_type"], "trend")
        self.assertEqual(res["backend_analysis_type"], "comparative")
        self.assertEqual(res["recommendation_source"], "Rule-Based Fallback")
        self.assertIn("Rule-based recommendation", res["reason"])

    def test_fallback_matches_comparison_goal(self):
        goals = [{"label": "Top Categories by Sales", "hint": "Compare group rankings", "columns": ["Category", "Sales"]}]
        res = generate_fallback_analysis_recommendation(
            self.df, ["Category", "Sales"], goals, ["comparison", "desc_freq", "desc_numeric"]
        )
        self.assertEqual(res["recommended_analysis_type"], "comparison")
        self.assertEqual(res["backend_analysis_type"], "comparative")
        self.assertEqual(res["recommendation_source"], "Rule-Based Fallback")

    def test_fallback_matches_correlation_goal(self):
        goals = [{"label": "Price vs Discount Correlation", "hint": "Analyze metric dependency", "columns": ["Sales", "Discount"]}]
        res = generate_fallback_analysis_recommendation(
            self.df, ["Sales", "Discount"], goals, ["correlation", "desc_numeric"]
        )
        self.assertEqual(res["recommended_analysis_type"], "correlation")
        self.assertEqual(res["backend_analysis_type"], "relationship")
        self.assertEqual(res["recommendation_source"], "Rule-Based Fallback")

    def test_validation_rejects_incompatible_ai_type(self):
        ai_response = {
            "recommended_analysis_type": "trend",
            "reason": "This shows a trend."
        }
        # In a dataset with only Category and Sales, 'trend' is incompatible!
        is_valid, rec_type, reason, err = validate_ai_analysis_recommendation(
            ai_response, ["comparison", "desc_freq", "desc_numeric"]
        )
        self.assertFalse(is_valid)
        self.assertIn("not among compatible options", err)

    def test_validation_normalizes_and_accepts_compatible(self):
        ai_response = {
            "recommended_analysis_type": "comparison",
            "reason": "Compares performance across product lines."
        }
        is_valid, rec_type, reason, err = validate_ai_analysis_recommendation(
            ai_response, ["comparison", "desc_freq", "desc_numeric"]
        )
        self.assertTrue(is_valid)
        self.assertEqual(rec_type, "comparison")
        self.assertIn("Compares performance", reason)


if __name__ == '__main__':
    unittest.main()
