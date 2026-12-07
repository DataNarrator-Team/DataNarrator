# مكتبة Pandas للتعامل مع ملفات وبيانات Dataset
import pandas as pd

# مكتبة OS للتعامل مع مسارات وملفات النظام
import os

import numpy as np

# مكتبة UUID لإنشاء أسماء فريدة للملفات
# بحيث لو عندي ملفيين بنفس الإسم مانبغا الملف الثاني يستبدل الأول
import uuid
import re
import csv
import json
from pathlib import Path
from datetime import date, datetime
from collections import Counter
from decimal import Decimal, InvalidOperation



from models.dataset import Dataset

# قراءة ملف البيانات حسب نوعه عندنا نوعين CSV and Xlsx( امتداد حديث للإكسل)

# تحديد الأعمدة التي يجب قراءتها كنصوص للحفاظ على الأصفار في البداية (Leading Zeros)
def get_identifier_dtypes_for_csv(columns, sample_rows=None):
    dtypes = {}
    for i, col in enumerate(columns):
        if check_identifier_name(col):
            dtypes[col] = str
        elif sample_rows:
            for row in sample_rows:
                if i < len(row):
                    val = str(row[i]).strip()
                    if len(val) > 1 and val.startswith("0") and val.replace("-", "").isdigit():
                        dtypes[col] = str
                        break
    return dtypes


def read_excel_dataset(source):
    with pd.ExcelFile(source) as workbook:
        # Inspect the stored cell values before Pandas infers numeric types.
        raw = workbook.parse(dtype=object, keep_default_na=False, na_values=[""])
        identifier_dtypes = {
            column: str
            for position, column in enumerate(raw.columns)
            if check_identifier_name(column) or requires_custom_imputation(
                column, is_identifier_column(raw.iloc[:, position], column)
            )
        }
        dataframe = workbook.parse(dtype=identifier_dtypes or None, keep_default_na=False, na_values=[""])
        for column in identifier_dtypes:
            dataframe[column] = dataframe[column].map(
                lambda value: None if pd.isna(value) else value.strip()
            )
        dataframe.attrs["excel_dates"] = True
        if workbook.engine == "openpyxl":
            dates = {
                position for position in range(len(raw.columns))
                if any(isinstance(value, (date, datetime)) and not pd.isna(value) for value in raw.iloc[:, position])
            }
            formats = {}
            for row in workbook.book.worksheets[0].iter_rows(min_row=2) if dates else ():
                for position in tuple(dates):
                    cell = row[position]
                    if isinstance(cell.value, (date, datetime)):
                        target = next((key for key, pattern in EXCEL_DATE_PATTERNS.items()
                                       if pattern == cell.number_format.lower()), None)
                        if target:
                            formats[position + 1] = target
                        dates.remove(position)
                if not dates:
                    break
            dataframe.attrs["date_display_formats"] = formats
            for position in formats:
                # Mixed date and text cells must keep their stored types for the next save.
                dataframe.isetitem(position - 1, raw.iloc[:, position - 1])
        return dataframe

# قراءة ملفات CSV وExcel مع الاحتفاظ بأسماء الأعمدة المكررة والحفاظ على الأصفار في البداية
def read_dataset(file_path):

    file_name = file_path.filename.lower()

    if file_name.endswith(".csv"):

        file_path.stream.seek(0)

        lines = [line.decode("utf-8-sig") for line in file_path.stream]
        file_path.stream.seek(0)

        header_reader = csv.reader(lines)
        original_columns = next(header_reader, [])
        sample_rows = [next(header_reader, None) for _ in range(50)]
        sample_rows = [r for r in sample_rows if r is not None]

        str_dtypes = get_identifier_dtypes_for_csv(original_columns, sample_rows)

        dataframe = pd.read_csv(file_path, dtype=str_dtypes if str_dtypes else None, float_precision="round_trip", keep_default_na=False, na_values=[""])

        if len(original_columns) == len(dataframe.columns):
            dataframe.columns = original_columns

        # التأكد من حفظ وتخزين أعمدة المعرّفات (Identifiers) كنصوص مع الحفاظ على القيم المفقودة
        for position, col in enumerate(dataframe.columns):
            if is_identifier_column(dataframe.iloc[:, position], col):
                col_data = dataframe.iloc[:, position]
                dataframe.iloc[:, position] = col_data.apply(
                    lambda v: None if (pd.isna(v) or v is None) else str(v).strip()
                )

        return dataframe

    elif file_name.endswith((".xlsx", ".xls")):
        return read_excel_dataset(file_path)

    return None

# قراءة Dataset المحفوظ مع الاحتفاظ بأسماء الأعمدة المكررة وتخزين المعرفات كنصوص
def read_analysis_exclusions(file_path):
    try:
        with open(f"{file_path}.exclusions.json", encoding="utf-8") as file:
            return json.load(file)
    except FileNotFoundError:
        return []


def remove_dataset_file(file_path):
    Path(file_path).unlink(missing_ok=True)
    Path(f"{file_path}.exclusions.json").unlink(missing_ok=True)


def read_saved_dataset(file_path):

    if file_path.lower().endswith(".csv"):

        # قراءة أسماء الأعمدة الأصلية وعينة من الصفوف
        with open(file_path, "r", encoding="utf-8-sig", newline="") as file:
            header_reader = csv.reader(file)
            original_columns = next(header_reader, [])
            sample_rows = [next(header_reader, None) for _ in range(50)]
            sample_rows = [r for r in sample_rows if r is not None]

        str_dtypes = get_identifier_dtypes_for_csv(original_columns, sample_rows)

        # قراءة البيانات
        dataframe = pd.read_csv(file_path, dtype=str_dtypes if str_dtypes else None, float_precision="round_trip", keep_default_na=False, na_values=[""])

        # استعادة أسماء الأعمدة الأصلية
        if len(original_columns) == len(dataframe.columns):
            dataframe.columns = original_columns

        # التأكد من تخزين المعرفات كنصوص مع الحفاظ على القيم المفقودة
        for position, col in enumerate(dataframe.columns):
            if is_identifier_column(dataframe.iloc[:, position], col):
                col_data = dataframe.iloc[:, position]
                dataframe.iloc[:, position] = col_data.apply(
                    lambda v: None if (pd.isna(v) or v is None) else str(v).strip()
                )

    elif file_path.lower().endswith((".xlsx", ".xls")):
        dataframe = read_excel_dataset(file_path)
    else:
        return None
    dataframe.attrs["excluded_columns"] = read_analysis_exclusions(file_path)
    return dataframe


# التحقق من صيغة الملف - راح يكون 3 صيغ 
def validate_file_format(file):
    allowed_formats = (".csv", ".xlsx", ".xls")
    return file.filename.lower().endswith(allowed_formats)

# التحقق من صحة تنسيق البيانات
def validate_data_format(dataframe):

    if dataframe.empty:
        return False

    if len(dataframe.columns) == 0:
        return False

    valid_columns = [
        column
        for column in dataframe.columns
        if str(column).strip()
    ]

    return len(valid_columns) > 0

# اكتشاف الأعمدة التي تحتوي على أسماء غير صالحة
def find_invalid_columns(dataframe):

    invalid_columns = []

    # الأحرف العربية والإنجليزية والأرقام والمسافات والرموز المسموح بها
    allowed_characters = re.compile(
        r"^[A-Za-z0-9\u0600-\u06FF _().%/\-]+$"
    )

    for column in dataframe.columns:

        column_name = str(column).strip()

        # اكتشاف اسم العمود الفارغ
        if not column_name:
            invalid_columns.append(column)

        # اكتشاف الأعمدة التي أنشأها Pandas باسم Unnamed
        elif column_name.startswith("Unnamed:"):
            invalid_columns.append(column)

        # اكتشاف الرموز غير المسموح بها
        elif not allowed_characters.fullmatch(column_name):
            invalid_columns.append(column)

    return invalid_columns


# اكتشاف الأعمدة المكررة duplicate columns 
def detect_duplicate_columns(dataframe):
    duplicate_columns = dataframe.columns[
        dataframe.columns.duplicated()
    ].tolist()

    return duplicate_columns


# تفحص فقط 
def analyze_duplicate_columns(dataframe):
    """
    Analyze columns with duplicate names by comparing their values.
    This function detects issues only; it does not modify the dataset.
    """

    duplicate_names = dataframe.columns[
        dataframe.columns.duplicated(keep=False)
    ].unique().tolist()

    results = []

    for column_name in duplicate_names:
        positions = [
            index
            for index, name in enumerate(dataframe.columns)
            if name == column_name
        ]

        first_position = positions[0]
        first_column = dataframe.iloc[:, first_position]

        for duplicate_position in positions[1:]:
            duplicate_column = dataframe.iloc[:, duplicate_position]

            if first_column.equals(duplicate_column):
                status = "exact_duplicate"
            else:
                both_present = (
                    first_column.notna()
                    & duplicate_column.notna()
                )

                conflicts = (
                    first_column[both_present].astype(str)
                    != duplicate_column[both_present].astype(str)
                )

                if not conflicts.any():
                    status = "potential_merge"
                else:
                    status = "different_columns"

            results.append({
                "column_name": str(column_name),
                "first_position": first_position,
                "duplicate_position": duplicate_position,
                "status": status
            })

    return results

# اكتشاف الصفوف المكررة في Dataset
def detect_duplicate_rows(dataframe):

    duplicate_mask = dataframe.duplicated(keep="first")
    dup_indices = np.where(duplicate_mask)[0]

    duplicate_rows = []

    if len(dup_indices) > 0:
        group_keys = dataframe.copy(deep=False)
        group_keys.columns = range(dataframe.shape[1])
        origins = pd.Series(np.arange(1, len(dataframe) + 1)).groupby(
            [group_keys.iloc[:, i].reset_index(drop=True) for i in group_keys.columns],
            dropna=False, sort=False,
        ).transform("first")
        dup_df = dataframe.iloc[dup_indices]
        for position, row_values in zip(dup_indices, dup_df.values.tolist()):
            duplicate_rows.append({
                "row": int(position + 1),
                "original_row": int(origins.iloc[position]),
                "values": [
                    None if pd.isna(value) else (
                        value.item() if hasattr(value, "item") else value
                    )
                    for value in row_values
                ]
            })

    return {
        "total": len(duplicate_rows),
        "duplicate_rows": duplicate_rows
    }

