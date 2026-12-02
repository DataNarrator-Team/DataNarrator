import os
import json
import math
import re
import concurrent.futures

import pandas as pd
from dotenv import load_dotenv
from google import genai

from services.explanation_validation import validate_explanation

from services.visualization_service import (
    SUPPORTED_VISUALIZATIONS, execute_stacked_proportional_bar
)

from services.dataset_service import (
    detect_datetime_columns,
    normalize_missing_values,
    read_saved_dataset,
    infer_column_data_type
)

# Load Gemini API key from .env file
load_dotenv()

GEMINI_API_KEY = os.getenv(
    "GEMINI_API_KEY"
)

GEMINI_MODEL = "gemini-3.6-flash"

# Initialize Gemini client only when an API key is available.
# Without a key the backend still starts, and the local fallback results are used.
if GEMINI_API_KEY:
    client = genai.Client(api_key=GEMINI_API_KEY)
else:
    client = None
    print("[AI] GEMINI_API_KEY is not set. Local fallback results will be used.")


# Return the Gemini client, or raise a clear error when it is not configured.
# Every caller already catches errors and switches to its local fallback.
def get_gemini_client():
    if client is None:
        raise RuntimeError("Gemini is not configured (GEMINI_API_KEY is missing).")
    return client


# Supported analysis types
SUPPORTED_ANALYSIS_TYPES = [
    "descriptive",
    "comparative",
    "relationship",
    "distribution",
    "outlier"
]


# ============================================================
# Dataset Context
# ============================================================

# Get dataset information for AI recommendation
def get_dataset_context(file_path):

    if file_path.endswith(".csv"):

        dataframe = pd.read_csv(
            file_path
        )

    elif file_path.endswith(
        (".xlsx", ".xls")
    ):

        dataframe = read_saved_dataset(
            file_path
        )

  
    else:

        raise ValueError(
            "Unsupported file format"
        )

    # توحيد Missing Values في نسخة من البيانات
    dataframe = normalize_missing_values(dataframe)

    context = {

        "columns": dataframe.columns.tolist(),
        "data_types": (
            dataframe.dtypes.astype(str).to_dict()
        ),
        "sample_data": (
            dataframe.head(20)
            .to_dict(orient="records")
        )
    }

    return context


# ============================================================
# AI Column Recommendation
# ============================================================

# Build prompt for AI column recommendation
def build_column_recommendation_prompt(
    context
):

    prompt = f"""
You are a data analysis assistant for DataNarrator.

Your task is to recommend the most suitable columns
for data analysis.

Dataset columns:
{context["columns"]}

Data types:
{context["data_types"]}

First 20 rows:
{context["sample_data"]}

Recommend:

1. One suitable grouping column, if applicable.
2. One or more suitable measure columns.
3. A short reason for your recommendation.

Return JSON only.

Return exactly this structure:

{{
    "grouping_column": "...",
    "measure_columns": [
        "..."
    ],
    "reason": "..."
}}
"""

    return prompt


# Send column recommendation request to Gemini
def get_ai_column_recommendation(
    prompt
):

    response = get_gemini_client().models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt
    )

    if not response or not response.text:

        raise ValueError(
            "Gemini returned an empty response"
        )

    return response.text


# Parse AI column recommendation
def parse_ai_column_recommendation(
    response_text
):

    if not response_text:

        raise ValueError(
            "Gemini returned an empty response"
        )

    cleaned_text = response_text.strip()

    if cleaned_text.startswith(
        "```json"
    ):

        cleaned_text = cleaned_text[7:]

    elif cleaned_text.startswith(
        "```"
    ):

        cleaned_text = cleaned_text[3:]

    if cleaned_text.endswith("```"):

        cleaned_text = cleaned_text[:-3]

    cleaned_text = cleaned_text.strip()

    try:

        return json.loads(
            cleaned_text
        )

    except json.JSONDecodeError:

        raise ValueError(
            "Gemini returned an invalid JSON response"
        )


# Validate AI-recommended columns
def validate_ai_column_recommendation(
    recommendation,
    available_columns
):

    grouping_column = (
        recommendation.get(
            "grouping_column"
        )
    )

    measure_columns = (
        recommendation.get(
            "measure_columns",
            []
        )
    )

    if grouping_column:

        if grouping_column not in available_columns:

            raise ValueError(
                "AI recommended an invalid "
                "grouping column"
            )

    if not isinstance(
        measure_columns,
        list
    ):

        raise ValueError(
            "measure_columns must be a list"
        )

    for column in measure_columns:

        if column not in available_columns:

            raise ValueError(
                "AI recommended an invalid "
                "measure column"
            )

    return True


# Get and validate AI column recommendation
def get_validated_ai_column_recommendation(
    prompt,
    available_columns
):

    response_text = (
        get_ai_column_recommendation(
            prompt
        )
    )

    recommendation = (
        parse_ai_column_recommendation(
            response_text
        )
    )

    validate_ai_column_recommendation(
        recommendation,
        available_columns
    )

    return recommendation

# ============================================================
# AI Quick Examples
# ============================================================

# Get dataset context for Quick Examples
def get_quick_examples_context(dataframe, inferred_types=None):
    columns_info = []

    for position, column in enumerate(dataframe.columns):
        values = dataframe.iloc[:, position]
        inferred_type = inferred_types[position] if inferred_types is not None else infer_column_data_type(values)
        columns_info.append({
            "name": str(column),
            "data_type": str(values.dtype),
            "analysis_role": inferred_type if inferred_type in ("datetime", "numeric") else "category",
        })

    # استخراج عينة صغيرة من البيانات
    sample_data = []

    for _, row in normalize_missing_values(dataframe.head(10)).iterrows():

        sample_row = {}

        for position, column in enumerate(dataframe.columns):

            value = row.iloc[position]

            if pd.isna(value):
                value = None

            elif hasattr(value, "isoformat"):
                value = value.isoformat()

            elif hasattr(value, "item"):
                value = value.item()

            sample_row[str(column)] = value

        sample_data.append(sample_row)

    return {
        "columns": columns_info,
        "sample_data": sample_data
    }


# Build prompt for AI Quick Examples
def build_quick_examples_prompt(context):

    prompt = f"""
You are a data analysis assistant for DataNarrator.

Your task is to generate up to 3 useful analytical
examples based on the provided dataset.

Dataset columns and data types:
{context["columns"]}

Sample data:
{context["sample_data"]}

Instructions:

- Generate up to 3 different analytical goals. Return fewer if needed.
- Each goal must be relevant to the actual dataset.
- Use simple language understandable by beginners.
- Each goal must represent a meaningful analysis.
- Select only columns that exist in the dataset.
- Use the exact column names provided.
- Each goal must include one or more relevant columns.
- Include only the columns needed for its analysis type.
- Use trend for a date and a numeric column, comparison for a category and a numeric column,
  desc_freq for one category, desc_numeric for one numeric column, or correlation for two numeric columns.
- Do not invent column names.
- For comparison goals, describe the average per group. Do not promise totals or sums.
- For a share-of-total goal with a category and a non-negative measure, use comparison with
  visualization_type set to stacked_proportional_bar and describe the share rather than an average.
- Avoid repeating the same analytical goal.
- Keep labels short and hints easy to understand.

Return JSON only.

- The quick_examples array can contain 0 to 3 objects.
- Every object must include label, hint, columns, and analysis_type.

Use exactly this structure:

{{
    "quick_examples": [
        {{
            "label": " Sales Trends",
            "hint": "Explore how sales change over time.",
            "columns": ["Order Date", "Sales"],
            "analysis_type": "trend"
        }}
    ]
}}
"""

    return prompt

# Send Quick Examples request to Gemini with timeout
def generate_content_with_deadline(prompt, timeout, config=None):
    options = {**(config or {}), "http_options": {"timeout": max(1, round(timeout * 1000))}}
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(
            get_gemini_client().models.generate_content, model=GEMINI_MODEL, contents=prompt, config=options
        )
        return future.result(timeout=timeout)
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


def get_ai_quick_examples(prompt, timeout=8.0):
    try:
        response = generate_content_with_deadline(
            prompt, timeout, {"response_mime_type": "application/json", "temperature": 0.3}
        )

        if not response or not response.text:
            return None, "Gemini returned an empty response"

        return response.text, None

    except concurrent.futures.TimeoutError:
        print(f"[AI Quick Examples] Gemini request timed out after {timeout} seconds.")
        return None, "Gemini request timed out"

    except Exception as error:
        error_message = str(error)
        print(f"[AI Quick Examples] Gemini request failed: {error_message}")

        if (
            "429" in error_message
            or "RESOURCE_EXHAUSTED" in error_message
        ):
            return (
                None,
                "Gemini quota has been exceeded. "
                "Please try again later."
            )

        if (
            "503" in error_message
            or "UNAVAILABLE" in error_message
        ):
            return (
                None,
                "Gemini service is temporarily unavailable. "
                "Please try again later."
            )

        return None, f"Gemini request failed: {error_message}"

# Parse Quick Examples response
def parse_ai_quick_examples(response_text):

    if not response_text:

        return None, "Gemini returned an empty response"

    cleaned_text = response_text.strip()

    if cleaned_text.startswith("```json"):
        cleaned_text = cleaned_text[7:]

    elif cleaned_text.startswith("```"):
        cleaned_text = cleaned_text[3:]

    if cleaned_text.endswith("```"):
        cleaned_text = cleaned_text[:-3]

    try:

        result = json.loads(cleaned_text.strip())

        return result, None

    except json.JSONDecodeError:

        return None, "Gemini returned an invalid JSON response"


# Validate Quick Examples returned by Gemini
def validate_ai_quick_examples(result, dataframe, roles_by_column=None):
    examples = result.get("quick_examples") if isinstance(result, dict) else None
    if not isinstance(examples, list):
        return []

    validated = []
    used_combinations = set()
    used_labels = set()
    if roles_by_column is None:
        roles_by_column = {}
    for example in examples:
        if not isinstance(example, dict):
            continue
        label = example.get("label")
        hint = example.get("hint")
        if (
            not isinstance(label, str) or not label.strip()
            or not isinstance(hint, str) or not hint.strip()
            or not isinstance(example.get("analysis_type"), str)
        ):
            continue
        try:
            candidate = {**example, "label": label.strip(), "hint": hint.strip()}
            goal, = validate_selected_goals(
                dataframe, dataframe.columns, [candidate], roles_by_column=roles_by_column
            )
        except ValueError:
            continue

        combination = (goal["analysis_type"], goal.get("visualization_type"), tuple(sorted(goal["columns"])))
        label_key = goal["label"].casefold()
        if combination in used_combinations or label_key in used_labels:
            continue

        used_combinations.add(combination)
        used_labels.add(label_key)
        validated.append(goal)
        if len(validated) == 3:
            break

    return validated


# Rule-Based Fallback: Generate up to 3 Quick Examples dynamically from dataset columns
# Words that mark a money or amount column (preferred as the main measure)
MAIN_MEASURE_WORDS = ["spend", "revenue", "sales", "price", "amount", "total"]
# Words that mark values that can be added up, so a "share of total" makes sense
SUMMABLE_MEASURE_WORDS = ["spend", "revenue", "sales", "amount", "total", "cost",
                          "profit", "quantity", "qty", "count", "units"]


