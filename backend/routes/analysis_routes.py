from flask import Blueprint, request, send_file
from time import perf_counter
from flask_jwt_extended import jwt_required, get_jwt_identity
from models.analysis_session import AnalysisSession
from database.database import db
from models.dataset import Dataset
from models.project import Project
from routes.dataset_routes import (
    inspection_analysis_roles,
    inspection_cache_key,
    saved_inspection,
    validate_columns_from_inspection,
)

from services.visualization_service import (
    build_comparative_chart,
    build_trend_chart,
    execute_visualization,
    validate_visualization_for_analysis,
    visualization_column_counts,
)

from services.analysis_service import (
    recommend_analysis_types,
    prepare_analysis_data,
    validate_analysis_type,
    execute_descriptive_analysis,
    execute_comparative_analysis,
    execute_relationship_analysis,
    execute_distribution_analysis,
    execute_outlier_analysis,
    execute_multi_goal_analysis
)

from services.ai_service import (
    ANALYSIS_ID_TO_BACKEND_TYPE,
    get_analysis_context,
    build_analysis_recommendation_prompt,
    generate_ai_analysis_recommendation,
    build_visualization_recommendation_prompt,
    get_ai_visualization_recommendation,
    build_ai_explanation_prompt,
    get_ai_explanation,
    recommend_fallback_visualizations,
    extract_explanation_components,
    format_explanation_text,
    prepare_explanation_evidence,
    get_quick_goal_column_role,
    validate_selected_goals,
)


from services.dataset_service import (
    analysis_blocked_columns,
    get_dataset_for_user,
    read_saved_dataset,
    validate_selected_columns,
)

from services.pdf_service import generate_pdf_report
from services.export_service import combine_chart_images, render_export_charts, resolve_export_charts



analysis_bp = Blueprint("analysis", __name__)

# Types in the same group show the same underlying measure or observations.
CHART_SWITCH_GROUPS = (
    ("line_chart", "area_chart", "step_line_chart"),
    ("vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart"),
    ("frequency_bar_chart", "pie_chart", "donut_chart"),
    ("frequency_histogram", "box_plot", "density_area_curve"),
)


def chart_dataset_signature(file_path):
    try:
        path, size, modified_at = inspection_cache_key(file_path)
    except OSError:
        return None
    return [path, size, modified_at]


# اقتراح أنواع التحليل المناسبة للأعمدة المختارة
@analysis_bp.route(
    "/analysis/recommend",
    methods=["POST"]
)
@jwt_required()
def recommend_analysis():

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # الحصول على البيانات المرسلة من المستخدم
    request_data = request.get_json()

    # التحقق من وجود البيانات
    if not request_data:
        return {
            "error": "No request data was provided."
        }, 400

    # الحصول على Dataset ID
    dataset_id = request_data.get("dataset_id")

    # الحصول على الأعمدة المختارة
    selected_columns = request_data.get(
        "selected_columns"
    )

    # التحقق من وجود Dataset ID
    if dataset_id is None:
        return {
            "error": "dataset_id is required."
        }, 400

    # التحقق من وجود الأعمدة المختارة
    if not selected_columns:
        return {
            "error": "selected_columns is required."
        }, 400

    # التحقق من أن الأعمدة المختارة عبارة عن قائمة
    if not isinstance(selected_columns, list):
        return {
            "error": "selected_columns must be a list."
        }, 400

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

    # إرجاع الخطأ إذا كان هناك عمود غير موجود
    if not validation_result["is_valid"]:
        return {
            "error": (
                "One or more selected columns "
                "do not exist."
            ),
            "invalid_columns": (
                validation_result["invalid_columns"]
            )
        }, 400

    # الحصول على أنواع التحليل المناسبة
    recommendations = recommend_analysis_types(
        dataframe,
        selected_columns
    )

    return {
        "dataset_id": dataset_id,
        "selected_columns": selected_columns,
        "recommended_analysis_types": recommendations
    }, 200