# To TAKE على أسماء الأعمدة
def get_column_names(dataframe):
    return dataframe.columns.tolist()


# القيم التي يعتبرها النظام Missing Values
MISSING_VALUES = {
    "",
    "null",
    "none",
    "na",
    "n/a",
    "nan",
    "nat",
    "-",
    "--",
    "unknown",
    "error"
}

def is_missing_value(value):
    """
    تحقق مما إذا كانت القيمة تمثل قيمة مفقودة:
    - pd.isna (None, np.nan, pd.NA)
    - أو نص مطابق لأي قيمة في MISSING_VALUES مع تجاهل المسافات البادئة والختامية وحالة الأحرف.
    """
    if pd.isna(value):
        return True
    if isinstance(value, str):
        return value.strip().lower() in MISSING_VALUES
    return False

# حساب القيم المفقودة في كل عمود بشكل مستقل
def get_missing_values_by_column(dataframe, inferred_types=None):
    """
    حساب القيم المفقودة في كل عمود بشكل مستقل مع دعم الأعمدة المكررة والتحقق من MISSING_VALUES.
    """
    missing_columns = {}

    # فحص الأعمدة حسب مواقعها لدعم الأسماء المكررة
    for position, column in enumerate(dataframe.columns):
        column_data = dataframe.iloc[:, position]
        column_key = f"{column} (column {position + 1})"
        expected = inferred_types.get(column_key) if inferred_types is not None else infer_column_data_type(column_data, column)
        missing_count = column_missing_mask(column_data, expected).sum()

        # الاحتفاظ بالأعمدة التي تحتوي على قيم مفقودة
        if missing_count > 0:
            column_key = f"{column} (column {position + 1})"
            missing_columns[column_key] = int(missing_count)

    return missing_columns

# حساب العدد الإجمالي للخانات المفقودة في Dataset
def count_missing_values(dataframe):
    """
    حساب العدد الإجمالي للخانات المفقودة في Dataset بما يشمل جميع مؤشرات MISSING_VALUES.
    """
    missing_columns = get_missing_values_by_column(dataframe)
    return int(sum(missing_columns.values()))

# حذف الصفوف المكررة من Dataset
def remove_duplicate_rows(dataframe, duplicate_row_indices):
    """Remove only the selected duplicate copies, retaining original row labels."""
    if not isinstance(duplicate_row_indices, list):
        raise CleaningValidationError("Duplicate rows must be a list of row numbers.")
    copies = dataframe.duplicated(keep="first").to_numpy()
    keep = np.ones(len(dataframe), dtype=bool)
    for row in duplicate_row_indices:
        if type(row) is not int or not 1 <= row <= len(dataframe) or not copies[row - 1]:
            raise CleaningValidationError("A selected row is no longer a duplicate copy. Review the current report.")
        keep[row - 1] = False
    return dataframe.iloc[keep]

# توحيد القيم التي تمثل Missing Values
def normalize_missing_values(dataframe):
    """
    توحيد جميع مؤشرات القيم المفقودة في Dataset إلى pd.NA دون تعديل البيانات الأصلية.
    """
    cleaned_dataframe = dataframe.copy()

    # المرور على الأعمدة حسب مواقعها لدعم الأسماء المكررة
    for position in range(len(cleaned_dataframe.columns)):
        column_data = cleaned_dataframe.iloc[:, position]
        missing_mask = column_data.apply(is_missing_value)
        cleaned_dataframe.iloc[:, position] = column_data.mask(
            missing_mask,
            pd.NA
        )

    return cleaned_dataframe

# اكتشاف القيم المفقودة، بما في ذلك الأعمدة التي تتكرر أسماؤها
def detect_missing_values(dataframe, inferred_types=None):
    """
    اكتشاف القيم المفقودة، بما في ذلك الأعمدة التي تتكرر أسماؤها وجميع مؤشرات MISSING_VALUES.
    """
    missing_by_column = get_missing_values_by_column(dataframe, inferred_types)
    total_missing = sum(missing_by_column.values())

    return {
        "total": int(total_missing),
        "columns": missing_by_column
    }


# دالة حساب النسبة للقيم المفتودة 

# Calculate the percentage of missing values in each column
def calculate_missing_percentage(dataframe, missing_values=None):
    if missing_values is None:
        missing_values = detect_missing_values(dataframe)

    total_rows = len(dataframe)
    threshold = 20

    # Handle an empty dataset
    if total_rows == 0:
        return {
            "threshold": threshold,
            "columns": {},
            "exceeded_columns": []
        }

    missing_percentages = {}
    exceeded_columns = []

    # Calculate missing percentage for each column
    for column, missing_count in missing_values["columns"].items():
        percentage = (missing_count / total_rows) * 100
        exceeds_threshold = percentage > threshold

        missing_percentages[column] = {
            "missing_count": missing_count,
            "missing_percentage": round(percentage, 2),
            "exceeds_threshold": exceeds_threshold
        }

        # Add columns that exceed the threshold
        if exceeds_threshold:
            exceeded_columns.append({
                "column": column,
                "missing_count": missing_count,
                "missing_percentage": round(percentage, 2)
            })

    return {
        "threshold": threshold,
        "columns": missing_percentages,
        "exceeded_columns": exceeded_columns
    }

# الحصول على نوع البيانات لكل عمود
# القيم النصية المقبولة كـ Boolean
VALID_BOOLEAN_STRINGS = {"true", "false", "yes", "no"}

def is_valid_boolean_value(value):
    """
    التحقق مما إذا كانت القيمة تمثل قيمة منطقية صالحة (Boolean):
    - نوع bool أو np.bool_
    - true/false, yes/no, or 0/1 once a Boolean column is established.
    """
    if isinstance(value, (bool, np.bool_)):
        return True
    if isinstance(value, str):
        return value.strip().lower() in VALID_BOOLEAN_STRINGS | {"0", "1"}
    return isinstance(value, (int, float, np.integer, np.floating)) and value in (0, 1)

def calculate_boolean_confidence(column_data):
    """
    حساب نسبة الثقة في كون العمود Boolean:
    (عدد القيم المنطقية الصالحة / إجمالي القيم غير المفقودة) * 100
    مع استبعاد القيم المفقودة وتجنب الأدلة غير الكافية.
    """
    missing_mask = column_data.apply(is_missing_value)
    non_missing_values = column_data[~missing_mask]

    total_non_missing = len(non_missing_values)
    if total_non_missing < 2:
        return 0.0

    valid_boolean_count = sum(1 for val in non_missing_values if is_valid_boolean_value(val))

    # تجنب التصنيف بناءً على أدلة غير كافية (مثل قيمة واحدة صالحة فقط)
    if valid_boolean_count < 2:
        return 0.0

    return (valid_boolean_count / total_non_missing) * 100.0

def is_boolean_column(column_data, threshold=90.0, column_name=None):
    """
    التحقق مما إذا كان العمود يمثل عمود Boolean وفقاً لخطوات الفحص:
    الخطوة 1: فحص نوع البيانات الأصلي (إذا كان bool مصنف مسبقاً).
    الخطوة 2 و 3: فحص القيم وحساب نسبة الثقة واستبعاد القيم المفقودة.
    """
    # الخطوة 1: التحقق من نوع البيانات الأصلي
    name = column_name or getattr(column_data, "name", "") or ""
    if check_identifier_name(name):
        return False
    if pd.api.types.is_bool_dtype(column_data):
        return True

    # الخطوة 2 و 3: حساب نسبة الثقة
    words = any(isinstance(value, (bool, np.bool_)) or
                (isinstance(value, str) and value.strip().lower() in VALID_BOOLEAN_STRINGS)
                for value in column_data)
    flag_name = re.search(r"(?:^(?:is|has|can|was)[ _]|\b(?:flag|boolean|active|enabled)\b)", str(name).lower().replace("_", " "))
    return bool((words or flag_name) and calculate_boolean_confidence(column_data) >= threshold
                and not is_identifier_column(column_data, name))

def detect_boolean_columns(dataframe, threshold=90.0):
    """
    اكتشاف جميع أعمدة Boolean في الـ Dataset مع دعم الأسماء المكررة.
    """
    boolean_columns = []
    for position, column in enumerate(dataframe.columns):
        column_data = dataframe.iloc[:, position]
        if is_boolean_column(column_data, threshold=threshold, column_name=column):
            column_key = f"{column} (column {position + 1})"
            boolean_columns.append(column_key)
    return boolean_columns

# Corruption and formula error tokens
CORRUPTED_TOKENS = {
    "#value!", "#ref!", "#num!", "#n/a", "??", "???", "null!", "#div/0!", "#name?"
}

def is_corrupted_token(value):
    """التحقق مما إذا كانت القيمة تمثل رمز خطأ برمجي أو تالف مثل #VALUE! أو #REF!"""
    if value is None or pd.isna(value):
        return False
    if isinstance(value, str):
        return value.strip().lower() in CORRUPTED_TOKENS
    return False

NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90
}
NUMBER_SCALES = {
    "hundred": 100, "thousand": 1000, "million": 1000000
}

def word_to_number(text):
    """تحويل الكلمات الإنجليزية الدالة على أرقام إلى قيم رقمية (مثل twenty-eight إلى 28)"""
    if text is None or not isinstance(text, str):
        return None
    s = text.strip().lower().replace("-", " ")
    if not s:
        return None
    words = s.split()
    total = 0
    current = 0
    matched = False
    for word in words:
        if word in NUMBER_WORDS:
            current += NUMBER_WORDS[word]
            matched = True
        elif word == "hundred":
            current = (current if current else 1) * 100
            matched = True
        elif word in NUMBER_SCALES:
            total += (current if current else 1) * NUMBER_SCALES[word]
            current = 0
            matched = True
        elif word == "and":
            continue
        else:
            return None
    if not matched:
        return None
    return total + current

CURRENCY_CODES = r"USD|SAR|EUR|GBP|CAD|AUD|AED|KWD|QAR|BHD|OMR|JPY|CNY|INR|CHF|NZD|EGP|HKD|SGD|MXN"
CURRENCY_MARKER = re.compile(rf"(?<![A-Za-z])(?:{CURRENCY_CODES})(?![A-Za-z])|[$€£¥₹]", re.I)
CURRENCY_AT_EDGE = re.compile(rf"^([+-]?)(?:{CURRENCY_MARKER.pattern})\s*|\s*(?:{CURRENCY_MARKER.pattern})$", re.I)
MEASURED_VALUE = re.compile(r"^[+-]?\d[\d.,]*\s*(?:%|[A-Za-zµ°]+(?:[ /][A-Za-zµ°]+)?)$")