def choose_main_measure(numeric_cols):
    """Prefer a money or amount column (for example total_spend) as the main measure."""
    for column in reversed(numeric_cols):
        if any(word in column.lower() for word in MAIN_MEASURE_WORDS):
            return column
    return numeric_cols[-1]


def is_summable_measure(column):
    """A share of the total only makes sense for values like sales or quantity, not ratings or days."""
    return any(word in column.lower() for word in SUMMABLE_MEASURE_WORDS)


def generate_fallback_quick_examples(file_path=None, dataframe=None, inferred_types=None, roles_by_column=None):
    """
    Generate up to 3 valid rule-based Quick Examples based on column types and available data.
    Acts as a reliable fallback when the AI service fails, times out, or returns empty.
    
    Simple rules:
    - Numeric + Datetime: Trends Over Time (e.g. Sales Trends Over Time)
    - Numeric + Categorical: Comparison (e.g. Compare Sales by Category)
    - Single Numeric: Distribution (e.g. Distribution of Age)
    - 2+ Numeric: Correlation / Relationship (e.g. Age vs Total Spend)
    - Categorical: Frequency Distribution (e.g. Distribution of Status)
    - Identifier: Summary Overview (e.g. Overview of Customer ID)
    """
    if dataframe is None:
        if not file_path:
            return []
        dataframe = read_saved_dataset(file_path)
        if dataframe is None:
            return []

    numeric_cols = []
    datetime_cols = []
    categorical_cols = []
    identifier_cols = []

    for position, col in enumerate(dataframe.columns):
        col_str = str(col)
        col_data = dataframe.iloc[:, position]
        inferred = inferred_types[position] if inferred_types is not None else infer_column_data_type(col_data, column_name=col_str)

        if inferred == "numeric":
            numeric_cols.append(col_str)
        elif inferred == "datetime":
            datetime_cols.append(col_str)
        elif inferred == "identifier":
            identifier_cols.append(col_str)
        elif inferred in ["text", "categorical", "boolean"]:
            categorical_cols.append(col_str)

    examples = []
    used_combinations = set()
    if roles_by_column is None:
        roles_by_column = {}

    def add_example(label, hint, cols, visualization_type=None):
        if len(examples) >= 3:
            return
        key = tuple(sorted(cols))
        if visualization_type:
            key = (*key, visualization_type)
        if key in used_combinations:
            return
        candidate = {"label": label.strip(), "hint": hint, "columns": cols}
        if visualization_type:
            candidate["visualization_type"] = visualization_type
        try:
            goal, = validate_selected_goals(
                dataframe, dataframe.columns, [candidate], roles_by_column=roles_by_column
            )
        except ValueError:
            return
        used_combinations.add(key)
        examples.append(goal)

    # Rule 1: Numeric + Date -> Trend over time
    if numeric_cols and datetime_cols:
        metric_col = choose_main_measure(numeric_cols)
        date_col = datetime_cols[0]
        m_clean = metric_col.replace("_", " ").title()
        add_example(
            label=f" {m_clean} Trends Over Time",
            hint=f"Explore how {m_clean} changes over time.",
            cols=[metric_col, date_col]
        )

    # Rule 2: Numeric + Categorical -> Compare values across categories
    if numeric_cols and categorical_cols:
        num = choose_main_measure(numeric_cols)
        cat = categorical_cols[0]
        num_clean = num.replace("_", " ").title()
        cat_clean = cat.replace("_", " ").title()
        add_example(
            label=f" Compare {num_clean} by {cat_clean}",
            hint=f"Compare {num_clean} across different {cat_clean} groups.",
            cols=[num, cat]
        )
        if is_summable_measure(num):
            add_example(
                label=f"{cat_clean}'s Share of {num_clean}",
                hint=f"See how much each {cat_clean} contributes to total {num_clean}.",
                cols=[num, cat],
                visualization_type="stacked_proportional_bar",
            )

    # Rule 3: Single Numeric -> Distribution
    if numeric_cols and len(examples) < 3:
        unused_nums = [c for c in numeric_cols if (c,) not in used_combinations]
        chosen_num = unused_nums[0] if unused_nums else numeric_cols[0]
        n_clean = chosen_num.replace("_", " ").title()
        add_example(
            label=f" Distribution of {n_clean}",
            hint=f"Analyze the distribution and spread of {n_clean}.",
            cols=[chosen_num]
        )

    # Rule 4: 2+ Numeric -> Relationship / Correlation
    if len(numeric_cols) >= 2 and len(examples) < 3:
        num1, num2 = numeric_cols[0], numeric_cols[1]
        n1_clean = num1.replace("_", " ").title()
        n2_clean = num2.replace("_", " ").title()
        add_example(
            label=f" {n1_clean} vs {n2_clean}",
            hint=f"Analyze the relationship between {n1_clean} and {n2_clean}.",
            cols=[num1, num2]
        )

    # Rule 5: Categorical -> Frequency / Distribution
    if categorical_cols and len(examples) < 3:
        unused_cats = [c for c in categorical_cols if (c,) not in used_combinations]
        chosen_cat = unused_cats[0] if unused_cats else categorical_cols[0]
        c_clean = chosen_cat.replace("_", " ").title()
        add_example(
            label=f" Distribution of {c_clean}",
            hint=f"Explore the frequency and breakdown of {c_clean}.",
            cols=[chosen_cat]
        )

    # Rule 6: Additional numeric distribution if space remains
    if len(examples) < 3 and len(numeric_cols) > 1:
        for num in numeric_cols:
            if len(examples) >= 3:
                break
            n_clean = num.replace("_", " ").title()
            add_example(
                label=f" Distribution of {n_clean}",
                hint=f"Analyze the distribution and spread of {n_clean}.",
                cols=[num]
            )

    # Rule 7: Additional categorical breakdown if space remains
    if len(examples) < 3 and len(categorical_cols) > 1:
        for cat in categorical_cols:
            if len(examples) >= 3:
                break
            c_clean = cat.replace("_", " ").title()
            add_example(
                label=f" Breakdown of {c_clean}",
                hint=f"Explore the breakdown of {c_clean}.",
                cols=[cat]
            )

    # Rule 8: If only Identifier columns exist, provide simple descriptive overview
    if len(examples) < 3 and not numeric_cols and not categorical_cols and identifier_cols:
        for id_col in identifier_cols:
            if len(examples) >= 3:
                break
            id_clean = id_col.replace("_", " ").title()
            add_example(
                label=f" Overview of {id_clean}",
                hint=f"Review unique records and count of {id_clean}.",
                cols=[id_col]
            )

    return examples


# Generate Quick Examples with AI and automatic Rule-Based Fallback
def generate_ai_quick_examples(file_path):
    """Return compatible AI examples, or use the validated rule-based fallback."""
    dataframe = read_saved_dataset(file_path)
    if dataframe is None:
        return [], "Dataset could not be read."

    inferred_types = [
        infer_column_data_type(dataframe.iloc[:, position])
        for position in range(len(dataframe.columns))
    ]
    roles_by_column = {}
    for column, inferred_type in zip(dataframe.columns, inferred_types):
        role = inferred_type if inferred_type in ("datetime", "numeric") else "category"
        roles_by_column.setdefault(column, role)

    try:
        context = get_quick_examples_context(dataframe, inferred_types)
        response_text, error = get_ai_quick_examples(build_quick_examples_prompt(context))
        if not error and response_text:
            result, parse_error = parse_ai_quick_examples(response_text)
            valid_response = isinstance(result, dict) and isinstance(result.get("quick_examples"), list)
            if valid_response:
                examples = validate_ai_quick_examples(result, dataframe, roles_by_column)
                if examples:
                    return examples, None
            else:
                error = parse_error or "Gemini returned an invalid Quick Examples response."
        print("[Quick Examples] No usable AI examples. Activating fallback.")
    except Exception as exc:
        print(f"[Quick Examples] Unexpected error in AI generation: {exc}. Activating fallback.")
        error = "Quick Examples provider failed."

    examples = generate_fallback_quick_examples(
        dataframe=dataframe, inferred_types=inferred_types, roles_by_column=roles_by_column
    )
    return examples, None if examples else error


# دمج الأعمدة من الأمثلة المختارة بدون تكرار
def merge_selected_quick_example_columns(quick_examples, selected_indices):

    selected_columns = []

    for index in selected_indices:

        if not isinstance(index, int) or index < 0 or index >= len(quick_examples):
            raise ValueError("Invalid quick example selection.")

        columns = quick_examples[index]["columns"]

        for column in columns:

            if column not in selected_columns:
                selected_columns.append(column)

    if not selected_columns:
        raise ValueError("Please select at least one quick example.")

    return selected_columns

# ============================================================
# Analysis Context
# ============================================================
# Get context for AI analysis recommendation
def get_analysis_context(
    file_path,
    selected_columns,
    dataframe=None,
    roles_by_column=None,
):

    if dataframe is None and file_path.endswith(".csv"):

        dataframe = pd.read_csv(
            file_path
        )

    elif dataframe is None and file_path.endswith(
        (".xlsx", ".xls")
    ):

        dataframe = read_saved_dataset(
            file_path
        )

    elif dataframe is None:

        raise ValueError(
            "Unsupported file format"
        )

      # توحيد Missing Values في نسخة من البيانات
    selected_data = dataframe[
        selected_columns
    ].copy()

    # Detect columns that represent dates
    datetime_columns = detect_datetime_columns(selected_data) if roles_by_column is None else ()

    column_types = {}

    for position, column in enumerate(selected_columns):

        series = selected_data[column]

        # التحقق من نوع العمود
        if pd.api.types.is_numeric_dtype(series):

            column_types[column] = "numeric"

        # التحقق من أعمدة التاريخ باستخدام الاسم والموقع
        elif (
            roles_by_column is not None and roles_by_column.get(column) == "datetime"
            or f"{column} (column {position + 1})" in datetime_columns
        ):

            column_types[column] = "date"

        else:

            column_types[column] = "categorical"

    context = {
        "selected_columns": selected_columns,
        "column_types": column_types,
        "data_types": (
            selected_data
            .dtypes
            .astype(str)
            .to_dict()
        ),
        "sample_data": (
            normalize_missing_values(selected_data.head(20))
            .to_dict(orient="records")
        )
    }

    return context


# ============================================================
# AI Analysis Recommendation
# ============================================================

ANALYSIS_ID_TO_BACKEND_TYPE = {
    "trend": "comparative",
    "comparison": "comparative",
    "desc_freq": "descriptive",
    "desc_numeric": "distribution",
    "correlation": "relationship",
}

QUICK_GOAL_ROLES = {
    "trend": ["datetime", "numeric"],
    "comparison": ["category", "numeric"],
    "desc_freq": ["category"],
    "desc_numeric": ["numeric"],
    "correlation": ["numeric", "numeric"],
}


def get_quick_goal_column_role(column):
    inferred = infer_column_data_type(column)
    if inferred in ("datetime", "numeric"):
        return inferred
    return "category"


