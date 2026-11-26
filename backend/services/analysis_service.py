import re
import pandas as pd

from services.dataset_service import detect_datetime_columns, infer_column_data_type


# Recommend suitable analysis types for the selected columns
def recommend_analysis_types(dataframe, selected_columns):

    selected_data = dataframe[selected_columns]

    numerical_columns = selected_data.select_dtypes(
        include="number"
    ).columns.tolist()

    categorical_columns = selected_data.select_dtypes(
        include="object"
    ).columns.tolist()

    datetime_columns = []
    for col in selected_columns:
        if col in selected_data.columns:
            col_data = selected_data[col]
            if isinstance(col_data, pd.DataFrame):
                col_data = col_data.iloc[:, 0]
            if pd.api.types.is_datetime64_any_dtype(col_data) or infer_column_data_type(col_data, column_name=str(col)) == "datetime":
                datetime_columns.append(col)

    categorical_columns = [
        col for col in categorical_columns
        if col not in datetime_columns
    ]
# recommenation for 5 analysis types: 

    recommendations = []

    # Descriptive analysis
    # Suitable when at least one numerical ,categorical
    # or datetime column is slected

    if numerical_columns or categorical_columns or datetime_columns:
        recommendations.append("descriptive")

    # Comparative analysis
    # Requires a categorical/date column and at least one numerical column
    if (
        numerical_columns
        and (categorical_columns or datetime_columns)
    ):
        recommendations.append("comparative")

    # Relationship analysis
    # Requires at least two numerical columns
    if len(numerical_columns) >= 2 and not datetime_columns and not categorical_columns:
        recommendations.append("relationship")

    # Distribution analysis
    # Requires numerical column(s) without datetime or categorical dimensions
    if numerical_columns and not datetime_columns and not categorical_columns:
        recommendations.append("distribution")

    # Outlier analysis
    # Requires numerical column(s) without datetime or categorical dimensions
    if numerical_columns and not datetime_columns and not categorical_columns:
        recommendations.append("outlier")

    return recommendations

# Execute descriptive analysis
def execute_descriptive_analysis(dataframe, selected_columns):

    selected_data = dataframe[selected_columns]

    numerical_columns = selected_data.select_dtypes(
        include="number"
    ).columns.tolist()

    categorical_columns = [
        col for col in selected_columns
        if col not in numerical_columns
    ]

    result = {}

    # Numerical summary
    if numerical_columns:
        numerical_summary = {}

        for column in numerical_columns:
            s = selected_data[column].dropna()
            if len(s) > 0:
                mean_val = float(s.mean())
                median_val = float(s.median())
                std_val = float(s.std()) if len(s) > 1 else 0.0
                min_val = float(s.min())
                max_val = float(s.max())
                sum_val = float(s.sum())
                diff = mean_val - median_val

                if std_val > 0 and abs(diff) / std_val >= 0.2:
                    skew = "right-skewed" if diff > 0 else "left-skewed"
                else:
                    skew = "symmetric"

                numerical_summary[column] = {
                    "count": int(s.count()),
                    "mean": round(mean_val, 2),
                    "median": round(median_val, 2),
                    "std": round(std_val, 2),
                    "minimum": round(min_val, 2),
                    "maximum": round(max_val, 2),
                    "sum": round(sum_val, 2),
                    "skew_direction": skew,
                    "mean_median_diff": round(diff, 2)
                }

        result["numerical_summary"] = numerical_summary

    # Categorical summary
    if categorical_columns:
        categorical_summary = {}

        for column in categorical_columns:
            s = selected_data[column].dropna().astype(str)
            counts = s.value_counts()
            total = int(counts.sum())

            if total > 0:
                shares = {str(k): round((int(v) / total) * 100, 1) for k, v in counts.items()}
                top_cat = str(counts.index[0])
                top_cnt = int(counts.iloc[0])
                top_share = shares[top_cat]
                runner_up = str(counts.index[1]) if len(counts) > 1 else None
                runner_up_cnt = int(counts.iloc[1]) if len(counts) > 1 else 0
                runner_up_share = shares[runner_up] if runner_up else None
                least_cat = str(counts.index[-1]) if len(counts) > 1 else None
                least_cnt = int(counts.iloc[-1]) if len(counts) > 1 else 0
                least_share = shares[least_cat] if least_cat else None
                top2_share = round(top_share + (runner_up_share or 0.0), 1)

                categorical_summary[column] = {
                    "value_counts": {str(k): int(v) for k, v in counts.items()},
                    "shares": shares,
                    "total_count": total,
                    "unique_count": int(len(counts)),
                    "top_category": top_cat,
                    "top_count": top_cnt,
                    "top_share": top_share,
                    "runner_up": runner_up,
                    "runner_up_count": runner_up_cnt,
                    "runner_up_share": runner_up_share,
                    "least_category": least_cat,
                    "least_count": least_cnt,
                    "least_share": least_share,
                    "top2_combined_share": top2_share
                }

        result["categorical_summary"] = categorical_summary

    return result