# الحصول على توصية AI لأنواع التحليل المناسبة
@analysis_bp.route(
    "/analysis/ai-recommend",
    methods=["POST"]
)
@jwt_required()
def ai_recommend_analysis():

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # الحصول على البيانات المرسلة من المستخدم
    request_data = request.get_json()

    # التحقق من وجود البيانات
    if not request_data:
        return {
            "error": "No request data was provided."
        }, 400

    # الحصول على Dataset ID
    dataset_id = request_data.get("dataset_id")

    # الحصول على الأعمدة المختارة
    selected_columns = request_data.get(
        "selected_columns"
    )

    # الحصول على الأهداف التحليلية المختارة (Quick Examples / Goals)
    selected_goals = (
        request_data.get("selected_goals")
        or request_data.get("quick_examples")
        or []
    )

    # التحقق من وجود Dataset ID
    if dataset_id is None:
        return {
            "error": "dataset_id is required."
        }, 400

    # التحقق من وجود الأعمدة المختارة
    if not selected_columns:
        return {
            "error": "selected_columns is required."
        }, 400

    # التحقق من أن الأعمدة المختارة عبارة عن قائمة
    if not isinstance(selected_columns, list):
        return {
            "error": "selected_columns must be a list."
        }, 400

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

    # التحقق من إمكانية قراءة Dataset
    if dataframe is None:
        return {
            "error": "Could not read dataset."
        }, 400

    # التحقق من صحة الأعمدة المختارة
    report = saved_inspection(dataset.file_path)
    roles_by_column = inspection_analysis_roles(report)
    validation_result = (
        validate_columns_from_inspection(report, selected_columns)
        if report is not None else validate_selected_columns(dataframe, selected_columns)
    )

    # إرجاع الخطأ إذا كان هناك عمود غير موجود
    if not validation_result["is_valid"]:
        return {
            "error": (
                "One or more selected columns "
                "do not exist."
            ),
            "invalid_columns": (
                validation_result["invalid_columns"]
            )
        }, 400

    # الحصول على سياق البيانات الخاص بالـAI
    context = get_analysis_context(
        dataset.file_path,
        selected_columns,
        dataframe=dataframe,
        roles_by_column=roles_by_column,
    )

    # توليد توصية التحليل والتحقق منها مع Fallback
    goal_errors = []
    try:
        rec_result = generate_ai_analysis_recommendation(
            context=context,
            dataframe=dataframe,
            selected_columns=selected_columns,
            selected_goals=selected_goals,
            goal_errors=goal_errors,
            roles_by_column=roles_by_column,
        )
    except ValueError as error:
        return {"error": str(error)}, 400

    return {
        "dataset_id": dataset_id,
        "selected_columns": selected_columns,
        "recommended_analysis_type": rec_result["recommended_analysis_type"],
        "backend_analysis_type": rec_result["backend_analysis_type"],
        "reason": rec_result["reason"],
        "compatible_analysis_types": rec_result["compatible_analysis_types"],
        "recommendation_source": rec_result["recommendation_source"],
        "goal_errors": goal_errors,
    }, 200


# استقبال نوع التحليل الذي اختاره المستخدم والتحقق منه
@analysis_bp.route(
    "/analysis/select-type",
    methods=["POST"]
)
@jwt_required()
def select_analysis_type():

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # الحصول على البيانات المرسلة من المستخدم
    request_data = request.get_json()

    # التحقق من وجود البيانات
    if not request_data:
        return {
            "error": "No request data was provided."
        }, 400

    # الحصول على البيانات المطلوبة
    dataset_id = request_data.get("dataset_id")
    selected_columns = request_data.get(
        "selected_columns"
    )
    analysis_type = request_data.get(
        "analysis_type"
    )

    # التحقق من وجود Dataset ID
    if dataset_id is None:
        return {
            "error": "dataset_id is required."
        }, 400

    # التحقق من وجود الأعمدة المختارة
    if not selected_columns:
        return {
            "error": "selected_columns is required."
        }, 400

    # التحقق من أن الأعمدة المختارة عبارة عن قائمة
    if not isinstance(selected_columns, list):
        return {
            "error": "selected_columns must be a list."
        }, 400

    # التحقق من وجود نوع التحليل
    if not analysis_type:
        return {
            "error": "analysis_type is required."
        }, 400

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

    # إرجاع الخطأ إذا كان هناك عمود غير موجود
    if not validation_result["is_valid"]:
        return {
            "error": (
                "One or more selected columns "
                "do not exist."
            ),
            "invalid_columns": (
                validation_result["invalid_columns"]
            )
        }, 400

    # التحقق من أن نوع التحليل مناسب للأعمدة المختارة
    analysis_validation = validate_analysis_type(
        dataframe,
        selected_columns,
        analysis_type
    )

    # إرجاع الخطأ إذا كان نوع التحليل غير مناسب
    if not analysis_validation["is_valid"]:
        return {
            "error": (
                "The selected analysis type "
                "is not supported for these columns."
            ),
            "supported_analysis_types": (
                analysis_validation[
                    "supported_analysis_types"
                ]
            )
        }, 400

    return {
        "message": (
            "Analysis type selected successfully."
        ),
        "dataset_id": dataset_id,
        "selected_columns": selected_columns,
        "analysis_type": analysis_type
    }, 200


# تنفيذ التحليل المختار
# ثم الحصول على توصية الـAI للـVisualization
# ثم تنفيذ ثلاثة رسوم بيانية موصى بها من الـAI
# ثم الحصول على AI Explanation وحفظ جلسة التحليل

def explanation_column_roles(dataframe, blocked_columns=()):
    return {column: get_quick_goal_column_role(dataframe.iloc[:, index])
            for index, column in enumerate(dataframe.columns) if column not in blocked_columns}


def explain_verified_results(evidence, column_roles=None, timings=None):
    if any(not group.get("facts") for group in evidence):
        print("[AI Explanation] Fallback: saved evidence does not include structured facts")
        return extract_explanation_components(None, evidence=evidence)
    prompt = build_ai_explanation_prompt(evidence=evidence, column_roles=column_roles)
    provider_started = perf_counter()
    response, error = get_ai_explanation(prompt, timeout=30.0, max_retries=0)
    if timings is not None:
        timings["gemini"] = (perf_counter() - provider_started) * 1000
    if error or not response:
        print("[AI Explanation] Fallback: provider failed or returned no response (see provider diagnostic)")
    return extract_explanation_components(
        None if error else response, evidence=evidence, column_roles=column_roles,
        require_supported_next_step=True,
    )