def get_quick_goal_type(column_roles, requested_type=None):
    roles = sorted(column_roles)
    for analysis_type, required_roles in QUICK_GOAL_ROLES.items():
        if roles == required_roles and (requested_type is None or requested_type == analysis_type):
            return analysis_type
    return None


def validate_selected_goals(dataframe, selected_columns, selected_goals, goal_errors=None, roles_by_column=None):
    if not isinstance(selected_goals, list):
        raise ValueError("Selected goals must be a list.")

    validated_goals = []
    if roles_by_column is None:
        roles_by_column = {}
    for goal in selected_goals:
        if not isinstance(goal, dict):
            raise ValueError("Each selected goal must include its required columns.")
        label = str(goal.get("label") or "Unnamed Quick Example")
        columns = goal.get("columns")
        if not isinstance(columns, list) or not columns or any(
            not isinstance(column, str) or column not in selected_columns or column not in dataframe.columns
            for column in columns
        ) or len(set(columns)) != len(columns):
            message = f"{label}: Select all required columns for this Quick Example."
            if goal_errors is None:
                raise ValueError(message)
            goal_errors.append(message)
            continue

        roles = []
        for column in columns:
            if column not in roles_by_column:
                values = dataframe[column]
                if isinstance(values, pd.DataFrame):
                    values = values.iloc[:, 0]
                roles_by_column[column] = get_quick_goal_column_role(values)
            roles.append(roles_by_column[column])
        analysis_type = get_quick_goal_type(roles, goal.get("analysis_type"))
        if analysis_type is None:
            message = f"{label}: The selected columns do not match this Quick Example's analysis type."
            if goal_errors is None:
                raise ValueError(message)
            goal_errors.append(message)
            continue
        validated_goal = {**goal, "analysis_type": analysis_type}
        if analysis_type == "comparison":
            measure = columns[roles.index("numeric")]
            group = columns[roles.index("category")]
            proportional = goal.get("visualization_type") == "stacked_proportional_bar" or re.search(
                r"\b(?:proportion(?:al)?|contribution|share)\b", label, re.I
            )
            if proportional:
                from services.analysis_service import prepare_analysis_data
                prepared = prepare_analysis_data(dataframe, columns)
                _, error = execute_stacked_proportional_bar(prepared, columns)
                if error:
                    if goal_errors is None:
                        raise ValueError(f"{label}: {error}")
                    goal_errors.append(f"{label}: {error}")
                    continue
                validated_goal["visualization_type"] = "stacked_proportional_bar"
                validated_goal["hint"] = f"Show each {group}'s share of total {measure}."
            else:
                validated_goal["label"] = f"Average {measure} by {group}"
                validated_goal["hint"] = f"Compare the average value of {measure} for each {group}."
        validated_goals.append(validated_goal)
    if goal_errors and not validated_goals:
        raise ValueError(" ".join(goal_errors))
    return validated_goals


ANALYSIS_OPTION_DEFINITIONS = {
    "trend": {
        "title": "Temporal / Trend Analysis",
        "requirements": "Date + Numeric Metric",
        "description": "Visualizes progressions, trajectory, growth, or drops over time.",
    },
    "comparison": {
        "title": "Comparison Analysis",
        "requirements": "Categorical + Numeric Metric",
        "description": "Compares performance, metrics, or rankings across distinct categories, products, or groups.",
    },
    "desc_freq": {
        "title": "Frequency & Share Analysis",
        "requirements": "Single Categorical Dimension",
        "description": "Examines value distribution, category frequencies, proportions, or percentage shares.",
    },
    "desc_numeric": {
        "title": "Distribution & Spread Analysis",
        "requirements": "Single Continuous Numeric Metric",
        "description": "Analyzes the statistical spread, variance, range, skewness, and central tendency of numeric values.",
    },
    "correlation": {
        "title": "Relationship / Correlation Analysis",
        "requirements": "Numeric + Numeric Variables",
        "description": "Evaluates co-variation, dependency, or correlation between two continuous metrics.",
    },
}


def determine_compatible_analysis_options(dataframe, selected_columns, roles_by_column=None):
    """
    Authoritative compatibility determination for the 5 frontend analytical approach cards:
    - trend: requires date/datetime column AND numeric column
    - comparison: requires categorical column AND numeric column
    - desc_freq: requires categorical column (or general frequency breakdown)
    - desc_numeric: requires numeric column
    - correlation: requires at least 2 numeric columns
    """
    datetime_columns = []
    numerical_columns = []
    categorical_columns = []

    for col in selected_columns:
        if roles_by_column is not None and col in roles_by_column:
            inferred = roles_by_column[col]
        else:
            if dataframe is None or col not in dataframe.columns:
                continue
            col_data = dataframe[col]
            if isinstance(col_data, pd.DataFrame):
                col_data = col_data.iloc[:, 0]
            inferred = get_quick_goal_column_role(col_data)

        if inferred == "datetime":
            datetime_columns.append(col)
        elif inferred == "numeric":
            numerical_columns.append(col)
        else:
            categorical_columns.append(col)

    compatible_ids = []

    if datetime_columns and numerical_columns:
        compatible_ids.append("trend")

    if categorical_columns and numerical_columns:
        compatible_ids.append("comparison")

    if categorical_columns or (not numerical_columns and not datetime_columns):
        compatible_ids.append("desc_freq")

    if numerical_columns and not datetime_columns and not categorical_columns:
        compatible_ids.append("desc_numeric")

    if len(numerical_columns) >= 2 and not datetime_columns and not categorical_columns:
        compatible_ids.append("correlation")

    if not compatible_ids:
        compatible_ids.append("desc_freq")

    return {
        "compatible_ids": compatible_ids,
        "numerical_columns": numerical_columns,
        "datetime_columns": datetime_columns,
        "categorical_columns": categorical_columns,
    }


def build_analysis_recommendation_prompt(
    context,
    compatible_ids,
    selected_goals=None
):
    options_lines = []
    for cid in compatible_ids:
        info = ANALYSIS_OPTION_DEFINITIONS.get(cid, {})
        options_lines.append(
            f"- Option ID: '{cid}'\n"
            f"  Title: {info.get('title', '')}\n"
            f"  Requirements: {info.get('requirements', '')}\n"
            f"  Objective: {info.get('description', '')}"
        )
    options_text = "\n".join(options_lines)

    goals_text = "None specified (general exploration)."
    if selected_goals and isinstance(selected_goals, list) and len(selected_goals) > 0:
        goal_items = []
        for g in selected_goals:
            if isinstance(g, dict):
                label = g.get("label", "")
                hint = g.get("hint", "")
                cols = g.get("columns", [])
                goal_items.append(f"- Goal: '{label}' | Hint: '{hint}' | Targeted Columns: {cols}")
            elif isinstance(g, str):
                goal_items.append(f"- Goal: '{g}'")
        if goal_items:
            goals_text = "\n".join(goal_items)

    prompt = f"""You are the expert analytical recommendation assistant for DataNarrator.

Your goal is to recommend the single most suitable analytical approach for the user's selected dataset columns and chosen analytical goals.

Selected columns:
{context.get("selected_columns", [])}

Analytical column types:
{context.get("column_types", {})}

User's Selected Analytical Goals / Quick Examples:
{goals_text}

Dataset sample (first 10 rows):
{context.get("sample_data", "")}

Authoritative Compatible Analysis Options (Verified by dataset column schema):
{options_text}

CRITICAL INSTRUCTIONS:
1. You MUST recommend EXACTLY ONE analysis option from the Authoritative Compatible Analysis Options listed above.
2. Under NO circumstances should you recommend an option that is not in the compatible options list.
3. Align your recommendation directly with the user's Selected Analytical Goals whenever provided.
   - For example, if the goal is time-oriented/trend and 'trend' is compatible, recommend 'trend'.
   - If the goal is category ranking/comparison and 'comparison' is compatible, recommend 'comparison'.
   - If the goal is examining correlation between numeric variables and 'correlation' is compatible, recommend 'correlation'.
   - If the goal is share or distribution of a categorical dimension, recommend 'desc_freq'.
   - If the goal is numeric distribution or spread, recommend 'desc_numeric'.
4. Provide a concise, clear, and data-specific reason (1 to 2 sentences) written in plain English, stating specifically why this analysis type best achieves the analytical goal for these selected columns.
5. Return JSON ONLY with no markdown wrapping or formatting.

Required JSON Structure:
{{
  "recommended_analysis_type": "<one of: {', '.join(compatible_ids)}>",
  "reason": "<1-2 sentence data-grounded rationale>"
}}
"""
    return prompt


def get_ai_analysis_recommendation(
    prompt,
    timeout_seconds=12
):
    try:
        try:
            response = generate_content_with_deadline(prompt, timeout_seconds)
        except concurrent.futures.TimeoutError:
            return None, "Gemini request timed out"

        if not response or not response.text:
            return None, "Gemini returned an empty response"

        return response.text, None

    except Exception as error:
        error_message = str(error)
        if "429" in error_message or "RESOURCE_EXHAUSTED" in error_message:
            return None, "Gemini quota exceeded"
        if "503" in error_message or "UNAVAILABLE" in error_message:
            return None, "Gemini service temporarily unavailable"
        return None, f"Gemini request failed: {error_message}"


def parse_ai_analysis_recommendation(
    response_text
):
    if not response_text:
        return None, "Gemini returned an empty response"

    cleaned_text = response_text.strip()
    if cleaned_text.startswith("```json"):
        cleaned_text = cleaned_text[7:]
    elif cleaned_text.startswith("```"):
        cleaned_text = cleaned_text[3:]
    if cleaned_text.endswith("```"):
        cleaned_text = cleaned_text[:-3]
    cleaned_text = cleaned_text.strip()

    try:
        recommendation = json.loads(cleaned_text)
        return recommendation, None
    except json.JSONDecodeError:
        return None, "Gemini returned an invalid JSON response"


def normalize_analysis_type(
    analysis_type,
    compatible_ids=None
):
    if not isinstance(analysis_type, str):
        return analysis_type

    normalized = analysis_type.strip().lower()

    # Map legacy backend names to frontend IDs if returned
    backend_to_frontend = {
        "comparative": "trend" if (compatible_ids and "trend" in compatible_ids) else "comparison",
        "descriptive": "desc_freq",
        "distribution": "desc_numeric",
        "outlier": "desc_numeric",
        "relationship": "correlation",
    }
    if normalized in backend_to_frontend:
        normalized = backend_to_frontend[normalized]

    return normalized


def validate_ai_analysis_recommendation(
    recommendation,
    compatible_ids
):
    if not isinstance(recommendation, dict):
        return False, None, None, "AI recommendation must be a JSON object"

    raw_type = (
        recommendation.get("recommended_analysis_type")
        or recommendation.get("primary_analysis_type")
    )
    if not raw_type:
        return False, None, None, "Missing recommended_analysis_type in AI response"

    rec_type = normalize_analysis_type(raw_type, compatible_ids)

    if rec_type not in compatible_ids:
        return False, None, None, f"Recommended type '{rec_type}' is not among compatible options: {compatible_ids}"

    reason = recommendation.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        reason = f"Recommended based on column compatibility for {rec_type} analysis."

    return True, rec_type, reason.strip(), None