def determine_measure_aggregation(measure_column):
    """
    Determine whether a numerical metric should be aggregated using 'mean' or 'sum':
    - Intensive metrics, rates, unit prices, percentages, averages, and ratios must be averaged (mean).
      Summing transaction unit prices across a day or group is mathematically invalid.
    - Extensive totals, volumes, financial totals, counts, and quantities default to 'sum' for daily volume.
    """
    if not measure_column:
        return "mean"
    name = str(measure_column).lower().strip()
    mean_indicators = [
        "price", "unit_price", "price_per_unit", "cost_per", "rate", "ratio",
        "percent", "pct", "percentage", "margin", "discount", "score", "rating",
        "average", "avg", "mean", "cpi", "roi", "gpa", "speed", "temperature",
        "index", "yield", "probability", "prob", "fare"
    ]
    tokens = [t for t in re.split(r"[\s_\-]+", name) if t]
    for ind in mean_indicators:
        if ind in tokens or ind in name:
            return "mean"
    return "sum"

# Execute comparative analysis
def execute_comparative_analysis(dataframe, selected_columns):

    selected_data = dataframe[selected_columns].copy()

    numerical_columns = selected_data.select_dtypes(
        include="number"
    ).columns.tolist()

    grouping_columns = [
        column
        for column in selected_columns
        if column not in numerical_columns
    ]

    if not numerical_columns or not grouping_columns:
        return {
            "error": "Comparative analysis requires a grouping column and a numerical column."
        }

    grouping_column = grouping_columns[0]
    numerical_column = numerical_columns[0]

    # Detect if grouping column is temporal/date-based
    all_datetime = detect_datetime_columns(selected_data)
    col_lower = str(grouping_column).lower()
    is_temporal = (
        grouping_column in all_datetime
        or "date" in col_lower
        or "time" in col_lower
        or "year" in col_lower
        or "month" in col_lower
        or "day" in col_lower
    )

    if is_temporal:
        try:
            parsed_dates = pd.to_datetime(selected_data[grouping_column], errors="coerce")
            if parsed_dates.notna().sum() >= 0.5 * max(len(selected_data), 1):
                selected_data["_parsed_dt"] = parsed_dates
                selected_data = selected_data.sort_values(by="_parsed_dt")
                is_temporal = True
        except Exception:
            pass

    # Aggregations by group
    grouped = (
        selected_data
        .groupby(grouping_column, sort=not is_temporal)[numerical_column]
        .agg(["mean", "sum", "count"])
        .reset_index()
    )

    agg_method = determine_measure_aggregation(numerical_column)
    # Comparative bar charts show mean by default for fair category comparison,
    # unless it is a temporal/additive quantity where sum is preferred.
    val_key = "mean" if (not is_temporal or agg_method == "mean") else "sum"
    # Ensure agg_label and val_key strictly match:
    # If comparing means, agg_label MUST be "Average". If comparing sums, agg_label MUST be "Total".
    agg_label = "Average" if val_key == "mean" else "Total"

    overall_mean = float(round(selected_data[numerical_column].mean(), 2))
    total_sum = float(round(selected_data[numerical_column].sum(), 2))
    overall_benchmark = overall_mean if val_key == "mean" else float(round(total_sum / max(len(grouped), 1), 2))

    # Backward-compatible comparison array
    comparison_list = [
        {
            grouping_column: row[grouping_column],
            "mean": float(round(row["mean"], 2)),
            "sum": float(round(row["sum"], 2)),
            "count": int(row["count"])
        }
        for _, row in grouped.iterrows()
    ]

    # Categorical ranked stats based on active series metric
    sorted_df = grouped.sort_values(by=val_key, ascending=False).reset_index(drop=True)
    top_group = {
        "name": str(sorted_df.iloc[0][grouping_column]),
        "mean": float(round(sorted_df.iloc[0]["mean"], 2)),
        "sum": float(round(sorted_df.iloc[0]["sum"], 2)),
        "count": int(sorted_df.iloc[0]["count"])
    }
    bottom_group = {
        "name": str(sorted_df.iloc[-1][grouping_column]),
        "mean": float(round(sorted_df.iloc[-1]["mean"], 2)),
        "sum": float(round(sorted_df.iloc[-1]["sum"], 2)),
        "count": int(sorted_df.iloc[-1]["count"])
    }

    gap_val = float(round(top_group[val_key] - bottom_group[val_key], 2))
    gap_pct = float(round(((top_group[val_key] - bottom_group[val_key]) / max(abs(bottom_group[val_key]), 0.001)) * 100, 1))
    lead_above_avg_pct = float(round(((top_group[val_key] - overall_benchmark) / max(abs(overall_benchmark), 0.001)) * 100, 1))
    groups_above_avg = int((sorted_df[val_key] >= overall_benchmark).sum())
    groups_below_avg = int((sorted_df[val_key] < overall_benchmark).sum())
    total_groups = int(len(sorted_df))

    # Statistical magnitude & parity assessment
    mean_std = float(sorted_df[val_key].std()) if total_groups > 1 else 0.0
    cv = float(round(mean_std / max(abs(overall_benchmark), 0.001), 3))
    is_parity = (gap_pct < 5.0) or (cv < 0.05 and gap_pct < 8.0)
    is_large_gap = gap_pct >= 25.0
    gap_magnitude = "parity" if is_parity else "large" if is_large_gap else "moderate"

    result = {
        "grouping_column": grouping_column,
        "measure_column": numerical_column,
        "is_temporal": is_temporal,
        "aggregation_method": agg_method,
        "aggregation_label": agg_label,
        "comparison": comparison_list,
        "overall_mean": overall_mean,
        "total_sum": total_sum,
        "overall_benchmark": overall_benchmark,
        "total_groups": total_groups,
        "top_group": top_group,
        "bottom_group": bottom_group,
        "gap_value": gap_val,
        "gap_percent": gap_pct,
        "lead_above_avg_pct": lead_above_avg_pct,
        "groups_above_avg": groups_above_avg,
        "groups_below_avg": groups_below_avg,
        "is_parity": is_parity,
        "gap_magnitude": gap_magnitude,
        "coefficient_of_variation": cv,
        "group_means": {str(r[grouping_column]): float(round(r["mean"], 2)) for _, r in grouped.iterrows()}
    }

    # Temporal specific calculations
    if is_temporal and len(grouped) >= 2:
        start_period = str(grouped.iloc[0][grouping_column])
        start_val = float(round(grouped.iloc[0][val_key], 2))
        end_period = str(grouped.iloc[-1][grouping_column])
        end_val = float(round(grouped.iloc[-1][val_key], 2))
        net_change = float(round(end_val - start_val, 2))
        pct_change = float(round(((end_val - start_val) / max(abs(start_val), 0.001)) * 100, 1))

        peak_idx = grouped[val_key].idxmax()
        peak_period = str(grouped.loc[peak_idx, grouping_column])
        peak_val = float(round(grouped.loc[peak_idx, val_key], 2))

        min_idx = grouped[val_key].idxmin()
        min_period = str(grouped.loc[min_idx, grouping_column])
        min_val = float(round(grouped.loc[min_idx, val_key], 2))

        peak_to_min_gap = float(round(peak_val - min_val, 2))
        peak_to_min_pct = float(round(((peak_val - min_val) / max(abs(min_val), 0.001)) * 100, 1))

        # Period-over-period shift
        grouped["diff"] = grouped[val_key].diff()
        grouped["abs_diff"] = grouped["diff"].abs()
        max_jump_idx = grouped["abs_diff"].idxmax()
        mean_abs_diff = float(round(grouped["abs_diff"].mean(), 2)) if len(grouped) > 1 else 0.0
        rel_volatility = float(round(mean_abs_diff / max(abs(overall_benchmark), 0.001) * 100, 1))

        is_stable = abs(pct_change) < 3.0
        is_strong_trend = abs(pct_change) >= 15.0
        trend_magnitude = "stable" if is_stable else "strong" if is_strong_trend else "moderate"
        is_volatile = rel_volatility >= 8.0

        largest_jump = None
        if pd.notna(max_jump_idx) and max_jump_idx > 0:
            jump_from = str(grouped.loc[max_jump_idx - 1, grouping_column])
            jump_to = str(grouped.loc[max_jump_idx, grouping_column])
            jump_delta = float(round(grouped.loc[max_jump_idx, "diff"], 2))
            prev_val = float(grouped.loc[max_jump_idx - 1, val_key])
            jump_pct = float(round((jump_delta / max(abs(prev_val), 0.001)) * 100, 1))
            largest_jump = {
                "from_period": jump_from,
                "to_period": jump_to,
                "change": jump_delta,
                "pct_change": jump_pct
            }

        result["temporal_trend"] = {
            "start_period": start_period,
            "start_val": start_val,
            "end_period": end_period,
            "end_val": end_val,
            "net_change": net_change,
            "pct_change": pct_change,
            "peak_period": peak_period,
            "peak_val": peak_val,
            "min_period": min_period,
            "min_val": min_val,
            "peak_to_min_gap": peak_to_min_gap,
            "peak_to_min_pct": peak_to_min_pct,
            "largest_jump": largest_jump,
            "trend_magnitude": trend_magnitude,
            "is_stable": is_stable,
            "is_volatile": is_volatile,
            "relative_volatility_pct": rel_volatility,
            "mean_abs_diff": mean_abs_diff
        }

    return result

    return result


