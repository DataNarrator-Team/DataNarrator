from flask import Blueprint, current_app, request, jsonify, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
import os
import sys
import uuid
import time
from hashlib import sha256
from collections import OrderedDict
from threading import Lock
from datetime import date
from pathlib import Path

from models.dataset import Dataset
from models.project import Project
from database.database import db

from services.dataset_service import (
    read_dataset,
    validate_file_format,
    validate_data_format,
    detect_duplicate_columns,
    analyze_duplicate_columns,
    detect_duplicate_rows,
    find_invalid_columns,
    get_column_names,
    detect_missing_values,
    calculate_missing_percentage,
    is_missing_value,
    infer_dataset_column_types,
    get_column_data_types,
    detect_invalid_column_formats,
    detect_numeric_range_violations,
    apply_numeric_range_corrections,
    detect_invalid_dates,
    apply_date_corrections,
    standardize_date_formats,
    allowed_date_output_formats,
    DATE_OUTPUT_PATTERNS,
    standardize_boolean_formats,
    column_missing_mask,
    standardize_numeric_formats,
    CleaningValidationError,
    standardize_identifier_formats,
    remove_duplicate_rows,
    detect_invalid_emails,
    classify_columns,
    recommend_missing_value_strategy,
    apply_missing_value_strategies,
    has_labelled_measurements,
    can_remove_currency,
    find_word_number_samples,
    save_uploaded_file,
    get_dataset_for_user,
    read_saved_dataset,
    remove_dataset_file,
    save_cleaned_dataset,
    validate_selected_columns
)

from services.ai_service import (
    get_dataset_context,
    build_column_recommendation_prompt,
    get_validated_ai_column_recommendation,
    generate_ai_quick_examples,
    get_analysis_eligibility,
)

dataset_bp = Blueprint("dataset", __name__)
inspection_cache = OrderedDict()
inspection_cache_lock = Lock()


def inspection_cache_key(file_path):
    stat = os.stat(file_path)
    return file_path, stat.st_size, stat.st_mtime_ns


def remember_inspection(file_path, report):
    try:
        key = inspection_cache_key(file_path)
    except OSError:
        return
    with inspection_cache_lock:
        inspection_cache[key] = report
        inspection_cache.move_to_end(key)
        if len(inspection_cache) > 8:
            inspection_cache.popitem(last=False)


def saved_inspection(file_path):
    try:
        key = inspection_cache_key(file_path)
    except OSError:
        return None
    with inspection_cache_lock:
        report = inspection_cache.get(key)
        if report is not None:
            inspection_cache.move_to_end(key)
        return report


def remove_replaced_dataset(file_path):
    saved_reference = db.exists().where(Project.dataset_path == file_path)
    if db.session.query(saved_reference).scalar() is not True:
        os.remove(file_path)
        Path(f"{file_path}.exclusions.json").unlink(missing_ok=True)


def inspection_analysis_roles(report):
    if report is None:
        return None
    categories = report["column_categories"]
    numeric = set(categories["numerical"])
    dates = set(categories["datetime"])
    roles = {}
    for position, column in enumerate(report["column_names"], start=1):
        key = f"{column} (column {position})"
        role = "numeric" if key in numeric else "datetime" if key in dates else "category"
        roles.setdefault(column, role)
    return roles


def validate_columns_from_inspection(report, selected_columns):
    invalid = [
        column for column in selected_columns
        if not isinstance(column, str)
        or column not in report["column_names"] or column in report["analysis_blocked_columns"]
        or column in report.get("excluded_columns", ())
    ]
    return {"is_valid": not invalid, "invalid_columns": invalid}


def dataset_revision(file_path):
    return sha256(os.path.basename(file_path).encode()).hexdigest()


def selected_duplicate_rows(dataframe, rows, revision, file_path):
    if not isinstance(rows, list):
        raise CleaningValidationError("Duplicate rows must be a list of row numbers.")
    if (rows or revision is not None) and revision != dataset_revision(file_path):
        raise CleaningValidationError("The dataset has changed. Refresh the quality report before applying cleaning.")
    return remove_duplicate_rows(dataframe, rows) if rows else dataframe


