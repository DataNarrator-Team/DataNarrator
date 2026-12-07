import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from flask import Flask
from flask_jwt_extended import JWTManager
from sqlalchemy import event, text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import generate_password_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database.account_migration import migrate_accounts
from database.database import db
from models.account_deletion import AccountDeletion
from models.analysis_session import AnalysisSession
from models.dataset import Dataset
from models.project import Project
from models.user import User
from routes.admin_routes import admin_bp
from routes.auth_routes import auth_bp, password_reset_signer
from routes.dataset_routes import dataset_bp
from routes.settings_routes import settings_bp
from services.auth_service import account_token_revoked


class AdminAccountTests(unittest.TestCase):
    password = "Isolated@123"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.uploads = self.root / "uploads"
        self.uploads.mkdir()
        self.account_files = patch("services.account_service.Path.cwd", return_value=self.root)
        self.account_files.start()
        self.addCleanup(self.account_files.stop)
        self.start_app()
        self.addCleanup(self.dispose_app)
        with self.app.app_context():
            db.create_all()
            for name, role in (("original", "admin"), ("ordinary", "user"), ("other", "user"), ("staff", "user")):
                db.session.add(User(username=name, email=name + "@example.test", role=role,
                                    password=generate_password_hash(self.password)))
            db.session.commit()
            self.ids = {user.username: user.id for user in User.query.all()}
        with self.app.app_context():
            migrate_accounts()
        self.root_token = self.sign_in("original")
        self.user_token = self.sign_in("ordinary")
        self.staff_token = self.sign_in("staff")
        self.assertEqual(self.patch_role("staff", "admin", self.root_token).status_code, 200)

    def start_app(self):
        if hasattr(self, "app"):
            self.dispose_app()
        self.app = Flask(__name__, root_path=str(self.root))
        self.app.config.update(TESTING=True, JWT_SECRET_KEY="isolated-admin-test-key-at-least-32-bytes",
                               SQLALCHEMY_DATABASE_URI="sqlite:///" + str(self.root / "accounts.db"))
        db.init_app(self.app)
        jwt = JWTManager(self.app)
        jwt.token_in_blocklist_loader(account_token_revoked)
        with self.app.app_context():
            @event.listens_for(db.engine, "connect")
            def enforce_foreign_keys(connection, _):
                connection.execute("PRAGMA foreign_keys=ON")
        for blueprint in (admin_bp, auth_bp, settings_bp, dataset_bp):
            self.app.register_blueprint(blueprint)
        self.client = self.app.test_client()

    def dispose_app(self):
        with self.app.app_context():
            db.engine.dispose()

    def login_response(self, name):
        return self.client.post("/login", json={"login": name, "password": self.password})

    def sign_in(self, name):
        response = self.login_response(name)
        self.assertEqual(response.status_code, 200, response.get_json())
        return {"Authorization": "Bearer " + response.get_json()["access_token"]}

    def patch_role(self, name, role, headers):
        return self.client.patch(f"/admin/users/{self.ids[name]}", headers=headers, json={"role": role})

    def account_request(self, headers):
        return self.client.delete("/settings/account", headers=headers, json={"current_password": self.password})

    def decision(self, headers, request_id, action):
        return self.client.post(f"/admin/deletion-requests/{request_id}/{action}", headers=headers)

    def add_owned_data(self, name, shared=None):
        user_id = self.ids[name]
        paths = [self.uploads / f"{name}-{suffix}.csv" for suffix in ("dataset", "project", "export")]
        for path in paths:
            path.write_text("Market,Sales\nEast,42\n", encoding="utf-8")
        images = self.uploads / "profile_images"
        images.mkdir(exist_ok=True)
        photo = images / f"{name}.png"
        photo.write_bytes(b"test")
        with self.app.app_context():
            user = db.session.get(User, user_id)
            user.profile_image = photo.name
            dataset = Dataset(user_id=user_id, file_name=paths[0].name, file_path=str(shared or paths[0]))
            db.session.add(dataset)
            db.session.flush()
            session = AnalysisSession(user_id=user_id, dataset_id=dataset.id, analysis_type="descriptive",
                                      selected_columns=["Sales"], ai_explanation="Test report",
                                      visualization_recommendation={"export_dataset_path": str(paths[2])})
            db.session.add(session)
            db.session.flush()
            db.session.add(Project(id=str(uuid4()), user_id=user_id, dataset_id=dataset.id,
                                   analysis_session_id=session.id, name="Test project",
                                   dataset_name=paths[0].name, dataset_path=str(paths[1]), snapshot={}))
            db.session.commit()
        return [*paths, photo]

    def assert_account_records(self, name, count):
        with self.app.app_context():
            uid = self.ids[name]
            self.assertEqual(db.session.get(User, uid) is not None, bool(count))
            for model in (Dataset, Project, AnalysisSession):
                self.assertEqual(model.query.filter_by(user_id=uid).count(), count, model)

    def test_roles_survive_restart_and_old_tokens_follow_stored_permissions(self):
        self.add_owned_data("ordinary")
        self.assertEqual(self.client.get("/admin/users", headers=self.user_token).status_code, 403)
        self.assertEqual(self.patch_role("ordinary", "admin", self.user_token).status_code, 403)
        self.assertEqual(self.patch_role("ordinary", "admin", self.staff_token).status_code, 403)
        new_user = {"username": "new-admin", "email": "new-admin@example.test",
                    "password": self.password, "role": "admin"}
        self.assertEqual(self.client.post("/admin/users", headers=self.staff_token, json=new_user).status_code, 403)
        created = self.client.post("/admin/users", headers=self.root_token, json=new_user)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.get_json()["user"]["role"], "admin")
        self.assertEqual(self.patch_role("staff", "user", self.staff_token).status_code, 403)
        self.assertEqual(self.patch_role("ordinary", "admin", self.root_token).get_json()["user"]["role"], "admin")
        self.assertEqual(self.client.get("/admin/users", headers=self.user_token).status_code, 200)
        self.start_app()
        with self.app.app_context():
            migrate_accounts()
        self.assertEqual(self.login_response("ordinary").get_json()["role"], "admin")
        self.assertEqual(self.client.get("/settings/profile", headers=self.user_token).get_json()["profile"]["role"], "admin")
        path = f"/admin/users/{self.ids['ordinary']}"
        self.assertEqual(self.client.patch(path, headers=self.staff_token, json={"display_name": "Blocked"}).status_code, 403)
        self.assertEqual(self.patch_role("original", "user", self.root_token).status_code, 403)
        self.assertEqual(self.patch_role("ordinary", "super_admin", self.root_token).status_code, 403)
        self.assertEqual(self.patch_role("ordinary", "user", self.root_token).status_code, 200)
        self.assertEqual(self.client.get("/admin/users", headers=self.user_token).status_code, 403)
        self.assert_account_records("ordinary", 1)

    def test_pending_rejection_revokes_old_sessions_and_preserves_data(self):
        paths = self.add_owned_data("ordinary")
        with self.app.app_context():
            user = db.session.get(User, self.ids["ordinary"])
            reset = f"{user.id}." + password_reset_signer(user.password, user.session_key).dumps(user.id)
        self.assertEqual(self.account_request(self.user_token).status_code, 200)
        self.assertEqual(self.account_request(self.user_token).status_code, 401)
        self.assertEqual(self.login_response("ordinary").status_code, 401)
        self.assertEqual(self.client.get(f"/dataset/{self.ids['ordinary']}/preview", headers=self.user_token).status_code, 401)
        self.assertEqual(self.client.post("/reset-password", json={"token": reset, "password": "Changed@123"}).status_code, 400)
        self.assert_account_records("ordinary", 1)
        self.start_app()
        request_list = self.client.get("/admin/deletion-requests", headers=self.staff_token).get_json()["requests"]
        self.assertEqual(len(request_list), 1)
        request_id = request_list[0]["id"]
        self.assertEqual(self.decision(self.staff_token, request_id, "reject").status_code, 200)
        self.assertEqual(self.decision(self.root_token, request_id, "reject").status_code, 409)
        self.assertEqual(self.client.get("/settings/profile", headers=self.user_token).status_code, 401)
        self.assertEqual(self.login_response("ordinary").status_code, 200)
        self.assertEqual(self.client.post("/reset-password", json={"token": reset, "password": "Changed@123"}).status_code, 400)
        self.assertTrue(all(path.exists() for path in paths))
        self.assert_account_records("ordinary", 1)
        self.assertEqual(self.account_request(self.sign_in("ordinary")).status_code, 200)
        self.assertEqual(self.decision(self.root_token, request_id, "approve").status_code, 409)
        new_id = next(row["id"] for row in self.client.get("/admin/deletion-requests", headers=self.root_token)
                      .get_json()["requests"] if row["status"] == "pending")
        self.assertEqual(self.decision(self.root_token, new_id, "reject").status_code, 200)

    def test_approval_and_admin_deletion_only_remove_owned_records(self):
        paths = self.add_owned_data("ordinary")
        shared = paths[0]
        other_paths = self.add_owned_data("other", shared=shared)
        admin_paths = self.add_owned_data("staff")
        self.assertEqual(self.account_request(self.user_token).status_code, 200)
        request_id = self.client.get("/admin/deletion-requests", headers=self.root_token).get_json()["requests"][0]["id"]
        self.assertEqual(self.decision(self.staff_token, request_id, "approve").status_code, 200)
        self.assertEqual(self.decision(self.root_token, request_id, "approve").status_code, 409)
        self.assert_account_records("ordinary", 0)
        self.assertTrue(shared.exists() and all(path.exists() for path in other_paths))
        self.assertFalse(any(path.exists() for path in paths[1:]))
        self.assert_account_records("other", 1)
        self.assertEqual(self.login_response("ordinary").status_code, 401)
        self.assertEqual(self.account_request(self.staff_token).status_code, 403)
        self.assertEqual(self.account_request(self.root_token).status_code, 403)
        for name in ("staff", "original"):
            url = f"/admin/users/{self.ids[name]}"
            self.assertEqual(self.client.delete(url, headers=self.staff_token).status_code, 403)
        self.assertEqual(self.client.delete(f"/admin/users/{self.ids['original']}", headers=self.root_token).status_code, 403)
        self.assertEqual(self.client.delete(f"/admin/users/{self.ids['staff']}", headers=self.root_token).status_code, 200)
        self.assert_account_records("staff", 0)
        self.assertFalse(any(path.exists() for path in admin_paths))
        self.assertEqual(self.login_response("staff").status_code, 401)
        self.assertEqual(self.client.get("/admin/users", headers=self.staff_token).status_code, 401)
        self.assertTrue(shared.exists() and all(path.exists() for path in other_paths))
        self.assert_account_records("other", 1)

    def test_failed_approval_rolls_back_and_is_retryable(self):
        paths = self.add_owned_data("ordinary")
        self.assertEqual(self.account_request(self.user_token).status_code, 200)
        request_id = self.client.get("/admin/deletion-requests", headers=self.staff_token).get_json()["requests"][0]["id"]
        with patch.object(db.session, "commit", side_effect=SQLAlchemyError("test commit failure")):
            self.assertEqual(self.decision(self.staff_token, request_id, "approve").status_code, 503)
        self.assertTrue(all(path.exists() for path in paths))
        self.assert_account_records("ordinary", 1)
        with self.app.app_context():
            self.assertEqual(db.session.get(AccountDeletion, request_id).status, "pending")
        self.assertEqual(self.decision(self.root_token, request_id, "approve").status_code, 200)

    def test_migration_adds_fields_to_legacy_database_in_place(self):
        with self.app.app_context():
            with db.engine.begin() as connection:
                connection.execute(text("DROP TABLE account_deletions"))
                connection.execute(text("DROP TABLE users"))
                connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY, role VARCHAR(20), password VARCHAR(255))"))
                connection.execute(text("INSERT INTO users VALUES (7, 'admin', 'original-hash'), (8, 'user', 'other-hash')"))
            migrate_accounts()
            migrate_accounts()
            rows = db.session.execute(text("SELECT id, role, password, is_active, session_key FROM users ORDER BY id")).all()
            self.assertEqual([tuple(row) for row in rows], [(7, "super_admin", "original-hash", 1, ""),
                                                          (8, "user", "other-hash", 1, "")])