def currency_markers(value):
    if not isinstance(value, str) or not re.search(r"\d", value):
        return []
    markers = CURRENCY_MARKER.findall(value)
    aliases = {"€": "EUR", "£": "GBP", "₹": "INR"}
    return [aliases.get(marker, marker.upper()) for marker in markers]


def has_labelled_measurements(column):
    if pd.api.types.is_numeric_dtype(column):
        return False
    return any(
        isinstance(value, str) and (currency_markers(value) or MEASURED_VALUE.fullmatch(value.strip()))
        for value in column
    )


def clean_numeric_str(val_str, remove_currency=False):
    """تنظيف النص الرقمي من رموز العملات والمسافات وفواصل الآلاف للاختبار"""
    s = val_str.strip()
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1].strip()
    if remove_currency:
        labelled = bool(currency_markers(s))
        s = CURRENCY_AT_EDGE.sub(lambda match: match.group(1) or "", s).strip()
        if labelled and re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+", s):
            s = s.replace(",", "")
    if re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+\.\d+", s) or re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3}){2,}", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"[+-]?\d{1,3}(?:\.\d{3})+,\d+", s):
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"[+-]?\d+,\d{1,2}", s):
        s = s.replace(",", ".")
    return s


def can_remove_currency(values):
    currency = None
    for value in values:
        if is_missing_value(value):
            continue
        markers = currency_markers(value)
        if len(markers) != 1 or (currency is not None and markers[0] != currency):
            return False
        currency = markers[0]
        if not is_clean_numeric_format(clean_numeric_str(value, remove_currency=True)):
            return False
    return currency is not None


def find_word_number_samples(dataframe, inferred_types):
    """Return one example for each numeric column that has numbers written as words.

    Example result: {"quantity": {"original": "twelve", "number": 12}}
    The Cleaning Studio uses it to offer "Convert Words to Numbers".
    """
    samples = {}
    for position, column in enumerate(dataframe.columns):
        column_data = dataframe.iloc[:, position]
        if inferred_types.get(f"{column} (column {position + 1})") != "numeric":
            continue
        if pd.api.types.is_numeric_dtype(column_data):
            continue
        for value in column_data:
            if isinstance(value, str) and not is_clean_numeric_format(value):
                number = word_to_number(value)
                if number is not None:
                    samples[str(column)] = {"original": value.strip(), "number": number}
                    break
    return samples


def is_numeric_candidate_value(val):
    """التحقق مما إذا كانت القيمة تمثل رقماً أو صيغة رقمية (مع عملات أو فواصل أو سالبة أو كلمات رقمية)"""
    if val is None or pd.isna(val) or is_missing_value(val):
        return False
    if isinstance(val, (bool, np.bool_)):
        return False
    if isinstance(val, (int, float, np.integer, np.floating)):
        return bool(np.isfinite(val))
    if isinstance(val, str):
        cleaned = clean_numeric_str(val, remove_currency=True)
        if MEASURED_VALUE.fullmatch(val.strip()):
            cleaned = re.split(r"[%A-Za-zµ°]", cleaned, maxsplit=1)[0].strip()
        if not cleaned:
            return False
        try:
            return bool(np.isfinite(float(cleaned)))
        except ValueError:
            return word_to_number(val) is not None
    return False

def is_clean_numeric_format(val):
    """
    التحقق مما إذا كانت القيمة الرقمية مكتوبة بصيغة قياسية نظيفة (بدون رموز عملات أو فواصل آلاف أو أحرف).
    الأرقام السالبة والأرقام الكبيرة تعتبر صالحة ونظيفة طالما كانت بصيغة رقمية قياسية.
    """
    if isinstance(val, (int, float, np.integer, np.floating)):
        return bool(np.isfinite(val))
    if isinstance(val, str):
        s = val.strip()
        if re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", s):
            return bool(np.isfinite(float(s)))
    return False

LOCAL_DATE = re.compile(r"(\d{1,2})([-/.])(\d{1,2})\2(\d{4})")
YEAR_FIRST_DATE = re.compile(r"(\d{4})([-/.])(\d{1,2})\2(\d{1,2})(?:[ T]\d{2}:\d{2}.*)?")
NAMED_MONTH_DATE = re.compile(
    r"(?:[A-Za-z]{3,9} \d{1,2},? \d{4}|\d{1,2}[- ]+[A-Za-z]{3,9}[- ,]+\d{4})"
)


def date_parts(value, order=None):
    if isinstance(value, (date, datetime, np.datetime64)):
        return pd.Timestamp(value), "iso", None
    text = str(value).strip()
    match = YEAR_FIRST_DATE.fullmatch(text)
    if match:
        year, separator, month, day = match.groups()
        try:
            if len(text.split("T")[0].split(" ")[0]) < len(text):
                timestamp = pd.Timestamp(text)
            else:
                timestamp = pd.Timestamp(year=int(year), month=int(month), day=int(day))
            return timestamp, "iso" if separator == "-" else f"year{separator}", None
        except (ValueError, OverflowError):
            return None, None, "invalid"
    match = LOCAL_DATE.fullmatch(text)
    if match:
        first, separator, second, year = match.groups()
        first, second, year = int(first), int(second), int(year)
        if not (1 <= first <= 31 and 1 <= second <= 31) or min(first, second) > 12:
            return None, None, "invalid"
        if first > 12:
            order = "day"
        elif second > 12:
            order = "month"
        elif first != second and order is None:
            return None, None, "ambiguous"
        try:
            month, day = (first, second) if order == "month" else (second, first)
            return pd.Timestamp(year=year, month=month, day=day), f"{order or 'either'}{separator}", None
        except (ValueError, OverflowError):
            return None, None, "invalid"
    if NAMED_MONTH_DATE.fullmatch(text):
        try:
            return pd.Timestamp(text), "named", None
        except (ValueError, OverflowError):
            pass
    return None, None, "invalid"


def established_date_order(values):
    evidence = set()
    for value in values:
        timestamp, pattern, _ = date_parts(value)
        if timestamp is not None and pattern.startswith(("day", "month")):
            evidence.add(pattern[:-1])
            if len(evidence) > 1:
                return None
    return next(iter(evidence), None)


def parse_strict_date(value, order=None):
    return date_parts(value, order)[0]


def parse_date_column(values):
    order = established_date_order(values)
    return values.map(lambda value: parse_strict_date(value, order))


def column_missing_mask(values, expected_type):
    missing = values.map(is_missing_value)
    if expected_type == "datetime":
        order = established_date_order(values)
        missing |= values.map(lambda value: date_parts(value, order)[2] == "invalid")
    return missing


def is_date_candidate_value(value):
    if is_missing_value(value):
        return False
    timestamp, _, issue = date_parts(value)
    return issue == "ambiguous" or (timestamp is not None and 1900 <= timestamp.year <= 2100)


def date_format_issues(values):
    order = established_date_order(values)
    parsed = [(row, date_parts(value, order)) for row, value in values.items()]
    patterns = Counter(pattern for _, (_, pattern, issue) in parsed if issue is None)
    ranked = patterns.most_common(2)
    dominant = ranked[0][0] if ranked and (len(ranked) == 1 or ranked[0][1] > ranked[1][1]) else None
    issues = {}
    for row, (_, pattern, issue) in parsed:
        if issue == "ambiguous":
            issues[row] = issue
        elif issue is None and len(patterns) > 1 and pattern != dominant:
            issues[row] = "inconsistent"
    return issues


def check_identifier_name(column_name):
    """
    التحقق مما إذا كان اسم العمود يدل على معرّف أو رقم هاتف أو هوية أو كود أو رمز مرجعي:
    phone, mobile, telephone, national_id, identity, id, customer_id, employee_id, passport,
    postal_code, zip_code, order_id, product_id, product_code, sku, uuid, etc.
    الأعمدة الدالة على قياسات عددية أو مالية (مثل Price, Salary, Quantity) تُستبعد من المعرفات.
    """
    if not column_name:
        return False
    name = str(column_name).lower().strip()
    name = re.sub(r"\s*\(column\s*\d+\)$", "", name).strip()

    # إذا كان الاسم يدل بوضوح على قياس رقمي أو مالي (ولم يكن معرّفاً صريحاً ينتهي بـ _id أو _code)
    # لا نعتبره معرّفاً
    is_measure = check_numeric_measurement_name(name)
    tokens = [t for t in re.split(r"[\s_\-]+", name) if t]
    name_clean = re.sub(r"[\s\-]+", "_", name)

    if is_measure and not (name_clean.endswith("_id") or name_clean.endswith("_code") or "id" in tokens):
        return False

    strong_terms = [
        "phone", "mobile", "telephone", "tel", "cellphone", "fax",
        "national_id", "nationalid", "identity", "iqama", "ssn",
        "passport", "postal_code", "postalcode", "zip_code", "zipcode", "zip",
        "customer_id", "employee_id", "user_id", "account_id", "student_id",
        "product_id", "order_id", "transaction_id", "reference_id", "member_id",
        "product_code", "customer_code", "order_code", "item_code",
        "sku", "barcode", "uuid", "guid", "serial", "serial_no", "tracking_no",
        "tracking_number", "invoice_no", "invoice_id", "order_no"
    ]
    for term in strong_terms:
        if term in name_clean:
            return True

    # التحقق من كلمة id أو code ككلمة مستقلة أو كلاحقة/سابقة واضحة
    if "id" in tokens or "code" in tokens or "sku" in tokens or "uuid" in tokens:
        return True
    if (
        name_clean.endswith("_id")
        or name_clean.startswith("id_")
        or name_clean == "id"
        or name_clean.endswith("_code")
        or name_clean.startswith("code_")
        or name_clean == "code"
    ):
        return True

    return False