@analysis_bp.route(
    "/analysis/execute",
    methods=["POST"]
)
@jwt_required()
def execute_analysis():

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # الحصول على البيانات المرسلة من المستخدم
    request_data = request.get_json()

    # التحقق من وجود البيانات
    if not request_data:
        return {
            "error": "No request data was provided."
        }, 400

    # الحصول على البيانات المطلوبة
    dataset_id = request_data.get("dataset_id")

    selected_columns = request_data.get(
        "selected_columns"
    )

    trend_intervals = request_data.get("trend_intervals", {})
    if not isinstance(trend_intervals, dict):
        return {"error": "trend_intervals must be an object."}, 400

    analysis_type = request_data.get(
        "analysis_type"
    )

    # الحصول على الأهداف التحليلية المختارة إن وجدت
    selected_goals = (
        request_data.get("selected_goals")
        or request_data.get("quick_examples")
        or []
    )

    # التحقق من وجود Dataset ID
    if dataset_id is None:
        return {
            "error": "dataset_id is required."
        }, 400

    # التحقق من وجود الأعمدة المختارة
    if not selected_columns:
        return {
            "error": "selected_columns is required."
        }, 400

    # التحقق من أن الأعمدة المختارة عبارة عن قائمة
    if not isinstance(selected_columns, list):
        return {
            "error": "selected_columns must be a list."
        }, 400

    # التحقق من وجود نوع التحليل
    if not analysis_type:
        return {
            "error": "analysis_type is required."
        }, 400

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
    analysis_file_path = dataset.file_path
    project_id = request_data.get("project_id")
    if project_id is not None:
        if not isinstance(project_id, str):
            return {"error": "Invalid project ID."}, 400
        project = Project.query.filter_by(id=project_id, user_id=user_id, dataset_id=dataset.id).first()
        if project is None:
            return {"error": "Project not found."}, 404
        analysis_file_path = project.dataset_path

    dataframe = read_saved_dataset(analysis_file_path)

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

    # إرجاع الخطأ إذا كان هناك عمود غير موجود
    if not validation_result["is_valid"]:
        return {
            "error": (
                "One or more selected columns "
                "are invalid."
            ),
            "invalid_columns": (
                validation_result["invalid_columns"]
            )
        }, 400

    # التحقق من أن نوع التحليل مناسب للأعمدة المختارة
    try:
        selected_goals = validate_selected_goals(dataframe, selected_columns, selected_goals, goal_errors=[])
    except ValueError as error:
        return {"error": str(error)}, 400

    analysis_columns = selected_columns
    matching_goal = None
    if selected_goals:
        analysis_option = request_data.get("analysis_option")
        matching_goal = next((
            goal for goal in selected_goals
            if ANALYSIS_ID_TO_BACKEND_TYPE[goal["analysis_type"]] == analysis_type
            and (analysis_option is None or goal["analysis_type"] == analysis_option)
        ), None)
        if matching_goal is None:
            return {"error": "The selected analysis type does not match any selected Quick Example."}, 400
        analysis_columns = matching_goal["columns"]
    elif request_data.get("analysis_option") == "trend" and analysis_type == "comparative":
        roles = explanation_column_roles(dataframe[selected_columns])
        date_column = next((column for column in selected_columns if roles.get(column) == "datetime"), None)
        measure_column = next((column for column in selected_columns if roles.get(column) == "numeric"), None)
        if date_column is None or measure_column is None:
            return {"error": "Trend analysis requires a date column and a numeric measure."}, 400
        analysis_columns = [date_column, measure_column]

    analysis_validation = validate_analysis_type(dataframe, analysis_columns, analysis_type)

    # إرجاع الخطأ إذا كان نوع التحليل غير مناسب
    if not analysis_validation["is_valid"]:
        return {
            "error": (
                "The selected analysis type "
                "is not supported for these columns."
            ),
            "supported_analysis_types": (
                analysis_validation[
                    "supported_analysis_types"
                ]
            )
        }, 400

    # توحيد Missing Values في نسخة من البيانات
    dataframe = prepare_analysis_data(dataframe, selected_columns)

    # تنفيذ التحليل المختار
    if analysis_type == "descriptive":

        result = execute_descriptive_analysis(
            dataframe,
            analysis_columns
        )

    elif analysis_type == "comparative":

        result = execute_comparative_analysis(
            dataframe,
            analysis_columns,
            trend_intervals,
            matching_goal["label"] if matching_goal else None,
        )

    elif analysis_type == "relationship":

        result = execute_relationship_analysis(
            dataframe,
            analysis_columns
        )

    elif analysis_type == "distribution":

        result = execute_distribution_analysis(
            dataframe,
            analysis_columns
        )

    elif analysis_type == "outlier":

        result = execute_outlier_analysis(
            dataframe,
            analysis_columns
        )

    else:

        return {
            "error": (
                "This analysis type has "
                "not been implemented yet."
            )
        }, 501

    if analysis_type in ("comparative", "distribution") and result.get("error"):
        return result, 400

    # Multi-goal execution: when user specified analytical goals / quick examples,
    # execute dedicated statistical analysis and build goal-aligned charts
    goal_results = []
    if selected_goals and isinstance(selected_goals, list) and len(selected_goals) > 0:
        primary_goal = matching_goal
        if matching_goal and matching_goal["analysis_type"] == "comparison" and result.get("is_temporal"):
            primary_goal = None
        goal_results = execute_multi_goal_analysis(
            dataframe, selected_goals, trend_intervals, primary_goal, result
        )
        if goal_results:
            result["goal_results"] = goal_results
            excluded = dataframe.attrs.get("excluded_columns", ())
            result["unselected_columns"] = [
                column for column in dataframe.columns if column not in selected_columns and column not in excluded
            ]

    # تنفيذ الرسوم البيانية المحددة من الأهداف التحليلية أولاً إن وجدت
    chart_column_counts = {}

    def chart_is_compatible(columns, analysis_kind, chart_kind):
        # Counts apply only to this prepared dataframe and column selection.
        scope = tuple(columns)
        if scope not in chart_column_counts:
            chart_column_counts[scope] = visualization_column_counts(dataframe, columns)
        return validate_visualization_for_analysis(
            dataframe, columns, analysis_kind, chart_kind, column_counts=chart_column_counts[scope]
        )["is_valid"]

    charts_results = []
    if goal_results:
        for g in goal_results:
            g_type = g["analysis_type"]
            g_cols = g["columns"]
            g_label = g["label"]
            validation_type = "comparative" if g_type in {"trend", "proportion"} else g_type

            if g_type == "proportion":
                pref_viz = "stacked_proportional_bar"
                options = [pref_viz]
            elif g_type == "trend":
                pref_viz = "line_chart"
                options = ["line_chart", "area_chart", "step_line_chart"]
            elif g_type == "comparative":
                pref_viz = "vertical_bar_chart"
                options = ["vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart"]
            elif g_type == "relationship":
                pref_viz = "scatter_plot_with_trendline"
                options = ["scatter_plot_with_trendline"]
            elif g_type == "distribution":
                pref_viz = "frequency_histogram"
                options = ["frequency_histogram", "box_plot", "density_area_curve"]
            else:
                pref_viz = "donut_chart"
                options = ["donut_chart", "pie_chart", "frequency_bar_chart"]
                if not chart_is_compatible(g_cols, validation_type, pref_viz):
                    pref_viz = "frequency_bar_chart"

            if g_type == "proportion":
                viz_res, viz_err = g["result"], g["result"].get("error")
            elif g_type == "trend":
                viz_res, viz_err = build_trend_chart(g["result"], pref_viz)
            elif g_type == "comparative" and not g["result"].get("is_temporal"):
                viz_res, viz_err = build_comparative_chart(g["result"], pref_viz)
            else:
                viz_res, viz_err = execute_visualization(dataframe, g_cols, pref_viz)
            if not viz_err and viz_res:
                charts_results.append({
                    "chart_id": len(charts_results) + 1,
                    "goal_id": g["goal_id"],
                    "purpose": g_label,
                    "reason": f"Visualization for {g_label}",
                    "selected_columns": g_cols,
                    "analysis_type": validation_type if g_type == "proportion" else g_type,
                    "visualization_options": [
                        option for option in options
                        if option == pref_viz or chart_is_compatible(g_cols, validation_type, option)
                    ],
                    "selected_visualization": pref_viz,
                    "visualization": viz_res
                })

    # إذا كانت الأهداف التحليلية المختارة قد حددت الرسوم البيانية المطلوبة بنجاح،
    # نتجاوز طلب توصيات الرسوم من الذكاء الاصطناعي (AI) لتسريع التنفيذ
    if not charts_results and result.get("is_temporal"):
        visualization, error = build_trend_chart(result, "line_chart")
        if not error:
            charts_results.append({
                "chart_id": 1,
                "purpose": f'{result["measure_column"]} over time',
                "reason": f'Grouped by {result["grouping_column"]}',
                "selected_columns": [visualization["x_column"], visualization["y_column"]],
                "analysis_type": "trend",
                "visualization_options": list(CHART_SWITCH_GROUPS[0]),
                "selected_visualization": "line_chart",
                "visualization": visualization,
            })

    defer_insights = bool(request_data.get("defer_insights", False))
    if not charts_results:
        visualization_recommendation, error = None, None
        if not defer_insights:
            context = get_analysis_context(analysis_file_path, analysis_columns, dataframe=dataframe)
            prompt = build_visualization_recommendation_prompt(context, analysis_type)
            visualization_recommendation, error = get_ai_visualization_recommendation(prompt)

        # Progressive requests build validated charts without a provider round trip.
        if error or not visualization_recommendation:
            visualization_recommendation = recommend_fallback_visualizations(
                dataframe,
                analysis_columns,
                analysis_type
            )

        # دمج الرسوم البيانية المتطابقة واختيار الرسوم المناسبة ديناميكيًا (منع تكرار نفس النتيجة)
        raw_charts = visualization_recommendation.get("charts", [])
        consolidated_charts = []
        seen_scopes = {}

        for chart in raw_charts:
            options = chart.get("visualization_options", [])
            if not options:
                continue

            # فحص جميع الخيارات الصالحة لهذا الرسم
            valid_options = []
            for opt in options:
                if chart_is_compatible(analysis_columns, analysis_type, opt) and opt not in valid_options:
                    valid_options.append(opt)

            if not valid_options:
                continue

            # تحديد الرسم الافتراضي الأنسب حسب نوع التحليل والهدف
            purpose_lower = str(chart.get("purpose", "")).lower()
            default_viz = None

            if "line_chart" in valid_options:
                default_viz = "line_chart"
            elif "vertical_bar_chart" in valid_options:
                default_viz = "vertical_bar_chart"
            elif "frequency_bar_chart" in valid_options and ("frequency" in purpose_lower or "count" in purpose_lower or "overview" in purpose_lower):
                default_viz = "frequency_bar_chart"
            elif "donut_chart" in valid_options and ("share" in purpose_lower or "proportion" in purpose_lower or "donut" in purpose_lower):
                default_viz = "donut_chart"
            elif "pie_chart" in valid_options:
                default_viz = "pie_chart"
            elif "donut_chart" in valid_options:
                default_viz = "donut_chart"
            elif "frequency_bar_chart" in valid_options:
                default_viz = "frequency_bar_chart"
            elif "frequency_histogram" in valid_options:
                default_viz = "frequency_histogram"
            elif "box_plot" in valid_options:
                default_viz = "box_plot"
            elif "scatter_plot_with_trendline" in valid_options:
                default_viz = "scatter_plot_with_trendline"
            else:
                default_viz = valid_options[0]

            switch_group = next(
                (group for group in CHART_SWITCH_GROUPS if default_viz in group),
                (default_viz,),
            )
            valid_options = [option for option in valid_options if option in switch_group]

            # تحديد النطاق التحليلي لمنع تكرار بطاقات متعددة لنفس المتغير والتحليل
            cols_key = "_".join(str(c) for c in sorted(analysis_columns))
            if default_viz in ["frequency_bar_chart", "pie_chart", "donut_chart"]:
                scope_key = f"cat_dist_{cols_key}"
            elif default_viz in ["line_chart", "area_chart", "step_line_chart"]:
                scope_key = f"trend_{cols_key}"
            elif default_viz in ["vertical_bar_chart", "horizontal_bar_chart", "lollipop_chart"]:
                scope_key = f"comparison_{cols_key}"
            elif default_viz in ["scatter_plot_with_trendline", "bubble_chart"]:
                scope_key = f"correlation_{cols_key}"
            elif default_viz in ["frequency_histogram", "density_area_curve"]:
                scope_key = f"distribution_{cols_key}"
            elif default_viz in ["box_plot"]:
                scope_key = f"box_{cols_key}"
            else:
                scope_key = f"{default_viz}_{cols_key}"

            # إذا وُجد رسم سابق بنفس النطاق تماماً، يتم دمجه كخيار تبديل بدلاً من إنشاء بطاقة مكررة
            if scope_key in seen_scopes:
                existing_idx = seen_scopes[scope_key]
                existing = consolidated_charts[existing_idx]
                merged_opts = list(dict.fromkeys(existing["visualization_options"] + valid_options))
                existing["visualization_options"] = merged_opts
                if len(chart.get("purpose", "")) > len(existing.get("purpose", "")):
                    existing["purpose"] = chart["purpose"]
                    existing["reason"] = chart.get("reason", existing.get("reason", ""))
            else:
                seen_scopes[scope_key] = len(consolidated_charts)
                consolidated_charts.append({
                    "chart_id": len(consolidated_charts) + 1,
                    "purpose": chart.get("purpose", f"Insight #{len(consolidated_charts) + 1}"),
                    "reason": chart.get("reason", "Analytical breakdown"),
                    "visualization_options": valid_options,
                    "selected_visualization": default_viz
                })

        for c_chart in consolidated_charts:
            sel_viz = c_chart["selected_visualization"]
            visualization_result, visualization_error = execute_visualization(
                dataframe,
                analysis_columns,
                sel_viz
            )

            if visualization_error or not visualization_result:
                print(f"[Analysis Execute] Chart {c_chart['chart_id']} ({sel_viz}) execution skipped: {visualization_error}")
                continue

            charts_results.append({
                "chart_id": c_chart["chart_id"],
                "purpose": c_chart["purpose"],
                "reason": c_chart["reason"],
                "selected_columns": [
                    visualization_result["category_column"], visualization_result["value_column"]
                ] if "category_column" in visualization_result and "value_column" in visualization_result else analysis_columns,
                "analysis_type": analysis_type,
                "visualization_options": c_chart["visualization_options"],
                "selected_visualization": sel_viz,
                "visualization": visualization_result
            })

    # A comparison can also receive a separate share-of-total chart without Quick Examples.
    if not goal_results and analysis_type == "comparative" and any(
        chart["selected_visualization"] == "stacked_proportional_bar" for chart in charts_results
    ):
        for chart in charts_results:
            kind = chart["selected_visualization"]
            if kind == "stacked_proportional_bar":
                goal_type, stats = "proportion", chart["visualization"]
            elif kind in CHART_SWITCH_GROUPS[1]:
                goal_type, stats = "comparative", result.copy()
            else:
                continue
            chart["goal_id"] = f"goal_{chart['chart_id']}"
            goal_results.append({
                "goal_id": chart["goal_id"], "label": chart["purpose"], "columns": chart["selected_columns"],
                "analysis_type": goal_type, "result": stats,
            })
        result["goal_results"] = goal_results

    visualization_recommendation = {
        "dataset_signature": chart_dataset_signature(analysis_file_path),
        "charts": [
            {
                key: value for key, value in chart.items()
                if key != "visualization" or chart["selected_visualization"] in (
                    *CHART_SWITCH_GROUPS[0], *CHART_SWITCH_GROUPS[1], "stacked_proportional_bar"
                )
            }
            for chart in charts_results
        ]
    }

    evidence = prepare_explanation_evidence(analysis_type, analysis_columns, result)
    evidence[0]["selection"] = {
        "selected_columns": selected_columns,
        "selected_analysis": matching_goal["analysis_type"] if matching_goal else evidence[0]["analysis"],
        "selected_goals": [goal.get("label") for goal in selected_goals or [] if isinstance(goal, dict)],
    }
    for group in evidence:
        group["chart_purposes"] = list(dict.fromkeys(
            chart["purpose"] for chart in charts_results
            if chart.get("purpose") and chart.get("goal_id") == group.get("goal_id")
        ))
    inspection = saved_inspection(analysis_file_path) or {}
    filled_counts = inspection.get("cleaning_counts", {}).get("columns", {})
    filled_columns = {
        column for index, column in enumerate(dataframe.columns, 1)
        if filled_counts.get(f"{column} (column {index})", {}).get("filled", 0) > 0
    }
    for group in evidence:
        filled = [column for column in group["columns"] if column in filled_columns]
        if filled:
            group["filled_columns"] = filled
    column_roles = explanation_column_roles(
        dataframe, [
            *inspection.get("analysis_blocked_columns", ()), *inspection.get("excluded_columns", ())
        ] if inspection else analysis_blocked_columns(dataframe)
    )

    if defer_insights:
        explanation_components = {"summary": "", "insights": [], "recommended_action": "", "explanation_source": None}
        ai_explanation = ""
    else:
        explanation_components = explain_verified_results(evidence, column_roles)
        ai_explanation = format_explanation_text(explanation_components)
    explanation_source = explanation_components["explanation_source"]

    analysis_session = AnalysisSession(
        user_id=user_id,
        dataset_id=dataset_id,
        analysis_type=analysis_type,
        selected_columns=selected_columns,
        visualization_recommendation={**visualization_recommendation, "explanation_evidence": evidence,
                                       "export_dataset_path": analysis_file_path,
                                       "export_record_count": len(dataframe),
                                       "explanation_column_roles": column_roles},
        ai_explanation=ai_explanation
    )

    # حفظ جلسة التحليل في قاعدة البيانات
    db.session.add(analysis_session)
    db.session.commit()

    # إرجاع نتيجة التحليل والرسوم البيانية والشرح المنظم مع مصدر الشرح
    return {
        "dataset_id": dataset_id,
        "analysis_session_id": analysis_session.id,
        "selected_columns": selected_columns,
        "analysis_type": analysis_type,
        "result": result,
        "explanation_source": explanation_source,
        "summary_source": explanation_components.get("summary_source"),
        "ai_explanation": ai_explanation,
        "summary": explanation_components["summary"],
        "insights": explanation_components["insights"],
        "recommended_action": explanation_components["recommended_action"],
        "recommended_action_source": explanation_components.get("recommended_action_source"),
        "visualization_recommendation": visualization_recommendation,
        "charts": charts_results,
        "insights_pending": defer_insights
    }, 200