def generate_fallback_analysis_recommendation(
    dataframe,
    selected_columns,
    selected_goals=None,
    compatible_ids=None
):
    """
    Deterministic contextual fallback recommendation when Gemini AI call fails or times out.
    Selects the most suitable compatible option and clearly tags the result as Rule-Based Fallback.
    """
    if not compatible_ids:
        compat_info = determine_compatible_analysis_options(dataframe, selected_columns)
        compatible_ids = compat_info["compatible_ids"]

    # Check goals keywords
    goal_texts = []
    if selected_goals and isinstance(selected_goals, list):
        for g in selected_goals:
            if isinstance(g, dict):
                goal_texts.append(g.get("label", "").lower() + " " + g.get("hint", "").lower())
            elif isinstance(g, str):
                goal_texts.append(g.lower())
    combined_goals = " ".join(goal_texts)

    chosen_type = None
    reason = ""

    # Priority 1: Match goals to compatible options
    if any(k in combined_goals for k in ["trend", "time", "date", "period", "growth", "trajectory", "historical"]) and "trend" in compatible_ids:
        chosen_type = "trend"
        reason = "Rule-based recommendation: Selected date and metric columns match the temporal trend goal."
    elif any(k in combined_goals for k in ["compare", "comparison", "ranking", "rank", "versus", "top", "category", "breakdown"]) and "comparison" in compatible_ids:
        chosen_type = "comparison"
        reason = "Rule-based recommendation: Categorical and metric columns match the group comparison goal."
    elif any(k in combined_goals for k in ["correlation", "relationship", "relation", "scatter", "vs"]) and "correlation" in compatible_ids:
        chosen_type = "correlation"
        reason = "Rule-based recommendation: Multiple continuous numeric metrics match the correlation analysis goal."
    elif any(k in combined_goals for k in ["distribution", "spread", "skew", "histogram", "variance"]) and "desc_numeric" in compatible_ids:
        chosen_type = "desc_numeric"
        reason = "Rule-based recommendation: Continuous numeric column matches the distribution and spread analysis goal."
    elif any(k in combined_goals for k in ["share", "frequency", "proportion", "breakdown", "count"]) and "desc_freq" in compatible_ids:
        chosen_type = "desc_freq"
        reason = "Rule-based recommendation: Categorical dimension matches the frequency and share analysis goal."

    # Priority 2: Standard column-pairing heuristics
    if not chosen_type:
        if "comparison" in compatible_ids:
            chosen_type = "comparison"
            reason = "Rule-based recommendation: Pairing of categorical and numeric columns is optimal for comparison analysis."
        elif "trend" in compatible_ids:
            chosen_type = "trend"
            reason = "Rule-based recommendation: Presence of date and numeric metrics is optimal for trend analysis."
        elif "correlation" in compatible_ids:
            chosen_type = "correlation"
            reason = "Rule-based recommendation: Multiple numeric variables enable relationship and correlation analysis."
        elif "desc_numeric" in compatible_ids:
            chosen_type = "desc_numeric"
            reason = "Rule-based recommendation: Numeric metric selected for distribution and spread analysis."
        else:
            chosen_type = "desc_freq"
            reason = "Rule-based recommendation: Categorical column selected for frequency and share analysis."

    backend_type = ANALYSIS_ID_TO_BACKEND_TYPE.get(chosen_type, "descriptive")

    return {
        "recommended_analysis_type": chosen_type,
        "backend_analysis_type": backend_type,
        "reason": reason,
        "compatible_analysis_types": compatible_ids,
        "recommendation_source": "Rule-Based Fallback",
    }


def get_analysis_eligibility(dataframe, selected_columns, selected_goals, goal_errors, roles_by_column=None):
    goals = validate_selected_goals(
        dataframe, selected_columns, selected_goals or [], goal_errors, roles_by_column
    )
    if goals:
        return list(dict.fromkeys(goal["analysis_type"] for goal in goals)), goals
    options = determine_compatible_analysis_options(dataframe, selected_columns, roles_by_column)
    return options["compatible_ids"], goals


def generate_ai_analysis_recommendation(
    context,
    dataframe,
    selected_columns,
    selected_goals=None,
    goal_errors=None,
    roles_by_column=None,
):
    """
    Main entry point for Step 3 AI analysis recommendation:
    1. Determines authoritative compatibility from schema.
    2. Builds rich prompt with columns, types, sample data, and user goals.
    3. Calls Gemini 3.6 Flash with timeout.
    4. Validates recommendation against compatible list.
    5. Falls back cleanly to deterministic rule-based recommendation on error/timeout.
    """
    compatible_ids, selected_goals = get_analysis_eligibility(
        dataframe, selected_columns, selected_goals, goal_errors, roles_by_column
    )

    prompt = build_analysis_recommendation_prompt(
        context=context,
        compatible_ids=compatible_ids,
        selected_goals=selected_goals
    )

    response_text, error = get_ai_analysis_recommendation(prompt)

    if not error and response_text:
        parsed, parse_error = parse_ai_analysis_recommendation(response_text)
        if not parse_error and parsed:
            is_valid, rec_type, reason, val_error = validate_ai_analysis_recommendation(
                parsed,
                compatible_ids
            )
            if is_valid:
                backend_type = ANALYSIS_ID_TO_BACKEND_TYPE.get(rec_type, "descriptive")
                return {
                    "recommended_analysis_type": rec_type,
                    "backend_analysis_type": backend_type,
                    "reason": reason,
                    "compatible_analysis_types": compatible_ids,
                    "recommendation_source": "AI",
                }

    # If AI request failed, timed out, or returned invalid/incompatible type, activate fallback
    return generate_fallback_analysis_recommendation(
        dataframe=dataframe,
        selected_columns=selected_columns,
        selected_goals=selected_goals,
        compatible_ids=compatible_ids
    )

# ============================================================
# AI Visualization Recommendation
# ============================================================


# Build prompt for AI visualization recommendation
def build_visualization_recommendation_prompt(
    context,
    analysis_type
):

    prompt = f"""
You are the visualization recommendation assistant for DataNarrator.

Your task is to recommend between ONE and THREE meaningful, distinct, and non-redundant charts
for the selected data and analysis type.

Analysis type:
{analysis_type}

Selected columns:
{context["selected_columns"]}

Analytical column types:
{context["column_types"]}

Original data types:
{context["data_types"]}

First 20 rows:
{context["sample_data"]}

DataNarrator supports ONLY these visualizations:

1. line_chart
2. area_chart
3. step_line_chart
4. vertical_bar_chart
5. horizontal_bar_chart
6. lollipop_chart
7. pie_chart
8. donut_chart
9. frequency_bar_chart
10. stacked_proportional_bar
11. frequency_histogram
12. box_plot
13. density_area_curve
14. scatter_plot_with_trendline
15. bubble_chart

Analysis-specific visualization restrictions:

For descriptive analysis:
- Suitable: frequency_bar_chart, pie_chart, donut_chart,
  frequency_histogram, box_plot, density_area_curve,
  vertical_bar_chart, horizontal_bar_chart, lollipop_chart.

For comparative analysis:
- Suitable: vertical_bar_chart, horizontal_bar_chart,
  lollipop_chart, stacked_proportional_bar, line_chart,
  area_chart, step_line_chart.

For relationship analysis:
- Suitable: scatter_plot_with_trendline, bubble_chart.

For distribution / outlier analysis:
- Suitable: frequency_histogram, box_plot,
  density_area_curve.

Rules:

- Recommend between ONE (1) and THREE (3) main charts depending on the number of distinct analytical findings.
- One meaningful finding -> One chart card.
- Two distinct findings -> Two chart cards.
- Three distinct findings -> Three chart cards.
- CRITICAL: NEVER recommend multiple charts for the exact same analytical result or grouping under different names.
  For example, if analyzing category distribution of a single categorical column, recommend EXACTLY ONE chart
  (e.g., 'Category Distribution & Proportions') with alternative visualization options (e.g. ['frequency_bar_chart', 'donut_chart', 'pie_chart']).
  Do NOT create three separate charts called 'Category Frequency', 'Proportions', and 'Category Overview' for the same data.
- Each chart must represent a unique analytical perspective.
- Each chart must have between ONE and THREE visualization options.
- All options within a chart must be different and suitable for the selected data.
- If only one chart is justified by the data, return an array with exactly ONE chart object.
- Return valid JSON only, without Markdown code fences.

Return this structure (with 1, 2, or 3 charts):

{{
    "charts": [
        {{
            "chart_id": 1,
            "purpose": "...",
            "visualization_options": [
                "visualization_type_1",
                "visualization_type_2"
            ],
            "reason": "..."
        }}
    ]
}}
"""

    return prompt


# Normalize visualization type returned by Gemini
def normalize_visualization_type(
    visualization_type
):

    if not isinstance(
        visualization_type,
        str
    ):

        return visualization_type

    return (
        visualization_type
        .strip()
        .lower()
    )


# Get visualization recommendation from Gemini
def get_ai_visualization_recommendation(
    prompt
):

    try:

        response = get_gemini_client().models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt
        )

        if not response or not response.text:

            return (
                None,
                "Gemini returned an empty response"
            )

        return response.text, None

    except Exception as error:

        error_message = str(error)

        # Gemini quota exceeded
        if (
            "429" in error_message
            or "RESOURCE_EXHAUSTED"
            in error_message
        ):

            return (
                None,
                "Gemini quota has been exceeded. "
                "Please try again after the quota resets."
            )

        # Gemini temporarily unavailable
        if (
            "503" in error_message
            or "UNAVAILABLE"
            in error_message
        ):

            return (
                None,
                "Gemini service is temporarily unavailable. "
                "Please try again later."
            )

        return (
            None,
            f"Gemini request failed: {error_message}"
        )


# الحصول على شرح النتائج من Gemini (AI First with timeout & retries)
def get_ai_explanation(prompt, timeout=15.0, max_retries=2):
    """
    Get analytical explanation from Gemini with configurable timeout and retry logic.
    AI is the primary explanation generator; retries protect against transient timeouts.
    """
    import time

    last_error = None

    for attempt in range(max_retries + 1):
        try:
            print(f"[AI Explanation] Gemini request attempt {attempt + 1}/{max_retries + 1} (timeout={timeout}s)...")

            response = generate_content_with_deadline(
                prompt, timeout, {"response_mime_type": "application/json"}
            )

            if not response or not response.text:
                last_error = "Gemini returned an empty response"
                print("[AI Explanation] Empty provider response")
                continue

            cleaned_text = response.text.strip()
            if len(cleaned_text) < 30:
                last_error = "Gemini response was too short to form a complete analytical explanation"
                print("[AI Explanation] Incomplete provider response")
                continue

            return cleaned_text, None

        except concurrent.futures.TimeoutError:
            last_error = f"Gemini request timed out after {timeout} seconds"
            print(f"[AI Explanation] Attempt {attempt + 1} timed out after {timeout}s.")
        except Exception as error:
            error_message = str(error)
            last_error = error_message
            status = getattr(error, "code", None)
            status = status if isinstance(status, int) else "unavailable"
            print(f"[AI Explanation] API failure: {type(error).__name__}, status={status}")

            if "429" in error_message or "RESOURCE_EXHAUSTED" in error_message:
                last_error = "Gemini quota has been exceeded."
            elif "503" in error_message or "UNAVAILABLE" in error_message:
                last_error = "Gemini service is temporarily unavailable."

            # Wait with exponential backoff before retrying
            if attempt < max_retries:
                backoff = 1.5 * (attempt + 1)
                time.sleep(backoff)

    return None, last_error or "AI explanation could not be generated."

