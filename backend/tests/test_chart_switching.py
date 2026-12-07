"""Regression tests for chart-specific context on the analysis endpoints."""

import os
import sys
import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pandas as pd
from PIL import Image
from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from routes import analysis_routes
from services import export_service
from services import pdf_service
from services.explanation_validation import validate_explanation
from services.pdf_service import group_report_findings
from services.visualization_service import execute_visualization, validate_visualization_for_analysis


class TestChartSwitching(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.config["JWT_SECRET_KEY"] = "chart-switching-test-key-at-least-32-bytes"
        JWTManager(app)
        app.register_blueprint(analysis_routes.analysis_bp)
        with app.app_context():
            token = create_access_token(identity="1")
        self.client = app.test_client()
        self.headers = {"Authorization": f"Bearer {token}"}
        self.data = pd.DataFrame({
            "Region": ["East", "West", "East", "West"],
            "Profit": [2, 4, 6, 8],
            "Category": ["A", "B", "A", "B"],
            "Sales": [10, 20, 30, 40],
            "Order_Date": ["2024-01-01", "2024-01-01", "2024-01-02", "2024-01-02"],
        })
        self.database_session = Mock()
        self.session_model = Mock(side_effect=lambda **fields: SimpleNamespace(id=1, **fields))
        dependencies = patch.multiple(
            analysis_routes,
            AnalysisSession=self.session_model,
            db=SimpleNamespace(session=self.database_session),
            get_dataset_for_user=Mock(return_value=SimpleNamespace(file_path="synthetic", file_name="sales-example.csv")),
            read_saved_dataset=Mock(return_value=self.data),
        )
        dependencies.start()
        self.addCleanup(dependencies.stop)

        response = self.client.post("/analysis/execute", headers=self.headers, json={
            "dataset_id": 1,
            "analysis_type": "comparative",
            "selected_columns": list(self.data.columns),
            "selected_goals": [
                {"label": "Sales by category", "columns": ["Category", "Sales"]},
                {"label": "Profit over time", "columns": ["Order_Date", "Profit"]},
            ],
            "defer_insights": True,
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.original = response.get_json()
        self.saved_session = self.database_session.add.call_args.args[0]
        self.session_model.query.filter_by.return_value.first.return_value = self.saved_session

    def switch_chart(self, chart_id, chart_type):
        return self.client.post("/analysis/visualization", headers=self.headers, json={
            "analysis_session_id": 1,
            "chart_id": chart_id,
            "visualization_type": chart_type,
        })

    def test_chart_options_reuse_counts_within_each_goal_scope(self):
        with patch.object(analysis_routes, "visualization_column_counts",
                          wraps=analysis_routes.visualization_column_counts) as counts:
            response = self.client.post("/analysis/execute", headers=self.headers, json={
                "dataset_id": 1,
                "analysis_type": "comparative",
                "selected_columns": list(self.data.columns),
                "selected_goals": [
                    {"label": "Sales by category", "columns": ["Category", "Sales"]},
                    {"label": "Profit over time", "columns": ["Order_Date", "Profit"]},
                ],
                "defer_insights": True,
            })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual([call.args[1] for call in counts.call_args_list],
                         [["Category", "Sales"], ["Order_Date", "Profit"]])
        self.assertEqual(response.get_json()["charts"], self.original["charts"])

    def test_comparison_switch_uses_goal_columns_and_can_return_to_original(self):
        response = self.switch_chart(1, "horizontal_bar_chart")
        self.assertEqual(response.status_code, 200, response.get_json())
        chart = response.get_json()["visualization"]
        self.assertEqual((chart["category_column"], chart["value_column"]), ("Category", "Sales"))
        self.assertEqual(chart["data"], [{"category": "A", "value": 20}, {"category": "B", "value": 30}])

        response = self.switch_chart(1, "vertical_bar_chart")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["visualization"], self.original["charts"][0]["visualization"])

    def test_pdf_distributes_space_without_moving_content_between_pages(self):
        metrics = [{"label": "Average", "value": "7", "badge": "Across groups"}]
        short = {"summary": "A short overview.", "next_step": "Inspect the groups."}
        long = {**short, "findings": [
            {"title": f"Finding {index}", "takeaway": "Review this result in context. " * 18}
            for index in range(18)
        ]}
        render = pdf_service.render_report
        for narrative in (short, long):
            passes = []

            def capture(*args, **kwargs):
                result = render(*args, **kwargs)
                passes.append(result)
                return result

            with patch.object(pdf_service, "render_report", side_effect=capture):
                pdf = pdf_service.generate_pdf_report("sample.csv", "2026-11-28", metrics, [], narrative)
            original = passes[0][1]
            selected = next(layout for buffer, layout in passes if buffer is pdf)
            self.assertEqual(selected.block_pages, original.block_pages)
            self.assertEqual(selected.page, original.page)
            self.assertTrue(any(selected.page_bottoms[page] < bottom for page, bottom in original.page_bottoms.items()))

    def test_report_places_findings_only_with_an_unambiguous_chart_scope(self):
        charts = [{"selected_columns": ["Date", "Sales"]}, {"selected_columns": ["Region", "Sales"]}]
        trend = {"scope": "Date \u00b7 Sales", "title": "Change over time"}
        comparison = {"scope": "Region \u00b7 Sales", "title": "Regional differences"}
        unscoped = {"title": "A shared finding"}
        grouped, remaining = group_report_findings(charts, [comparison, unscoped, trend])
        self.assertEqual(grouped, [[trend], [comparison]])
        self.assertEqual(remaining, [unscoped])
        self.assertEqual(group_report_findings(charts + [charts[0]], [trend])[1], [trend])

    def test_pdf_and_png_export_current_charts_and_story_for_one_to_three_goals(self):
        dates = pd.date_range("2021-01-01", periods=1461, freq="D")
        self.data = pd.DataFrame({
            "Order_Date": dates, "Sales": [-20, 0, 20] * 487,
            "Category": ["An unusually long negative group", "Zero", "Positive"] * 487,
            "Payment": ["Cash", "Card", "Card"] * 487,
        })
        goals = [
            {"label": "Sales trend", "columns": ["Order_Date", "Sales"], "analysis_type": "trend"},
            {"label": "Category sales", "columns": ["Category", "Sales"], "analysis_type": "comparison"},
            {"label": "Payment choices", "columns": ["Payment"], "analysis_type": "desc_freq"},
        ]
        kinds = ["step_line_chart", "horizontal_bar_chart", "pie_chart"]
        for count, interval, source in [
            (1, "daily", "AI"), (2, "weekly", "AI"),
            (2, "monthly", "Rule-Based Fallback"), (3, "yearly", "AI"),
        ]:
            with self.subTest(count=count, interval=interval):
                with patch.object(analysis_routes, "read_saved_dataset", return_value=self.data):
                    response = self.client.post("/analysis/execute", headers=self.headers, json={
                        "dataset_id": 1, "analysis_type": "comparative", "defer_insights": True,
                        "selected_columns": list(self.data.columns), "analysis_option": "trend",
                        "selected_goals": goals[:count], "trend_intervals": {'["Order_Date","Sales"]': interval},
                    })
                self.assertEqual(response.status_code, 200, response.get_json())
                analyzed = response.get_json()
                session = self.database_session.add.call_args.args[0]
                session.created_at = "2026-11-28"
                session.ai_explanation = "Old explanation"
                self.session_model.query.filter_by.return_value.first.return_value = session
                metrics = [{"label": "Lowest sales", "value": "-20", "badge": "Observed"},
                           {"label": "Zero sales", "value": "0", "badge": "Observed"}]
                narrative = {"source": source, "summary": "Current bottom line.", "next_step": "Review sales.",
                             "findings": [{"title": "A finding", "takeaway": "Sales were observed.", "meaning": "Current meaning."}]}
                payload = {"analysis_session_id": 1, "metrics": metrics, "narrative": narrative,
                           "palette": {"primary": "#059669", "secondary": "#d97706", "series": ["#059669", "#d97706"]},
                           "charts": [{"chart_id": index + 1, "visualization_type": kind}
                                      for index, kind in enumerate(kinds[:count])],
                           "zoom": {"start": 0.5, "width": 0.1}}
                with patch.object(export_service, "read_saved_dataset", return_value=self.data), patch.object(
                    export_service, "generate_visualization_png", wraps=export_service.generate_visualization_png
                ) as draw, patch.object(analysis_routes, "generate_pdf_report", wraps=analysis_routes.generate_pdf_report) as report, patch.object(
                    analysis_routes, "get_ai_explanation"
                ) as explain:
                    pdf = self.client.post("/analysis/export/pdf", headers=self.headers, json=payload)
                    self.assertEqual(pdf.status_code, 200, pdf.get_json())
                    self.assertTrue(pdf.data.startswith(b"%PDF-"))
                    self.assertEqual([call.args[0]["visualization_type"] for call in draw.call_args_list], kinds[:count])
                    trend = draw.call_args_list[0].args[0]
                    self.assertEqual(trend["time_interval"], interval)
                    self.assertEqual(trend["data"], analyzed["charts"][0]["visualization"]["data"])
                    self.assertEqual(len(trend["data"]), {"daily": 1461, "weekly": 210, "monthly": 48, "yearly": 4}[interval])
                    self.assertEqual(report.call_args.args[2], metrics)
                    self.assertEqual(report.call_args.args[4], narrative)
                    self.assertEqual(report.call_args.kwargs["record_count"], len(self.data))
                    self.assertTrue(all(call.kwargs["palette"] == payload["palette"] for call in draw.call_args_list))
                    if count > 1:
                        comparison = draw.call_args_list[1].args[0]
                        self.assertEqual((comparison["category_column"], comparison["aggregation_method"]), ("Category", "mean"))
                        self.assertEqual({row["value"] for row in comparison["data"]}, {-20, 0, 20})
                    draw.reset_mock()
                    png = self.client.post("/analysis/export/png", headers=self.headers, json=payload)
                    self.assertEqual(png.status_code, 200, png.get_json())
                    with Image.open(BytesIO(png.data)) as output:
                        self.assertEqual(output.format, "PNG")
                        self.assertGreater(output.height, 500 * count)
                        self.assertAlmostEqual(output.info["dpi"][0], 300, places=0)
                        self.assertEqual(output.convert("RGB").getpixel((0, 0)), (255, 255, 255))
                    self.assertEqual(draw.call_count, count)
                    self.assertEqual([call.args[0]["visualization_type"] for call in draw.call_args_list], kinds[:count])
                    self.assertEqual(draw.call_args_list[0].args[0]["data"], trend["data"])
                    if count > 1:
                        self.assertEqual(draw.call_args_list[1].args[0], comparison)
                    self.assertTrue(all(call.kwargs["palette"] == payload["palette"] for call in draw.call_args_list))
                    explain.assert_not_called()

    def test_individual_png_renders_only_the_requested_chart(self):
        payload = {"analysis_session_id": 1, "single_chart": True,
                   "charts": [{"chart_id": 2, "visualization_type": "area_chart"}],
                   "zoom": {"start": 0.5, "width": 0.1}}
        with patch.object(export_service, "generate_visualization_png", wraps=export_service.generate_visualization_png) as draw:
            response = self.client.post("/analysis/export/png", headers=self.headers, json=payload)
        self.assertEqual(response.status_code, 200, response.get_json())
        draw.assert_called_once()
        self.assertEqual(draw.call_args.args[0]["visualization_type"], "area_chart")
        self.assertEqual(draw.call_args.args[0]["data"], self.original["charts"][1]["visualization"]["data"])
        with Image.open(BytesIO(response.data)) as output:
            self.assertAlmostEqual(output.info["dpi"][0], 300, places=0)

    def test_average_and_proportional_goals_with_same_columns_keep_distinct_evidence(self):
        self.data = pd.DataFrame({"Item": ["A", "A", "B"], "Quantity": [2, 4, 5], "Other": [20, 30, 40]})
        goals = [
            {"label": "Item Performance Comparison", "columns": ["Item", "Quantity"]},
            {"label": "Item Proportional Contribution", "columns": ["Item", "Quantity"]},
        ]
        with patch.object(analysis_routes, "read_saved_dataset", return_value=self.data):
            response = self.client.post("/analysis/execute", headers=self.headers, json={
                "dataset_id": 1, "analysis_type": "comparative", "analysis_option": "comparison",
                "selected_columns": list(self.data.columns), "selected_goals": goals, "defer_insights": True,
            })
        self.assertEqual(response.status_code, 200, response.get_json())
        analysis = response.get_json()
        charts = analysis["charts"]
        average, share = analysis["result"]["goal_results"]
        self.assertEqual(average["result"]["top_group"]["name"], "B")
        self.assertEqual(share["result"]["top_contributor"]["category"], "A")
        self.assertAlmostEqual(share["result"]["top_contributor"]["percentage"], 600 / 11)
        self.assertEqual([chart["selected_columns"] for chart in charts], [["Item", "Quantity"]] * 2)
        session = self.database_session.add.call_args.args[0]
        self.session_model.query.filter_by.return_value.first.return_value = session
        self.database_session.query.return_value.filter_by.return_value.first.return_value = session
        with patch.object(analysis_routes, "get_ai_explanation", return_value=(None, "offline")):
            narrative = self.client.post("/analysis/generate-insights", headers=self.headers, json={
                "analysis_session_id": 1,
            }).get_json()
        findings = narrative["insights"]
        self.assertEqual([finding["goal_id"] for finding in findings], ["goal_1", "goal_2"])
        self.assertIn("54.55% of total Quantity", findings[1]["takeaway"])
        self.assertEqual(group_report_findings(charts, findings), ([[findings[0]], [findings[1]]], []))
        evidence = session.visualization_recommendation["explanation_evidence"]
        ai_response = {
            "summary": {"text": "The average quantity varied by item. The total quantity also varied by item.",
                        "evidence_ids": ["1.1", "2.1"]},
            "insights": [
                {"title": "Different averages", "text": '"B" had the highest average quantity at 5.',
                 "meaning": "This compares the amount per record.", "evidence_ids": ["1.1"]},
                {"title": "Largest contribution", "text": '"A" accounted for 54.55% of total quantity.',
                 "meaning": "This describes how the total was shared.", "evidence_ids": ["2.1"]},
            ],
        }
        validated = validate_explanation(ai_response, evidence)
        self.assertIsNotNone(validated)
        self.assertEqual([finding["goal_id"] for finding in validated["insights"]], ["goal_1", "goal_2"])
        ai_response["insights"][1]["text"] = '"A" accounted for 90% of total quantity.'
        self.assertIsNone(validate_explanation(ai_response, evidence))

    def test_png_pairs_compact_charts_and_gives_trends_and_long_labels_a_full_row(self):
        charts = [{"visualization": {"visualization_type": "vertical_bar_chart", "data": [{"category": "Short"}]}},
                  {"visualization": {"visualization_type": "lollipop_chart", "data": [{"category": "Other"}]}},
                  {"visualization": {"visualization_type": "step_line_chart"}}]
        self.assertEqual(export_service.png_chart_rows(charts), [charts[:2], charts[2:]])
        charts[0]["visualization"]["data"][0]["category"] = "A long label that needs more space"
        self.assertEqual(export_service.png_chart_rows(charts), [[chart] for chart in charts])

    def test_pdf_wide_bar_charts_use_full_width_even_with_long_labels(self):
        category = "A long category label that needs wrapping"
        horizontal = {"visualization_type": "horizontal_bar_chart", "value_column": "Quantity",
                      "category_column": "Category", "data": [{"category": category, "value": -3},
                                                              {"category": "Zero", "value": 0}]}
        proportional = {"visualization_type": "stacked_proportional_bar", "value_column": "Quantity",
                        "data": [{"category": category, "percentage": 75},
                                 {"category": "Other", "percentage": 25}]}
        charts = [{"visualization": chart} for chart in (horizontal, proportional)]
        for chart in export_service.render_export_charts(charts, for_pdf=True):
            self.assertFalse(chart["compact"])
            with Image.open(chart["images"][0]) as image:
                self.assertGreater(image.width, 1100)

    def test_export_rejects_missing_duplicate_and_incompatible_chart_selections(self):
        comparison = {"chart_id": 1, "visualization_type": "horizontal_bar_chart"}
        trend = {"chart_id": 2, "visualization_type": "line_chart"}
        for selections in [[comparison], [comparison, comparison], [comparison, {**trend, "visualization_type": "pie_chart"}]]:
            response = self.client.post("/analysis/export/pdf", headers=self.headers, json={
                "analysis_session_id": 1, "charts": selections,
            })
            self.assertEqual(response.status_code, 400, response.get_json())
        for single, selections in [(False, [comparison]), (True, [comparison, trend]), (True, [comparison, comparison])]:
            response = self.client.post("/analysis/export/png", headers=self.headers, json={
                "analysis_session_id": 1, "charts": selections, "single_chart": single,
            })
            self.assertEqual(response.status_code, 400, response.get_json())

    def test_second_chart_switch_preserves_trend_context(self):
        with patch.object(analysis_routes, "execute_comparative_analysis") as calculate_statistics:
            self.assertEqual(self.switch_chart(1, "horizontal_bar_chart").status_code, 200)
            response = self.switch_chart(2, "area_chart")
        calculate_statistics.assert_not_called()

        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        self.assertEqual(payload["analysis_type"], "trend")
        self.assertEqual(payload["visualization"]["y_column"], "Profit")
        self.assertEqual(payload["visualization"]["data"], self.original["charts"][1]["visualization"]["data"])
        self.database_session.commit.assert_called_once()

    def test_regrouping_updates_chart_statistics_and_saved_explanation_evidence(self):
        self.data["Order_Date"] = ["2024-01-01", "2024-01-04", "2024-02-03", "2025-02-03"]
        self.data["Sales"] = [10, 20, 50, 5]
        request_data = {
            "dataset_id": 1, "analysis_type": "comparative", "defer_insights": True,
            "selected_columns": ["Order_Date", "Sales", "Category"],
            "analysis_option": "trend",
            "selected_goals": [
                {"label": "Sales over time", "columns": ["Order_Date", "Sales"], "analysis_type": "trend"},
                {"label": "Sales by category", "columns": ["Category", "Sales"], "analysis_type": "comparison"},
            ],
        }
        for interval, expected in [
            ("daily", [10, 20, 50, 5]), ("weekly", [30, 50, 5]),
            ("monthly", [30, 50, 5]), ("yearly", [80, 5]),
        ]:
            with self.subTest(interval=interval):
                request_data["trend_intervals"] = {'["Order_Date","Sales"]': interval}
                with patch.object(analysis_routes, "get_ai_explanation") as explain, patch.object(
                    analysis_routes, "get_ai_visualization_recommendation"
                ) as recommend:
                    response = self.client.post("/analysis/execute", headers=self.headers, json=request_data)
                self.assertEqual(response.status_code, 200, response.get_json())
                explain.assert_not_called()
                recommend.assert_not_called()
                payload = response.get_json()
                chart = payload["charts"][0]["visualization"]
                self.assertEqual([point["value"] for point in chart["data"]], expected)
                self.assertEqual(chart["time_interval"], interval)
                self.assertEqual(chart["time_intervals"], ["daily", "weekly", "monthly", "yearly"])
                self.assertEqual(payload["result"]["temporal_trend"]["net_change"], expected[-1] - expected[0])
                self.assertEqual(payload["result"]["goal_results"][0]["result"]["temporal_trend"]["peak_val"], max(expected))
                self.assertEqual([point["value"] for point in payload["charts"][1]["visualization"]["data"]], [30, 12.5])
                session = self.database_session.add.call_args.args[0]
                fact = session.visualization_recommendation["explanation_evidence"][0]["facts"][0]
                self.assertEqual(fact["time_interval"], interval)
                self.assertEqual(fact["metrics"]["min_val"], min(expected))
                self.session_model.query.filter_by.return_value.first.return_value = session
                switched = self.switch_chart(1, "step_line_chart")
                self.assertEqual(switched.status_code, 200, switched.get_json())
                self.assertEqual(switched.get_json()["visualization"]["data"], chart["data"])

    def test_monthly_price_uses_all_observations_in_the_average(self):
        self.data["Order_Date"] = ["2024-01-01", "2024-01-01", "2024-01-02", "2024-02-01"]
        self.data["Unit Price"] = [10, 20, 60, 5]
        response = self.client.post("/analysis/execute", headers=self.headers, json={
            "dataset_id": 1, "analysis_type": "comparative", "defer_insights": True,
            "selected_columns": ["Category", "Order_Date", "Unit Price"], "analysis_option": "trend",
            "trend_intervals": {'["Order_Date","Unit Price"]': "monthly"},
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        chart = response.get_json()["charts"][0]["visualization"]
        self.assertEqual(chart["aggregation_method"], "mean")
        self.assertEqual([point["value"] for point in chart["data"]], [30, 5])

    def test_failed_generation_leaves_saved_context_available(self):
        with patch.object(analysis_routes, "execute_visualization", return_value=(None, "No chart data.")):
            response = self.switch_chart(1, "horizontal_bar_chart")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.saved_session.visualization_recommendation["charts"][0]["selected_visualization"], "vertical_bar_chart")
        self.assertEqual(self.switch_chart(1, "vertical_bar_chart").status_code, 200)
        self.database_session.commit.assert_called_once()

    def test_older_chart_without_context_requires_rerunning_analysis(self):
        del self.saved_session.visualization_recommendation["charts"][0]["selected_columns"]
        response = self.switch_chart(1, "horizontal_bar_chart")

        self.assertEqual(response.status_code, 409)

    def test_distribution_executes_with_one_goal_column_in_a_mixed_selection(self):
        response = self.client.post("/analysis/execute", headers=self.headers, json={
            "dataset_id": 1,
            "analysis_type": "distribution",
            "analysis_option": "desc_numeric",
            "selected_columns": ["Order_Date", "Sales", "Profit"],
            "selected_goals": [
                {"label": "Distribution of Sales", "columns": ["Sales"], "analysis_type": "desc_numeric"},
                {"label": "Profit over time", "columns": ["Order_Date", "Profit"], "analysis_type": "trend"},
            ],
            "defer_insights": True,
        })

        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        self.assertEqual(list(payload["result"]["metrics"]), ["Sales"])
        self.assertEqual([chart["selected_columns"] for chart in payload["charts"]], [["Sales"], ["Order_Date", "Profit"]])
        self.assertEqual([chart["analysis_type"] for chart in payload["charts"]], ["distribution", "trend"])


    def test_object_measure_reaches_distribution_results(self):
        self.data["Quantity"] = ["12", "twenty", "24", "invalid"]
        goal = {"label": "Distribution of Quantity", "columns": ["Quantity"], "analysis_type": "desc_numeric"}
        request = {"dataset_id": 1, "selected_columns": ["Quantity"], "selected_goals": [goal]}
        with patch.object(analysis_routes, "get_analysis_context", return_value={}), patch(
            "services.ai_service.get_ai_analysis_recommendation", return_value=(None, "offline")
        ):
            response = self.client.post("/analysis/ai-recommend", headers=self.headers, json=request)

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["compatible_analysis_types"], ["desc_numeric"])

        response = self.client.post("/analysis/execute", headers=self.headers, json={
            **request, "analysis_type": "distribution", "analysis_option": "desc_numeric", "defer_insights": True,
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        metrics = response.get_json()["result"]["metrics"]["Quantity"]
        self.assertEqual(metrics["count"], 3)
        self.assertEqual(metrics["median"], 20)
        self.assertEqual(self.data["Quantity"].tolist(), ["12", "twenty", "24", "invalid"])

    def test_invalid_goal_reports_its_name_and_preserves_valid_goal(self):
        valid = {"label": "Distribution of Sales", "columns": ["Sales"], "analysis_type": "desc_numeric"}
        invalid = {"label": "Distribution of Category", "columns": ["Category"], "analysis_type": "desc_numeric"}
        request = {"dataset_id": 1, "selected_columns": ["Sales", "Category"], "selected_goals": [valid, invalid]}
        with patch.object(analysis_routes, "get_analysis_context", return_value={}), patch(
            "services.ai_service.get_ai_analysis_recommendation", return_value=(None, "offline")
        ):
            response = self.client.post("/analysis/ai-recommend", headers=self.headers, json=request)

        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["compatible_analysis_types"], ["desc_numeric"])
        self.assertIn("Distribution of Category", response.get_json()["goal_errors"][0])

        response = self.client.post("/analysis/execute", headers=self.headers, json={
            **request, "analysis_type": "distribution", "analysis_option": "desc_numeric", "defer_insights": True,
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(list(response.get_json()["result"]["metrics"]), ["Sales"])

    def test_identifiers_booleans_and_text_cannot_be_used_as_measures(self):
        self.data["Customer ID"] = [12001, 12002, 12003, 12004]
        self.data["Delivered"] = ["true", "false", "true", "false"]
        with patch.object(analysis_routes, "get_analysis_context", return_value={}):
            for column in ["Customer ID", "Delivered", "Category"]:
                goal = {"label": f"Distribution of {column}", "columns": [column], "analysis_type": "desc_numeric"}
                response = self.client.post("/analysis/ai-recommend", headers=self.headers, json={
                    "dataset_id": 1, "selected_columns": [column], "selected_goals": [goal],
                })
                self.assertEqual(response.status_code, 400, response.get_json())
                self.assertIn(goal["label"], response.get_json()["error"])


    def test_storyboard_offers_proportional_chart_only_when_values_form_a_whole(self):
        for values, expected in [([10, 20, 0, 40], True), ([10, -20, 0, 40], False), ([0, 0, 0, 0], False)]:
            with self.subTest(values=values):
                self.data["Sales"] = values
                with patch.multiple(
                    analysis_routes,
                    get_analysis_context=Mock(return_value={}),
                    build_visualization_recommendation_prompt=Mock(return_value=""),
                    get_ai_visualization_recommendation=Mock(return_value=(None, "offline")),
                ):
                    response = self.client.post("/analysis/execute", headers=self.headers, json={
                        "dataset_id": 1,
                        "analysis_type": "comparative",
                        "selected_columns": ["Category", "Sales"],
                        "defer_insights": True,
                    })
                self.assertEqual(response.status_code, 200, response.get_json())
                options = {
                    option
                    for chart in response.get_json()["charts"]
                    for option in chart["visualization_options"]
                }
                self.assertEqual("stacked_proportional_bar" in options, expected)
                self.assertIn("vertical_bar_chart", options)
                if expected:
                    result = response.get_json()["result"]
                    self.assertEqual({goal["analysis_type"] for goal in result["goal_results"]},
                                     {"comparative", "proportion"})
                    self.assertTrue(all(goal["columns"] == ["Category", "Sales"] for goal in result["goal_results"]))
                    proportional = next(goal for goal in result["goal_results"] if goal["analysis_type"] == "proportion")
                    self.assertEqual(proportional["result"]["top_contributor"]["category"], "B")


    def test_deferred_explanation_ignores_client_supplied_statistics(self):
        self.assertIsNone(self.original["explanation_source"])
        self.assertEqual(self.original["insights"], [])
        self.database_session.query.return_value.filter_by.return_value.first.return_value = self.saved_session
        selection = '{"summary": {"text": "Profit ended higher.", "evidence_ids": ["2.1"]}, "insights": [{"title": "Profit finished higher", "text": "Profit rose from 6 to 14.", "meaning": "This compares the first and last dates.", "evidence_ids": ["2.1"]}, {"title": "Sales differed by Category", "text": "The highest average Sales was 30 for \\"B\\".", "meaning": "This helps identify which group to examine first.", "evidence_ids": ["1.1"]}], "next_step": {"text": "Compare the dates in between.", "evidence_ids": ["2.1"]}}'
        with patch.object(analysis_routes, "get_ai_explanation", return_value=(selection, None)) as gemini:
            response = self.client.post("/analysis/generate-insights", headers=self.headers, json={
                "analysis_session_id": 1,
                "result": {"top_group": {"name": "Invented", "mean": 99999}},
            })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["explanation_source"], "AI")
        self.assertNotIn("Invented", gemini.call_args.args[0])
        self.assertNotIn("99999", response.get_json()["ai_explanation"])
        self.assertEqual([item["highlight_sub"] for item in response.get_json()["insights"]],
                         ["Order date \u00b7 Profit", "Category \u00b7 Sales"])
        gemini.assert_called_once()

    def test_failed_gemini_request_returns_calculated_fallback(self):
        self.database_session.query.return_value.filter_by.return_value.first.return_value = self.saved_session
        with patch.object(analysis_routes, "get_ai_explanation", return_value=(None, "offline")) as gemini:
            response = self.client.post("/analysis/generate-insights", headers=self.headers, json={
                "analysis_session_id": 1,
            })
        self.assertEqual(response.status_code, 200, response.get_json())
        payload = response.get_json()
        self.assertEqual(payload["explanation_source"], "Rule-Based Fallback")
        self.assertIn("highest average Sales at 30", payload["ai_explanation"])
        self.assertIn("from 6 to 14", payload["ai_explanation"])
        gemini.assert_called_once()


class TestComparativeChartAccuracy(unittest.TestCase):
    def test_signed_category_values_match_for_all_comparison_charts(self):
        data = pd.DataFrame({"Region": ["East", "West", "North", "East"], "Profit": [8, -5, 0, 4]})
        expected = [
            {"category": "East", "value": 6},
            {"category": "North", "value": 0},
            {"category": "West", "value": -5},
        ]
        for chart in ("vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart"):
            with self.subTest(chart=chart):
                result, error = execute_visualization(data, ["Region", "Profit"], chart)
                self.assertIsNone(error)
                self.assertEqual(result["data"], expected)

    def test_mixed_dates_preserve_endpoints_high_and_low_when_switching(self):
        data = pd.DataFrame({
            "Date": ["2024-01-10", "Jan 3, 2024", "2024-01-01", "2024-01-04",
                     "invalid", "2024-01-03", "2024-01-08", "2024-01-09", "2024-01-05",
                     "2024-01-06", "2024-01-07", "01/03/2024"],
            "Sales": [5, 90, 2, -30, 500, 10, 1, 0, 17, 15, 12, 900],
        })
        columns = ["Date", "Sales"]
        for chart in ("line_chart", "area_chart", "step_line_chart"):
            with self.subTest(chart=chart):
                self.assertTrue(validate_visualization_for_analysis(data, columns, "comparative", chart)["is_valid"])
                result, error = execute_visualization(data, columns, chart)
                self.assertIsNone(error)
                self.assertEqual([item["date"][:10] for item in result["data"]],
                                 [f"2024-01-{day:02d}" for day in [1, 3, 4, 5, 6, 7, 8, 9, 10]])
                self.assertEqual([item["value"] for item in result["data"]], [2, 100, -30, 17, 15, 12, 1, 0, 5])

    def test_stacked_percentages_represent_the_actual_total(self):
        data = pd.DataFrame({"Region": ["East", "East", "North", "West"], "Sales": [5, 10, 0, 5]})
        columns = ["Region", "Sales"]
        chart = "stacked_proportional_bar"
        self.assertTrue(validate_visualization_for_analysis(data, columns, "comparative", chart)["is_valid"])
        result, error = execute_visualization(data, columns, chart)
        self.assertIsNone(error)
        self.assertEqual(result["data"], [
            {"category": "East", "percentage": 75},
            {"category": "North", "percentage": 0},
            {"category": "West", "percentage": 25},
        ])

    def test_negative_and_zero_totals_do_not_offer_stacked_proportions(self):
        for values in ([5, -1], [-4, -1], [0, 0]):
            with self.subTest(values=values):
                data = pd.DataFrame({"Region": ["East", "West"], "Sales": values})
                columns = ["Region", "Sales"]
                chart = "stacked_proportional_bar"
                self.assertFalse(validate_visualization_for_analysis(data, columns, "comparative", chart)["is_valid"])
                result, error = execute_visualization(data, columns, chart)
                self.assertIsNone(result)
                self.assertIn("non-negative", error)

    def test_pie_and_donut_use_frequency_shares(self):
        data = pd.DataFrame({"Region": ["East", "East", "East", "West", None]})
        for chart in ("pie_chart", "donut_chart"):
            result, error = execute_visualization(data, ["Region"], chart)
            self.assertIsNone(error)
            self.assertEqual(result["charts"][0]["data"], [
                {"category": "East", "count": 3, "percentage": 75},
                {"category": "West", "count": 1, "percentage": 25},
            ])

    def test_empty_frequency_data_does_not_offer_pie_or_donut(self):
        data = pd.DataFrame({"Region": [None, None]})
        for chart in ("pie_chart", "donut_chart"):
            self.assertFalse(validate_visualization_for_analysis(data, ["Region"], "descriptive", chart)["is_valid"])


if __name__ == "__main__":
    unittest.main()
