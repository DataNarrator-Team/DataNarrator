import numpy as np
import pandas as pd

from services.dataset_service import infer_column_data_type
from services.explanation_validation import display_decimal_places, format_display_number

import matplotlib
matplotlib.use("Agg")

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.path import Path
from matplotlib.patches import PathPatch
from textwrap import fill, wrap
import io

from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Image,
    Table,
    TableStyle
)
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors

# All visualization types supported by DataNarrator
SUPPORTED_VISUALIZATIONS = [
    "line_chart",
    "area_chart",
    "step_line_chart",
    "vertical_bar_chart",
    "horizontal_bar_chart",
    "lollipop_chart",
    "pie_chart",
    "donut_chart",
    "frequency_bar_chart",
    "stacked_proportional_bar",
    "frequency_histogram",
    "box_plot",
    "density_area_curve",
    "scatter_plot_with_trendline",
    "bubble_chart"
]


# Validate the visualization selected by the AI
def validate_visualization_type(visualization_type):

    if visualization_type not in SUPPORTED_VISUALIZATIONS:

        return {
            "is_valid": False,
            "error": (
                f"Unsupported visualization type: "
                f"{visualization_type}"
            )
        }

    return {
        "is_valid": True,
        "error": None
    }


def visualization_column_counts(dataframe, selected_columns):
    # تحديد الأعمدة الرقمية
    numerical_columns = [
        column
        for column in selected_columns
        if pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
    ]

    # تحديد أعمدة التاريخ حتى لو كانت مخزنة كنصوص
    datetime_columns = []

    for column in selected_columns:
        if column not in numerical_columns and infer_column_data_type(dataframe[column]) == "datetime":
            datetime_columns.append(column)

    # تحديد الأعمدة التصنيفية
    categorical_columns = [
        column
        for column in selected_columns
        if column not in numerical_columns
        and column not in datetime_columns
    ]

    return len(numerical_columns), len(categorical_columns), len(datetime_columns)


# Validate that the visualization is suitable
# for the selected analysis type and columns
def validate_visualization_for_analysis(
    dataframe,
    selected_columns,
    analysis_type,
    visualization_type,
    *,
    column_counts=None,
):
    if column_counts is None:
        column_counts = visualization_column_counts(dataframe, selected_columns)
    numeric_count, categorical_count, datetime_count = column_counts

    is_valid = False

    # Descriptive analysis
    if analysis_type == "descriptive":

        if visualization_type in [
            "frequency_bar_chart",
            "pie_chart",
            "donut_chart"
        ]:
            is_valid = categorical_count > 0

        elif visualization_type in [
            "frequency_histogram",
            "box_plot",
            "density_area_curve"
        ]:
            is_valid = numeric_count > 0

        elif visualization_type in [
            "vertical_bar_chart",
            "horizontal_bar_chart",
            "lollipop_chart"
        ]:
            is_valid = (
                categorical_count > 0
                and numeric_count > 0
            )

    # Comparative analysis
    elif analysis_type == "comparative":

        if numeric_count > 0:

            # المقارنة باستخدام أعمدة التاريخ
            if datetime_count > 0:

                is_valid = visualization_type in [
                    "line_chart",
                    "area_chart",
                    "step_line_chart",
                    "vertical_bar_chart",
                    "horizontal_bar_chart",
                    "lollipop_chart",
                    "box_plot"
                ]

            # المقارنة باستخدام الأعمدة التصنيفية
            elif categorical_count > 0:

                is_valid = visualization_type in [
                    "vertical_bar_chart",
                    "horizontal_bar_chart",
                    "lollipop_chart",
                    "stacked_proportional_bar",
                    "box_plot"
                ]

    # Relationship analysis
    elif analysis_type == "relationship":

        if numeric_count >= 2:

            if visualization_type == (
                "scatter_plot_with_trendline"
            ):
                is_valid = True

            elif visualization_type == "bubble_chart":
                is_valid = numeric_count >= 3

    # Distribution analysis
    elif analysis_type == "distribution":

        if numeric_count > 0:

            is_valid = visualization_type in [
                "frequency_histogram",
                "box_plot",
                "density_area_curve"
            ]

    # Outlier analysis
    elif analysis_type == "outlier":

        if numeric_count > 0:

            is_valid = visualization_type in [
                "box_plot",
                "frequency_histogram"
            ]

    # إرجاع الخطأ إذا كان الرسم غير مناسب
    if not is_valid:

        return {
            "is_valid": False,
            "error": (
                f"Visualization '{visualization_type}' "
                f"is not suitable for "
                f"'{analysis_type}' analysis."
            )
        }

    # إرجاع نجاح التحقق
    if visualization_type in ("pie_chart", "donut_chart", "stacked_proportional_bar"):
        _, error = execute_visualization(dataframe, selected_columns, visualization_type)
        if error:
            return {"is_valid": False, "error": error}

    return {
        "is_valid": True,
        "error": None
    }