# Validate that the selected analysis type is suitable
# for the selected columns
def validate_analysis_type(
    dataframe,
    selected_columns,
    analysis_type
):

    # Get the analysis types supported by the selected columns
    supported_analysis_types = recommend_analysis_types(
        dataframe,
        selected_columns
    )

    # Check whether the selected analysis type is supported
    is_valid = analysis_type in supported_analysis_types

    return {
        "is_valid": is_valid,
        "supported_analysis_types": supported_analysis_types
    }


# Execute relationship analysis
def execute_relationship_analysis(dataframe, selected_columns):

    selected_data = dataframe[selected_columns]

    numerical_columns = selected_data.select_dtypes(
        include="number"
    ).columns.tolist()

    if len(numerical_columns) < 2:
        return {
            "error": "Relationship analysis requires at least two numerical columns."
        }

    x_column = numerical_columns[0]
    y_column = numerical_columns[1]

    relationship_data = selected_data[
        [x_column, y_column]
    ].dropna()

    corr = 0.0
    if len(relationship_data) >= 2:
        c = relationship_data[x_column].corr(relationship_data[y_column])
        if pd.notna(c):
            corr = float(c)

    r2 = round(corr ** 2, 3)
    abs_corr = abs(corr)
    if abs_corr >= 0.7:
        strength = "strong"
    elif abs_corr >= 0.4:
        strength = "moderate"
    elif abs_corr >= 0.2:
        strength = "weak"
    else:
        strength = "negligible"

    direction = "positive" if corr > 0.05 else "negative" if corr < -0.05 else "neutral"

    result = {
        "x_column": x_column,
        "y_column": y_column,
        "correlation": round(corr, 3),
        "r_squared": r2,
        "r_squared_pct": round(r2 * 100, 1),
        "strength": strength,
        "direction": direction,
        "sample_size": int(len(relationship_data)),
        "x_mean": float(round(relationship_data[x_column].mean(), 2)) if len(relationship_data) else 0.0,
        "y_mean": float(round(relationship_data[y_column].mean(), 2)) if len(relationship_data) else 0.0,
        "data": [
            {
                x_column: float(row[x_column]),
                y_column: float(row[y_column])
            }
            for _, row in relationship_data.iterrows()
        ]
    }

    return result