# التحقق مما إذا كان اسم العمود يدل على قياس رقمي أو مالي (يجب أن يبقى Numeric)
def check_numeric_measurement_name(column_name):
    """
    الأعمدة المالية والقياسات الرقمية مثل الرواتب والمبيعات والأسعار والكميات يجب أن تبقى أرقاماً.
    """
    if not column_name:
        return False
    name = str(column_name).lower().strip()
    name = re.sub(r"\s*\(column\s*\d+\)$", "", name).strip()
    measure_terms = [
        "salary", "salaries", "revenue", "spend", "spending", "price", "amount",
        "cost", "budget", "balance", "profit", "fee", "fees", "rate", "total",
        "discount", "margin", "income", "expense", "expenses", "tax", "wage",
        "quantity", "qty", "count", "score", "age", "weight", "height", "volume",
        "units", "hours", "days", "sales"
    ]
    tokens = [t for t in re.split(r"[\s_\-]+", name) if t]
    for term in measure_terms:
        if term in tokens or term in name:
            return True
    return False

def is_phone_column_name(column_name):
    """التحقق مما إذا كان اسم العمود يدل تحديداً على رقم هاتف"""
    if not column_name:
        return False
    name = str(column_name).lower().strip()
    name = re.sub(r"\s*\(column\s*\d+\)$", "", name).strip()
    phone_terms = [
        "phone", "mobile", "telephone", "tel", "cellphone", "cell_phone",
        "contact_no", "contact_number", "fax"
    ]
    name_clean = re.sub(r"[\s\-]+", "_", name)
    tokens = [t for t in re.split(r"[\s_\-]+", name) if t]
    for term in phone_terms:
        if term in tokens or term in name_clean:
            return True
    return False

def is_valid_identifier_value(val, column_name=None):
    """
    التحقق مما إذا كانت قيمة المعرّف (Identifier) صالحة:
    - القيم المفقودة (MISSING_VALUES) ليست أخطاء تنسيق (تُعامل كقيم مفقودة).
    - رموز الأخطاء البرمجية والتالفة (#VALUE!, #REF!) أخطاء تنسيق غير صالحة.
    - السلاسل التي تتكون من رموز فقط دون أي حرف أو رقم (مثل ???) أخطاء تنسيق.
    - لأعمدة الهواتف تحديداً: وجود أحرف أبجدية (مثل 0501234abc) يعتبر خطأ تنسيق.
    - لمعرّفات الكيانات عموماً (Customer_ID, Order_ID, Product_Code):
      القيم النصية، الأرقام مع أصفار بادئة (00123)، والرموز الممزوجة (ORD001, P-100, A00124)
      كلها معرّفات صالحة ولا تُعتبر أخطاء تنسيق أبداً.
    """
    if is_missing_value(val):
        return True  # Missing values are handled as missing, not format errors

    val_str = str(val).strip()
    if not val_str:
        return True

    # 1. Corrupted tokens (#VALUE!, #REF!, etc.)
    if is_corrupted_token(val_str):
        return False

    # 2. Must contain at least one alphanumeric character (prevent pure punctuation junk like ???, ---, ###)
    if not any(c.isalnum() for c in val_str):
        return False

    # 3. Reject multiline strings or excessive sentences (an identifier is a code/key, not a text paragraph)
    if "\n" in val_str or "\r" in val_str or len(val_str) > 120 or len(val_str.split()) > 5:
        return False

    # 4. For phone columns specifically: letters are invalid (e.g., 0501234abc is invalid)
    if is_phone_column_name(column_name):
        if re.search(r"[a-zA-Z\u0600-\u06FF]", val_str):
            return False
        digits = re.sub(r"\D", "", val_str)
        if len(digits) < 3:
            return False
        return True

    # 5. General identifiers:
    # Digits with/without leading zeros, alphanumeric (ORD001, P-100, A00124, 00123, B-125) are ALL valid!
    return True

# فحص أنماط وأطوال القيم لتحديد ما إذا كانت تمثل معرّفات (Identifiers)
def check_identifier_values(non_missing_values):
    """
    تحليل قيم العمود:
    - طول الأرقام 9 أرقام أو أكثر (مؤشر وليس قاعدة ملزمة)
    - وجود أصفار في البداية (Leading Zeros)
    - وجود مفاتيح دولية أو بادئات أرقام هواتف (+966, 00966, 05, 966)
    - خلو القيم من الأرقام السالبة والكسور العشرية
    """
    if len(non_missing_values) == 0:
        return {
            "is_identifier_candidate": False,
            "has_leading_zeros": False,
            "mostly_long_digits": False,
            "has_phone_prefixes": False,
            "has_negatives": False,
            "has_float_fractions": False,
            "lengths": {}
        }

    total = len(non_missing_values)
    long_digit_count = 0
    leading_zero_count = 0
    phone_prefix_count = 0
    has_float_fractions = False
    has_negatives = False
    lengths = {}

    for val in non_missing_values:
        val_str = str(val).strip()

        # القيم السالبة العددية لا تكون معرفات
        if (isinstance(val, (int, float)) and val < 0) or re.match(r"^-\d+(\.\d+)?$", val_str):
            has_negatives = True
            break

        # الكسور العشرية لا تكون معرفات
        if isinstance(val, float) and not val.is_integer() and not np.isnan(val):
            has_float_fractions = True
            break
        if re.match(r"^-?\d+\.\d*[1-9]\d*$", val_str):
            has_float_fractions = True
            break

        raw_digits = re.sub(r"\D", "", val_str)

        # فحص الأصفار في البداية
        if val_str.startswith("0") and len(val_str) > 1 and val_str.replace("-", "").isdigit():
            leading_zero_count += 1

        # فحص بادئات الهواتف
        if val_str.startswith("+") or val_str.startswith("00") or re.match(r"^(966|05)\d{8}$", raw_digits):
            phone_prefix_count += 1

        if len(raw_digits) >= 9:
            long_digit_count += 1

        if len(raw_digits) > 0:
            lengths[len(raw_digits)] = lengths.get(len(raw_digits), 0) + 1

    if has_negatives or has_float_fractions:
        return {
            "is_identifier_candidate": False,
            "has_leading_zeros": False,
            "mostly_long_digits": False,
            "has_phone_prefixes": False,
            "has_negatives": has_negatives,
            "has_float_fractions": has_float_fractions,
            "lengths": lengths
        }

    mostly_long_digits = (long_digit_count / total) >= 0.60
    has_leading_zeros = leading_zero_count > 0
    has_phone_prefixes = phone_prefix_count > 0
    is_candidate = mostly_long_digits or has_leading_zeros or has_phone_prefixes

    return {
        "is_identifier_candidate": is_candidate,
        "has_leading_zeros": has_leading_zeros,
        "mostly_long_digits": mostly_long_digits,
        "has_phone_prefixes": has_phone_prefixes,
        "has_negatives": False,
        "has_float_fractions": False,
        "lengths": lengths
    }

# التحقق مما إذا كان العمود يمثل Identifier (معرّف أو رقم هاتف أو هوية)
def is_identifier_column(column_data, column_name=""):
    """
    التحقق من تصنيف العمود كمعرّف (Identifier) بناءً على:
    1. دلالة اسم العمود
    2. طول القيم (9 أرقام أو أكثر)
    3. أنماط القيم (أصفار بادئة، مفاتيح هواتف، استبعاد الكسور والأرقام السالبة)
    """
    col_name = column_name or getattr(column_data, "name", "") or ""
    is_id_name = check_identifier_name(col_name)
    is_financial = check_numeric_measurement_name(col_name)
    if is_financial and not is_id_name:
        return False

    missing_mask = column_data.apply(is_missing_value)
    non_missing = column_data[~missing_mask]

    if non_missing.empty:
        return is_id_name and not is_financial

    analysis = check_identifier_values(non_missing)

    # إذا كان العمود يحتوي على كسور عشرية أو أرقام سالبة، يبقى Numeric أو Text
    if analysis["has_negatives"] or analysis["has_float_fractions"]:
        return False

    # إذا كان الاسم مالياً بوضوح ولم يكن اسم معرّف صريح، يبقى Numeric
    # القاعدة 1: اسم العمود يدل بوضوح على معرّف أو هاتف أو هوية
    if is_id_name:
        return True

    # القاعدة 2: وجود أصفار بادئة أو مفاتيح هواتف صريحة
    if analysis["has_leading_zeros"] or analysis["has_phone_prefixes"]:
        return True

    # القاعدة 3: أغلب القيم مكونة من 9 أرقام فأكثر وغير مالية
    if analysis["mostly_long_digits"] and not is_financial:
        return True

    return False

def infer_column_data_type(column_data, column_name=None):
    """
    تحديد نوع البيانات المتوقع للعمود تلقائياً بناءً على قيمه الفعلية واسمه:
    - boolean
    - datetime
    - identifier
    - numeric
    - text
    """
    col_name = column_name or getattr(column_data, "name", "") or ""

    if check_identifier_name(col_name):
        return "identifier"
    if pd.api.types.is_bool_dtype(column_data):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(column_data):
        return "datetime"

    missing_mask = column_data.apply(is_missing_value)
    non_missing_values = column_data[~missing_mask]
    date_name = re.search(r"(?:^|[^a-z])(?:date|datetime|timestamp|created|updated)(?:[^a-z]|$)", str(col_name).lower())

    if len(non_missing_values) < 2:
        if date_name and any(is_date_candidate_value(value) for value in non_missing_values):
            return "datetime"
        if is_identifier_column(column_data, col_name):
            return "identifier"
        if pd.api.types.is_numeric_dtype(column_data) and not pd.api.types.is_bool_dtype(column_data):
            return "numeric"
        if len(non_missing_values) == 1:
            value = non_missing_values.iloc[0]
            if not isinstance(value, (bool, np.bool_)) and is_clean_numeric_format(value):
                return "numeric"
        return "text"

    total = len(non_missing_values)

    # 1. فحص Boolean أولاً
    if is_boolean_column(column_data, column_name=col_name):
        return "boolean"

    # 2. فحص Datetime (نسبة ثقة >= 70%)
    date_count = sum(1 for val in non_missing_values if is_date_candidate_value(val))
    if date_count and (date_name or (date_count >= 2 and (date_count / total) >= 0.70)):
        return "datetime"
    if date_name and any(
        LOCAL_DATE.fullmatch(str(value).strip()) or YEAR_FIRST_DATE.fullmatch(str(value).strip())
        for value in non_missing_values
    ):
        return "datetime"

    # 3. فحص Identifier (أرقام الهواتف، الهويات، معرّفات العملاء)
    if is_identifier_column(column_data, col_name):
        return "identifier"

    # 4. فحص Numeric (نسبة ثقة >= 50%)
    if pd.api.types.is_numeric_dtype(column_data) and not pd.api.types.is_bool_dtype(column_data):
        return "numeric"

    numeric_count = sum(1 for val in non_missing_values if is_numeric_candidate_value(val))
    if numeric_count >= 2 and (numeric_count / total) >= 0.50:
        return "numeric"

    return "text"