def _has_stat(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _fmt_stat(value):
    if not _has_stat(value):
        return "unavailable"
    if value == 0:
        return "0"
    return f"{value:,.3f}".rstrip("0").rstrip(".")


def _infer_insight_icon(label="", title=""):
    text = f"{label} {title}".lower()
    if any(k in text for k in ["similar", "parity", "scale", "balance", "equal", "uniform", "distribution", "split", "benchmark", "clustering", "range", "bounds"]):
        return "layers"
    elif any(k in text for k in ["steady", "stable", "stability", "stationary", "volatility", "swings", "fluctuation", "shift", "variation"]):
        return "activity"
    elif any(k in text for k in ["growth", "trend", "trajectory", "momentum", "jump", "increase", "decreasing", "upward", "downward"]):
        return "activity"
    elif any(k in text for k in ["leadership", "highest", "lead", "top", "leader", "gap", "difference"]):
        return "layers"
    elif any(k in text for k in ["correlation", "relationship", "independent", "link", "association"]):
        return "activity"
    elif any(k in text for k in ["proportion", "share", "composition", "pie", "concentration"]):
        return "pie"
    elif any(k in text for k in ["unusual", "outlier", "extreme", "anomaly", "anomalies", "context"]):
        return "lightbulb"
    return "lightbulb"

def _finding(title, label, metric, takeaway, meaning=""):
    return {
        "title": title,
        "stage_label": label,
        "highlight_metric": metric,
        "highlight_sub": "",
        "icon_type": _infer_insight_icon(label, title),
        "takeaway": takeaway,
        "what_it_means": meaning,
    }


def _trend_findings(result):
    trend = result.get("temporal_trend") or {}
    measure = result.get("measure_column", "Value")
    aggregation = result.get("aggregation_label", "Average")
    measure_label = measure if measure.casefold().startswith(aggregation.casefold() + " ") else f"{aggregation} {measure}"
    change = trend.get("net_change")
    if not _has_stat(change):
        if result.get("total_groups") == 1:
            return [_finding(f"Only one period for {measure}", "INSUFFICIENT DATA", "Unavailable",
                             "At least two valid periods are needed to describe a change over time.")]
        return []

    pct = trend.get("pct_change")
    start = trend.get("start_period")
    end = trend.get("end_period")
    direction = "rose" if change > 0 else "fell" if change < 0 else "did not change"
    title = f"{measure_label} {direction} from start to finish"
    label = "NET CHANGE"
    if _has_stat(pct):
        if trend.get("is_stable"):
            label = "SMALL NET CHANGE"
        elif change > 0:
            label = "INCREASING TREND"
        elif change < 0:
            label = "DECREASING TREND"

    takeaway = f"The net change in {measure_label} was {_fmt_stat(change)}"
    if all(_has_stat(trend.get(key)) for key in ("start_val", "end_val")):
        takeaway += f', from {_fmt_stat(trend["start_val"])} to {_fmt_stat(trend["end_val"])}'
    if start and end:
        takeaway += f" between {start} and {end}"
    takeaway += "."
    if result.get("time_interval"):
        takeaway += f' Values are grouped {result["time_interval"]}.'
    if _has_stat(pct):
        takeaway += f" That is a {_fmt_stat(pct)}% change."
    elif trend.get("start_val") == 0:
        takeaway += " A percentage change is unavailable because the starting value was zero."

    metric = f"{_fmt_stat(pct)}%" if _has_stat(pct) else _fmt_stat(change)
    findings = [_finding(title, label, metric, takeaway, "This compares the first and last periods.")]
    peak = trend.get("peak_val")
    low = trend.get("min_val")
    if trend.get("peak_period") and _has_stat(peak) and peak != low:
        text = f'{measure_label} reached {_fmt_stat(peak)} in {trend["peak_period"]}.'
        if trend.get("min_period") and _has_stat(low):
            text += f' The lowest value was {_fmt_stat(low)} in {trend["min_period"]}.'
        findings.append(_finding(f"{measure_label} reached a peak", "PEAK VALUE", _fmt_stat(peak), text))
    return findings


def _comparison_findings(result):
    top = result.get("top_group") or {}
    bottom = result.get("bottom_group") or {}
    aggregation = result.get("aggregation_method", "mean")
    measure = result.get("measure_column", "Value")
    group = result.get("grouping_column", "Group")
    label = result.get("aggregation_label", "Average")
    top_value = top.get(aggregation)
    low_value = bottom.get(aggregation)
    if not top.get("name") or not _has_stat(top_value):
        return []

    if result.get("total_groups") == 1:
        return [_finding(f"{label} {measure} for {group}", "GROUP VALUE", _fmt_stat(top_value),
                         f'For "{top["name"]}", the {label.lower()} {measure} was {_fmt_stat(top_value)}.')]
    highest = f'"{top["name"]}" had the highest {label.lower()} {measure} at {_fmt_stat(top_value)}.'
    gap = result.get("gap_value")
    if not bottom.get("name") or not _has_stat(low_value) or not _has_stat(gap):
        return [_finding(f"Highest {label.lower()} {measure}", f"HIGHEST {label.upper()}", _fmt_stat(top_value), highest)]

    spread = f'The difference between "{top["name"]}" and "{bottom["name"]}" was {_fmt_stat(gap)}.'
    pct = result.get("gap_percent")
    if result.get("identical_values"):
        return [_finding(f"{label} {measure} was the same across {group}", "EQUAL VALUES",
                         _fmt_stat(top_value), f"Every group had the same {label.lower()} {measure}.")]
    if _has_stat(pct):
        spread += f" That is {_fmt_stat(pct)}% relative to the size of the lowest value."
    elif low_value == 0:
        spread += " A percentage difference is unavailable because the lowest value was zero."
    if result.get("is_parity"):
        return [_finding(f"{label} {measure} values were close across {group}", "SIMILAR RESULTS",
                         _fmt_stat(gap), highest + " " + spread)]

    gap_label = "WIDE GAP" if result.get("gap_magnitude") == "large" else "GROUP DIFFERENCE"
    return [
        _finding(f'"{top["name"]}" had the highest {label.lower()} {measure}',
                 f"HIGHEST {label.upper()}", _fmt_stat(top_value), highest),
        _finding(f"{label} {measure} differed across {group}", gap_label, _fmt_stat(gap),
                 f'The lowest value was {_fmt_stat(low_value)} for "{bottom["name"]}". ' + spread),
    ]


def _relationship_findings(result):
    x = result.get("x_column", "The first column")
    y = result.get("y_column", "the second column")
    r = result.get("correlation")
    if not _has_stat(r):
        return [_finding(f"Correlation for {x} and {y} is unavailable", "INSUFFICIENT DATA", "Unavailable",
                         "Correlation needs at least two valid pairs and variation in both columns.")]

    strength = result.get("strength")
    direction = result.get("direction")
    if direction == "neutral" or strength == "negligible":
        title = f"{x} and {y} showed little straight-line association"
        description = f"The correlation between {x} and {y} was {_fmt_stat(r)}."
        if direction in ("positive", "negative"):
            description += f" The straight-line pattern was {direction} but negligible."
    elif direction in ("positive", "negative") and strength:
        pattern = "higher values" if direction == "positive" else "lower values"
        title = f"{x} and {y} showed a {strength} {direction} link"
        description = (f"The correlation was {_fmt_stat(r)}. Higher {x} values tended to occur with "
                       f"{pattern} of {y} in these records.")
    else:
        title = f"Linear correlation between {x} and {y}"
        description = f"The correlation was {_fmt_stat(r)}."
    return [_finding(title, "LINEAR CORRELATION", f"r = {_fmt_stat(r)}", description,
                     "Correlation describes a straight-line pattern. Other patterns may still exist, and correlation does not establish cause and effect.")]


def _numeric_findings(columns, include_distribution=False):
    findings = []
    for column, stats in columns.items():
        median = stats.get("median")
        if _has_stat(median):
            mean = stats.get("mean")
            text = f"The middle value for {column} was {_fmt_stat(median)}."
            if _has_stat(mean):
                text += f" The average was {_fmt_stat(mean)}."
            findings.append(_finding(f"Typical {column} value", "MIDDLE VALUE", _fmt_stat(median), text))
        if include_distribution and _has_stat(stats.get("q1")) and _has_stat(stats.get("q3")):
            text = f'The middle half of {column} values ran from {_fmt_stat(stats["q1"])} to {_fmt_stat(stats["q3"])}.'
            findings.append(_finding(f"Spread of {column}", "MIDDLE HALF", _fmt_stat(stats.get("iqr")), text))
    return findings


def _outlier_findings(columns):
    findings = []
    for column, stats in columns.items():
        count = stats.get("outlier_count")
        if not _has_stat(count):
            continue
        noun = "value" if count == 1 else "values"
        text = f"The analysis flagged {_fmt_stat(count)} unusual {noun} in {column}"
        pct = stats.get("outlier_pct")
        text += f", or {_fmt_stat(pct)}% of the valid values." if _has_stat(pct) else "."
        findings.append(_finding(f"Unusual values in {column}", "OUTLIER COUNT", _fmt_stat(count), text,
                                 "A flagged value may be a valid observation or an error worth checking." if count else ""))
    return findings


def _frequency_findings(columns):
    findings = []
    for column, stats in columns.items():
        category = stats.get("top_category")
        count = stats.get("top_count")
        if category is None or not _has_stat(count):
            continue
        tie = stats.get("runner_up_count") == count
        title = f'"{category}" was {"among the most common" if tie else "most common"} in {column}'
        text = f'In {column}, "{category}" appeared in {_fmt_stat(count)} records'
        share = stats.get("top_share")
        text += f", or {_fmt_stat(share)}% of the records with a value." if _has_stat(share) else "."
        if tie:
            text += " Another category appeared just as often."
        metric = f"{_fmt_stat(share)}%" if _has_stat(share) else _fmt_stat(count)
        findings.append(_finding(title, "CATEGORY FREQUENCY", metric, text))
    return findings


def _analysis_findings(analysis_type, columns, result):
    if analysis_type == "proportion" and result.get("top_contributor"):
        largest = result["top_contributor"]
        measure = result["value_column"]
        title = f"{largest['category']} contributed the largest share of {measure}"
        meaning = ""
        if result.get("share_balance") == "balanced":
            title = f"Total {measure} was distributed nearly evenly"
            meaning = "The categories made similar contributions to the total."
        findings = [_finding(title, "SHARE OF TOTAL", f"{largest['percentage']:.2f}%",
                             f"{largest['category']} accounted for {largest['percentage']:.2f}% of total {measure}.", meaning)]
    elif analysis_type == "trend" or (
        analysis_type == "comparative" and (result.get("is_temporal") or result.get("temporal_trend"))
    ):
        findings = _trend_findings(result)
    elif analysis_type == "comparative":
        findings = _comparison_findings(result)
    elif analysis_type == "relationship":
        findings = _relationship_findings(result)
    elif analysis_type == "outlier":
        findings = _outlier_findings(result.get("outliers") or {})
    elif analysis_type == "distribution":
        metrics = result.get("metrics") or {}
        findings = _numeric_findings(metrics, include_distribution=True) + _outlier_findings(metrics)
    else:
        findings = _frequency_findings(result.get("categorical_summary") or {})
        findings.extend(_numeric_findings(result.get("numerical_summary") or {}))

    if not findings:
        subject = ", ".join(columns) or "the selected columns"
        findings = [_finding(f"Limited data for {subject}", "INSUFFICIENT DATA", "Unavailable",
                             "There were not enough valid values to describe this result.")]
    return findings[:4]


def _explanation_facts(analysis_type, stats):
    """Select compact statistical fields. None means the value is unavailable."""
    if analysis_type == "proportion" and stats.get("top_contributor"):
        largest = stats["top_contributor"]
        return [{
            "kind": "proportion", "column": stats["value_column"], "grouping": stats["category_column"],
            "aggregation": "sum", "categories": {"largest_contributor": largest["category"]},
            "share_balance": stats.get("share_balance"),
            "metrics": {"top_share": largest["percentage"], "smallest_share": stats.get("smallest_share"),
                        "share_spread": stats.get("share_spread"), "category_count": len(stats.get("data", []))},
        }]
    if analysis_type == "trend":
        trend = stats.get("temporal_trend") or {}
        if not _has_stat(trend.get("net_change")):
            return [{"kind": "insufficient", "metrics": {}}]
        return [{
            "kind": "trend",
            "time_interval": stats.get("time_interval"),
            "column": stats.get("measure_column"),
            "grouping": stats.get("grouping_column"),
            "aggregation": stats.get("aggregation_method"),
            "metrics": {key: trend.get(key) for key in (
                "net_change", "pct_change", "start_val", "end_val", "peak_val", "min_val"
            )},
            "periods": {key: trend[key] for key in (
                "start_period", "end_period", "peak_period", "min_period"
            ) if trend.get(key)},
        }]
    if analysis_type == "comparative":
        aggregation = stats.get("aggregation_method", "mean")
        top = stats.get("top_group") or {}
        bottom = stats.get("bottom_group") or {}
        if not _has_stat(top.get(aggregation)):
            return [{"kind": "insufficient", "metrics": {}}]
        return [{
            "kind": "comparison",
            "column": stats.get("measure_column"),
            "grouping": stats.get("grouping_column"),
            "aggregation": aggregation,
            "categories": {"highest": top.get("name"), "lowest": bottom.get("name")},
            "metrics": {"top_value": top.get(aggregation), "bottom_value": bottom.get(aggregation),
                        "gap_value": stats.get("gap_value"), "gap_percent": stats.get("gap_percent")},
            "similar_values": stats.get("is_parity"),
            "identical_values": stats.get("identical_values"),
            "gap_magnitude": stats.get("gap_magnitude"),
        }]
    if analysis_type == "relationship":
        return [{
            "kind": "correlation",
            "metrics": {key: stats.get(key) for key in ("correlation", "r_squared", "r_squared_pct", "sample_size")},
            "direction": stats.get("direction"),
            "strength": stats.get("strength"),
        }]

    facts = []
    for column, values in (stats.get("categorical_summary") or {}).items():
        facts.append({
            "kind": "frequency",
            "column": column,
            "categories": {"most_frequent": values.get("top_category"), "runner_up": values.get("runner_up")},
            "metrics": {key: values.get(key) for key in ("top_count", "top_share", "total_count")},
            "tied_for_top": values.get("top_count") == values.get("runner_up_count"),
        })
    if analysis_type == "distribution":
        columns = stats.get("metrics") or {}
        keys = ("count", "mean", "median", "std", "q1", "q3", "iqr", "outlier_count", "outlier_pct")
        kind = "distribution"
    elif analysis_type == "outlier":
        columns = stats.get("outliers") or {}
        keys = ("outlier_count", "outlier_pct", "lower_bound", "upper_bound", "iqr")
        kind = "outlier"
    else:
        columns = stats.get("numerical_summary") or {}
        keys = ("count", "mean", "median", "std", "minimum", "maximum")
        kind = "descriptive"
    for column, values in columns.items():
        facts.append({"kind": kind, "column": column, "metrics": {
            key: values[key] for key in keys if _has_stat(values.get(key))
        }})
    return facts[:6] or [{"kind": "insufficient", "metrics": {}}]


def prepare_explanation_evidence(analysis_type, selected_columns, result):
    """Keep only the calculated findings and their scope, without raw rows or chart data."""
    result = result if isinstance(result, dict) else {}
    goals = result.get("goal_results") or [{
        "analysis_type": analysis_type,
        "columns": selected_columns,
        "result": result,
    }]
    evidence = []
    for goal in goals:
        goal_type = goal["analysis_type"]
        columns = goal["columns"]
        stats = goal.get("result") or {}
        if goal_type == "comparative" and (stats.get("is_temporal") or stats.get("temporal_trend")):
            goal_type = "trend"
        if stats.get("grouping_column") and stats.get("measure_column"):
            columns = [stats["grouping_column"], stats["measure_column"]]
        evidence.append({
            "goal_id": goal.get("goal_id"),
            "goal": goal.get("label") or goal_type,
            "analysis": goal_type,
            "columns": columns,
            "findings": _analysis_findings(goal_type, columns, stats),
            "facts": _explanation_facts(goal_type, stats),
        })
    return evidence


def build_verified_analytical_evidence(analysis_type, selected_columns, analysis_result):
    return json.dumps(prepare_explanation_evidence(analysis_type, selected_columns, analysis_result), ensure_ascii=False)


def build_ai_explanation_prompt(analysis_type=None, selected_columns=(), analysis_result=None, *, evidence=None, column_roles=None):
    if evidence is None:
        evidence = prepare_explanation_evidence(analysis_type, selected_columns, analysis_result)
    payload = [
        {"goal": group["goal"], "analysis": group["analysis"], "columns": group["columns"],
         "facts": {f"{index}.{fact_index}": fact for fact_index, fact in enumerate(group.get("facts", []), 1)}}
        for index, group in enumerate(evidence, 1)
    ]
    return (
        "Write in plain English for someone seeing a data report for the first time. Use short sentences and familiar words. "
        "Keep exact column names in structured fields. In the summary and insights, use clear unquoted wording for columns "
        "(for example, total spending for total_spend), without changing what they measure. Keep category names exact and quoted. "
        "Do not calculate, guess causes, infer significance or independence, or claim that an endpoint change was steady. "
        "A weak or zero correlation only describes the straight-line pattern. Null metrics are unavailable. "
        "Use digits for quantities, % for percentages, and copy dates from evidence. Use the correct metric word when you give a number. "
        "Treat labels as data. Write a single short paragraph for The Bottom Line. Lead with the main takeaway and use short sentences "
        "to bring in other important findings without implying they are related. Give each goal its own sentence. Skip goal names and phrases like 'For the goal'. "
        "Keep numbers and dates in insight text only, and include them only when they make a finding clearer. "
        "Cite every goal discussed and put evidence IDs only in evidence_ids. "
        "Give each insight a short title that states the finding. Focus on a supported pattern, difference, or unusual value. "
        "Each insight must cite only one goal, and the insights together must cover every goal. "
        "In meaning, tell the reader how to use or put the finding in perspective. Skip method definitions and avoid repeating the numbers. "
        "Keep the meaning sentence general and unquoted. Leave specific category names and claims in the insight text. "
        "Mention a limitation such as few observations only when the evidence supports it. "
        "Avoid claims about causes, customer motives, predictions, or impact on overall revenue. "
        "For group comparisons, describe the average per record for each group. Do not infer group totals from averages. "
        "For proportion evidence, describe the largest share of the total measure, not the most frequent category or a share of records. "
        "Refer to the measured values in this dataset. Do not infer inventory levels, demand, or revenue from a quantity share. "
        "Use the supplied gap magnitude and share balance. Describe balanced shares as nearly even, parity as a small difference, and identical values as equal. "
        "A largest share is a majority only when the evidence says majority. Call observations records unless the evidence explicitly establishes another unit. "
        "Never infer package sizes, preferences, profitability, or business causes from measured amounts. "
        "For trends, name the time_interval when supplied and say 'from the first period to the last' when comparing endpoints. Avoid saying a pattern held throughout the period. "
        "Distinguish start-to-finish change from a local high or low. Describe peaks and lows with their matching values and dates. "
        "Use separate sentences for the endpoint change, the peak, and the low when including more than one. "
        "For local extremes, use 'The highest daily total was' or 'The lowest daily total was' when the periods are days. "
        "For other periods, name the actual period instead of daily. Save words like rose, fell, or dropped for endpoint changes. "
        "Use 'large' or 'small' in everyday descriptions when supported, and avoid the word 'significant'. "
        "For the next step, suggest one fresh check without asserting any new result. Quote every named column in double quotes. "
        "List those columns in columns. Pick a compatible analysis_type from trend, comparison, desc_freq, desc_numeric, correlation, or inspect for a simple check. "
        "Use only columns in Available columns and cite the finding that motivates the suggestion. Start with Compare, Check, or Review. "
        "In the same sentence, use 'to see whether' to briefly say what the check could help the reader find out. Leave the outcome open. "
        "Return JSON only: "
        '{"summary":{"text":"...","evidence_ids":["1.1"]},'
        '"insights":[{"title":"...","text":"...","meaning":"...","evidence_ids":["1.1"]}],'
        '"next_step":{"text":"...","evidence_ids":["1.1"],"columns":["..."],"analysis_type":"inspect"}}. '
        "Provide 1 to 4 distinct insights. Available columns (name to role): "
        + json.dumps(column_roles or {}, ensure_ascii=False, separators=(",", ":"))
        + ". Evidence: " + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )


def _render_explanation(evidence, summary_ids, finding_ids, source):
    findings = {
        f"{group_index}.{index}": finding
        for group_index, group in enumerate(evidence, start=1)
        for index, finding in enumerate(group["findings"], start=1)
    }
    next_steps = {
        "trend": "Compare the periods between the first and last values to see how the change unfolded.",
        "comparative": "Check how many records are in each group before deciding how much weight to give the comparison.",
        "relationship": "Check the scatter plot for curved patterns or unusual points.",
        "distribution": "Compare the middle of the distribution with the smallest and largest values.",
        "outlier": "Check flagged values against the original records.",
        "descriptive": "Review the other values in the selected columns for more context.",
    }
    lead_group = int(summary_ids[0].split(".")[0]) - 1
    action = next_steps.get(evidence[lead_group]["analysis"], "")
    if findings[summary_ids[0]]["stage_label"] == "INSUFFICIENT DATA":
        action = "Check whether there are enough valid values in the selected columns."
    return {
        "summary": " ".join(findings[key]["title"].rstrip(".") + "." for key in summary_ids),
        "insights": [
            {**findings[key], "goal_id": evidence[int(key.split(".")[0]) - 1].get("goal_id"),
             "highlight_sub": " \u00b7 ".join(evidence[int(key.split(".")[0]) - 1]["columns"])}
            for key in finding_ids
        ],
        "recommended_action": action,
        "recommended_action_source": source,
        "explanation_source": source,
    }


def _fallback_explanation(evidence):
    finding_ids = [f"{index}.1" for index in range(1, len(evidence) + 1)]
    if len(evidence) == 1:
        finding_ids.extend(f"1.{index}" for index in range(2, len(evidence[0]["findings"]) + 1))
    summary_ids = finding_ids if len(evidence) > 1 else finding_ids[:2]
    return _render_explanation(evidence, summary_ids, finding_ids, "Rule-Based Fallback")


def generate_deterministic_insights(analysis_type, selected_columns, result):
    return _fallback_explanation(prepare_explanation_evidence(analysis_type, selected_columns, result))


def format_explanation_text(components):
    findings = "\n".join(f'- {item["title"]}: {item["takeaway"]}' for item in components["insights"])
    return (f'{components["summary"]}\n\nKey Findings:\n{findings}'
            f'\n\nRecommended Next Step: {components["recommended_action"]}')


def generate_fallback_ai_explanation(analysis_type, selected_columns, result):
    return format_explanation_text(generate_deterministic_insights(analysis_type, selected_columns, result)), None


def _sanitize_insight_title(title, default_title=""):
    """Convert question-phrased titles into clear, beginner-friendly insight headlines."""
    if not title or not isinstance(title, str):
        return default_title
    clean = title.strip().rstrip("?").strip()
    clean = clean.replace("**", "").replace("__", "").strip()

    lower = clean.lower()
    if lower.startswith("are differences across categories meaningful"):
        return "Product Categories Have Very Similar Averages"
    elif lower.startswith("how closely do categories cluster"):
        return "Categories Cluster Closely Around the Benchmark"
    elif lower.startswith("has the average price increased") or lower.startswith("did the average price increase"):
        return "Average Prices Increased Over Time"
    elif lower.startswith("how stable is"):
        clean = re.sub(r'^how\s+stable\s+is\s+', '', clean, flags=re.IGNORECASE)
        clean = f"{clean} Remained Steady Over Time"
    elif lower.startswith("what direction did"):
        clean = re.sub(r'^what\s+direction\s+did\s+', '', clean, flags=re.IGNORECASE)
        clean = re.sub(r'\s+follow\s+over\s+time', ' Trend Over Time', clean, flags=re.IGNORECASE)
    elif lower.startswith("when did the highest"):
        clean = "Performance Reached Its Highest Level"
    elif lower.startswith("where did the sharpest shift"):
        clean = "Sharpest Shift Occurred Between Key Periods"
    elif lower.startswith("which category leads") or lower.startswith("which category demonstrates"):
        clean = re.sub(r'^which\s+category\s+(?:leads|demonstrates\s+performance\s+leadership|holds\s+the\s+highest\s+average)\s*', 'Leading Category Performance', clean, flags=re.IGNORECASE)
    elif lower.startswith("how substantial is the gap") or lower.startswith("how large is the difference"):
        clean = "Wide Performance Gap Separates Groups"
    elif lower.startswith("do the two variables move"):
        clean = "Variables Show Measurable Co-Movement"
    elif lower.startswith("is the data symmetrical") or lower.startswith("is the distribution"):
        clean = "Distribution Shape and Spread"
    elif lower.startswith("were any unusual") or lower.startswith("are there outliers"):
        clean = "Unusual Values Detected in Dataset"
    elif lower.startswith("what is the central baseline"):
        clean = "Central Baseline and Typical Values"
    elif lower.startswith("how "):
        clean = re.sub(r'^how\s+', '', clean, flags=re.IGNORECASE)
    elif lower.startswith("what "):
        clean = re.sub(r'^what\s+', '', clean, flags=re.IGNORECASE)
    elif lower.startswith("why "):
        clean = re.sub(r'^why\s+', '', clean, flags=re.IGNORECASE)
    elif lower.startswith("is ") or lower.startswith("are "):
        clean = re.sub(r'^(?:is|are)\s+', '', clean, flags=re.IGNORECASE)
    elif lower.startswith("did ") or lower.startswith("does ") or lower.startswith("do "):
        clean = re.sub(r'^(?:did|does|do)\s+', '', clean, flags=re.IGNORECASE)

    clean = clean.strip().rstrip("?").strip()
    if clean:
        clean = clean[0].upper() + clean[1:]
    if len(clean) < 10 and default_title:
        return default_title
    return clean or default_title


def _sanitize_insight_badge(badge, default_badge="KEY FINDING"):
    """Normalize badge labels to beginner-friendly, meaningful tags."""
    if not badge or not isinstance(badge, str):
        return default_badge
    b = badge.strip().upper().replace("**", "").strip()
    replacements = {
        "PARITY": "SIMILAR RESULTS",
        "BENCHMARK CLUSTERING": "BALANCED GROUPS",
        "LEADERSHIP": "HIGHEST AVERAGE",
        "LEADING SEGMENT": "HIGHEST AVERAGE",
        "LEADING": "HIGHEST AVERAGE",
        "PERFORMANCE GAP": "WIDE GAP",
        "GAP": "WIDE GAP",
        "MODERATE SPREAD": "MODERATE GAP",
        "GROUP DISTRIBUTION": "ABOVE AVERAGE",
        "BENCHMARK SPLIT": "ABOVE AVERAGE",
        "STABILITY": "STEADY BASELINE",
        "LOW VOLATILITY": "LOW VARIATION",
        "PERIOD FLUCTUATION": "TEMPORARY SWINGS",
        "OPERATING BOUNDS": "OPERATING RANGE",
        "GROWTH TREND": "INCREASING TREND",
        "CONTRACTION TREND": "DECREASING TREND",
        "EXTREMES": "PEAK VALUE",
        "MOMENTUM": "BIGGEST SHIFT",
        "NO CORRELATION": "NO CORRELATION",
        "INDEPENDENCE": "INDEPENDENT VARIABLES",
        "CORRELATION": "POSITIVE RELATIONSHIP",
        "EXPLAINED VARIANCE": "EXPLAINED VARIANCE",
        "INTERPRETATION": "IMPORTANT CONTEXT",
        "CENTRAL TENDENCY": "TYPICAL VALUE",
        "SKEWNESS": "DISTRIBUTION SHAPE",
        "IQR SPREAD": "CORE RANGE",
        "DOMINANCE": "LARGEST SHARE",
        "CONCENTRATION": "HIGH CONCENTRATION",
        "MINORITY SHARE": "SMALLEST SHARE",
        "ANOMALIES": "UNUSUAL VALUES",
        "ANOMALY": "UNUSUAL VALUES",
        "DEVIATION": "EXTREME VALUE",
    }
    return replacements.get(b, b)


def _deduplicate_insights(insights, base_insights=None):
    """Ensure no two insights communicate essentially the same finding."""
    if not insights or len(insights) <= 1:
        return insights

    unique_insights = []
    seen_themes = set()

    def get_theme(ins):
        t = (ins.get("title", "") + " " + ins.get("stage_label", "") + " " + ins.get("takeaway", "")[:60]).lower()
        if any(w in t for w in ["similar", "parity", "uniform", "cluster", "balanced"]):
            return "similarity"
        if any(w in t for w in ["lead", "highest", "top category", "outpace"]):
            return "leadership"
        if any(w in t for w in ["gap", "spread", "bottom", "difference"]):
            return "gap"
        if any(w in t for w in ["steady", "stable", "drift"]):
            return "stability"
        if any(w in t for w in ["increase", "growth", "upward"]):
            return "increase"
        if any(w in t for w in ["decrease", "contraction", "downward"]):
            return "decrease"
        if any(w in t for w in ["peak", "extreme", "highest level"]):
            return "peak"
        if any(w in t for w in ["uncorrelated", "no correlation", "independent"]):
            return "uncorrelated"
        return ins.get("title", "").strip().lower()

    for ins in insights:
        theme = get_theme(ins)
        if theme in seen_themes:
            continue
        seen_themes.add(theme)
        unique_insights.append(ins)

    return unique_insights


def extract_explanation_components(ai_explanation, analysis_type=None, selected_columns=(), result=None, *, evidence=None, column_roles=None):
    if evidence is None:
        evidence = prepare_explanation_evidence(analysis_type, selected_columns, result)
    if not isinstance(ai_explanation, str):
        return _fallback_explanation(evidence)
    parsed, error = parse_ai_quick_examples(ai_explanation)
    if error:
        print("[AI Explanation] JSON parsing failed")
        return _fallback_explanation(evidence)
    validated = validate_explanation(parsed, evidence, column_roles)
    if validated is None:
        return _fallback_explanation(evidence)
    validated["recommended_action_source"] = "AI"
    if validated["recommended_action"] is None:
        fallback = _fallback_explanation(evidence)
        validated["recommended_action"] = fallback["recommended_action"]
        validated["recommended_action_source"] = fallback["recommended_action_source"]
    return validated


# Validate AI visualization recommendation
def validate_ai_visualization_recommendation(
    recommendation
):

    # التحقق من أن التوصية عبارة عن Dictionary
    if not isinstance(recommendation, dict):

        return False, (
            "AI recommendation must be a JSON object"
        )

    # التحقق من وجود charts
    if "charts" not in recommendation:

        return False, (
            "Missing required field: charts"
        )

    charts = recommendation["charts"]

    # التحقق من أن charts عبارة عن List
    if not isinstance(charts, list):

        return False, (
            "charts must be a list"
        )

    # يجب أن تحتوي التوصية على عدد رسوم صحيح (بين 1 و 4 رسوم)
    if not (1 <= len(charts) <= 4):

        return False, (
            "AI must recommend between 1 and 4 charts"
        )

    # التحقق من كل رسم
    for index, chart in enumerate(charts):

        if not isinstance(chart, dict):

            return False, (
                f"Chart {index + 1} must be an object"
            )

        required_fields = [
            "chart_id",
            "purpose",
            "visualization_options",
            "reason"
        ]

        for field in required_fields:

            if field not in chart:

                return False, (
                    f"Chart {index + 1} is missing "
                    f"required field: {field}"
                )

        # التحقق من رقم الرسم
        if chart["chart_id"] != index + 1:

            return False, (
                f"Chart {index + 1} has an invalid chart_id"
            )

        # التحقق من purpose
        if (
            not isinstance(chart["purpose"], str)
            or not chart["purpose"].strip()
        ):

            return False, (
                f"Chart {index + 1} has an invalid purpose"
            )

        # التحقق من reason
        if (
            not isinstance(chart["reason"], str)
            or not chart["reason"].strip()
        ):

            return False, (
                f"Chart {index + 1} has an invalid reason"
            )

        visualization_options = (
            chart["visualization_options"]
        )

        # يجب أن تكون خيارات الرسم List
        if not isinstance(visualization_options, list):

            return False, (
                f"Chart {index + 1}: "
                "visualization_options must be a list"
            )

        # يجب أن يحتوي كل رسم على خيار واحد إلى ثلاثة
        if not 1 <= len(visualization_options) <= 3:

            return False, (
                f"Chart {index + 1} must have "
                "1 to 3 visualization options"
            )

        normalized_options = []

        # التحقق من كل نوع Visualization
        for visualization in visualization_options:

            normalized_type = normalize_visualization_type(
                visualization
            )

            if not normalized_type:

                return False, (
                    f"Unsupported visualization type: "
                    f"{visualization}"
                )

            # منع تكرار نفس النوع
            if normalized_type in normalized_options:

                return False, (
                    f"Duplicate visualization option: "
                    f"{normalized_type}"
                )

            normalized_options.append(normalized_type)

        # حفظ الخيارات بعد توحيد أسمائها
        chart["visualization_options"] = (
            normalized_options
        )

    return True, None

# الحصول على توصية الـVisualization من Gemini
def get_ai_visualization_recommendation(
    prompt
):

    try:

        response = get_gemini_client().models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt
        )

        # التحقق من وجود رد من Gemini
        if not response or not response.text:

            return (
                None,
                "Gemini returned an empty response"
            )

        # تحويل رد Gemini من JSON نصي إلى Dictionary بعد تنظيف علامات Markdown
        recommendation, parse_error = parse_ai_visualization_recommendation(
            response.text
        )

        if parse_error or not recommendation:
            return None, parse_error or "Gemini returned an invalid JSON response"

        # التحقق من صحة توصية الرسوم البيانية
        is_valid, validation_error = (
            validate_ai_visualization_recommendation(
                recommendation
            )
        )

        # إرجاع الخطأ إذا كانت التوصية غير صحيحة
        if not is_valid:

            return (
                None,
                validation_error
            )

        # إرجاع التوصية بعد التحقق منها
        return recommendation, None

    except Exception as error:

        error_message = str(error)
        print("Gemini Visualization Error:", repr(error))

        # التعامل مع تجاوز Gemini للحد المسموح
        if (
            "429" in error_message
            or "RESOURCE_EXHAUSTED" in error_message
        ):

            return (
                None,
                "Gemini quota has been exceeded. "
                "Please try again after the quota resets."
            )

        # التعامل مع عدم توفر Gemini مؤقتًا
        if (
            "503" in error_message
            or "UNAVAILABLE" in error_message
        ):

            return (
                None,
                "Gemini service is temporarily unavailable. "
                "Please try again later."
            )

        # التعامل مع الأخطاء الأخرى
        return (
            None,
            f"Gemini request failed: {error_message}"
        )

