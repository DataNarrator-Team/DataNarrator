from pathlib import Path
from uuid import uuid4

from flask import current_app
from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError

from database.database import db
from models.account_deletion import AccountDeletion
from models.analysis_session import AnalysisSession
from models.dataset import Dataset
from models.project import Project
from models.user import User
from services.auth_service import verify_user_password


def request_account_deletion(user_id, password):
    user = db.session.get(User, user_id)
    if user is None or user.role != "user":
        return {"error": "Only regular users can request account deletion."}, 403
    if not verify_user_password(password, user.password):
        return {"error": "Current password is incorrect."}, 401
    try:
        changed = db.session.execute(
            update(User).where(User.id == user_id, User.role == "user", User.is_active.is_(True),
                               User.password == user.password, User.session_key == user.session_key)
            .values(is_active=False, session_key=uuid4().hex)
        ).rowcount
        if not changed:
            db.session.rollback()
            return {"error": "Your account changed or already has a deletion request."}, 409
        db.session.add(AccountDeletion(user_id=user_id))
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return {"error": "The deletion request could not be saved."}, 503
    return {"message": "Your account has been deactivated. Your deletion request has been submitted for review."}, 200


def account_paths(user_id, *, owned):
    def scope(model):
        return model.user_id == user_id if owned else model.user_id != user_id

    paths = db.session.scalars(db.select(Dataset.file_path).where(scope(Dataset))).all()
    paths.extend(db.session.scalars(db.select(Project.dataset_path).where(scope(Project))))
    export_path = AnalysisSession.visualization_recommendation["export_dataset_path"].as_string()
    paths.extend(db.session.scalars(db.select(export_path).where(scope(AnalysisSession))))
    image_root = Path(current_app.root_path) / "uploads" / "profile_images"
    images = db.session.scalars(db.select(User.profile_image).where(User.id == user_id if owned else User.id != user_id))
    paths.extend(image_root / image for image in images if image and Path(image).name == image)
    resolved = {Path(path).resolve() for path in paths if path}
    return resolved | {Path(f"{path}.exclusions.json") for path in resolved}


def permanently_delete_account(user):
    """Delete owned records and uploads; leave files referenced by other users alone."""
    moved = []
    try:
        user_id = user.id
        dataset_ids = db.select(Dataset.id).where(Dataset.user_id == user_id)
        session_ids = db.select(AnalysisSession.id).where(AnalysisSession.user_id == user_id)
        if (Project.query.filter(Project.user_id != user_id,
                                 db.or_(Project.dataset_id.in_(dataset_ids), Project.analysis_session_id.in_(session_ids))).first()
                or AnalysisSession.query.filter(AnalysisSession.user_id != user_id,
                                                AnalysisSession.dataset_id.in_(dataset_ids)).first()):
            db.session.rollback()
            return {"error": "This account has records referenced by another account."}, 409
        roots = ((Path.cwd() / "uploads").resolve(),
                 (Path(current_app.root_path) / "uploads").resolve())
        paths = account_paths(user_id, owned=True) - account_paths(user_id, owned=False)
        for path in paths:
            if any(root in path.parents for root in roots) and path.is_file():
                temporary = path.with_name(".deleting-" + uuid4().hex)
                path.rename(temporary)
                moved.append((path, temporary))
        Project.query.filter_by(user_id=user_id).delete()
        AnalysisSession.query.filter_by(user_id=user_id).delete()
        AccountDeletion.query.filter_by(user_id=user_id, status="rejected").delete()
        AccountDeletion.query.filter_by(user_id=user_id).update({"status": "approved", "user_id": None})
        db.session.delete(user)
        db.session.commit()
    except (OSError, SQLAlchemyError):
        db.session.rollback()
        for original, temporary in reversed(moved):
            try:
                temporary.rename(original)
            except OSError:
                current_app.logger.exception("Could not restore a staged account upload")
        return {"error": "The account could not be permanently deleted."}, 503

    cleanup_failed = False
    for _, temporary in moved:
        try:
            temporary.unlink()
        except OSError:
            cleanup_failed = True
            current_app.logger.exception("Could not remove staged upload %s", temporary)
    if cleanup_failed:
        return {"error": "The account was removed, but an uploaded file requires server cleanup."}, 503
    return {"message": "Account and its associated data were permanently deleted."}, 200