# Execute frequency histogram
def execute_frequency_histogram(
    dataframe,
    selected_columns
):

    numerical_columns = [
        column
        for column in selected_columns
        if pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
    ]

    if not numerical_columns:

        return None, (
            "Frequency histogram requires "
            "at least one numerical column."
        )

    histograms = []

    for column in numerical_columns:

        values = (
            dataframe[column]
            .dropna()
            .astype(float)
            .to_numpy()
        )
        values = values[np.isfinite(values)]

        if len(values) == 0:
            continue

        number_of_bins = min(
            10,
            len(np.unique(values))
        )

        if number_of_bins < 1:
            continue

        frequencies, bin_edges = np.histogram(
            values,
            bins=number_of_bins
        )

        bins = []

        for index in range(len(frequencies)):

            bins.append({
                "start": float(
                    bin_edges[index]
                ),
                "end": float(
                    bin_edges[index + 1]
                ),
                "count": int(
                    frequencies[index]
                )
            })

        histograms.append({
            "column": column,
            "bins": bins
        })

    if not histograms:

        return None, (
            "No valid numerical data was found."
        )

    return {
        "visualization_type": "frequency_histogram",
        "histograms": histograms
    }, None


# Execute box plot
def execute_box_plot(
    dataframe,
    selected_columns
):

    # تحديد الأعمدة الرقمية
    numerical_columns = [
        column
        for column in selected_columns
        if pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
    ]

    # تحديد الأعمدة التصنيفية مع استبعاد أعمدة التاريخ
    categorical_columns = [
        column
        for column in selected_columns
        if not pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
        and not pd.api.types.is_datetime64_any_dtype(
            dataframe[column]
        )
        and not pd.api.types.is_datetime64_dtype(
            pd.to_datetime(
                dataframe[column],
                errors="coerce"
            )
        )
    ]

    if not numerical_columns:

        return None, (
            "Box plot requires at least one "
            "numerical column."
        )

    boxes = []

    # تحديد الفئات إذا كان هناك عمود تصنيفي
    if categorical_columns:

        grouping_column = categorical_columns[0]

        for category in dataframe[grouping_column].dropna().unique():

            category_data = dataframe[
                dataframe[grouping_column] == category
            ]

            for column in numerical_columns:

                values = (
                    category_data[column]
                    .dropna()
                    .astype(float)
                )
                values = values[np.isfinite(values)]

                if values.empty:
                    continue

                q1 = values.quantile(0.25)
                median = values.quantile(0.50)
                q3 = values.quantile(0.75)

                iqr = q3 - q1

                lower_bound = q1 - (1.5 * iqr)
                upper_bound = q3 + (1.5 * iqr)

                non_outlier_values = values[
                    (values >= lower_bound)
                    & (values <= upper_bound)
                ]

                outliers = values[
                    (values < lower_bound)
                    | (values > upper_bound)
                ]

                boxes.append({
                    "category": str(category),
                    "column": column,
                    "minimum": float(
                        non_outlier_values.min()
                    ),
                    "q1": float(q1),
                    "median": float(median),
                    "q3": float(q3),
                    "maximum": float(
                        non_outlier_values.max()
                    ),
                    "outliers": [
                        float(value)
                        for value in outliers
                    ]
                })

    else:

        # إنشاء Box Plot واحد لكل عمود رقمي
        for column in numerical_columns:

            values = (
                dataframe[column]
                .dropna()
                .astype(float)
            )
            values = values[np.isfinite(values)]

            if values.empty:
                continue

            q1 = values.quantile(0.25)
            median = values.quantile(0.50)
            q3 = values.quantile(0.75)

            iqr = q3 - q1

            lower_bound = q1 - (1.5 * iqr)
            upper_bound = q3 + (1.5 * iqr)

            non_outlier_values = values[
                (values >= lower_bound)
                & (values <= upper_bound)
            ]

            outliers = values[
                (values < lower_bound)
                | (values > upper_bound)
            ]

            boxes.append({
                "column": column,
                "minimum": float(
                    non_outlier_values.min()
                ),
                "q1": float(q1),
                "median": float(median),
                "q3": float(q3),
                "maximum": float(
                    non_outlier_values.max()
                ),
                "outliers": [
                    float(value)
                    for value in outliers
                ]
            })

    if not boxes:

        return None, (
            "No valid numerical data was found."
        )

    return {
        "visualization_type": "box_plot",
        "boxes": boxes
    }, None


# Execute frequency bar chart
def execute_frequency_bar_chart(
    dataframe,
    selected_columns
):

    categorical_columns = [
        column
        for column in selected_columns
        if not pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
        and not pd.api.types.is_datetime64_any_dtype(
            dataframe[column]
        )
    ]

    if not categorical_columns:

        return None, (
            "Frequency bar chart requires "
            "at least one categorical column."
        )

    charts = []

    for column in categorical_columns:

        value_counts = (
            dataframe[column]
            .dropna()
            .value_counts()
        )

        data = []

        for category, count in value_counts.items():

            data.append({
                "category": str(category),
                "count": int(count)
            })

        charts.append({
            "column": column,
            "data": data
        })

    return {
        "visualization_type": "frequency_bar_chart",
        "charts": charts
    }, None


def execute_frequency_proportions(dataframe, selected_columns, chart_type):
    frequency, error = execute_frequency_bar_chart(dataframe, selected_columns)
    if error:
        return None, error

    charts = []
    for chart in frequency["charts"]:
        if infer_column_data_type(dataframe[chart["column"]]) == "datetime":
            continue
        total = sum(row["count"] for row in chart["data"])
        if total > 0:
            for row in chart["data"]:
                row["percentage"] = row["count"] / total * 100
            charts.append(chart)

    if not charts:
        return None, "Proportions require at least one valid category."
    return {"visualization_type": chart_type, "charts": charts}, None


def execute_pie_chart(dataframe, selected_columns):
    return execute_frequency_proportions(dataframe, selected_columns, "pie_chart")


def execute_donut_chart(dataframe, selected_columns):
    return execute_frequency_proportions(dataframe, selected_columns, "donut_chart")


