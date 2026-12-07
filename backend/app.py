
import os
from datetime import timedelta
from dotenv import load_dotenv
from sqlalchemy import text

from flask import Flask
from flask_jwt_extended import JWTManager

from routes.auth_routes import auth_bp
from database.database import db
from database.account_migration import migrate_accounts
from services.auth_service import account_token_revoked
from services.uat_service import configure_uat
from models.user import User
from models.dataset import Dataset
from models.analysis_session import AnalysisSession

from routes.dataset_routes import dataset_bp
from routes.analysis_routes import analysis_bp
from routes.settings_routes import settings_bp
from routes.admin_routes import admin_bp
from routes.project_routes import project_bp


# تحميل متغيرات البيئة من ملف .env في المجلد الرئيسي للمشروع
load_dotenv(
    os.path.join(os.path.dirname(__file__), "..", ".env")
)

# التأكد من وجود الإعدادات المطلوبة قبل التشغيل (رسالة واضحة بدل خطأ غامض لاحقًا)
if not os.getenv("JWT_SECRET_KEY") or not os.getenv("DATABASE_URL"):
    raise RuntimeError(
        "Set JWT_SECRET_KEY and DATABASE_URL in the .env file (see .env.example)."
    )

app = Flask(__name__)
public_uat = os.getenv("DATANARRATOR_UAT") == "1"
if public_uat:
    configure_uat(app)

# إعداد JWT
app.config["JWT_SECRET_KEY"] = os.getenv("JWT_SECRET_KEY")

# مدة صلاحية تسجيل الدخول بالساعات (افتراضيًا 8 ساعات بدل 15 دقيقة الافتراضية في المكتبة)
token_hours = float(os.getenv("JWT_ACCESS_TOKEN_HOURS", "8"))
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=token_hours)

jwt = JWTManager(app)
jwt.token_in_blocklist_loader(account_token_revoked)
print("JWT is ready")

# إعداد الاتصال بقاعدة بيانات Supabase
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

print(
    "DATABASE URL loaded:",
    bool(app.config["SQLALCHEMY_DATABASE_URI"])
)

db.init_app(app)

# تسجيل المسارات
app.register_blueprint(auth_bp)
app.register_blueprint(dataset_bp)
app.register_blueprint(analysis_bp)
app.register_blueprint(settings_bp)
app.register_blueprint(admin_bp)
app.register_blueprint(project_bp)


# اختبار الاتصال وإنشاء الجداول في Supabase
with app.app_context():
    db.session.execute(text("SELECT 1"))
    print("Supabase connection successful!")

    db.create_all()
    migrate_accounts(os.getenv("DATANARRATOR_SUPER_ADMIN_ID"))
    print("Database tables created successfully!")
    
# طباعة جميع المسارات المسجلة في التطبيق
print(app.url_map)

if __name__ == "__main__":
    # وضع التصحيح (debug) يعمل فقط عند ضبط FLASK_DEBUG=1 أثناء التطوير
    app.run(host="127.0.0.1", debug=not public_uat and os.getenv("FLASK_DEBUG") == "1")