# Execute distribution analysis
def execute_distribution_analysis(dataframe, selected_columns):

    selected_data = dataframe[selected_columns]

    numerical_columns = selected_data.select_dtypes(
        include="number"
    ).columns.tolist()

    if not numerical_columns:
        return {
            "error": "Distribution analysis requires at least one numerical column."
        }

    result = {
        "distributions": {},
        "metrics": {}
    }

    for column in numerical_columns:
        values = selected_data[column].dropna()
        if len(values) == 0:
            continue

        count = int(len(values))
        mean_val = float(values.mean())
        median_val = float(values.median())
        std_val = float(values.std()) if count > 1 else 0.0
        vmin = float(values.min())
        vmax = float(values.max())
        q1 = float(values.quantile(0.25))
        q3 = float(values.quantile(0.75))
        iqr = float(q3 - q1)

        diff = mean_val - median_val
        if std_val > 0 and abs(diff) / std_val >= 0.2:
            skew = "right-skewed" if diff > 0 else "left-skewed"
        else:
            skew = "symmetric"

        lower_bound = q1 - (1.5 * iqr)
        upper_bound = q3 + (1.5 * iqr)
        outlier_count = int(((values < lower_bound) | (values > upper_bound)).sum())
        outlier_pct = round((outlier_count / count) * 100, 1) if count > 0 else 0.0

        result["distributions"][column] = {
            "values": [
                float(value)
                for value in values
            ]
        }
        result["metrics"][column] = {
            "count": count,
            "mean": round(mean_val, 2),
            "median": round(median_val, 2),
            "std": round(std_val, 2),
            "minimum": round(vmin, 2),
            "maximum": round(vmax, 2),
            "q1": round(q1, 2),
            "q3": round(q3, 2),
            "iqr": round(iqr, 2),
            "skew_direction": skew,
            "mean_median_diff": round(diff, 2),
            "outlier_count": outlier_count,
            "outlier_pct": outlier_pct,
            "lower_bound": round(lower_bound, 2),
            "upper_bound": round(upper_bound, 2)
        }

    return result