# Prepare categorical and numerical data
def prepare_categorical_numerical_data(
    dataframe,
    selected_columns,
    aggregation_method="sum"
):

    numerical_columns = [
        column
        for column in selected_columns
        if pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
    ]

    categorical_columns = [
        column
        for column in selected_columns
        if not pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
        and not pd.api.types.is_datetime64_any_dtype(
            dataframe[column]
        )
    ]

    if not categorical_columns:
        return None, None, (
            "At least one categorical column is required."
        )

    if not numerical_columns:
        return None, None, (
            "At least one numerical column is required."
        )

    grouping_column = categorical_columns[0]
    measure_column = numerical_columns[0]

    selected_data = dataframe[
        [grouping_column, measure_column]
    ].dropna()

    grouped_data = (
        selected_data
        .groupby(grouping_column, observed=True)[measure_column]
        .agg(aggregation_method)
        .reset_index()
    )

    grouped_data.columns = [
        "category",
        "value"
    ]

    grouped_data["category"] = (
        grouped_data["category"].astype(str)
    )

    grouped_data["value"] = (
        grouped_data["value"].astype(float)
    )

    return (
        grouped_data,
        {
            "grouping_column": grouping_column,
            "measure_column": measure_column
        },
        None
    )


def execute_comparative_chart(dataframe, selected_columns, chart_type):
    from services.analysis_service import execute_comparative_analysis

    result = execute_comparative_analysis(dataframe, selected_columns)
    return build_comparative_chart(result, chart_type)


def build_comparative_chart(result, chart_type):
    if "error" in result:
        return None, result["error"]

    category = result["grouping_column"]
    aggregation = result["aggregation_method"]
    return {
        "visualization_type": chart_type,
        "category_column": category,
        "value_column": result["measure_column"],
        "aggregation_method": aggregation,
        "aggregation_label": result["aggregation_label"],
        "data": [
            {"category": str(row[category]), "value": row[aggregation]}
            for row in result["comparison"]
        ],
    }, None


def execute_vertical_bar_chart(dataframe, selected_columns):
    return execute_comparative_chart(dataframe, selected_columns, "vertical_bar_chart")


def execute_horizontal_bar_chart(dataframe, selected_columns):
    return execute_comparative_chart(dataframe, selected_columns, "horizontal_bar_chart")


def execute_lollipop_chart(dataframe, selected_columns):
    return execute_comparative_chart(dataframe, selected_columns, "lollipop_chart")


# Execute proportional bar chart
def execute_stacked_proportional_bar(
    dataframe,
    selected_columns
):

    grouped_data, column_info, error = (
        prepare_categorical_numerical_data(
            dataframe,
            selected_columns
        )
    )

    if error:
        return None, error

    measure = dataframe.dropna(subset=[column_info["grouping_column"]])[column_info["measure_column"]].dropna()
    total = grouped_data["value"].sum()
    if (measure < 0).any() or not np.isfinite(total) or total <= 0:
        return None, "Proportions require non-negative values and a finite total greater than zero."

    data = []

    for _, row in grouped_data.iterrows():

        percentage = (
            row["value"] / total
        ) * 100

        data.append({
            "category": str(
                row["category"]
            ),
            "percentage": float(
                percentage
            )
        })

    shares = [row["percentage"] for row in data]
    spread = max(shares) - min(shares)
    balance = "varied"
    # For wording, compare the spread with one equal share of the total.
    if len(shares) > 1 and spread <= 0.2 * (100 / len(shares)):
        balance = "balanced"
    elif max(shares) > 50:
        balance = "majority"
    return {
        "visualization_type": (
            "stacked_proportional_bar"
        ),
        "category_column": column_info[
            "grouping_column"
        ],
        "value_column": column_info[
            "measure_column"
        ],
        "aggregation_method": "sum",
        "aggregation_label": "Share of total",
        "top_contributor": max(data, key=lambda row: row["percentage"]),
        "share_balance": balance,
        "share_spread": spread,
        "smallest_share": min(shares),
        "data": data
    }, None


# Execute line chart
def execute_line_chart(
    dataframe,
    selected_columns
):

    from services.analysis_service import execute_comparative_analysis

    result = execute_comparative_analysis(dataframe, selected_columns)
    return build_trend_chart(result, "line_chart")


def build_trend_chart(result, chart_type):
    if "error" in result:
        return None, result["error"]
    if not result["is_temporal"]:
        return None, "Line chart requires a date column and a numeric measure."

    date_column = result["grouping_column"]
    aggregation = result["aggregation_method"]
    data = [
        {"date": pd.Timestamp(row[date_column]).isoformat(), "value": row[aggregation]}
        for row in result["comparison"]
    ]
    return {
        "visualization_type": chart_type,
        "x_column": date_column,
        "y_column": result["measure_column"],
        "aggregation_method": aggregation,
        "aggregation_label": result["aggregation_label"],
        "time_interval": result.get("time_interval"),
        "time_intervals": result.get("time_intervals", []),
        "coverage_note": result.get("coverage_note"),
        "data": data,
    }, None


# Execute area chart
def execute_area_chart(
    dataframe,
    selected_columns
):

    result, error = execute_line_chart(
        dataframe,
        selected_columns
    )

    if error:
        return None, error

    result["visualization_type"] = "area_chart"

    return result, None


# Execute step line chart
def execute_step_line_chart(
    dataframe,
    selected_columns
):

    result, error = execute_line_chart(
        dataframe,
        selected_columns
    )

    if error:
        return None, error

    result["visualization_type"] = (
        "step_line_chart"
    )

    return result, None