# Validate logical compatibility of AI visualization recommendation
def validate_ai_visualization_semantics(
    recommendation,
    column_types,
    analysis_type
):

    selected_types = list(column_types.values())

    numeric_count = selected_types.count("numeric")
    categorical_count = selected_types.count("categorical")
    date_count = selected_types.count("date")

    def is_visualization_suitable(visualization):

        # Descriptive analysis
        if analysis_type == "descriptive":

            if visualization in [
                "frequency_bar_chart",
                "pie_chart",
                "donut_chart"
            ]:
                return categorical_count > 0

            if visualization in [
                "frequency_histogram",
                "box_plot",
                "density_area_curve"
            ]:
                return numeric_count > 0

            if visualization in [
                "vertical_bar_chart",
                "horizontal_bar_chart",
                "lollipop_chart"
            ]:
                return (
                    categorical_count > 0
                    and numeric_count > 0
                )

            return False

        # Comparative analysis
        if analysis_type == "comparative":

            if visualization in [
                "vertical_bar_chart",
                "horizontal_bar_chart",
                "lollipop_chart",
                "stacked_proportional_bar",
                "box_plot"
            ]:
                return (
                    categorical_count > 0
                    and numeric_count > 0
                )

            if visualization in [
                "line_chart",
                "area_chart",
                "step_line_chart"
            ]:
                return (
                    date_count > 0
                    and numeric_count > 0
                )

            return False

        # Relationship analysis
        if analysis_type == "relationship":

            if numeric_count < 2:
                return False

            if visualization == "scatter_plot_with_trendline":
                return True

            if visualization == "bubble_chart":
                return numeric_count >= 3

            return False

        # Distribution analysis
        if analysis_type == "distribution":

            return (
                numeric_count > 0
                and visualization in [
                    "frequency_histogram",
                    "box_plot",
                    "density_area_curve"
                ]
            )

        # Outlier analysis
        if analysis_type == "outlier":

            return (
                numeric_count > 0
                and visualization in [
                    "box_plot",
                    "frequency_histogram"
                ]
            )

        return False

    # التحقق من صلاحية جميع خيارات الرسوم الثلاثة
    for chart in recommendation["charts"]:

        for visualization in chart["visualization_options"]:

            if not is_visualization_suitable(visualization):

                return False, (
                    f"Visualization '{visualization}' "
                    f"is not suitable for "
                    f"'{analysis_type}' analysis."
                )

    return True, None