# Execute outlier analysis
def execute_outlier_analysis(dataframe, selected_columns):

    selected_data = dataframe[selected_columns]

    numerical_columns = selected_data.select_dtypes(
        include="number"
    ).columns.tolist()

    if not numerical_columns:
        return {
            "error": "Outlier analysis requires at least one numerical column."
        }

    result = {
        "outliers": {},
        "metrics": {}
    }

    for column in numerical_columns:
        values = selected_data[column].dropna()
        if len(values) == 0:
            continue

        count = int(len(values))
        q1 = float(values.quantile(0.25))
        q3 = float(values.quantile(0.75))

        iqr = float(q3 - q1)

        lower_bound = float(q1 - (1.5 * iqr))
        upper_bound = float(q3 + (1.5 * iqr))

        outlier_values = values[
            (values < lower_bound) |
            (values > upper_bound)
        ]
        outlier_count = int(len(outlier_values))
        outlier_pct = round((outlier_count / count) * 100, 1) if count > 0 else 0.0
        min_outlier = float(round(outlier_values.min(), 2)) if outlier_count > 0 else None
        max_outlier = float(round(outlier_values.max(), 2)) if outlier_count > 0 else None

        result["outliers"][column] = {
            "q1": float(round(q1, 2)),
            "q3": float(round(q3, 2)),
            "iqr": float(round(iqr, 2)),
            "lower_bound": float(round(lower_bound, 2)),
            "upper_bound": float(round(upper_bound, 2)),
            "outliers": [
                float(round(value, 2))
                for value in outlier_values
            ],
            "outlier_count": outlier_count,
            "outlier_pct": outlier_pct,
            "min_outlier": min_outlier,
            "max_outlier": max_outlier
        }

    return result


