import os
import smtplib
import ssl
from email.message import EmailMessage
from threading import Lock
from time import monotonic

from flask import Blueprint, current_app, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import generate_password_hash
from database.database import db
from models.user import User

from services.auth_service import (
    create_user,
    save_user_to_database,
    find_user_by_username_or_email,
    verify_user_password,
    create_access_token_for_user
)


auth_bp = Blueprint("auth", __name__)
reset_email_requests = {}
reset_email_lock = Lock()


def allow_reset_email(user_id):
    now = monotonic()
    with reset_email_lock:
        for expired in [key for key, expiry in reset_email_requests.items() if expiry <= now]:
            del reset_email_requests[expired]
        if user_id in reset_email_requests or len(reset_email_requests) >= 30:
            return False
        reset_email_requests[user_id] = now + 60
        return True


def password_reset_signer(password_hash, session_key=""):
    return URLSafeTimedSerializer(
        current_app.config["JWT_SECRET_KEY"], salt=f"password-reset:{password_hash}:{session_key}"
    )


@auth_bp.post("/forgot-password")
def request_password_reset():
    data = request.get_json(silent=True)
    email = data.get("email") if isinstance(data, dict) else None
    if not isinstance(email, str) or len(email) > 150 or email.count("@") != 1 or any(
        char.isspace() for char in email
    ) or not all(email.split("@")):
        return {"message": "Enter the email address registered to your account."}, 400

    host = os.getenv("RESET_SMTP_HOST")
    sender = os.getenv("RESET_SMTP_EMAIL")
    password = os.getenv("RESET_SMTP_PASSWORD")
    site = os.getenv("RESET_SITE_URL", "").rstrip("/")
    if not all((host, sender, password, site)):
        return {"message": "Password reset email is unavailable. Please try again later."}, 503

    message = "If the email is registered, a password reset link will be sent."
    users = User.query.filter(func.lower(User.email) == email.lower()).limit(2).all()
    if len(users) == 1 and users[0].is_active and allow_reset_email(users[0].id):
        user = users[0]
        token = password_reset_signer(user.password, user.session_key).dumps(user.id)
        mail = EmailMessage()
        mail["From"] = sender
        mail["To"] = user.email
        mail["Subject"] = "Reset your DataNarrator password"
        mail.set_content(f"Open this link within 30 minutes to reset your password:\n\n"
                         f"{site}/reset-password#{user.id}.{token}\n\n"
                         "If you did not request this, you can ignore this message.")
        try:
            with smtplib.SMTP_SSL(host, 465, timeout=8, context=ssl.create_default_context()) as smtp:
                smtp.login(sender, password)
                smtp.send_message(mail)
        except (OSError, smtplib.SMTPException):
            current_app.logger.warning("Password reset email delivery failed")
    return {"message": message}


@auth_bp.post("/reset-password")
def reset_password():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return {"message": "A valid reset link and new password are required."}, 400
    token, password = data.get("token"), data.get("password")
    if not isinstance(password, str) or not 6 <= len(password) <= 128 or not password.strip():
        return {"message": "Use a password of 6–128 characters."}, 400
    invalid = {"message": "This reset link is invalid or expired. Request a new link."}
    if not isinstance(token, str) or len(token) > 512:
        return invalid, 400
    user_id, _, signature = token.partition(".")
    if not user_id.isascii() or not user_id.isdecimal() or len(user_id) > 10 or int(user_id) > 2147483647:
        return invalid, 400
    user = db.session.get(User, int(user_id))
    if user is None or not user.is_active:
        return invalid, 400
    try:
        if password_reset_signer(user.password, user.session_key).loads(signature, max_age=1800) != user.id:
            return invalid, 400
    except BadData:
        return invalid, 400
    try:
        changed = db.session.execute(
            update(User).where(User.id == user.id, User.password == user.password,
                               User.is_active.is_(True), User.session_key == user.session_key)
            .values(password=generate_password_hash(password))
        ).rowcount
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return {"message": "Password could not be updated. Please try again."}, 503
    if not changed:
        return invalid, 400
    return {"message": "Password updated. You can now log in."}


# تسجيل مستخدم جديد
@auth_bp.route("/register", methods=["POST"])
def register_user():
    # استقبال بيانات التسجيل والتحقق من صيغة JSON
    user_data = request.get_json(silent=True)

    if not isinstance(user_data, dict):
        return {"message": "A valid JSON object is required."}, 400

    # استخراج الحقول المطلوبة
    username = user_data.get("username")
    email = user_data.get("email")
    password = user_data.get("password")

    # التحقق من أن الحقول نصوص
    if not all(
        isinstance(value, str)
        for value in (username, email, password)
    ):
        return {
            "message": "Username, email, and password must be text."
        }, 400

    # إزالة المسافات الزائدة من اسم المستخدم والبريد
    username = username.strip()
    email = email.strip()

    # منع الحقول الفارغة
    if not username or not email or not password.strip():
        return {
            "message": "Username, email, and password are required."
        }, 400

    # التحقق المبدئي من صيغة البريد الإلكتروني
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        return {"message": "Invalid email address."}, 400
    if len(username) > 100 or len(email) > 150 or not 6 <= len(password) <= 128:
        return {"message": "Use a valid username and email and a password of 6–128 characters."}, 400
    if User.query.filter_by(email=email).first() is not None:
        return {"message": "This email is already registered."}, 409

    # إنشاء بيانات المستخدم وحفظ الحساب
    prepared_user = create_user(username, email, password)

    try:
        saved_user = save_user_to_database(
            prepared_user["username"], prepared_user["email"], prepared_user["password"]
        )
    except IntegrityError:
        db.session.rollback()
        return {"message": "This email is already registered."}, 409

    return {
        "message": "User registered successfully",
        "user_id": saved_user.id
    }, 201

# تسجيل دخول المستخدم
@auth_bp.route("/login", methods=["POST"])
def login_user():
    user_data = request.get_json(silent=True)
    if not isinstance(user_data, dict):
        return {"message": "A valid JSON object is required."}, 400
    login = user_data.get("login")
    password = user_data.get("password")
    if not isinstance(login, str) or not login.strip() or not isinstance(password, str) or not password:
        return {"message": "Login and password are required."}, 400

    login_value = login.strip()
    user = find_user_by_username_or_email(login_value)

    if user is None:
        if "@" in login_value:
            return {
                "message": "No account found with this email address."
            }, 401
        return {
            "message": "No account found with this username."
        }, 401

    password_is_correct = verify_user_password(
        password,
        user.password
    )

    if not password_is_correct:
        return {
            "message": "Invalid login or password."
        }, 401

    # إنشاء رمز دخول للمستخدم
    if not user.is_active:
        return {"message": "Your account is deactivated while your deletion request is under review."}, 401
    access_token = create_access_token_for_user(user)

    return {
    "message": "Login successful",
    "access_token": access_token,
    "user_id": user.id,
    "role": user.role
    }, 200

# اختبار حماية المسار باستخدام JWT
@auth_bp.route("/profile", methods=["GET"])
@jwt_required()  # معناها لاتسمح لهذا ال Route بالعمل الا اذا كان الطلب يحتوي على JWT coorect 
def get_user_profile():
    user_id = get_jwt_identity()

    return {
        "message": "Access granted",
        "user_id": user_id
    }, 200
