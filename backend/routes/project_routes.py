from pathlib import Path

from flask import Blueprint, current_app, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from database.database import db
from models.analysis_session import AnalysisSession
from models.project import Project
from services.dataset_service import get_dataset_for_user


project_bp = Blueprint("projects", __name__)


def project_summary(project):
    return {
        "id": project.id,
        "name": project.name,
        "dataset_name": project.dataset_name,
        "created_at": project.created_at.isoformat(),
        "updated_at": project.updated_at.isoformat(),
    }


def valid_snapshot(snapshot, session_id=None, dataset_id=None):
    if not isinstance(snapshot, dict) or snapshot.get("version") != 1:
        return False
    dataset = snapshot.get("dataset")
    result = snapshot.get("result")
    insights = snapshot.get("insights")
    return (
        isinstance(dataset, dict) and isinstance(dataset.get("name"), str)
        and isinstance(dataset.get("columns"), list)
        and (dataset_id is None or dataset.get("backendId") == dataset_id)
        and isinstance(result, dict) and isinstance(result.get("result"), dict)
        and isinstance(result.get("charts"), list) and bool(result["charts"])
        and all(isinstance(chart, dict) and isinstance(chart.get("visualization"), dict) for chart in result["charts"])
        and (session_id is None or result.get("analysis_session_id") == session_id)
        and isinstance(insights, dict) and isinstance(insights.get("summary"), str)
        and bool(insights["summary"].strip()) and isinstance(insights.get("insights"), list)
        and isinstance(insights.get("recommended_action"), str)
        and (session_id is None or insights.get("analysis_session_id") == session_id)
        and isinstance(snapshot.get("metrics"), list) and isinstance(snapshot.get("columns"), list)
        and all(isinstance(metric, dict) and isinstance(metric.get("label"), str) for metric in snapshot["metrics"])
        and isinstance(snapshot.get("goals"), list) and isinstance(snapshot.get("analysisType"), str)
        and isinstance(snapshot.get("visualizations"), dict) and isinstance(snapshot.get("chartSelections"), dict)
        and isinstance(snapshot.get("trendIntervals"), dict) and isinstance(snapshot.get("palette"), str)
        and isinstance(snapshot.get("bottomLine"), str) and isinstance(snapshot.get("nextStep"), str)
    )


def owned_project(project_id, user_id):
    return Project.query.filter_by(id=str(project_id), user_id=user_id).first()


@project_bp.get("/projects")
@jwt_required()
def list_projects():
    projects = Project.query.filter_by(user_id=int(get_jwt_identity())).order_by(Project.updated_at.desc()).all()
    return {"projects": [project_summary(project) for project in projects]}


@project_bp.get("/projects/<uuid:project_id>")
@jwt_required()
def open_project(project_id):
    project = owned_project(project_id, int(get_jwt_identity()))
    if project is None:
        return {"error": "Project not found."}, 404
    if not valid_snapshot(project.snapshot, project.analysis_session_id, project.dataset_id) or not Path(project.dataset_path).is_file():
        return {"error": "The saved report is incomplete or invalid."}, 422
    return {"project": {**project_summary(project), "snapshot": project.snapshot}}


@project_bp.put("/projects/<uuid:project_id>")
@jwt_required()
def save_project(project_id):
    user_id = int(get_jwt_identity())
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or type(payload.get("analysis_session_id")) is not int:
        return {"error": "A completed analysis session is required."}, 400
    session = AnalysisSession.query.filter_by(id=payload["analysis_session_id"], user_id=user_id).first()
    if session is None:
        return {"error": "Analysis session not found."}, 404
    dataset = get_dataset_for_user(session.dataset_id, user_id, lock=True)
    if dataset is None:
        return {"error": "Dataset not found."}, 404
    snapshot = payload.get("snapshot")
    if not session.ai_explanation or not valid_snapshot(snapshot, session.id, dataset.id):
        return {"error": "Wait until the complete report is ready before saving."}, 400

    path = (session.visualization_recommendation or {}).get("export_dataset_path")
    project = owned_project(project_id, user_id)
    if project is not None and project.dataset_id != dataset.id:
        return {"error": "This project belongs to another dataset."}, 409
    if not path or not Path(path).is_file() or (path != dataset.file_path and (not project or path != project.dataset_path)):
        return {"error": "The dataset used by this report is no longer available for saving."}, 409

    if project is None:
        project = Project(id=str(project_id), user_id=user_id, dataset_id=dataset.id,
                          name=dataset.file_name[:200], dataset_name=dataset.file_name)
        db.session.add(project)
    project.analysis_session_id = session.id
    project.dataset_path = path
    project.snapshot = snapshot
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return {"error": "The project could not be saved. Please try again."}, 409
    except SQLAlchemyError:
        return project_write_failed("save")
    return {"project": project_summary(project)}


def project_write_failed(action):
    db.session.rollback()
    current_app.logger.exception("Could not %s project", action)
    return {"error": f"Could not {action} the project. Please try again."}, 503


@project_bp.patch("/projects/<uuid:project_id>")
@jwt_required()
def rename_project(project_id):
    project = owned_project(project_id, int(get_jwt_identity()))
    if project is None:
        return {"error": "Project not found."}, 404
    payload = request.get_json(silent=True)
    name = payload.get("name") if isinstance(payload, dict) else None
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 200:
        return {"error": "Enter a project name of 1–200 characters."}, 400
    project.name = name.strip()
    try:
        db.session.commit()
    except SQLAlchemyError:
        return project_write_failed("rename")
    return {"project": project_summary(project)}


@project_bp.delete("/projects/<uuid:project_id>")
@jwt_required()
def delete_project(project_id):
    project = owned_project(project_id, int(get_jwt_identity()))
    if project is None:
        return {"error": "Project not found."}, 404
    try:
        db.session.delete(project)
        db.session.commit()
    except SQLAlchemyError:
        return project_write_failed("delete")
    return "", 204
