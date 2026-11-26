import os
import json
import re
import concurrent.futures

from click import prompt
import pandas as pd
from dotenv import load_dotenv
from google import genai

from services.visualization_service import (
    SUPPORTED_VISUALIZATIONS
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

# Initialize Gemini client
client = genai.Client(
    api_key=GEMINI_API_KEY
)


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

        dataframe = pd.read_excel(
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

    response = client.models.generate_content(
        model="gemini-3.6-flash",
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
def get_quick_examples_context(file_path):

    # قراءة الملف مع الحفاظ على أسماء الأعمدة الأصلية
    dataframe = read_saved_dataset(file_path)

    if dataframe is None:
        raise ValueError("Unsupported file format.")

    # توحيد Missing Values
    dataframe = normalize_missing_values(dataframe)

    # تجهيز معلومات الأعمدة
    columns_info = []

    for position, column in enumerate(dataframe.columns):

        columns_info.append({
            "name": str(column),
            "data_type": str(dataframe.iloc[:, position].dtype)
        })

    # استخراج عينة صغيرة من البيانات
    sample_data = []

    for _, row in dataframe.head(10).iterrows():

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

Your task is to generate exactly 3 useful analytical
examples based on the provided dataset.

Dataset columns and data types:
{context["columns"]}

Sample data:
{context["sample_data"]}

Instructions:

- Generate exactly 3 different analytical goals.
- Each goal must be relevant to the actual dataset.
- Use simple language understandable by beginners.
- Each goal must represent a meaningful analysis.
- Select only columns that exist in the dataset.
- Use the exact column names provided.
- Each goal must include one or more relevant columns.
- Do not invent column names.
- Avoid repeating the same analytical goal.
- Include an appropriate emoji in each label.
- Keep labels short and hints easy to understand.

Return JSON only.

- The quick_examples array must contain exactly 3 objects.
- Every object must include label, hint, and columns.

Use exactly this structure:

{{
    "quick_examples": [
        {{
            "label": " Sales Trends",
            "hint": "Explore how sales change over time.",
            "columns": ["Order Date", "Sales"]
        }}
    ]
}}
"""

    return prompt

# Send Quick Examples request to Gemini with timeout
def get_ai_quick_examples(prompt, timeout=5.0):

    def _call_gemini():
        return client.models.generate_content(
            model="gemini-3.6-flash",
            contents=prompt,
            config={
                "response_mime_type": "application/json",
                "temperature": 0.3
            }
        )

    try:
        # Run Gemini request with a timeout (default 5 seconds)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(_call_gemini)
            response = future.result(timeout=timeout)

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
def validate_ai_quick_examples(result, available_columns):

    if not isinstance(result, dict):

        return False, "AI response must be a JSON object"

    examples = result.get("quick_examples")

    if not isinstance(examples, list) or len(examples) != 3:

        return False, "AI must return exactly 3 quick examples"

    for example in examples:

        if not isinstance(example, dict):
            return False, "Invalid quick example structure"

        label = example.get("label")
        hint = example.get("hint")
        columns = example.get("columns")

        if (
            not isinstance(label, str)
            or not label.strip()
            or not isinstance(hint, str)
            or not hint.strip()
        ):
            return False, "Invalid quick example label or hint"

        if not isinstance(columns, list) or not columns:

            return False, "Each example must contain at least one column"

        if len(set(columns)) != len(columns):

            return False, "Duplicate columns found in a quick example"

        for column in columns:

            if column not in available_columns:

                return False, f"Invalid column recommended by AI: {column}"

    return True, None


# Rule-Based Fallback: Generate up to 3 Quick Examples dynamically from dataset columns
def generate_fallback_quick_examples(file_path=None, dataframe=None):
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
        dataframe = normalize_missing_values(dataframe)

    numeric_cols = []
    datetime_cols = []
    categorical_cols = []
    identifier_cols = []

    for position, col in enumerate(dataframe.columns):
        col_str = str(col)
        col_data = dataframe.iloc[:, position]
        inferred = infer_column_data_type(col_data, column_name=col_str)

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

    def add_example(label, hint, cols):
        if len(examples) >= 3:
            return
        sorted_cols = tuple(sorted(cols))
        if sorted_cols in used_combinations:
            return
        if not cols or any(c not in dataframe.columns for c in cols):
            return
        used_combinations.add(sorted_cols)
        examples.append({
            "label": label,
            "hint": hint,
            "columns": list(cols)
        })

    # Rule 1: Numeric + Date -> Trend over time
    if numeric_cols and datetime_cols:
        metric_col = next(
            (c for c in reversed(numeric_cols) if any(k in c.lower() for k in ["spend", "revenue", "sales", "price", "amount", "total"])),
            numeric_cols[-1]
        )
        date_col = datetime_cols[0]
        m_clean = metric_col.replace("_", " ").title()
        add_example(
            label=f" {m_clean} Trends Over Time",
            hint=f"Explore how {m_clean} changes over time.",
            cols=[metric_col, date_col]
        )

    # Rule 2: Numeric + Categorical -> Compare values across categories
    if numeric_cols and categorical_cols:
        num = numeric_cols[-1]
        cat = categorical_cols[0]
        num_clean = num.replace("_", " ").title()
        cat_clean = cat.replace("_", " ").title()
        add_example(
            label=f" Compare {num_clean} by {cat_clean}",
            hint=f"Compare {num_clean} across different {cat_clean} groups.",
            cols=[num, cat]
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
    """
    Generate Quick Examples for a dataset.
    Attempts to use Gemini AI first. If AI fails, times out, or returns unusable examples,
    automatically activates the rule-based fallback so the section is never empty.
    """
    try:
        context = get_quick_examples_context(file_path)
        available_columns = [
            column["name"]
            for column in context["columns"]
        ]
        prompt = build_quick_examples_prompt(context)
        response_text, error = get_ai_quick_examples(prompt, timeout=5.0)

        if not error and response_text:
            result, parse_error = parse_ai_quick_examples(response_text)
            if not parse_error and result:
                is_valid, val_error = validate_ai_quick_examples(
                    result,
                    available_columns
                )
                if is_valid:
                    # AI succeeded with valid examples
                    return result["quick_examples"], None
                else:
                    print(f"[Quick Examples] AI validation error: {val_error}. Activating fallback.")
            else:
                print(f"[Quick Examples] AI JSON parse error: {parse_error}. Activating fallback.")
        else:
            print(f"[Quick Examples] AI generation error: {error}. Activating fallback.")

    except Exception as error:
        print(f"[Quick Examples] Unexpected error in AI generation: {error}. Activating fallback.")

    # Rule-Based Fallback: Activated when AI fails, times out, or returns invalid data
    fallback_examples = generate_fallback_quick_examples(file_path=file_path)
    return fallback_examples, None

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
    selected_columns
):

    if file_path.endswith(".csv"):

        dataframe = pd.read_csv(
            file_path
        )

    elif file_path.endswith(
        (".xlsx", ".xls")
    ):

        dataframe = pd.read_excel(
            file_path
        )

    else:

        raise ValueError(
            "Unsupported file format"
        )

      # توحيد Missing Values في نسخة من البيانات
    dataframe = normalize_missing_values(dataframe)

    selected_data = dataframe[
        selected_columns
    ].copy()

    # Detect columns that represent dates
    datetime_columns = detect_datetime_columns(
        selected_data
    )

    column_types = {}

    for position, column in enumerate(selected_columns):

        series = selected_data[column]

        # التحقق من نوع العمود
        if pd.api.types.is_numeric_dtype(series):

            column_types[column] = "numeric"

        # التحقق من أعمدة التاريخ باستخدام الاسم والموقع
        elif f"{column} (column {position + 1})" in datetime_columns:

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
            selected_data
            .head(20)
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


def determine_compatible_analysis_options(dataframe, selected_columns):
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
        if col not in dataframe.columns:
            continue
        col_data = dataframe[col]
        if isinstance(col_data, pd.DataFrame):
            col_data = col_data.iloc[:, 0]
        col_str = str(col)
        inferred = infer_column_data_type(col_data, column_name=col_str)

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
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(
            client.models.generate_content,
            model="gemini-3.6-flash",
            contents=prompt
        )
        try:
            response = future.result(timeout=timeout_seconds)
        except concurrent.futures.TimeoutError:
            executor.shutdown(wait=False, cancel_futures=True)
            return None, "Gemini request timed out"
        finally:
            executor.shutdown(wait=False)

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


def generate_ai_analysis_recommendation(
    context,
    dataframe,
    selected_columns,
    selected_goals=None
):
    """
    Main entry point for Step 3 AI analysis recommendation:
    1. Determines authoritative compatibility from schema.
    2. Builds rich prompt with columns, types, sample data, and user goals.
    3. Calls Gemini 3.6 Flash with timeout.
    4. Validates recommendation against compatible list.
    5. Falls back cleanly to deterministic rule-based recommendation on error/timeout.
    """
    compat_info = determine_compatible_analysis_options(dataframe, selected_columns)
    compatible_ids = compat_info["compatible_ids"]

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

        response = client.models.generate_content(
            model="gemini-3.6-flash",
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
    import concurrent.futures

    last_error = None

    for attempt in range(max_retries + 1):
        try:
            print(f"[AI Explanation] Gemini request attempt {attempt + 1}/{max_retries + 1} (timeout={timeout}s)...")

            def _call_gemini():
                return client.models.generate_content(
                    model="gemini-3.6-flash",
                    contents=prompt
                )

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_call_gemini)
                response = future.result(timeout=timeout)

            if not response or not response.text:
                last_error = "Gemini returned an empty response"
                continue

            cleaned_text = response.text.strip()
            if len(cleaned_text) < 30:
                last_error = "Gemini response was too short to form a complete analytical explanation"
                continue

            return cleaned_text, None

        except concurrent.futures.TimeoutError:
            last_error = f"Gemini request timed out after {timeout} seconds"
            print(f"[AI Explanation] Attempt {attempt + 1} timed out after {timeout}s.")
        except Exception as error:
            error_message = str(error)
            last_error = error_message
            print(f"[AI Explanation] Attempt {attempt + 1} encountered error: {error_message}")

            if "429" in error_message or "RESOURCE_EXHAUSTED" in error_message:
                last_error = "Gemini quota has been exceeded."
            elif "503" in error_message or "UNAVAILABLE" in error_message:
                last_error = "Gemini service is temporarily unavailable."

            # Wait with exponential backoff before retrying
            if attempt < max_retries:
                backoff = 1.5 * (attempt + 1)
                time.sleep(backoff)

    return None, last_error or "AI explanation could not be generated."

# Helper for clean number formatting in insights
def _fmt_stat(val):
    if val is None:
        return "N/A"
    try:
        f = float(val)
        if f.is_integer():
            return f"{int(f):,}"
        return f"{f:,.2f}".rstrip("0").rstrip(".")
    except (ValueError, TypeError):
        return str(val)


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

def generate_deterministic_insights(analysis_type, selected_columns, result):
    """
    Generate rich, evidence-based, data-driven analytical findings directly
    from calculated results. Dynamically evaluates magnitudes (e.g. parity vs leadership,
    stability vs volatility) and produces an appropriate number of meaningful insights (1-4).
    All titles are written as beginner-friendly, direct Insight Headlines (statements, not questions).
    Each insight includes a clear explanation and a plain-English 'what_it_means' interpretation.
    """
    summary = ""
    insights = []
    recommended_action = ""
    cols_str = " & ".join(str(c) for c in selected_columns)

    if not isinstance(result, dict):
        result = {}

    # Multi-goal resolution: synthesize insights across each selected goal
    goal_results = result.get("goal_results")
    if goal_results and isinstance(goal_results, list) and len(goal_results) > 0:
        goal_insights = []
        for idx, g in enumerate(goal_results):
            g_type = g.get("analysis_type", "descriptive")
            g_cols = g.get("columns", [])
            g_res = g.get("result", {})
            sub_res = generate_deterministic_insights(g_type, g_cols, g_res)
            if sub_res.get("insights") and len(sub_res["insights"]) > 0:
                first_ins = sub_res["insights"][0]
                if idx == 0:
                    first_ins["stage_label"] = first_ins.get("stage_label", "PRIMARY FINDING")
                goal_insights.append(first_ins)
                # If only 1 goal was selected, also include secondary finding if available
                if len(goal_results) == 1 and len(sub_res["insights"]) > 1:
                    for sec_ins in sub_res["insights"][1:3]:
                        goal_insights.append(sec_ins)

        goal_names = [g.get("label", "").replace("📈", "").replace("📊", "").replace("📉", "").replace("🔄", "").replace("📋", "").strip() for g in goal_results]
        summary = f"Analysis across your selected goals ({', '.join(goal_names)}) reveals distinct patterns across verified dimensions."

        unselected = result.get("unselected_columns", [])
        if unselected:
            rec_col = unselected[0]
            recommended_action = f"Explore '{rec_col}' next to evaluate how it interacts with these verified metrics."
        else:
            recommended_action = "Review specific operational segments to prioritize follow-up actions based on these findings."

        return {
            "summary": summary,
            "insights": goal_insights[:4],
            "recommended_action": recommended_action
        }

    # =========================================================================
    # 1. TEMPORAL / TREND ANALYSIS
    # =========================================================================
    if analysis_type in ["trend"] or (analysis_type == "comparative" and result.get("is_temporal")):
        tt = result.get("temporal_trend") or {}
        g_col = result.get("grouping_column", "period")
        m_col = result.get("measure_column", "value")
        agg_label = result.get("aggregation_label", "Average")

        if tt and "pct_change" in tt:
            pct = tt.get("pct_change", 0.0)
            sign = "+" if pct > 0 else ""
            net_ch = tt.get("net_change", 0.0)
            start_p = tt.get("start_period", "")
            end_p = tt.get("end_period", "")
            start_v = _fmt_stat(tt.get("start_val"))
            end_v = _fmt_stat(tt.get("end_val"))
            is_stable = tt.get("is_stable") if "is_stable" in tt else (abs(pct) < 3.0)
            is_volatile = tt.get("is_volatile", False)
            rel_vol = tt.get("relative_volatility_pct", 0.0)

            peak_p = tt.get("peak_period", "")
            peak_v = _fmt_stat(tt.get("peak_val"))
            min_p = tt.get("min_period", "")
            min_v = _fmt_stat(tt.get("min_val"))
            peak_gap = _fmt_stat(tt.get("peak_to_min_gap"))
            peak_pct = tt.get("peak_to_min_pct", 0.0)

            # SCENARIO A: STABLE TIMELINE (Small net change < 3%)
            if is_stable:
                insights.append({
                    "title": f"{agg_label} {m_col} Remained Steady Over Time",
                    "stage_label": "STEADY BASELINE",
                    "highlight_metric": f"{sign}{pct}% Shift",
                    "highlight_sub": "Net Change",
                    "icon_type": "activity",
                    "takeaway": f"Across the observed timeline from {start_p} to {end_p}, {agg_label.lower()} {m_col} stayed remarkably steady and consistent with an overall drift of only {sign}{pct}%, fluctuating closely around {start_v} without sustained directional movement.",
                    "what_it_means": f"{m_col} maintained stable baseline values over the entire time period without major rises or declines."
                })

                if not is_volatile:
                    insights.append({
                        "title": "Period-to-Period Changes Remained Minor",
                        "stage_label": "LOW VARIATION",
                        "highlight_metric": "Steady",
                        "highlight_sub": "Predictable Drift",
                        "icon_type": "activity",
                        "takeaway": "Period-over-period variations remained minimal and predictable, showing an orderly baseline rather than volatile spikes or drops.",
                        "what_it_means": "Values shifted very little from one time period to the next, reflecting steady day-to-day patterns."
                    })
                else:
                    insights.append({
                        "title": "Values Showed Short-Term Fluctuations",
                        "stage_label": "TEMPORARY SWINGS",
                        "highlight_metric": f"±{rel_vol}% Swings",
                        "highlight_sub": "Periodic Variance",
                        "icon_type": "activity",
                        "takeaway": f"While start-to-end net change was negligible, short-term fluctuations occurred between periods (averaging {rel_vol}%), indicating transient cyclical activity.",
                        "what_it_means": "Even though start and end values match closely, numbers moved up and down temporarily during intermediate periods."
                    })

                insights.append({
                    "title": f"{m_col} Stayed Within a Narrow Range of {min_v} to {peak_v}",
                    "stage_label": "OPERATING RANGE",
                    "highlight_metric": f"{min_v} – {peak_v}",
                    "highlight_sub": f"Peak in {peak_p}",
                    "icon_type": "activity",
                    "takeaway": f"{agg_label} {m_col} remained bounded within a narrow band between a low of {min_v} ({min_p}) and a high of {peak_v} ({peak_p}), establishing consistent baseline boundaries.",
                    "what_it_means": "All recorded values stayed within predictable upper and lower limits throughout the timeframe."
                })

                summary = f"{agg_label} {m_col} exhibited a steady baseline from {start_p} to {end_p}, recording an overall net shift of {abs(pct)}%."
                recommended_action = f"Continue monitoring {m_col} over upcoming intervals to check whether this steady baseline persists or begins to trend in a new direction."

            # SCENARIO B: SIGNIFICANT DIRECTIONAL OR FLUCTUATING TREND
            else:
                direction_word = "upward increase" if pct > 0 else "downward decrease"
                trend_title = f"{agg_label} {m_col} Increased Over Time" if pct > 0 else f"{agg_label} {m_col} Decreased Over Time"
                trend_badge = "INCREASING TREND" if pct > 0 else "DECREASING TREND"
                trend_sub = "Net Growth" if pct > 0 else "Net Decline"
                insights.append({
                    "title": trend_title,
                    "stage_label": trend_badge,
                    "highlight_metric": f"{sign}{pct}%",
                    "highlight_sub": trend_sub,
                    "icon_type": "activity",
                    "takeaway": f"Between {start_p} and {end_p}, {agg_label.lower()} {m_col} experienced an {direction_word} of {sign}{pct}%, shifting from {start_v} to {end_v} ({net_ch:+,g} net change).",
                    "what_it_means": f"{m_col} showed sustained {'growth' if pct > 0 else 'reduction'} over the timeframe, moving in a clear directional pattern."
                })

                insights.append({
                    "title": f"Values Reached Their Highest Level in {peak_p}",
                    "stage_label": "PEAK VALUE",
                    "highlight_metric": peak_v,
                    "highlight_sub": f"Peak in {peak_p}",
                    "icon_type": "activity",
                    "takeaway": f"{agg_label} {m_col} peaked in {peak_p} at {peak_v}, compared to a low of {min_v} in {min_p}—a spread of {peak_gap} ({peak_pct}% above the minimum).",
                    "what_it_means": f"The timeline reached its maximum value in {peak_p}, marking the highest point across the recorded history."
                })

                lj = tt.get("largest_jump")
                if lj:
                    j_delta = _fmt_stat(lj.get("change"))
                    j_pct = lj.get("pct_change", 0.0)
                    j_sign = "+" if j_pct > 0 else ""
                    insights.append({
                        "title": f"The Sharpest Single Shift Occurred Around {lj.get('to_period')}",
                        "stage_label": "BIGGEST SHIFT",
                        "highlight_metric": f"{j_sign}{j_pct}%",
                        "highlight_sub": "Max Shift",
                        "icon_type": "activity",
                        "takeaway": f"The sharpest single-period movement occurred between {lj.get('from_period')} and {lj.get('to_period')}, where {agg_label.lower()} {m_col} moved by {j_delta} ({j_sign}{j_pct}%).",
                        "what_it_means": "This specific period saw the fastest change in the dataset, representing a notable turning point."
                    })

                summary = f"{agg_label} {m_col} underwent an overall {direction_word} of {abs(pct)}% between {start_p} and {end_p}, ranging from {min_v} ({min_p}) to a peak of {peak_v} ({peak_p})."
                recommended_action = f"Investigate specific events or conditions between {start_p} and {end_p} to determine what drove the {direction_word} in {m_col}."

    # =========================================================================
    # 2. COMPARISON ANALYSIS (CATEGORICAL GROUPS)
    # =========================================================================
    elif analysis_type == "comparative" or "top_group" in result or "comparison" in result:
        top_g = result.get("top_group")
        bot_g = result.get("bottom_group")
        overall_m = result.get("overall_benchmark", result.get("overall_mean"))
        g_col = result.get("grouping_column", "Category")
        m_col = result.get("measure_column", "Metric")
        agg_label = result.get("aggregation_label", "Average")
        gap_v = result.get("gap_value")
        gap_p = result.get("gap_percent", 0.0)
        lead_above = result.get("lead_above_avg_pct", 0.0)
        n_above = result.get("groups_above_avg", 0)
        total_g = result.get("total_groups", 0)
        is_parity = result.get("is_parity") if "is_parity" in result else (gap_p < 5.0)
        is_large_gap = result.get("gap_magnitude") == "large" if "gap_magnitude" in result else (gap_p >= 25.0)

        # Fallback extraction from raw comparison list if enriched fields missing
        if not top_g and "comparison" in result:
            comp_list = result["comparison"]
            if isinstance(comp_list, list) and comp_list:
                val_key = "mean"
                cat_key = g_col if g_col in comp_list[0] else [k for k in comp_list[0].keys() if k != "mean"][0]
                sorted_c = sorted(comp_list, key=lambda x: x.get(val_key, 0), reverse=True)
                top_g = {"name": str(sorted_c[0][cat_key]), "mean": sorted_c[0][val_key]}
                bot_g = {"name": str(sorted_c[-1][cat_key]), "mean": sorted_c[-1][val_key]}
                overall_m = sum(x[val_key] for x in sorted_c) / len(sorted_c)
                gap_v = top_g["mean"] - bot_g["mean"]
                gap_p = round((gap_v / max(abs(bot_g["mean"]), 0.001)) * 100, 1)
                lead_above = round(((top_g["mean"] - overall_m) / max(abs(overall_m), 0.001)) * 100, 1)
                total_g = len(sorted_c)
                n_above = sum(1 for x in sorted_c if x[val_key] >= overall_m)
                is_parity = gap_p < 5.0
                is_large_gap = gap_p >= 25.0

        if top_g:
            top_name = top_g.get("name", "Top Group")
            top_val = _fmt_stat(top_g.get("mean"))
            bot_name = bot_g.get("name", "Bottom Group") if bot_g else "trailing group"
            bot_val = _fmt_stat(bot_g.get("mean")) if bot_g else "lower values"
            ovr_val = _fmt_stat(overall_m)

            # SCENARIO A: NEAR-UNIFORM PARITY (Small gap < 5%)
            if is_parity:
                # Exactly ONE unified, high-quality insight for parity
                insights.append({
                    "title": f"{g_col} Categories Have Very Similar Averages",
                    "stage_label": "SIMILAR RESULTS",
                    "highlight_metric": f"{gap_p}% Spread",
                    "highlight_sub": "Balanced Groups",
                    "icon_type": "layers",
                    "takeaway": f"All {total_g} categories in {g_col} show nearly identical {agg_label.lower()} {m_col}, spanning a narrow {gap_p}% spread from {bot_val} for '{bot_name}' to {top_val} for '{top_name}' around the overall benchmark of {ovr_val}.",
                    "what_it_means": f"Because differences between categories are so small ({gap_p}%), no group stands out as meaningfully ahead or behind. Results are essentially balanced across all categories."
                })

                summary = f"All {total_g} categories in {g_col} have very similar {agg_label.lower()} {m_col}, clustering within {gap_p}% of the {ovr_val} group benchmark."
                recommended_action = f"Treat all {g_col} categories as performing on a similar level, and check additional factors beyond {m_col} if you need to differentiate between them."

            # SCENARIO B: SUBSTANTIAL GAP (Large difference >= 25%)
            elif is_large_gap:
                insights.append({
                    "title": f"'{top_name}' Leads All {g_col} Categories",
                    "stage_label": "HIGHEST AVERAGE",
                    "highlight_metric": top_val,
                    "highlight_sub": f"Top: {top_name}",
                    "icon_type": "layers",
                    "takeaway": f"'{top_name}' clearly leads all {g_col} categories with an {agg_label.lower()} {m_col} of {top_val}, outpacing the benchmark average of {ovr_val} by {lead_above}%.",
                    "what_it_means": f"'{top_name}' stands out with noticeably higher {m_col} than other categories, holding a clear lead in the dataset."
                })

                if bot_g and top_name != bot_name:
                    insights.append({
                        "title": f"A Wide Gap of {gap_p}% Separates Top and Bottom Categories",
                        "stage_label": "WIDE GAP",
                        "highlight_metric": f"{gap_p}% Gap",
                        "highlight_sub": "Top vs Bottom",
                        "icon_type": "layers",
                        "takeaway": f"A substantial gap of {_fmt_stat(gap_v)} ({gap_p}%) separates '{top_name}' ({top_val}) from '{bot_name}' ({bot_val}), highlighting significant differentiation across segments.",
                        "what_it_means": f"The large spread indicates that categories do not perform uniformly, creating distinct upper and lower tiers in {m_col}."
                    })

                if total_g > 2:
                    n_below = total_g - n_above
                    insights.append({
                        "title": f"{n_above} of {total_g} Categories Surpass the Benchmark Average",
                        "stage_label": "ABOVE AVERAGE",
                        "highlight_metric": f"{n_above}/{total_g} Above",
                        "highlight_sub": "Benchmark Split",
                        "icon_type": "layers",
                        "takeaway": f"{n_above} of {total_g} categories operate above the {ovr_val} group average, while {n_below} segments trail behind the baseline.",
                        "what_it_means": f"The majority of categories are {'above' if n_above > total_g / 2 else 'below'} the group benchmark, showing how values are distributed across segments."
                    })

                summary = f"'{top_name}' establishes a distinct lead in {g_col} with an {agg_label.lower()} {m_col} of {top_val}, creating a substantial {gap_p}% gap over '{bot_name}' ({bot_val})."
                recommended_action = f"Examine what factors contribute to '{top_name}' achieving higher {m_col} compared to lower-ranking categories like '{bot_name}'."

            # SCENARIO C: MODERATE GAP (5% to 25%)
            else:
                insights.append({
                    "title": f"'{top_name}' Recorded the Highest Average in {g_col}",
                    "stage_label": "HIGHEST AVERAGE",
                    "highlight_metric": top_val,
                    "highlight_sub": f"Top: {top_name}",
                    "icon_type": "layers",
                    "takeaway": f"'{top_name}' ranks highest in {g_col} with an {agg_label.lower()} {m_col} of {top_val}, holding a moderate {lead_above}% edge over the {ovr_val} baseline.",
                    "what_it_means": f"'{top_name}' sits at the top of the group, though differences with other categories remain manageable."
                })

                if bot_g and top_name != bot_name:
                    insights.append({
                        "title": "Values Vary Moderately Across Categories",
                        "stage_label": "MODERATE GAP",
                        "highlight_metric": f"{gap_p}% Spread",
                        "highlight_sub": "Top vs Bottom",
                        "icon_type": "layers",
                        "takeaway": f"A moderate difference of {_fmt_stat(gap_v)} ({gap_p}%) separates '{top_name}' ({top_val}) from '{bot_name}' ({bot_val}), reflecting noticeable but contained variance.",
                        "what_it_means": "Category differences are visible and measurable, but not so extreme as to create completely separate tiers."
                    })

                if total_g > 2:
                    insights.append({
                        "title": f"{n_above} of {total_g} Categories Perform Above Average",
                        "stage_label": "ABOVE AVERAGE",
                        "highlight_metric": f"{n_above}/{total_g} Above",
                        "highlight_sub": "Benchmark Split",
                        "icon_type": "layers",
                        "takeaway": f"{n_above} of {total_g} categories exceed the benchmark average of {ovr_val}.",
                        "what_it_means": f"{n_above} out of {total_g} categories exceed the overall average, showing a balanced distribution."
                    })

                summary = f"'{top_name}' holds a moderate lead in {g_col} with {top_val}, while '{bot_name}' records {bot_val} (a {gap_p}% spread across groups)."
                recommended_action = f"Review what practices in '{top_name}' correlate with higher {m_col} and explore whether other categories can replicate them."

    # =========================================================================
    # 3. RELATIONSHIP / CORRELATION ANALYSIS
    # =========================================================================
    elif analysis_type in ["relationship", "correlation"] or "correlation" in result:
        x_col = result.get("x_column", selected_columns[0] if len(selected_columns) > 0 else "Variable X")
        y_col = result.get("y_column", selected_columns[1] if len(selected_columns) > 1 else "Variable Y")
        corr = result.get("correlation", 0.0)
        r2 = result.get("r_squared", round(corr ** 2, 3))
        r2_pct = result.get("r_squared_pct", round(r2 * 100, 1))
        strength = result.get("strength", "moderate")
        direction = result.get("direction", "positive")

        if abs(corr) < 0.20:
            insights.append({
                "title": f"No Meaningful Relationship Exists Between {x_col} and {y_col}",
                "stage_label": "NO CORRELATION",
                "highlight_metric": f"r = {corr}",
                "highlight_sub": "Independent",
                "icon_type": "activity",
                "takeaway": f"With a correlation coefficient of {corr}, there is no meaningful linear association between {x_col} and {y_col}. Changes in {x_col} do not systematically accompany changes in {y_col}.",
                "what_it_means": f"Knowing the value of {x_col} does not help predict {y_col}; the two variables behave independently in this dataset."
            })
            insights.append({
                "title": f"Changes in {x_col} Do Not Predict {y_col}",
                "stage_label": "INDEPENDENT VARIABLES",
                "highlight_metric": f"{r2_pct}% R²",
                "highlight_sub": "Uncorrelated",
                "icon_type": "activity",
                "takeaway": f"Only {r2_pct}% of the variation in {y_col} can be mathematically associated with {x_col}, confirming that the two variables operate independently.",
                "what_it_means": f"Almost all movements in {y_col} ({round(100 - r2_pct, 1)}%) are driven by factors other than {x_col}."
            })
            summary = f"Correlation analysis confirms that {x_col} and {y_col} are essentially uncorrelated (r = {corr}, R² = {r2_pct}%). Neither variable predicts the other."
            recommended_action = f"Avoid using {x_col} as a predictor for {y_col}, and explore alternative variables that may account for movements in {y_col}."
        else:
            co_movement = (
                f"increases in {x_col} consistently align with higher values of {y_col}"
                if direction == "positive" and abs(corr) >= 0.3
                else f"increases in {x_col} systematically accompany decreases in {y_col}"
                if direction == "negative" and abs(corr) >= 0.3
                else f"changes in {x_col} show modest linear association with {y_col}"
            )
            rel_title = f"{x_col} and {y_col} Tend to Increase Together" if direction == "positive" else f"{x_col} and {y_col} Move in Opposite Directions"
            rel_badge = "POSITIVE RELATIONSHIP" if direction == "positive" else "INVERSE RELATIONSHIP"
            insights.append({
                "title": rel_title,
                "stage_label": rel_badge,
                "highlight_metric": f"r = {corr}",
                "highlight_sub": f"{strength.capitalize()} Link",
                "icon_type": "activity",
                "takeaway": f"A {strength} {direction} correlation (r = {corr}) connects {x_col} and {y_col}, indicating that {co_movement}.",
                "what_it_means": f"As {x_col} changes, {y_col} tends to move in the {'same' if direction == 'positive' else 'opposite'} direction."
            })
            insights.append({
                "title": f"{x_col} Explains Roughly {r2_pct}% of the Variation in {y_col}",
                "stage_label": "EXPLAINED VARIANCE",
                "highlight_metric": f"{r2_pct}% R²",
                "highlight_sub": "Explained Share",
                "icon_type": "layers",
                "takeaway": f"The coefficient of determination (R² = {r2}) indicates that approximately {r2_pct}% of the variation in {y_col} is linearly associated with {x_col}, leaving {round(100 - r2_pct, 1)}% governed by external factors.",
                "what_it_means": f"While the two variables are connected, other factors still account for most ({round(100 - r2_pct, 1)}%) of the variation."
            })
            insights.append({
                "title": "This Statistical Link Does Not Prove Direct Causation",
                "stage_label": "IMPORTANT CONTEXT",
                "highlight_metric": "Association Only",
                "highlight_sub": "Non-Causal Link",
                "icon_type": "lightbulb",
                "takeaway": f"This correlation indicates statistical co-movement between {x_col} and {y_col}, but does not establish direct cause and effect.",
                "what_it_means": "Even though these two measures move together, one does not necessarily cause the other to happen."
            })
            summary = f"A {strength} {direction} correlation (r = {corr}, R² = {r2_pct}%) was identified between {x_col} and {y_col}."
            recommended_action = f"Use {x_col} as an informative indicator for {y_col} while conducting deeper investigation before assuming a direct cause."

    # =========================================================================
    # 4. DISTRIBUTION & SPREAD ANALYSIS
    # =========================================================================
    elif analysis_type in ["distribution", "desc_numeric"] or "metrics" in result or "distributions" in result:
        metrics_dict = result.get("metrics") or {}
        col = list(metrics_dict.keys())[0] if metrics_dict else (selected_columns[0] if selected_columns else "Metric")
        m = metrics_dict.get(col) or {}

        if not m and "numerical_summary" in result and col in result["numerical_summary"]:
            m = result["numerical_summary"][col]

        if m:
            median_v = _fmt_stat(m.get("median"))
            mean_v = _fmt_stat(m.get("mean"))
            q1_v = _fmt_stat(m.get("q1", m.get("minimum")))
            q3_v = _fmt_stat(m.get("q3", m.get("maximum")))
            iqr_v = _fmt_stat(m.get("iqr", 0))
            skew = m.get("skew_direction", "symmetric")
            diff_v = _fmt_stat(m.get("mean_median_diff", 0))

            insights.append({
                "title": f"The Typical Value for {col} Centers Around {median_v}",
                "stage_label": "TYPICAL VALUE",
                "highlight_metric": median_v,
                "highlight_sub": "Median Midpoint",
                "icon_type": "activity",
                "takeaway": f"The median baseline for {col} is {median_v}, representing the central 50th-percentile midpoint, compared to a mean of {mean_v} (a difference of {diff_v}).",
                "what_it_means": f"Half of the records in the dataset have values above {median_v} and half below it, providing the most representative center point."
            })

            if skew == "right-skewed":
                skew_title = f"Higher Values Pull the Average {col} Upward"
                skew_badge = "RIGHT SKEWED"
                skew_explanation = f"{col} exhibits a right-skewed distribution where the mean ({mean_v}) is higher than the median ({median_v}), showing that elevated values pull the arithmetic average upward."
                skew_means = "A small number of high values lift the average above what is typical for most records."
            elif skew == "left-skewed":
                skew_title = f"Lower Values Pull the Average {col} Downward"
                skew_badge = "LEFT SKEWED"
                skew_explanation = f"{col} displays a left-skewed distribution where the mean ({mean_v}) is lower than the median ({median_v}), indicating lower values drag the average downward."
                skew_means = "A small number of unusually low values pull the average down below the typical midpoint."
            else:
                skew_title = f"Values for {col} Are Evenly Distributed"
                skew_badge = "BALANCED SHAPE"
                skew_explanation = f"{col} follows a balanced, symmetric distribution where the mean ({mean_v}) and median ({median_v}) closely match, indicating an even dispersion across records."
                skew_means = "Values are symmetrically spread around the center without heavy bias toward either side."

            insights.append({
                "title": skew_title,
                "stage_label": skew_badge,
                "highlight_metric": skew.capitalize(),
                "highlight_sub": "Distribution Shape",
                "icon_type": "activity",
                "takeaway": skew_explanation,
                "what_it_means": skew_means
            })

            insights.append({
                "title": f"The Middle 50% of Records Fall Between {q1_v} and {q3_v}",
                "stage_label": "CORE RANGE",
                "highlight_metric": f"{q1_v} – {q3_v}",
                "highlight_sub": "Middle 50% Window",
                "icon_type": "layers",
                "takeaway": f"The middle half of all recorded values falls within the interquartile range between {q1_v} (Q1) and {q3_v} (Q3), defining a core spread of {iqr_v}.",
                "what_it_means": f"Most normal observations cluster in this {iqr_v}-wide window, representing the expected range for standard records."
            })

            summary = f"{col} centers at a median of {median_v} with an arithmetic mean of {mean_v}. The middle 50% of data spans from {q1_v} to {q3_v}, displaying a {skew} distribution pattern."
            recommended_action = f"Focus detailed reviews on observations falling outside the core interquartile window ({q1_v} to {q3_v}) to identify unusual extremes."

    # =========================================================================
    # 5. FREQUENCY & SHARE ANALYSIS (DESCRIPTIVE CATEGORICAL)
    # =========================================================================
    elif "categorical_summary" in result and result["categorical_summary"]:
        cat_dict = result["categorical_summary"]
        col = list(cat_dict.keys())[0]
        cinfo = cat_dict[col]

        top_cat = cinfo.get("top_category") or (list(cinfo.get("value_counts", {}).keys())[0] if cinfo.get("value_counts") else "Top Category")
        top_share = cinfo.get("top_share") or (cinfo.get("shares", {}).get(top_cat, 0.0) if "shares" in cinfo else 0.0)
        top_cnt = _fmt_stat(cinfo.get("top_count") or (cinfo.get("value_counts", {}).get(top_cat, 0) if "value_counts" in cinfo else 0))
        runner_up = cinfo.get("runner_up")
        runner_share = cinfo.get("runner_up_share", 0.0)
        top2_share = cinfo.get("top2_combined_share", top_share + (runner_share or 0.0))
        least_cat = cinfo.get("least_category")
        least_share = cinfo.get("least_share", 0.0)
        least_cnt = _fmt_stat(cinfo.get("least_count", 0))
        u_cnt = cinfo.get("unique_count", len(cinfo.get("value_counts", {})))

        insights.append({
            "title": f"'{top_cat}' Represents the Largest Share in {col}",
            "stage_label": "LARGEST SHARE",
            "highlight_metric": f"{top_share}% Share",
            "highlight_sub": f"Leader: {top_cat}",
            "icon_type": "pie",
            "takeaway": f"'{top_cat}' is the dominant category in {col}, accounting for {top_cnt} records or {top_share}% of all occurrences.",
            "what_it_means": f"'{top_cat}' makes up the single biggest share of the dataset, outnumbering other categories."
        })

        if runner_up and top2_share > 0:
            insights.append({
                "title": f"The Top Two Categories Account for {top2_share}% of All Records",
                "stage_label": "HIGH CONCENTRATION",
                "highlight_metric": f"{top2_share}% Combined",
                "highlight_sub": "Top 2 Combined",
                "icon_type": "pie",
                "takeaway": f"The two largest categories ('{top_cat}' at {top_share}% and '{runner_up}' at {runner_share}%) represent {top2_share}% of total occurrences across the {u_cnt} distinct segments.",
                "what_it_means": f"Activity is heavily concentrated in just two categories, leaving only {round(100 - top2_share, 1)}% distributed among the remaining {u_cnt - 2} groups."
            })

        if least_cat and least_cat != top_cat:
            insights.append({
                "title": f"'{least_cat}' Represents the Smallest Segment",
                "stage_label": "SMALLEST SHARE",
                "highlight_metric": f"{least_share}%",
                "highlight_sub": f"Smallest: {least_cat}",
                "icon_type": "pie",
                "takeaway": f"'{least_cat}' accounts for the smallest presence at {least_cnt} records ({least_share}%), reflecting a significant difference in volume compared to the market leader.",
                "what_it_means": f"'{least_cat}' has minimal representation in the data, appearing far less frequently than leading categories."
            })

        summary = f"'{top_cat}' represents the largest segment in {col} with a {top_share}% share. Together with '{runner_up}', the top groups capture {top2_share}% of volume across {u_cnt} distinct categories."
        recommended_action = f"Evaluate whether concentration in '{top_cat}' is intentional or if smaller segments like '{runner_up}' warrant closer attention."

    # =========================================================================
    # 6. OUTLIER ANALYSIS
    # =========================================================================
    elif analysis_type == "outlier" or "outliers" in result:
        out_dict = result.get("outliers") or {}
        col = list(out_dict.keys())[0] if out_dict else (selected_columns[0] if selected_columns else "Metric")
        oinfo = out_dict.get(col, {})
        o_cnt = oinfo.get("outlier_count", len(oinfo.get("outliers", [])))
        o_pct = oinfo.get("outlier_pct", 0.0)
        low_b = _fmt_stat(oinfo.get("lower_bound", 0))
        upp_b = _fmt_stat(oinfo.get("upper_bound", 0))
        max_o = _fmt_stat(oinfo.get("max_outlier"))

        insights.append({
            "title": f"{o_cnt} Unusual Values Were Detected in {col}",
            "stage_label": "UNUSUAL VALUES",
            "highlight_metric": f"{o_cnt} Outliers",
            "highlight_sub": "Detected Anomalies",
            "icon_type": "lightbulb",
            "takeaway": f"{o_cnt} records ({o_pct}%) exceed normal statistical thresholds (outside the expected range of {low_b} to {upp_b}) in {col}.",
            "what_it_means": f"These {o_cnt} data points differ significantly from the rest of the dataset and warrant independent inspection."
        })

        if oinfo.get("max_outlier") is not None:
            insights.append({
                "title": f"The Most Extreme Outlier Reached {max_o}",
                "stage_label": "EXTREME VALUE",
                "highlight_metric": max_o,
                "highlight_sub": "Peak Outlier",
                "icon_type": "activity",
                "takeaway": f"The highest detected anomaly reached {max_o}, significantly exceeding the expected upper boundary of {upp_b}.",
                "what_it_means": f"This single observation reached {max_o}, far beyond what the standard distribution would predict."
            })

        summary = f"Outlier screening for {col} identified {o_cnt} anomalous entries ({o_pct}%) falling outside the threshold of {low_b} to {upp_b}."
        recommended_action = f"Audit the {o_cnt} outlier records in {col} to determine whether they represent genuine peak events or data collection errors."

    # Fallback if no specific condition matched
    if not insights:
        insights = [
            {
                "title": f"Consistent Data Patterns Identified Across {cols_str}",
                "stage_label": "CORE PATTERN",
                "highlight_metric": "Verified",
                "highlight_sub": cols_str,
                "icon_type": "layers",
                "takeaway": f"The analyzed columns ({cols_str}) demonstrate consistent statistical distributions across all recorded dimensions.",
                "what_it_means": "The data follows steady, expected distributions across the selected columns."
            }
        ]
        summary = f"Analysis of {cols_str} confirms clear measurable distributions across verified dimensions."
        recommended_action = f"Track {cols_str} over regular reporting cycles to establish ongoing baseline benchmarks."

    return {
        "summary": summary,
        "insights": insights,
        "recommended_action": recommended_action
    }


def build_verified_analytical_evidence(analysis_type, selected_columns, analysis_result):
    """
    Extract pure mathematical facts, calculated metrics, and explicit column roles
    from analysis_result. Does NOT contain prewritten narrative paragraphs or opinions,
    preventing Gemini from echoing deterministic fallback templates.
    """
    if not isinstance(analysis_result, dict):
        analysis_result = {}

    # Multi-goal evidence aggregation: format evidence for each selected goal
    goal_results = analysis_result.get("goal_results")
    if goal_results and isinstance(goal_results, list) and len(goal_results) > 0:
        lines = []
        lines.append(f"Analysis Scope: Multi-Goal Analytical Storyboard ({len(goal_results)} Selected Goals)")
        lines.append(f"User Selected Goals: {', '.join(g.get('label', '') for g in goal_results)}")
        lines.append("")
        for idx, g in enumerate(goal_results):
            g_label = g.get("label", f"Goal {idx + 1}")
            g_type = g.get("analysis_type", "descriptive")
            g_cols = g.get("columns", [])
            g_res = g.get("result", {})
            lines.append(f"=== SELECTED GOAL #{idx + 1}: {g_label} ===")
            sub_evidence = build_verified_analytical_evidence(g_type, g_cols, g_res)
            lines.append(sub_evidence)
            lines.append("")
        return "\n".join(lines)

    lines = []
    lines.append(f"Analysis Type: {analysis_type}")
    lines.append(f"Selected Columns: {', '.join(str(c) for c in selected_columns)}")

    # 1. Comparative / Comparison
    if analysis_type in ["comparative", "comparison"] or "top_group" in analysis_result or "comparison" in analysis_result:
        g_col = analysis_result.get("grouping_column", selected_columns[0] if selected_columns else "Category")
        m_col = analysis_result.get("measure_column", selected_columns[1] if len(selected_columns) > 1 else "Value")
        agg_label = analysis_result.get("aggregation_label", "Average")
        agg_method = analysis_result.get("aggregation_method", "mean")

        lines.append("Column Roles:")
        lines.append(f"- Grouping / Categorical Column: {g_col}")
        lines.append(f"- Measure / Value Column: {m_col}")
        lines.append(f"- Aggregation Applied: {agg_label} ({agg_method})")

        top_g = analysis_result.get("top_group")
        bot_g = analysis_result.get("bottom_group")
        overall_m = analysis_result.get("overall_benchmark", analysis_result.get("overall_mean"))
        gap_v = analysis_result.get("gap_value")
        gap_p = analysis_result.get("gap_percent", 0.0)
        lead_above = analysis_result.get("lead_above_avg_pct", 0.0)
        n_above = analysis_result.get("groups_above_avg", 0)
        total_g = analysis_result.get("total_groups", 0)
        is_parity = analysis_result.get("is_parity") if "is_parity" in analysis_result else (gap_p < 5.0)

        # Fallback extraction from comparison list
        if not top_g and "comparison" in analysis_result:
            comp_list = analysis_result["comparison"]
            if isinstance(comp_list, list) and comp_list:
                val_key = "mean"
                cat_key = g_col if g_col in comp_list[0] else [k for k in comp_list[0].keys() if k != "mean"][0]
                sorted_c = sorted(comp_list, key=lambda x: x.get(val_key, 0), reverse=True)
                top_g = {"name": str(sorted_c[0][cat_key]), "mean": sorted_c[0][val_key]}
                bot_g = {"name": str(sorted_c[-1][cat_key]), "mean": sorted_c[-1][val_key]}
                overall_m = sum(x[val_key] for x in sorted_c) / len(sorted_c)
                gap_v = top_g["mean"] - bot_g["mean"]
                gap_p = round((gap_v / max(abs(bot_g["mean"]), 0.001)) * 100, 1)
                lead_above = round(((top_g["mean"] - overall_m) / max(abs(overall_m), 0.001)) * 100, 1)
                total_g = len(sorted_c)
                n_above = sum(1 for x in sorted_c if x[val_key] >= overall_m)
                is_parity = gap_p < 5.0

        lines.append("Verified Statistical Evidence:")
        lines.append(f"- Total Categories: {total_g}")
        if overall_m is not None:
            lines.append(f"- Overall Group Benchmark ({agg_label}): {_fmt_stat(overall_m)}")
        if top_g:
            lines.append(f"- Highest Category: '{top_g.get('name')}' with {agg_label.lower()} of {_fmt_stat(top_g.get('mean'))} (+{lead_above}% relative to benchmark)")
        if bot_g:
            lines.append(f"- Lowest Category: '{bot_g.get('name')}' with {agg_label.lower()} of {_fmt_stat(bot_g.get('mean'))}")
        if gap_v is not None or gap_p:
            lines.append(f"- Spread Between Highest and Lowest: {_fmt_stat(gap_v)} ({gap_p}% relative gap)")
        lines.append(f"- Categories Above Benchmark: {n_above} of {total_g}")
        lines.append(f"- Category Parity Status: {'HIGH PARITY (all categories cluster within a narrow ' + str(gap_p) + '% margin - treat as essentially equal)' if is_parity else 'SUBSTANTIAL VARIATION (' + str(gap_p) + '% spread between highest and lowest)'}")

    # 2. Temporal / Trend
    elif analysis_type in ["trend"] or (analysis_type == "comparative" and analysis_result.get("is_temporal")):
        t_col = analysis_result.get("grouping_column", selected_columns[0] if selected_columns else "Date")
        m_col = analysis_result.get("measure_column", selected_columns[1] if len(selected_columns) > 1 else "Value")
        agg_label = analysis_result.get("aggregation_label", "Average")
        agg_method = analysis_result.get("aggregation_method", "mean")

        lines.append("Column Roles:")
        lines.append(f"- Timeline Column: {t_col}")
        lines.append(f"- Measure Column: {m_col}")
        lines.append(f"- Aggregation Applied: {agg_label} ({agg_method})")

        tt = analysis_result.get("temporal_trend") or {}
        pct = tt.get("pct_change", 0.0)
        net_ch = tt.get("net_change", 0.0)
        start_p = tt.get("start_period", "")
        end_p = tt.get("end_period", "")
        start_v = _fmt_stat(tt.get("start_val"))
        end_v = _fmt_stat(tt.get("end_val"))
        is_stable = tt.get("is_stable") if "is_stable" in tt else (abs(pct) < 3.0)
        peak_p = tt.get("peak_period", "")
        peak_v = _fmt_stat(tt.get("peak_val"))
        min_p = tt.get("min_period", "")
        min_v = _fmt_stat(tt.get("min_val"))
        rel_vol = tt.get("relative_volatility_pct", 0.0)
        lj = tt.get("largest_jump")

        lines.append("Verified Statistical Evidence:")
        lines.append(f"- Timeline Extent: {start_p} to {end_p}")
        lines.append(f"- Starting Value ({start_p}): {start_v}")
        lines.append(f"- Ending Value ({end_p}): {end_v}")
        lines.append(f"- Net Change Across Timeline: {net_ch:+,g} ({pct:+.1f}%)")
        lines.append(f"- Peak Recorded: {peak_v} in {peak_p}")
        lines.append(f"- Trough / Minimum Recorded: {min_v} in {min_p}")
        lines.append(f"- Operating Stability: {'STEADY / STABLE (minimal net drift under 3%)' if is_stable else ('STRONG UPWARD GROWTH' if pct > 0 else 'STRONG DOWNWARD DECLINE')}")
        lines.append(f"- Period-to-Period Volatility: {rel_vol}% average swing")
        if lj:
            lines.append(f"- Largest Single Shift: from {lj.get('from_period')} to {lj.get('to_period')} ({lj.get('change'):+,g}, {lj.get('pct_change'):+.1f}%)")

    # 3. Relationship / Correlation
    elif analysis_type in ["relationship", "correlation"] or "correlation" in analysis_result:
        x_col = analysis_result.get("x_column", selected_columns[0] if len(selected_columns) > 0 else "Variable X")
        y_col = analysis_result.get("y_column", selected_columns[1] if len(selected_columns) > 1 else "Variable Y")
        corr = analysis_result.get("correlation", 0.0)
        r2 = analysis_result.get("r_squared", round(corr ** 2, 3))
        r2_pct = analysis_result.get("r_squared_pct", round(r2 * 100, 1))
        strength = analysis_result.get("strength", "moderate")
        direction = analysis_result.get("direction", "positive")

        lines.append("Column Roles:")
        lines.append(f"- Independent / X Column: {x_col}")
        lines.append(f"- Dependent / Y Column: {y_col}")
        lines.append("Verified Statistical Evidence:")
        lines.append(f"- Pearson Correlation Coefficient (r): {corr}")
        lines.append(f"- Coefficient of Determination (R²): {r2} ({r2_pct}% variance explained)")
        lines.append(f"- Relationship Direction: {direction}")
        lines.append(f"- Relationship Strength: {strength}")
        lines.append(f"- Statistical Meaning: {'No meaningful linear association (|r| < 0.20) - variables behave independently' if abs(corr) < 0.20 else f'{strength.capitalize()} {direction} co-movement'}")

    # 4. Distribution
    elif analysis_type in ["distribution", "desc_numeric"] or "metrics" in analysis_result or "distributions" in analysis_result:
        metrics_dict = analysis_result.get("metrics") or {}
        col = list(metrics_dict.keys())[0] if metrics_dict else (selected_columns[0] if selected_columns else "Metric")
        m = metrics_dict.get(col) or {}
        if not m and "numerical_summary" in analysis_result and col in analysis_result["numerical_summary"]:
            m = analysis_result["numerical_summary"][col]

        lines.append("Column Roles:")
        lines.append(f"- Numerical Distribution Column: {col}")
        if m:
            lines.append("Verified Statistical Evidence:")
            lines.append(f"- Median (Typical Value): {_fmt_stat(m.get('median'))}")
            lines.append(f"- Arithmetic Mean: {_fmt_stat(m.get('mean'))}")
            lines.append(f"- Mean vs Median Difference: {_fmt_stat(m.get('mean_median_diff', 0))}")
            lines.append(f"- Core 50% Window (IQR): {_fmt_stat(m.get('q1', m.get('minimum')))} (Q1) to {_fmt_stat(m.get('q3', m.get('maximum')))} (Q3) [Spread: {_fmt_stat(m.get('iqr', 0))}]")
            lines.append(f"- Skewness Direction: {m.get('skew_direction', 'symmetric')}")

    # 5. Frequency / Categorical
    elif "categorical_summary" in analysis_result and analysis_result["categorical_summary"]:
        cat_dict = analysis_result["categorical_summary"]
        col = list(cat_dict.keys())[0]
        cinfo = cat_dict[col]
        top_cat = cinfo.get("top_category") or (list(cinfo.get("value_counts", {}).keys())[0] if cinfo.get("value_counts") else "Top Category")
        top_share = cinfo.get("top_share") or (cinfo.get("shares", {}).get(top_cat, 0.0) if "shares" in cinfo else 0.0)
        top_cnt = _fmt_stat(cinfo.get("top_count") or (cinfo.get("value_counts", {}).get(top_cat, 0) if "value_counts" in cinfo else 0))
        runner_up = cinfo.get("runner_up")
        runner_share = cinfo.get("runner_up_share", 0.0)
        top2_share = cinfo.get("top2_combined_share", top_share + (runner_share or 0.0))
        least_cat = cinfo.get("least_category")
        least_share = cinfo.get("least_share", 0.0)
        least_cnt = _fmt_stat(cinfo.get("least_count", 0))
        u_cnt = cinfo.get("unique_count", len(cinfo.get("value_counts", {})))

        lines.append("Column Roles:")
        lines.append(f"- Categorical Column: {col}")
        lines.append("Verified Statistical Evidence:")
        lines.append(f"- Distinct Categories: {u_cnt}")
        lines.append(f"- Largest Category: '{top_cat}' with {top_cnt} records ({top_share}%)")
        if runner_up:
            lines.append(f"- Runner-up: '{runner_up}' ({runner_share}%)")
            lines.append(f"- Top 2 Combined Share: {top2_share}%")
        if least_cat:
            lines.append(f"- Smallest Category: '{least_cat}' with {least_cnt} records ({least_share}%)")

    # 6. Outlier
    elif analysis_type == "outlier" or "outliers" in analysis_result:
        out_dict = analysis_result.get("outliers") or {}
        col = list(out_dict.keys())[0] if out_dict else (selected_columns[0] if selected_columns else "Metric")
        oinfo = out_dict.get(col, {})
        o_cnt = oinfo.get("outlier_count", len(oinfo.get("outliers", [])))
        o_pct = oinfo.get("outlier_pct", 0.0)
        low_b = _fmt_stat(oinfo.get("lower_bound", 0))
        upp_b = _fmt_stat(oinfo.get("upper_bound", 0))
        max_o = _fmt_stat(oinfo.get("max_outlier"))

        lines.append("Column Roles:")
        lines.append(f"- Analyzed Column: {col}")
        lines.append("Verified Statistical Evidence:")
        lines.append(f"- Outlier Count: {o_cnt} ({o_pct}%)")
        lines.append(f"- Expected Range: {low_b} to {upp_b}")
        if max_o is not None:
            lines.append(f"- Most Extreme Outlier: {max_o}")

    return "\n".join(lines)


# Build prompt for AI explanation
def build_ai_explanation_prompt(
    analysis_type,
    selected_columns,
    analysis_result,
    charts_results=None,
    selected_goals=None
):
    # Obtain verified pure data-driven evidence & signals
    evidence_text = build_verified_analytical_evidence(analysis_type, selected_columns, analysis_result)

    # Build goal context
    goals_context = ""
    if selected_goals:
        if isinstance(selected_goals, list):
            goals_list = [g.get("label", str(g)) if isinstance(g, dict) else str(g) for g in selected_goals]
            goals_context = f"\nUser Analytical Goals / Quick Examples: {', '.join(goals_list)}"
        elif isinstance(selected_goals, str):
            goals_context = f"\nUser Analytical Goals / Quick Examples: {selected_goals}"

    prompt = f"""You are the AI data explanation specialist for DataNarrator.
Your goal is to explain verified analytical findings in clear, friendly, and precise English for students, beginners, and non-technical stakeholders.

Target Audience & Tone:
- Audience: Non-technical users who want to understand their data easily.
- Tone: Friendly, accessible, objective, and professional.
- Language: Clear, everyday English. DO NOT use dense statistical jargon or buzzwords such as "performance parity", "statistically meaningful dominance", or "operational allocation".
- Accuracy: ALWAYS use the real column and category names provided in the evidence (e.g. 'average price in Electronics', 'Category', 'Sales') instead of abstract placeholders like 'performance', 'groups', or 'the metric'.

Analytical Context:
{evidence_text}{goals_context}

CRITICAL WRITING INSTRUCTIONS:
1. INSIGHT HEADLINES (STATEMENTS, NEVER QUESTIONS):
   - Every insight title MUST be written as a direct, beginner-friendly Insight Headline summarizing the finding as a clear statement (e.g., 'Product Categories Have Very Similar Averages', 'Average Prices Increased Over Time', 'Engineering Has the Highest Average Salary').
   - NEVER phrase a title as a question. NEVER end a title with a question mark (?).
   - A reader must grasp the core finding simply by reading the headline.

2. DYNAMIC INSIGHT COUNT & AVOID DUPLICATE INSIGHTS:
   - Provide between 1 and 4 insights based STRICTLY on genuinely distinct discoveries.
   - If the data represents only ONE unified finding (for example, in comparative parity where all categories have nearly identical averages, or in steady baseline where values barely moved), generate EXACTLY 1 comprehensive insight. DO NOT manufacture a second insight that contradicts or restates the first (e.g. do NOT say 'Categories have similar averages' and then create another card saying 'One category holds an edge').
   - When genuine secondary discoveries exist (such as a large gap between top and bottom, benchmark split, or sharpest shift), provide distinct insight cards for them.

3. STRUCTURE OF EACH INSIGHT:
   - EXPLANATION: 2-3 clear, accessible sentences explaining what the data shows, citing the exact numbers from the evidence.
   - MEANING: 1-2 simple sentences explaining what this finding means in practical terms and why it is worth noticing for someone who is not a data expert.

4. SIMPLE, MEANINGFUL BADGES:
   - Use simple, uppercase badges that reflect the actual discovery (e.g. SIMILAR RESULTS, HIGHEST AVERAGE, WIDE GAP, INCREASING TREND, DECREASING TREND, TYPICAL VALUE, CORE RANGE, UNUSUAL VALUES).
   - Avoid duplicate phrasing between badge and headline.

5. AVOID EXAGGERATING SMALL DIFFERENCES & UNSUPPORTED CLAIMS:
   - If category differences or trends are small (e.g. gap < 5% or net drift < 3%), explicitly highlight SIMILAR RESULTS or STEADY BASELINE.
   - Do NOT describe one category as strongly outperforming others when values are nearly identical (e.g. a 1% or 2.7% difference is a minor variation, not dominant leadership).
   - NEVER claim 'statistical significance' or 'statistically meaningful' without an explicit hypothesis test.
   - NEVER give speculative business or budget allocation advice that the data does not support.

6. ACCURATE AGGREGATION & NUMBERS:
   - When referencing values that were aggregated (e.g. average price per unit), explicitly describe them as such (e.g. 'average price'), never as totals or sums.
   - Cite the exact calculated numbers from the evidence. Never invent numbers.

7. PRACTICAL NEXT STEPS:
   - The RECOMMENDED_ACTION must suggest practical next analytical steps (such as auditing outliers, investigating drivers of a trend, or checking an unexamined variable).
   - CRITICAL: NEVER recommend exploring a goal or column combination that is ALREADY part of the user's selected goals (for example, if 'Profit Trends' was already selected, do NOT suggest exploring profit trends).

8. MULTI-GOAL COVERAGE (WHEN MULTIPLE GOALS/QUICK EXAMPLES ARE PROVIDED):
   - You MUST cover each selected goal in the insights.
   - Designate the most significant finding across all goals as the PRIMARY FINDING (first insight).
   - The subsequent insights MUST cover the remaining selected goals (one insight per goal).
   - ONLY reference the columns and metrics present in the evidence for the selected goals. DO NOT analyze or introduce columns that were not part of any selected goal.

Format your response strictly using this structure:
SUMMARY: [1-2 sentence plain English overview highlighting the core story / The Bottom Line]

INSIGHT:
TITLE: [Direct Insight Headline: short, beginner-friendly statement. NO questions, NO question marks.]
LABEL: [Simple uppercase badge, e.g. SIMILAR RESULTS, HIGHEST AVERAGE, INCREASING TREND]
METRIC: [Exact Metric with unit or context from evidence]
EXPLANATION: [2-3 sentences explaining what the data shows with exact calculated numbers]
MEANING: [1-2 sentences in simple words explaining what this means in practical terms and why it matters]

(Provide between 1 and 4 INSIGHT blocks for genuinely distinct findings)

RECOMMENDED_ACTION: [1-2 sentences practical next analytical step that follows directly from the evidence]
"""
    return prompt


def generate_fallback_ai_explanation(analysis_type, selected_columns, result):
    """
    Generate clean, plain-English statistical insights directly from the analysis results.
    Acts as the deterministic fallback when Gemini is rate-limited or unavailable.
    """
    comp = generate_deterministic_insights(analysis_type, selected_columns, result)
    bullets = "\n".join([f"- {i['title']}: {i['takeaway']}" for i in comp["insights"]])
    text = f"{comp['summary']}\n\nKey Findings:\n{bullets}\n\nRecommended Next Step: {comp['recommended_action']}"
    return text, None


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


def extract_explanation_components(ai_explanation, analysis_type, selected_columns, result):
    """
    Extract structured components (summary, insights list of dicts, recommended_action)
    from ai_explanation or directly from the calculated analytical results.
    Dynamically supports 1 to 4 insights without forcing a fixed count or template.
    All titles are guaranteed to be beginner-friendly Insight Headlines (statements, not questions).
    Tracks source: 'AI' on success, 'Rule-Based Fallback' on fallback.
    """
    # 1. Generate the deterministic truth baseline
    base = generate_deterministic_insights(analysis_type, selected_columns, result)

    # If ai_explanation is unavailable or generic error, return baseline
    if not isinstance(ai_explanation, str) or len(ai_explanation.strip()) < 30 or "temporarily unavailable" in ai_explanation.lower():
        base["explanation_source"] = "Rule-Based Fallback"
        return base

    # 2. Try to parse structured sections from Gemini
    parsed_summary = ""
    parsed_insights = []
    parsed_action = ""

    current_insight = None
    for raw_line in ai_explanation.split("\n"):
        line = raw_line.strip()
        if not line:
            continue

        upper = line.upper()
        if upper.startswith("SUMMARY:"):
            parsed_summary = line.split(":", 1)[1].strip()
        elif upper.startswith("RECOMMENDED_ACTION:") or upper.startswith("RECOMMENDED NEXT STEP:"):
            parsed_action = line.split(":", 1)[1].strip()
        elif (upper.startswith("INSIGHT") and (":" in upper or len(upper) <= 15)) or upper == "INSIGHT":
            if current_insight and current_insight.get("takeaway"):
                parsed_insights.append(current_insight)
            current_insight = {
                "title": "",
                "stage_label": "KEY FINDING",
                "highlight_metric": "Verified",
                "highlight_sub": "Calculated",
                "icon_type": "lightbulb",
                "takeaway": "",
                "what_it_means": ""
            }
        elif current_insight is not None:
            if upper.startswith("TITLE:"):
                current_insight["title"] = line.split(":", 1)[1].strip()
            elif upper.startswith("LABEL:") or upper.startswith("BADGE:"):
                current_insight["stage_label"] = line.split(":", 1)[1].strip().upper()
            elif upper.startswith("METRIC:"):
                current_insight["highlight_metric"] = line.split(":", 1)[1].strip()
            elif upper.startswith("FINDING:") or upper.startswith("EXPLANATION:"):
                current_insight["takeaway"] = line.split(":", 1)[1].strip()
            elif upper.startswith("MEANING:") or upper.startswith("WHAT_IT_MEANS:") or upper.startswith("WHAT THIS MEANS:"):
                current_insight["what_it_means"] = line.split(":", 1)[1].strip()

    if current_insight and current_insight.get("takeaway"):
        parsed_insights.append(current_insight)

    # 3. If parsed insights are complete and have real titles, adopt Gemini's natural phrasing
    if parsed_insights and len(parsed_insights) >= 1:
        for idx, ins in enumerate(parsed_insights):
            default_ins = base["insights"][idx] if idx < len(base["insights"]) else base["insights"][-1]
            ins["title"] = _sanitize_insight_title(ins.get("title", ""), default_ins.get("title", "Key Finding"))
            ins["stage_label"] = _sanitize_insight_badge(ins.get("stage_label", ""), default_ins.get("stage_label", "KEY FINDING"))
            ins["icon_type"] = _infer_insight_icon(ins["stage_label"], ins["title"])

            # Infer a smart highlight_sub if not present or default
            if not ins.get("highlight_sub") or ins["highlight_sub"] in ["Calculated", "Verified"]:
                lbl_up = ins["stage_label"].upper()
                if "SIMILAR" in lbl_up or "SPREAD" in lbl_up:
                    ins["highlight_sub"] = "Spread"
                elif "STEADY" in lbl_up or "BASELINE" in lbl_up:
                    ins["highlight_sub"] = "Net Drift"
                elif "HIGHEST" in lbl_up or "LEADER" in lbl_up:
                    ins["highlight_sub"] = "Top Category"
                elif "GAP" in lbl_up:
                    ins["highlight_sub"] = "Top vs Bottom"
                elif "RELATIONSHIP" in lbl_up or "CORRELATION" in lbl_up:
                    ins["highlight_sub"] = "Coefficient"
                elif "RANGE" in lbl_up or "BOUND" in lbl_up:
                    ins["highlight_sub"] = "Operating Range"
                else:
                    ins["highlight_sub"] = selected_columns[0] if selected_columns else "Calculated"

            if not ins.get("what_it_means") and default_ins.get("what_it_means"):
                ins["what_it_means"] = default_ins["what_it_means"]

        # Deduplicate insights to ensure genuinely different findings
        parsed_insights = _deduplicate_insights(parsed_insights)

        return {
            "summary": parsed_summary or base["summary"],
            "insights": parsed_insights,
            "recommended_action": parsed_action or base["recommended_action"],
            "explanation_source": "AI"
        }

    # If Gemini output was unstructured or lacked required tags, return baseline
    base["explanation_source"] = "Rule-Based Fallback"
    return base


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

        response = client.models.generate_content(
            model="gemini-3.6-flash",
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
    datetime_columns = []
    for col in selected_columns:
        if col in numerical_columns:
            continue
        parsed = pd.to_datetime(dataframe[col], errors="coerce")
        if (parsed.notna().sum() / max(len(dataframe[col]), 1)) >= 0.8:
            datetime_columns.append(col)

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
                    "visualization_options": ["donut_chart", "pie_chart", "stacked_proportional_bar"],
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

