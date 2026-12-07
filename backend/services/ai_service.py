import os
import json
import math
import re
import concurrent.futures

import pandas as pd
from dotenv import load_dotenv
from google import genai

from services.explanation_validation import display_decimal_places, format_display_number, format_verified_text, validate_explanation

from services.visualization_service import (
    SUPPORTED_VISUALIZATIONS, execute_stacked_proportional_bar
)

from services.dataset_service import (
    analysis_blocked_columns,
    normalize_missing_values,
    read_saved_dataset,
    read_analysis_exclusions,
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
    dataframe = normalize_missing_values(dataframe.drop(columns=read_analysis_exclusions(file_path), errors="ignore"))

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
3. A reason naming the recommended columns and explaining why they fit the analysis.

Write the reason in simple, natural English. Prefer one sentence. Use at most two
short sentences and 35 words total. Use the actual column names and focus on the
most relevant reason. Skip introductions, repeated information, technical terms,
and general definitions. Use the dataset context. Describe what the columns
allow the user to examine without predicting findings or claiming a result.

Match the reason to the analysis these columns support. For a trend, say what
can be tracked over time. For a comparison, name what can be compared across
groups. For category frequency, name what can be counted. For distribution,
name the values whose spread can be explored. For correlation, name the two
measures whose association can be checked without suggesting that one causes
the other.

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


def get_ai_quick_examples(prompt, timeout=10.0):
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
    dataframe = dataframe.drop(columns=analysis_blocked_columns(dataframe))
    if dataframe.shape[1] == 0:
        return [], None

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

    column_types = {}

    for column in selected_columns:
        role = (roles_by_column or {}).get(column)
        if role is None:
            values = selected_data[column]
            if isinstance(values, pd.DataFrame):
                values = values.iloc[:, 0]
            role = get_quick_goal_column_role(values)
        column_types[column] = {"numeric": "numeric", "datetime": "date"}.get(role, "categorical")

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
        "title": "Category Frequency Analysis",
        "requirements": "Single Categorical Dimension",
        "description": "Examines value distribution, category frequencies, proportions, or percentage shares.",
    },
    "desc_numeric": {
        "title": "Distribution & Spread Analysis",
        "requirements": "Single Numeric Variable",
        "description": "Analyzes the statistical spread, variance, range, skewness, and central tendency of numeric values.",
    },
    "correlation": {
        "title": "Relationship / Correlation Analysis",
        "requirements": "Numeric + Numeric Variables",
        "description": "Describes the direction and strength of the straight-line association between two numeric variables.",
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
        reason = "Rule-based recommendation: Multiple numeric variables match the correlation analysis goal."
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


def _fmt_stat(value, places=2):
    if not _has_stat(value):
        return "unavailable"
    if value == 0:
        return "0"
    return format_display_number(value, places)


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


def _periods_move_both_ways(result):
    measure = result.get("aggregation_method", "mean")
    values = [row.get(measure) for row in result.get("comparison", [])]
    values = [value for value in values if _has_stat(value)]
    pairs = list(zip(values, values[1:]))
    return any(a < b for a, b in pairs) and any(a > b for a, b in pairs)


def _unequal_trend_coverage(note, first_days=None, last_days=None):
    return (
        first_days is not None and last_days is not None and first_days != last_days
    ) or "Results may not be directly comparable." in (note or "")


def _trend_findings(result):
    trend = result.get("temporal_trend") or {}
    measure = result.get("measure_column", "Value")
    aggregation = result.get("aggregation_label", "Average")
    measure_label = measure if measure.replace("_", " ").casefold().startswith(aggregation.casefold() + " ") else f"{aggregation} {measure}"
    change = trend.get("net_change")
    if not _has_stat(change):
        if result.get("total_groups") == 1:
            return [_finding(f"Only one period for {measure}", "INSUFFICIENT DATA", "Unavailable",
                             "The data contains one usable period.",
                             f"With only one period, we cannot tell whether {measure} usually rises or falls over time.")]
        return []

    pct = trend.get("pct_change")
    interval = result.get("time_interval")
    grouped_periods = interval in ("weekly", "monthly", "yearly")
    start = trend.get("start_period")
    end = trend.get("end_period")
    direction = "rose" if change > 0 else "fell" if change < 0 else "did not change"
    title = f"{measure_label} {direction} from start to finish"
    label = "NET CHANGE"
    if _has_stat(pct):
        if trend.get("is_stable"):
            label = "SMALL NET CHANGE"

    places = display_decimal_places(trend.get(key) for key in ("start_val", "end_val", "peak_val", "min_val"))
    takeaway = f"{measure_label} {direction} from the first recorded period to the last."
    if all(_has_stat(trend.get(key)) for key in ("start_val", "end_val")):
        first = _fmt_stat(trend["start_val"], places)
        last = _fmt_stat(trend["end_val"], places)
        takeaway = (f"{measure_label} went from {first} to {last} between {start} and {end}."
                    if start and end else f"{measure_label} went from {first} in the first period to {last} in the last.")
    if result.get("time_interval"):
        takeaway += f' Values are grouped {result["time_interval"]}.'
    if _has_stat(pct):
        takeaway += f" That is a {_fmt_stat(pct)}% change."
    elif trend.get("start_val") == 0:
        takeaway += " A percentage change is unavailable because the starting value was zero."

    metric = f"{_fmt_stat(pct)}%" if _has_stat(pct) else _fmt_stat(change)
    moves_both_ways = _periods_move_both_ways(result)
    meaning = ("An increase in one period could be followed by a drop in the next. The ending value tells only part of the story."
               if moves_both_ways else
               "Look at the periods in between to see when the biggest changes happened.")
    if _has_stat(trend.get("peak_val")) and trend["peak_val"] == trend.get("min_val"):
        meaning = f"The same {measure_label} was recorded in every observed period."
    coverage_note = result.get("coverage_note", "")
    days = list((result.get("observed_days") or {}).values())
    unequal_coverage = _unequal_trend_coverage(coverage_note, days[0], days[-1]) if days else _unequal_trend_coverage(coverage_note)
    if unequal_coverage:
        period = {"weekly": "weeks", "monthly": "months", "yearly": "years"}.get(interval, "periods")
        limitation = f"The first and last {period} contain different numbers of recorded days, so comparing them directly may be misleading."
        other_limits = re.sub(
            r"The first period has \d+ recorded days? and the last has \d+\. Results may not be directly comparable\.\s*",
            "", coverage_note,
        )
        coverage_note = f"{limitation} {other_limits}".strip()
    findings = [_finding(title, label, metric, takeaway, meaning)]
    peak = trend.get("peak_val")
    low = trend.get("min_val")
    if trend.get("peak_period") and _has_stat(peak) and peak != low:
        preposition = "in the week of" if interval == "weekly" else "in" if interval in ("monthly", "yearly") else "on"
        text = f'{measure_label} reached {_fmt_stat(peak, places)} {preposition} {trend["peak_period"]}.'
        if trend.get("min_period") and _has_stat(low):
            text += f' The lowest value was {_fmt_stat(low, places)} {preposition} {trend["min_period"]}.'
        peak_title = (f"{measure_label} went up and down" if moves_both_ways
                      else f"When {measure_label} was highest")
        peak_card = _finding(peak_title, "PEAK VALUE", _fmt_stat(peak, places), text,
                             "The busiest period can stand out even if the dates around it were quieter.")
        if unequal_coverage:
            peak_card["what_it_means"] = "Look at the periods around the high and low to see if they stand out on their own."
            findings = [peak_card]
        elif grouped_periods:
            if peak == trend.get("start_val") and low == trend.get("end_val"):
                peak_card["what_it_means"] = "The periods in between show whether the fall happened gradually or mostly at one point."
            else:
                peak_card["what_it_means"] = "The periods around each high or low can show whether it was unusual or part of a longer stretch."
            findings.insert(0, peak_card)
        else:
            findings[0]["takeaway"] += " " + text
            findings.append(peak_card)
    if unequal_coverage and findings[0]["stage_label"] != "PEAK VALUE":
        text = (f"The recorded {measure_label.lower()} was {_fmt_stat(peak, places)} in each period."
                if _has_stat(peak) and peak == low else "The records cover different numbers of days in the first and last periods.")
        findings = [_finding(f"{measure_label} across the recorded periods", "RECORDED VALUE", _fmt_stat(peak, places),
                             text, "Use the chart to see which periods have records.")]
    if coverage_note:
        missing_periods = {"weekly": "weeks", "monthly": "months", "yearly": "years"}.get(interval, "periods")
        findings[0]["what_it_means"] += " " + coverage_note.replace(
            "Some calendar periods have no recorded values.", f"Some {missing_periods} have no records."
        )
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
                         f'For "{top["name"]}", the {label.lower()} {measure} was {_fmt_stat(top_value)}.',
                         f"Only one {group} group had usable data, so there is no other group to compare it with.")]
    places = display_decimal_places([top_value, low_value])
    top_tied = sum(row[aggregation] == top_value for row in result.get("comparison", []))
    low_tied = sum(row[aggregation] == low_value for row in result.get("comparison", []))
    highest_rank = "tied for highest" if top_tied > 1 else "had the highest"
    lowest_rank = "tied for lowest" if low_tied > 1 else "had the lowest"
    highest = f'"{top["name"]}" {highest_rank} {label.lower()} {measure} at {_fmt_stat(top_value, places)}.'
    gap = result.get("gap_value")
    if not bottom.get("name") or not _has_stat(low_value) or not _has_stat(gap):
        return [_finding(f"Highest {label.lower()} {measure}", f"HIGHEST {label.upper()}", _fmt_stat(top_value), highest)]

    spread = f'The difference between "{top["name"]}" and "{bottom["name"]}" was {_fmt_stat(gap)}.'
    pct = result.get("gap_percent")
    if result.get("identical_values"):
        return [_finding(f"{label} {measure} was the same across {group}", "EQUAL VALUES",
                         _fmt_stat(top_value), f"Every group had the same {label.lower()} {measure}.",
                         f"The groups match on {label.lower()} {measure}. Individual records can still differ.")]
    if _has_stat(pct):
        spread += f" That is {_fmt_stat(pct, 1)}% relative to the size of the lowest value."
    elif low_value == 0:
        spread += " A percentage difference is unavailable because the lowest value was zero."
    if result.get("is_parity"):
        return [_finding(f"{label} {measure} values were close across {group}", "SIMILAR RESULTS",
                         _fmt_stat(gap), highest + " " + spread,
                         "The gap tells you how close the groups were. Their order alone does not show that.")]

    gap_label = "WIDE GAP" if result.get("gap_magnitude") == "large" else "GROUP DIFFERENCE"
    meaning = ("A larger total can come from more records, larger values per record, or both."
               if aggregation != "mean" else
               "The group with the highest average per record may have a smaller total if it has fewer records.")
    return [
        _finding(f'"{top["name"]}" {"tied for" if top_tied > 1 else "had"} the highest {label.lower()} {measure}',
                 f"HIGHEST {label.upper()}", _fmt_stat(top_value, places),
                 f'{highest} "{bottom["name"]}" {lowest_rank} at {_fmt_stat(low_value, places)}.',
                 meaning),
        _finding(f"{label} {measure} differed across {group}", gap_label, _fmt_stat(gap),
                 f'The lowest value was {_fmt_stat(low_value, places)}' +
                 (f', shared by {low_tied} groups. ' if low_tied > 1 else f' for "{bottom["name"]}". ') + spread,
                 "Use this gap to judge how far apart the groups were on this measure, even when their rankings look very different."),
    ]


