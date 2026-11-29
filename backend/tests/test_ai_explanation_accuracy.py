"""Check explanations against small datasets with known results."""

import json
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.ai_service import build_ai_explanation_prompt, extract_explanation_components, prepare_explanation_evidence
from services.visualization_service import execute_stacked_proportional_bar
from services.analysis_service import (
    execute_comparative_analysis,
    execute_descriptive_analysis,
    execute_distribution_analysis,
    execute_multi_goal_analysis,
    execute_outlier_analysis,
    execute_relationship_analysis,
)


class TestExplanationAccuracy(unittest.TestCase):
    def test_comparison_meaning_respects_the_size_of_the_gap_and_the_record_unit(self):
        columns = ["Category", "Quantity"]
        for values, meaning, source in [
            ([100, 102], "The averages were close across categories.", "AI"),
            ([100, 102], "There was a substantial difference between categories.", "Rule-Based Fallback"),
            ([100, 102], "The package sizes suggest more items per order.", "Rule-Based Fallback"),
            ([100, 100], "The values differed across categories.", "Rule-Based Fallback"),
            ([100, 100], "The averages were identical.", "AI"),
            ([20, 100], "The averages were nearly equal.", "Rule-Based Fallback"),
        ]:
            with self.subTest(values=values, meaning=meaning):
                frame = pd.DataFrame({"Category": ["East", "West"], "Quantity": values})
                result = execute_comparative_analysis(frame, columns)
                response = self.response("This compares average quantity.", "Average quantity by category",
                                         "The comparison used average quantity.", meaning, "Review the group sizes.")
                explanation = extract_explanation_components(response, "comparative", columns, result)
                self.assertEqual(explanation["explanation_source"], source)

    def test_proportional_meaning_distinguishes_balanced_shares_from_a_majority(self):
        columns = ["Category", "Quantity"]
        for values, meaning, source in [
            ([49, 51], "The categories contributed nearly evenly.", "AI"),
            ([49, 51], "The quantities are nearly equal.", "AI"),
            ([49, 51], "The bulk of the total is concentrated in one category.", "Rule-Based Fallback"),
            ([10, 90], "The total is evenly distributed.", "Rule-Based Fallback"),
            ([10, 90], "The largest category accounts for the majority of the total.", "AI"),
        ]:
            with self.subTest(values=values, meaning=meaning):
                frame = pd.DataFrame({"Category": ["East", "West"], "Quantity": values})
                result, error = execute_stacked_proportional_bar(frame, columns)
                self.assertIsNone(error)
                response = self.response("This shows the share of total quantity.", "Category contributions",
                                         "Each category has a share of the total.", meaning, "Review the quantities.")
                explanation = extract_explanation_components(response, "proportion", columns, result)
                self.assertEqual(explanation["explanation_source"], source)
    def test_monthly_evidence_rejects_a_daily_totals_claim(self):
        data = pd.DataFrame({"Date": ["2024-01-01", "2024-01-02", "2024-02-01"], "Sales": [10, 20, 5]})
        stats = execute_comparative_analysis(data, ["Date", "Sales"], {'["Date","Sales"]': "monthly"})
        for interval, expected_source in [("Monthly", "AI"), ("Daily", "Rule-Based Fallback")]:
            with self.subTest(interval=interval):
                response = self.response("Sales fell from the first period to the last.", "Sales fell",
                                         f"{interval} totals fell from 30 to 5.",
                                         "Compare the first and last values.", "Review the periods.")
                result = extract_explanation_components(response, "comparative", ["Date", "Sales"], stats)
                self.assertEqual(result["explanation_source"], expected_source)

    def test_invented_claims_are_rejected_even_with_valid_ids(self):
        data = pd.DataFrame({"Region": ["East", "East", "West", None]})
        result = execute_descriptive_analysis(data, ["Region"])
        responses = [
            "SUMMARY: North was the most frequent region at 99%.",
            json.dumps({"summary_ids": ["1.1"], "finding_ids": ["1.1"], "summary": "North at 99%"}),
            json.dumps({"summary_ids": ["1.1"], "finding_ids": ["1.9"]}),
            json.dumps({"summary_ids": ["1.1"], "finding_ids": ["1.1", "1.1"]}),
        ]
        for response in responses:
            with self.subTest(response=response):
                explanation = extract_explanation_components(response, "descriptive", ["Region"], result)
                self.assertEqual(explanation["explanation_source"], "Rule-Based Fallback")
                self.assertIn('"East" appeared in 2 records, or 66.7%', explanation["insights"][0]["takeaway"])
                self.assertNotIn("North", str(explanation))

    def test_trend_evidence_uses_endpoints_and_zero_baseline(self):
        data = pd.DataFrame({"Order Date": ["2024-01-03", "2024-01-01", "2024-01-02"],
                             "Sales": [-5, 0, 9]})
        columns = ["Order Date", "Sales"]
        result = execute_comparative_analysis(data, columns)
        evidence = prepare_explanation_evidence("comparative", columns, result)
        self.assertEqual(evidence[0]["analysis"], "trend")
        text = evidence[0]["findings"][0]["takeaway"]
        self.assertIn("from 0 to -5", text)
        self.assertIn("starting value was zero", text)
        self.assertNotIn("null%", text)
        self.assertIn("reached 9", evidence[0]["findings"][1]["takeaway"])

    def test_correlations_use_backend_direction_and_strength(self):
        for y, metric, classification in [
            ([1, 2, 3, 4, 5], "r = 1", "strong positive"),
            ([5, 4, 3, 2, 1], "r = -1", "strong negative"),
            ([2, 4, 3, 1, 5], "r = 0.3", "weak positive"),
        ]:
            with self.subTest(y=y):
                frame = pd.DataFrame({"X": [1, 2, 3, 4, 5], "Y": y})
                result = execute_relationship_analysis(frame, ["X", "Y"])
                insight = prepare_explanation_evidence("relationship", ["X", "Y"], result)[0]["findings"][0]
                self.assertEqual(insight["highlight_metric"], metric)
                self.assertIn(classification, insight["title"])
                self.assertIn("does not establish cause and effect", insight["what_it_means"])

    def test_zero_linear_correlation_does_not_rule_out_a_curved_pattern(self):
        frame = pd.DataFrame({"X": [-2, -1, 0, 1, 2], "Y": [4, 1, 0, 1, 4]})
        result = execute_relationship_analysis(frame, ["X", "Y"])
        insight = prepare_explanation_evidence("relationship", ["X", "Y"], result)[0]["findings"][0]
        self.assertEqual(insight["highlight_metric"], "r = 0")
        self.assertIn("Other patterns may still exist", insight["what_it_means"])

    def test_constant_and_missing_pairs_are_not_reported_as_zero_correlation(self):
        for frame in [
            pd.DataFrame({"X": [2, 2, 2], "Y": [1, 2, 3]}),
            pd.DataFrame({"X": [2, None, None], "Y": [1, 2, 3]}),
        ]:
            result = execute_relationship_analysis(frame, ["X", "Y"])
            insight = prepare_explanation_evidence("relationship", ["X", "Y"], result)[0]["findings"][0]
            self.assertEqual(insight["highlight_metric"], "Unavailable")
            self.assertIn("at least two valid pairs", insight["takeaway"])

    def test_outlier_evidence_uses_nested_results_and_excludes_missing_values(self):
        frame = pd.DataFrame({"Score": [-4, -1, 0, 2, 39, None]})
        result = execute_outlier_analysis(frame, ["Score"])
        prompt = build_ai_explanation_prompt("outlier", ["Score"], result)
        self.assertIn('"outlier_count":1', prompt)
        self.assertIn('"outlier_pct":20.0', prompt)
        self.assertNotIn("middle value", prompt)

    def test_distribution_evidence_uses_middle_range_and_outlier_count(self):
        frame = pd.DataFrame({"Score": [-4, -1, 0, 2, 39, None]})
        result = execute_distribution_analysis(frame, ["Score"])
        evidence = prepare_explanation_evidence("distribution", ["Score"], result)
        findings = evidence[0]["findings"]
        self.assertIn("middle value for Score was 0", findings[0]["takeaway"])
        self.assertIn("from -1 to 2", findings[1]["takeaway"])
        self.assertEqual(findings[2]["highlight_metric"], "1")
        self.assertNotIn("distributions", str(evidence))

    def test_goal_selection_uses_only_its_own_columns_and_covers_all_goals(self):
        frame = pd.DataFrame({"Score": [-4, -1, 0, 2, 39], "Region": ["East", "East", "East", "West", "West"]})
        goals = [
            {"analysis_type": "desc_numeric", "label": "Score spread", "columns": ["Score"]},
            {"analysis_type": "desc_freq", "label": "Region mix", "columns": ["Region"]},
        ]
        result = {"goal_results": execute_multi_goal_analysis(frame, goals)}
        selection = '{"summary": {"text": "The most common Region was \\"East\\".", "evidence_ids": ["2.1"]}, "insights": [{"title": "East appears most often", "text": "The most common Region was \\"East\\".", "meaning": "This tells you which region appears most often.", "evidence_ids": ["2.1"]}, {"title": "Score values cluster near the middle", "text": "The median Score was 0.", "meaning": "Use it as a reference point for this column.", "evidence_ids": ["1.1"]}], "next_step": {"text": "Compare the other categories.", "evidence_ids": ["2.1"]}}'
        explanation = extract_explanation_components(selection, "distribution", list(frame.columns), result)
        self.assertEqual(explanation["explanation_source"], "AI")
        self.assertIn("East", explanation["summary"])
        self.assertEqual([item["highlight_sub"] for item in explanation["insights"]], ["Region", "Score"])
        self.assertEqual(explanation["insights"][1]["takeaway"], "The median Score was 0.")

        incomplete = '{"summary": {"text": "The Score median was 0.", "evidence_ids": ["1.1"]}, "insights": [{"title": "Score values cluster near the middle", "text": "The median Score was 0.", "meaning": "Use it as a reference point for this column.", "evidence_ids": ["1.1"]}], "next_step": {"text": "Review the spread.", "evidence_ids": ["1.1"]}}'
        explanation = extract_explanation_components(incomplete, "distribution", list(frame.columns), result)
        self.assertEqual(explanation["explanation_source"], "Rule-Based Fallback")
        self.assertEqual(len(explanation["insights"]), 2)

    def test_all_missing_values_produce_an_insufficient_data_message(self):
        frame = pd.DataFrame({"Region": [None, None]})
        result = execute_descriptive_analysis(frame, ["Region"])
        explanation = extract_explanation_components(None, "descriptive", ["Region"], result)
        self.assertEqual(explanation["insights"][0]["stage_label"], "INSUFFICIENT DATA")
        self.assertNotIn("0%", str(explanation))

    def test_natural_frequency_wording_and_rounding_are_kept(self):
        frame = pd.DataFrame({"Region": ["East", "East", "West", None]})
        result = execute_descriptive_analysis(frame, ["Region"])
        for wording in ('"East" appeared in 2 records, about 67% of the records with a region.',
                        'About 66.7% of the valid entries were "East".'):
            with self.subTest(wording=wording):
                text = self.response("One region appears more often.", "The mix of regions", wording,
                                     "This helps you see which region is best represented in the sample.",
                                     "Compare the counts for the remaining regions.")
                explanation = extract_explanation_components(text, "descriptive", ["Region"], result)
                self.assertEqual(explanation["explanation_source"], "AI")
                self.assertEqual(explanation["insights"][0]["takeaway"], wording)
                self.assertEqual(explanation["summary"], "One region appears more often.")

    def test_valid_references_do_not_excuse_wrong_numbers_categories_or_conclusions(self):
        frame = pd.DataFrame({"Region": ["East", "East", "West", None]})
        result = execute_descriptive_analysis(frame, ["Region"])
        for wording in ('"East" made up 99% of the records.', '"North" appeared in 2 records.',
                        '"West" was the most common region.', 'North was the most frequent region.',
                        '"East" appeared in 3 records.', 'Advertising caused the higher count.'):
            with self.subTest(wording=wording):
                text = self.response("One region appears more often.", "The mix of regions", wording,
                                     "This describes the sample.", "Review the other regions.")
                explanation = extract_explanation_components(text, "descriptive", ["Region"], result)
                self.assertEqual(explanation["explanation_source"], "Rule-Based Fallback")

    def test_wrong_trend_and_correlation_interpretations_are_rejected(self):
        trend = pd.DataFrame({"Date": ["2024-01-01", "2024-01-02"], "Sales": [10, 5]})
        result = execute_comparative_analysis(trend, ["Date", "Sales"])
        for wording in ("Sales increased by 50%.", "Sales fell from 5 to 10.", "Sales fell steadily."):
            response = self.response("Sales changed.", "Sales across dates", wording,
                                     "This compares the endpoints.", "Review the intervening periods.")
            self.assertEqual(extract_explanation_components(response, "comparative", ["Date", "Sales"], result)
                             ["explanation_source"], "Rule-Based Fallback")
        response = self.response("Sales ended lower.", "Sales across dates", "Sales fell by 50%.",
                                 "This compares the endpoints.", "Review the dates.")
        self.assertEqual(extract_explanation_components(response, "comparative", ["Date", "Sales"], result)
                         ["explanation_source"], "AI")

        frame = pd.DataFrame({"X": [-2, -1, 0, 1, 2], "Y": [4, 1, 0, 1, 4]})
        result = execute_relationship_analysis(frame, ["X", "Y"])
        for wording in ("There was no relationship.", "X and Y were independent.", "The correlation was strong."):
            response = self.response("The straight-line pattern was weak.", "The pattern between X and Y",
                                     wording, "Look for curves in the scatter plot.", "Inspect the point pattern.")
            self.assertEqual(extract_explanation_components(response, "relationship", ["X", "Y"], result)
                             ["explanation_source"], "Rule-Based Fallback")
        response = self.response("X and Y showed little straight-line association.", "The straight-line pattern",
                                 "The correlation was 0.", "A curved pattern can still be present.",
                                 "Check the scatter plot for a curve.")
        self.assertEqual(extract_explanation_components(response, "relationship", ["X", "Y"], result)
                         ["explanation_source"], "AI")

    def test_distribution_and_outlier_prose_uses_the_right_metric_fields(self):
        frame = pd.DataFrame({"Score": [-4, -1, 0, 2, 39, None]})
        cases = [
            ("distribution", execute_distribution_analysis(frame, ["Score"]),
             "The median was 0. The middle values ran from -1 to 2.",
             "The average was 0."),
            ("outlier", execute_outlier_analysis(frame, ["Score"]),
             "The analysis flagged 1 outlier, or 20% of the valid values.",
             "The analysis flagged 20 outliers."),
            ("descriptive", execute_descriptive_analysis(frame, ["Score"]),
             "The average was 7.2.", "The median was 7.2."),
        ]
        for kind, result, valid, invalid in cases:
            for wording, source in [(valid, "AI"), (invalid, "Rule-Based Fallback")]:
                with self.subTest(kind=kind, wording=wording):
                    response = self.response("Review the Score values.", "A closer look at Score", wording,
                                             "This gives you a reference for checking the Score column.",
                                             "Compare the values in the chart.")
                    self.assertEqual(extract_explanation_components(response, kind, ["Score"], result)
                                     ["explanation_source"], source)

    def test_peak_and_minimum_are_checked_separately_from_net_change(self):
        data = pd.DataFrame({"Date": ["2023-01-01", "2023-02-06", "2023-07-22", "2023-12-31"],
                             "Sales": [177.42, 4500.68, 101.5, 177.68]})
        stats = execute_comparative_analysis(data, ["Date", "Sales"])
        valid = "Sales peaked at 4,500.68 on 2023-02-06, while the minimum dropped to 101.5 on 2023-07-22."
        for text, source in [
            (valid, "AI"),
            ('Sales rose from 177.42 on "2023-01-01" to 177.68 on "2023-12-31", reaching a peak of '
             '4500.68 on "2023-02-06" and a low of 101.5 on "2023-07-22".', "AI"),
            ("Sales reached a peak of 0.1%.", "Rule-Based Fallback"),
            (valid.replace("101.5", "177.68"), "Rule-Based Fallback"),
            (valid.replace("2023-07-22", "2023-12-31"), "Rule-Based Fallback"),
            ("Overall Sales dropped from 177.42 to 177.68.", "Rule-Based Fallback"),
        ]:
            with self.subTest(text=text):
                response = self.response("Sales finished higher.", "The year in Sales", text,
                                         "Compare the endpoints separately from the extremes.", "Review the daily totals.")
                self.assertEqual(extract_explanation_components(response, "comparative", ["Date", "Sales"], stats)
                                 ["explanation_source"], source)

    def test_next_step_can_reference_other_real_columns_without_asserting_new_results(self):
        data = pd.DataFrame({"Region": ["East", "East", "West"]})
        stats = execute_descriptive_analysis(data, ["Region"])
        response = json.loads(self.response("East was most frequent.", "The mix of regions",
                              '"East" appeared in 2 records.', "This describes the sample.", "Review the records."))
        for columns, method, text, source in [
            (["Item", "Sales"], "comparison", 'Compare "Sales" by "Item".', "AI"),
            (["Item", "Profit"], "comparison", 'Compare "Profit" by "Item".', "Rule-Based Fallback"),
            (["Item", "Region"], "correlation", 'Check correlation between "Item" and "Region".', "Rule-Based Fallback"),
            (["Item", "Sales"], "comparison", 'Compare "Sales" by "Item" because Sales was 900.', "Rule-Based Fallback"),
        ]:
            with self.subTest(text=text):
                response["next_step"] = {"text": text, "evidence_ids": ["1.1"], "analysis_type": method, "columns": columns}
                result = extract_explanation_components(json.dumps(response), "descriptive", ["Region"], stats,
                                                         column_roles={"Item": "category", "Sales": "numeric", "Region": "category"})
                self.assertEqual(result["explanation_source"], "AI")
                self.assertEqual(result["summary"], response["summary"]["text"])
                self.assertEqual(result["insights"][0]["takeaway"], response["insights"][0]["text"])
                self.assertEqual(result["recommended_action_source"], source)
                if source == "AI":
                    self.assertEqual(result["recommended_action"], text)
                else:
                    self.assertNotEqual(result["recommended_action"], text)

        del response["next_step"]
        result = extract_explanation_components(json.dumps(response), "descriptive", ["Region"], stats)
        self.assertEqual(result["explanation_source"], "AI")
        self.assertEqual(result["recommended_action_source"], "Rule-Based Fallback")

        response["insights"][0]["text"] = '"East" appeared in 900 records.'
        result = extract_explanation_components(json.dumps(response), "descriptive", ["Region"], stats)
        self.assertEqual(result["explanation_source"], "Rule-Based Fallback")

    def test_multi_goal_summary_checks_each_clause_against_its_own_goal(self):
        data = pd.DataFrame({"Region": ["East", "East", "West"], "Sales": [2, 4, 6]})
        goals = [
            {"label": "Region mix", "columns": ["Region"], "analysis_type": "desc_freq"},
            {"label": "Sales distribution", "columns": ["Sales"], "analysis_type": "desc_numeric"},
        ]
        stats = {"goal_results": execute_multi_goal_analysis(data, goals)}
        response = json.loads(self.response("Summary", "Region mix", '"East" appeared in 2 records.',
                                            "This describes the region mix.", "Review the other regions."))
        response["insights"].append({"title": "Sales midpoint", "text": "The median Sales was 4.",
                                     "meaning": "Use it as a reference point.", "evidence_ids": ["2.1"]})
        for sentence, source in [
            ('"East" appeared in 2 records while the median Sales was 4.', "AI"),
            ('"East" appeared in 4 records while the median Sales was 4.', "Rule-Based Fallback"),
        ]:
            response["summary"] = {"text": sentence, "evidence_ids": ["1.1", "2.1"]}
            self.assertEqual(extract_explanation_components(json.dumps(response), "descriptive", list(data.columns), stats)
                             ["explanation_source"], source)

    @staticmethod
    def response(summary, title, text, meaning, next_step):
        return json.dumps({
            "summary": {"text": summary, "evidence_ids": ["1.1"]},
            "insights": [{"title": title, "text": text, "meaning": meaning, "evidence_ids": ["1.1"]}],
            "next_step": {"text": next_step, "evidence_ids": ["1.1"]},
        })
