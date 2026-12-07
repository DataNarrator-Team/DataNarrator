"""Check explanations against small datasets with known results."""

import json
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.ai_service import (
    _display_explanation_columns,
    build_ai_explanation_prompt,
    extract_explanation_components,
    prepare_explanation_evidence,
)
from services.explanation_validation import _check_section, _interpretation_supported, _next_step_problem, _number_matches, _numbers_supported, format_verified_text
from services.visualization_service import execute_stacked_proportional_bar
from services.analysis_service import (
    execute_comparative_analysis,
    execute_descriptive_analysis,
    execute_distribution_analysis,
    execute_multi_goal_analysis,
    execute_outlier_analysis,
    execute_relationship_analysis,
    prepare_analysis_data,
)


class TestExplanationAccuracy(unittest.TestCase):
    def test_storyboard_puts_verified_peak_ahead_of_unequal_endpoint_percentage(self):
        frame = pd.DataFrame({
            "Date": pd.to_datetime(["2025-01-02", "2025-01-08", "2025-01-09", "2025-01-15", "2025-01-16"]),
            "Sales": [10, 25, 35, 15, 5],
        })
        columns = ["Date", "Sales"]
        result = execute_comparative_analysis(frame, columns, {'["Date","Sales"]': "weekly"})
        evidence = prepare_explanation_evidence("comparative", columns, result)
        self.assertIn("not be directly comparable", evidence[0]["facts"][0]["coverage_note"])
        self.assertEqual(result["temporal_trend"]["pct_change"], 100)
        response = {
            "summary": {"text": "Weekly Sales ended higher than they started.", "evidence_ids": ["1.1"]},
            "insights": [{"title": "Sales ended higher", "text": "Sales rose by 100%.",
                          "meaning": "This compares the first and last weeks.", "evidence_ids": ["1.1"],
                          "indicator": "PEAK VALUE"}],
            "next_step": {"text": "Plot Sales to see where most values sit.", "evidence_ids": ["1.1"],
                          "columns": ["Sales"], "analysis_type": "desc_numeric"},
        }
        for raw in (json.dumps(response), None):
            with self.subTest(source="AI" if raw else "fallback"):
                story = extract_explanation_components(
                    raw, evidence=evidence, column_roles={"Sales": "numeric", "Date": "datetime"},
                    require_supported_next_step=True,
                )
                card = story["insights"][0]
                self.assertEqual(card["stage_label"], "PEAK VALUE")
                self.assertEqual(card["highlight_metric"], "60")
                self.assertNotIn("100%", card["takeaway"])
                self.assertIn("different numbers of recorded days", card["what_it_means"])
                self.assertEqual(card["takeaway_source"], "Rule-Based Fallback")
                self.assertEqual(story["recommended_action_source"], "AI" if raw else "Rule-Based Fallback")

    def test_relationship_display_simplifies_prose_without_changing_numbers_or_source(self):
        story = {
            "summary": "Delivery days and ratings had a negligible negative correlation of -0.08.",
            "recommended_action": "",
            "insights": [{"what_it_means": "Higher delivery days values did not reliably go with lower ratings."}],
            "explanation_source": "AI",
        }
        evidence = [{"analysis": "relationship", "columns": ["delivery_days", "ratings"], "facts": []}]
        displayed = _display_explanation_columns(story, evidence)
        self.assertIn("correlation of -0.08, close to zero", displayed["summary"])
        self.assertIn("Longer delivery times", displayed["insights"][0]["what_it_means"])
        self.assertEqual(displayed["explanation_source"], "AI")

    def test_recorded_days_and_comparison_gap_keep_their_verified_units(self):
        trend = {"kind": "trend", "metrics": {"start_recorded_days": 1, "end_recorded_days": 4}}
        self.assertTrue(_numbers_supported("The first period recorded 1 day while the last period recorded 4 days.", [trend], ["Date", "Sales"]))
        self.assertFalse(_numbers_supported("The first period recorded 4 days.", [trend], ["Date", "Sales"]))
        self.assertFalse(_numbers_supported("There were 4 records.", [trend], ["Date", "Sales"]))
        comparison = {"kind": "comparison", "metrics": {"gap_value": 28.75, "top_value": 161.25, "bottom_value": 132.5}}
        self.assertTrue(_numbers_supported("The gap between the highest and lowest branch average was 28.75 per record.", [comparison], ["Branch", "Sales"]))
        self.assertFalse(_numbers_supported("The gap between the highest and lowest branch average was 161.25 per record.", [comparison], ["Branch", "Sales"]))

    def test_beginner_language_keeps_numbers_and_rejects_unsupported_followups(self):
        columns = ["Wait"]
        stats = execute_descriptive_analysis(pd.DataFrame({"Wait": [1, 2, 3]}), columns)
        evidence = prepare_explanation_evidence("descriptive", columns, stats)
        response = {
            "summary": {"text": "The median Wait was 2.", "evidence_ids": ["1.1"]},
            "insights": [{"title": "The middle Wait value", "text": "The median Wait was 2.",
                          "meaning": "Use that middle value as a reference for comparing Wait readings.",
                          "evidence_ids": ["1.1"]}],
            "next_step": {"text": "Plot the distribution of Wait to see where most values sit.",
                          "evidence_ids": ["1.1"], "columns": columns, "analysis_type": "desc_numeric"},
        }

        def explain():
            return extract_explanation_components(
                json.dumps(response), evidence=evidence, column_roles={"Wait": "numeric"},
                require_supported_next_step=True,
            )

        self.assertEqual(explain()["explanation_source"], "Mixed")
        self.assertEqual(explain()["insights"][0]["takeaway_source"], "AI")
        self.assertEqual(explain()["recommended_action_source"], "AI")
        response["next_step"]["analysis_type"] = "comparison"
        self.assertEqual(explain()["recommended_action_source"], "Rule-Based Fallback")
        self.assertEqual(explain()["insights"][0]["takeaway_source"], "AI")
        response["next_step"].update(columns=["Wait", "Removed"], analysis_type="correlation")
        self.assertEqual(explain()["recommended_action_source"], "Rule-Based Fallback")
        for unsupported in (
            "The average and median match, showing a balanced center.",
            "A few higher entries pull the average above the median.",
        ):
            response["insights"][0]["meaning"] = unsupported
            self.assertEqual(explain()["insights"][0]["meaning_source"], "Rule-Based Fallback")

    def test_verified_group_counts_use_the_grouping_term(self):
        for name, plural in (("Branch", "branches"), ("Delivery Zone", "delivery zones"), ("Facility", "facilities")):
            fact = {"kind": "comparison", "grouping": name, "metrics": {"category_count": 4, "top_value": 3}}
            for noun in ("categories", plural):
                with self.subTest(noun=noun):
                    self.assertTrue(_check_section({"text": f"Compared 4 {noun}.", "evidence_ids": ["1.1"]}, ["text"],
                                                   {"1.1": (1, [name, "Sales"], fact)}))
                    self.assertFalse(_check_section({"text": f"Compared 3 {noun}.", "evidence_ids": ["1.1"]}, ["text"],
                                                    {"1.1": (1, [name, "Sales"], fact)}))

    def test_summary_keeps_independent_goals_in_scope(self):
        refs = {
            "1.1": (1, ["Branch", "Sales"], {"kind": "comparison", "grouping": "Branch", "metrics": {"category_count": 4}}),
            "2.1": (2, ["Score"], {"kind": "descriptive", "metrics": {"median": 7}}),
        }
        text = "Sales were compared across 4 branches, while the Score median was 7."
        self.assertTrue(_check_section({"text": text, "evidence_ids": ["1.1", "2.1"]}, ["text"], refs))
        self.assertFalse(_check_section({"text": text, "evidence_ids": ["1.1"]}, ["text"], refs))

    def test_trend_fluctuations_are_distinct_from_continuous_movement(self):
        for values in ([5, 8, 5], [5, 5, 5], [5, 6, 8]):
            frame = pd.DataFrame({"Date": pd.date_range("2025-01-01", periods=3), "Sales": values})
            stats = execute_comparative_analysis(frame, list(frame))
            fact = prepare_explanation_evidence("comparative", list(frame), stats)[0]["facts"][0]
            self.assertEqual(_interpretation_supported("Sales fluctuated throughout the recorded periods.", [fact]), values == [5, 8, 5])
            self.assertFalse(_interpretation_supported("Sales increased continuously throughout the period.", [fact]))
            self.assertFalse(_interpretation_supported("Sales decreased continuously throughout the period.", [fact]))
            self.assertEqual(_interpretation_supported("Sales showed no variation.", [fact]), values == [5, 5, 5])
            fallback = extract_explanation_components(None, "comparative", list(frame), stats)
            self.assertEqual("same value in every recorded period" in fallback["summary"], values == [5, 5, 5])

    def test_next_steps_use_cited_results_in_both_response_formats(self):
        reference = {"1.1": (1, ["Score"], {"kind": "outlier", "metrics": {"outlier_count": 0}})}
        for extras in ({}, {"columns": ["Score"], "analysis_type": "inspect"}):
            for text, valid in (
                ("Buy new office chairs.", False),
                ("Review the flagged Score values.", False),
                ("Collect another set of scores to see whether the observed range repeats.", True),
                ("Collect Score data because office chairs cause higher scores.", False),
            ):
                self.assertEqual(_next_step_problem({"text": text, "evidence_ids": ["1.1"], **extras},
                                                    reference, {"Score": "numeric"}) is None, valid)

    def test_contextual_fallback_for_constant_values_and_outlier_actions(self):
        for values, flagged in (([5] * 12, 0), ([5] * 12 + [60, 80], 2)):
            frame = pd.DataFrame({"Score": values})
            for kind, run in (("descriptive", execute_descriptive_analysis), ("outlier", execute_outlier_analysis)):
                story = extract_explanation_components(None, kind, ["Score"], run(frame, ["Score"]))
                self.assertEqual(story["explanation_source"], "Rule-Based Fallback")
                self.assertTrue(story["insights"][0]["what_it_means"])
                if kind == "descriptive":
                    self.assertEqual("showed the same number" in story["summary"], flagged == 0)
                else:
                    self.assertEqual("flagged" in story["recommended_action"], flagged > 0)

    def test_no_iqr_flags_cannot_establish_consistent_measurements(self):
        claim = "The absence of extreme values shows consistent measurement error."
        for values in (list(range(0, 100, 10)), [0.99, 1, 1, 1.01], [7] * 4, [1, 2, 3, 4, 100]):
            with self.subTest(values=values):
                frame = pd.DataFrame({"Measure": values})
                stats = execute_distribution_analysis(frame, ["Measure"])
                evidence = prepare_explanation_evidence("distribution", ["Measure"], stats)
                raw = self.response("Review the Measure values.", "Measure spread",
                                    "This describes the recorded Measure values.", claim, "Review the Measure values in the source records.")
                story = extract_explanation_components(raw, evidence=evidence)
                self.assertEqual(story["explanation_source"], "Mixed")
                self.assertEqual(story["insights"][0]["takeaway_source"], "AI")
                self.assertEqual(story["insights"][0]["meaning_source"], "Rule-Based Fallback")
        for values, statement in (([7] * 4, "The recorded values remained stable at 7."),
                                  ([0.99, 1, 1.01, 1.01], "Values were consistently between 0.99 and 1.01.")):
            stats = execute_distribution_analysis(pd.DataFrame({"Measure": values}), ["Measure"])
            evidence = prepare_explanation_evidence("distribution", ["Measure"], stats)
            raw = self.response("Review the Measure values.", "Measure spread",
                                "This describes the recorded Measure values.", statement, "Review the Measure values in the source records.")
            self.assertEqual(extract_explanation_components(raw, evidence=evidence)["explanation_source"], "AI")

    def test_fallback_describes_recorded_pattern_separately_from_endpoints(self):
        columns = ["order_date", "total_spend", "branch", "customer_rating", "delivery_days"]
        frame = pd.DataFrame({
            "order_date": ["2025-01-01", "2025-01-08", "2025-01-15", "2025-01-22"],
            "total_spend": [10, 22, 12, 6], "branch": ["East", "East", "West", "West"],
            "customer_rating": [5, 3, 4, 2], "delivery_days": [2, 5, 3, 6],
        })
        goals = [
            {"label": "Spending over time", "columns": columns[:2], "analysis_type": "trend"},
            {"label": "Spending across branches", "columns": ["branch", "total_spend"], "analysis_type": "comparison"},
            {"label": "Delivery and ratings", "columns": columns[3:], "analysis_type": "correlation"},
        ]
        for count in (1, 2, 3):
            with self.subTest(count=count):
                stats = {"goal_results": execute_multi_goal_analysis(
                    frame, goals[:count], {'["order_date","total_spend"]': "weekly"},
                )}
                evidence = prepare_explanation_evidence("comparative", columns, stats)
                evidence[0]["filled_columns"] = ["total_spend"]
                story = extract_explanation_components(None, evidence=evidence)
                self.assertTrue(evidence[0]["facts"][0]["moves_both_ways"])
                self.assertIn("went up and down", story["summary"])
                self.assertIn("lower than in the first recorded period", story["summary"])
                self.assertIn("Plot total spending", story["recommended_action"])
                self.assertNotIn("filled", story["recommended_action"])
                self.assertEqual(len({card["goal_id"] for card in story["insights"]}), count)
                self.assertEqual('"East" had the highest' in story["summary"], count >= 2)
                self.assertEqual("delivery days" in story["summary"].lower(), count == 3)
        monotonic = execute_comparative_analysis(frame.assign(total_spend=[22, 12, 10, 6]), columns[:2])
        story = extract_explanation_components(None, "comparative", columns[:2], monotonic)
        self.assertNotIn("went up and down", story["summary"])
        self.assertIn("lower than in the first recorded period", story["summary"])

    def test_outside_investigation_and_readable_column_names_survive_mixed_fallback(self):
        columns = ["delivery_days", "customer_rating"]
        frame = pd.DataFrame({"delivery_days": [2, 3, 4], "customer_rating": [5, 4, 3]})
        stats = execute_relationship_analysis(frame, columns)
        evidence = prepare_explanation_evidence("relationship", columns, stats)
        response = json.loads(self.response(
            "The correlation between delivery_days and customer_rating was -1.",
            "Delivery days and ratings moved in opposite directions",
            "The correlation between delivery_days and customer_rating was -1.",
            "This describes the paired records.",
            "Collect product quality and customer service information to examine how ratings vary.",
        ))
        response["next_step"].update(columns=columns, analysis_type="inspect")
        roles = dict.fromkeys(columns, "numeric")
        for expected in ("AI", "Mixed"):
            story = extract_explanation_components(json.dumps(response), evidence=evidence, column_roles=roles)
            self.assertEqual(story["explanation_source"], expected)
            self.assertIn("delivery days", story["summary"].lower())
            self.assertIn("customer rating", story["summary"].lower())
            self.assertEqual(story["recommended_action"], response["next_step"]["text"])
            self.assertEqual(story["recommended_action_source"], "AI")
            response["summary"]["text"] = "The correlation was 0.9."

    def test_section_fallback_preserves_independent_sections_and_labels(self):
        columns = ["Sales"]
        stats = execute_descriptive_analysis(pd.DataFrame({"Sales": [2, 4, 6]}), columns)
        evidence = prepare_explanation_evidence("descriptive", columns, stats)
        raw = self.response("The median Sales was 4.", "Sales center", "The average Sales was 4.",
                            "This provides a reference for the values.", "Review the Sales records.")
        fallback = extract_explanation_components(None, evidence=evidence)
        for scenario, summary_ok, card_ok, step_ok, expected in (
            ("all valid", True, True, True, "AI"),
            ("summary only", False, True, True, "Mixed"),
            ("card only", True, False, True, "Mixed"),
            ("summary and next step", False, True, False, "Mixed"),
            ("all invalid", False, False, False, "Rule-Based Fallback"),
        ):
            with self.subTest(scenario=scenario):
                response = json.loads(raw)
                if not summary_ok:
                    response["summary"]["text"] = "The median Sales was 999."
                if not card_ok:
                    response["insights"][0]["text"] = "The average Sales was 999."
                if not step_ok:
                    response["next_step"]["text"] = "Review why the Sales average was 999."
                result = extract_explanation_components(json.dumps(response), evidence=evidence)
                self.assertEqual(result["explanation_source"], expected)
                self.assertEqual(result["summary_source"], "AI" if summary_ok else "Rule-Based Fallback")
                self.assertEqual(result["summary"], response["summary"]["text"] if summary_ok else fallback["summary"])
                self.assertEqual(result["insights"][0]["takeaway_source"], "AI" if card_ok else "Rule-Based Fallback")
                if card_ok:
                    self.assertEqual(result["insights"][0]["takeaway"], response["insights"][0]["text"])
                self.assertEqual(result["recommended_action_source"], "AI" if step_ok else "Rule-Based Fallback")
        for unusable in (None, "", "invalid JSON"):
            self.assertEqual(extract_explanation_components(unusable, evidence=evidence), fallback)

    def test_missing_or_malformed_sections_do_not_discard_valid_sections(self):
        columns = ["Sales"]
        stats = execute_descriptive_analysis(pd.DataFrame({"Sales": [2, 4, 6]}), columns)
        evidence = prepare_explanation_evidence("descriptive", columns, stats)
        raw = self.response("The median Sales was 4.", "Sales center", "The average Sales was 4.",
                            "This provides a reference for the values.", "Review the Sales records.")
        for field, invalid in (("summary", None), ("insights", None), ("insights", []), ("insights", "invalid")):
            with self.subTest(field=field, invalid=invalid):
                response = json.loads(raw)
                if invalid is None:
                    del response[field]
                else:
                    response[field] = invalid
                result = extract_explanation_components(json.dumps(response), evidence=evidence)
                self.assertEqual(result["explanation_source"], "Mixed")
                self.assertEqual(result["summary_source"], "AI" if field == "insights" else "Rule-Based Fallback")
                self.assertEqual(result["insights"][0]["takeaway_source"], "AI" if field == "summary" else "Rule-Based Fallback")

    def test_replacement_cannot_discard_a_later_valid_card(self):
        columns = ["Sales"]
        stats = execute_descriptive_analysis(pd.DataFrame({"Sales": [2, 4, 6]}), columns)
        evidence = prepare_explanation_evidence("descriptive", columns, stats)
        fallback = extract_explanation_components(None, evidence=evidence)
        response = json.loads(self.response("The median Sales was 999.", "Incorrect finding", "The average Sales was 999.",
                                            "This describes the average.", "Review the Sales records."))
        del response["next_step"]
        response["insights"].append({
            "title": fallback["insights"][0]["title"],
            "text": "The average Sales was 4.",
            "meaning": "This describes the average.",
            "evidence_ids": ["1.1"],
        })
        result = extract_explanation_components(json.dumps(response), evidence=evidence)
        self.assertEqual(result["explanation_source"], "Mixed")
        self.assertEqual([card["takeaway"] for card in result["insights"] if card["takeaway_source"] == "AI"],
                         ["The average Sales was 4."])

    def test_fact_tokens_and_partial_fallback_use_verified_monthly_evidence(self):
        frame = pd.DataFrame({"Date": ["2022-01-01", "2025-01-01"], "Sales": [100, 40]})
        columns = ["Date", "Sales"]
        result = execute_comparative_analysis(frame, columns, {'["Date","Sales"]': "monthly"})
        evidence = prepare_explanation_evidence("comparative", columns, result)
        raw = json.loads(self.response(
            "Overall monthly Sales fell by 60% from January 2022 to January 2025.",
            "Monthly sales ended lower",
            "From [[1.1.start_period]] to [[1.1.end_period]], monthly Sales fell by [[1.1.change_percent]], representing a reduction of [[1.1.change_amount]].",
            "The first and last monthly totals show how different the two periods were.",
            "Review the periods.",
        ))
        valid = extract_explanation_components(json.dumps(raw), evidence=evidence)
        self.assertEqual(valid["explanation_source"], "AI")
        self.assertIn("fell by 60%, representing a reduction of 60", valid["insights"][0]["takeaway"])
        self.assertIn("from January 2022 to January 2025", valid["summary"])

        for field, value, source_key in (
            ("meaning", "Spending consistently declined.", "meaning_source"),
            ("text", "Sales fell by 90%.", "takeaway_source"),
            ("text", "Sales rose by [[1.1.change_percent]].", "takeaway_source"),
            ("text", "Sales fell from February 2022 to January 2025.", "takeaway_source"),
            ("text", "Sales fell by [[1.2.change_percent]].", "takeaway_source"),
        ):
            with self.subTest(value=value):
                invalid = json.loads(json.dumps(raw))
                invalid["insights"][0][field] = value
                story = extract_explanation_components(json.dumps(invalid), evidence=evidence)
                self.assertEqual(story["explanation_source"], "Mixed")
                self.assertEqual(story["summary_source"], "AI")
                self.assertEqual(story["insights"][0][source_key], "Rule-Based Fallback")
                if field == "meaning":
                    self.assertEqual(story["insights"][0]["takeaway"], valid["insights"][0]["takeaway"])

    def test_negated_majority_is_checked_without_accepting_an_affirmative_majority(self):
        facts = [{"kind": "proportion", "metrics": {"top_share": 13.34}, "share_balance": "balanced"}]
        self.assertTrue(_interpretation_supported("No single category holds a majority share.", facts))
        self.assertFalse(_interpretation_supported("One category holds a majority share.", facts))
        facts[0]["share_balance"] = "majority"
        self.assertFalse(_interpretation_supported("No single category holds a majority share.", facts))

    def test_live_wording_and_optional_next_step_type(self):
        distribution = {"kind": "distribution", "metrics": {"q1": 2, "q3": 4}}
        self.assertTrue(_interpretation_supported(
            "The middle half of all measured quantity values sits between 2 and 4, yielding a middle half range of 2.", [distribution]
        ))
        self.assertFalse(_interpretation_supported("All measured quantity values sit inside the middle half.", [distribution]))
        correlation = {"kind": "correlation", "strength": "negligible", "direction": "neutral",
                       "metrics": {"correlation": 0.006}}
        self.assertTrue(_interpretation_supported("The values do not consistently align.", [correlation]))
        self.assertFalse(_interpretation_supported("The values consistently align.", [correlation]))
        roles = {"Quantity": "numeric", "Price": "numeric", "Unit Price": "numeric", "Item": "category"}
        refs = {"1.1": (0, ["Quantity", "Unit Price"], correlation)}
        step = {"text": "Evaluate whether Quantity and Unit Price have a similar relationship within each Item group.",
                "columns": ["Quantity", "Unit Price", "Item"], "evidence_ids": ["1.1"]}
        self.assertIsNone(_next_step_problem(step, refs, roles))
        future = "A future check comparing Quantity and Unit Price within each Item group would clarify whether the pattern differs."
        self.assertIsNone(_next_step_problem({**step, "text": future}, refs, roles))
        self.assertIsNone(_next_step_problem({**step, "analysis_type": "correlation"}, refs, roles))
        self.assertEqual(_next_step_problem({**step, "columns": ["Price"]}, refs, roles),
                         "the suggestion is unrelated to the cited finding")
        self.assertEqual(_next_step_problem({**step, "columns": ["Profit"]}, refs, roles),
                         "unknown, missing, or duplicate column")

    def test_suggested_next_step_accepts_external_grouping_without_causal_claims(self):
        fact = {"kind": "comparison", "column": "total_spend", "grouping": "branch",
                "categories": {"highest": "Riyadh", "lowest": "Makkah"},
                "metrics": {"top_value": 326.71, "bottom_value": 187.04}}
        refs = {"2.1": (1, ["branch", "total_spend"], fact)}
        roles = {"branch": "category", "product_category": "category", "total_spend": "numeric"}
        step = {"columns": list(roles), "evidence_ids": ["2.1"], "analysis_type": "comparison"}
        exploratory = ("Compare total spending across product categories within each branch "
                       "to see where the largest differences appear.")
        self.assertIsNone(_next_step_problem({**step, "text": exploratory}, refs, roles))
        self.assertIsNone(_next_step_problem({**step, "text": exploratory, "analysis_type": "nested comparison"}, refs, roles))
        original = "Compare total spending across product category within each branch to clarify what drives the gap between locations."
        self.assertEqual(_next_step_problem({**step, "text": original}, refs, roles), "unsupported interpretation")

    def test_retail_wording_keeps_average_scope_and_verified_direction(self):
        fact = {"kind": "comparison", "column": "Total Spent", "aggregation": "mean",
                "categories": {"highest": "Butchers", "lowest": "Milk Products"},
                "metrics": {"top_value": 138.68, "bottom_value": 119.52}}
        refs = {"1.1": (0, ["Category", "Total Spent"], fact)}
        for text, accepted in [
            ('Individual records logged under "Butchers" had higher average spending amounts than records under "Milk Products".', True),
            ('Individual records logged under "Milk Products" had higher average spending amounts than records under "Butchers".', False),
            ('Average spending was higher in Milk Products than in Butchers.', False),
            ('Individual records logged under "Butchers" had higher spending amounts than records under "Milk Products".', False),
        ]:
            with self.subTest(text=text):
                section = {"meaning": text, "evidence_ids": ["1.1"]}
                self.assertEqual(bool(_check_section(section, ["meaning"], refs)), accepted)

    def test_retail_cleaning_suggestion_and_percent_reference(self):
        facts = {"1.1": (0, ["Category", "Total Spent"], {
            "kind": "proportion", "metrics": {"top_share": 13.337530233196585}, "share_balance": "balanced",
        })}
        roles = {"Category": "category", "Total Spent": "numeric", "Transaction Date": "datetime"}
        step = {
            "text": "Check whether filling missing values in total spent altered the calculated monthly totals or category share distribution.",
            "columns": list(roles), "evidence_ids": ["1.1"], "analysis_type": "inspect",
        }
        self.assertIsNone(_next_step_problem(step, facts, roles))
        question = "Would a check of filled Total Spent values help explain the category shares?"
        self.assertIsNone(_next_step_problem({**step, "text": question}, facts, roles))
        self.assertEqual(_next_step_problem({**step, "columns": [*roles, "Profit"]}, facts, roles),
                         "unknown, missing, or duplicate column")
        self.assertEqual(_next_step_problem({**step, "text": "We found that missing values changed the share."}, facts, roles),
                         "the recommendation reports a completed investigation")
        from services.explanation_validation import _replace_fact_tokens
        self.assertEqual(_replace_fact_tokens("[[1.1.top_share]]%", ["1.1"], facts), "13.337530233196585%")

    def test_explicit_goal_context_and_fallback_cover_each_calculated_result(self):
        frame = pd.DataFrame({"Date": pd.date_range("2025-01-01", periods=4), "Item": ["A", "A", "B", "B"],
                              "Sales": [2, 4, 6, 10]})
        goals = [
            {"label": "Sales over time", "columns": ["Date", "Sales"], "analysis_type": "trend"},
            {"label": "Average Sales by Item", "columns": ["Item", "Sales"], "analysis_type": "comparison"},
            {"label": "Share by Item", "columns": ["Item", "Sales"], "analysis_type": "comparison",
             "visualization_type": "stacked_proportional_bar"},
        ]
        result = {"goal_results": execute_multi_goal_analysis(frame, goals)}
        evidence = prepare_explanation_evidence("comparative", list(frame), result)
        evidence[0]["selection"] = {"selected_analysis": "comparison", "selected_goals": [goal["label"] for goal in goals]}
        prompt = build_ai_explanation_prompt(evidence=evidence)
        self.assertIn('"selected_analysis":"comparison"', prompt)
        self.assertIn('"selected_goals":["Sales over time","Average Sales by Item","Share by Item"]', prompt)
        story = extract_explanation_components(None, evidence=evidence)
        self.assertEqual(len(story["insights"]), 3)
        self.assertIn("Sales", story["summary"])
        self.assertIn("share", story["summary"])

    def test_group_average_does_not_describe_individual_entries(self):
        fact = {"kind": "comparison", "column": "Sales", "aggregation": "mean", "metrics": {}}
        self.assertTrue(_interpretation_supported("Average sales per record were higher for Salad.", [fact]))
        self.assertFalse(_interpretation_supported(
            "Individual transaction entries for Salad involve larger amounts than for Cookie.", [fact]
        ))

    def test_fallback_separates_frequency_from_overall_price_and_avoids_generic_fill_advice(self):
        columns = ["Item", "Price"]
        frame = pd.DataFrame({"Item": ["Tea", "Tea", "Cake"], "Price": [4, 6, 12]})
        result = execute_descriptive_analysis(frame, columns)
        evidence = prepare_explanation_evidence("descriptive", columns, result)
        fallback = extract_explanation_components(None, evidence=evidence)
        self.assertEqual(fallback["explanation_source"], "Rule-Based Fallback")
        self.assertIn('"Tea" appeared most often', fallback["summary"])
        self.assertIn("Across records with a valid Price value, the middle value was 6.", fallback["summary"])
        self.assertIn("middle value as a reference", fallback["insights"][1]["what_it_means"])
        self.assertNotIn("were filled", fallback["recommended_action"])
        evidence[0]["filled_columns"] = ["Item"]
        fallback = extract_explanation_components(None, evidence=evidence)
        self.assertIn('category counts for "Item"', fallback["recommended_action"])
        self.assertNotIn("were filled", fallback["recommended_action"])
        prompt = build_ai_explanation_prompt(evidence=evidence)
        self.assertIn('"filled_columns":["Item"]', prompt)

    def test_live_wording_distinguishes_qualified_claims_from_unsupported_conclusions(self):
        distribution = {"kind": "distribution", "metrics": {"q1": 2, "q3": 4, "outlier_count": 0}}
        self.assertTrue(_interpretation_supported("Not all values fall within the middle half.", [distribution]))
        self.assertTrue(_interpretation_supported("The middle half of all entries sits within a central range.", [distribution]))
        self.assertTrue(_interpretation_supported("Across all valid records, the middle half falls in this range.", [distribution]))
        for claim in ("All values fall within the middle half.",
                      "Most values fall within the middle half.",
                      "The values are uniformly distributed within expected boundaries."):
            self.assertFalse(_interpretation_supported(claim, [distribution]), claim)

        correlation = {"kind": "correlation", "direction": "neutral", "strength": "negligible",
                       "metrics": {"correlation": 0.006}}
        self.assertTrue(_interpretation_supported(
            "Higher or lower values of one measure do not consistently correspond to higher or lower values of the other.",
            [correlation],
        ))
        self.assertFalse(_interpretation_supported("The measures move independently of each other.", [correlation]))
        self.assertFalse(_interpretation_supported(
            "The measures consistently correspond to one another.", [correlation],
        ))

        trend = {"kind": "trend", "time_interval": "daily", "change_magnitude": "stable",
                 "metrics": {"net_change": 0.1}}
        self.assertTrue(_interpretation_supported("The first and last totals were close.", [trend]))
        self.assertFalse(_interpretation_supported("Daily spending maintained a consistent baseline over time.", [trend]))

        frequency = {"kind": "frequency", "tied_for_top": True, "metrics": {}}
        self.assertTrue(_interpretation_supported("The two categories tied for the highest count.", [frequency]))
        self.assertTrue(_interpretation_supported("This reflects logging volume rather than product demand or inventory levels.", [frequency]))
        self.assertFalse(_interpretation_supported("Juice is the single most frequent category.", [frequency]))
        self.assertFalse(_interpretation_supported("High logging volume reflects product demand.", [frequency]))

    def test_frequency_share_can_name_all_observations_as_the_denominator(self):
        columns = ["Item"]
        frame = pd.DataFrame({"Item": ["Juice", "Juice", "Coffee", "Tea", "Cake"]})
        result = execute_descriptive_analysis(frame, columns)
        for text, source in (
            ('"Juice" appeared in 2 records, accounting for 40% of all observations.', "AI"),
            ('"Juice" appeared most often. It accounted for 2 records.', "AI"),
            ('"Juice" appeared in all observations.', "Mixed"),
            ('"Juice" accounted for 100% of all observations.', "Mixed"),
        ):
            with self.subTest(text=text):
                response = self.response('"Juice" appeared most often.', "Most frequent item", text,
                                         "The count shows how often this item was recorded.", "Review the items.")
                self.assertEqual(extract_explanation_components(response, "descriptive", columns, result)
                                 ["explanation_source"], source)

    def test_rank_checks_distinguish_runner_up_and_comparison_range(self):
        frequency = {"kind": "frequency", "metrics": {"top_share": 50},
                     "categories": {"most_frequent": "Juice", "runner_up": "Coffee"}}
        reference = {"1.1": (0, ["Item"], frequency)}
        for text, valid in (
            ('"Coffee" was the second most frequent entry.', True),
            ('"Juice" was the second most frequent entry.', False),
            ('Neither group held a majority of entries.', True),
            ('"Juice" held a majority of entries.', False),
        ):
            self.assertEqual(bool(_check_section({"text": text, "evidence_ids": ["1.1"]}, ["text"], reference)), valid)
        comparison = {"kind": "comparison", "aggregation": "mean", "metrics": {"gap_value": 11.59},
                      "categories": {"highest": "Salad", "lowest": "Cookie"}}
        text = '"Cookie" was lowest, with a gap of 11.59 between the highest and lowest items.'
        self.assertTrue(_check_section({"text": text, "evidence_ids": ["1.1"]}, ["text"],
                                       {"1.1": (0, ["Item", "Sales"], comparison)}))

    def test_display_formats_verified_numbers_without_changing_identifiers(self):
        text = '"Product 1200" accounted for 85.91427749544539%. The value on 2026-01-11 was 38400.0. A small share was 0.0000324%.'
        self.assertEqual(
            format_verified_text(text, [], []),
            '"Product 1200" accounted for 85.91%. The value on Jan 11, 2026 was 38,400. A small share was 0.000032%.',
        )
        self.assertTrue(_number_matches("85.91", 85.91427749544539, "top_share"))
        self.assertFalse(_number_matches("85.92", 85.91427749544539, "top_share"))
        self.assertFalse(_number_matches("0", 0.0000324, "top_share"))

    def test_verified_comparison_and_share_can_be_connected_in_a_summary(self):
        columns = ["Product", "Sales"]
        comparison = {"kind": "comparison", "grouping": "Product", "column": "Sales", "aggregation": "mean",
                      "categories": {"highest": "Laptop"}, "metrics": {"top_value": 22400}}
        share = {"kind": "proportion", "grouping": "Product", "column": "Sales", "aggregation": "sum",
                 "categories": {"largest_contributor": "Laptop"}, "metrics": {"top_share": 85.91427749544539},
                 "share_balance": "majority"}
        refs = {"1.1": (0, columns, comparison), "2.1": (1, columns, share)}
        summary = {"text": "Laptop accounts for the majority of total sales and leads in average sales per record.",
                   "evidence_ids": list(refs)}
        self.assertEqual(_check_section(summary, ["text"], refs), {0, 1})
        self.assertTrue(_interpretation_supported("Laptop held most of the total rather than being evenly distributed.", [share], columns))
        self.assertFalse(_interpretation_supported("Sales were evenly distributed.", [share], columns))
        self.assertTrue(_interpretation_supported('"Laptop" had the highest average among all products.', [comparison], columns))
        self.assertFalse(_interpretation_supported('"Laptop" had the highest average across all customers.', [comparison], columns))

    def test_dirty_numeric_input_keeps_a_numeric_dtype_when_no_number_words_match(self):
        frame = pd.DataFrame({"Total Spent": [str(number) for number in range(10, 30)] + ["??"]})
        prepared = prepare_analysis_data(frame, ["Total Spent"])
        self.assertTrue(pd.api.types.is_numeric_dtype(prepared["Total Spent"]))
        self.assertEqual(prepared["Total Spent"].iloc[0], 10)
        self.assertTrue(pd.isna(prepared["Total Spent"].iloc[-1]))

    def test_grouped_trend_rejects_a_broad_growth_claim_and_uses_the_peak(self):
        frame = pd.DataFrame({"Date": ["2024-01-01", "2024-01-08", "2024-01-15"], "Sales": [2, 40, 10]})
        columns = ["Date", "Sales"]
        stats = execute_comparative_analysis(frame, columns, {'["Date","Sales"]': "weekly"})
        response = self.response(
            "Weekly Sales increased overall.", "Weekly Sales increased overall",
            "Weekly Sales increased overall.", "Tracking totals helps highlight fluctuations.", "Review the periods."
        )
        story = extract_explanation_components(response, "comparative", columns, stats)
        self.assertEqual(story["explanation_source"], "Mixed")
        self.assertEqual(story["insights"][0]["stage_label"], "PEAK VALUE")
        self.assertEqual(story["insights"][0]["highlight_metric"], "40")

    def test_ai_cards_use_python_indicators_across_all_five_analysis_types(self):
        frame = pd.DataFrame({
            "Item": ["East", "East", "West", "West", "West"],
            "Sales": [1, 2, 3, 4, 39],
            "Quantity": [2, 4, 6, 8, 78],
        })
        cases = [
            ("descriptive", ["Sales"], execute_descriptive_analysis, "MIDDLE VALUE", "3",
             "The median Sales was 3.", "Half the Sales values were at or below this level."),
            ("comparative", ["Item", "Sales"], execute_comparative_analysis, "HIGHEST AVERAGE", "15.33",
             '"West" had the highest average Sales at 15.33 per record.',
             'Sales per record were higher on average for "West" than for "East".'),
            ("relationship", ["Sales", "Quantity"], execute_relationship_analysis, "LINEAR CORRELATION", "r = 1",
             "Sales and Quantity had a correlation of 1.", "Larger Sales values appeared alongside larger Quantity values."),
            ("distribution", ["Sales"], execute_distribution_analysis, "MIDDLE HALF", "2",
             "The middle half of Sales values ran from 2 to 4.", "The central Sales values were close together."),
            ("outlier", ["Sales"], execute_outlier_analysis, "OUTLIER COUNT", "1",
             "There was 1 outlier in Sales.", "Unusual Sales values were rare among the valid records."),
        ]
        for kind, columns, execute, label, metric, takeaway, meaning in cases:
            with self.subTest(kind=kind):
                evidence = prepare_explanation_evidence(kind, columns, execute(frame, columns))
                payload = json.loads(self.response(meaning, label, takeaway, meaning, "Review how Sales values vary across the recorded entries."))
                payload["insights"][0]["indicator"] = label
                result = extract_explanation_components(json.dumps(payload), evidence=evidence)
                self.assertEqual(result["explanation_source"], "AI")
                self.assertEqual(result["insights"][0]["stage_label"], label)
                self.assertEqual(result["insights"][0]["highlight_metric"], metric)
                unsupported = {
                    "comparative": "The difference reflects a higher dollar amount.",
                    "relationship": "Larger Sales values consistently pair with higher Quantity.",
                    "distribution": "All values fall within the middle half.",
                }.get(kind)
                if unsupported:
                    good_meaning = payload["insights"][0]["meaning"]
                    payload["insights"][0]["meaning"] = unsupported
                    result = extract_explanation_components(json.dumps(payload), evidence=evidence)
                    self.assertEqual(result["explanation_source"], "Mixed")
                    payload["insights"][0]["meaning"] = good_meaning
                payload["insights"][0]["indicator"] = "INVENTED INDICATOR"
                result = extract_explanation_components(json.dumps(payload), evidence=evidence)
                self.assertEqual(result["explanation_source"], "Mixed")

    def test_near_zero_and_weak_correlations_are_valid(self):
        columns = ["Quantity", "Price Per Unit"]
        cases = [
            (0.006, "neutral", "negligible",
             "Higher prices do not consistently line up with higher or lower quantities in a straight-line pattern.",
             "Quantity and Price Per Unit have no straight-line relationship."),
            (0.23, "positive", "weak", "The relationship was weak and positive.",
             "The relationship was negative."),
            (-0.23, "negative", "weak", "The relationship was weak and negative.",
             "The relationship was positive."),
        ]
        for coefficient, direction, strength, meaning, incorrect in cases:
            with self.subTest(coefficient=coefficient):
                evidence = prepare_explanation_evidence("relationship", columns, {
                    "x_column": columns[0], "y_column": columns[1], "correlation": coefficient,
                    "direction": direction, "strength": strength, "sample_size": 10000,
                })
                response = json.loads(self.response(
                    "Quantity and Price Per Unit were compared in these records.", "Quantity and Price Per Unit",
                    f"The correlation was {coefficient}.", meaning, "Check the scatter plot for a curved pattern."
                ))
                response["insights"][0]["indicator"] = "LINEAR CORRELATION"
                accepted = extract_explanation_components(json.dumps(response), evidence=evidence)
                self.assertEqual(accepted["explanation_source"], "AI")
                for rejected in (incorrect, "Higher prices consistently line up with higher quantities.",
                                 "Higher prices cause lower quantities."):
                    response["insights"][0]["meaning"] = rejected
                    result = extract_explanation_components(json.dumps(response), evidence=evidence)
                    self.assertEqual(result["explanation_source"], "Mixed")

    def test_small_trend_cannot_be_written_as_a_sharp_rise(self):
        frame = pd.DataFrame({"Date": ["2024-01-01", "2024-01-02"], "Sales": [100, 101]})
        columns = ["Date", "Sales"]
        evidence = prepare_explanation_evidence("comparative", columns, execute_comparative_analysis(frame, columns))
        for wording, source in [("Sales rose slightly.", "AI"), ("Sales rose sharply.", "Mixed")]:
            response = json.loads(self.response(wording, wording, wording, wording, "Review the periods."))
            response["insights"][0]["indicator"] = "SMALL NET CHANGE"
            result = extract_explanation_components(json.dumps(response), evidence=evidence)
            self.assertEqual(result["explanation_source"], source)
            self.assertEqual(result["insights"][0]["stage_label"], "SMALL NET CHANGE")

    def test_weekly_decrease_accepts_verified_magnitude_in_plain_english(self):
        frame = pd.DataFrame({"Date": ["2024-01-01", "2024-01-15"], "Sales": [14, 11]})
        columns = ["Date", "Sales"]
        stats = execute_comparative_analysis(frame, columns, {'["Date","Sales"]': "weekly"})
        for percent, source in [("21.4%", "AI"), ("31.4%", "Mixed")]:
            response = self.response(
                "Weekly Sales ended lower than they started.", "Weekly Sales ended lower",
                f"Weekly Sales fell by 3, or {percent}, from the first period to the last.",
                "The first and last weeks alone cannot establish a steady decline.",
                "Review the periods.",
            )
            result = extract_explanation_components(response, "comparative", columns, stats)
            self.assertEqual(result["explanation_source"], source)

    def test_comparison_meaning_respects_the_size_of_the_gap_and_the_record_unit(self):
        columns = ["Category", "Quantity"]
        for values, meaning, source in [
            ([100, 102], "The averages were close across categories.", "AI"),
            ([100, 102], "There was a substantial difference between categories.", "Mixed"),
            ([100, 102], "The package sizes suggest more items per order.", "Mixed"),
            ([100, 102], "Average transaction sizes differed across categories.", "Mixed"),
            ([100, 102], "The averages were close among product groups.", "Mixed"),
            ([100, 100], "The values differed across categories.", "Mixed"),
            ([100, 100], "The averages were identical.", "AI"),
            ([20, 100], "The averages were nearly equal.", "Mixed"),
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
            ([49, 51], "The bulk of the total is concentrated in one category.", "Mixed"),
            ([10, 90], "The total is evenly distributed.", "Mixed"),
            ([10, 90], "The largest category accounts for the majority of the total.", "AI"),
        ]:
            with self.subTest(values=values, meaning=meaning):
                frame = pd.DataFrame({"Category": ["East", "West"], "Quantity": values})
                result, error = execute_stacked_proportional_bar(frame, columns)
                self.assertIsNone(error)
                response = self.response("This shows the share of total quantity.", "Category contributions",
                                         "Each category has a share of the total.", meaning, "Compare each group's Quantity total with its record count.")
                explanation = extract_explanation_components(response, "proportion", columns, result)
                self.assertEqual(explanation["explanation_source"], source)
    def test_monthly_evidence_rejects_a_daily_totals_claim(self):
        data = pd.DataFrame({"Date": ["2024-01-01", "2024-01-02", "2024-02-01"], "Sales": [10, 20, 5]})
        stats = execute_comparative_analysis(data, ["Date", "Sales"], {'["Date","Sales"]': "monthly"})
        for interval, expected_source in [("Monthly", "AI"), ("Daily", "Mixed")]:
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
            ([1, 2, 3, 4, 5], "r = 1", "tended to rise"),
            ([5, 4, 3, 2, 1], "r = -1", "tended to fall"),
            ([2, 4, 3, 1, 5], "r = 0.3", "tended slightly to rise"),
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
        self.assertIn("A curved pattern could still be present", insight["what_it_means"])

    def test_constant_and_missing_pairs_are_not_reported_as_zero_correlation(self):
        for frame in [
            pd.DataFrame({"X": [2, 2, 2], "Y": [1, 2, 3]}),
            pd.DataFrame({"X": [2, None, None], "Y": [1, 2, 3]}),
        ]:
            result = execute_relationship_analysis(frame, ["X", "Y"])
            insight = prepare_explanation_evidence("relationship", ["X", "Y"], result)[0]["findings"][0]
            self.assertEqual(insight["highlight_metric"], "Unavailable")
            self.assertIn("at least two records with both values", insight["takeaway"])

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
        self.assertIn("the middle value was 0", findings[0]["takeaway"])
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
        self.assertEqual(explanation["explanation_source"], "Mixed")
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
                self.assertEqual(explanation["explanation_source"], "Mixed")

    def test_wrong_trend_and_correlation_interpretations_are_rejected(self):
        trend = pd.DataFrame({"Date": ["2024-01-01", "2024-01-02"], "Sales": [10, 5]})
        result = execute_comparative_analysis(trend, ["Date", "Sales"])
        for wording in ("Sales increased by 50%.", "Sales fell from 5 to 10.", "Sales fell steadily."):
            response = self.response("Sales changed.", "Sales across dates", wording,
                                     "This compares the first and last periods.", "Review the intervening periods.")
            self.assertEqual(extract_explanation_components(response, "comparative", ["Date", "Sales"], result)
                             ["explanation_source"], "Mixed")
        response = self.response("Sales ended lower.", "Sales across dates", "Sales fell by 50%.",
                                 "This compares the first and last periods.", "Review the dates.")
        self.assertEqual(extract_explanation_components(response, "comparative", ["Date", "Sales"], result)
                         ["explanation_source"], "AI")

        frame = pd.DataFrame({"X": [-2, -1, 0, 1, 2], "Y": [4, 1, 0, 1, 4]})
        result = execute_relationship_analysis(frame, ["X", "Y"])
        for wording in ("There was no relationship.", "X and Y were independent.", "The correlation was strong."):
            response = self.response("The straight-line pattern was weak.", "The pattern between X and Y",
                                     wording, "Look for curves in the scatter plot.", "Inspect the point pattern.")
            self.assertEqual(extract_explanation_components(response, "relationship", ["X", "Y"], result)
                         ["explanation_source"], "Mixed")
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
            for wording, source in [(valid, "AI"), (invalid, "Mixed")]:
                with self.subTest(kind=kind, wording=wording):
                    response = self.response("Review the Score values.", "A closer look at Score", wording,
                                             "This gives you a reference for checking the Score column.",
                                             "Compare the Score values in the chart.")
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
            ("Sales reached a peak of 0.1%.", "Mixed"),
            (valid.replace("101.5", "177.68"), "Mixed"),
            (valid.replace("2023-07-22", "2023-12-31"), "Mixed"),
            ("Overall Sales dropped from 177.42 to 177.68.", "Mixed"),
        ]:
            with self.subTest(text=text):
                response = self.response("Sales finished higher.", "The year in Sales", text,
                                         "The first and last values tell a different story from the highest and lowest values.", "Review the daily totals.")
                self.assertEqual(extract_explanation_components(response, "comparative", ["Date", "Sales"], stats)
                                 ["explanation_source"], source)

    def test_next_step_can_reference_other_real_columns_without_asserting_new_results(self):
        data = pd.DataFrame({"Region": ["East", "East", "West"]})
        stats = execute_descriptive_analysis(data, ["Region"])
        response = json.loads(self.response("East was most frequent.", "The mix of regions",
                              '"East" appeared in 2 records.', "This describes the sample.", "Review the records."))
        for columns, method, text, source in [
            (["Region", "Item", "Sales"], "comparison", 'Compare "Sales" by "Item" within each "Region".', "AI"),
            (["Item", "Sales"], "comparison", 'Compare "Sales" by "Item".', "Rule-Based Fallback"),
            (["Region"], "inspect", "Update the office furniture.", "Rule-Based Fallback"),
            (["Region"], "inspect", 'Check the source records for missing "Region" values to see whether they could change the frequency ranking.', "AI"),
            (["Item", "Profit"], "comparison", 'Compare "Profit" by "Item".', "Rule-Based Fallback"),
            (["Item", "Region"], "correlation", 'Calculate Pearson correlation between "Item" and "Region".', "Rule-Based Fallback"),
            (["Item", "Sales", "Region"], "comparison", 'Compare "Sales" by "Item" within "Region" because Sales was 900.', "Rule-Based Fallback"),
        ]:
            with self.subTest(text=text):
                response["next_step"] = {"text": text, "evidence_ids": ["1.1"], "analysis_type": method, "columns": columns}
                result = extract_explanation_components(json.dumps(response), "descriptive", ["Region"], stats,
                                                         column_roles={"Item": "category", "Sales": "numeric", "Region": "category"})
                self.assertEqual(result["explanation_source"], "AI" if source == "AI" else "Mixed")
                self.assertEqual(result["summary"], response["summary"]["text"])
                self.assertEqual(result["insights"][0]["takeaway"], response["insights"][0]["text"])
                self.assertEqual(result["recommended_action_source"], source)
                if source == "AI":
                    self.assertEqual(result["recommended_action"], text)
                else:
                    self.assertNotEqual(result["recommended_action"], text)

        del response["next_step"]
        result = extract_explanation_components(json.dumps(response), "descriptive", ["Region"], stats)
        self.assertEqual(result["explanation_source"], "Mixed")
        self.assertEqual(result["recommended_action_source"], "Rule-Based Fallback")

        response["insights"][0]["text"] = '"East" appeared in 900 records.'
        result = extract_explanation_components(json.dumps(response), "descriptive", ["Region"], stats)
        self.assertEqual(result["explanation_source"], "Mixed")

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
            ('"East" appeared in 4 records while the median Sales was 4.', "Mixed"),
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
