"""Regression tests for scatter and bubble chart values."""

import os
import sys
import unittest

import pandas as pd
from pandas.testing import assert_frame_equal

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.visualization_service import (
    execute_bubble_chart,
    execute_scatter_plot_with_trendline,
)


class TestRelationshipCharts(unittest.TestCase):
    def test_scatter_fits_positive_negative_and_zero_slopes(self):
        cases = [
            ([3, 5, 7], 2, 1, 1),
            ([7, 5, 3], -2, 9, -1),
            ([1, 4, 1], 0, 2, 0),
        ]
        for y_values, slope, intercept, correlation in cases:
            with self.subTest(y=y_values):
                data = pd.DataFrame({"Input": [1, 2, 3], "Output": y_values})
                chart, error = execute_scatter_plot_with_trendline(data, ["Input", "Output"])
                self.assertIsNone(error)
                self.assertEqual((chart["x_column"], chart["y_column"]), ("Input", "Output"))
                self.assertAlmostEqual(chart["trendline"]["slope"], slope)
                self.assertAlmostEqual(chart["trendline"]["intercept"], intercept)
                self.assertAlmostEqual(chart["correlation"], correlation)
                self.assertEqual([(point["x"], point["y"]) for point in chart["data"]], list(zip([1, 2, 3], y_values)))
                for x, point in enumerate(chart["data"], start=1):
                    self.assertAlmostEqual(point["trendline_y"], slope * x + intercept)

    def test_scatter_excludes_infinite_and_missing_pairs(self):
        data = pd.DataFrame({"X": [1, 2, float("inf"), 3, None], "Y": [4, 6, 8, float("-inf"), 9]})
        original = data.copy()
        chart, error = execute_scatter_plot_with_trendline(data, ["X", "Y"])

        self.assertIsNone(error)
        self.assertEqual([(point["x"], point["y"]) for point in chart["data"]], [(1, 4), (2, 6)])
        assert_frame_equal(data, original)

    def test_scatter_keeps_observations_when_a_fit_is_unavailable(self):
        for x, y in (([1, 1], [3, 4]), ([1, 2], [3, 3]), ([1], [3])):
            with self.subTest(x=x, y=y):
                data = pd.DataFrame({"X": x, "Y": y})
                chart, error = execute_scatter_plot_with_trendline(data, ["X", "Y"])
                self.assertIsNone(error)
                self.assertIsNone(chart["trendline"])
                self.assertIsNone(chart["correlation"])
                self.assertEqual(chart["data"], [
                    {"x": x_value, "y": y_value, "trendline_y": None}
                    for x_value, y_value in zip(x, y)
                ])

    def test_scatter_reports_no_valid_pairs(self):
        data = pd.DataFrame({"X": [1, float("inf")], "Y": [float("nan"), 2]})
        chart, error = execute_scatter_plot_with_trendline(data, ["X", "Y"])

        self.assertIsNone(chart)
        self.assertIn("No valid numerical pairs", error)

    def test_bubble_preserves_actual_sizes_and_excludes_invalid_rows(self):
        data = pd.DataFrame({
            "X": [1, 2, 3, 4, 5, 6, 7, 8, float("inf")],
            "Y": [11, 12, 13, 14, 15, 16, 17, 18, 19],
            "Units": [100, 1, 25, 0, -4, None, float("inf"), float("-inf"), 10],
        })
        original = data.copy()
        chart, error = execute_bubble_chart(data, ["X", "Y", "Units"])

        self.assertIsNone(error)
        self.assertEqual(chart["size_column"], "Units")
        self.assertEqual(chart["data"], [
            {"x": 1, "y": 11, "size": 100},
            {"x": 2, "y": 12, "size": 1},
            {"x": 3, "y": 13, "size": 25},
            {"x": 4, "y": 14, "size": 0},
        ])
        assert_frame_equal(data, original)

    def test_bubble_requires_a_size_column(self):
        data = pd.DataFrame({"X": [1, 2], "Y": [3, 4]})
        chart, error = execute_bubble_chart(data, ["X", "Y"])

        self.assertIsNone(chart)
        self.assertIn("three numerical columns", error)

    def test_bubble_reports_no_valid_sizes(self):
        data = pd.DataFrame({"X": [1, 2], "Y": [3, 4], "Size": [-1, float("inf")]})
        chart, error = execute_bubble_chart(data, ["X", "Y", "Size"])

        self.assertIsNone(chart)
        self.assertIn("non-negative size", error)


if __name__ == "__main__":
    unittest.main()
