import json
import re
import numpy as np
import pandas as pd

from services.dataset_service import (
    clean_numeric_str,
    detect_datetime_columns,
    infer_column_data_type,
    has_labelled_measurements,
    normalize_missing_values,
    parse_date_column,
    word_to_number,
)


def prepare_analysis_data(dataframe, selected_columns):
    """Prepare a copy for statistics and charts using the upload column types."""
    prepared = normalize_missing_values(dataframe)
    for position, column in enumerate(dataframe.columns):
        if column not in selected_columns:
            continue
        values = dataframe.iloc[:, position]
        column_type = infer_column_data_type(values, column_name=column)
        stored_as_number = pd.api.types.is_numeric_dtype(values)

        if column_type == "datetime" and not pd.api.types.is_datetime64_any_dtype(values):
            prepared.isetitem(position, pd.to_datetime(parse_date_column(values), errors="coerce", utc=True).dt.tz_convert(None))
        elif column_type == "numeric" and stored_as_number:
            prepared.isetitem(position, prepared.iloc[:, position].where(np.isfinite(values)))
        elif column_type == "numeric" and not stored_as_number:
            if has_labelled_measurements(values):
                prepared.isetitem(position, pd.Series(np.nan, index=values.index))
                continue
            input_values = prepared.iloc[:, position]
            input_values = input_values.mask(input_values.map(lambda value: isinstance(value, (bool, np.bool_))))
            numeric_text = input_values.map(
                lambda value: clean_numeric_str(value) if isinstance(value, str) else value
            )
            numbers = pd.to_numeric(numeric_text, errors="coerce")
            number_words = numeric_text[numbers.isna()].map(word_to_number).dropna()
            if not number_words.empty:
                numbers.loc[number_words.index] = pd.to_numeric(number_words)
            prepared.isetitem(position, numbers.where(np.isfinite(numbers)))
        elif column_type != "numeric" and stored_as_number:
            prepared.isetitem(position, prepared.iloc[:, position].astype(object))

    return prepared