# توليد شروحات وتحليلات الذكاء الاصطناعي (Gemini) بشكل غير متزامن
@analysis_bp.route(
    "/analysis/generate-insights",
    methods=["POST"]
)
@jwt_required()
def generate_analysis_insights():
    started = perf_counter()
    timings = {}
    user_id = int(get_jwt_identity())
    request_data = request.get_json() or {}

    analysis_session_id = request_data.get("analysis_session_id")
    if not analysis_session_id:
        return {"error": "analysis_session_id is required."}, 400

    analysis_session = (
        db.session.query(AnalysisSession)
        .filter_by(id=analysis_session_id, user_id=user_id)
        .first()
    )
    if not analysis_session:
        return {"error": "Analysis session not found."}, 404

    analysis_type = analysis_session.analysis_type
    selected_columns = analysis_session.selected_columns
    dataset_id = analysis_session.dataset_id

    session_metadata = analysis_session.visualization_recommendation or {}
    evidence = session_metadata.get("explanation_evidence")
    column_roles = session_metadata.get("explanation_column_roles") or {}
    if evidence and not column_roles:
        dataset = get_dataset_for_user(dataset_id, user_id)
        dataframe = read_saved_dataset(dataset.file_path) if dataset else None
        if dataframe is not None:
            column_roles = explanation_column_roles(dataframe, analysis_blocked_columns(dataframe))
    # Older sessions have chart scopes instead of saved explanation evidence.
    if not evidence:
        dataset = get_dataset_for_user(dataset_id, user_id)
        if not dataset:
            return {"error": "Dataset not found."}, 404
        dataframe = read_saved_dataset(dataset.file_path)
        if dataframe is None:
            return {"error": "Could not read dataset."}, 400
        dataframe = prepare_analysis_data(dataframe, selected_columns)

        if analysis_type == "descriptive":
            result = execute_descriptive_analysis(dataframe, selected_columns)
        elif analysis_type == "comparative":
            result = execute_comparative_analysis(dataframe, selected_columns)
        elif analysis_type == "relationship":
            result = execute_relationship_analysis(dataframe, selected_columns)
        elif analysis_type == "distribution":
            result = execute_distribution_analysis(dataframe, selected_columns)
        elif analysis_type == "outlier":
            result = execute_outlier_analysis(dataframe, selected_columns)
        else:
            return {"error": "Unsupported analysis type."}, 400

        goals = [
            {"label": chart["purpose"], "columns": chart["selected_columns"]}
            for chart in session_metadata.get("charts", [])
            if chart.get("goal_id") and chart.get("selected_columns") and chart.get("purpose")
        ]
        if goals:
            result["goal_results"] = execute_multi_goal_analysis(dataframe, goals)
        evidence = prepare_explanation_evidence(analysis_type, selected_columns, result)
        column_roles = explanation_column_roles(dataframe, analysis_blocked_columns(dataframe))

    explanation_components = explain_verified_results(evidence, column_roles, timings)
    explanation_source = explanation_components["explanation_source"]
    ai_explanation = format_explanation_text(explanation_components)

    try:
        analysis_session.ai_explanation = ai_explanation
        db.session.commit()
    except Exception as db_err:
        db.session.rollback()
        print(f"[Generate Insights] Failed to commit ai_explanation: {db_err}")

    total_ms = (perf_counter() - started) * 1000
    provider_ms = timings.get("gemini", 0.0)
    return {
        "analysis_session_id": analysis_session_id,
        "explanation_source": explanation_source,
        "summary_source": explanation_components.get("summary_source"),
        "ai_explanation": ai_explanation,
        "summary": explanation_components["summary"],
        "insights": explanation_components["insights"],
        "recommended_action": explanation_components["recommended_action"],
        "recommended_action_source": explanation_components.get("recommended_action_source"),
        "insights_pending": False
    }, 200, {"Server-Timing": f"gemini;dur={provider_ms:.1f}, local;dur={total_ms - provider_ms:.1f}"}



