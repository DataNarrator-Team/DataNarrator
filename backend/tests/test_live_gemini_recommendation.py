import sys
import os
import unittest
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from services.ai_service import generate_ai_analysis_recommendation


class TestLiveOrFallbackGeminiRecommendation(unittest.TestCase):
    def setUp(self):
        self.df = pd.DataFrame({
            "Order_Date": pd.date_range(start="2024-01-01", periods=10, freq="ME"),
            "Product_Category": ["Electronics", "Clothing", "Home", "Electronics", "Clothing", "Home", "Electronics", "Clothing", "Home", "Electronics"],
            "Total_Revenue": [12000.5, 4500.0, 7800.2, 14500.0, 5200.0, 8100.5, 16000.0, 4900.0, 8300.0, 17500.0],
            "Marketing_Spend": [2000.0, 800.0, 1200.0, 2500.0, 900.0, 1300.0, 2700.0, 850.0, 1400.0, 3000.0],
        })

    def test_category_and_revenue_recommendation(self):
        context = {
            "selected_columns": ["Product_Category", "Total_Revenue"],
            "column_types": {"Product_Category": "categorical", "Total_Revenue": "numeric"},
            "sample_data": self.df[["Product_Category", "Total_Revenue"]].head(5).to_dict(orient="records")
        }
        goals = [{"label": "Top Categories by Sales", "hint": "Compare group rankings", "columns": ["Product_Category", "Total_Revenue"]}]
        res = generate_ai_analysis_recommendation(context, self.df, ["Product_Category", "Total_Revenue"], goals)
        self.assertEqual(res["recommended_analysis_type"], "comparison")
        self.assertEqual(res["backend_analysis_type"], "comparative")
        self.assertIn(res["recommendation_source"], ["AI", "Rule-Based Fallback"])
        self.assertIn("comparison", res["compatible_analysis_types"])

    def test_order_date_and_revenue_recommendation(self):
        context = {
            "selected_columns": ["Order_Date", "Total_Revenue"],
            "column_types": {"Order_Date": "datetime", "Total_Revenue": "numeric"},
            "sample_data": self.df[["Order_Date", "Total_Revenue"]].head(5).to_dict(orient="records")
        }
        goals = [{"label": "Revenue Trend over Time", "hint": "Track progression and growth", "columns": ["Order_Date", "Total_Revenue"]}]
        res = generate_ai_analysis_recommendation(context, self.df, ["Order_Date", "Total_Revenue"], goals)
        self.assertEqual(res["recommended_analysis_type"], "trend")
        self.assertEqual(res["backend_analysis_type"], "comparative")
        self.assertIn(res["recommendation_source"], ["AI", "Rule-Based Fallback"])
        self.assertIn("trend", res["compatible_analysis_types"])

    def test_spend_and_revenue_recommendation(self):
        context = {
            "selected_columns": ["Marketing_Spend", "Total_Revenue"],
            "column_types": {"Marketing_Spend": "numeric", "Total_Revenue": "numeric"},
            "sample_data": self.df[["Marketing_Spend", "Total_Revenue"]].head(5).to_dict(orient="records")
        }
        goals = [{"label": "Spend vs Revenue Correlation", "hint": "Analyze return on spend", "columns": ["Marketing_Spend", "Total_Revenue"]}]
        res = generate_ai_analysis_recommendation(context, self.df, ["Marketing_Spend", "Total_Revenue"], goals)
        self.assertEqual(res["recommended_analysis_type"], "correlation")
        self.assertEqual(res["backend_analysis_type"], "relationship")
        self.assertIn(res["recommendation_source"], ["AI", "Rule-Based Fallback"])
        self.assertIn("correlation", res["compatible_analysis_types"])


if __name__ == '__main__':
    unittest.main()