def execute_multi_goal_analysis(dataframe, selected_goals):
    """
    Executes specific statistical analysis for each selected goal / quick example.
    Supports 1, 2, or 3 goals dynamically.
    For each goal, examines the assigned columns and column data types, executes the
    appropriate analytical method, and returns structured goal results.
    """
    goal_results = []
    if not selected_goals or not isinstance(selected_goals, list):
        return goal_results

    datetime_cols_set = set(detect_datetime_columns(dataframe))

    for idx, goal in enumerate(selected_goals):
        if isinstance(goal, dict):
            goal_label = goal.get("label") or f"Goal {idx + 1}"
            raw_columns = goal.get("columns", [])
        else:
            goal_label = str(goal)
            raw_columns = []

        valid_columns = [col for col in raw_columns if col in dataframe.columns]
        if not valid_columns:
            continue

        num_cols = [c for c in valid_columns if pd.api.types.is_numeric_dtype(dataframe[c])]
        
        def _is_dt(col_name):
            if pd.api.types.is_numeric_dtype(dataframe[col_name]):
                return False
            if pd.api.types.is_datetime64_any_dtype(dataframe[col_name]):
                return True
            cl = str(col_name).lower()
            if any(c.startswith(col_name) for c in datetime_cols_set) or "date" in cl or "time" in cl or "year" in cl or "month" in cl:
                return True
            try:
                p = pd.to_datetime(dataframe[col_name], errors="coerce")
                return p.notna().sum() >= 0.5 * max(len(dataframe), 1)
            except Exception:
                return False

        dt_cols = [c for c in valid_columns if _is_dt(c)]
        cat_cols = [c for c in valid_columns if c not in num_cols and c not in dt_cols]

        analysis_type = "descriptive"
        result_payload = {}

        # 1. Temporal Trend (Datetime + Numeric, or goal explicitly targeting Trend with date/time)
        if dt_cols and num_cols:
            analysis_type = "trend"
            result_payload = execute_comparative_analysis(dataframe, [dt_cols[0], num_cols[0]])

        # 2. Comparative (Categorical + Numeric)
        elif cat_cols and num_cols:
            analysis_type = "comparative"
            result_payload = execute_comparative_analysis(dataframe, [cat_cols[0], num_cols[0]])

        # 3. Relationship / Correlation (2+ Numerics)
        elif len(num_cols) >= 2:
            analysis_type = "relationship"
            result_payload = execute_relationship_analysis(dataframe, [num_cols[0], num_cols[1]])

        # 4. Distribution (Single Numeric)
        elif len(num_cols) == 1 and not cat_cols and not dt_cols:
            analysis_type = "distribution"
            result_payload = execute_distribution_analysis(dataframe, [num_cols[0]])

        # 5. Descriptive Frequency (Categorical only)
        elif cat_cols and not num_cols:
            analysis_type = "descriptive"
            result_payload = execute_descriptive_analysis(dataframe, cat_cols)

        # 6. Fallback
        else:
            analysis_type = "descriptive"
            result_payload = execute_descriptive_analysis(dataframe, valid_columns)

        goal_results.append({
            "goal_id": f"goal_{idx + 1}",
            "label": goal_label,
            "columns": valid_columns,
            "analysis_type": analysis_type,
            "result": result_payload
        })

    return goal_results


    return result