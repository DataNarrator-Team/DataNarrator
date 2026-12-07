"""Phase 1 checks for backend statistics using small, hand-checked datasets.

The edge-case tests assert the intended behavior. Failures document the
current implementation and should pass once the corresponding fixes are made.
"""

import math
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.analysis_service import (
    execute_comparative_analysis,
    execute_descriptive_analysis,
    execute_distribution_analysis,
    execute_outlier_analysis,
    execute_relationship_analysis,
)
from services.visualization_service import execute_visualization


class TestStatisticalAccuracy(unittest.TestCase):
    def test_trend_uses_explicit_goal_and_manual_measure_defaults(self):
        for measure, goal, method in (
            ("Sales", "Total sales over time", "sum"),
            ("Quantity", "Total quantity sold over time", "sum"),
            ("Customer Rating", None, "mean"),
            ("Body Weight", "Average body weight over time", "mean"),
            ("Body Weight", None, "mean"),
            ("Delivery Time", None, "mean"),
            ("Temperature", None, "mean"),
            ("Unit Price", None, "mean"),
            ("Measure", None, "sum"),
            ("Measure", "Average measure over time", "mean"),
            ("Total Spent", "Average total spent over time", "mean"),
            ("Quantity", "Mean quantity over time", "mean"),
        ):
            with self.subTest(measure=measure, goal=goal):
                frame = pd.DataFrame({"Date": pd.to_datetime(["2025-01-01", "2025-01-01", "2025-01-02"]),
                                      measure: [10, 14, 16]})
                result = execute_comparative_analysis(frame, list(frame), {}, goal)
                self.assertEqual(result["aggregation_method"], method)
                self.assertEqual(result["temporal_trend"]["start_val"], 12 if method == "mean" else 24)

    def test_trend_coverage_counts_days_not_rows_and_preserves_totals(self):
        dates = pd.date_range("2025-01-05", periods=8)
        frame = pd.DataFrame({"Date": dates, "Sales": [10] * 8})
        request = {'["Date","Sales"]': "weekly"}
        result = execute_comparative_analysis(frame, list(frame), request)
        self.assertEqual(list(result["observed_days"].values()), [1, 7])
        self.assertEqual(result["temporal_trend"]["pct_change"], 600)
        self.assertIn("1 recorded day and the last has 7", result["coverage_note"])
        doubled = pd.concat([frame, frame], ignore_index=True)
        result = execute_comparative_analysis(doubled, list(frame), request)
        self.assertEqual(list(result["observed_days"].values()), [1, 7])
        self.assertEqual([row["count"] for row in result["comparison"]], [2, 14])

    def test_trend_coverage_handles_calendar_granularity_and_gaps(self):
        for interval, start, end, days in (
            ("weekly", "2025-01-06", "2025-01-19", [7, 7]),
            ("weekly", "2025-01-06", "2025-01-13", [7, 1]),
            ("monthly", "2024-01-01", "2024-02-29", [31, 29]),
            ("yearly", "2024-01-01", "2025-12-31", [366, 365]),
        ):
            with self.subTest(interval=interval, days=days):
                dates = pd.date_range(start, end)
                frame = pd.DataFrame({"Date": dates, "Sales": range(1, len(dates) + 1)})
                result = execute_comparative_analysis(frame, list(frame), {'["Date","Sales"]': interval})
                self.assertEqual(list(result["observed_days"].values()), days)
                self.assertEqual("coverage_note" in result, days == [7, 1])
        frame = pd.DataFrame({"Date": pd.to_datetime(["2025-01-01", "2025-01-03"]), "Sales": [10, 8]})
        result = execute_comparative_analysis(frame, list(frame), {})
        self.assertEqual(list(result["observed_days"].values()), [1, 1])
        self.assertEqual(result["temporal_trend"]["pct_change"], -20)
        self.assertIn("no recorded values", result["coverage_note"])

    def test_tiny_measurements_survive_statistics_and_chart_data(self):
        values = [.0001, .0002, .0003, .0004, .003]
        frame = pd.DataFrame({"Measure": values})
        descriptive = execute_descriptive_analysis(frame, ["Measure"])["numerical_summary"]["Measure"]
        distribution = execute_distribution_analysis(frame, ["Measure"])["metrics"]["Measure"]
        for stats in (descriptive, distribution):
            self.assertAlmostEqual(stats["mean"], .0008)
            self.assertEqual((stats["minimum"], stats["maximum"]), (.0001, .003))
        outlier = execute_outlier_analysis(frame, ["Measure"])["outliers"]["Measure"]
        box, error = execute_visualization(frame, ["Measure"], "box_plot")
        self.assertIsNone(error)
        self.assertEqual(outlier["outliers"], box["boxes"][0]["outliers"])
        self.assertEqual(outlier["outliers"], [.003])

    def test_small_changes_use_unrounded_values_for_percentages_and_charts(self):
        for values, percent in (([.002, .004], 100), ([-.004, -.002], 50),
                                ([0, .004], None), ([1e-20, 2e-20], 100)):
            with self.subTest(values=values):
                dates = pd.to_datetime(["2025-01-01", "2025-01-02"])
                frame = pd.DataFrame({"Date": dates, "Quantity": values})
                trend = execute_comparative_analysis(frame, list(frame))["temporal_trend"]
                chart, error = execute_visualization(frame, list(frame), "line_chart")
                self.assertIsNone(error)
                self.assertEqual([point["value"] for point in chart["data"]], values)
                self.assertEqual(trend["pct_change"], percent)
                self.assertEqual(trend["net_change"], values[1] - values[0])
        frame = pd.DataFrame({"Group": ["A", "B"], "Measure": [.002, .004]})
        comparison = execute_comparative_analysis(frame, list(frame))
        self.assertEqual(comparison["gap_percent"], 100)
        self.assertEqual(comparison["group_means"], {"A": .002, "B": .004})
        frame["Measure"] = [100.001, 100.002]
        self.assertAlmostEqual(execute_comparative_analysis(frame, list(frame))["gap_value"], .001)

    def test_shape_distinguishes_observed_patterns_and_inconclusive_samples(self):
        asymmetric = [0, 0, 0, 2, 2, 2, 3, 3, 8]
        for values, expected in (
            (asymmetric, "right-skewed"), ([-x for x in asymmetric], "left-skewed"),
            ([-2, -1, 0, 0, 1, 2], "symmetric"), (list(range(8)), "uniform"),
            ([7, 7, 7], "constant"), ([1, 2, 3], None), ([1, 1, 1, 2, 100], "right-skewed"),
        ):
            with self.subTest(values=values):
                frame = pd.DataFrame({"Measure": values})
                distribution = execute_distribution_analysis(frame, ["Measure"])
                self.assertEqual(distribution["metrics"]["Measure"]["skew_direction"], expected)

    def test_d01_descriptive_numeric_summary(self):
        df = pd.DataFrame({"Value": [1, 2, 3, 4, 5, None]})
        summary = execute_descriptive_analysis(df, ["Value"])["numerical_summary"]["Value"]

        # Sum of squared deviations is 10, so sample standard deviation is sqrt(10 / 4).
        actual = {key: summary[key] for key in ("count", "sum", "mean", "median", "std", "minimum", "maximum")}
        expected = {"count": 5, "sum": 15, "mean": 3, "median": 3, "std": math.sqrt(10 / 4), "minimum": 1, "maximum": 5}
        self.assertEqual(actual, expected)

    def test_d02_descriptive_category_shares(self):
        df = pd.DataFrame({"Group": ["A", "A", "B", "B", "B", None]})
        summary = execute_descriptive_analysis(df, ["Group"])["categorical_summary"]["Group"]

        self.assertEqual(summary["value_counts"], {"A": 2, "B": 3})
        self.assertEqual(summary["shares"], {"A": 40.0, "B": 60.0})
        self.assertEqual(summary["top_category"], "B")

    def test_c01_comparison_group_statistics(self):
        df = pd.DataFrame({"Group": ["A", "A", "B", "B", "B"], "Sales": [1, 2, 3, 4, 5]})
        result = execute_comparative_analysis(df, ["Group", "Sales"])

        self.assertEqual(result["comparison"], [
            {"Group": "A", "mean": 1.5, "sum": 3, "count": 2},
            {"Group": "B", "mean": 4.0, "sum": 12, "count": 3},
        ])

    def test_c02_comparison_aggregation_matches_average_label(self):
        df = pd.DataFrame({"Group": ["A", "A", "B"], "Sales": [2, 4, 5]})
        result = execute_comparative_analysis(df, ["Group", "Sales"])

        self.assertEqual((result["aggregation_method"], result["aggregation_label"]), ("mean", "Average"))

    def test_c03_comparison_handles_no_valid_groups(self):
        df = pd.DataFrame({"Group": [None, None], "Sales": [1, 2]})
        result = execute_comparative_analysis(df, ["Group", "Sales"])

        self.assertTrue(result.get("error"), f"Expected an insufficient-data result, got {result}")

    def test_c04_comparison_handles_no_valid_measures(self):
        df = pd.DataFrame({"Group": ["A", "B"], "Sales": [float("nan"), float("nan")]})
        result = execute_comparative_analysis(df, ["Group", "Sales"])

        self.assertTrue(result.get("error"), f"Expected an insufficient-data result, got {result.get('comparison')}")

    def test_c05_comparison_skips_group_without_a_measure(self):
        df = pd.DataFrame({"Group": ["A", "A", "B"], "Sales": [2, 4, None]})
        result = execute_comparative_analysis(df, ["Group", "Sales"])

        self.assertEqual(result["group_means"], {"A": 3.0})

    def test_c06_comparison_zero_baseline_has_no_percentage(self):
        df = pd.DataFrame({"Group": ["A", "B"], "Sales": [0, 10]})
        result = execute_comparative_analysis(df, ["Group", "Sales"])

        self.assertEqual((result["gap_value"], result.get("gap_percent")), (10.0, None))

    def test_t01_trend_totals_are_sorted_by_date(self):
        df = pd.DataFrame({"Order_Date": ["2024-01-02", "2024-01-01", "2024-01-01"], "Sales": [10, 2, 3]})
        result = execute_comparative_analysis(df, ["Order_Date", "Sales"])
        trend = result["temporal_trend"]

        self.assertEqual((result["aggregation_method"], result["aggregation_label"]), ("sum", "Total"))
        self.assertEqual((trend["start_val"], trend["end_val"], trend["pct_change"]), (5, 10, 100.0))

    def test_t02_trend_averages_unit_prices(self):
        df = pd.DataFrame({"Order_Date": ["2024-01-01", "2024-01-01", "2024-01-02"], "Unit_Price": [10, 14, 18]})
        result = execute_comparative_analysis(df, ["Order_Date", "Unit_Price"])
        trend = result["temporal_trend"]

        self.assertEqual((result["aggregation_method"], result["aggregation_label"]), ("mean", "Average"))
        self.assertEqual((trend["start_val"], trend["end_val"], trend["pct_change"]), (12, 18, 50.0))

    def test_t03_trend_excludes_invalid_dates(self):
        df = pd.DataFrame({"Order_Date": ["2024-01-01", "2024-01-02", "bad"], "Sales": [2, 3, 100]})
        result = execute_comparative_analysis(df, ["Order_Date", "Sales"])

        self.assertEqual(result["total_sum"], 5.0)

    def test_t04_trend_groups_equivalent_dates(self):
        df = pd.DataFrame({"Order_Date": ["2024-01-01", "2024/01/01", "2024-01-02"], "Sales": [2, 3, 10]})
        result = execute_comparative_analysis(df, ["Order_Date", "Sales"])

        self.assertEqual([group["sum"] for group in result["comparison"]], [5.0, 10.0])

    def test_t05_trend_zero_baseline_has_no_percentage(self):
        df = pd.DataFrame({"Order_Date": ["2024-01-01", "2024-01-02"], "Sales": [0, 10]})
        trend = execute_comparative_analysis(df, ["Order_Date", "Sales"])["temporal_trend"]

        self.assertEqual((trend["net_change"], trend.get("pct_change")), (10.0, None))

    def test_r01_relationship_uses_complete_pairs(self):
        df = pd.DataFrame({"X": [1, 2, 3, 4, 5, None], "Y": [11, 9, 7, 5, 3, 100]})
        result = execute_relationship_analysis(df, ["X", "Y"])

        # The five complete pairs lie on Y = 13 - 2X.
        self.assertEqual((result["sample_size"], result["correlation"], result["r_squared"]), (5, -1.0, 1.0))
        self.assertEqual((result["x_mean"], result["y_mean"]), (3.0, 7.0))

    def test_relationship_means_are_undefined_without_complete_pairs(self):
        df = pd.DataFrame({"X": [10, float("nan")], "Y": [float("nan"), 20]})
        result = execute_relationship_analysis(df, ["X", "Y"])
        self.assertEqual((result["sample_size"], result["x_mean"], result["y_mean"]), (0, None, None))
        self.assertIsNone(result["correlation"])
        self.assertEqual(result["data"], [])

    def test_r02_relationship_constant_variable_is_undefined(self):
        for x_values, y_values in (([2, 2, 2], [1, 2, 3]), ([1, 2, 3], [2, 2, 2])):
            with self.subTest(x=x_values, y=y_values):
                df = pd.DataFrame({"X": x_values, "Y": y_values})
                result = execute_relationship_analysis(df, ["X", "Y"])

                self.assertEqual((result["correlation"], result["r_squared"]), (None, None))

    def test_r03_relationship_one_complete_pair_is_undefined(self):
        df = pd.DataFrame({"X": [1, 2], "Y": [3, None]})
        result = execute_relationship_analysis(df, ["X", "Y"])

        self.assertEqual((result["sample_size"], result["correlation"], result["r_squared"]), (1, None, None))

    def test_r04_relationship_excludes_non_finite_pairs(self):
        df = pd.DataFrame({"X": [1, 2, float("inf")], "Y": [2, 4, 100]})
        result = execute_relationship_analysis(df, ["X", "Y"])

        self.assertEqual((result["sample_size"], result["correlation"]), (2, 1.0))

    def test_s01_distribution_quartiles_and_fences(self):
        df = pd.DataFrame({"Value": [1, 2, 3, 4, 5]})
        stats = execute_distribution_analysis(df, ["Value"])["metrics"]["Value"]

        actual = (stats["q1"], stats["median"], stats["q3"], stats["iqr"], stats["lower_bound"], stats["upper_bound"])
        self.assertEqual(actual, (2.0, 3.0, 4.0, 2.0, -1.0, 7.0))

    def test_s02_distribution_skew_heuristic_for_right_tail(self):
        df = pd.DataFrame({"Value": [1, 1, 1, 1, 100]})
        stats = execute_distribution_analysis(df, ["Value"])["metrics"]["Value"]

        self.assertEqual(stats["skew_direction"], "right-skewed")

    def test_s03_distribution_excludes_non_finite_values(self):
        df = pd.DataFrame({"Value": [1, 2, 3, float("inf"), float("-inf")]})
        stats = execute_distribution_analysis(df, ["Value"])["metrics"]["Value"]

        self.assertEqual((stats["count"], stats["mean"], stats["minimum"], stats["maximum"]), (3, 2.0, 1.0, 3.0))

    def test_s04_distribution_handles_no_finite_values(self):
        df = pd.DataFrame({"Value": [float("inf"), float("-inf"), None]})
        result = execute_distribution_analysis(df, ["Value"])

        self.assertEqual(result, {"error": "Distribution analysis requires at least one finite numeric value."})

    def test_o01_outlier_detects_value_outside_iqr_fences(self):
        df = pd.DataFrame({"Value": [1, 2, 3, 4, 100]})
        stats = execute_outlier_analysis(df, ["Value"])["outliers"]["Value"]

        # Q1 = 2 and Q3 = 4, so the fences are -1 and 7.
        self.assertEqual((stats["lower_bound"], stats["upper_bound"]), (-1.0, 7.0))
        self.assertEqual((stats["outliers"], stats["outlier_count"], stats["outlier_pct"]), ([100.0], 1, 20.0))

    def test_o02_outlier_keeps_values_on_fences(self):
        df = pd.DataFrame({"Value": [-1, 2, 3, 4, 7]})
        stats = execute_outlier_analysis(df, ["Value"])["outliers"]["Value"]

        self.assertEqual((stats["lower_bound"], stats["upper_bound"], stats["outlier_count"]), (-1.0, 7.0, 0))


if __name__ == "__main__":
    unittest.main()