def infer_dataset_column_types(dataframe):
    """
    استنتاج نوع البيانات المتوقع لكل عمود في DataFrame مرة واحدة:
    - boolean
    - datetime
    - identifier
    - numeric
    - text
    يرجع قاموساً يربط column_key بالنوع المتوقع.
    """
    column_types = {}
    for position, column in enumerate(dataframe.columns):
        column_key = f"{column} (column {position + 1})"
        column_data = dataframe.iloc[:, position]
        column_types[column_key] = infer_column_data_type(column_data, column_name=column)
    return column_types

def column_format_issues(column_data, expected_type, column_name=None):
    values = column_data[~column_data.map(is_missing_value)]
    if expected_type == "datetime":
        return date_format_issues(values)
    if expected_type == "boolean":
        valid = is_valid_boolean_value
    elif expected_type == "identifier":
        valid = lambda value: is_valid_identifier_value(value, column_name=column_name)
    elif expected_type == "numeric":
        valid = is_clean_numeric_format
    else:
        valid = lambda value: not is_corrupted_token(value)
    return {row: "invalid" for row, value in values.items() if not valid(value)}


def detect_column_format_errors(column_data, expected_type, column_name=None):
    return len(column_format_issues(column_data, expected_type, column_name))


def get_column_data_types(dataframe, inferred_types=None):

    column_data_types = {}

    # فحص الأعمدة حسب مواقعها لدعم الأسماء المكررة
    for position, column in enumerate(dataframe.columns):

        column_key = f"{column} (column {position + 1})"
        column_data = dataframe.iloc[:, position]

        if inferred_types is not None and column_key in inferred_types:
            expected_type = inferred_types[column_key]
        elif inferred_types is not None and position in inferred_types:
            expected_type = inferred_types[position]
        else:
            expected_type = infer_column_data_type(column_data, column_name=column)

        if expected_type == "boolean":
            column_data_types[column_key] = "bool"
        elif expected_type == "datetime":
            column_data_types[column_key] = "datetime"
        elif expected_type == "identifier":
            column_data_types[column_key] = "string"  # المعرفات تُخزن وتُعامل كسلاسل نصية
        elif expected_type == "numeric":
            column_data_types[column_key] = "float" if pd.api.types.is_float_dtype(column_data) else "int" if pd.api.types.is_integer_dtype(column_data) else "numeric"
        else:
            column_data_types[column_key] = str(column_data.dtype)

    return column_data_types

# اكتشاف الأعمدة التي تحتوي على تواريخ
def detect_datetime_columns(dataframe):

    datetime_columns = []

    # فحص الأعمدة حسب مواقعها لدعم الأسماء المكررة
    for position, column in enumerate(dataframe.columns):

        column_key = f"{column} (column {position + 1})"
        column_data = dataframe.iloc[:, position]

        if infer_column_data_type(column_data) == "datetime":
            datetime_columns.append(column_key)

    return datetime_columns

# اكتشاف التواريخ غير الصحيحة في الأعمدة المحددة
def detect_invalid_dates(dataframe, date_columns):

    invalid_values = []

    column_names = [
        f"{column} (column {position + 1})"
        for position, column in enumerate(dataframe.columns)
    ]

    for column_key in date_columns:

        # التحقق من وجود العمود
        if column_key not in column_names:
            continue

        position = column_names.index(column_key)
        column_data = dataframe.iloc[:, position]

        # فحص كل قيمة في العمود
        issues = column_format_issues(column_data.reset_index(drop=True), "datetime")
        for row, issue in issues.items():
            invalid_values.append({
                "column": column_key,
                "row": row + 1,
                "value": str(column_data.iloc[row]),
                "reason": issue,
            })

    return {
        "total": len(invalid_values),
        "invalid_values": invalid_values
    }

# اكتشاف عناوين البريد الإلكتروني غير الصحيحة
def detect_invalid_emails(dataframe, email_columns):

    invalid_values = []

    for column_key in email_columns:

        column_names = [
            f"{column} (column {position + 1})"
            for position, column in enumerate(dataframe.columns)
        ]

        if column_key not in column_names:
            continue

        position = column_names.index(column_key)
        column_data = dataframe.iloc[:, position]

        for row_position, value in enumerate(column_data):

            if pd.isna(value) or str(value).strip() == "":
                continue

            email = str(value).strip()

            # التحقق من صيغة البريد الإلكتروني
            email_pattern = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"

            if not re.fullmatch(email_pattern, email):
                invalid_values.append({
                    "column": column_key,
                    "row": row_position + 1,
                    "value": email,
                    "reason": "Invalid email format."
                })

    return {
        "total": len(invalid_values),
        "invalid_values": invalid_values
    }



# تطبيق تعديلات المستخدم على التواريخ المخالفة
def apply_date_corrections(dataframe, date_columns, corrections):

    cleaned_data = dataframe.copy()

    for correction in corrections:

        column_key = correction.get("column")
        row = correction.get("row")
        new_value = correction.get("new_value")

        # التحقق من البيانات المطلوبة
        if not column_key or row is None or new_value is None:
            raise ValueError("Invalid correction data.")

        # التحقق من العمود المحدد
        column_names = [
            f"{column} (column {position + 1})"
            for position, column in enumerate(cleaned_data.columns)
        ]

        if column_key not in date_columns or column_key not in column_names:
            raise ValueError("Invalid date column.")

        position = column_names.index(column_key)

        # التحقق من رقم الصف
        if not isinstance(row, int) or row < 1 or row > len(cleaned_data):
            raise ValueError("Invalid row number.")

        # التحقق من أن القيمة الأصلية غير صالحة
        original_value = cleaned_data.iloc[row - 1, position]

        if pd.isna(original_value) or str(original_value).strip() == "":
            raise ValueError("Original value is missing.")

        order = established_date_order(cleaned_data.iloc[:, position])
        if parse_strict_date(original_value, order) is not None:
            raise ValueError("The original date is already valid.")

        corrected_date = parse_strict_date(new_value, order)
        if corrected_date is None:
            raise ValueError("The new date is invalid or ambiguous.")

        # حفظ التاريخ بالصيغة الموحدة
        cleaned_data.iloc[row - 1, position] = corrected_date.strftime("%Y-%m-%d")

    return cleaned_data

# توحيد تنسيق التواريخ في الأعمدة المحددة
DATE_OUTPUT_PATTERNS = {"iso": "%Y-%m-%d", "eu": "%d/%m/%Y", "us": "%m/%d/%Y"}
EXCEL_DATE_PATTERNS = {"iso": "yyyy-mm-dd", "eu": "dd/mm/yyyy", "us": "mm/dd/yyyy"}


def format_date_values(values, target, column, excel_dates=False):
    source_order = established_date_order(values)
    parsed = [date_parts(value, source_order) if not is_missing_value(value) else (None, None, None)
              for value in values]
    if excel_dates:
        return [timestamp.date() if timestamp is not None else value
                for value, (timestamp, _, _) in zip(values, parsed)]
    if target != "iso" and any(issue == "ambiguous" for _, _, issue in parsed):
        raise CleaningValidationError(f"{column}: choose YYYY-MM-DD to leave ambiguous source dates untouched.")

    formatted = [
        timestamp.strftime(DATE_OUTPUT_PATTERNS[target]) if timestamp is not None else value
        for value, (timestamp, _, _) in zip(values, parsed)
    ]
    if target != "iso":
        saved_order = established_date_order(formatted)
        for value, (timestamp, _, _) in zip(formatted, parsed):
            if timestamp is None:
                continue
            saved_date = parse_strict_date(value, saved_order)
            if saved_date is None or saved_date.date() != timestamp.date():
                raise CleaningValidationError(f"{column}: choose YYYY-MM-DD so the saved dates remain unambiguous.")
    return formatted


def allowed_date_output_formats(values, excel_dates=False):
    order = established_date_order(values)
    if not values.map(lambda value: parse_strict_date(value, order)).notna().any():
        return []
    if excel_dates:
        return list(DATE_OUTPUT_PATTERNS)
    values = values.tolist()
    allowed = ["iso"]
    for target in ("eu", "us"):
        try:
            format_date_values(values, target, "Date")
        except CleaningValidationError:
            continue
        allowed.append(target)
    return allowed


def standardize_date_formats(dataframe, date_columns, format_decisions=None, excel_dates=False):

    standardized_data = dataframe.copy()

    column_names = [
        f"{column} (column {position + 1})"
        for position, column in enumerate(standardized_data.columns)
    ]
    raw_col_names = list(standardized_data.columns)

    if format_decisions is None:
        format_decisions = {}

    for column_key in date_columns:

        if column_key not in column_names and column_key not in raw_col_names:
            continue

        if column_key in column_names:
            position = column_names.index(column_key)
            raw_name = raw_col_names[position]
        else:
            position = raw_col_names.index(column_key)
            raw_name = column_key

        target_fmt = format_decisions.get(column_key, format_decisions.get(raw_name))
        if isinstance(target_fmt, (list, tuple)) and len(target_fmt) > 0:
            target_fmt = target_fmt[0]

        if not isinstance(target_fmt, str) or target_fmt not in DATE_OUTPUT_PATTERNS:
            continue
        col_vals = standardized_data.iloc[:, position].tolist()
        new_vals = format_date_values(col_vals, target_fmt, raw_name, excel_dates)
        standardized_data.isetitem(position, pd.Series(new_vals, index=standardized_data.index, dtype=object))
        if excel_dates:
            standardized_data.attrs["date_display_formats"] = {
                **standardized_data.attrs.get("date_display_formats", {}), position + 1: target_fmt,
            }

    return standardized_data

# توحيد تنسيق الأعمدة الرقمية وتصحيح الأخطاء التنسيقية
class CleaningValidationError(ValueError):
    pass


def get_numeric_format_choices(format_decisions, column_key, raw_name):
    choices = format_decisions.get(column_key) or format_decisions.get(raw_name) or []
    if isinstance(choices, str):
        return [choice.strip() for choice in choices.replace("+", ",").split(",") if choice.strip()]
    return choices if isinstance(choices, (list, set, tuple)) else []


