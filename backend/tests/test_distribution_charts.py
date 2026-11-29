"""Small fixtures for histogram, box plot, and density chart payloads."""

import math
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.visualization_service import (
    execute_box_plot,
    execute_density_area_curve,
    execute_frequency_histogram,
)


class TestDistributionCharts(unittest.TestCase):
    def test_histogram_preserves_all_ten_bins_and_frequencies(self):
        data = pd.DataFrame({"Value": list(range(11)) + [8] * 10 + [float("inf")]})
        chart, error = execute_frequency_histogram(data, ["Value"])

        self.assertIsNone(error)
        bins = chart["histograms"][0]["bins"]
        self.assertEqual([item["start"] for item in bins], list(range(10)))
        self.assertEqual([item["end"] for item in bins], list(range(1, 11)))
        self.assertEqual([item["count"] for item in bins], [1] * 8 + [11, 2])
        self.assertEqual(sum(item["count"] for item in bins), 21)

    def test_box_plot_returns_whiskers_quartiles_and_both_outliers(self):
        data = pd.DataFrame({"Value": [-100, 1, 2, 3, 4, 5, 100, float("inf")]})
        chart, error = execute_box_plot(data, ["Value"])

        self.assertIsNone(error)
        self.assertEqual(chart["boxes"], [{
            "column": "Value",
            "minimum": 1.0,
            "q1": 1.5,
            "median": 3.0,
            "q3": 4.5,
            "maximum": 5.0,
            "outliers": [-100.0, 100.0],
        }])

    def test_constant_values_produce_a_single_bin_and_no_box_outliers(self):
        data = pd.DataFrame({"Value": [5, 5, 5]})
        histogram, histogram_error = execute_frequency_histogram(data, ["Value"])
        box_plot, box_error = execute_box_plot(data, ["Value"])

        self.assertIsNone(histogram_error)
        self.assertIsNone(box_error)
        self.assertEqual(histogram["histograms"][0]["bins"], [{"start": 4.5, "end": 5.5, "count": 3}])
        box = box_plot["boxes"][0]
        self.assertEqual([box[key] for key in ("minimum", "q1", "median", "q3", "maximum")], [5.0] * 5)
        self.assertEqual(box["outliers"], [])

    def test_density_matches_the_gaussian_estimate_at_a_known_point(self):
        data = pd.DataFrame({"Value": [0, 2, float("-inf")]})
        chart, error = execute_density_area_curve(data, ["Value"])

        self.assertIsNone(error)
        points = chart["curves"][0]["data"]
        # For [0, 2], population standard deviation is 1. At x=0 the
        # two Gaussian kernel terms are 1 and exp(-0.5 * (2 / bandwidth)^2).
        bandwidth = 1.06 * 2 ** (-0.2)
        expected_density = (1 + math.exp(-0.5 * (2 / bandwidth) ** 2)) / (2 * bandwidth * math.sqrt(2 * math.pi))
        self.assertEqual((len(points), points[0]["x"], points[-1]["x"]), (100, 0.0, 2.0))
        self.assertAlmostEqual(points[0]["density"], expected_density)

    def test_skewed_density_is_higher_near_the_repeated_values(self):
        data = pd.DataFrame({"Value": [0, 0, 0, 0, 10]})
        chart, error = execute_density_area_curve(data, ["Value"])

        self.assertIsNone(error)
        points = chart["curves"][0]["data"]
        peak = max(points, key=lambda point: point["density"])
        self.assertLess(peak["x"], 2)
        self.assertGreater(points[0]["density"], points[-1]["density"])

    def test_density_has_no_curve_for_constant_or_insufficient_data(self):
        for values in ([5, 5, 5], [5], [float("inf"), float("nan")]):
            with self.subTest(values=values):
                chart, error = execute_density_area_curve(pd.DataFrame({"Value": values}), ["Value"])
                self.assertIsNone(chart)
                self.assertIn("at least two finite, different values", error)


if __name__ == "__main__":
    unittest.main()