def _relationship_findings(result):
    x = result.get("x_column", "The first column")
    y = result.get("y_column", "the second column")
    r = result.get("correlation")
    if not _has_stat(r):
        return [_finding(f"Correlation for {x} and {y} is unavailable", "INSUFFICIENT DATA", "Unavailable",
                         "To calculate correlation, we need at least two records with both values, and each column must have some different values.",
                         f"These records cannot establish whether higher {x} values tend to occur with higher or lower {y} values.")]

    strength = result.get("strength")
    direction = result.get("direction")
    if direction == "neutral" or strength == "negligible":
        title = f"{x} and {y} showed little linear relationship"
        near_zero = " (close to zero)" if r and _fmt_stat(r) != "0" else ""
        description = f"The correlation between {x} and {y} was {_fmt_stat(r)}{near_zero}."
        meaning = (f"There was no consistent rise or fall in {y} as {x} increased. "
                   "A curved pattern could still be present.")
    elif direction in ("positive", "negative") and strength:
        pattern = "higher values" if direction == "positive" else "lower values"
        tendency = "tended slightly" if strength == "weak" else "tended"
        title = f"{y} {tendency} to {'rise' if direction == 'positive' else 'fall'} as {x} increased"
        description = (f"The correlation between {x} and {y} was {_fmt_stat(r)}. "
                       f"As {x} increased, {pattern} of {y} were more common in these records.")
        meaning = (f"{x} alone gives little guidance about {y} because the observed pattern was weak."
                   if strength == "weak" else f"Individual {x} and {y} pairs can differ from the overall pattern.")
        meaning += " This does not establish cause and effect."
    else:
        title = f"Linear correlation between {x} and {y}"
        description = f"The correlation was {_fmt_stat(r)}."
        meaning = f"Use the paired {x} and {y} values to see how closely individual observations follow the pattern."
    return [_finding(title, "LINEAR CORRELATION", f"r = {_fmt_stat(r)}", description, meaning)]