# Execute scatter plot with trendline
def execute_scatter_plot_with_trendline(
    dataframe,
    selected_columns
):

    if len(selected_columns) != 2:

        return None, (
            "Scatter plot with trendline requires "
            "exactly two columns."
        )

    x_column = selected_columns[0]
    y_column = selected_columns[1]

    selected_data = dataframe[
        [x_column, y_column]
    ].dropna()

    if not pd.api.types.is_numeric_dtype(
        selected_data[x_column]
    ):

        return None, (
            f"Column '{x_column}' must be numerical."
        )

    if not pd.api.types.is_numeric_dtype(
        selected_data[y_column]
    ):

        return None, (
            f"Column '{y_column}' must be numerical."
        )

    finite_pairs = np.isfinite(selected_data).all(axis=1)
    selected_data = selected_data.loc[finite_pairs]
    if selected_data.empty:
        return None, "No valid numerical pairs were found."

    x_values = selected_data[x_column].astype(float)
    y_values = selected_data[y_column].astype(float)

    trendline = None
    correlation = None
    if len(selected_data) >= 2 and x_values.nunique() > 1 and y_values.nunique() > 1:
        slope, intercept = np.polyfit(x_values, y_values, 1)
        if np.isfinite(slope) and np.isfinite(intercept):
            trendline = {"slope": float(slope), "intercept": float(intercept)}
        coefficient = x_values.corr(y_values)
        if np.isfinite(coefficient):
            correlation = float(coefficient)

    chart_data = []
    for x_value, y_value in zip(x_values, y_values):
        fitted_value = None
        if trendline is not None:
            fitted_value = trendline["slope"] * x_value + trendline["intercept"]
        chart_data.append({"x": x_value, "y": y_value, "trendline_y": fitted_value})

    return {
        "visualization_type": (
            "scatter_plot_with_trendline"
        ),
        "x_column": x_column,
        "y_column": y_column,
        "correlation": correlation,
        "trendline": trendline,
        "data": chart_data
    }, None


# Execute density area curve
def execute_density_area_curve(
    dataframe,
    selected_columns
):

    numerical_columns = [
        column
        for column in selected_columns
        if pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
    ]

    if not numerical_columns:

        return None, (
            "Density area curve requires "
            "at least one numerical column."
        )

    curves = []

    for column in numerical_columns:

        values = (
            dataframe[column]
            .dropna()
            .astype(float)
            .to_numpy()
        )
        values = values[np.isfinite(values)]

        if len(values) < 2:
            continue

        minimum = float(values.min())
        maximum = float(values.max())

        if minimum == maximum:
            continue

        x_values = np.linspace(
            minimum,
            maximum,
            100
        )

        standard_deviation = np.std(values)

        if standard_deviation == 0:
            continue

        bandwidth = (
            1.06
            * standard_deviation
            * (len(values) ** (-1 / 5))
        )

        if not np.isfinite(bandwidth) or bandwidth <= 0:
            continue

        density_values = []

        for x_value in x_values:

            kernel_values = np.exp(
                -0.5
                * (
                    (x_value - values)
                    / bandwidth
                ) ** 2
            )

            density = (
                kernel_values.sum()
                / (
                    len(values)
                    * bandwidth
                    * np.sqrt(2 * np.pi)
                )
            )

            density_values.append(
                float(density)
            )

        data = []

        for index in range(len(x_values)):

            data.append({
                "x": float(
                    x_values[index]
                ),
                "density": density_values[index]
            })

        curves.append({
            "column": column,
            "data": data
        })

    if not curves:

        return None, (
            "A density curve requires at least two finite, different values in a column."
        )

    return {
        "visualization_type": (
            "density_area_curve"
        ),
        "curves": curves
    }, None


# Execute bubble chart
def execute_bubble_chart(
    dataframe,
    selected_columns
):

    numerical_columns = [
        column
        for column in selected_columns
        if pd.api.types.is_numeric_dtype(
            dataframe[column]
        )
    ]

    if len(numerical_columns) < 3:

        return None, (
            "Bubble chart requires at least "
            "three numerical columns."
        )

    x_column = numerical_columns[0]
    y_column = numerical_columns[1]
    size_column = numerical_columns[2]

    selected_data = dataframe[
        [
            x_column,
            y_column,
            size_column
        ]
    ].dropna()
    finite_rows = np.isfinite(selected_data).all(axis=1)
    # Negative values cannot represent area. Keep zero as a valid size.
    selected_data = selected_data.loc[finite_rows & (selected_data[size_column] >= 0)]

    if selected_data.empty:

        return None, (
            "Bubble chart needs finite coordinates and a finite, non-negative size."
        )

    data = []

    for _, row in selected_data.iterrows():

        data.append({
            "x": float(
                row[x_column]
            ),
            "y": float(
                row[y_column]
            ),
            "size": float(
                row[size_column]
            )
        })

    return {
        "visualization_type": "bubble_chart",
        "x_column": x_column,
        "y_column": y_column,
        "size_column": size_column,
        "data": data
    }, None


