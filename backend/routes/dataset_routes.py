from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
import os
import sys
import uuid
import time

from models.dataset import Dataset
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
    infer_column_data_type,
    detect_column_format_errors,
    infer_dataset_column_types,
    get_column_data_types,
    detect_invalid_column_formats,
    detect_numeric_range_violations,
    apply_numeric_range_corrections,
    detect_invalid_dates,
    apply_date_corrections,
    standardize_date_formats,
    standardize_numeric_formats,
    standardize_identifier_formats,
    remove_duplicate_rows,
    detect_invalid_emails,
    classify_columns,
    recommend_missing_value_strategy,
    apply_missing_value_strategies,
    save_uploaded_file,
    get_dataset_for_user,
    read_saved_dataset,
    save_cleaned_dataset,
    validate_selected_columns
)

from services.ai_service import (
    get_dataset_context,
    build_column_recommendation_prompt,
    get_validated_ai_column_recommendation,
    generate_ai_quick_examples,
    generate_fallback_quick_examples
)

dataset_bp = Blueprint("dataset", __name__)


# فحص جودة بيانات الـ DataFrame وإرجاع تقرير الفحص
def inspect_dataset_dataframe(dataframe, pre_quality_report=None, modified_columns=None, timing_details=None):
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

    # في حال توفر تقرير سابق وقائمة بالأعمدة المعدلة فقط، يمكن إعادة استخدام نتائج الأعمدة غير المعدلة
    has_reusable_cache = (
        isinstance(pre_quality_report, dict)
        and modified_columns is not None
        and len(dataframe) == pre_quality_report.get("rows", -1)
    )
    timing_details["used_reusable_cache"] = has_reusable_cache

    if has_reusable_cache:
        # 1. القيم المفقودة: الأعمدة غير المعدلة لم تتغير قيمها المفقودة
        t0 = time.perf_counter()
        pre_missing_by_col = pre_quality_report.get("missing_values_by_column", {})
        missing_values_by_column = {}
        for pos, col in enumerate(dataframe.columns):
            col_key = f"{col} (column {pos + 1})"
            if col_key in modified_columns:
                col_data = dataframe.iloc[:, pos]
                cnt = sum(1 for v in col_data if is_missing_value(v))
                if cnt > 0:
                    missing_values_by_column[col_key] = cnt
            else:
                if col_key in pre_missing_by_col:
                    missing_values_by_column[col_key] = pre_missing_by_col[col_key]

        missing_values = sum(missing_values_by_column.values())

        # حساب النسبة المئوية للقيم المفقودة
        total_rows = len(dataframe)
        threshold = 20
        missing_percentages = {}
        exceeded_columns = []
        for col_key, count in missing_values_by_column.items():
            pct = (count / total_rows) * 100 if total_rows > 0 else 0
            exceeds = pct > threshold
            missing_percentages[col_key] = {
                "missing_count": count,
                "missing_percentage": round(pct, 2),
                "exceeds_threshold": exceeds
            }
            if exceeds:
                exceeded_columns.append({
                    "column": col_key,
                    "missing_count": count,
                    "missing_percentage": round(pct, 2)
                })
        missing_percentage_result = {
            "threshold": threshold,
            "columns": missing_percentages,
            "exceeded_columns": exceeded_columns
        }
        timing_details["missing_values_eval"] = time.perf_counter() - t0

        # 2. استنتاج أنواع الأعمدة: استنتاج جديد للأعمدة المعدلة، وإعادة استخدام الأنواع للأعمدة غير المعدلة
        t0 = time.perf_counter()
        pre_inferred_types = (
            pre_quality_report.get("invalid_formats", {}).get("column_types")
            or pre_quality_report.get("inferred_types")
            or {}
        )
        inferred_types = {}
        for pos, col in enumerate(dataframe.columns):
            col_key = f"{col} (column {pos + 1})"
            if col_key in modified_columns or col_key not in pre_inferred_types:
                # استنتاج نوع حديث تماماً للأعمدة المعدلة لعدم استخدام أنواع قديمة
                inferred_types[col_key] = infer_column_data_type(dataframe.iloc[:, pos], column_name=col)
            else:
                inferred_types[col_key] = pre_inferred_types[col_key]
        timing_details["column_types_inference"] = time.perf_counter() - t0

        # 3. فحص أخطاء التنسيق: فحص الأعمدة المعدلة، وإعادة استخدام النتائج للأعمدة غير المعدلة
        t0 = time.perf_counter()
        pre_invalid_by_col = pre_quality_report.get("invalid_formats", {}).get("columns", {})
        invalid_by_column = {}
        for pos, col in enumerate(dataframe.columns):
            col_key = f"{col} (column {pos + 1})"
            col_data = dataframe.iloc[:, pos]
            exp_type = inferred_types[col_key]
            if col_key in modified_columns:
                err_cnt = detect_column_format_errors(col_data, exp_type, column_name=col)
                if err_cnt > 0:
                    invalid_by_column[col_key] = int(err_cnt)
            else:
                if col_key in pre_invalid_by_col:
                    invalid_by_column[col_key] = pre_invalid_by_col[col_key]

        invalid_formats = {
            "total": sum(invalid_by_column.values()),
            "columns": invalid_by_column,
            "column_types": inferred_types
        }
        timing_details["invalid_formats_detection"] = time.perf_counter() - t0

    else:
        # فحص كامل من الصفر
        t0 = time.perf_counter()
        missing_values_result = detect_missing_values(dataframe)
        missing_values = missing_values_result["total"]
        missing_values_by_column = missing_values_result["columns"]
        missing_percentage_result = calculate_missing_percentage(dataframe)
        timing_details["missing_values_eval"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        inferred_types = infer_dataset_column_types(dataframe)
        timing_details["column_types_inference"] = time.perf_counter() - t0

        t0 = time.perf_counter()
        invalid_formats = detect_invalid_column_formats(dataframe, inferred_types=inferred_types)
        timing_details["invalid_formats_detection"] = time.perf_counter() - t0

    # إضافة Missing Data إلى مشاكل الـ Dataset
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
        inferred_types=inferred_types
    )
    timing_details["recommend_missing_value_strategy"] = time.perf_counter() - t0

    report = {
        "message": "Dataset read successfully",
        "rows": len(dataframe),
        "columns": len(dataframe.columns),
        "column_names": column_names,
        "missing_values": missing_values,
        "missing_values_by_column": missing_values_by_column,
        "missing_percentage": missing_percentage_result,
        "invalid_formats": invalid_formats,
        "validation_issues": validation_issues,
        "has_issues": bool(validation_issues),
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
            os.remove(old_file_path)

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
            date_columns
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
            os.remove(old_file_path)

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
            cleaned_data = standardize_numeric_formats(cleaned_data, numeric_columns, format_decisions)

        # 3. توحيد تنسيقات الأعمدة المعرفة (Identifiers مثل أرقام الهواتف أو الهويات)
        if identifier_columns:
            cleaned_data = standardize_identifier_formats(cleaned_data, identifier_columns, format_decisions)

        # حفظ البيانات في ملف جديد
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

        if os.path.exists(old_file_path):
            os.remove(old_file_path)

        return {
            "dataset_id": dataset_id,
            "message": "Formats standardized successfully."
        }, 200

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
            os.remove(old_file_path)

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
            os.remove(old_file_path)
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
    dataframe = read_saved_dataset(
        dataset.file_path
    )
    t_read = time.perf_counter() - t_read_start

    # التحقق من إمكانية قراءة الملف
    if dataframe is None:
        return {
            "error": "Could not read dataset."
        }, 400

    # اكتشاف الصفوف المكررة
    t_dup_start = time.perf_counter()
    duplicate_rows = detect_duplicate_rows(dataframe)
    t_dup = time.perf_counter() - t_dup_start

    # حساب القيم المفقودة بعد التنظيف
    t_miss_start = time.perf_counter()
    missing_values = detect_missing_values(dataframe)
    t_miss = time.perf_counter() - t_miss_start

    # تحويل القيم المفقودة إلى None لتكون صالحة في JSON
    t_dict_start = time.perf_counter()
    dataframe = dataframe.astype(object).where(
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

    # Get and validate AI recommendation
    recommendation = get_validated_ai_column_recommendation(
        prompt,
        context["columns"]
    )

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

        if not quick_examples:
            quick_examples = generate_fallback_quick_examples(file_path=dataset.file_path)

        t_ex = time.perf_counter() - t_ex_start
        print(f"[CONCURRENT TIMING] Background AI Quick Examples: {t_ex:.4f}s ({t_ex*1000:.1f}ms)", flush=True)

        return {
            "dataset_id": dataset.id,
            "quick_examples": quick_examples or []
        }, 200

    except Exception as error:
        print(f"[Quick Examples Route] Error: {error}. Activating rule-based fallback.")
        fallback = generate_fallback_quick_examples(file_path=dataset.file_path)
        t_ex = time.perf_counter() - t_ex_start
        print(f"[CONCURRENT TIMING] Background AI Quick Examples (Fallback): {t_ex:.4f}s ({t_ex*1000:.1f}ms)", flush=True)
        return {
            "dataset_id": dataset.id,
            "quick_examples": fallback or []
        }, 200

# استقبال الأعمدة التي اختارها المستخدم والتحقق منها
@dataset_bp.route(
    "/dataset/<int:dataset_id>/select-columns",
    methods=["POST"]
)
@jwt_required()
def select_dataset_columns(dataset_id):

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
    dataframe = read_saved_dataset(
        dataset.file_path
    )

    # التحقق من إمكانية قراءة Dataset
    if dataframe is None:
        return {
            "error": "Could not read dataset."
        }, 400

    # التحقق من صحة الأعمدة المختارة
    validation_result = validate_selected_columns(
        dataframe,
        selected_columns
    )

    # إذا كان هناك عمود غير موجود
    if not validation_result["is_valid"]:
        return {
            "error": "One or more selected columns are invalid.",
            "invalid_columns": validation_result["invalid_columns"]
        }, 400

    return {
        "message": "Columns selected successfully.",
        "dataset_id": dataset.id,
        "selected_columns": selected_columns
    }, 200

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
            "duplicate_rows": result
        }, 200

    except Exception as e:
        return {"error": str(e)}, 500

# حذف الصفوف المكررة من Dataset وحفظ التغييرات
@dataset_bp.route("/dataset/<int:dataset_id>/purge-duplicates", methods=["POST"])
@jwt_required()
def purge_dataset_duplicates(dataset_id):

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
        duplicate_rows = data.get("duplicate_rows", [])

        # حذف الصفوف المكررة
        cleaned_data = remove_duplicate_rows(dataframe, duplicate_rows)

        file_extension = os.path.splitext(dataset.file_path)[1]
        new_file_path = os.path.join(
            os.path.dirname(dataset.file_path),
            f"{uuid.uuid4()}{file_extension}"
        )

        save_cleaned_dataset(cleaned_data, new_file_path)

        old_file_path = dataset.file_path
        dataset.file_path = new_file_path
        db.session.commit()

        if os.path.exists(old_file_path):
            os.remove(old_file_path)

        return {
            "dataset_id": dataset_id,
            "message": "Duplicate rows purged successfully."
        }, 200

    except Exception as error:
        db.session.rollback()

        if new_file_path and os.path.exists(new_file_path):
            os.remove(new_file_path)

        return {"error": str(error)}, 500


# تطبيق جميع عمليات التنظيف المحددة (التنسيقات، القيم المفقودة، الصفوف المكررة) في طلب واحد وبشكل ذري
@dataset_bp.route("/dataset/<int:dataset_id>/apply-cleaning", methods=["POST"])
@jwt_required()
def apply_combined_cleaning(dataset_id):
    t_start_total = time.perf_counter()

    user_id = int(get_jwt_identity())
    dataset = get_dataset_for_user(dataset_id, user_id)

    if not dataset:
        return {"error": "Dataset not found."}, 404

    # 1. Dataset loading
    t_load_start = time.perf_counter()
    dataframe = read_saved_dataset(dataset.file_path)
    t_load = time.perf_counter() - t_load_start

    if dataframe is None:
        return {"error": "Unable to read dataset."}, 400

    data = request.get_json() or {}

    # استخراج إعدادات التنسيق
    formats_cfg = data.get("formats") if isinstance(data.get("formats"), dict) else data
    date_columns = formats_cfg.get("date_columns") or []
    numeric_columns = formats_cfg.get("numeric_columns") or []
    identifier_columns = formats_cfg.get("identifier_columns") or []
    format_decisions = formats_cfg.get("format_decisions") or {}

    # استخراج إعدادات القيم المفقودة
    missing_cfg = data.get("missing") if isinstance(data.get("missing"), dict) else data
    strategies = missing_cfg.get("strategies") or {}
    custom_values = missing_cfg.get("custom_values") or {}

    # استخراج إعدادات الصفوف المكررة
    duplicates_cfg = data.get("duplicates") if isinstance(data.get("duplicates"), dict) else data
    duplicate_rows = duplicates_cfg.get("duplicate_rows") or []

    # استخراج تقرير الجودة المسبق إن وجد لإعادة استخدامه للأعمدة غير المعدلة
    pre_quality_report = data.get("quality_report") or data.get("pre_quality_report")

    new_file_path = None

    try:
        cleaned_data = dataframe.copy()

        # بناء قائمة كاملة بالأعمدة المتأثرة بالتعديل لتحديثها واستنتاج أنواعها من الصفر
        col_names = [f"{c} (column {i + 1})" for i, c in enumerate(cleaned_data.columns)]
        raw_cols = list(cleaned_data.columns)

        def normalize_col_key(k):
            if k in col_names:
                return k
            if k in raw_cols:
                return col_names[raw_cols.index(k)]
            return k

        modified_cols = set()
        for c in (date_columns or []):
            modified_cols.add(normalize_col_key(c))
        for c in (numeric_columns or []):
            modified_cols.add(normalize_col_key(c))
        for c in (identifier_columns or []):
            modified_cols.add(normalize_col_key(c))
        if strategies and isinstance(strategies, dict):
            for c in strategies.keys():
                modified_cols.add(normalize_col_key(c))

        # 2. توحيد التنسيقات (التواريخ، الأرقام، المعرفات)
        t_fmt_start = time.perf_counter()
        if date_columns:
            cleaned_data = standardize_date_formats(cleaned_data, date_columns, format_decisions)

        if numeric_columns:
            cleaned_data = standardize_numeric_formats(cleaned_data, numeric_columns, format_decisions)

        if identifier_columns:
            cleaned_data = standardize_identifier_formats(cleaned_data, identifier_columns, format_decisions)
        t_fmt = time.perf_counter() - t_fmt_start

        # 3. معالجة القيم المفقودة
        t_missing_start = time.perf_counter()
        if strategies and isinstance(strategies, dict):
            cleaned_data = apply_missing_value_strategies(
                cleaned_data,
                strategies,
                custom_values=custom_values
            )
        t_missing = time.perf_counter() - t_missing_start

        # 4. حذف الصفوف المكررة
        t_dup_start = time.perf_counter()
        if duplicate_rows and isinstance(duplicate_rows, list):
            cleaned_data = remove_duplicate_rows(cleaned_data, duplicate_rows)
        t_dup = time.perf_counter() - t_dup_start

        # 5. فحص جودة البيانات المنظفة قبل الحفظ لإرجاع ملخص الجودة المحدث
        t_reval_start = time.perf_counter()
        reval_timing_details = {}
        quality_report, validation_issues = inspect_dataset_dataframe(
            cleaned_data,
            pre_quality_report=pre_quality_report,
            modified_columns=modified_cols if pre_quality_report else None,
            timing_details=reval_timing_details
        )
        t_dup_detect_start = time.perf_counter()
        duplicate_rows_report = detect_duplicate_rows(cleaned_data)
        t_dup_detect = time.perf_counter() - t_dup_detect_start
        reval_timing_details["duplicate_rows_detect"] = t_dup_detect
        if quality_report is not None:
            quality_report["duplicate_rows"] = duplicate_rows_report
        t_reval = time.perf_counter() - t_reval_start

        # 6. حفظ البيانات في ملف جديد (File saving)
        t_save_start = time.perf_counter()
        old_file_path = dataset.file_path
        file_extension = os.path.splitext(old_file_path)[1]
        new_file_path = os.path.join(
            os.path.dirname(old_file_path),
            f"{uuid.uuid4()}{file_extension}"
        )

        save_cleaned_dataset(cleaned_data, new_file_path)
        t_save = time.perf_counter() - t_save_start

        # 7. تحديث قاعدة البيانات (Database updates)
        t_db_start = time.perf_counter()
        dataset.file_path = new_file_path
        db.session.commit()

        # إزالة الملف القديم بعد نجاح الحفظ والـ commit فقط
        if os.path.exists(old_file_path):
            os.remove(old_file_path)
        t_db = time.perf_counter() - t_db_start

        # 8. تجهيز الاستجابة وتحويلها إلى JSON (Response preparation)
        t_prep_start = time.perf_counter()
        response_payload = {
            "dataset_id": dataset_id,
            "message": "Dataset cleaned and saved successfully.",
            "rows": len(cleaned_data),
            "columns": len(cleaned_data.columns),
            "quality_report": quality_report or {},
        }
        if quality_report:
            response_payload.update(quality_report)
        response_json = jsonify(response_payload)
        t_prep = time.perf_counter() - t_prep_start

        # 9. وقت التنفيذ الكلي (Total execution time)
        t_total = time.perf_counter() - t_start_total

        timing_output = (
            "\n" + "=" * 65 + "\n"
            f"[APPLY CHANGES TIMING - BACKEND] Dataset ID: {dataset_id}\n"
            + "-" * 65 + "\n"
            f"  • Dataset loading:            {t_load * 1000:8.2f} ms  ({t_load:.4f} s)\n"
            f"  • Format correction:          {t_fmt * 1000:8.2f} ms  ({t_fmt:.4f} s)\n"
            f"  • Missing value handling:      {t_missing * 1000:8.2f} ms  ({t_missing:.4f} s)\n"
            f"  • Duplicate removal:           {t_dup * 1000:8.2f} ms  ({t_dup:.4f} s)\n"
            f"  • Data quality revalidation:   {t_reval * 1000:8.2f} ms  ({t_reval:.4f} s)\n"
            f"      [Revalidation Sub-stages Breakdown] (Cached Reuse: {reval_timing_details.get('used_reusable_cache', False)})\n"
            f"      - Duplicate columns check:       {reval_timing_details.get('duplicate_columns_check', 0)*1000:8.2f} ms\n"
            f"      - Invalid col names check:       {reval_timing_details.get('invalid_column_names_check', 0)*1000:8.2f} ms\n"
            f"      - Validate data format:          {reval_timing_details.get('validate_data_format', 0)*1000:8.2f} ms\n"
            f"      - Missing values eval:           {reval_timing_details.get('missing_values_eval', 0)*1000:8.2f} ms\n"
            f"      - Column types inference:        {reval_timing_details.get('column_types_inference', 0)*1000:8.2f} ms\n"
            f"      - Invalid formats detection:     {reval_timing_details.get('invalid_formats_detection', 0)*1000:8.2f} ms\n"
            f"      - Get column data types:         {reval_timing_details.get('get_column_data_types', 0)*1000:8.2f} ms\n"
            f"      - Classify columns:              {reval_timing_details.get('classify_columns', 0)*1000:8.2f} ms\n"
            f"      - Recommend missing strategy:    {reval_timing_details.get('recommend_missing_value_strategy', 0)*1000:8.2f} ms\n"
            f"      - Detect duplicate rows:         {reval_timing_details.get('duplicate_rows_detect', 0)*1000:8.2f} ms\n"
            f"  • File saving:                {t_save * 1000:8.2f} ms  ({t_save:.4f} s)\n"
            f"  • Database updates:           {t_db * 1000:8.2f} ms  ({t_db:.4f} s)\n"
            f"  • Response preparation:       {t_prep * 1000:8.2f} ms  ({t_prep:.4f} s)\n"
            + "-" * 65 + "\n"
            f"  -> Total execution time:       {t_total * 1000:8.2f} ms  ({t_total:.4f} s)\n"
            + "=" * 65 + "\n"
        )
        print(timing_output, flush=True)
        sys.stderr.write(timing_output)
        sys.stderr.flush()

        return response_json, 200

    except Exception as error:
        db.session.rollback()

        # التأكد من عدم ترك ملفات جزئية أو تالفة
        if new_file_path and os.path.exists(new_file_path):
            os.remove(new_file_path)

        return {"error": str(error)}, 500