def _numeric_findings(columns, include_distribution=False):
    findings = []
    for column, stats in columns.items():
        places = display_decimal_places(stats.get(key) for key in ("mean", "median", "q1", "q3"))
        median = stats.get("median")
        if _has_stat(median):
            mean = stats.get("mean")
            text = f"Across records with a valid {column} value, the middle value was {_fmt_stat(median, places)}."
            if _has_stat(mean):
                text += f" The average was {_fmt_stat(mean, places)}."
            meaning = (f"The middle half gives a reference for typical {column} readings. Values outside it can still be ordinary."
                       if include_distribution and _has_stat(stats.get("q1")) and _has_stat(stats.get("q3"))
                       else f"Use the middle value as a reference when deciding whether a {column} reading is high or low.")
            if stats.get("count", 0) >= 2 and _has_stat(stats.get("minimum")) and stats["minimum"] == stats.get("maximum"):
                meaning = f"Every valid {column} reading was the same, so there was no observed variation."
            elif include_distribution:
                shape = {
                    "constant": "Every recorded value was the same.",
                    "symmetric": "The values spread out in a similar way on both sides of the middle.",
                    "uniform": "The values were spread fairly evenly across the range.",
                    "right-skewed": f"The higher {column} values stretch farther from the middle than the lower ones.",
                    "left-skewed": f"The lower {column} values stretch farther from the middle than the higher ones.",
                }.get(stats.get("skew_direction"))
                if shape:
                    meaning = shape
            findings.append(_finding(f"Typical {column} across records", "MIDDLE VALUE", _fmt_stat(median, places), text, meaning))
        if include_distribution and _has_stat(stats.get("q1")) and _has_stat(stats.get("q3")):
            text = f'The middle half of {column} values ran from {_fmt_stat(stats["q1"], places)} to {_fmt_stat(stats["q3"], places)}.'
            findings.append(_finding(f"Spread of {column}", "MIDDLE HALF", _fmt_stat(stats.get("iqr")), text,
                                     "This range helps you see where many values sit. A value outside it can still be ordinary."))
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
                                 "A flagged value may be a valid observation or an error worth checking." if count else
                                 "The check found no unusually distant values. The values can still be spread out."))
    return findings


def _frequency_findings(columns):
    findings = []
    for column, stats in columns.items():
        category = stats.get("top_category")
        count = stats.get("top_count")
        if category is None or not _has_stat(count):
            continue
        tie = stats.get("runner_up_count") == count
        title = f'"{category}" {"tied for the highest count" if tie else "was recorded most often"}'
        text = f'In {column}, "{category}" appeared in {_fmt_stat(count)} records'
        share = stats.get("top_share")
        text += f", or {_fmt_stat(share)}% of the records with a value." if _has_stat(share) else "."
        if tie:
            counts = stats.get("value_counts", {})
            leaders = sum(value == count for value in counts.values())
            if leaders > 1:
                text += f" {leaders} categories shared the highest count."
            else:
                text += " Another category appeared just as often."
        metric = f"{_fmt_stat(share)}%" if _has_stat(share) else _fmt_stat(count)
        counts = stats.get("value_counts", {})
        meaning = "Each record counts once here, regardless of any amounts recorded elsewhere in the dataset."
        if not tie and _has_stat(share) and len(counts) > 1:
            if share < 50:
                meaning = "The leading label was the most common on its own. The other labels together appeared more often."
            elif share > 50:
                meaning = "That label appeared more often than all the other labels combined."
            else:
                meaning = "The other labels together appeared just as often as this one."
        if len(counts) > 1 and len(set(counts.values())) == 1:
            meaning = f"Each recorded {column} label appears equally often, so frequency alone gives no reason to single one out."
        findings.append(_finding(title, "CATEGORY FREQUENCY", metric, text, meaning))
    return findings


def _analysis_findings(analysis_type, columns, result):
    if analysis_type == "proportion" and result.get("top_contributor"):
        largest = result["top_contributor"]
        measure = result["value_column"]
        title = f"{largest['category']} contributed the largest share of {measure}"
        meaning = "A group can make up a large part of the total because it has more records, larger values per record, or both."
        if result.get("share_balance") == "balanced":
            title = f"{measure} was shared nearly evenly across groups"
            meaning = f"The groups contributed similar amounts to total {measure}. Their record counts and averages may still differ."
        share = _fmt_stat(largest["percentage"]) + "%"
        leaders = sum(row["percentage"] == largest["percentage"] for row in result.get("data", []))
        if leaders > 1:
            title = f"{leaders} groups shared the largest contribution to {measure}"
        if leaders > 1 and leaders == len(result["data"]):
            meaning = f"The groups contributed equal amounts to total {measure}. Their record counts and averages may still differ."
        text = (f"{leaders} groups tied for the largest share at {share} each." if leaders > 1
                else f"{largest['category']} accounted for {share} of total {measure}.")
        findings = [_finding(title, "SHARE OF TOTAL", share, text, meaning)]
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
                             "There were not enough valid values to describe this result.",
                             "Check whether the selected columns contain enough usable values to answer your question.")]
    return findings[:4]