# تنفيذ Visualization اختارها المستخدم
# لأحد الرسوم البيانية الثلاثة
@analysis_bp.route(
    "/analysis/visualization",
    methods=["POST"]
)
@jwt_required()
def execute_selected_visualization():

    # الحصول على معرف المستخدم من JWT
    user_id = int(get_jwt_identity())

    # الحصول على البيانات المرسلة من المستخدم
    request_data = request.get_json()

    # التحقق من وجود البيانات
    if not request_data:
        return {
            "error": "No request data was provided."
        }, 400

    # الحصول على البيانات المطلوبة
    analysis_session_id = request_data.get(
        "analysis_session_id"
    )

    chart_id = request_data.get("chart_id")

    visualization_type = request_data.get(
        "visualization_type"
    )

    # التحقق من وجود رقم جلسة التحليل
    if (
        not isinstance(analysis_session_id, int)
        or isinstance(analysis_session_id, bool)
        or analysis_session_id <= 0
    ):
        return {
            "error": "A valid analysis_session_id is required."
        }, 400

    # التحقق من رقم الرسم البياني
    if (
        not isinstance(chart_id, int)
        or isinstance(chart_id, bool)
        or chart_id not in [1, 2, 3]
    ):
        return {
            "error": "chart_id must be 1, 2, or 3."
        }, 400

    # التحقق من وجود نوع الـVisualization
    if (
        not isinstance(visualization_type, str)
        or not visualization_type.strip()
    ):
        return {
            "error": "visualization_type is required."
        }, 400

    # البحث عن جلسة التحليل الخاصة بالمستخدم
    analysis_session = AnalysisSession.query.filter_by(
        id=analysis_session_id,
        user_id=user_id
    ).first()

    # التحقق من وجود جلسة التحليل
    if analysis_session is None:
        return {
            "error": "Analysis session not found."
        }, 404

    # استرجاع بيانات التحليل المحفوظة
    dataset_id = analysis_session.dataset_id

    # استرجاع شرح الذكاء الاصطناعي المحفوظ
    ai_explanation = analysis_session.ai_explanation

    visualization_recommendation = (
        analysis_session.visualization_recommendation
    )

    # التحقق من صحة توصيات الـVisualization المحفوظة
    if not isinstance(visualization_recommendation, dict):
        return {
            "error": "Invalid visualization recommendations."
        }, 500

    # استرجاع قائمة الرسوم البيانية الموصى بها
    charts = visualization_recommendation.get(
        "charts",
        []
    )

    # التحقق من أن قائمة الرسوم صحيحة
    if not isinstance(charts, list):
        return {
            "error": "Invalid chart recommendations."
        }, 500

    # البحث عن الرسم المطلوب
    chart = next(
        (
            item for item in charts
            if (
                isinstance(item, dict)
                and item.get("chart_id") == chart_id
            )
        ),
        None
    )

    # التحقق من وجود الرسم ضمن التوصيات
    if chart is None:
        return {
            "error": "Chart not found in analysis recommendations."
        }, 404

    selected_columns = chart.get("selected_columns")
    analysis_type = chart.get("analysis_type")
    if not selected_columns or not analysis_type:
        return {"error": "Run the analysis again to switch charts for this session."}, 409
    validation_type = "comparative" if analysis_type == "trend" else analysis_type

    # استرجاع الخيارات الأصلية لهذا الرسم
    visualization_options = chart.get(
        "visualization_options",
        []
    )

    # التحقق من صحة قائمة الخيارات المحفوظة
    if (
        not isinstance(visualization_options, list)
        or not 1 <= len(visualization_options) <= 3
    ):
        return {
            "error": "Invalid visualization options."
        }, 500

    # التحقق من أن الخيار المختار ضمن توصيات هذا الرسم
    if visualization_type not in visualization_options:
        return {
            "error": (
                "The selected visualization "
                "is not among this chart's recommended options."
            )
        }, 400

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

    original_chart = chart.get("visualization")
    original_type = chart.get("selected_visualization")
    chart_file_path = visualization_recommendation.get("export_dataset_path", dataset.file_path)
    shares_data = any(
        original_type in group and visualization_type in group
        for group in CHART_SWITCH_GROUPS[:2]
    )
    saved_signature = visualization_recommendation.get("dataset_signature")
    if shares_data and original_chart and saved_signature and saved_signature == chart_dataset_signature(chart_file_path):
        return {
            "analysis_session_id": analysis_session_id,
            "dataset_id": dataset_id,
            "chart_id": chart_id,
            "analysis_type": analysis_type,
            "visualization_type": visualization_type,
            "visualization": {**original_chart, "visualization_type": visualization_type},
            "ai_explanation": ai_explanation,
        }, 200

    # قراءة Dataset
    dataframe = read_saved_dataset(
        chart_file_path
    )

    # التحقق من إمكانية قراءة Dataset
    if dataframe is None:
        return {
            "error": "Could not read dataset."
        }, 400

    # التحقق من صحة الأعمدة
    validation_result = validate_selected_columns(
        dataframe,
        selected_columns
    )

    # إرجاع الخطأ إذا كان هناك عمود غير موجود
    if not validation_result["is_valid"]:
        return {
            "error": (
                "One or more selected columns "
                "are invalid."
            ),
            "invalid_columns": (
                validation_result["invalid_columns"]
            )
        }, 400

    # التحقق من أن نوع التحليل مناسب للأعمدة
    analysis_validation = validate_analysis_type(
        dataframe,
        selected_columns,
        validation_type
    )
    dataframe = prepare_analysis_data(dataframe, selected_columns)

    # إرجاع الخطأ إذا كان نوع التحليل غير مناسب
    if not analysis_validation["is_valid"]:
        return {
            "error": (
                "The selected analysis type "
                "is not supported for these columns."
            ),
            "supported_analysis_types": (
                analysis_validation[
                    "supported_analysis_types"
                ]
            )
        }, 400

    # التحقق من أن الـVisualization مناسبة
    # لنوع التحليل والأعمدة المختارة
    visualization_validation = (
        validate_visualization_for_analysis(
            dataframe,
            selected_columns,
            validation_type,
            visualization_type
        )
    )

    # إرجاع الخطأ إذا كانت الـVisualization غير مناسبة
    if not visualization_validation["is_valid"]:
        return {
            "error": (
                "The selected visualization "
                "is not suitable for this analysis."
            ),
            "details": (
                visualization_validation["error"]
            )
        }, 400

    # توحيد Missing Values
    # تنفيذ الـVisualization
    if visualization_type in CHART_SWITCH_GROUPS[0] and chart.get("visualization"):
        visualization_result = {**chart["visualization"], "visualization_type": visualization_type}
        visualization_error = None
    else:
        visualization_result, visualization_error = (
            execute_visualization(
                dataframe,
                selected_columns,
                visualization_type
            )
        )

    # التعامل مع خطأ التنفيذ
    if visualization_error:
        return {
            "error": (
                "Could not execute the "
                "selected visualization."
            ),
            "details": visualization_error
        }, 400

    # إرجاع نتيجة الـVisualization
    return {
        "analysis_session_id": analysis_session_id,
        "dataset_id": dataset_id,
        "chart_id": chart_id,
        "analysis_type": analysis_type,
        "visualization_type": visualization_type,
        "visualization": visualization_result,
        "ai_explanation": ai_explanation
    }, 200

