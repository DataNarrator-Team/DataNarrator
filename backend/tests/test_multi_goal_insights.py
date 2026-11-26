import os
import sys
import unittest
import pandas as pd

# Add backend directory to sys.path
backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from services.analysis_service import (
    execute_comparative_analysis,
    execute_distribution_analysis,
    execute_relationship_analysis,
    execute_multi_goal_analysis
)
from services.visualization_service import (
    execute_vertical_bar_chart,
    execute_horizontal_bar_chart,
    execute_visualization
)
from services.ai_service import (
    build_verified_analytical_evidence,
    build_ai_explanation_prompt,
    generate_deterministic_insights
)

class TestMultiGoalInsightsAndStatisticalLabels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Create a synthetic dataset mimicking Superstore with known values
        cls.df = pd.DataFrame({
            "Order Date": pd.date_range(start="2022-01-01", periods=100, freq="D").astype(str),
            "Ship Mode": ["Standard Class", "Second Class", "First Class", "Same Day"] * 25,
            "Category": ["Technology", "Furniture", "Office Supplies", "Technology"] * 25,
            "Sales": [500.0, 200.0, 150.0, 400.0] * 25,
            "Profit": [120.0, -30.0, 45.0, 80.0] * 25,
            "Discount": [0.1, 0.2, 0.0, 0.15] * 25,
            "Region": ["East", "West", "Central", "South"] * 25
        })

    def test_statistical_label_alignment_average_vs_total(self):
        """Verify that when comparing group means, the label is strictly 'Average', never 'Total'."""
        result = execute_comparative_analysis(self.df, ["Category", "Sales"])
        
        # When comparing categories using mean, aggregation_label MUST be 'Average'
        self.assertEqual(result.get("aggregation_label"), "Average")
        
        # The top group mean should be consistent with Average label
        top_g = result.get("top_group", {})
        self.assertIn("mean", top_g)
        self.assertEqual(top_g["name"], "Technology")
        self.assertEqual(top_g["mean"], 450.0) # (500 + 400)/2
        
        # In evidence text, it must say "with average of", NEVER "Total Sales: 450.0"
        evidence = build_verified_analytical_evidence("comparative", ["Category", "Sales"], result)
        self.assertIn("with average of", evidence.lower())
        self.assertNotIn("total sales: 450", evidence.lower())

    def test_visualization_aggregation_labels(self):
        """Verify that bar charts output explicit Average label and mean method."""
        res_v, err_v = execute_vertical_bar_chart(self.df, ["Category", "Sales"])
        self.assertIsNone(err_v)
        self.assertEqual(res_v.get("aggregation_label"), "Average")
        self.assertEqual(res_v.get("aggregation_method"), "mean")

        res_h, err_h = execute_horizontal_bar_chart(self.df, ["Category", "Sales"])
        self.assertIsNone(err_h)
        self.assertEqual(res_h.get("aggregation_label"), "Average")
        self.assertEqual(res_h.get("aggregation_method"), "mean")

    def test_multi_goal_analysis_all_three_goals(self):
        """Verify that all 3 selected quick goals are executed without injecting unselected columns."""
        selected_goals = [
            {"label": "📈 Profit Trends", "columns": ["Order Date", "Profit"]},
            {"label": "📊 Compare Profit by Ship Mode", "columns": ["Ship Mode", "Profit"]},
            {"label": "📉 Distribution of Sales", "columns": ["Sales"]}
        ]
        
        goal_results = execute_multi_goal_analysis(self.df, selected_goals)
        self.assertEqual(len(goal_results), 3)

        # Goal 1: Trend
        self.assertEqual(goal_results[0]["analysis_type"], "trend")
        self.assertEqual(goal_results[0]["columns"], ["Order Date", "Profit"])

        # Goal 2: Comparative
        self.assertEqual(goal_results[1]["analysis_type"], "comparative")
        self.assertEqual(goal_results[1]["columns"], ["Ship Mode", "Profit"])

        # Goal 3: Distribution
        self.assertEqual(goal_results[2]["analysis_type"], "distribution")
        self.assertEqual(goal_results[2]["columns"], ["Sales"])

        # Verify deterministic insights cover all 3 goals
        full_result = {
            "goal_results": goal_results,
            "unselected_columns": ["Region", "Discount", "Category"]
        }
        insights_res = generate_deterministic_insights("multi_goal", ["Order Date", "Profit", "Ship Mode", "Sales"], full_result)
        insights = insights_res.get("insights", [])
        self.assertGreaterEqual(len(insights), 3)

        # Check that insights mention Profit and Sales, but NOT Category (which wasn't selected)
        all_insight_titles = " ".join([i["title"] for i in insights])
        all_insight_text = " ".join([i["takeaway"] for i in insights])
        self.assertIn("Profit", all_insight_titles + all_insight_text)
        self.assertIn("Sales", all_insight_titles + all_insight_text)
        self.assertNotIn("Category", all_insight_titles + all_insight_text)

        # Check that the recommended action does NOT suggest Profit Trends or Sales
        rec_action = insights_res.get("recommended_action", "")
        self.assertNotIn("Profit Trends", rec_action)
        self.assertIn("Region", rec_action) # suggests unselected column

    def test_dynamic_goal_count_support(self):
        """Verify dynamic execution for 1 goal, 2 goals, and 0 goals."""
        # 1 Goal
        g1 = [{"label": "📈 Profit Trends", "columns": ["Order Date", "Profit"]}]
        res1 = execute_multi_goal_analysis(self.df, g1)
        self.assertEqual(len(res1), 1)

        insights1 = generate_deterministic_insights("multi_goal", ["Order Date", "Profit"], {"goal_results": res1})
        self.assertGreaterEqual(len(insights1["insights"]), 1)

        # 2 Goals
        g2 = [
            {"label": "📈 Profit Trends", "columns": ["Order Date", "Profit"]},
            {"label": "📊 Compare Profit by Ship Mode", "columns": ["Ship Mode", "Profit"]}
        ]
        res2 = execute_multi_goal_analysis(self.df, g2)
        self.assertEqual(len(res2), 2)
        insights2 = generate_deterministic_insights("multi_goal", ["Order Date", "Profit", "Ship Mode"], {"goal_results": res2})
        self.assertEqual(len(insights2["insights"]), 2)

        # 0 Goals (Manual column selection only)
        res0 = execute_multi_goal_analysis(self.df, [])
        self.assertEqual(len(res0), 0)

    def test_ai_prompt_multi_goal_instructions(self):
        """Verify prompt builder formats multi-goal evidence and enforces goal coverage."""
        selected_goals = [
            {"label": "📈 Profit Trends", "columns": ["Order Date", "Profit"]},
            {"label": "📊 Compare Profit by Ship Mode", "columns": ["Ship Mode", "Profit"]}
        ]
        goal_results = execute_multi_goal_analysis(self.df, selected_goals)
        analysis_result = {"goal_results": goal_results}

        prompt = build_ai_explanation_prompt(
            "comparative",
            ["Order Date", "Profit", "Ship Mode"],
            analysis_result,
            selected_goals=selected_goals
        )
        
        self.assertIn("=== SELECTED GOAL #1", prompt)
        self.assertIn("=== SELECTED GOAL #2", prompt)
        self.assertIn("MULTI-GOAL COVERAGE", prompt)
        self.assertIn("NEVER recommend exploring a goal or column combination that is ALREADY part", prompt)

if __name__ == "__main__":
    unittest.main()