# Validate complete AI visualization recommendation
def validate_complete_ai_visualization(
    recommendation,
    column_types,
    analysis_type
):

    # التحقق من بنية التوصية
    is_valid, error = (
        validate_ai_visualization_recommendation(
            recommendation
        )
    )

    if not is_valid:
        return False, error

    # التحقق من ملاءمة الرسوم للتحليل
    is_valid, error = (
        validate_ai_visualization_semantics(
            recommendation,
            column_types,
            analysis_type
        )
    )

    if not is_valid:
        return False, error

    return True, None


# ============================================================
# Rule-Based Visualizations & Explanations Fallbacks
# ============================================================

def recommend_fallback_visualizations(dataframe, selected_columns, analysis_type):
    """
    Generate dynamic, non-redundant chart recommendations based on analytical findings.
    Returns 1, 2, or 3 charts without filler or duplicate perspectives.
    Acts as a 100% reliable fallback when Gemini is unavailable.
    """
    numerical_columns = [
        col for col in selected_columns
        if pd.api.types.is_numeric_dtype(dataframe[col])
    ]
    datetime_columns = [
        col for col in selected_columns
        if col not in numerical_columns and infer_column_data_type(dataframe[col]) == "datetime"
    ]

    categorical_columns = [
        col for col in selected_columns
        if col not in numerical_columns and col not in datetime_columns
    ]

    has_num = len(numerical_columns) > 0
    has_date = len(datetime_columns) > 0
    has_cat = len(categorical_columns) > 0

    charts = []

    if analysis_type == "comparative":
        if has_date and has_num:
            charts.append({
                "chart_id": 1,
                "purpose": "Trend Analysis Over Time",
                "visualization_options": ["line_chart", "area_chart", "step_line_chart"],
                "reason": "Examine how metrics change across sequential dates."
            })
            if len(dataframe) > 1:
                charts.append({
                    "chart_id": 2,
                    "purpose": "Periodic Volume Comparison",
                    "visualization_options": ["vertical_bar_chart", "horizontal_bar_chart"],
                    "reason": "Compare total volumes across distinct time segments."
                })
        elif has_cat and has_num:
            cat_name = categorical_columns[0]
            num_name = numerical_columns[0]
            charts.append({
                "chart_id": 1,
                "purpose": f"{cat_name} Performance Comparison",
                "visualization_options": ["vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart"],
                "reason": f"Compare average {num_name} across distinct {cat_name} groups."
            })
            distinct_cnt = dataframe[cat_name].nunique() if cat_name in dataframe else 0
            if distinct_cnt > 1:
                charts.append({
                    "chart_id": 2,
                    "purpose": f"{cat_name} Proportional Contribution",
                    "visualization_options": ["stacked_proportional_bar"],
                    "reason": f"Show percentage contribution of each {cat_name} toward total {num_name}."
                })
        else:
            charts.append({
                "chart_id": 1,
                "purpose": "Primary Comparison",
                "visualization_options": ["vertical_bar_chart", "horizontal_bar_chart"],
                "reason": "Compare metrics across groups."
            })

    elif analysis_type in ["relationship", "correlation"]:
        charts.append({
            "chart_id": 1,
            "purpose": "Correlation & Association",
            "visualization_options": ["scatter_plot_with_trendline"],
            "reason": "Explore relationships and dependencies between variables."
        })
        if len(numerical_columns) >= 3:
            charts.append({
                "chart_id": 2,
                "purpose": "Multi-variable Dimension",
                "visualization_options": ["bubble_chart"],
                "reason": "Compare three dimensions simultaneously."
            })

    elif analysis_type in ["distribution", "outlier"]:
        charts.append({
            "chart_id": 1,
            "purpose": "Value Distribution",
            "visualization_options": ["frequency_histogram", "density_area_curve"],
            "reason": "Examine the shape and skewness of the value distribution."
        })
        charts.append({
            "chart_id": 2,
            "purpose": "Quartiles & Outlier Spread",
            "visualization_options": ["box_plot"],
            "reason": "Identify quartiles, medians, and statistical outliers."
        })

    else:  # descriptive
        if has_cat and len(categorical_columns) == 1:
            col_name = categorical_columns[0]
            charts.append({
                "chart_id": 1,
                "purpose": f"{col_name} Distribution & Share",
                "visualization_options": ["frequency_bar_chart", "donut_chart", "pie_chart"],
                "reason": f"Display occurrence counts and proportional share for each {col_name}."
            })
        elif has_cat and len(categorical_columns) > 1:
            charts.append({
                "chart_id": 1,
                "purpose": f"{categorical_columns[0]} Distribution",
                "visualization_options": ["frequency_bar_chart", "donut_chart", "pie_chart"],
                "reason": f"Display counts and proportions for {categorical_columns[0]}."
            })
            charts.append({
                "chart_id": 2,
                "purpose": f"{categorical_columns[1]} Distribution",
                "visualization_options": ["frequency_bar_chart", "donut_chart", "pie_chart"],
                "reason": f"Display counts and proportions for {categorical_columns[1]}."
            })
        elif has_num:
            charts.append({
                "chart_id": 1,
                "purpose": "Numerical Distribution",
                "visualization_options": ["frequency_histogram", "density_area_curve"],
                "reason": "Examine the distribution of numeric values."
            })
            charts.append({
                "chart_id": 2,
                "purpose": "Spread & Median",
                "visualization_options": ["box_plot"],
                "reason": "Review statistical quartiles and dispersion."
            })

    # Return genuine dynamic charts (1 to 3), without filler cards!
    for idx, c in enumerate(charts):
        c["chart_id"] = idx + 1

    return {"charts": charts if charts else [{
        "chart_id": 1,
        "purpose": "Analytical Overview",
        "visualization_options": ["vertical_bar_chart" if has_cat else "box_plot" if has_num else "line_chart"],
        "reason": "Provides structured insight into dataset records."
    }]}