# Recommend suitable analysis types for the selected columns
def recommend_analysis_types(dataframe, selected_columns):

    numerical_columns = []
    categorical_columns = []
    datetime_columns = []
    for column in selected_columns:
        values = dataframe[column]
        if isinstance(values, pd.DataFrame):
            values = values.iloc[:, 0]
        column_type = infer_column_data_type(values, column_name=column)
        if column_type == "numeric":
            numerical_columns.append(column)
        elif column_type == "datetime":
            datetime_columns.append(column)
        else:
            categorical_columns.append(column)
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
def describe_distribution_shape(values):
    """Describe the observed sample without inferring normality."""
    sample = np.sort(np.asarray(values, dtype=float))
    if len(sample) < 2:
        return None
    if sample[0] == sample[-1]:
        return "constant"
    if len(sample) < 4:
        return None

    # Scale before taking powers to avoid overflow or underflow in skewness.
    scaled = sample / max(abs(sample[0]), abs(sample[-1]))
    spread = scaled[-1] - scaled[0]
    if not spread:
        return None
    scaled = (scaled - scaled[0]) / spread
    unique, counts = np.unique(scaled, return_counts=True)
    if len(unique) >= 4 and np.all(counts == counts[0]) and np.allclose(np.diff(unique), 1 / (len(unique) - 1)):
        return "uniform"
    centered = scaled - scaled.mean()
    skewness = float(np.mean((centered / centered.std()) ** 3))
    if skewness >= 0.5:
        return "right-skewed"
    if skewness <= -0.5:
        return "left-skewed"
    if np.allclose(scaled + scaled[::-1], 1, rtol=0, atol=1e-9):
        return "symmetric"
    return None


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

                skew = describe_distribution_shape(s)

                numerical_summary[column] = {
                    "count": int(s.count()),
                    "mean": mean_val,
                    "median": median_val,
                    "std": std_val,
                    "minimum": min_val,
                    "maximum": max_val,
                    "sum": sum_val,
                    "skew_direction": skew,
                    "mean_median_diff": diff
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

def determine_measure_aggregation(measure_column, goal_label=None):
    """
    Determine whether a numerical metric should be aggregated using 'mean' or 'sum':
    - Intensive metrics, rates, unit prices, percentages, averages, and ratios must be averaged (mean).
      Summing transaction unit prices across a day or group is mathematically invalid.
    - Extensive totals, volumes, financial totals, counts, and quantities default to 'sum' for daily volume.
    """
    if not measure_column:
        return "mean"
    name = str(measure_column).lower().strip()
    # A measure name such as "Total Spent" is not itself an aggregation instruction.
    measure_words = re.sub(r"[\W_]+", " ", name).strip()
    goal = re.sub(r"[\W_]+", " ", (goal_label or "").lower())
    if measure_words:
        goal = re.sub(r"\b" + re.escape(measure_words) + r"\b", "", goal)
    average_requested = re.search(r"\b(?:average|mean|avg)\b", goal)
    total_requested = re.search(r"\b(?:total|sum|cumulative)\b", goal)
    if bool(average_requested) != bool(total_requested):
        return "mean" if average_requested else "sum"
    mean_indicators = [
        "price", "unit_price", "price_per_unit", "cost_per", "rate", "ratio",
        "percent", "pct", "percentage", "margin", "discount", "score", "rating",
        "average", "avg", "mean", "cpi", "roi", "gpa", "speed", "temperature",
        "index", "yield", "probability", "prob", "fare", "weight", "duration", "delivery time"
    ]
    tokens = [t for t in re.split(r"[\s_\-]+", name) if t]
    for ind in mean_indicators:
        if ind in tokens or ind in name:
            return "mean"
    return "sum"

# Execute comparative analysis
TREND_INTERVALS = {"daily": "D", "weekly": "W-SUN", "monthly": "M", "yearly": "Y"}


def group_trend_dates(dates, date_column, measure_column, trend_intervals):
    first_date = dates.min().normalize()
    last_date = dates.max().normalize()
    span_days = (last_date - first_date).days
    options = ["daily"]
    if span_days >= 7:
        options.append("weekly")
    if span_days >= 28 and (first_date.year, first_date.month) != (last_date.year, last_date.month):
        options.append("monthly")
    if first_date.year != last_date.year and span_days >= 365:
        options.append("yearly")

    default = "daily"
    if span_days >= 730:
        default = "monthly" if span_days < 3650 else "yearly"
    elif span_days >= 90:
        default = "weekly"
    key = json.dumps([date_column, measure_column], ensure_ascii=False, separators=(",", ":"))
    requested = trend_intervals.get(key)
    interval = requested if requested in options else default
    # Periods start at midnight, on Monday for weekly grouping.
    dates = dates.dt.to_period(TREND_INTERVALS[interval]).dt.start_time
    return dates, interval, options


def execute_comparative_analysis(dataframe, selected_columns, trend_intervals=None, goal_label=None):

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
    group_values = selected_data[grouping_column]
    col_lower = str(grouping_column).lower()
    is_temporal = (
        pd.api.types.is_datetime64_any_dtype(group_values)
        or infer_column_data_type(group_values) == "datetime"
        or "date" in col_lower
        or "time" in col_lower
        or "year" in col_lower
        or "month" in col_lower
        or "day" in col_lower
    )

    if is_temporal:
        # Group by parsed dates so equivalent date strings share one period.
        source_dates = (group_values if pd.api.types.is_datetime64_any_dtype(group_values)
                        else parse_date_column(group_values))
        parsed_dates = pd.to_datetime(source_dates, errors="coerce", utc=trend_intervals is not None)
        selected_data[grouping_column] = parsed_dates.dt.tz_convert(None) if trend_intervals is not None else parsed_dates

    selected_data = selected_data.dropna(subset=[grouping_column, numerical_column])
    if selected_data.empty:
        return {"error": "Comparative analysis requires at least one valid group and numeric measure."}

    interval = None
    options = []
    recorded_days = None
    if is_temporal and trend_intervals is not None:
        recorded_days = selected_data[grouping_column].dt.normalize()
        selected_data[grouping_column], interval, options = group_trend_dates(
            selected_data[grouping_column], grouping_column, numerical_column, trend_intervals
        )

    # Aggregations by group
    grouped = (
        selected_data
        .groupby(grouping_column, observed=True)[numerical_column]
        .agg(["mean", "sum", "count"])
        .reset_index()
    )

    coverage_note = None
    coverage = None
    if recorded_days is not None:
        coverage = recorded_days.groupby(selected_data[grouping_column]).nunique()
        periods = grouped[grouping_column].dt.to_period(TREND_INTERVALS[interval])
        if len(periods) >= 2:
            first, last = periods.iloc[0], periods.iloc[-1]
            first_days, last_days = int(coverage.iloc[0]), int(coverage.iloc[-1])
            first_length = (first.end_time.normalize() - first.start_time).days + 1
            last_length = (last.end_time.normalize() - last.start_time).days + 1
            if abs(first_days / first_length - last_days / last_length) >= 0.1 and first_days != last_days:
                coverage_note = (
                    f"The first period has {first_days} recorded {'day' if first_days == 1 else 'days'} and the last has "
                    f"{last_days}. Results may not be directly comparable."
                )
            if last.ordinal - first.ordinal + 1 > len(periods):
                gap_note = "Some calendar periods have no recorded values."
                coverage_note = f"{coverage_note} {gap_note}" if coverage_note else gap_note
    if is_temporal:
        grouped[grouping_column] = grouped[grouping_column].astype(str)

    # Comparative bar charts show mean by default for fair category comparison,
    # unless it is a temporal/additive quantity where sum is preferred.
    val_key = determine_measure_aggregation(numerical_column, goal_label) if is_temporal else "mean"
    agg_label = "Average" if val_key == "mean" else "Total"

    overall_mean = float(selected_data[numerical_column].mean())
    total_sum = float(selected_data[numerical_column].sum())
    overall_benchmark = overall_mean if val_key == "mean" else float(total_sum / max(len(grouped), 1))

    # Backward-compatible comparison array
    comparison_list = [
        {
            grouping_column: row[grouping_column],
            "mean": float(row["mean"]),
            "sum": float(row["sum"]),
            "count": int(row["count"])
        }
        for _, row in grouped.iterrows()
    ]

    # Categorical ranked stats based on active series metric
    sorted_df = grouped.sort_values(by=val_key, ascending=False).reset_index(drop=True)
    top_group = {
        "name": str(sorted_df.iloc[0][grouping_column]),
        "mean": float(sorted_df.iloc[0]["mean"]),
        "sum": float(sorted_df.iloc[0]["sum"]),
        "count": int(sorted_df.iloc[0]["count"])
    }
    bottom_group = {
        "name": str(sorted_df.iloc[-1][grouping_column]),
        "mean": float(sorted_df.iloc[-1]["mean"]),
        "sum": float(sorted_df.iloc[-1]["sum"]),
        "count": int(sorted_df.iloc[-1]["count"])
    }

    gap_val = float(top_group[val_key] - bottom_group[val_key])
    gap_pct = None
    if bottom_group[val_key] != 0:
        gap_pct = float(((top_group[val_key] - bottom_group[val_key]) / abs(bottom_group[val_key])) * 100)
    lead_above_avg_pct = float(((top_group[val_key] - overall_benchmark) / abs(overall_benchmark)) * 100) if overall_benchmark else None
    groups_above_avg = int((sorted_df[val_key] >= overall_benchmark).sum())
    groups_below_avg = int((sorted_df[val_key] < overall_benchmark).sum())
    total_groups = int(len(sorted_df))

    # Statistical magnitude & parity assessment
    mean_std = float(sorted_df[val_key].std()) if total_groups > 1 else 0.0
    cv = float(mean_std / abs(overall_benchmark)) if overall_benchmark else None
    is_parity = gap_pct is not None and ((gap_pct < 5.0) or (cv is not None and cv < 0.05 and gap_pct < 8.0))
    is_large_gap = gap_pct is not None and gap_pct >= 25.0
    gap_magnitude = "parity" if is_parity else "large" if is_large_gap else "moderate"
    if gap_pct is None:
        gap_magnitude = None

    result = {
        "grouping_column": grouping_column,
        "measure_column": numerical_column,
        "is_temporal": is_temporal,
        "aggregation_method": val_key,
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
        "identical_values": total_groups > 1 and sorted_df[val_key].nunique() == 1,
        "gap_magnitude": gap_magnitude,
        "coefficient_of_variation": cv,
        "group_means": {str(r[grouping_column]): float(r["mean"]) for _, r in grouped.iterrows()}
    }
    if interval:
        result["time_interval"] = interval
        result["time_intervals"] = options
        result["observed_days"] = {str(period): int(days) for period, days in coverage.items()}
        if coverage_note:
            result["coverage_note"] = coverage_note

    # Temporal specific calculations
    if is_temporal and len(grouped) >= 2:
        start_period = str(grouped.iloc[0][grouping_column])
        start_val = float(grouped.iloc[0][val_key])
        end_period = str(grouped.iloc[-1][grouping_column])
        end_val = float(grouped.iloc[-1][val_key])
        net_change = float(end_val - start_val)
        pct_change = None
        if start_val != 0:
            pct_change = float(((end_val - start_val) / abs(start_val)) * 100)

        peak_idx = grouped[val_key].idxmax()
        peak_period = str(grouped.loc[peak_idx, grouping_column])
        peak_val = float(grouped.loc[peak_idx, val_key])

        min_idx = grouped[val_key].idxmin()
        min_period = str(grouped.loc[min_idx, grouping_column])
        min_val = float(grouped.loc[min_idx, val_key])

        peak_to_min_gap = float(peak_val - min_val)
        peak_to_min_pct = None
        if min_val != 0:
            peak_to_min_pct = float(((peak_val - min_val) / abs(min_val)) * 100)

        # Period-over-period shift
        grouped["diff"] = grouped[val_key].diff()
        grouped["abs_diff"] = grouped["diff"].abs()
        max_jump_idx = grouped["abs_diff"].idxmax()
        mean_abs_diff = float(grouped["abs_diff"].mean()) if len(grouped) > 1 else 0.0
        rel_volatility = float(mean_abs_diff / abs(overall_benchmark) * 100) if overall_benchmark else None

        is_stable = pct_change is not None and abs(pct_change) < 3.0
        is_strong_trend = pct_change is not None and abs(pct_change) >= 15.0
        trend_magnitude = "stable" if is_stable else "strong" if is_strong_trend else "moderate"
        if pct_change is None:
            trend_magnitude = None
        is_volatile = rel_volatility is not None and rel_volatility >= 8.0

        largest_jump = None
        if pd.notna(max_jump_idx) and max_jump_idx > 0:
            jump_from = str(grouped.loc[max_jump_idx - 1, grouping_column])
            jump_to = str(grouped.loc[max_jump_idx, grouping_column])
            jump_delta = float(grouped.loc[max_jump_idx, "diff"])
            prev_val = float(grouped.loc[max_jump_idx - 1, val_key])
            jump_pct = None
            if prev_val != 0:
                jump_pct = float((jump_delta / abs(prev_val)) * 100)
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
    finite_pairs = np.isfinite(relationship_data).all(axis=1)
    relationship_data = relationship_data.loc[finite_pairs]

    sample_size = len(relationship_data)
    x_values = relationship_data[x_column]
    y_values = relationship_data[y_column]
    corr = None
    if sample_size >= 2 and x_values.nunique() > 1 and y_values.nunique() > 1:
        c = x_values.corr(y_values)
        if pd.notna(c):
            corr = float(c)

    r2 = None
    strength = None
    direction = None
    if corr is not None:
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
        "correlation": round(corr, 3) if corr is not None else None,
        "r_squared": r2,
        "r_squared_pct": round(r2 * 100, 1) if r2 is not None else None,
        "strength": strength,
        "direction": direction,
        "sample_size": sample_size,
        "x_mean": float(round(relationship_data[x_column].mean(), 2)) if sample_size else None,
        "y_mean": float(round(relationship_data[y_column].mean(), 2)) if sample_size else None,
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
        values = selected_data[column]
        values = values[np.isfinite(values).fillna(False)]
        if values.empty:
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
        skew = describe_distribution_shape(values)

        lower_bound = q1 - (1.5 * iqr)
        upper_bound = q3 + (1.5 * iqr)
        outlier_count = int(((values < lower_bound) | (values > upper_bound)).sum())
        outlier_pct = (outlier_count / count) * 100 if count > 0 else 0.0

        result["distributions"][column] = {
            "values": [
                float(value)
                for value in values
            ]
        }
        result["metrics"][column] = {
            "count": count,
            "mean": mean_val,
            "median": median_val,
            "std": std_val,
            "minimum": vmin,
            "maximum": vmax,
            "q1": q1,
            "q3": q3,
            "iqr": iqr,
            "skew_direction": skew,
            "mean_median_diff": diff,
            "outlier_count": outlier_count,
            "outlier_pct": outlier_pct,
            "lower_bound": lower_bound,
            "upper_bound": upper_bound
        }

    if not result["metrics"]:
        return {"error": "Distribution analysis requires at least one finite numeric value."}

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
        outlier_pct = (outlier_count / count) * 100 if count > 0 else 0.0
        min_outlier = float(outlier_values.min()) if outlier_count > 0 else None
        max_outlier = float(outlier_values.max()) if outlier_count > 0 else None

        result["outliers"][column] = {
            "count": count,
            "minimum": float(values.min()),
            "maximum": float(values.max()),
            "q1": float(q1),
            "q3": float(q3),
            "iqr": float(iqr),
            "lower_bound": float(lower_bound),
            "upper_bound": float(upper_bound),
            "outliers": [
                float(value)
                for value in outlier_values
            ],
            "outlier_count": outlier_count,
            "outlier_pct": outlier_pct,
            "min_outlier": min_outlier,
            "max_outlier": max_outlier
        }

    return result


def execute_multi_goal_analysis(dataframe, selected_goals, trend_intervals=None, primary_goal=None, primary_result=None):
    """
    Executes specific statistical analysis for each selected goal / quick example.
    Supports 1, 2, or 3 goals dynamically.
    For each goal, examines the assigned columns and column data types, executes the
    appropriate analytical method, and returns structured goal results.
    """
    goal_results = []
    if not selected_goals or not isinstance(selected_goals, list):
        return goal_results

    datetime_cols_set = None
    goal_methods = {
        "trend": ("trend", execute_comparative_analysis),
        "comparison": ("comparative", execute_comparative_analysis),
        "desc_freq": ("descriptive", execute_descriptive_analysis),
        "desc_numeric": ("distribution", execute_distribution_analysis),
        "correlation": ("relationship", execute_relationship_analysis),
    }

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

        # Quick Examples already have a validated type and the required columns.
        goal_type = goal.get("analysis_type") if isinstance(goal, dict) else None
        if goal_type == "comparison" and goal.get("visualization_type") == "stacked_proportional_bar":
            from services.visualization_service import execute_stacked_proportional_bar
            goal_result, error = execute_stacked_proportional_bar(dataframe, valid_columns)
            goal_results.append({
                "goal_id": f"goal_{idx + 1}", "label": goal_label, "columns": valid_columns,
                "analysis_type": "proportion", "result": goal_result or {"error": error},
            })
            continue
        if isinstance(goal_type, str) and goal_type in goal_methods:
            analysis_type, execute_goal = goal_methods[goal_type]
            if goal is primary_goal and primary_result is not None:
                goal_result = primary_result.copy()
            elif goal_type == "trend":
                goal_result = execute_goal(dataframe, valid_columns, trend_intervals, goal_label)
            else:
                goal_result = execute_goal(dataframe, valid_columns)
            goal_results.append({
                "goal_id": f"goal_{idx + 1}",
                "label": goal_label,
                "columns": valid_columns,
                "analysis_type": analysis_type,
                "result": goal_result,
            })
            continue

        if datetime_cols_set is None:
            datetime_cols_set = set(detect_datetime_columns(dataframe))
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
            result_payload = execute_comparative_analysis(dataframe, [dt_cols[0], num_cols[0]], trend_intervals, goal_label)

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