def standardize_numeric_formats(dataframe, numeric_columns, format_decisions=None):
    """
    توحيد تنسيق الأعمدة الرقمية وتصحيح الأخطاء التنسيقية المختارة في تسلسل محدد:
    1. تحويل الكلمات الرقمية (إذا اختار المستخدم Convert Words to Numbers)
    2. تنظيف رموز العملات والفواصل (إذا اختار المستخدم Clean Currency & Separators)
    3. توحيد التنسيق النهائي (Standard Integer أو Standard Decimal)
    """
    cleaned = dataframe.copy()
    column_names = [
        f"{column} (column {position + 1})"
        for position, column in enumerate(cleaned.columns)
    ]
    raw_col_names = list(cleaned.columns)

    if format_decisions is None:
        format_decisions = {}

    for col_key in numeric_columns:
        if col_key not in column_names and col_key not in raw_col_names:
            continue

        if col_key in column_names:
            pos = column_names.index(col_key)
            raw_name = raw_col_names[pos]
        else:
            pos = raw_col_names.index(col_key)
            raw_name = col_key

        col_choices = get_numeric_format_choices(format_decisions, col_key, raw_name)

        should_convert_words = "convert_words" in col_choices
        should_clean_currency = "clean_currency" in col_choices or "currency" in col_choices
        target_integer = "integer" in col_choices
        target_decimal = "decimal" in col_choices

        # إذا لم يتم تمرير خيارات صريحة للعمود ولكنه محدد للتنظيف، يتم تفعيل التصحيحات التلقائية
        if not col_choices:
            should_convert_words = True

        col_vals = cleaned.iloc[:, pos].tolist()
        if should_clean_currency and has_labelled_measurements(col_vals) and not can_remove_currency(col_vals):
            raise CleaningValidationError(
                f"{raw_name}: currency removal requires the same currency label on every amount."
            )
        new_vals = []
        changed = False

        for val in col_vals:
            if val is None or pd.isna(val) or is_missing_value(val):
                new_vals.append(val)
                continue

            cur_val = val
            # الخطوة 1: Conversion (التحويل أولاً)
            if should_convert_words:
                word_num = word_to_number(cur_val)
                if word_num is not None:
                    cur_val = word_num

            if should_clean_currency and isinstance(cur_val, str):
                cleaned_str = clean_numeric_str(cur_val, remove_currency=True)
                if cleaned_str is not None:
                    cur_val = cleaned_str

            if not (target_integer or target_decimal) and cur_val == val:
                new_vals.append(val)
                continue

            # الخطوة 2: Standardization (التوحيد ثانياً)
            try:
                num = Decimal(str(cur_val))
                if not num.is_finite():
                    new_vals.append(val)
                    continue

                if target_integer:
                    res_val = round(num)
                elif not target_decimal and not isinstance(cur_val, str):
                    res_val = cur_val
                elif not target_decimal and num == num.to_integral_value():
                    res_val = int(num)
                else:
                    # Keep the original representation if a float would lose digits.
                    decimal_value = float(num)
                    res_val = decimal_value if Decimal(str(decimal_value)) == num else cur_val
                new_vals.append(res_val)
                if res_val != val or (target_integer and isinstance(val, (float, np.floating))) or (
                    target_decimal and isinstance(res_val, float) and isinstance(val, (int, np.integer))
                ):
                    changed = True
            except (InvalidOperation, TypeError):
                new_vals.append(cur_val)
                if cur_val != val:
                    changed = True

        if changed:
            cleaned.isetitem(pos, pd.Series(new_vals, index=cleaned.index, dtype=object))

    return cleaned

# توحيد تنسيق الأعمدة المعرفة (Identifiers مثل أرقام الهواتف أو الهويات)
def standardize_boolean_formats(dataframe, boolean_columns, format_decisions):
    cleaned = dataframe.copy()
    for position, name in enumerate(dataframe.columns):
        key = f"{name} (column {position + 1})"
        if key not in boolean_columns and name not in boolean_columns:
            continue
        choices = get_numeric_format_choices(format_decisions, key, name)
        target = choices[0] if choices else None
        if target not in ("titlecase", "lowercase", "uppercase"):
            continue
        labels = {"titlecase": ("True", "False"), "lowercase": ("true", "false"),
                  "uppercase": ("TRUE", "FALSE")}[target]
        cleaned.isetitem(position, dataframe.iloc[:, position].map(
            lambda value: labels[0 if str(value).strip().lower() in {"true", "yes", "1", "1.0"} else 1]
            if is_valid_boolean_value(value) else value
        ))
    return cleaned


def standardize_identifier_formats(dataframe, identifier_columns, format_decisions=None):
    """
    توحيد تنسيق الأعمدة المعرفة (Identifiers مثل أرقام الهواتف أو الهويات):
    - الحفاظ على الأصفار في البداية (Leading Zeros)
    - توحيد أرقام الهواتف (إما بالصيغة الدولية مع مفتاح الدولة 966 أو بالصيغة المحلية 05)
    - معالجة وتخزين القيم كسلاسل نصية (Strings) دون تحويلها إلى أرقام
    """
    cleaned = dataframe.copy()
    column_names = [
        f"{column} (column {position + 1})"
        for position, column in enumerate(cleaned.columns)
    ]
    raw_col_names = list(cleaned.columns)

    if format_decisions is None:
        format_decisions = {}

    for column_key in identifier_columns:
        if column_key not in column_names and column_key not in raw_col_names:
            continue

        if column_key in column_names:
            pos = column_names.index(column_key)
            raw_name = raw_col_names[pos]
        else:
            pos = raw_col_names.index(column_key)
            raw_name = column_key

        target_fmt = format_decisions.get(column_key) or format_decisions.get(raw_name) or "standard"
        if isinstance(target_fmt, (list, tuple)) and len(target_fmt) > 0:
            target_fmt = target_fmt[0]

        # استخراج قيم العمود كقائمة لمعالجة سريعة
        raw_vals = cleaned.iloc[:, pos].tolist()
        new_vals = []

        for val in raw_vals:
            if val is None or pd.isna(val) or is_missing_value(val):
                new_vals.append(None)
                continue

            val_str = str(val).strip()
            if not val_str:
                new_vals.append(None)
                continue

            if val_str.endswith(".0") and val_str[:-2].isdigit():
                val_str = val_str[:-2]

            digits = re.sub(r"\D", "", val_str)

            if target_fmt == "phone_intl":
                # الصيغة الدولية برمز الدولة 966
                if len(digits) == 9 and digits.startswith("5"):
                    new_vals.append(f"966{digits}")
                elif len(digits) == 10 and digits.startswith("05"):
                    new_vals.append(f"966{digits[1:]}")
                else:
                    new_vals.append(val_str)
            elif target_fmt == "phone_local":
                # الصيغة المحلية 05...
                if len(digits) == 12 and digits.startswith("9665"):
                    new_vals.append(f"0{digits[3:]}")
                elif len(digits) == 9 and digits.startswith("5"):
                    new_vals.append(f"0{digits}")
                else:
                    new_vals.append(val_str)
            else:
                new_vals.append(val_str)

        cleaned.isetitem(pos, new_vals)

    return cleaned

# تصنيف الأعمدة حسب نوع البيانات
def classify_columns(dataframe, inferred_types=None):

    numerical_columns = []
    categorical_columns = []
    datetime_columns = []
    boolean_columns = []
    identifier_columns = []

    # فحص كل عمود حسب موقعه ونوع بياناته المستنتج
    for position, column in enumerate(dataframe.columns):

        column_key = f"{column} (column {position + 1})"
        column_data = dataframe.iloc[:, position]

        if inferred_types is not None and column_key in inferred_types:
            expected_type = inferred_types[column_key]
        elif inferred_types is not None and position in inferred_types:
            expected_type = inferred_types[position]
        else:
            expected_type = infer_column_data_type(column_data, column_name=column)

        if expected_type == "boolean":
            boolean_columns.append(column_key)
        elif expected_type == "datetime":
            datetime_columns.append(column_key)
        elif expected_type == "identifier":
            identifier_columns.append(column_key)
        elif expected_type == "numeric":
            numerical_columns.append(column_key)
        else:
            categorical_columns.append(column_key)

    return {
        "numerical": numerical_columns,
        "categorical": categorical_columns,
        "datetime": datetime_columns,
        "boolean": boolean_columns,
        "identifier": identifier_columns
    }


# اقتراح طريقة معالجة القيم المفقودة حسب نوع العمود
def requires_custom_imputation(column_name, is_identifier):
    return is_identifier or (
        is_phone_column_name(column_name) and not check_numeric_measurement_name(column_name)
    )


def first_mode_value(values, column_type):
    source_order = established_date_order(values) if column_type == "datetime" else None
    counts = Counter()
    first_values = {}
    for value in values:
        if is_missing_value(value):
            continue
        key = value
        if column_type == "datetime":
            parsed = parse_strict_date(value, source_order)
            if parsed is None or pd.isna(parsed):
                continue
            key = parsed.date()
        elif column_type == "boolean":
            if not is_valid_boolean_value(value):
                continue
            key = str(value).strip().lower() in {"true", "yes", "1", "1.0"}
        elif column_type == "numeric":
            if not is_clean_numeric_format(value) or isinstance(value, (bool, np.bool_)):
                continue
            key = Decimal(str(value).strip())
        elif is_corrupted_token(value):
            continue
        counts[key] += 1
        first_values.setdefault(key, value)
    return first_values[max(counts, key=counts.get)] if counts else None