# Execute the visualization selected by the AI
def execute_visualization(
    dataframe,
    selected_columns,
    visualization_type
):

    # التحقق من نوع الرسم البياني
    validation_result = (
        validate_visualization_type(
            visualization_type
        )
    )

    if not validation_result["is_valid"]:

        return None, validation_result["error"]

    # Frequency histogram
    if visualization_type == "frequency_histogram":

        return execute_frequency_histogram(
            dataframe,
            selected_columns
        )

    # Box plot
    if visualization_type == "box_plot":

        return execute_box_plot(
            dataframe,
            selected_columns
        )

    # Frequency bar chart
    if visualization_type == "frequency_bar_chart":

        return execute_frequency_bar_chart(
            dataframe,
            selected_columns
        )

    # Pie chart
    if visualization_type == "pie_chart":

        return execute_pie_chart(
            dataframe,
            selected_columns
        )

    # Donut chart
    if visualization_type == "donut_chart":

        return execute_donut_chart(
            dataframe,
            selected_columns
        )

    # Line chart
    if visualization_type == "line_chart":

        return execute_line_chart(
            dataframe,
            selected_columns
        )

    # Area chart
    if visualization_type == "area_chart":

        return execute_area_chart(
            dataframe,
            selected_columns
        )

    # Step line chart
    if visualization_type == "step_line_chart":

        return execute_step_line_chart(
            dataframe,
            selected_columns
        )

    # Vertical bar chart
    if visualization_type == "vertical_bar_chart":

        return execute_vertical_bar_chart(
            dataframe,
            selected_columns
        )

    # Horizontal bar chart
    if visualization_type == "horizontal_bar_chart":

        return execute_horizontal_bar_chart(
            dataframe,
            selected_columns
        )

    # Lollipop chart
    if visualization_type == "lollipop_chart":

        return execute_lollipop_chart(
            dataframe,
            selected_columns
        )

    # Stacked proportional bar
    if visualization_type == "stacked_proportional_bar":

        return execute_stacked_proportional_bar(
            dataframe,
            selected_columns
        )

    # Scatter plot with trendline
    if visualization_type == "scatter_plot_with_trendline":

        return execute_scatter_plot_with_trendline(
            dataframe,
            selected_columns
        )

    # Density area curve
    if visualization_type == "density_area_curve":

        return execute_density_area_curve(
            dataframe,
            selected_columns
        )

    # Bubble chart
    if visualization_type == "bubble_chart":

        return execute_bubble_chart(
            dataframe,
            selected_columns
        )

    return None, (
        f"Visualization '{visualization_type}' "
        f"has not been implemented yet."
    )



# Generate PNG image from visualization data
def export_measure_label(result, column_key):
    column = result[column_key]
    aggregation = result.get("aggregation_label")
    if aggregation and not column.lower().startswith(aggregation.lower() + " "):
        return f"{aggregation} {column}"
    return column


