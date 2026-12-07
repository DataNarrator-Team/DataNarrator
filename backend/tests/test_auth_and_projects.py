from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token
from sqlalchemy.exc import SQLAlchemyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database.database import db
from models.dataset import Dataset
from models.user import User
from routes.analysis_routes import analysis_bp
from routes.auth_routes import auth_bp
from routes.dataset_routes import dataset_bp, remove_replaced_dataset
from routes.project_routes import project_bp


class AuthAndProjectTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "sales.csv"
        self.path.write_text("Region,Revenue\nEast,10\nWest,20\nEast,30\nWest,40\n", encoding="utf-8")
        self.app = Flask(__name__)
        self.app.config.update(TESTING=True, JWT_SECRET_KEY="isolated-project-testing-32-byte-key",
                               SQLALCHEMY_DATABASE_URI="sqlite://")
        JWTManager(self.app)
        db.init_app(self.app)
        for blueprint in (auth_bp, project_bp, dataset_bp, analysis_bp):
            self.app.register_blueprint(blueprint)
        with self.app.app_context():
            db.create_all()
        self.client = self.app.test_client()
        self.owner = self.register_login("owner")
        self.other = self.register_login("other")
        with self.app.app_context():
            self.owner_id = User.query.filter_by(username="owner").one().id
            dataset = Dataset(user_id=self.owner_id, file_name=self.path.name, file_path=str(self.path))
            db.session.add(dataset)
            db.session.commit()
            self.dataset_id = dataset.id

    def register_login(self, username):
        payload = {"username": username, "email": f"{username}@example.test", "password": "Example@123"}
        registration = self.client.post("/register", json=payload)
        self.assertEqual(registration.status_code, 201, registration.get_json())
        login = self.client.post("/login", json={"login": username, "password": payload["password"]})
        self.assertEqual(login.status_code, 200, login.get_json())
        self.assertNotIn("password", login.get_json())
        return {"Authorization": "Bearer " + login.get_json()["access_token"]}

    def test_password_reset_delivers_one_use_link(self):
        settings = {
            "RESET_SMTP_HOST": "smtp.example.test",
            "RESET_SMTP_EMAIL": "reset@example.test",
            "RESET_SMTP_PASSWORD": "test-only",
            "RESET_SITE_URL": "http://localhost:3000",
        }
        with patch.dict("os.environ", settings), patch("routes.auth_routes.reset_email_requests", {}), \
                patch("routes.auth_routes.smtplib.SMTP_SSL") as smtp:
            response = self.client.post("/forgot-password", json={"email": "owner@example.test"})
            unknown = self.client.post("/forgot-password", json={"email": "unknown@example.test"})
            repeat = self.client.post("/forgot-password", json={"email": "owner@example.test"})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json(), unknown.get_json())
            self.assertEqual(response.get_json(), repeat.get_json())
            deliver = smtp.return_value.__enter__.return_value.send_message
            deliver.assert_called_once()
            mail = deliver.call_args.args[0]
            self.assertEqual(mail["To"], "owner@example.test")
            token = mail.get_content().split("http://localhost:3000/reset-password#", 1)[1].split()[0]

        payload = {"token": token, "password": "NewExample@123"}
        self.assertEqual(self.client.post("/reset-password", json={**payload, "token": token + "."}).status_code, 400)
        self.assertEqual(self.client.post("/reset-password", json=payload).status_code, 200)
        self.assertEqual(self.client.post("/reset-password", json=payload).status_code, 400)
        self.assertEqual(self.client.post("/login", json={"login": "owner", "password": "Example@123"}).status_code, 401)
        self.assertEqual(self.client.post("/login", json={"login": "owner", "password": payload["password"]}).status_code, 200)

    def test_authentication(self):
        with self.app.app_context():
            self.assertNotEqual(db.session.get(User, self.owner_id).password, "Example@123")
            expired = create_access_token(identity=str(self.owner_id), expires_delta=timedelta(seconds=-1))
        self.assertEqual(self.client.post("/login", json={}).status_code, 400)
        self.assertEqual(self.client.post("/login", json={"login": "owner", "password": "wrong"}).status_code, 401)
        self.assertEqual(self.client.post("/register", json={
            "username": "duplicate", "email": "owner@example.test", "password": "Example@123",
        }).status_code, 409)
        self.assertEqual(self.client.get("/projects").status_code, 401)
        self.assertEqual(self.client.get("/projects", headers={"Authorization": "Bearer " + expired}).status_code, 401)
        self.assertEqual(self.client.get("/profile", headers=self.owner).status_code, 200)
        self.assertEqual(self.client.get(f"/dataset/{self.dataset_id}/preview", headers=self.other).status_code, 404)

    def complete_report(self):
        columns = ["Region", "Revenue"]
        goals = [{"label": "Revenue by region", "columns": columns, "analysis_type": "comparison"}]
        execution = self.client.post("/analysis/execute", headers=self.owner, json={
            "dataset_id": self.dataset_id, "selected_columns": columns, "selected_goals": goals,
            "analysis_type": "comparative", "defer_insights": True,
        })
        self.assertEqual(execution.status_code, 200, execution.get_json())
        result = execution.get_json()
        session_id = result["analysis_session_id"]
        with patch("routes.analysis_routes.get_ai_explanation", return_value=(None, "offline test")):
            response = self.client.post("/analysis/generate-insights", headers=self.owner, json={"analysis_session_id": session_id})
        self.assertEqual(response.status_code, 200, response.get_json())
        insights = response.get_json()
        return {"analysis_session_id": session_id, "snapshot": {
            "version": 1, "dataset": {"name": self.path.name, "backendId": self.dataset_id, "columns": []},
            "cleaning": {"excludedColumns": []}, "columns": columns, "goals": goals,
            "analysisType": "comparison", "chartId": "vertical_bar", "palette": "warm", "trendIntervals": {},
            "chartSelections": {"chart-1": "vertical_bar"}, "visualizations": {},
            "metrics": [{"label": "Groups", "value": "2"}], "result": result, "insights": insights,
            "bottomLine": insights["summary"], "nextStep": insights["recommended_action"],
        }}

    def test_project_lifecycle_and_restoration(self):
        payload = self.complete_report()
        self.assertEqual(self.client.get("/projects", headers=self.owner).get_json(), {"projects": []})
        url = "/projects/" + str(uuid4())
        self.assertEqual(self.client.put(url, headers=self.other, json=payload).status_code, 404)
        self.assertEqual(self.client.put(url, headers=self.owner, json={**payload, "snapshot": {}}).status_code, 400)
        with patch.object(db.session, "commit", side_effect=SQLAlchemyError("test write failure")):
            self.assertEqual(self.client.put(url, headers=self.owner, json=payload).status_code, 503)
        for _ in range(2):
            saved = self.client.put(url, headers=self.owner, json=payload)
            self.assertEqual(saved.status_code, 200, saved.get_json())
        self.assertEqual(len(self.client.get("/projects", headers=self.owner).get_json()["projects"]), 1)
        self.assertEqual(self.client.get("/projects", headers=self.other).get_json(), {"projects": []})
        for method in ("get", "patch", "delete"):
            self.assertEqual(self.client.open(url, method=method.upper(), headers=self.other).status_code, 404)
        with patch("routes.analysis_routes.get_ai_explanation") as gemini, patch(
            "routes.analysis_routes.execute_comparative_analysis"
        ) as execute:
            for _ in range(2):
                opened = self.client.get(url, headers=self.owner).get_json()["project"]
                self.assertEqual(opened["snapshot"], payload["snapshot"])
            gemini.assert_not_called()
            execute.assert_not_called()
        self.assertEqual(self.client.patch(url, headers=self.owner, json={"name": "Renamed"}).get_json()["project"]["name"], "Renamed")
        self.assertEqual(self.client.put(url, headers=self.owner, json=payload).get_json()["project"]["name"], "Renamed")
        second = "/projects/" + str(uuid4())
        self.assertEqual(self.client.put(second, headers=self.owner, json=payload).status_code, 200)
        with self.app.app_context():
            remove_replaced_dataset(str(self.path))
        self.assertTrue(self.path.is_file())
        for file_type in ("pdf", "png"):
            with self.client.post("/analysis/export/" + file_type, headers=self.owner, json={
                "analysis_session_id": opened["snapshot"]["result"]["analysis_session_id"],
                "charts": [{"chart_id": 1, "visualization_type": "vertical_bar_chart"}],
            }) as exported:
                self.assertEqual(exported.status_code, 200)
                self.assertTrue(exported.data.startswith(b"%PDF" if file_type == "pdf" else b"\x89PNG"))
        with patch.object(db.session, "commit", side_effect=SQLAlchemyError("test delete failure")):
            self.assertEqual(self.client.delete(url, headers=self.owner).status_code, 503)
        self.assertEqual(self.client.get(url, headers=self.owner).status_code, 200)
        self.assertEqual(self.client.delete(url, headers=self.owner).status_code, 204)
        self.assertEqual(self.client.get(url, headers=self.owner).status_code, 404)
        self.assertEqual(self.client.get(second, headers=self.owner).status_code, 200)
        self.assertTrue(self.path.is_file())
