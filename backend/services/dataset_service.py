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

        dataframe = pd.read_csv(file_path, dtype=str_dtypes if str_dtypes else None)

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

        dataframe = pd.read_excel(file_path)
        for position, col in enumerate(dataframe.columns):
            if is_identifier_column(dataframe.iloc[:, position], col):
                col_data = dataframe.iloc[:, position]
                dataframe.iloc[:, position] = col_data.apply(
                    lambda v: None if (pd.isna(v) or v is None) else str(v).strip()
                )
        return dataframe

    return None

# قراءة Dataset المحفوظ مع الاحتفاظ بأسماء الأعمدة المكررة وتخزين المعرفات كنصوص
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
        dataframe = pd.read_csv(file_path, dtype=str_dtypes if str_dtypes else None)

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

        return dataframe

    elif file_path.lower().endswith((".xlsx", ".xls")):
        dataframe = pd.read_excel(file_path)
        for position, col in enumerate(dataframe.columns):
            if is_identifier_column(dataframe.iloc[:, position], col):
                col_data = dataframe.iloc[:, position]
                dataframe.iloc[:, position] = col_data.apply(
                    lambda v: None if (pd.isna(v) or v is None) else str(v).strip()
                )
        return dataframe

    return None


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
        dup_df = dataframe.iloc[dup_indices]
        for position, row_values in zip(dup_indices, dup_df.values.tolist()):
            duplicate_rows.append({
                "row": int(position + 1),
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
def get_missing_values_by_column(dataframe):
    """
    حساب القيم المفقودة في كل عمود بشكل مستقل مع دعم الأعمدة المكررة والتحقق من MISSING_VALUES.
    """
    missing_columns = {}

    # فحص الأعمدة حسب مواقعها لدعم الأسماء المكررة
    for position, column in enumerate(dataframe.columns):
        column_data = dataframe.iloc[:, position]
        missing_count = sum(1 for val in column_data if is_missing_value(val))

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
def remove_duplicate_rows(dataframe, duplicate_row_indices=None):
    """
    حذف الصفوف المكررة من Dataset:
    - إما بحذف الصفوف ذات الأرقام المحددة من المستخدم (1-based row numbers)
    - أو حذف الصفوف المكررة تماماً مع الإبقاء على أول ظهور (drop_duplicates)
    """
    if duplicate_row_indices and len(duplicate_row_indices) > 0:
        clean_indices = []
        for idx in duplicate_row_indices:
            try:
                clean_indices.append(int(idx))
            except (ValueError, TypeError):
                pass
        indices_to_drop = [idx - 1 for idx in clean_indices if 1 <= idx <= len(dataframe)]
        if indices_to_drop:
            return dataframe.drop(index=indices_to_drop).reset_index(drop=True)
    return dataframe.drop_duplicates(keep="first").reset_index(drop=True)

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
def detect_missing_values(dataframe):
    """
    اكتشاف القيم المفقودة، بما في ذلك الأعمدة التي تتكرر أسماؤها وجميع مؤشرات MISSING_VALUES.
    """
    missing_by_column = get_missing_values_by_column(dataframe)
    total_missing = sum(missing_by_column.values())

    return {
        "total": int(total_missing),
        "columns": missing_by_column
    }


# دالة حساب النسبة للقيم المفتودة 

# Calculate the percentage of missing values in each column
def calculate_missing_percentage(dataframe):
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
VALID_BOOLEAN_STRINGS = {"true", "false"}

def is_valid_boolean_value(value):
    """
    التحقق مما إذا كانت القيمة تمثل قيمة منطقية صالحة (Boolean):
    - نوع bool أو np.bool_
    - أو نص مطابق لـ "true" أو "false" بغض النظر عن حالة الأحرف والمسافات.
    ملاحظة: لا يشمل 0 و 1 أو yes و no.
    """
    if isinstance(value, (bool, np.bool_)):
        return True
    if isinstance(value, str):
        return value.strip().lower() in VALID_BOOLEAN_STRINGS
    return False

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

def is_boolean_column(column_data, threshold=90.0):
    """
    التحقق مما إذا كان العمود يمثل عمود Boolean وفقاً لخطوات الفحص:
    الخطوة 1: فحص نوع البيانات الأصلي (إذا كان bool مصنف مسبقاً).
    الخطوة 2 و 3: فحص القيم وحساب نسبة الثقة واستبعاد القيم المفقودة.
    """
    # الخطوة 1: التحقق من نوع البيانات الأصلي
    if pd.api.types.is_bool_dtype(column_data):
        return True

    # الخطوة 2 و 3: حساب نسبة الثقة
    confidence = calculate_boolean_confidence(column_data)
    return confidence >= threshold

def detect_boolean_columns(dataframe, threshold=90.0):
    """
    اكتشاف جميع أعمدة Boolean في الـ Dataset مع دعم الأسماء المكررة.
    """
    boolean_columns = []
    for position, column in enumerate(dataframe.columns):
        column_data = dataframe.iloc[:, position]
        if is_boolean_column(column_data, threshold=threshold):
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

def clean_numeric_str(val_str):
    """تنظيف النص الرقمي من رموز العملات والمسافات وفواصل الآلاف للاختبار"""
    s = val_str.strip()
    s = re.sub(r"^[\$€£¥₹\s]+|[\$€£¥₹\s]+$", "", s)
    s = re.sub(r"(?i)\s*(usd|eur|gbp|cad|aud)\b", "", s)
    s = re.sub(r"%$", "", s).strip()
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1].strip()
    if "," in s and "." in s:
        if s.rfind(",") < s.rfind("."):
            s = s.replace(",", "")
        else:
            s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        if re.search(r"^\d{1,3}(,\d{3})+$", s):
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    return s

def is_numeric_candidate_value(val):
    """التحقق مما إذا كانت القيمة تمثل رقماً أو صيغة رقمية (مع عملات أو فواصل أو سالبة أو كلمات رقمية)"""
    if val is None or pd.isna(val) or is_missing_value(val):
        return False
    if isinstance(val, (bool, np.bool_)):
        return False
    if isinstance(val, (int, float, np.integer, np.floating)):
        return True
    if isinstance(val, str):
        cleaned = clean_numeric_str(val)
        if not cleaned:
            return False
        try:
            float(cleaned)
            return True
        except ValueError:
            return word_to_number(val) is not None
    return False

def is_clean_numeric_format(val):
    """
    التحقق مما إذا كانت القيمة الرقمية مكتوبة بصيغة قياسية نظيفة (بدون رموز عملات أو فواصل آلاف أو أحرف).
    الأرقام السالبة والأرقام الكبيرة تعتبر صالحة ونظيفة طالما كانت بصيغة رقمية قياسية.
    """
    if isinstance(val, (int, float, np.integer, np.floating)):
        return True
    if isinstance(val, str):
        s = val.strip()
        if re.match(r"^-?\d+(\.\d+)?$", s):
            return True
    return False

def get_date_pattern(val_str):
    """استخراج النمط وتنسيق التاريخ للتحقق من عدم اتساق التنسيق"""
    s = str(val_str).strip()
    if re.match(r"^\d{4}-\d{1,2}-\d{1,2}", s):
        return "YYYY-MM-DD"
    if re.match(r"^\d{4}/\d{1,2}/\d{1,2}", s):
        return "YYYY/MM/DD"
    if re.match(r"^\d{1,2}/\d{1,2}/\d{4}", s):
        return "DD/MM/YYYY"
    if re.match(r"^\d{1,2}-\d{1,2}-\d{4}", s):
        return "DD-MM-YYYY"
    if re.match(r"^\d{4}\.\d{1,2}\.\d{1,2}", s):
        return "YYYY.MM.DD"
    if re.match(r"^\d{1,2}\.\d{1,2}\.\d{4}", s):
        return "DD.MM.YYYY"
    return "OTHER_DATE"

def parse_strict_date(val_str):
    """
    تحليل صارم للتاريخ للتحقق من صحته دون تبديل خاطئ بين اليوم والشهر:
    - التحقق من التواريخ بصيغة YYYY-MM-DD: يجب أن يكون الشهر بين 1 و 12 واليوم بين 1 و 31
    - التحقق من التواريخ بصيغة DD/MM/YYYY أو DD-MM-YYYY
    - أي تاريخ بقيم غير صالحة مثل 2026-14-01 يرجع None
    """
    s = str(val_str).strip()
    # الصيغ التي تبدأ بسنة مكونة من 4 أرقام
    m_year_first = re.match(r"^(\d{4})[-/.](0?[1-9]|1[0-2])[-/.](0?[1-9]|[12]\d|3[01])$", s)
    if m_year_first:
        y, m, d = int(m_year_first.group(1)), int(m_year_first.group(2)), int(m_year_first.group(3))
        try:
            return pd.Timestamp(year=y, month=m, day=d)
        except Exception:
            return None

    # الصيغ التي تبدأ بيوم أو شهر
    m_day_first = re.match(r"^(0?[1-9]|[12]\d|3[01])[-/.](0?[1-9]|[12]\d|3[01])[-/.](\d{4})$", s)
    if m_day_first:
        p1, p2, y = int(m_day_first.group(1)), int(m_day_first.group(2)), int(m_day_first.group(3))
        if p1 > 12 and 1 <= p2 <= 12:
            try:
                return pd.Timestamp(year=y, month=p2, day=p1)
            except Exception:
                return None
        if p2 > 12 and 1 <= p1 <= 12:
            try:
                return pd.Timestamp(year=y, month=p1, day=p2)
            except Exception:
                return None
        try:
            return pd.Timestamp(year=y, month=p2, day=p1)
        except Exception:
            return None

    return None

def is_date_candidate_value(val):
    """التحقق مما إذا كانت القيمة تمثل تاريخاً أو طابعاً زمنياً صالحاً وحقيقياً"""
    if val is None or pd.isna(val) or is_missing_value(val):
        return False
    if isinstance(val, (bool, np.bool_)):
        return False
    if isinstance(val, (pd.Timestamp, np.datetime64)):
        return True
    if isinstance(val, str):
        s = val.strip()
        if not s:
            return False
        if re.match(r"^-?\d+(\.\d+)?$", s):
            return False
        if re.search(r"[\-/.]", s) and re.search(r"\d", s):
            parsed = parse_strict_date(s)
            if parsed is not None and 1900 <= parsed.year <= 2100:
                return True
    return False

# التحقق من دلالة اسم العمود على كونه معرّف (Identifier)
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

    missing_mask = column_data.apply(is_missing_value)
    non_missing = column_data[~missing_mask]

    if non_missing.empty:
        return is_id_name and not is_financial

    analysis = check_identifier_values(non_missing)

    # إذا كان العمود يحتوي على كسور عشرية أو أرقام سالبة، يبقى Numeric أو Text
    if analysis["has_negatives"] or analysis["has_float_fractions"]:
        return False

    # إذا كان الاسم مالياً بوضوح ولم يكن اسم معرّف صريح، يبقى Numeric
    if is_financial and not is_id_name:
        return False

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

    if pd.api.types.is_bool_dtype(column_data):
        return "boolean"
    if pd.api.types.is_datetime64_any_dtype(column_data):
        return "datetime"

    missing_mask = column_data.apply(is_missing_value)
    non_missing_values = column_data[~missing_mask]

    if len(non_missing_values) < 2:
        if is_identifier_column(column_data, col_name):
            return "identifier"
        if pd.api.types.is_numeric_dtype(column_data) and not pd.api.types.is_bool_dtype(column_data):
            return "numeric"
        return "text"

    total = len(non_missing_values)

    # 1. فحص Boolean أولاً
    if is_boolean_column(column_data):
        return "boolean"

    # 2. فحص Datetime (نسبة ثقة >= 70%)
    date_count = sum(1 for val in non_missing_values if is_date_candidate_value(val))
    if date_count >= 2 and (date_count / total) >= 0.70:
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

def detect_column_format_errors(column_data, expected_type, column_name=None):
    """
    اكتشاف جميع أخطاء التنسيق وعدم اتساق التنسيق داخل العمود:
    - القيم المفقودة (MISSING_VALUES) لا تُحسب كأخطاء تنسيق أبداً.
    - الأرقام السالبة الصالحة والأرقام الكبيرة لا تُحسب كأخطاء تنسيق.
    - الأعمدة المعرفة (Identifier): تكتشف عدم اتساق أطوال الأرقام (مثل 12 رقماً مقابل 9 أرقام للهاتف) والقيم غير الرقمية.
    - الأعمدة الرقمية: تكتشف القيم غير الرقمية، رموز العملات، فواصل الآلاف غير القياسية، واختلافات الفواصل.
    - أعمدة التاريخ: تكتشف التواريخ غير الصالحة، عدم اتساق التنسيق، واختلاف الفواصل عن التنسيق الغالب.
    - أعمدة Boolean: تكتشف القيم غير المنطقية (مثل maybe).
    - الأعمدة النصية: تكتشف رموز الخطأ البرمجية والتالفة (#VALUE!).
    """
    missing_mask = column_data.apply(is_missing_value)
    non_missing_values = column_data[~missing_mask]

    if non_missing_values.empty:
        return 0

    invalid_count = 0

    if expected_type == "boolean":
        for val in non_missing_values:
            if not is_valid_boolean_value(val):
                invalid_count += 1

    elif expected_type == "datetime":
        patterns = {}
        valid_dates = []
        for val in non_missing_values:
            if is_date_candidate_value(val):
                pat = get_date_pattern(val)
                patterns[pat] = patterns.get(pat, 0) + 1
                valid_dates.append((val, pat))
            else:
                invalid_count += 1  # تاريخ غير صالح

        if patterns:
            dominant_pattern = max(patterns, key=patterns.get)
            for val, pat in valid_dates:
                if pat != dominant_pattern:
                    invalid_count += 1  # عدم اتساق في تنسيق التاريخ أو الفاصل

    elif expected_type == "identifier":
        for val in non_missing_values:
            if not is_valid_identifier_value(val, column_name=column_name):
                invalid_count += 1

    elif expected_type == "numeric":
        for val in non_missing_values:
            if not is_numeric_candidate_value(val):
                invalid_count += 1  # قيمة غير رقمية
            elif not is_clean_numeric_format(val):
                invalid_count += 1  # عدم اتساق التنسيق (عملات أو فواصل)

    elif expected_type == "text":
        for val in non_missing_values:
            if is_corrupted_token(val):
                invalid_count += 1

    return invalid_count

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
        for row_position, value in enumerate(column_data):

            if pd.isna(value) or str(value).strip() == "":
                continue

            converted_date = pd.to_datetime(
                value,
                errors="coerce",
                dayfirst=True
            )

            if pd.isna(converted_date):
                invalid_values.append({
                    "column": column_key,
                    "row": row_position + 1,
                    "value": str(value),
                    "reason": "Invalid date format or date value."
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

        original_date = pd.to_datetime(
            original_value,
            errors="coerce"
        )

        if not pd.isna(original_date):
            raise ValueError("The original date is already valid.")

        # التحقق من صحة التاريخ الجديد
        corrected_date = pd.to_datetime(
            new_value,
            errors="coerce"
        )

        if pd.isna(corrected_date):
            raise ValueError("The new date is invalid.")

        # حفظ التاريخ بالصيغة الموحدة
        cleaned_data.iloc[row - 1, position] = corrected_date.strftime("%Y-%m-%d")

    return cleaned_data

# توحيد تنسيق التواريخ في الأعمدة المحددة
def standardize_date_formats(dataframe, date_columns, format_decisions=None):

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

        target_fmt = format_decisions.get(column_key) or format_decisions.get(raw_name) or "iso"
        if isinstance(target_fmt, (list, tuple)) and len(target_fmt) > 0:
            target_fmt = target_fmt[0]

        date_pattern = "%Y-%m-%d"
        if target_fmt == "eu":
            date_pattern = "%d/%m/%Y"
        elif target_fmt == "us":
            date_pattern = "%m/%d/%Y"

        col_vals = standardized_data.iloc[:, position].tolist()
        new_vals = []
        changed = False

        for val in col_vals:
            if val is None or pd.isna(val) or str(val).strip() == "" or is_missing_value(val):
                new_vals.append(val)
                continue

            parsed_date = parse_strict_date(val)
            if parsed_date is not None:
                formatted = parsed_date.strftime(date_pattern)
                new_vals.append(formatted)
                if formatted != val:
                    changed = True
            else:
                new_vals.append(val)

        if changed:
            standardized_data.isetitem(position, new_vals)

    return standardized_data

# توحيد تنسيق الأعمدة الرقمية وتصحيح الأخطاء التنسيقية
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

        col_choices = format_decisions.get(col_key) or format_decisions.get(raw_name) or []
        if isinstance(col_choices, str):
            col_choices = [c.strip() for c in col_choices.replace("+", ",").split(",") if c.strip()]
        elif not isinstance(col_choices, (list, set, tuple)):
            col_choices = []

        should_convert_words = "convert_words" in col_choices
        should_clean_currency = "clean_currency" in col_choices or "currency" in col_choices
        target_integer = "integer" in col_choices
        target_decimal = "decimal" in col_choices

        # إذا لم يتم تمرير خيارات صريحة للعمود ولكنه محدد للتنظيف، يتم تفعيل التصحيحات التلقائية
        if not col_choices:
            should_convert_words = True
            should_clean_currency = True

        col_vals = cleaned.iloc[:, pos].tolist()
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
                cleaned_str = clean_numeric_str(cur_val)
                if cleaned_str is not None:
                    cur_val = cleaned_str

            # الخطوة 2: Standardization (التوحيد ثانياً)
            try:
                num = float(cur_val)
                if target_integer:
                    res_val = int(round(num))
                elif target_decimal:
                    res_val = round(num, 2)
                else:
                    if num.is_integer():
                        res_val = int(num)
                    else:
                        res_val = num
                new_vals.append(res_val)
                if res_val != val:
                    changed = True
            except (ValueError, TypeError):
                new_vals.append(cur_val)
                if cur_val != val:
                    changed = True

        if changed:
            cleaned.isetitem(pos, new_vals)

    return cleaned

# توحيد تنسيق الأعمدة المعرفة (Identifiers مثل أرقام الهواتف أو الهويات)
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
def recommend_missing_value_strategy(dataframe, column_categories=None, inferred_types=None):

    if column_categories is not None:
        if isinstance(column_categories, dict) and any(k in ("numerical", "categorical", "datetime", "boolean", "identifier") for k in column_categories):
            pass
        elif isinstance(column_categories, dict) and inferred_types is None:
            inferred_types = column_categories
            column_categories = None

    if column_categories is None:
        column_categories = classify_columns(dataframe, inferred_types=inferred_types)

    missing_values = detect_missing_values(dataframe)

    recommendations = {}

    for column, missing_count in missing_values["columns"].items():

        if missing_count == 0:
            continue

        # مقارنة اسم العمود المميز مباشرة (أعمدة المعرّفات: لا نقترح Mode أو Mean بل Custom Data تلقائياً)
        if column in column_categories.get("identifier", []):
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

    return recommendations

# تطبيق طرق معالجة القيم المفقودة حسب اختيارات المستخدم
def apply_missing_value_strategies(dataframe, strategies, custom_values=None):

    # التحقق من أن الاختيارات عبارة عن قاموس
    if not isinstance(strategies, dict):
        raise ValueError("Invalid strategies.")

    custom_values = custom_values or {}

    # توحيد القيم المفقودة أولاً
    cleaned_dataframe = normalize_missing_values(dataframe)

    # إنشاء أسماء الأعمدة مع أرقامها
    column_names = [
        f"{column} (column {position + 1})"
        for position, column in enumerate(cleaned_dataframe.columns)
    ]

    for column, strategy_config in strategies.items():

        # التحقق من وجود العمود
        if column not in column_names:
            raise ValueError(f"Invalid column: {column}")

        # استخراج موقع العمود
        column_position = column_names.index(column)

        # الحصول على بيانات العمود
        column_data = cleaned_dataframe.iloc[:, column_position]

        # 1. التمييز بين الاستراتيجية (strategy) والقيمة المخصصة (replacement value)
        if isinstance(strategy_config, dict):
            strategy = str(strategy_config.get("strategy", "")).lower().strip()
            custom_value = strategy_config.get("value", custom_values.get(column))
        elif isinstance(strategy_config, str):
            cfg_str = strategy_config.strip()
            if cfg_str.lower() in ["mean", "median", "mode", "leave_missing"]:
                strategy = cfg_str.lower()
                custom_value = custom_values.get(column)
            elif cfg_str.lower().startswith("constant:"):
                strategy = "constant"
                custom_value = cfg_str.split("constant:", 1)[1]
            elif cfg_str.lower().startswith("custom:"):
                strategy = "constant"
                custom_value = cfg_str.split("custom:", 1)[1]
            elif cfg_str.lower() in ["constant", "custom", "custom data"]:
                strategy = "constant"
                custom_value = custom_values.get(column)
            elif cfg_str.lower() == "":
                strategy = "constant"
                custom_value = None
            else:
                # إذا تم إرسال القيمة البديلة مباشرة كـ string (مثل "1234" أو "0000")
                strategy = "constant"
                custom_value = cfg_str
        else:
            strategy = "constant"
            custom_value = custom_values.get(column, strategy_config)

        # 2. تنفيذ الاستراتيجية
        if strategy == "leave_missing":
            continue

        elif strategy == "mean":

            # تحويل القيم لرقمية لحساب المتوسط، مع استبعاد القيم النصية المخالفة من الحساب دون حذفها من الجدول
            numeric_series = pd.to_numeric(column_data, errors="coerce")
            valid_numbers = numeric_series.dropna()

            if valid_numbers.empty:
                raise ValueError(
                    f"Mean strategy is not valid for column: {column}"
                )

            mean_val = float(valid_numbers.mean())
            if all(float(v).is_integer() for v in valid_numbers):
                fill_value = int(round(mean_val))
            else:
                fill_value = round(mean_val, 2)

        elif strategy == "median":

            numeric_series = pd.to_numeric(column_data, errors="coerce")
            valid_numbers = numeric_series.dropna()

            if valid_numbers.empty:
                raise ValueError(
                    f"Median strategy is not valid for column: {column}"
                )

            median_val = float(valid_numbers.median())
            if all(float(v).is_integer() for v in valid_numbers):
                fill_value = int(round(median_val))
            else:
                fill_value = round(median_val, 2)

        elif strategy == "mode":

            modes = column_data.mode(dropna=True)

            if modes.empty:
                continue

            fill_value = modes.iloc[0]

        elif strategy in ["constant", "custom", "value"]:

            if custom_value is None or str(custom_value).strip() == "":
                # إذا لم يكتب المستخدم قيمة، نترك العمود كما هو
                continue

            # استخراج اسم العمود بدون رقم العمود
            raw_column_name = re.sub(r"\s*\(column\s*\d+\)$", "", column).strip()
            is_id = is_identifier_column(column_data, column_name=raw_column_name)

            if is_id:
                # أعمدة المعرّفات (Identifier): الحفاظ التام على الأصفار في البداية كنصوص (مثل "0000" أو "001234567")
                fill_value = str(custom_value).strip()
                cleaned_dataframe.iloc[:, column_position] = (
                    cleaned_dataframe.iloc[:, column_position].astype(object).fillna(fill_value)
                )
                continue
            else:
                val_str = str(custom_value).strip()
                expected_type = infer_column_data_type(column_data, column_name=raw_column_name)
                # إذا كان العمود رقمياً وكانت القيمة رقماً صالحاً
                if expected_type == "numeric" and re.match(r"^-?\d+(\.\d+)?$", val_str):
                    fill_value = float(val_str) if "." in val_str else int(val_str)
                else:
                    fill_value = val_str

        else:
            raise ValueError(f"Unsupported strategy: {strategy}")

        # تعبئة القيم المفقودة
        cleaned_dataframe.iloc[:, column_position] = (
            cleaned_dataframe.iloc[:, column_position].fillna(fill_value)
        )

    return cleaned_dataframe

# Detect cells containing invalid data formats
def detect_invalid_column_formats(dataframe, inferred_types=None):

    invalid_by_column = {}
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

        invalid_count = detect_column_format_errors(column_data, expected_type, column_name=column)
        if invalid_count > 0:
            invalid_by_column[column_key] = int(invalid_count)

    total_invalid = sum(invalid_by_column.values())

    return {
        "total": int(total_invalid),
        "columns": invalid_by_column,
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
def get_dataset_for_user(dataset_id, user_id):
    return Dataset.query.filter_by(
        id=dataset_id,
        user_id=user_id
    ).first()

# حفظ البيانات بعد تنظيفها
def save_cleaned_dataset(dataframe, file_path):

    # حفظ ملفات CSV
    if file_path.lower().endswith(".csv"):
        dataframe.to_csv(file_path, index=False)

    # حفظ ملفات Excel بصيغة XLSX
    elif file_path.lower().endswith(".xlsx"):
        dataframe.to_excel(file_path, index=False)

    else:
        raise ValueError(
            "Saving this file format is not supported. Use CSV or XLSX."
        )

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

    return {
        "is_valid": len(invalid_columns) == 0,
        "invalid_columns": invalid_columns
    }