# تصدير رسم بياني بصيغة PNG
@analysis_bp.route("/analysis/export/png", methods=["POST"])
@jwt_required()
def export_visualization_png():
    return export_storyboard("png")


@analysis_bp.route("/analysis/export/pdf", methods=["POST"])
@jwt_required()
def export_analysis_pdf():
    return export_storyboard("pdf")


def export_storyboard(file_format):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or type(payload.get("analysis_session_id")) is not int:
        return {"error": "A valid analysis_session_id is required."}, 400

    user_id = int(get_jwt_identity())
    session = AnalysisSession.query.filter_by(id=payload["analysis_session_id"], user_id=user_id).first()
    if session is None:
        return {"error": "Analysis session not found."}, 404
    dataset = get_dataset_for_user(session.dataset_id, user_id)
    if dataset is None:
        return {"error": "Dataset not found."}, 404

    metadata = session.visualization_recommendation or {}
    selections = payload.get("charts")
    legacy_request = "charts" not in payload
    if legacy_request:
        selections = [{"chart_id": payload.get("chart_id"), "visualization_type": payload.get("visualization_type")}]
    single_png = file_format == "png" and payload.get("single_chart") is True
    if single_png and (not isinstance(selections, list) or len(selections) != 1):
        return {"error": "Select exactly one chart for an individual download."}, 400

    metrics = payload.get("metrics", [])
    narrative = payload.get("narrative", {"summary": session.ai_explanation or ""})
    if file_format == "pdf" and (
        not isinstance(metrics, list) or any(not isinstance(metric, dict) for metric in metrics)
        or not isinstance(narrative, dict) or not isinstance(narrative.get("findings", []), list)
        or any(not isinstance(finding, dict) for finding in narrative.get("findings", []))
    ):
        return {"error": "Invalid Storyboard report content."}, 400

    try:
        charts = resolve_export_charts(metadata, selections, metadata.get("export_dataset_path", dataset.file_path),
                                       require_all=not legacy_request and not single_png)
        if file_format == "png":
            return send_file(combine_chart_images(charts, payload.get("palette")), mimetype="image/png",
                             as_attachment=True, download_name="DataNarrator_Charts.png")
        rendered = list(render_export_charts(charts, payload.get("palette"), for_pdf=True))
        count = metadata.get("export_record_count", payload.get("record_count"))
        report = generate_pdf_report(dataset.file_name, session.created_at, metrics, rendered, narrative, record_count=count)
        return send_file(report, mimetype="application/pdf",
                         as_attachment=True, download_name="DataNarrator_Report.pdf")
    except ValueError as error:
        return {"error": str(error)}, 400