def _explanation_facts(analysis_type, stats):
    """Select compact statistical fields. None means the value is unavailable."""
    if analysis_type == "proportion" and stats.get("top_contributor"):
        largest = stats["top_contributor"]
        return [{
            "kind": "proportion", "column": stats["value_column"], "grouping": stats["category_column"],
            "aggregation": "sum", "categories": {"largest_contributor": largest["category"]},
            "top_ties": sum(row["percentage"] == largest["percentage"] for row in stats.get("data", [])),
            "share_balance": stats.get("share_balance"),
            "metrics": {"top_share": largest["percentage"], "smallest_share": stats.get("smallest_share"),
                        "share_spread": stats.get("share_spread"), "category_count": len(stats.get("data", []))},
        }]
    if analysis_type == "trend":
        trend = stats.get("temporal_trend") or {}
        if not _has_stat(trend.get("net_change")):
            return [{"kind": "insufficient", "metrics": {}}]
        recorded_days = list((stats.get("observed_days") or {}).values())
        return [{
            "kind": "trend",
            "time_interval": stats.get("time_interval"),
            "column": stats.get("measure_column"),
            "grouping": stats.get("grouping_column"),
            "aggregation": stats.get("aggregation_method"),
            "coverage_note": stats.get("coverage_note"),
            "change_magnitude": trend.get("trend_magnitude"),
            "moves_both_ways": _periods_move_both_ways(stats),
            "metrics": {key: trend.get(key) for key in (
                "net_change", "pct_change", "start_val", "end_val", "peak_val", "min_val"
            )} | ({"start_recorded_days": recorded_days[0], "end_recorded_days": recorded_days[-1]}
                  if recorded_days else {}),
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
                        "gap_value": stats.get("gap_value"), "gap_percent": stats.get("gap_percent"),
                        "category_count": stats.get("total_groups")},
            "similar_values": stats.get("is_parity"),
            "identical_values": stats.get("identical_values"),
            "top_ties": sum(row[aggregation] == top.get(aggregation) for row in stats.get("comparison", [])),
            "bottom_ties": sum(row[aggregation] == bottom.get(aggregation) for row in stats.get("comparison", [])),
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
            "all_equal": len(values.get("value_counts", {})) > 1 and len(set(values["value_counts"].values())) == 1,
        })
    if analysis_type == "distribution":
        columns = stats.get("metrics") or {}
        keys = ("count", "mean", "median", "std", "minimum", "maximum", "q1", "q3", "iqr", "outlier_count", "outlier_pct")
        kind = "distribution"
    elif analysis_type == "outlier":
        columns = stats.get("outliers") or {}
        keys = ("count", "minimum", "maximum", "outlier_count", "outlier_pct", "lower_bound", "upper_bound", "min_outlier", "max_outlier")
        kind = "outlier"
    else:
        columns = stats.get("numerical_summary") or {}
        keys = ("count", "mean", "median", "std", "minimum", "maximum")
        kind = "descriptive"
    for column, values in columns.items():
        facts.append({"kind": kind, "column": column, **({"shape": values.get("skew_direction")} if kind == "distribution" else {}), "metrics": {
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
        findings = _analysis_findings(goal_type, columns, stats)
        facts = _explanation_facts(goal_type, stats)
        for fact in facts:
            column = fact.get("column")
            if fact["kind"] == "frequency":
                indicators = _frequency_findings({column: stats["categorical_summary"][column]})
            elif fact["kind"] == "descriptive":
                indicators = _numeric_findings({column: stats["numerical_summary"][column]})
            elif fact["kind"] == "distribution":
                metrics = {column: stats["metrics"][column]}
                indicators = _numeric_findings(metrics, include_distribution=True) + _outlier_findings(metrics)
            elif fact["kind"] == "outlier":
                indicators = _outlier_findings({column: stats["outliers"][column]})
            else:
                indicators = findings
            fact["indicators"] = {
                card["stage_label"]: card["highlight_metric"] for card in indicators
            } or {"INSUFFICIENT DATA": "Unavailable"}
        evidence.append({
            "goal_id": goal.get("goal_id"),
            "goal": goal.get("label") or goal_type,
            "analysis": goal_type,
            "columns": columns,
            "findings": findings,
            "facts": facts,
        })
    return evidence


def build_verified_analytical_evidence(analysis_type, selected_columns, analysis_result):
    return json.dumps(prepare_explanation_evidence(analysis_type, selected_columns, analysis_result), ensure_ascii=False)


def build_ai_explanation_prompt(analysis_type=None, selected_columns=(), analysis_result=None, *, evidence=None, column_roles=None):
    if evidence is None:
        evidence = prepare_explanation_evidence(analysis_type, selected_columns, analysis_result)
    payload = [
        {"result_label": group["goal"], "analysis": group["analysis"], "columns": group["columns"],
             **({"chart_purposes": group["chart_purposes"]} if group.get("chart_purposes") else {}),
             **({"filled_columns": group["filled_columns"]} if group.get("filled_columns") else {}),
             "facts": {
             f"{index}.{fact_index}": {**fact, "indicators": list(fact.get("indicators") or [
                 card["stage_label"] for card in group["findings"]
             ])}
             for fact_index, fact in enumerate(group.get("facts", []), 1)
         }}
        for index, group in enumerate(evidence, 1)
    ]
    correlation_guidance = ""
    if any(fact["kind"] == "correlation" for group in evidence for fact in group.get("facts", [])):
        correlation_guidance = (
            "For correlation, use the supplied strength and direction. If direction is neutral and strength is negligible, "
            "say that a correlation close to zero means the points show little straight-line pattern. A correlation close to zero "
            "does not rule out a curved pattern. For a weak positive or negative result, describe a slight tendency in the "
            "supported direction. If reporting r, copy its signed value exactly in the insight text. "
            "Use 'records' as the unit and avoid 'per transaction' or claims about predictability. "
            "Use the supplied indicator, such as LINEAR CORRELATION. "
        )
    return (
        "Write for someone reading their first data report. Use short, natural sentences with one idea each. "
        "Keep the numbers that answer the reader's question and tell them in everyday language what those numbers describe. "
        "Keep exact column names in structured fields. In the summary and insights, use clear unquoted wording for columns "
        "(for example, total spending for total_spend), without changing what they measure. Keep category names exact and quoted. "
        "Use only the statistics and facts supplied below. Explain what they mean without calculating new results, guessing causes, "
        "inferring significance or independence, or claiming that an endpoint change was steady. "
        "For correlation, use the supplied direction and strength to explain how values tend to move together. "
        "Do not say that changing either variable changes the other. A weak or zero correlation only describes the straight-line pattern. "
        f"{correlation_guidance}"
        "Null metrics are unavailable. "
        "Use records and the measure's own units. Do not assume a currency or a transaction unit from the measure name. "
        "Use digits for quantities, % for percentages, and copy dates from evidence. Use the correct metric word when you give a number. "
        "Answer the actual selected goals using the calculated result for each. If no goal was selected, explain what the selected approach reveals. "
        "Result labels and chart purposes describe the results and do not establish user intent. Write the Bottom Line in one or two complete sentences when possible and cover the important supported goals. "
        "Lead with what the findings mean for the selected goals. Connect findings only when the evidence establishes the connection. Present independent findings separately. "
        "For example, introduce the group with the highest average in one sentence, then explain in the next whether it also led in total share. "
        "Keep each sentence grounded in one cited goal so a reader can tell which chart supports it. "
        "Leave detailed rankings and exact endpoint values and dates to the cards. Use a number in the Bottom Line only when the conclusion needs it. "
        "Put useful numerical evidence in the primary insight text. Cite a value or period as [[fact_id.field]], using the evidence fields below, for example [[1.1.peak_val]] and [[1.1.peak_period]]. "
        "Use change_amount or change_percent for a positive change magnitude only when the wording states its direction. Percent fields include the percent sign. "
        "Keep titles free of numbers. Cite each referenced fact in evidence_ids and put claims from different goals in separate clauses with 'while' or separate sentences. "
        "Cite every goal discussed and put evidence IDs only in evidence_ids. "
        "Give each insight a brief headline that states the finding. Across text and meaning, generally use 2 to 4 meaningful sentences "
        "to explain the chart, adjusting the length to the evidence. Describe a supported pattern, difference, trend or relationship "
        "and explain what it means for these records. Use a number only when it helps the reader understand the point. "
        "Put the most useful supported finding first, regardless of evidence order. Prefer a clear difference or notable pattern over a routine statistic or uncertain endpoint comparison. "
        "Cite one fact per insight and cover every goal across the cards. Add secondary insights only for distinct findings. "
        "Omit the indicator field entirely when the fact has one label. When it has several, set indicator to the matching label only, without a number. Python supplies its display value. "
        "In text, answer what happened using the most relevant verified numbers. In meaning, explain how to read that finding in this dataset, "
        "what it brings into focus, or what question it still leaves open. Give the reader a new point rather than restating the finding. "
        "For a negligible correlation, explain whether higher values of one variable reliably go with higher or lower values of the other in these records. "
        "Avoid repeating the headline, the numbers already on the chart, or the point made in text. "
        "Keep relevant category names exact and quoted. "
        "If a term such as correlation, median, or outlier is needed, explain it briefly in place using everyday words. "
        "Skip formulas, generic advice, and repeated values. Matching average and median do not show that values are balanced or symmetric. "
        "A difference between them alone does not explain why the values are spread out. "
        "Avoid jargon such as fluctuations, endpoints, and trajectories. "
        "For category frequency, describe category labels as recorded entries, not units purchased or popularity. If tied_for_top is true, describe a tie. "
        "Statistics for a separate numeric column describe all valid records. Never attribute them to the leading category without group-level evidence. "
        "Report each supported count or share separately, without adding a combined total. "
        "For distributions, say where the middle half sits. If the verified shape is right- or left-skewed, say the values stretch farther "
        "on the high or low side instead of naming the shape or claiming most values are high or low. Values can fall outside the middle half even when no outliers were flagged. "
        "Use 'median' for the median or 'average' for the mean when quoting either. "
        "No IQR-flagged outliers does not establish low variability, stability, uniformity, normality, data quality, or reliability. Use verified limits or a supported shape to describe the sample. "
        "For relationships, say which higher or lower values were seen together in paired records. "
        "For outliers, use the count and share of valid values. Describe flagged values as high or low only when the supplied outlier values and bounds establish this. "
        "Mention a limitation such as few observations only when the evidence supports it. "
        "Avoid claims about causes, customer motives, predictions, or impact on overall revenue. "
        "For group comparisons, describe the overall differences across groups, naming actual categories where useful. Discuss a numerical gap "
        "when relevant to the goal. Name the actual grouping column: for example, say 'by branch' when the grouping is Branch. "
        "Use 'average per record' and avoid 'significant' or 'significantly'. "
        "If averages are equal, say the averages match. Averages alone cannot establish group totals or what individual records generally do. "
        "For proportion evidence, describe the largest share of the total measure. Skip the gap between shares. "
        "Refer to the measured values in this dataset. Do not infer inventory levels, demand, or revenue from a quantity share. "
        "Use the supplied gap magnitude and share balance. Describe balanced shares as nearly even, parity as a small difference, and identical values as equal. "
        "A largest share is a majority only when the evidence says majority. Call observations records unless the evidence explicitly establishes another unit. "
        "Never infer package sizes, preferences, profitability, or business causes from measured amounts. "
        "For trends, name the time_interval and distinguish a peak or first-to-last change from sustained movement. "
        "If comparing the first and last periods when their recorded day counts differ, explain that limit once, in meaning. "
        "Mention incomplete periods only if the evidence establishes incomplete coverage. "
        "When moves_both_ways is true, say values went up and down across the recorded periods. Explain the change from the first to the last period separately. "
        "Treat the first and last periods as recorded observations. Their totals alone cannot establish an overall pattern, especially when coverage may differ. "
        "When comparing endpoints, say 'from the first period to the last'. Treat monthly dates as month labels, and copy supplied dates for validation. "
        "When an insight card gives dates or values for an endpoint comparison, use the exact periods and matching values. Avoid combining a signed change and its percentage in prose. "
        "When change_magnitude is stable, say the first and last totals were close. Say they match only when they are equal. Do not infer a stable baseline or steady movement between them. "
        "Distinguish start-to-finish change from a local high or low. Describe peaks and lows with their matching values and dates. "
        "Use separate sentences for the endpoint change, the peak, and the low when including more than one. "
        "For local extremes, use 'The highest daily total was' or 'The lowest daily total was' when the periods are days. "
        "For other periods, name the actual period instead of daily. Save words like rose, fell, or dropped for endpoint changes. "
        "Use 'large' or 'small' in everyday descriptions when supported, and avoid the word 'significant'. "
        "Suggest one follow-up analysis the user can run in DataNarrator using only the eligible columns listed below. "
        "Offer a different view or a different eligible column, and say what new question it could answer. "
        "Declare the exact column names, use at least one cited column, and use a compatible analysis_type: trend (date and number), comparison "
        "(category and number), desc_freq (category), desc_numeric (number), or correlation (two numbers). "
        "If the cited result lacks usable data and no follow-up analysis is suitable, use inspect to suggest checking those columns. Cite the motivating fact. "
        "Suggest checking filled values only when the evidence makes that relevant to the finding's reliability. "
        "Return JSON only: "
        '{"summary":{"text":"...","evidence_ids":["1.1"]},'
        '"insights":[{"title":"...","text":"...","meaning":"...","indicator":"...","evidence_ids":["1.1"]}],'
        '"next_step":{"text":"...","evidence_ids":["1.1"],"columns":["..."],"analysis_type":"inspect"}}. '
        "Provide 1 to 4 distinct insights. Available columns (name to role): "
        + json.dumps(column_roles or {}, ensure_ascii=False, separators=(",", ":"))
        + " Actual user selection: "
        + json.dumps(evidence[0].get("selection", {}), ensure_ascii=False, separators=(",", ":"))
        + ". Evidence: " + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )


def _fallback_summary_sentence(fact, columns):
    kind = fact["kind"]
    column = fact.get("column")
    metrics = fact["metrics"]
    categories = fact.get("categories", {})
    if kind == "frequency":
        if fact.get("all_equal"):
            return f"All recorded categories for {column} appeared equally often."
        category = categories["most_frequent"]
        rank = "tied for the most records" if fact.get("tied_for_top") else "appeared most often"
        return f'Among the recorded categories for {column}, "{category}" {rank}.'
    if kind == "descriptive" and _has_stat(metrics.get("median")):
        if metrics.get("count", 0) >= 2 and _has_stat(metrics.get("minimum")) and metrics["minimum"] == metrics.get("maximum"):
            return f"Every record with a {column} value showed the same number."
        return f'Across records with a valid {column} value, the middle value was {_fmt_stat(metrics["median"])}.'
    if kind == "distribution" and _has_stat(metrics.get("q1")) and _has_stat(metrics.get("q3")):
        places = display_decimal_places([metrics["q1"], metrics["q3"]])
        middle = f'The middle half of {column} ran from {_fmt_stat(metrics["q1"], places)} to {_fmt_stat(metrics["q3"], places)}'
        count = metrics.get("outlier_count")
        if count == 0:
            return middle + ", and the check found no unusually distant values."
        if _has_stat(count):
            return middle + f', with {_fmt_stat(count)} {"value" if count == 1 else "values"} flagged as unusual.'
        return middle + "."
    if kind == "comparison" and fact.get("identical_values"):
        measure = "average per record" if fact.get("aggregation") == "mean" else "total"
        return f'The {measure} for {column} was the same across {fact["grouping"]} groups.'
    if kind == "comparison" and categories.get("highest") and categories.get("lowest"):
        top_rank = "tied for the highest" if fact.get("top_ties", 0) > 1 else "had the highest"
        measure = f"average {column} per record" if fact.get("aggregation") == "mean" else f"total {column}"
        return f'"{categories["highest"]}" {top_rank} {measure}.'
    if kind == "proportion" and categories.get("largest_contributor"):
        ties = fact.get("top_ties", 0)
        if ties > 1 and ties == metrics.get("category_count"):
            return f"All groups contributed equally to total {column}."
        if ties > 1:
            return f"{ties} groups shared the largest contribution to {column}."
        return f'"{categories["largest_contributor"]}" contributed the largest share of {column}.'
    if kind == "trend":
        interval = fact.get("time_interval")
        period = interval.capitalize() if interval else "Period"
        if fact.get("aggregation") == "mean":
            subject = f"{period} averages for {column}"
        elif column and column.replace("_", " ").lower().startswith("total "):
            subject = f"{period} {column}"
        else:
            subject = f"{period} totals for {column}"
        change = metrics.get("net_change")
        pattern = f"{subject} went up and down across the recorded periods. " if fact.get("moves_both_ways") else ""
        if _unequal_trend_coverage(fact.get("coverage_note"), metrics.get("start_recorded_days"), metrics.get("end_recorded_days")):
            return pattern.strip() or f"{subject} came from periods with different numbers of recorded days."
        if change == 0:
            if _has_stat(metrics.get("peak_val")) and metrics["peak_val"] == metrics.get("min_val"):
                return f"{subject} held the same value in every recorded period."
            return pattern + f"{subject} were equal in the first and last recorded periods."
        if fact.get("change_magnitude") == "stable":
            return pattern + f"{subject} were close in the first and last recorded periods."
        if _has_stat(change):
            direction = "higher" if change > 0 else "lower"
            finish = f"{subject} ended {direction} than in the first recorded period"
            return finish + ", even though the values went up and down along the way." if pattern else finish + "."
    if kind == "outlier":
        count = metrics.get("outlier_count")
        if count == 0:
            return f"The check found no unusually distant {column} values. They can still differ from one another."
        if _has_stat(count):
            return f"The outlier check identified unusual {column} values that may be real exceptions within these records."
    if kind == "correlation" and not _has_stat(metrics.get("correlation")):
        return f'We could not tell whether {" and ".join(columns)} followed a straight-line pattern in these records.'
    if kind == "correlation" and fact.get("strength") == "negligible":
        return f"There was no consistent rise or fall in {columns[1]} as {columns[0]} increased."
    if kind == "correlation" and fact.get("direction") in {"positive", "negative"}:
        direction = "rise" if fact["direction"] == "positive" else "fall"
        tendency = "tended slightly" if fact.get("strength") == "weak" else "tended"
        return f"{columns[1]} {tendency} to {direction} as {columns[0]} increased."
    return ""


def _fallback_next_step(group, finding):
    columns = " and ".join(f'"{column}"' for column in group["columns"])
    fact = next(iter(group.get("facts", [])), {})
    if finding["stage_label"] == "INSUFFICIENT DATA":
        if fact.get("kind") == "correlation":
            return f"Check whether there are enough paired records and whether both {columns} vary before interpreting their relationship."
        return f"Check for missing or unusable values in {columns} to see why the result could not be calculated."
    kind = fact.get("kind")
    measure = fact.get("column") or next(iter(group["columns"]), None)
    grouping = fact.get("grouping")
    if kind in ("comparison", "proportion") and grouping:
        return f'Count the records in each "{grouping}" group to see whether the groups are based on similar numbers of records.'
    if kind == "frequency":
        return f'Compare the category counts for "{measure}" to see whether any smaller groups have very few records.'
    if kind == "distribution":
        return f'Run an outlier check on "{measure}" to see which values, if any, are far from the rest.'
    if kind == "outlier" and (fact.get("metrics", {}).get("outlier_count") or 0) > 0:
        return f'Plot the distribution of "{measure}" to see how far the flagged values sit from the rest.'
    if measure and kind in ("trend", "correlation", "outlier", "descriptive"):
        return f'Plot "{measure}" to see where most values sit and how far apart they are.'
    return f"Check for missing or unusable values in {columns} before drawing a conclusion."


def _render_explanation(evidence, summary_ids, finding_ids, source):
    findings = {
        f"{group_index}.{index}": finding
        for group_index, group in enumerate(evidence, start=1)
        for index, finding in enumerate(group["findings"], start=1)
    }
    lead_group = int(summary_ids[0].split(".")[0]) - 1
    summaries = []
    for key in summary_ids:
        group = evidence[int(key.split(".")[0]) - 1]
        fact_index = int(key.split(".")[1]) - 1
        facts = group.get("facts", [])
        if fact_index >= len(facts) and facts:
            continue
        sentence = _fallback_summary_sentence(facts[fact_index], group["columns"]) if fact_index < len(facts) else ""
        takeaway = findings[key]["takeaway"]
        text = sentence or re.split(r'(?<=[.!])\s+(?=["A-Z])', takeaway, maxsplit=1)[0]
        summaries.append(format_verified_text(text, facts, group["columns"]))
    return {
        "summary": " ".join(dict.fromkeys(summaries)),
        "summary_source": source,
        "insights": [
            {**findings[key], "goal_id": evidence[int(key.split(".")[0]) - 1].get("goal_id"),
             "takeaway_source": source, "meaning_source": source,
             "highlight_sub": " \u00b7 ".join(evidence[int(key.split(".")[0]) - 1]["columns"])}
            for key in finding_ids
        ],
        "recommended_action": _fallback_next_step(evidence[lead_group], findings[summary_ids[0]]),
        "recommended_action_source": source,
        "explanation_source": source,
    }


def _fallback_explanation(evidence):
    finding_ids = [f"{index}.1" for index in range(1, len(evidence) + 1)]
    if len(evidence) == 1:
        finding_ids.extend(f"1.{index}" for index in range(2, len(evidence[0]["findings"]) + 1))
    summary_ids = finding_ids
    if len(evidence) == 1:
        summary_ids = finding_ids[:1] if evidence[0]["analysis"] == "trend" else finding_ids[:2]
    fallback = _render_explanation(evidence, summary_ids, finding_ids, "Rule-Based Fallback")
    comparison = next((fact for group in evidence for fact in group.get("facts", [])
                       if fact["kind"] == "comparison"), None)
    share = next((fact for group in evidence for fact in group.get("facts", [])
                  if fact["kind"] == "proportion"), None)
    if (comparison and share and not comparison.get("identical_values")
            and comparison.get("top_ties", 0) <= 1 and share.get("top_ties", 0) <= 1
            and comparison.get("column") == share.get("column") and comparison.get("grouping") == share.get("grouping")):
        highest = comparison["categories"].get("highest")
        contributor = share["categories"].get("largest_contributor")
        if highest and contributor:
            measure = comparison["column"]
            aggregate = "average per record" if comparison.get("aggregation") == "mean" else "total"
            if highest == contributor:
                product_summary = f'"{highest}" led on both measures: {measure} by {aggregate} and share of total {measure}.'
            else:
                product_summary = (f'"{highest}" led when comparing {measure} by {aggregate}, while "{contributor}" '
                                   f'accounted for the largest share of total {measure}. The two views point to different groups.')
            if len(evidence) == 2:
                fallback["summary"] = product_summary
    for card, key in zip(fallback["insights"], finding_ids):
        group = evidence[int(key.split(".")[0]) - 1]
        card["takeaway"] = format_verified_text(card["takeaway"], group.get("facts", []), group["columns"])
    return _display_explanation_columns(fallback, evidence)


def _present_storyboard(explanation, fallback, evidence, next_step, column_roles):
    """Choose plain display text after factual validation and retain its source."""
    technical = re.compile(
        r"\b(?:endpoint\w*|negligible|coefficient|paired records|statistically significant|"
        r"straight-line (?:association|pattern)|location-level|aggregate(?:d)? totals)\b", re.I
    )
    uneven = {
        group.get("goal_id") for group in evidence if group["analysis"] == "trend"
        and any(_unequal_trend_coverage(fact.get("coverage_note"), fact["metrics"].get("start_recorded_days"),
                                       fact["metrics"].get("end_recorded_days")) for fact in group.get("facts", ()))
    }
    cards = []
    for card in explanation["insights"]:
        goal_id = card["goal_id"]
        candidates = [item for item in fallback["insights"] if item["goal_id"] == goal_id]
        if candidates:
            local = next((item for item in candidates if item["stage_label"] == card["stage_label"]), candidates[0])
            if goal_id in uneven:
                card = candidates[0]
            elif technical.search(card["title"] + " " + card["takeaway"]) or len(card["takeaway"].split()) > 38:
                card = local
            elif local["what_it_means"]:
                card = {**card, "what_it_means": local["what_it_means"], "meaning_source": local["meaning_source"]}
        if not any(existing["takeaway"] == card["takeaway"] for existing in cards):
            cards.append(card.copy())
    primary_goal = evidence[0].get("goal_id")
    if primary_goal in uneven:
        cards.sort(key=lambda card: card["goal_id"] != primary_goal)
    explanation["insights"] = cards

    if uneven or technical.search(explanation["summary"]) or len(explanation["summary"].split()) > 45:
        explanation["summary"] = fallback["summary"]
        explanation["summary_source"] = fallback["summary_source"]

    if explanation["recommended_action_source"] == "AI":
        kind = next_step.get("analysis_type")
        columns = next_step.get("columns", ())
        if kind == "comparison":
            measure = next(column for column in columns if column_roles.get(column) == "numeric")
            group = next(column for column in columns if column_roles.get(column) == "category")
            explanation["recommended_action"] = f'Compare average "{measure}" by "{group}" to see which groups stand out.'
        elif kind == "desc_freq":
            explanation["recommended_action"] = f'Count the records for each "{columns[0]}" category to see which ones appear most often.'
        elif kind == "desc_numeric":
            explanation["recommended_action"] = f'Plot "{columns[0]}" to see where most values sit and whether any stand out.'
        elif kind == "correlation":
            explanation["recommended_action"] = f'Plot "{columns[0]}" against "{columns[1]}" to see whether higher values of one usually go with higher or lower values of the other.'
        elif kind == "trend":
            measure = next(column for column in columns if column_roles.get(column) == "numeric")
            date = next(column for column in columns if column_roles.get(column) == "datetime")
            explanation["recommended_action"] = f'Plot "{measure}" by "{date}" to see when it rose or fell.'

    sources = {explanation["summary_source"], explanation["recommended_action_source"]}
    for card in cards:
        sources.update((card["takeaway_source"], card["meaning_source"]))
    explanation["explanation_source"] = "Mixed" if len(sources) > 1 else next(iter(sources))
    return explanation


def _display_explanation_columns(explanation, evidence, column_roles=None):
    """Use readable names in prose after validation, preserving category labels."""
    columns = set(column_roles or ()) | {column for group in evidence for column in group["columns"]}
    categories = {value.casefold() for group in evidence for fact in group.get("facts", [])
                  for value in fact.get("categories", {}).values() if isinstance(value, str)}
    names = {}
    has_relationship = any(group["analysis"] == "relationship" for group in evidence)
    for column in columns:
        if re.fullmatch(r"[A-Za-z]+(?:_[A-Za-z]+)+", column) and column.casefold() not in categories:
            label = column.replace("_", " ").lower()
            names[column.casefold()] = "total spending" if label == "total spend" else label
    if not names and not has_relationship:
        return explanation
    alternatives = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
    pattern = re.compile(r'(?<!\w)(?:"[^"\n]+"|' + alternatives + r')(?!\w)', re.I) if names else None

    def readable(text):
        def replace(match):
            name = match.group().strip('"').casefold()
            label = names.get(name)
            if not label:
                return match.group()
            prefix = text[:match.start()].rstrip()
            if name == "total_spend" and re.search(r"\baverage$", prefix, re.I):
                return "spending"
            return label.capitalize() if not prefix or prefix.endswith((".", "!", "?")) else label
        if pattern:
            text = pattern.sub(replace, text)
        if "delivery_days" in names:
            def delivery_time(match):
                phrase = "longer delivery times" if match[1].lower() == "higher" else "shorter delivery times"
                return phrase.capitalize() if match[1][0].isupper() else phrase

            text = re.sub(
                r'(?<!["\w])(higher|lower) delivery days(?: values)?\b(?!")', delivery_time, text, flags=re.I
            )
        if has_relationship:
            text = re.sub(
                r"\bnegligible (?:negative |positive )?correlation of ([+\-−]?\d+(?:\.\d+)?)",
                r"correlation of \1, close to zero", text, flags=re.I
            )
            text = re.sub(r"\bnegligible (?:negative |positive )?correlation\b", "correlation close to zero", text, flags=re.I)
            text = re.sub(r"(\bcorrelation close to zero\b[^.]*?), with (?:an|a) r of\b", r"\1, at", text, flags=re.I)
        return text

    for field in ("summary", "recommended_action"):
        explanation[field] = readable(explanation[field])
    for card in explanation["insights"]:
        for field in ("title", "takeaway", "what_it_means", "highlight_sub"):
            if card.get(field):
                card[field] = readable(card[field])
    return explanation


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


def extract_explanation_components(ai_explanation, analysis_type=None, selected_columns=(), result=None, *, evidence=None, column_roles=None, require_supported_next_step=False):
    if evidence is None:
        evidence = prepare_explanation_evidence(analysis_type, selected_columns, result)
    if not isinstance(ai_explanation, str):
        return _fallback_explanation(evidence)
    parsed, error = parse_ai_quick_examples(ai_explanation)
    if error:
        print("[AI Explanation] JSON parsing failed")
        return _fallback_explanation(evidence)
    fallback = _fallback_explanation(evidence)
    validated = validate_explanation(
        parsed, evidence, column_roles, fallback=fallback,
        next_step_types=QUICK_GOAL_ROLES if require_supported_next_step else None,
    )
    if validated is None:
        print("[AI Explanation] Full statistical fallback: no usable response structure or insights")
        return fallback
    validated["recommended_action_source"] = "AI"
    if validated["recommended_action"] is None:
        validated["recommended_action"] = fallback["recommended_action"]
        validated["recommended_action_source"] = fallback["recommended_action_source"]
    if require_supported_next_step:
        validated = _present_storyboard(validated, fallback, evidence, parsed.get("next_step") or {}, column_roles or {})
    return _display_explanation_columns(validated, evidence, column_roles)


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

