from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import generate_password_hash

from database.database import db
from models.account_deletion import AccountDeletion
from models.dataset import Dataset
from models.user import User
from services.account_service import permanently_delete_account

admin_bp = Blueprint("admin", __name__)


def current_admin():
    user = db.session.get(User, int(get_jwt_identity()))
    return user if user and user.is_active and user.role in ("admin", "super_admin") else None


def can_manage(actor, target):
    return target.role == "user" or (actor.role == "super_admin" and target.role == "admin")


def user_details(user, pending=None):
    return {
        "id": user.id, "username": user.username, "email": user.email, "role": user.role,
        "display_name": user.display_name or user.username,
        "status": "active" if user.is_active else "deletion_requested",
        "deletion_request_id": pending.id if pending else None,
        "deletion_requested_at": pending.requested_at.isoformat() if pending else None,
    }


@admin_bp.get("/admin/users")
@jwt_required()
def get_all_users():
    actor = current_admin()
    if not actor:
        return {"error": "Admin access required."}, 403
    users = User.query if actor.role == "super_admin" else User.query.filter(
        db.or_(User.role == "user", User.id == actor.id))
    pending = {item.user_id: item for item in AccountDeletion.query.filter_by(status="pending")}
    counts = dict(db.session.query(Dataset.user_id, db.func.count(Dataset.id)).group_by(Dataset.user_id).all())
    return {"users": [{**user_details(user, pending.get(user.id)), "datasets_count": counts.get(user.id, 0)}
                      for user in users.order_by(User.id)]}


def account_fields(data, *, create=False):
    keys = ("username", "email", "password") if create else ("display_name", "email")
    values = {key: data.get(key) for key in keys}
    if any(not isinstance(value, str) or not value.strip() for value in values.values()):
        return None
    for key in keys:
        if key != "password":
            values[key] = values[key].strip()
    email = values["email"]
    if len(email) > 150 or email.count("@") != 1 or "." not in email.split("@")[1] or not email.split("@")[0]:
        return None
    if create and (len(values["username"]) > 100 or not 6 <= len(values["password"]) <= 128):
        return None
    if not create and len(values["display_name"]) > 150:
        return None
    return values


@admin_bp.post("/admin/users")
@jwt_required()
def add_user():
    actor = current_admin()
    if not actor:
        return {"error": "Admin access required."}, 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"error": "A valid JSON object is required."}, 400
    role = data.get("role", "user")
    if role != "user" and (role != "admin" or actor.role != "super_admin"):
        return {"error": "Only the Super Admin can assign Admin privileges."}, 403
    fields = account_fields(data, create=True)
    display_name = data.get("display_name")
    if not fields or (display_name is not None and (not isinstance(display_name, str) or len(display_name) > 150)):
        return {"error": "Enter a valid name, email, and password."}, 400
    if User.query.filter_by(username=fields["username"]).first():
        return {"error": "Username already exists."}, 409
    fields["password"] = generate_password_hash(fields["password"])
    user = User(**fields, role=role, display_name=display_name.strip() if display_name else None)
    try:
        db.session.add(user)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return {"error": "Email already exists."}, 409
    except SQLAlchemyError:
        db.session.rollback()
        return {"error": "User could not be created."}, 503
    return {"message": "User created successfully.", "user": user_details(user)}, 201


@admin_bp.route("/admin/users/<int:target_user_id>", methods=["GET", "PATCH", "DELETE"])
@jwt_required()
def manage_user(target_user_id):
    actor = current_admin()
    if not actor:
        return {"error": "Admin access required."}, 403
    target = User.query.filter_by(id=target_user_id).with_for_update().first() if request.method != "GET" else db.session.get(User, target_user_id)
    if not target:
        return {"error": "User not found."}, 404
    if not can_manage(actor, target):
        return {"error": "You cannot manage this administrator account."}, 403
    if request.method == "GET":
        return {"user": user_details(target, AccountDeletion.query.filter_by(user_id=target.id, status="pending").first())}
    if not target.is_active:
        return {"error": "Review the pending deletion request first."}, 409
    if request.method == "DELETE":
        try:
            changed = db.session.execute(
                update(User).where(User.id == target.id, User.role == target.role, User.is_active.is_(True))
                .values(is_active=False)
            ).rowcount
            if not changed:
                db.session.rollback()
                return {"error": "This account changed. Refresh and try again."}, 409
        except SQLAlchemyError:
            db.session.rollback()
            return {"error": "The account could not be permanently deleted."}, 503
        return permanently_delete_account(target)

    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data or set(data) - {"role", "display_name", "email"}:
        return {"error": "Provide valid account details or a role."}, 400
    changes = {}
    if "role" in data:
        if actor.role != "super_admin" or data["role"] not in ("admin", "user"):
            return {"error": "Only the Super Admin can assign or remove Admin privileges."}, 403
        changes["role"] = data["role"]
    if "display_name" in data or "email" in data:
        fields = account_fields({"display_name": data.get("display_name", target.display_name or target.username),
                                 "email": data.get("email", target.email)})
        if not fields:
            return {"error": "Enter a valid display name and email."}, 400
        changes.update(fields)
    try:
        changed = db.session.execute(
            update(User).where(User.id == target.id, User.role == target.role, User.is_active.is_(True)).values(**changes)
        ).rowcount
        if not changed:
            db.session.rollback()
            return {"error": "This account changed. Refresh and try again."}, 409
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return {"error": "Email already exists."}, 409
    except SQLAlchemyError:
        db.session.rollback()
        return {"error": "Account changes could not be saved."}, 503
    return {"message": "Account updated.", "user": user_details(target)}


@admin_bp.get("/admin/deletion-requests")
@jwt_required()
def list_deletion_requests():
    if not current_admin():
        return {"error": "Admin access required."}, 403
    rows = db.session.query(AccountDeletion, User).outerjoin(User, AccountDeletion.user_id == User.id)
    return {"requests": [{
        "id": item.id, "status": item.status, "timestamp": item.requested_at.isoformat(),
        "username": user.username if user else "", "email": user.email if user else "",
        "userDisplayName": (user.display_name or user.username) if user else "Deleted account",
    } for item, user in rows.order_by(AccountDeletion.requested_at.desc())]}


@admin_bp.post("/admin/deletion-requests/<request_id>/<action>")
@jwt_required()
def resolve_deletion_request(request_id, action):
    if not current_admin():
        return {"error": "Admin access required."}, 403
    if action not in ("approve", "reject"):
        return {"error": "Unknown deletion decision."}, 400
    item = db.session.get(AccountDeletion, request_id)
    if not item:
        return {"error": "Deletion request not found."}, 404
    if item.status != "pending":
        return {"error": "This request has already been resolved."}, 409
    user = User.query.filter_by(id=item.user_id).with_for_update().first()
    if not user or user.role != "user" or user.is_active:
        return {"error": "Only pending regular-user requests can be reviewed."}, 409
    try:
        changed = db.session.execute(
            update(AccountDeletion).where(AccountDeletion.id == request_id, AccountDeletion.status == "pending")
            .values(status="approved" if action == "approve" else "rejected")
        ).rowcount
        if not changed:
            db.session.rollback()
            return {"error": "This request has already been resolved."}, 409
        if action == "approve":
            return permanently_delete_account(user)
        user.is_active = True
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return {"error": "The deletion request could not be resolved."}, 503
    return {"message": "Deletion request rejected. The account can log in again."}