# فحص جودة بيانات الـ DataFrame وإرجاع تقرير الفحص
def inspect_dataset_dataframe(dataframe, timing_details=None):
    if timing_details is None:
        timing_details = {}

    t0 = time.perf_counter()
    # التحقق من الأعمدة المكررة
    duplicate_columns = detect_duplicate_columns(dataframe)
    duplicate_analysis = analyze_duplicate_columns(dataframe)
    timing_details["duplicate_columns_check"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    # التحقق من الصفوف المكررة (لحساب ملخص الجودة الأولي فوراً دون انتظار المعاينة)
    duplicate_rows_result = detect_duplicate_rows(dataframe)
    timing_details["duplicate_rows_eval"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    # التحقق من أسماء الأعمدة غير الصالحة
    invalid_columns = find_invalid_columns(dataframe)
    timing_details["invalid_column_names_check"] = time.perf_counter() - t0

    # تجميع جميع مشاكل الـ Dataset
    validation_issues = {}

    if duplicate_columns:
        validation_issues["duplicate_columns"] = duplicate_columns

    if invalid_columns:
        validation_issues["invalid_columns"] = invalid_columns

    t0 = time.perf_counter()
    # التحقق من صحة تنسيق البيانات
    if not validate_data_format(dataframe):
        timing_details["validate_data_format"] = time.perf_counter() - t0
        return None, validation_issues
    timing_details["validate_data_format"] = time.perf_counter() - t0

    column_names = get_column_names(dataframe)

    inferred_types = infer_dataset_column_types(dataframe)
    missing_values_result = detect_missing_values(dataframe, inferred_types)
    missing_values = missing_values_result["total"]
    missing_values_by_column = missing_values_result["columns"]
    missing_percentage_result = calculate_missing_percentage(dataframe, missing_values_result)
    invalid_formats = detect_invalid_column_formats(dataframe, inferred_types=inferred_types)
    date_options = {}
    date_missing_rows = {}
    issue_percentages = {}
    for position, column in enumerate(dataframe.columns):
        key = f"{column} (column {position + 1})"
        format_rows = invalid_formats["issue_rows"].get(key, {})
        affected = missing_values_by_column.get(key, 0) + len(format_rows)
        # Format detection skips missing markers. Invalid dates can also be counted as missing.
        if inferred_types[key] == "datetime":
            values = dataframe.iloc[:, position]
            if key in missing_values_by_column:
                values = values.reset_index(drop=True)
                invalid_dates = column_missing_mask(values, "datetime") & ~values.map(is_missing_value)
                date_missing_rows[key] = [int(row) + 1 for row in values.index[invalid_dates]]
                affected -= sum(row in format_rows for row in date_missing_rows[key])
            if format_rows:
                date_options[key] = allowed_date_output_formats(values, dataframe.attrs.get("excel_dates", False))
        issue_percentages[key] = affected * 100 / len(dataframe)

    if missing_values > 0:
        validation_issues["missing_values"] = {
            "total": missing_values,
            "columns": missing_values_by_column
        }

    # إضافة Invalid Format إلى مشاكل الـ Dataset
    if invalid_formats["total"] > 0:
        validation_issues["invalid_formats"] = invalid_formats

    t0 = time.perf_counter()
    # calling for get columns data 
    data_types = get_column_data_types(dataframe, inferred_types=inferred_types)
    timing_details["get_column_data_types"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    # تصنيف الأعمدة وانواعها 
    column_categories = classify_columns(dataframe, inferred_types=inferred_types)
    timing_details["classify_columns"] = time.perf_counter() - t0

    t0 = time.perf_counter()
    # اقتراح طرق معالجة القيم المفقودة
    missing_value_recommendations = recommend_missing_value_strategy(
        dataframe,
        column_categories=column_categories,
        inferred_types=inferred_types,
        missing_values=missing_values_result,
    )
    timing_details["recommend_missing_value_strategy"] = time.perf_counter() - t0

    blocked_columns = [
        column for position, column in enumerate(dataframe.columns)
        if inferred_types[f"{column} (column {position + 1})"] == "numeric"
        and has_labelled_measurements(dataframe.iloc[:, position])
    ]
    report = {
        "message": "Dataset read successfully",
        "rows": len(dataframe),
        "columns": len(dataframe.columns),
        "column_names": column_names,
        "missing_values": missing_values,
        "missing_values_by_column": missing_values_by_column,
        "missing_percentage": missing_percentage_result,
        "issue_percentages": issue_percentages,
        "invalid_formats": invalid_formats,
        "date_output_formats": date_options,
        "date_missing_rows": date_missing_rows,
        "validation_issues": validation_issues,
        "has_issues": bool(validation_issues or duplicate_rows_result["total"]),
        "analysis_blocked_columns": blocked_columns,
        "excluded_columns": dataframe.attrs.get("excluded_columns", []),
        "safe_currency_columns": [
            column for position, column in enumerate(dataframe.columns)
            if column in blocked_columns and can_remove_currency(dataframe.iloc[:, position])
        ],
        "word_number_columns": find_word_number_samples(dataframe, inferred_types),
        "duplicate_analysis": duplicate_analysis,
        "duplicate_rows": duplicate_rows_result,
        "data_types": data_types,
        "column_categories": column_categories,
        "missing_value_recommendations": missing_value_recommendations
    }
    return report, validation_issues


# اختبار قراءة ملف CSV (للتوافقية العكسية)
@dataset_bp.route("/dataset/test-upload", methods=["POST"])
def test_upload_dataset():
    
    # التحقق من وجود الملف
    if "file" not in request.files:
        return {
            "error": "No file was uploaded."
        }, 400

    uploaded_file = request.files["file"]

    # التحقق من صيغة الملف
    if not validate_file_format(uploaded_file):
        return {
            "error": "Unsupported file format. Please upload a CSV or XLSX file."
        }, 400

    # قراءة الـ DataFrame
    dataframe = read_dataset(uploaded_file)

    # التحقق من إمكانية قراءة Dataset
    if dataframe is None:
        return {
            "error": "Could not read dataset."
        }, 400

    report, validation_issues = inspect_dataset_dataframe(dataframe)
    if report is None:
        return {
            "error": "Invalid data format. Please upload a valid tabular dataset."
        }, 400

    return report, 200



# رفع Dataset وحفظه وفحصه داخل مجلد التخزين في طلب واحد
@dataset_bp.route("/dataset/upload", methods=["POST"])
@jwt_required()
def upload_dataset():

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # التحقق من وجود الملف
    if "file" not in request.files:
        return {
            "error": "No file was uploaded."
        }, 400

    uploaded_file = request.files["file"]

    # التحقق من صيغة الملف
    if not validate_file_format(uploaded_file):
        return {
            "error": "Unsupported file format. Please upload a CSV or XLSX file."
        }, 400

    # تحديد مجلد تخزين الملفات
    upload_folder = os.path.join(
        os.getcwd(),
        "uploads"
    )

    # حفظ الملف داخل مجلد التخزين
    file_path = save_uploaded_file(
        uploaded_file,
        upload_folder
    )

    # قراءة الملف المحفوظ مرة واحدة وإعادة استخدام نفس الـ DataFrame للفحص والحفظ
    dataframe = read_saved_dataset(file_path)
    if dataframe is None:
        if os.path.exists(file_path):
            os.remove(file_path)
        return {
            "error": "Could not read dataset."
        }, 400

    report, validation_issues = inspect_dataset_dataframe(dataframe)
    if report is None:
        if os.path.exists(file_path):
            os.remove(file_path)
        return {
            "error": "Invalid data format. Please upload a valid tabular dataset."
        }, 400

    # إنشاء سجل Dataset في قاعدة البيانات
    new_dataset = Dataset(
        user_id=user_id,
        file_name=uploaded_file.filename,
        file_path=file_path
    )

    # حفظ سجل Dataset
    db.session.add(new_dataset)
    db.session.commit()

    report["dataset_revision"] = dataset_revision(file_path)
    remember_inspection(file_path, report)
    return {
        **report,
        "message": "Dataset uploaded successfully",
        "user_id": user_id,
        "dataset_id": new_dataset.id,
        "file_name": uploaded_file.filename,
        "file_path": file_path
    }, 201

# فحص القيم الرقمية المخالفة
@dataset_bp.route(
    "/dataset/<int:dataset_id>/validate-numeric-range",
    methods=["POST"]
)
@jwt_required()
def validate_numeric_range(dataset_id):

    dataset = get_dataset_for_user(
        dataset_id,
        get_jwt_identity()
    )

    if not dataset:
        return {"error": "Dataset not found."}, 404

    try:
        dataframe = read_saved_dataset(dataset.file_path)

        if dataframe is None:
            return {"error": "Unable to read dataset."}, 400

        data = request.get_json() or {}
        rules = data.get("rules", {})

        invalid_values = detect_numeric_range_violations(
            dataframe,
            rules
        )

        return {
            "dataset_id": dataset_id,
            "validation": invalid_values
        }, 200

    except Exception as error:
        return {"error": str(error)}, 500

# فحص التواريخ غير الصحيحة
@dataset_bp.route(
    "/dataset/<int:dataset_id>/validate-dates",
    methods=["POST"]
)
@jwt_required()
def validate_dates(dataset_id):

    dataset = get_dataset_for_user(
        dataset_id,
        get_jwt_identity()
    )

    if not dataset:
        return {"error": "Dataset not found."}, 404

    try:
        dataframe = read_saved_dataset(dataset.file_path)

        if dataframe is None:
            return {"error": "Unable to read dataset."}, 400

        data = request.get_json() or {}
        date_columns = data.get("date_columns", [])

        invalid_dates = detect_invalid_dates(
            dataframe,
            date_columns
        )

        return {
            "dataset_id": dataset_id,
            "validation": invalid_dates
        }, 200

    except Exception as error:
        return {"error": str(error)}, 500

# فحص عناوين البريد الإلكتروني غير الصحيحة
@dataset_bp.route(
    "/dataset/<int:dataset_id>/validate-emails",
    methods=["POST"]
)
@jwt_required()
def validate_emails(dataset_id):

    dataset = get_dataset_for_user(
        dataset_id,
        get_jwt_identity()
    )

    if not dataset:
        return {"error": "Dataset not found."}, 404

    try:
        dataframe = read_saved_dataset(dataset.file_path)

        if dataframe is None:
            return {"error": "Unable to read dataset."}, 400

        data = request.get_json() or {}
        email_columns = data.get("email_columns", [])

        invalid_emails = detect_invalid_emails(
            dataframe,
            email_columns
        )

        return {
            "dataset_id": dataset_id,
            "validation": invalid_emails
        }, 200

    except Exception as error:
        return {"error": str(error)}, 500

# تعديل التواريخ المخالفة وحفظ البيانات
@dataset_bp.route(
    "/dataset/<int:dataset_id>/correct-dates",
    methods=["POST"]
)
@jwt_required()
def correct_dates(dataset_id):

    dataset = get_dataset_for_user(
        dataset_id,
        get_jwt_identity()
    )

    if not dataset:
        return {"error": "Dataset not found."}, 404

    new_file_path = None

    try:
        dataframe = read_saved_dataset(dataset.file_path)

        if dataframe is None:
            return {"error": "Unable to read dataset."}, 400

        data = request.get_json() or {}

        date_columns = data.get("date_columns", [])
        corrections = data.get("corrections", [])

        # تطبيق تعديلات المستخدم
        cleaned_data = apply_date_corrections(
            dataframe,
            date_columns,
            corrections
        )

        # حفظ البيانات المعدلة في ملف جديد
        file_extension = os.path.splitext(dataset.file_path)[1]

        new_file_path = os.path.join(
            os.path.dirname(dataset.file_path),
            f"{uuid.uuid4()}{file_extension}"
        )

        save_cleaned_dataset(cleaned_data, new_file_path)

        # تحديث مسار الملف في قاعدة البيانات
        old_file_path = dataset.file_path
        dataset.file_path = new_file_path

        db.session.commit()

        # حذف الملف القديم بعد نجاح الحفظ
        if os.path.exists(old_file_path):
            remove_replaced_dataset(old_file_path)

        return {
            "dataset_id": dataset_id,
            "message": "Date corrections saved successfully."
        }, 200

    except Exception as error:
        db.session.rollback()

        if new_file_path and os.path.exists(new_file_path):
            os.remove(new_file_path)

        return {"error": str(error)}, 500
# توحيد تنسيقات التواريخ وحفظ البيانات
@dataset_bp.route(
    "/dataset/<int:dataset_id>/standardize-dates",
    methods=["POST"]
)
@jwt_required()
def standardize_dates(dataset_id):

    dataset = get_dataset_for_user(
        dataset_id,
        get_jwt_identity()
    )

    if not dataset:
        return {"error": "Dataset not found."}, 404

    new_file_path = None

    try:
        dataframe = read_saved_dataset(dataset.file_path)

        if dataframe is None:
            return {"error": "Unable to read dataset."}, 400

        data = request.get_json() or {}
        date_columns = data.get("date_columns", [])

        if not date_columns:
            return {"error": "No date columns selected."}, 400

        # توحيد تنسيقات التواريخ
        standardized_data = standardize_date_formats(
            dataframe,
            date_columns,
            {column: "iso" for column in date_columns},
        )

        # حفظ البيانات الموحدة في ملف جديد
        file_extension = os.path.splitext(dataset.file_path)[1]

        new_file_path = os.path.join(
            os.path.dirname(dataset.file_path),
            f"{uuid.uuid4()}{file_extension}"
        )

        save_cleaned_dataset(standardized_data, new_file_path)

        # تحديث مسار الملف في قاعدة البيانات
        old_file_path = dataset.file_path
        dataset.file_path = new_file_path

        db.session.commit()

        # حذف الملف القديم بعد نجاح الحفظ
        if os.path.exists(old_file_path):
            remove_replaced_dataset(old_file_path)

        return {
            "dataset_id": dataset_id,
            "message": "Date formats standardized successfully."
        }, 200

    except Exception as error:
        db.session.rollback()

        if new_file_path and os.path.exists(new_file_path):
            os.remove(new_file_path)

        return {"error": str(error)}, 500

# توحيد تنسيقات التواريخ والأرقام والكلمات الرقمية وحفظ البيانات
@dataset_bp.route(
    "/dataset/<int:dataset_id>/standardize-formats",
    methods=["POST"]
)
@jwt_required()
def standardize_formats(dataset_id):

    user_id = int(get_jwt_identity())
    dataset = get_dataset_for_user(dataset_id, user_id)

    if not dataset:
        return {"error": "Dataset not found."}, 404

    new_file_path = None

    try:
        dataframe = read_saved_dataset(dataset.file_path)

        if dataframe is None:
            return {"error": "Unable to read dataset."}, 400

        data = request.get_json() or {}
        date_columns = data.get("date_columns", [])
        numeric_columns = data.get("numeric_columns", [])
        identifier_columns = data.get("identifier_columns", [])
        format_decisions = data.get("format_decisions", {})

        cleaned_data = dataframe.copy()

        # 1. توحيد تنسيقات التواريخ
        if date_columns:
            cleaned_data = standardize_date_formats(cleaned_data, date_columns, format_decisions)

        # 2. توحيد تنسيقات الأرقام وتحويل الكلمات الرقمية (مثل twenty-eight إلى 28)
        if numeric_columns:
            cleaned_data = standardize_numeric_formats(
                cleaned_data, numeric_columns, format_decisions
            )

        # 3. توحيد تنسيقات الأعمدة المعرفة (Identifiers مثل أرقام الهواتف أو الهويات)
        if identifier_columns:
            cleaned_data = standardize_identifier_formats(cleaned_data, identifier_columns, format_decisions)

        # حفظ البيانات في ملف جديد
        file_extension = os.path.splitext(dataset.file_path)[1]
        new_file_path = os.path.join(
            os.path.dirname(dataset.file_path),
            f"{uuid.uuid4()}{file_extension}"
        )

        save_cleaned_dataset(cleaned_data, new_file_path, numeric_columns, format_decisions)

        # تحديث مسار الملف في قاعدة البيانات
        old_file_path = dataset.file_path
        dataset.file_path = new_file_path
        db.session.commit()

        if os.path.exists(old_file_path):
            remove_replaced_dataset(old_file_path)

        return {
            "dataset_id": dataset_id,
            "message": "Formats standardized successfully."
        }, 200

    except CleaningValidationError as error:
        return {"error": str(error)}, 400
    except Exception as error:
        db.session.rollback()

        if new_file_path and os.path.exists(new_file_path):
            os.remove(new_file_path)

        return {"error": str(error)}, 500

# تعديل القيم الرقمية المخالفة وحفظ البيانات
@dataset_bp.route(
    "/dataset/<int:dataset_id>/correct-numeric-range",
    methods=["POST"]
)
@jwt_required()
def correct_numeric_range(dataset_id):

    dataset = get_dataset_for_user(
        dataset_id,
        get_jwt_identity()
    )

    if not dataset:
        return {"error": "Dataset not found."}, 404

    new_file_path = None

    try:
        dataframe = read_saved_dataset(dataset.file_path)

        if dataframe is None:
            return {"error": "Unable to read dataset."}, 400

        data = request.get_json() or {}

        rules = data.get("rules", {})
        corrections = data.get("corrections", [])

        # تطبيق التعديلات التي اختارها المستخدم
        cleaned_data = apply_numeric_range_corrections(
            dataframe,
            rules,
            corrections
        )

        # حفظ النسخة المعدلة في ملف جديد
        file_extension = os.path.splitext(dataset.file_path)[1]

        new_file_path = os.path.join(
            os.path.dirname(dataset.file_path),
            f"{uuid.uuid4()}{file_extension}"
        )

        save_cleaned_dataset(cleaned_data, new_file_path)

        # تحديث مسار الملف في قاعدة البيانات
        old_file_path = dataset.file_path
        dataset.file_path = new_file_path

        db.session.commit()

        # حذف الملف القديم بعد نجاح الحفظ
        if os.path.exists(old_file_path):
            remove_replaced_dataset(old_file_path)

        return {
            "dataset_id": dataset_id,
            "message": "Numeric corrections saved successfully."
        }, 200

    except Exception as error:
        db.session.rollback()

        if new_file_path and os.path.exists(new_file_path):
            os.remove(new_file_path)

        return {"error": str(error)}, 500


# معالجة القيم المفقودة حسب اختيار المستخدم
@dataset_bp.route(
    "/dataset/<int:dataset_id>/clean-missing",
    methods=["POST"]
)
@jwt_required()
def clean_missing_values(dataset_id):

    user_id = int(get_jwt_identity())

    dataset = get_dataset_for_user(dataset_id, user_id)

    if dataset is None:
        return {"error": "Dataset not found."}, 404

    request_data = request.get_json()

    if request_data is None:
        return {"error": "Request body must be JSON."}, 400

    strategies = request_data.get("strategies")
    custom_values = request_data.get("custom_values", {})

    if not isinstance(strategies, dict):
        return {"error": "strategies must be an object."}, 400

    dataframe = read_saved_dataset(dataset.file_path)

    if dataframe is None:
        return {"error": "Could not read dataset."}, 400

    new_file_path = None

    try:
        # تطبيق استراتيجيات معالجة القيم المفقودة
        cleaned_dataframe = apply_missing_value_strategies(
            dataframe,
            strategies,
            custom_values=custom_values
        )

        # الحصول على مسار الملف القديم وامتداده
        old_file_path = dataset.file_path
        file_extension = os.path.splitext(old_file_path)[1]

        # إنشاء مسار جديد للملف المنظف
        new_file_path = os.path.join(
            os.path.dirname(old_file_path),
            f"{uuid.uuid4()}{file_extension}"
        )

        # حفظ النسخة المنظفة أولاً
        save_cleaned_dataset(cleaned_dataframe, new_file_path)

        # تحديث مسار الملف في قاعدة البيانات
        dataset.file_path = new_file_path
        db.session.commit()

    except ValueError as error:
        db.session.rollback()

        if new_file_path and os.path.exists(new_file_path):
            os.remove(new_file_path)

        return {"error": str(error)}, 400

    except Exception:
        db.session.rollback()

        if new_file_path and os.path.exists(new_file_path):
            os.remove(new_file_path)

        return {"error": "Could not save cleaned dataset."}, 500

    # حذف الملف القديم بعد نجاح الحفظ وتحديث قاعدة البيانات
    try:
        if os.path.exists(old_file_path):
            remove_replaced_dataset(old_file_path)
    except OSError:
        pass

    return {
        "message": "Dataset cleaned and saved successfully.",
        "dataset_id": dataset.id,
        "rows": len(cleaned_dataframe),
        "columns": len(cleaned_dataframe.columns)
    }, 200

# عرض أعمدة Dataset المحفوظ
@dataset_bp.route("/dataset/<int:dataset_id>/columns", methods=["GET"])
@jwt_required()
def get_dataset_columns(dataset_id):

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # البحث عن Dataset الخاص بالمستخدم
    dataset = get_dataset_for_user(
        dataset_id,
        user_id
    )

    # التحقق من وجود Dataset
    if dataset is None:
        return {
            "error": "Dataset not found."
        }, 404

    # قراءة Dataset من الملف المحفوظ
    dataframe = read_saved_dataset(
        dataset.file_path
    )

    # التحقق من إمكانية قراءة الملف
    if dataframe is None:
        return {
            "error": "Could not read dataset."
        }, 400

    # الحصول على أسماء الأعمدة
    column_names = get_column_names(
        dataframe
    )

    return {
        "dataset_id": dataset.id,
        "column_names": column_names
    }, 200

# عرض بيانات Dataset المحفوظة للمراجعة
@dataset_bp.post("/dataset/<int:dataset_id>/download")
@jwt_required()
def download_saved_dataset(dataset_id):
    dataset = get_dataset_for_user(dataset_id, int(get_jwt_identity()))
    if not dataset or not os.path.isfile(dataset.file_path):
        return {"error": "Saved dataset not found."}, 404
    name = os.path.splitext(os.path.basename(dataset.file_name))[0]
    extension = os.path.splitext(dataset.file_path)[1]
    return send_file(dataset.file_path, as_attachment=True, download_name=f"{name}-cleaned{extension}")


@dataset_bp.route(
    "/dataset/<int:dataset_id>/preview",
    methods=["GET"]
)
@jwt_required()
def preview_dataset(dataset_id):
    t_prev_start = time.perf_counter()

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # البحث عن Dataset الخاص بالمستخدم
    dataset = get_dataset_for_user(
        dataset_id,
        user_id
    )

    # التحقق من وجود Dataset
    if dataset is None:
        return {
            "error": "Dataset not found."
        }, 404

    # قراءة البيانات من الملف المحفوظ
    t_read_start = time.perf_counter()
    file_path = dataset.file_path
    dataframe = read_saved_dataset(file_path)
    t_read = time.perf_counter() - t_read_start

    # التحقق من إمكانية قراءة الملف
    if dataframe is None:
        return {
            "error": "Could not read dataset."
        }, 400

    # اكتشاف الصفوف المكررة
    t_dup_start = time.perf_counter()
    report = saved_inspection(file_path)
    duplicate_rows = report["duplicate_rows"] if report else detect_duplicate_rows(dataframe)
    t_dup = time.perf_counter() - t_dup_start

    # حساب القيم المفقودة بعد التنظيف
    t_miss_start = time.perf_counter()
    missing_values = (
        {"total": report["missing_values"], "columns": report["missing_values_by_column"]}
        if report else detect_missing_values(dataframe)
    )
    invalid_formats = report["invalid_formats"] if report else detect_invalid_column_formats(dataframe)
    t_miss = time.perf_counter() - t_miss_start

    # تحويل القيم المفقودة إلى None لتكون صالحة في JSON
    t_dict_start = time.perf_counter()
    dataframe = dataframe.astype(object)
    for position, target in dataframe.attrs.get("date_display_formats", {}).items():
        dataframe.isetitem(position - 1, dataframe.iloc[:, position - 1].map(
            lambda value: value.strftime(DATE_OUTPUT_PATTERNS[target])
            if isinstance(value, date) and not is_missing_value(value) else value
        ))
    dataframe = dataframe.mask(dataframe == float("inf"), "inf").mask(dataframe == -float("inf"), "-inf")
    dataframe = dataframe.where(
        dataframe.notna(),
        None
    )

    # تحويل الصفوف إلى قائمة من القواميس
    rows = dataframe.to_dict(orient="records")
    t_dict = time.perf_counter() - t_dict_start

    t_prev = time.perf_counter() - t_prev_start
    prev_msg = (
        f"\n[PREVIEW TIMING - BACKEND] Dataset ID {dataset_id} ({len(dataframe)} rows x {len(dataframe.columns)} cols):\n"
        f"  • Read saved dataset:     {t_read * 1000:8.2f} ms ({t_read:.4f} s)\n"
        f"  • Detect duplicate rows:  {t_dup * 1000:8.2f} ms ({t_dup:.4f} s)\n"
        f"  • Detect missing values:  {t_miss * 1000:8.2f} ms ({t_miss:.4f} s)\n"
        f"  • Serialize to dict rows: {t_dict * 1000:8.2f} ms ({t_dict:.4f} s)\n"
        f"  -> Total preview time:    {t_prev * 1000:8.2f} ms ({t_prev:.4f} s)\n"
    )
    print(prev_msg, flush=True)
    sys.stderr.write(prev_msg)
    sys.stderr.flush()

    return {
        "dataset_id": dataset.id,
        "file_name": dataset.file_name,
        "dataset_revision": dataset_revision(file_path),
        "invalid_formats": invalid_formats,
        "columns": dataframe.columns.tolist(),
        "rows": rows,
        "total_rows": len(dataframe),
        "missing_values": missing_values,
        "duplicate_rows": duplicate_rows
    }, 200


# Get AI recommendation for dataset columns
@dataset_bp.route(
    "/dataset/<int:dataset_id>/ai-recommend-columns",
    methods=["GET"]
)
@jwt_required()
def recommend_dataset_columns(dataset_id):
    t_ai_start = time.perf_counter()

    # Get user ID from JWT
    user_id = int(get_jwt_identity())

    # Find dataset belonging to the user
    dataset = get_dataset_for_user(
        dataset_id,
        user_id
    )

    # Check if dataset exists
    if dataset is None:
        return {
            "error": "Dataset not found."
        }, 404

    # Get dataset context
    context = get_dataset_context(
        dataset.file_path
    )

    # Build AI prompt
    prompt = build_column_recommendation_prompt(
        context
    )

    # Get and validate AI recommendation (return a clear error instead of a crash)
    try:
        recommendation = get_validated_ai_column_recommendation(
            prompt,
            context["columns"]
        )
    except Exception as error:
        print(f"[AI Column Recommendation] Gemini request failed: {error}")
        return {
            "error": "AI column recommendation is unavailable right now. Please select columns manually."
        }, 503

    t_ai = time.perf_counter() - t_ai_start
    print(f"[CONCURRENT TIMING] Background AI Column Recommendation: {t_ai:.4f}s ({t_ai*1000:.1f}ms)", flush=True)

    return {
        "dataset_id": dataset.id,
        "recommendation": recommendation
    }, 200

# Generate AI Quick Examples for a saved dataset
@dataset_bp.route(
    "/dataset/<int:dataset_id>/quick-examples",
    methods=["GET"]
)
@jwt_required()
def get_dataset_quick_examples(dataset_id):
    t_ex_start = time.perf_counter()

    user_id = int(get_jwt_identity())

    # التحقق من ملكية المستخدم للملف
    dataset = get_dataset_for_user(dataset_id, user_id)

    if dataset is None:
        return {"error": "Dataset not found."}, 404

    try:
        quick_examples, error = generate_ai_quick_examples(
            dataset.file_path
        )
        if error:
            return {"error": "Quick Examples could not be prepared."}, 503

        t_ex = time.perf_counter() - t_ex_start
        print(f"[CONCURRENT TIMING] Background AI Quick Examples: {t_ex:.4f}s ({t_ex*1000:.1f}ms)", flush=True)

        return {
            "dataset_id": dataset.id,
            "quick_examples": quick_examples or []
        }, 200

    except Exception as error:
        current_app.logger.exception("Quick Examples could not be prepared")
        return {"error": "Quick Examples could not be prepared."}, 503

# استقبال الأعمدة التي اختارها المستخدم والتحقق منها
@dataset_bp.route(
    "/dataset/<int:dataset_id>/select-columns",
    methods=["POST"]
)
@jwt_required()
def select_dataset_columns(dataset_id):
    started = time.perf_counter()

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # البحث عن Dataset الخاص بالمستخدم
    dataset = get_dataset_for_user(
        dataset_id,
        user_id
    )

    # التحقق من وجود Dataset
    if dataset is None:
        return {
            "error": "Dataset not found."
        }, 404

    # التحقق من وجود JSON body
    request_data = request.get_json()

    if request_data is None:
        return {
            "error": "Request body must be JSON."
        }, 400

    # الحصول على الأعمدة التي اختارها المستخدم
    selected_columns = request_data.get(
        "selected_columns"
    )

    # التحقق من إرسال selected_columns
    if selected_columns is None:
        return {
            "error": "selected_columns is required."
        }, 400

    # التحقق من أن selected_columns قائمة
    if not isinstance(selected_columns, list):
        return {
            "error": "selected_columns must be a list."
        }, 400

    # قراءة Dataset المحفوظ
    report = saved_inspection(dataset.file_path)
    dataframe = None
    if report is not None:
        validation_result = validate_columns_from_inspection(report, selected_columns)
    else:
        dataframe = read_saved_dataset(dataset.file_path)
        if dataframe is None:
            return {"error": "Could not read dataset."}, 400
        validation_result = validate_selected_columns(dataframe, selected_columns)

    # إذا كان هناك عمود غير موجود
    if not validation_result["is_valid"]:
        return {
            "error": "One or more selected columns are invalid.",
            "invalid_columns": validation_result["invalid_columns"]
        }, 400

    result = {
        "message": "Columns selected successfully.",
        "dataset_id": dataset.id,
        "selected_columns": selected_columns
    }
    if "selected_goals" in request_data:
        selected_goals = request_data["selected_goals"]
        if not isinstance(selected_goals, list):
            return {"error": "Selected goals must be a list."}, 400
        if selected_goals and dataframe is None:
            dataframe = read_saved_dataset(dataset.file_path)
            if dataframe is None:
                return {"error": "Could not read dataset."}, 400
        goal_errors = []
        try:
            compatible_ids, _ = get_analysis_eligibility(
                dataframe, selected_columns, selected_goals, goal_errors, inspection_analysis_roles(report)
            )
        except ValueError as error:
            return {"error": str(error)}, 400
        result["compatible_analysis_types"] = compatible_ids
        result["goal_errors"] = goal_errors

    duration_ms = (time.perf_counter() - started) * 1000
    return result, 200, {"Server-Timing": f"eligibility;dur={duration_ms:.1f}"}

# اكتشاف الصفوف المكررة في Dataset
@dataset_bp.route("/dataset/<int:dataset_id>/detect-duplicate-rows", methods=["POST"])
@jwt_required()
def detect_dataset_duplicate_rows(dataset_id):

    user_id = get_jwt_identity()
    dataset = get_dataset_for_user(dataset_id, user_id)

    if not dataset:
        return {"error": "Dataset not found."}, 404

    try:
        dataframe = read_saved_dataset(dataset.file_path)

        if dataframe is None:
            return {"error": "Unable to read dataset."}, 400

        result = detect_duplicate_rows(dataframe)

        return {
            "dataset_id": dataset_id,
            "dataset_revision": dataset_revision(dataset.file_path),
            "duplicate_rows": result
        }, 200

    except Exception as e:
        return {"error": str(e)}, 500

# حذف الصفوف المكررة من Dataset وحفظ التغييرات
@dataset_bp.route("/dataset/<int:dataset_id>/purge-duplicates", methods=["POST"])
@jwt_required()
def purge_dataset_duplicates(dataset_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get("duplicate_rows"), list) or not data["duplicate_rows"]:
        return {"error": "Select the duplicate rows to remove."}, 400
    return clean_dataset_request(dataset_id, {
        "duplicate_rows": data["duplicate_rows"],
        "dataset_revision": data.get("dataset_revision"),
    })


@dataset_bp.route("/dataset/<int:dataset_id>/apply-cleaning", methods=["POST"])
@jwt_required()
def apply_combined_cleaning(dataset_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "Cleaning request must be an object."}, 400
    return clean_dataset_request(dataset_id, data)


def cleaning_counts(original, cleaned, removed_rows):
    counts = {}
    for position, column in enumerate(original.columns):
        before = original.iloc[:, position]
        after = cleaned.iloc[:, position]
        if before.equals(after):
            continue
        expected = infer_dataset_column_types(original.iloc[:, [position]])[f"{column} (column 1)"]
        before_missing = column_missing_mask(before, expected)
        after_missing = column_missing_mask(after, expected)
        changed = before.astype(str) != after.astype(str)
        counts[f"{column} (column {position + 1})"] = {
            "filled": int((before_missing & ~after_missing).sum()),
            "format_changed": int((changed & ~before_missing).sum()),
        }
    return {"columns": counts, "duplicates_removed": removed_rows}


def clean_dataset_request(dataset_id, data):
    user_id = int(get_jwt_identity())
    dataset = get_dataset_for_user(dataset_id, user_id, lock=True)
    if not dataset:
        return {"error": "Dataset not found."}, 404
    old_file_path = dataset.file_path
    dataframe = read_saved_dataset(old_file_path)
    if dataframe is None:
        return {"error": "Unable to read dataset."}, 400

    formats_cfg = data.get("formats") if isinstance(data.get("formats"), dict) else data
    date_columns = formats_cfg.get("date_columns") or []
    numeric_columns = formats_cfg.get("numeric_columns") or []
    identifier_columns = formats_cfg.get("identifier_columns") or []
    boolean_columns = formats_cfg.get("boolean_columns") or []
    format_decisions = formats_cfg.get("format_decisions") or {}
    if not isinstance(format_decisions, dict) or any(
        not isinstance(columns, list) or any(not isinstance(column, str) for column in columns)
        for columns in (date_columns, numeric_columns, identifier_columns, boolean_columns)
    ):
        return {"error": "Format decisions must be an object and format columns must be lists of column names."}, 400

    # استخراج إعدادات القيم المفقودة
    missing_cfg = data.get("missing") if isinstance(data.get("missing"), dict) else data
    strategies = missing_cfg.get("strategies", {})
    custom_values = missing_cfg.get("custom_values", {})
    if not isinstance(strategies, dict) or not isinstance(custom_values, dict):
        return {"error": "Cleaning strategies and custom values must be objects."}, 400
    excluded_columns = data.get("excluded_columns")
    column_keys = [f"{column} (column {position + 1})" for position, column in enumerate(dataframe.columns)]
    if excluded_columns is None:
        excluded_names = dataframe.attrs.get("excluded_columns", [])
    else:
        if not isinstance(excluded_columns, list) or any(
            not isinstance(key, str) or key not in column_keys for key in excluded_columns
        ):
            return {"error": "Select valid columns to exclude."}, 400
        excluded_names = list(dict.fromkeys(
            column for column, key in zip(dataframe.columns, column_keys) if key in excluded_columns
        ))

    # استخراج إعدادات الصفوف المكررة
    duplicates_cfg = data.get("duplicates") if isinstance(data.get("duplicates"), dict) else data
    duplicate_rows = duplicates_cfg.get("duplicate_rows", [])
    new_file_path = None
    file_committed = False

    try:
        retained = selected_duplicate_rows(
            dataframe, duplicate_rows, duplicates_cfg.get("dataset_revision", data.get("dataset_revision")), old_file_path
        )
        before_report = saved_inspection(old_file_path)
        before_duplicates = before_report["duplicate_rows"] if before_report else detect_duplicate_rows(dataframe)
        original_copies = {row["row"] - 1: row["original_row"] - 1
                           for row in before_duplicates["duplicate_rows"]}
        cleaned_data = retained

        if date_columns:
            cleaned_data = standardize_date_formats(cleaned_data, date_columns, format_decisions,
                                                    excel_dates=dataframe.attrs.get("excel_dates", False))

        if numeric_columns:
            cleaned_data = standardize_numeric_formats(
                cleaned_data, numeric_columns, format_decisions
            )

        if identifier_columns:
            cleaned_data = standardize_identifier_formats(cleaned_data, identifier_columns, format_decisions)
        if boolean_columns:
            cleaned_data = standardize_boolean_formats(cleaned_data, boolean_columns, format_decisions)
        if strategies and isinstance(strategies, dict):
            cleaned_data = apply_missing_value_strategies(
                cleaned_data,
                strategies,
                custom_values=custom_values,
                numeric_columns=numeric_columns,
                format_decisions=format_decisions,
                original_data=retained,
            )
            if date_columns and not dataframe.attrs.get("excel_dates"):
                cleaned_data = standardize_date_formats(cleaned_data, date_columns, format_decisions)
        file_extension = os.path.splitext(old_file_path)[1]
        if file_extension.lower() == ".xls":
            file_extension = ".xlsx"
        new_file_path = os.path.join(
            os.path.dirname(old_file_path),
            f"{uuid.uuid4()}{file_extension}"
        )

        cleaned_data.attrs["excluded_columns"] = excluded_names
        save_cleaned_dataset(cleaned_data, new_file_path, numeric_columns, format_decisions)
        saved_data = read_saved_dataset(new_file_path)
        if saved_data is None:
            raise OSError("The cleaned dataset could not be read back.")
        quality_report, _ = inspect_dataset_dataframe(saved_data)
        if quality_report is None:
            raise CleaningValidationError("Cleaning produced an invalid dataset.")
        for copy in quality_report["duplicate_rows"]["duplicate_rows"]:
            row = retained.index[copy["row"] - 1]
            original = retained.index[copy["original_row"] - 1]
            copy["newly_created"] = bool(original_copies.get(row) != original)
        quality_report["dataset_revision"] = dataset_revision(new_file_path)
        quality_report["cleaning_counts"] = cleaning_counts(retained, cleaned_data, len(dataframe) - len(retained))
        response = jsonify({
            **quality_report,
            "dataset_id": dataset_id,
            "message": "Cleaning applied.",
            "quality_report": quality_report,
        })
        dataset.file_path = new_file_path
        db.session.commit()
        file_committed = True

    except CleaningValidationError as error:
        db.session.rollback()
        if new_file_path:
            remove_dataset_file(new_file_path)
        return {"error": str(error)}, 400
    except Exception as error:
        if not file_committed:
            db.session.rollback()
            if new_file_path:
                dataset.file_path = old_file_path
                try:
                    remove_dataset_file(new_file_path)
                except FileNotFoundError:
                    pass
                except OSError:
                    current_app.logger.warning("Could not delete failed dataset file %s", new_file_path, exc_info=True)

        return {"error": str(error)}, 500

    # Cache and old-file housekeeping must not report failure after the dataset is committed.
    try:
        remember_inspection(new_file_path, quality_report)
        remove_replaced_dataset(old_file_path)
    except FileNotFoundError:
        pass
    except Exception:
        current_app.logger.warning("Post-cleaning housekeeping failed for dataset %s", dataset_id, exc_info=True)
    return response
