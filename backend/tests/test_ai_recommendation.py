import json
import sys
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import pandas as pd
from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from routes import dataset_routes
from services.analysis_service import execute_distribution_analysis, prepare_analysis_data, validate_analysis_type
from services.explanation_validation import _interpretation_supported
from services.visualization_service import execute_box_plot
from services.ai_service import (
    determine_compatible_analysis_options,
    generate_ai_quick_examples,
    generate_fallback_quick_examples,
    get_analysis_context,
    validate_ai_quick_examples,
    validate_selected_goals,
    build_analysis_recommendation_prompt,
    parse_ai_analysis_recommendation,
    validate_ai_analysis_recommendation,
    generate_fallback_analysis_recommendation,
    generate_ai_analysis_recommendation,
    ANALYSIS_ID_TO_BACKEND_TYPE
)


class TestAiRecommendation(unittest.TestCase):
    def test_distribution_uses_numeric_roles_and_matching_box_plot_outliers(self):
        frame = pd.DataFrame({
            "Price": [0.25, 9.5, 9.75, 10.25, 10.5, 18.75],
            "Quantity": [0, 1, 0, 1, 0, 1],
            "Number of Orders": [0, 8, 9, 10, 11, 30],
            "Number of Items": ["0", "1", "0", "1", "0", "1"],
            "Order ID": [101, 102, 103, 104, 105, 106],
            "Phone Number": list(range(5550101000, 5550101006)),
            "Is Active": [0, 1, 0, 1, 0, 1],
            "Is Paid": [True, False, True, False, True, False],
        })
        numeric = ["Price", "Quantity", "Number of Orders", "Number of Items"]
        roles = get_analysis_context("", list(frame), dataframe=frame)["column_types"]
        for column in frame:
            with self.subTest(column=column):
                expected = column in numeric
                self.assertEqual(roles[column] == "numeric", expected)
                self.assertEqual("desc_numeric" in determine_compatible_analysis_options(frame, [column])["compatible_ids"], expected)
                self.assertEqual(validate_analysis_type(frame, [column], "distribution")["is_valid"], expected)
                if expected:
                    goals = generate_fallback_quick_examples(dataframe=frame[[column]])
                    self.assertTrue(goals)
                    self.assertEqual(goals[0]["columns"], [column])

        for column, outliers in (("Price", [0.25, 18.75]), ("Number of Orders", [0, 30])):
            with self.subTest(box_plot=column):
                result = execute_distribution_analysis(frame, [column])
                chart, error = execute_box_plot(prepare_analysis_data(frame, [column]), [column])
                self.assertIsNone(error)
                self.assertEqual(chart["boxes"][0]["outliers"], outliers)
                self.assertEqual(result["metrics"][column]["outlier_count"], len(outliers))

    def test_correlation_interpretation_allows_association_and_rejects_causes(self):
        facts = [{"kind": "correlation", "direction": "positive", "strength": "strong",
                  "metrics": {"correlation": 0.9}}]
        self.assertTrue(_interpretation_supported(
            "Price and Weight have a strong positive relationship. Higher values tend to occur together.", facts
        ))
        for claim in ("Higher Price causes Weight to rise.", "Higher Price results in higher Weight.",
                      "Higher Price makes Weight increase.", "Price directly influences Weight."):
            with self.subTest(claim=claim):
                self.assertFalse(_interpretation_supported(claim, facts))

    def setUp(self):
        self.df = pd.DataFrame({
            "Order_Date": pd.to_datetime(["2024-01-01", "2024-02-01", "2024-03-01", "2024-04-01"]),
            "Category": ["Electronics", "Fashion", "Electronics", "Home"],
            "Sales": [150.0, 200.5, 310.2, 85.0],
            "Discount": [0.1, 0.15, 0.05, 0.2]
        })

    def test_ai_keeps_valid_goals_and_discards_invalid_or_duplicate_examples(self):
        self.df["Quantity"] = ["10", "12", "fourteen", "invalid"]
        distribution = {
            "label": "Distribution of Quantity", "hint": "See the spread.",
            "columns": ["Quantity"], "analysis_type": "desc_numeric",
        }
        trend = {
            "label": "Quantity over time", "hint": "See the trend.",
            "columns": ["Order_Date", "Quantity"], "analysis_type": "trend",
        }
        examples = [
            {**distribution, "columns": ["Category"]},
            {**trend, "columns": ["Missing", "Quantity"]},
            distribution,
            {**distribution, "label": "Quantity spread"},
            trend,
        ]
        with patch("services.ai_service.read_saved_dataset", return_value=self.df), patch(
            "services.ai_service.get_ai_quick_examples",
            return_value=(json.dumps({"quick_examples": examples}), None),
        ):
            goals, error = generate_ai_quick_examples("sales.csv")

        self.assertIsNone(error)
        self.assertEqual(goals, [distribution, trend])
        self.assertEqual(validate_selected_goals(self.df, ["Order_Date", "Quantity"], goals), goals)

    def test_fallback_returns_one_example_for_one_numeric_text_column(self):
        frame = pd.DataFrame({"Quantity": ["10", "12", "fourteen", "invalid"]})
        with patch("services.ai_service.read_saved_dataset", return_value=frame), patch(
            "services.ai_service.get_ai_quick_examples", return_value=(None, "offline")
        ):
            goals, error = generate_ai_quick_examples("sales.csv")

        self.assertIsNone(error)
        self.assertEqual(len(goals), 1)
        self.assertEqual(goals[0]["analysis_type"], "desc_numeric")
        self.assertEqual(validate_selected_goals(frame, ["Quantity"], goals), goals)

    def test_fallback_returns_no_examples_for_dates_alone(self):
        frame = self.df[["Order_Date"]]
        self.assertEqual(generate_fallback_quick_examples(dataframe=frame), [])

    def test_fallback_examples_match_step_three_validation(self):
        goals = generate_fallback_quick_examples(dataframe=self.df)
        self.assertEqual(len(goals), 3)
        self.assertEqual(validate_selected_goals(self.df, self.df.columns, goals), goals)

    def test_column_selection_returns_eligible_types_without_waiting_for_gemini(self):
        app = Flask(__name__)
        app.config["JWT_SECRET_KEY"] = "analysis-eligibility-test-secret-key"
        JWTManager(app)
        app.register_blueprint(dataset_routes.dataset_bp)
        with app.app_context():
            headers = {"Authorization": "Bearer " + create_access_token(identity="1")}
        client = app.test_client()
        columns = ["Category", "Sales", "Order_Date"]
        report, _ = dataset_routes.inspect_dataset_dataframe(self.df)
        with (
            patch.object(dataset_routes, "get_dataset_for_user", return_value=SimpleNamespace(id=1, file_path="fixture.csv")),
            patch.object(dataset_routes, "saved_inspection", return_value=report),
            patch.object(dataset_routes, "read_saved_dataset", return_value=self.df) as read,
            patch("services.ai_service.get_ai_analysis_recommendation") as gemini,
        ):
            manual = client.post("/dataset/1/select-columns", headers=headers, json={
                "selected_columns": columns, "selected_goals": [],
            })
            self.assertEqual(manual.status_code, 200, manual.get_json())
            self.assertEqual(
                manual.get_json()["compatible_analysis_types"],
                determine_compatible_analysis_options(self.df, columns)["compatible_ids"],
            )
            read.assert_not_called()
            with_goal = client.post("/dataset/1/select-columns", headers=headers, json={
                "selected_columns": columns,
                "selected_goals": [{"label": "Compare sales", "columns": columns[:2], "analysis_type": "comparison"}],
            })
            self.assertEqual(with_goal.status_code, 200, with_goal.get_json())
            self.assertEqual(with_goal.get_json()["compatible_analysis_types"], ["comparison"])
            gemini.assert_not_called()

    def test_comparison_examples_describe_the_average_per_group(self):
        frame = pd.DataFrame({"Item": ["Salad", "Salad", "Cookie"], "Total Spent": [10, 20, 4]})
        example = {"label": "Total Revenue by Item", "hint": "Compare total revenue.",
                   "columns": ["Item", "Total Spent"], "analysis_type": "comparison"}
        ai_goals = validate_ai_quick_examples({"quick_examples": [example]}, frame)
        fallback_goals = generate_fallback_quick_examples(dataframe=frame)
        for goals in (ai_goals, fallback_goals):
            comparison = next(goal for goal in goals if goal["analysis_type"] == "comparison")
            self.assertEqual(comparison["label"], "Average Total Spent by Item")
            self.assertIn("average", comparison["hint"])
            self.assertEqual(validate_selected_goals(frame, frame.columns, [comparison]), [comparison])

    def test_distribution_goal_uses_its_own_column(self):
        goal = {"label": "Distribution of Sales", "columns": ["Sales"], "analysis_type": "desc_numeric"}
        with patch("services.ai_service.get_ai_analysis_recommendation", return_value=(None, "offline")):
            result = generate_ai_analysis_recommendation({}, self.df, ["Order_Date", "Sales", "Discount"], [goal])

        self.assertEqual(result["compatible_analysis_types"], ["desc_numeric"])
        self.assertEqual(result["recommended_analysis_type"], "desc_numeric")

    def test_multiple_goals_keep_their_own_compatible_types(self):
        goals = [
            {"label": "Distribution of Sales", "columns": ["Sales"], "analysis_type": "desc_numeric"},
            {"label": "Sales over time", "columns": ["Order_Date", "Sales"], "analysis_type": "trend"},
        ]
        with patch("services.ai_service.get_ai_analysis_recommendation", return_value=(None, "offline")):
            result = generate_ai_analysis_recommendation({}, self.df, ["Sales", "Order_Date"], goals)

        self.assertEqual(result["compatible_analysis_types"], ["desc_numeric", "trend"])
        self.assertIn(result["recommended_analysis_type"], result["compatible_analysis_types"])

    def test_manual_selection_uses_the_selected_columns(self):
        with patch("services.ai_service.get_ai_analysis_recommendation", return_value=(None, "offline")):
            result = generate_ai_analysis_recommendation({}, self.df, ["Order_Date", "Sales"])

        self.assertEqual(result["compatible_analysis_types"], ["trend"])

    def test_goal_cannot_enable_a_type_that_does_not_match_its_columns(self):
        goal = {"label": "Distribution of Sales", "columns": ["Order_Date", "Sales"], "analysis_type": "desc_numeric"}
        with self.assertRaisesRegex(ValueError, "do not match"):
            generate_ai_analysis_recommendation({}, self.df, ["Order_Date", "Sales"], [goal])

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
