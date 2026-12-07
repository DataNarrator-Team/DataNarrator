import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask, request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.uat_service import configure_uat


class UATServiceTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.debug = True
        configure_uat(app)
        self.app = app

        @app.post("/login")
        def login():
            return {"ok": True}

        @app.post("/dataset/upload")
        def upload():
            return {"bytes": len(request.get_data())}

        self.client = app.test_client()

    def test_debug_is_disabled_and_unauthenticated_inspection_is_blocked(self):
        self.assertFalse(self.app.debug)
        response = self.client.post("/dataset/test-upload", headers={"Origin": "https://other.example"})
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_auth_budget_expires_and_ignores_forwarded_ips(self):
        with patch("services.uat_service.monotonic", return_value=100) as clock:
            for i in range(30):
                self.assertEqual(self.client.post("/login", headers={"X-Forwarded-For": f"192.0.2.{i}"}).status_code, 200)
            rejected = self.client.post("/login")
            self.assertEqual(rejected.status_code, 429)
            self.assertGreater(int(rejected.headers["Retry-After"]), 0)
            clock.return_value = 160
            self.assertEqual(self.client.post("/login").status_code, 200)

    def test_body_limit_returns_json(self):
        response = self.client.post("/dataset/upload", data=b"x" * (8 * 1024 * 1024 + 1))
        self.assertEqual(response.status_code, 413)
        self.assertIsNotNone(response.get_json()["error"])