def recommend_missing_value_strategy(dataframe, column_categories=None, inferred_types=None, missing_values=None):

    if column_categories is not None:
        if isinstance(column_categories, dict) and any(k in ("numerical", "categorical", "datetime", "boolean", "identifier") for k in column_categories):
            pass
        elif isinstance(column_categories, dict) and inferred_types is None:
            inferred_types = column_categories
            column_categories = None

    if column_categories is None:
        column_categories = classify_columns(dataframe, inferred_types=inferred_types)

    if missing_values is None:
        missing_values = detect_missing_values(dataframe)

    recommendations = {}

    for column, missing_count in missing_values["columns"].items():

        if missing_count == 0:
            continue

        # مقارنة اسم العمود المميز مباشرة (أعمدة المعرّفات: لا نقترح Mode أو Mean بل Custom Data تلقائياً)
        if requires_custom_imputation(column, column in column_categories.get("identifier", [])):
            strategy = "custom"
            options = ["custom", "leave_missing"]

        elif column in column_categories["numerical"]:
            strategy = "mean"
            options = ["mean", "mode", "leave_missing"]

        elif column in column_categories.get("boolean", []):
            strategy = "mode"
            options = ["mode", "leave_missing"]

        elif column in column_categories["categorical"]:
            strategy = "mode"
            options = ["mode", "leave_missing"]

        elif column in column_categories["datetime"]:
            strategy = "mode"
            options = ["mode", "leave_missing"]

        else:
            strategy = "leave_missing"
            options = ["leave_missing"]

        recommendations[column] = {
            "missing_count": missing_count,
            "recommended_strategy": strategy,
            "available_options": options
        }
        if "mode" in options:
            position = int(column.rsplit("(column ", 1)[1][:-1]) - 1
            values = dataframe.iloc[:, position]
            column_type = infer_column_data_type(values, dataframe.columns[position])
            available = first_mode_value(values, column_type) is not None
            recommendations[column]["mode_available"] = available
            if column_type == "numeric" and not available:
                recommendations[column]["mode_numeric_conversions"] = [
                    choice for choice in ("convert_words", "clean_currency")
                    if (choice != "clean_currency" or not has_labelled_measurements(values) or can_remove_currency(values))
                    and first_mode_value(standardize_numeric_formats(dataframe.iloc[:, [position]], [dataframe.columns[position]],
                                         {dataframe.columns[position]: choice}).iloc[:, 0], column_type) is not None
                ]
        if strategy == "mean":
            numbers = pd.to_numeric(values, errors="coerce")
            recommendations[column]["mean_requires_conversion"] = not bool(np.isfinite(numbers).any())

    return recommendations

# تطبيق طرق معالجة القيم المفقودة حسب اختيارات المستخدم
def apply_missing_value_strategies(
    dataframe, strategies, custom_values=None, numeric_columns=(), format_decisions=None, original_data=None
):
    if not isinstance(strategies, dict):
        raise CleaningValidationError("Cleaning strategies must be an object.")
    if custom_values is not None and not isinstance(custom_values, dict):
        raise CleaningValidationError("Custom values must be an object.")

    custom_values = custom_values or {}
    cleaned_dataframe = dataframe.copy()
    column_names = get_available_column_names(cleaned_dataframe)

    for column, strategy_config in strategies.items():
        if column not in column_names:
            raise CleaningValidationError(f"Invalid column: {column}")

        position = column_names.index(column)
        column_data = cleaned_dataframe.iloc[:, position]
        raw_name = cleaned_dataframe.columns[position]
        custom_value = custom_values.get(column)

        if isinstance(strategy_config, dict):
            strategy = str(strategy_config.get("strategy", "")).strip().lower()
            custom_value = strategy_config.get("value", custom_value)
        elif isinstance(strategy_config, str):
            strategy = strategy_config.strip().lower()
            if strategy.startswith(("constant:", "custom:")):
                custom_value = strategy_config.split(":", 1)[1]
                strategy = "constant"
        else:
            raise CleaningValidationError(f"Invalid cleaning strategy for {column}.")

        if strategy == "leave_missing":
            continue

        column_type = infer_column_data_type(column_data, column_name=raw_name)
        missing = column_missing_mask(column_data, column_type)
        observations = column_data[~missing]
        format_key = column if column in numeric_columns else raw_name
        format_choices = get_numeric_format_choices(
            format_decisions or {}, format_key, raw_name
        ) if format_key in numeric_columns else []
        target_integer = "integer" in format_choices
        if target_integer and column_type != "numeric" and original_data is not None:
            # Rounding a numeric column to 0 and 1 can make it look Boolean.
            original_type = infer_column_data_type(original_data.iloc[:, position], column_name=raw_name)
            if original_type == "numeric":
                column_type = original_type
        if requires_custom_imputation(raw_name, column_type == "identifier"):
            column_type = "identifier"
            if strategy in ("mean", "median", "mode"):
                raise CleaningValidationError(f"{column} only supports leaving values missing or entering a custom value.")

        if strategy == "normalize":
            if custom_value not in ("NaN", "null", "None", "N/A", "NaT"):
                raise CleaningValidationError(f"Invalid missing value representation for {column}.")
            fill_value = custom_value
        elif strategy in ("mean", "median"):
            if has_labelled_measurements(observations):
                raise CleaningValidationError(
                    f"{column} still contains currency or units, so {strategy} cannot be calculated. "
                    "Select Clean Currency & Separators in Wrong Format Errors if it is offered, "
                    "or choose NaN to keep these cells missing."
                )
            observations = observations[~observations.map(lambda value: isinstance(value, (bool, np.bool_)))]
            numbers = pd.to_numeric(observations, errors="coerce")
            valid_numbers = numbers[np.isfinite(numbers)]
            if valid_numbers.empty:
                raise CleaningValidationError(f"{column} has no valid finite numbers for {strategy}.")
            if column_type != "numeric":
                raise CleaningValidationError(f"{strategy.capitalize()} requires a numeric column: {column}.")
            fill_value = valid_numbers.mean() if strategy == "mean" else valid_numbers.median()
            if not np.isfinite(fill_value):
                raise CleaningValidationError(f"{column} could not produce a finite {strategy}.")
        elif strategy == "mode":
            fill_value = first_mode_value(observations, column_type)
            if fill_value is None:
                continue

        elif strategy in ("constant", "custom", "custom data", "value"):
            fill_value = validate_custom_fill(custom_value, column_type, raw_name)
        else:
            raise CleaningValidationError(f"Unsupported cleaning strategy for {column}: {strategy or '(empty)'}.")

        if missing.any():
            if column_type == "datetime" and position + 1 in cleaned_dataframe.attrs.get("date_display_formats", {}):
                parsed_fill = parse_strict_date(fill_value, established_date_order(observations))
                if parsed_fill is not None:
                    fill_value = parsed_fill.date()
            if column_type == "numeric" and strategy not in ("mode", "normalize"):
                is_custom = strategy in ("constant", "custom", "custom data", "value")
                if target_integer:
                    if is_custom:
                        number = Decimal(str(custom_value))
                        if number != number.to_integral_value():
                            raise CleaningValidationError(f"{column}: enter a whole number.")
                    else:
                        fill_value = round(Decimal(str(fill_value)))
                else:
                    if is_custom:
                        observations = observations[~observations.map(lambda value: isinstance(value, (bool, np.bool_)))]
                        numbers = pd.to_numeric(observations, errors="coerce")
                        valid_numbers = numbers[np.isfinite(numbers)]
                    decimal_places = 1
                    if (valid_numbers % 1 != 0).any():
                        valid_observations = observations.loc[valid_numbers.index]
                        if original_data is not None and format_key in numeric_columns:
                            original_observations = original_data.iloc[:, position].loc[valid_numbers.index]
                            if {"clean_currency", "currency"}.intersection(format_choices):
                                original_observations = original_observations.map(
                                    lambda value: clean_numeric_str(value, remove_currency=True) if isinstance(value, str) else value
                                )
                            original_numbers = pd.to_numeric(original_observations, errors="coerce")
                            valid_observations = original_observations.where(np.isfinite(original_numbers), valid_observations)
                        decimal_places = max(1, max(-Decimal(str(value)).as_tuple().exponent for value in valid_observations))
                        if is_custom:
                            number = Decimal(str(custom_value)).as_tuple()
                            extra_places = -number.exponent - decimal_places
                            if extra_places > 0 and any(number.digits[-extra_places:]):
                                raise CleaningValidationError(f"{column}: enter a number with at most {decimal_places} decimal places.")
                    if not is_custom:
                        fill_value = round(float(fill_value), decimal_places)
                if not target_integer and "decimal" in format_choices and isinstance(fill_value, (int, np.integer)):
                    decimal_value = float(fill_value)
                    if Decimal(str(decimal_value)) == Decimal(str(fill_value)):
                        fill_value = decimal_value
            updated_column = column_data.astype(object)
            updated_column.loc[missing] = fill_value
            cleaned_dataframe.isetitem(position, updated_column)

    return cleaned_dataframe


def validate_custom_fill(value, column_type, column_name):
    if not isinstance(value, (str, int, float, bool)) or is_missing_value(value):
        raise CleaningValidationError(f"Enter a valid custom value for {column_name}.")

    text = str(value).strip()
    if text.lower() == "leave_missing":
        raise CleaningValidationError(f"Select Leave Missing to keep missing values in {column_name}.")
    if column_type == "numeric":
        try:
            number = Decimal(text)
        except InvalidOperation:
            number = Decimal("NaN")
        if not number.is_finite() or not np.isfinite(float(number)):
            raise CleaningValidationError(f"Enter a finite number for {column_name}.")
        if number == number.to_integral_value():
            return int(number)
        decimal_value = float(number)
        return decimal_value if Decimal(str(decimal_value)) == number else str(number)

    if column_type == "datetime" and (not is_date_candidate_value(text) or parse_strict_date(text) is None):
        raise CleaningValidationError(f"Enter a valid, unambiguous date for {column_name}.")
    if column_type == "boolean":
        if not is_valid_boolean_value(text):
            raise CleaningValidationError(f"Enter True or False for {column_name}.")
        return text.lower() in {"true", "yes", "1"}
    if column_type == "identifier" and not is_valid_identifier_value(text, column_name):
        raise CleaningValidationError(f"Enter a valid identifier for {column_name}.")
    if column_type == "text" and is_corrupted_token(text):
        raise CleaningValidationError(f"Enter valid text for {column_name}.")

    return text


# Detect cells containing invalid data formats
def detect_invalid_column_formats(dataframe, inferred_types=None):

    invalid_by_column = {}
    issue_rows = {}
    column_types = {}

    # Check each column by its position to support duplicate names
    for position, column in enumerate(dataframe.columns):

        column_data = dataframe.iloc[:, position]
        column_key = f"{column} (column {position + 1})"

        if inferred_types is not None and column_key in inferred_types:
            expected_type = inferred_types[column_key]
        elif inferred_types is not None and position in inferred_types:
            expected_type = inferred_types[position]
        else:
            expected_type = infer_column_data_type(column_data, column_name=column)

        column_types[column_key] = expected_type

        issues = column_format_issues(column_data.reset_index(drop=True), expected_type, column_name=column)
        if issues:
            invalid_by_column[column_key] = len(issues)
            issue_rows[column_key] = {int(row) + 1: issue for row, issue in issues.items()}

    total_invalid = sum(invalid_by_column.values())

    return {
        "total": int(total_invalid),
        "columns": invalid_by_column,
        "issue_rows": issue_rows,
        "column_types": column_types
    }