def label_export_categories(ax, categories, horizontal=False, fit_short_labels=False):
    # Keep every value plotted, and space labels on dense axes.
    stride = max(1, (len(categories) + 15) // 16)
    positions = list(range(0, len(categories), stride))
    labels = [fill(str(categories[index]), 26) for index in positions]
    if horizontal:
        ax.set_yticks(positions, labels=labels)
        ax.invert_yaxis()
    else:
        if fit_short_labels and labels:
            points_per_label = ax.figure.get_figwidth() * 72 * 0.8 / len(labels)
            angled = any("\n" in label or len(label) * 6 + 8 > points_per_label for label in labels)
        else:
            angled = len(labels) > 6 or any(len(label) > 14 for label in labels)
        ax.set_xticks(positions, labels=labels, rotation=30 if angled else 0, ha="right" if angled else "center")
    if stride > 1:
        ax.text(0.01, 1.01, f"All {len(categories)} categories plotted. Axis labels are spaced.",
                transform=ax.transAxes, fontsize=8)


def category_colors(series, count):
    # Keep this in sync with categoryColors in frontend/lib/chart-palettes.ts.
    colors = list(dict.fromkeys(color.lower() for color in series))
    if count <= len(colors):
        return colors[:count]
    selected = [tuple(bytes.fromhex(color[1:])) for color in colors]
    anchors = [(18, 26, 62), (190, 72, 16), (15, 138, 119), (190, 54, 148), (87, 129, 38), (62, 102, 188)]
    candidates = [
        tuple((channel * weight + target * (10 - weight)) // 10 for channel, target in zip(base, anchor))
        for weight in (2, 4, 6, 8) for base in selected for anchor in anchors
    ]
    while len(colors) < count and candidates:
        distances = [min(sum((a - b) ** 2 for a, b in zip(candidate, color)) for color in selected)
                     for candidate in candidates]
        best = max(range(len(distances)), key=distances.__getitem__)
        if distances[best] == 0:
            break
        chosen = candidates.pop(best)
        selected.append(chosen)
        colors.append("#" + bytes(chosen).hex())
    return colors


def rounded_bar_outline(ax, x, y, width, height, rx, ry):
    """Round inside the original bar bounds so the encoded value stays exact."""
    x0, x1 = sorted((x, x + width))
    y0, y1 = sorted((y, y + height))
    rx = min(rx, (x1 - x0) / 2)
    ry = min(ry, (y1 - y0) / 2)
    points = [(x0 + rx, y0), (x1 - rx, y0), (x1, y0), (x1, y0 + ry),
              (x1, y1 - ry), (x1, y1), (x1 - rx, y1), (x0 + rx, y1),
              (x0, y1), (x0, y1 - ry), (x0, y0 + ry), (x0, y0), (x0 + rx, y0), (x0 + rx, y0)]
    codes = [Path.MOVETO] + [Path.LINETO, Path.CURVE3, Path.CURVE3] * 4 + [Path.CLOSEPOLY]
    return PathPatch(Path(points, codes), transform=ax.transData)


def round_comparison_bars(ax, bars, values, horizontal=False):
    value_radius = (max(0, *values) - min(0, *values)) * 0.017 if values else 0
    rx, ry = (value_radius, 0.24) if horizontal else (0.24, value_radius)
    for bar in bars:
        bar.set_clip_path(rounded_bar_outline(ax, bar.get_x(), bar.get_y(), bar.get_width(), bar.get_height(), rx, ry))


def category_legend_markers(colors):
    return [Line2D([], [], linestyle="none", marker="o", markersize=6, color=color) for color in colors]


def generate_visualization_png(visualization_result, title=None, *, palette=None, compact=False, show_title=True,
                               background="white", png_width=None):

    if not isinstance(visualization_result, dict):
        raise ValueError("Invalid visualization data.")

    visualization_type = visualization_result.get(
        "visualization_type"
    )

    if visualization_type not in SUPPORTED_VISUALIZATIONS:
        raise ValueError("Unsupported visualization type.")

    primary = palette["primary"] if palette else "#2563eb"
    secondary = palette["secondary"] if palette else "#f97316"
    series = palette["series"] if palette else [primary, secondary]
    size = (4.8, 3.5) if compact else (8.8, 4.5)
    trend_chart = visualization_type in {"line_chart", "area_chart", "step_line_chart"}
    if not show_title and trend_chart:
        size = (9.6, 3.5)
    if png_width is not None:
        size = (png_width, 4.5)
    if visualization_type == "horizontal_bar_chart":
        visible_rows = min(len(visualization_result["data"]), 16)
        height = max(2.15, 0.65 + visible_rows * 0.30)
        size = (png_width or 8.8, height + (0.55 if show_title else 0))
    if visualization_type == "vertical_bar_chart" and not show_title:
        size = (8.8, 3.65)
    if visualization_type == "stacked_proportional_bar":
        width = png_width or (4.8 if compact else 8.8)
        legend_columns = 2 if width < 6 else 3
        categories = [row["category"] for row in visualization_result["data"]]
        height = 1.05
        for start in range(0, len(categories), legend_columns):
            row = categories[start:start + legend_columns]
            lines = max(len(wrap(label, 21)) or 1 for label in row)
            height += 0.34 + 0.16 * (lines - 1)
        size = (width, height)
    fig, ax = plt.subplots(figsize=size, facecolor=background)
    ax.set_facecolor(background)
    ax.set_prop_cycle(color=series)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color("#cbd5e1")
    ax.tick_params(colors="#334155", labelsize=11 if not show_title or png_width is not None else 9)
    ax.tick_params(length=3, width=0.6, color="#cbd5e1")
    if visualization_type not in {"pie_chart", "donut_chart", "stacked_proportional_bar"}:
        grid_axis = "x" if visualization_type == "horizontal_bar_chart" else "y"
        ax.set_axisbelow(True)
        ax.grid(axis=grid_axis, color="#dce4ed", linestyle=(0, (3, 4)), linewidth=0.65, alpha=0.7)

    try:

        # Line, area, and step line charts
        if visualization_type in [
            "line_chart",
            "area_chart",
            "step_line_chart"
        ]:

            data = visualization_result["data"]

            x = [pd.Timestamp(item["date"]).to_pydatetime() for item in data]
            y = [item["value"] for item in data]
            interval = visualization_result.get("time_interval")
            locator = mdates.AutoDateLocator(minticks=3, maxticks=8)
            ax.xaxis.set_major_locator(locator)
            ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
            if not show_title or png_width is not None:
                ax.margins(x=0.015)
            dense = len(y) > 500
            line_style = {"linewidth": 0.65 if dense else 1.7, "alpha": 0.68 if dense else 1, "color": primary}

            if visualization_type == "line_chart":
                ax.plot(x, y, **line_style)

            elif visualization_type == "area_chart":
                ax.fill_between(x, y, alpha=0.13, color=primary)
                ax.plot(x, y, **line_style)

            else:
                ax.step(x, y, where="post", **line_style)

            peak = y.index(max(y))
            ax.scatter([x[peak]], [y[peak]], s=22, facecolor=background, edgecolor=secondary, zorder=3)

            ax.set_xlabel(
                visualization_result["x_column"] + (f" ({interval.title()})" if interval else "")
            )
            ax.set_ylabel(export_measure_label(visualization_result, "y_column"))
            if visualization_result.get("coverage_note") and show_title:
                ax.set_xlabel(ax.get_xlabel() + "\n" + fill(visualization_result["coverage_note"], 58))

        # Vertical bar chart
        elif visualization_type == "vertical_bar_chart":

            data = visualization_result["data"]

            categories = [
                item["category"] for item in data
            ]

            values = [
                item["value"] for item in data
            ]

            bars = ax.bar(range(len(values)), values, width=0.60, color=[secondary] + [primary] * (len(values) - 1))
            if len(values) <= 12:
                ax.margins(y=0.15)
                places = display_decimal_places(values)
                ax.bar_label(bars, labels=[format_display_number(value, places) for value in values], padding=3)
            label_export_categories(ax, categories, fit_short_labels=not show_title)
            ax.axhline(0, color="#64748b", linewidth=0.8)
            round_comparison_bars(ax, bars, values)
            ax.set_ylabel(export_measure_label(visualization_result, "value_column"))

        # Horizontal bar chart
        elif visualization_type == "horizontal_bar_chart":

            data = visualization_result["data"]

            categories = [
                item["category"] for item in data
            ]

            values = [
                item["value"] for item in data
            ]

            bars = ax.barh(range(len(values)), values, height=0.43, color=[secondary] + [primary] * (len(values) - 1))
            if len(values) <= 12:
                ax.margins(x=0.15)
                places = display_decimal_places(values)
                ax.bar_label(bars, labels=[format_display_number(value, places) for value in values], padding=3)
            label_export_categories(ax, categories, horizontal=True)
            ax.axvline(0, color="#64748b", linewidth=0.8)
            round_comparison_bars(ax, bars, values, horizontal=True)
            ax.set_xlabel(export_measure_label(visualization_result, "value_column"))

        # Lollipop chart
        elif visualization_type == "lollipop_chart":

            data = visualization_result["data"]

            categories = [
                item["category"] for item in data
            ]

            values = [
                item["value"] for item in data
            ]

            positions = np.arange(len(categories))

            ax.vlines(
                positions,
                0,
                values,
                colors=[secondary] + [primary] * (len(values) - 1),
                linewidth=1.6,
            )

            ax.scatter(
                positions,
                values,
                color=[secondary] + [primary] * (len(values) - 1),
                s=38,
            )
            if len(values) <= 12:
                ax.margins(y=0.15)
                places = display_decimal_places(values)
                for position, value in zip(positions, values):
                    ax.annotate(format_display_number(value, places), (position, value), xytext=(0, 5 if value >= 0 else -5),
                                textcoords="offset points", ha="center", va="bottom" if value >= 0 else "top")

            label_export_categories(ax, categories)
            ax.axhline(0, color="#64748b", linewidth=0.8)
            ax.set_ylabel(export_measure_label(visualization_result, "value_column"))

        # Pie and donut charts
        elif visualization_type in [
            "pie_chart",
            "donut_chart"
        ]:

            chart = visualization_result["charts"][0]

            values = [
                item["count"] for item in chart["data"]
            ]

            if not values:
                raise ValueError("No chart data available.")

            colors = category_colors(series, len(values))
            wedge_style = {"edgecolor": background, "linewidth": 0.7}
            if visualization_type == "donut_chart":
                wedge_style["width"] = 0.31
            ax.pie(values, colors=colors, wedgeprops=wedge_style, startangle=90, counterclock=False)
            labels = [f"{fill(row['category'], 27)} ({format_display_number(row['percentage'])}%)" for row in chart["data"]]
            if visualization_type == "donut_chart":
                ax.text(0, 0, f"{format_display_number(chart['data'][0]['percentage'])}%", ha="center", va="center")
            ax.legend(category_legend_markers([colors[i % len(colors)] for i in range(len(values))]), labels,
                      title=fill(chart["column"], 25), loc="center left", bbox_to_anchor=(0.98, 0.5),
                      frameon=False, fontsize=10 if compact else 9)

        # Frequency bar chart
        elif visualization_type == "frequency_bar_chart":

            chart = visualization_result["charts"][0]

            categories = [
                item["category"] for item in chart["data"]
            ]

            counts = [
                item["count"] for item in chart["data"]
            ]

            bars = ax.bar(range(len(counts)), counts, width=0.60, color=[secondary] + [primary] * (len(counts) - 1))
            round_comparison_bars(ax, bars, counts)
            label_export_categories(ax, categories)
            ax.set_ylabel("Frequency")

        # Stacked proportional bar
        elif visualization_type == "stacked_proportional_bar":

            data = visualization_result["data"]

            categories = [
                item["category"] for item in data
            ]

            percentages = [
                item["percentage"] for item in data
            ]

            left = 0
            colors = category_colors(series, len(data))
            outline = rounded_bar_outline(ax, 0, -0.08, 100, 0.16, 0.85, 0.08)

            for index, (category, percentage) in enumerate(zip(categories, percentages)):
                share_label = f"{format_display_number(percentage)}%"
                bars = ax.barh(
                    [0],
                    [percentage],
                    left=left, height=0.16, color=colors[index % len(colors)],
                    label=f"{fill(category, 21)} ({share_label})",
                )
                bars[0].set_clip_path(outline)

                left += percentage

            ax.set_xlim(0, 100)
            ax.set_ylim(-0.23, 0.23)
            ax.set_yticks([])
            ax.set_xticks([])
            ax.spines[["left", "bottom"]].set_visible(False)
            _, labels = ax.get_legend_handles_labels()
            handles = category_legend_markers([colors[i % len(colors)] for i in range(len(data))])
            order = [index for column in range(legend_columns)
                     for index in range(column, len(labels), legend_columns)]
            ax.legend([handles[index] for index in order], [labels[index] for index in order],
                      loc="upper center", bbox_to_anchor=(0.5, 0.02),
                      ncol=legend_columns, frameon=False, fontsize=9)

        # Frequency histogram
        elif visualization_type == "frequency_histogram":

            histogram = visualization_result["histograms"][0]

            bins = histogram["bins"]

            centers = [
                (item["start"] + item["end"]) / 2
                for item in bins
            ]

            widths = [
                item["end"] - item["start"]
                for item in bins
            ]

            counts = [
                item["count"] for item in bins
            ]

            ax.bar(
                centers,
                counts,
                width=widths,
                align="center",
                edgecolor=background,
                linewidth=0.7,
                color=primary,
                alpha=0.76,
            )

            ax.set_xlabel(histogram["column"])
            ax.set_ylabel("Frequency")

        # Box plot
        elif visualization_type == "box_plot":

            boxes = visualization_result["boxes"]

            if not boxes:
                raise ValueError("No box plot data available.")

            box_data = []

            labels = []

            for item in boxes:

                box_data.append({
                    "label": item.get(
                        "category",
                        item["column"]
                    ),
                    "whislo": item["minimum"],
                    "q1": item["q1"],
                    "med": item["median"],
                    "q3": item["q3"],
                    "whishi": item["maximum"],
                    "fliers": item["outliers"]
                })

                labels.append(
                    item.get("category", item["column"])
                )

            ax.bxp(
                box_data,
                showfliers=True,
                patch_artist=True,
                orientation="horizontal",
                boxprops={"facecolor": matplotlib.colors.to_rgba(primary, 0.14), "edgecolor": primary, "linewidth": 1.3},
                whiskerprops={"color": "#64748b", "linestyle": "--"},
                capprops={"color": "#64748b"},
                medianprops={"color": secondary, "linewidth": 2},
                flierprops={"markeredgecolor": secondary, "markerfacecolor": secondary, "markersize": 3},
            )

            ax.set_yticks(range(1, len(labels) + 1), labels=[fill(label, 26) for label in labels])
            ax.set_xlabel("Value")
            ax.grid(False, axis="y")
            ax.grid(True, axis="x", color="#dce4ed", linestyle="--", linewidth=0.65)

        # Density area curve
        elif visualization_type == "density_area_curve":

            for curve in visualization_result["curves"]:

                data = curve["data"]

                x = [
                    item["x"] for item in data
                ]

                density = [
                    item["density"] for item in data
                ]

                line, = ax.plot(
                    x,
                    density,
                    label=curve["column"],
                    linewidth=1.6,
                )

                ax.fill_between(
                    x,
                    density,
                    alpha=0.13,
                    color=line.get_color()
                )

            ax.set_xlabel(visualization_result["curves"][0]["column"] if len(visualization_result["curves"]) == 1 else "Value")
            ax.set_ylabel("Density")
            ax.legend(frameon=False)

        # Scatter plot with trendline
        elif visualization_type == "scatter_plot_with_trendline":

            data = visualization_result["data"]

            x = [
                item["x"] for item in data
            ]

            y = [
                item["y"] for item in data
            ]

            dense = len(x) >= 2000
            ax.scatter(x, y, label="Observations", s=4 if dense else 15, alpha=0.23 if dense else 0.64,
                       color=primary, linewidths=0)
            trendline = visualization_result.get("trendline")
            if trendline and x:
                endpoints = [min(x), max(x)]
                fitted = [trendline["slope"] * value + trendline["intercept"] for value in endpoints]
                ax.plot(endpoints, fitted, label="Fitted regression line", linestyle="--", color=secondary)

            ax.set_xlabel(
                visualization_result["x_column"]
            )

            ax.set_ylabel(
                visualization_result["y_column"]
            )

            ax.legend(frameon=False)

        # Bubble chart
        elif visualization_type == "bubble_chart":

            data = visualization_result["data"]

            x = [
                item["x"] for item in data
            ]

            y = [
                item["y"] for item in data
            ]

            sizes = np.array([
                item["size"] for item in data
            ], dtype=float)

            # تحويل أحجام الفقاعات إلى قيم مناسبة للرسم
            sizes = np.abs(sizes)

            if len(sizes) > 0 and sizes.max() > 0:
                sizes = (
                    sizes / sizes.max()
                ) * 500

            ax.scatter(
                x,
                y,
                s=sizes,
                alpha=0.34 if len(x) > 500 else 0.54,
                color=primary,
                linewidths=0,
            )
            ax.margins(x=0.08, y=0.10)

            ax.set_xlabel(
                visualization_result["x_column"] + "\nBubble area: " + visualization_result["size_column"]
            )

            ax.set_ylabel(
                visualization_result["y_column"]
            )

        # إعداد عنوان الرسم
        chart_label = visualization_type.replace("_", " ").title()
        if png_width is not None:
            heading = fill(title or chart_label, 34 if png_width < 6 else 65)
            if visualization_type == "stacked_proportional_bar" and visualization_result.get("value_column"):
                heading += "\nShare of total " + visualization_result["value_column"]
            ax.set_title(heading, fontsize=15, pad=14)
            if visualization_type == "horizontal_bar_chart":
                ax.set_ylabel(visualization_result.get("category_column", ""))
            elif visualization_type in {"vertical_bar_chart", "lollipop_chart"}:
                ax.set_xlabel(visualization_result["category_column"])
            elif visualization_type == "frequency_bar_chart":
                ax.set_xlabel(visualization_result["charts"][0]["column"])
        elif show_title:
            ax.set_title(fill(title, 65) + "\n" + chart_label if title else chart_label)

        # تحسين ترتيب العناصر
        if not show_title or png_width is not None:
            ax.xaxis.label.set_size(12)
            ax.yaxis.label.set_size(12)
            legend = ax.get_legend()
            if legend:
                for label in legend.get_texts():
                    label.set_fontsize(11)
                legend.get_title().set_fontsize(11)
        fig.tight_layout(pad=0.6 if not show_title else 1.08)

        # حفظ الصورة مؤقتًا في الذاكرة
        image_buffer = io.BytesIO()

        fig.savefig(
            image_buffer,
            format="png",
            dpi=300 if png_width is not None else 150,
            bbox_inches="tight",
        )

        image_buffer.seek(0)

        return image_buffer

    finally:

        # إغلاق الرسم لتحرير الذاكرة
        plt.close(fig)