# اكتشاف القيم الرقمية التي تتجاوز الحدود المحددة
def detect_numeric_range_violations(dataframe, rules):

    if not isinstance(rules, dict):
        raise ValueError("Rules must be a dictionary.")

    invalid_values = []

    # المرور على الأعمدة حسب مواقعها
    for position, column in enumerate(dataframe.columns):

        column_key = f"{column} (column {position + 1})"

        # تخطي الأعمدة التي لم يحدد المستخدم لها حدودًا
        if column_key not in rules:
            continue

        column_rules = rules[column_key]

        if not isinstance(column_rules, dict):
            raise ValueError(f"Invalid rules for column: {column_key}")

        min_value = column_rules.get("min")
        max_value = column_rules.get("max")

        # التحقق من صحة الحدود
        if min_value is None and max_value is None:
            raise ValueError(f"At least one range limit is required for {column_key}.")

        if min_value is not None:
            min_value = pd.to_numeric(min_value, errors="coerce")

            if pd.isna(min_value) or not np.isfinite(min_value):
                raise ValueError(f"Invalid minimum value for {column_key}.")

        if max_value is not None:
            max_value = pd.to_numeric(max_value, errors="coerce")

            if pd.isna(max_value) or not np.isfinite(max_value):
                raise ValueError(f"Invalid maximum value for {column_key}.")

        if min_value is not None and max_value is not None:
            if min_value > max_value:
                raise ValueError(f"Minimum value cannot exceed maximum value for {column_key}.")

        column_data = dataframe.iloc[:, position]

        # فحص كل قيمة في العمود
        for row_position, value in enumerate(column_data):

            if pd.isna(value):
                continue

            numeric_value = pd.to_numeric(value, errors="coerce")

            # تجاهل القيم غير الرقمية في هذه المرحلة
            if pd.isna(numeric_value):
                continue

            reason = None

            if min_value is not None and numeric_value < min_value:
                reason = f"Value is below the minimum allowed value ({min_value})."

            elif max_value is not None and numeric_value > max_value:
                reason = f"Value exceeds the maximum allowed value ({max_value})."

            if reason:
                invalid_values.append({
                    "column": column_key,
                    "row": row_position + 1,
                    "value": value,
                    "reason": reason
                })

    return {
        "total": len(invalid_values),
        "invalid_values": invalid_values
    }

# تطبيق تعديلات المستخدم على القيم الرقمية المخالفة فقط
def apply_numeric_range_corrections(dataframe, rules, corrections):

    if not isinstance(rules, dict):
        raise ValueError("Rules must be a dictionary.")

    if not isinstance(corrections, list):
        raise ValueError("Corrections must be a list.")

    cleaned_data = dataframe.copy()

    # إنشاء أسماء الأعمدة مع أرقامها لدعم الأعمدة المكررة
    column_names = [
        f"{column} (column {position + 1})"
        for position, column in enumerate(cleaned_data.columns)
    ]

    for correction in corrections:

        if not isinstance(correction, dict):
            raise ValueError("Invalid correction data.")

        column_key = correction.get("column")
        row = correction.get("row")
        new_value = correction.get("new_value")

        # التحقق من وجود البيانات المطلوبة
        if not column_key or row is None or new_value is None:
            raise ValueError("Invalid correction data.")

        # التحقق من وجود العمود
        if column_key not in column_names:
            raise ValueError("Invalid column.")

        # التحقق من وجود قواعد للعمود
        if column_key not in rules:
            raise ValueError("No range rules found for this column.")

        position = column_names.index(column_key)

        # التحقق من رقم الصف
        if (
            not isinstance(row, int)
            or isinstance(row, bool)
            or row < 1
            or row > len(cleaned_data)
        ):
            raise ValueError("Invalid row number.")

        column_rules = rules[column_key]

        if not isinstance(column_rules, dict):
            raise ValueError("Invalid range rules.")

        min_value = column_rules.get("min")
        max_value = column_rules.get("max")

        # التحقق من صحة الحدود
        if min_value is None and max_value is None:
            raise ValueError("At least one range limit is required.")

        if min_value is not None:
            min_value = pd.to_numeric(min_value, errors="coerce")

            if pd.isna(min_value) or not np.isfinite(min_value):
                raise ValueError("Invalid minimum value.")

        if max_value is not None:
            max_value = pd.to_numeric(max_value, errors="coerce")

            if pd.isna(max_value) or not np.isfinite(max_value):
                raise ValueError("Invalid maximum value.")

        if min_value is not None and max_value is not None:
            if min_value > max_value:
                raise ValueError("Minimum value cannot exceed maximum value.")

        # التحقق من القيمة الأصلية
        original_value = cleaned_data.iloc[row - 1, position]

        numeric_original = pd.to_numeric(original_value, errors="coerce")

        if pd.isna(numeric_original):
            raise ValueError("The original value is not numeric.")

        is_invalid = (
            (min_value is not None and numeric_original < min_value)
            or
            (max_value is not None and numeric_original > max_value)
        )

        if not is_invalid:
            raise ValueError("The original value is not invalid.")

        # التحقق من القيمة الجديدة
        numeric_new_value = pd.to_numeric(new_value, errors="coerce")

        if pd.isna(numeric_new_value) or not np.isfinite(numeric_new_value):
            raise ValueError("The new value must be a finite number.")

        # التأكد من أن القيمة الجديدة ضمن الحدود
        if (
            (min_value is not None and numeric_new_value < min_value)
            or
            (max_value is not None and numeric_new_value > max_value)
        ):
            raise ValueError("The new value is outside the allowed range.")

        # تطبيق التعديل
        cleaned_data.iloc[row - 1, position] = numeric_new_value

    return cleaned_data

# حفظ ملف Dataset داخل مجلد uploads
def save_uploaded_file(file, upload_folder):

    # التحقق من وجود الملف واسمه
    if file is None or not file.filename:
        raise ValueError("No file was provided.")

    # الحصول على امتداد الملف الأصلي
    file_extension = os.path.splitext(
        file.filename
    )[1].lower()

    # التحقق من صيغة الملف
    if file_extension not in [".csv", ".xlsx", ".xls"]:
        raise ValueError("Unsupported file format.")

    # التأكد من وجود مجلد uploads
    os.makedirs(upload_folder, exist_ok=True)

    # إنشاء اسم فريد للملف
    unique_file_name = f"{uuid.uuid4()}{file_extension}"

    # إنشاء المسار الكامل لحفظ الملف
    file_path = os.path.join(
        upload_folder,
        unique_file_name
    )

    # حفظ الملف
    file.save(file_path)

    return file_path

# Searching for a User Dataset
def get_dataset_for_user(dataset_id, user_id, lock=False):
    query = Dataset.query.filter_by(
        id=dataset_id,
        user_id=user_id
    )
    return (query.with_for_update() if lock else query).first()

# حفظ البيانات بعد تنظيفها
def save_cleaned_dataset(dataframe, file_path, numeric_columns=(), format_decisions=None):

    # حفظ ملفات CSV
    if file_path.lower().endswith(".csv"):
        dataframe.to_csv(file_path, index=False)

    # حفظ ملفات Excel بصيغة XLSX
    elif file_path.lower().endswith(".xlsx"):
        decimal_positions = []
        for position, name in enumerate(dataframe.columns, start=1):
            column_key = f"{name} (column {position})"
            if column_key not in numeric_columns:
                column_key = name
            if column_key in numeric_columns:
                choices = get_numeric_format_choices(format_decisions or {}, column_key, name)
                if "decimal" in choices and "integer" not in choices:
                    decimal_positions.append(position)

        date_formats = dataframe.attrs.get("date_display_formats", {})
        if not decimal_positions and not date_formats:
            dataframe.to_excel(file_path, index=False)
        else:
            with pd.ExcelWriter(file_path, engine="openpyxl") as writer:
                dataframe.to_excel(writer, index=False)
                sheet = writer.sheets["Sheet1"]
                for position, target in date_formats.items():
                    for (cell,) in sheet.iter_rows(min_col=position, max_col=position, min_row=2):
                        if isinstance(cell.value, (date, datetime)):
                            cell.number_format = EXCEL_DATE_PATTERNS[target]
                for position in decimal_positions:
                    for (cell,) in sheet.iter_rows(min_col=position, max_col=position, min_row=2):
                        if type(cell.value) in (int, float) and cell.value % 1 == 0:
                            cell.number_format = "0.0"

    else:
        raise ValueError(
            "Saving this file format is not supported. Use CSV or XLSX."
        )
    excluded = dataframe.attrs.get("excluded_columns")
    if excluded:
        Path(f"{file_path}.exclusions.json").write_text(json.dumps(excluded), encoding="utf-8")

# الحصول على أسماء الأعمدة الموجودة في Dataset
def get_available_column_names(dataframe):

    return [
        f"{column} (column {position + 1})"
        for position, column in enumerate(dataframe.columns)
    ]

# اكتشاف الأعمدة التي اختارها المستخدم لكنها غير موجودة في Dataset
def find_invalid_selected_columns(dataframe, selected_columns):

    available_columns = set(dataframe.columns)

    return [
        column
        for column in selected_columns
        if column not in available_columns
    ]

# التحقق من صحة الأعمدة التي اختارها المستخدم
def validate_selected_columns(
    dataframe,
    selected_columns
):

    invalid_columns = find_invalid_selected_columns(
        dataframe,
        selected_columns
    )
    blocked_columns = analysis_blocked_columns(dataframe, selected_columns)

    return {
        "is_valid": not invalid_columns and not blocked_columns,
        "invalid_columns": invalid_columns + blocked_columns,
        "blocked_columns": blocked_columns,
    }


def analysis_blocked_columns(dataframe, selected_columns=None):
    excluded = dataframe.attrs.get("excluded_columns", ())
    return [
        column for position, column in enumerate(dataframe.columns)
        if (selected_columns is None or column in selected_columns)
        and (column in excluded or (
            has_labelled_measurements(dataframe.iloc[:, position])
            and infer_column_data_type(dataframe.iloc[:, position], column_name=column) == "numeric"
        ))
    ]
