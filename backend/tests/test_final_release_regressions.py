"""Regression tests for the defects fixed in the final release.

Each test uses an in-memory SQLite database and a temporary upload folder,
so no real data or accounts are touched.
"""
import io
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from flask import Flask
from flask_jwt_extended import JWTManager

from database.database import db
from models.analysis_session import AnalysisSession  # noqa: F401 (registers the table)
from models.dataset import Dataset
from models.project import Project  # noqa: F401 (registers the table)
from routes.analysis_routes import analysis_bp
from routes.auth_routes import auth_bp
from routes.dataset_routes import dataset_bp
from routes.project_routes import project_bp
from services.dataset_service import (
    calculate_missing_percentage,
    detect_missing_values,
    is_missing_value,
    read_saved_dataset,
)


def make_csv(values):
    """Build a two-column CSV with a total_spend column."""
    lines = ["customer,total_spend"]
    for number, value in enumerate(values):
        cell = f'"{value}"' if "," in value else value
        lines.append(f"c{number},{cell}")
    return "\n".join(lines) + "\n"


class CleaningApiTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.previous_folder = os.getcwd()
        os.chdir(folder.name)  # uploads/ is created inside the temporary folder
        self.addCleanup(os.chdir, self.previous_folder)

        self.app = Flask(__name__)
        self.app.config.update(
            TESTING=True,
            JWT_SECRET_KEY="final-release-regression-test-key-32b",
            SQLALCHEMY_DATABASE_URI="sqlite://",
        )
        JWTManager(self.app)
        db.init_app(self.app)
        self.app.register_blueprint(auth_bp)
        self.app.register_blueprint(dataset_bp)
        self.app.register_blueprint(analysis_bp)
        self.app.register_blueprint(project_bp)
        with self.app.app_context():
            db.create_all()
        self.client = self.app.test_client()

        account = {"username": "tester", "email": "tester@example.test",
                   "password": "Passw0rd!", "confirm_password": "Passw0rd!"}
        self.client.post("/register", json=account)
        login = self.client.post("/login", json={"login": account["email"], "password": account["password"]})
        self.headers = {"Authorization": f"Bearer {login.get_json()['access_token']}"}

    def upload(self, csv_text):
        response = self.client.post(
            "/dataset/upload", headers=self.headers, content_type="multipart/form-data",
            data={"file": (io.BytesIO(csv_text.encode()), "spend.csv")},
        )
        self.assertEqual(response.status_code, 201)
        return response.get_json()

    def apply(self, report, payload):
        payload = {**payload, "dataset_revision": report["dataset_revision"]}
        return self.client.post(f"/dataset/{report['dataset_id']}/apply-cleaning", headers=self.headers, json=payload)

    def saved_column(self, dataset_id):
        with self.app.app_context():
            dataset = db.session.get(Dataset, dataset_id)
            return read_saved_dataset(dataset.file_path)["total_spend"].tolist()

    def test_quality_rates_use_missing_and_format_cells_with_strict_threshold(self):
        dates = ["2025-01-01", "2025-01-02", "2025-01-03", "2025-01-04", "2025-01-05",
                 "2025-01-06", "2025-01-07", "18/01/2025", "2025-02-30", ""]
        for replace in (False, True):
            values = ["2025-01-18" if replace and date == "18/01/2025" else date for date in dates]
            report = self.upload("Join_Date,total_spend\n" + "".join(
                f"{date},{10 + index}\n" for index, date in enumerate(values)
            ))
            key = "Join_Date (column 1)"
            self.assertEqual(report["missing_values_by_column"][key], 2)
            self.assertEqual(report["issue_percentages"][key], 20 if replace else 30)
            self.assertEqual(report["issue_percentages"][key] > report["missing_percentage"]["threshold"], not replace)

    def test_excluded_column_stays_in_storage_and_is_blocked_from_analysis(self):
        report = self.upload("Discard,Region,total_spend\n,East,10\n,West,20\n,West,20\nKeep,East,\n")
        dataset_id = report["dataset_id"]
        url = f"/dataset/{dataset_id}"
        response = self.apply(report, {
            "excluded_columns": ["Discard (column 1)"],
            "duplicate_rows": [3],
            "strategies": {"total_spend (column 3)": "mean"},
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        cleaned = response.get_json()
        self.assertEqual((cleaned["rows"], cleaned["columns"]), (3, 3))
        self.assertEqual(cleaned["excluded_columns"], ["Discard"])
        self.assertEqual(cleaned["missing_values_by_column"]["Discard (column 1)"], 2)
        self.assertEqual(cleaned["cleaning_counts"]["duplicates_removed"], 1)
        self.assertEqual(self.saved_column(dataset_id), [10, 20, 15])
        preview = self.client.get(f"{url}/preview", headers=self.headers).get_json()
        self.assertEqual(preview["dataset_revision"], cleaned["dataset_revision"])
        self.assertEqual(preview["columns"], ["Discard", "Region", "total_spend"])
        self.assertTrue(all("Discard" in row for row in preview["rows"]))
        download = self.client.post(f"{url}/download", headers=self.headers)
        self.addCleanup(download.close)
        self.assertEqual(download.data.decode().splitlines()[0], "Discard,Region,total_spend")
        with patch("routes.dataset_routes.get_validated_ai_column_recommendation", return_value={}) as recommend:
            self.client.get(f"{url}/ai-recommend-columns", headers=self.headers)
        self.assertEqual(recommend.call_args.args[1], ["Region", "total_spend"])
        for cached in (True, False):
            with patch("routes.dataset_routes.saved_inspection", return_value=cleaned if cached else None):
                selection = self.client.post(f"{url}/select-columns", headers=self.headers, json={
                    "selected_columns": ["Discard"],
                })
            self.assertEqual(selection.status_code, 400, selection.get_json())
        analysis = {"dataset_id": dataset_id, "analysis_type": "descriptive", "defer_insights": True}
        self.assertEqual(self.client.post("/analysis/execute", headers=self.headers, json={
            **analysis, "selected_columns": ["Discard"],
        }).status_code, 400)
        execution = self.client.post("/analysis/execute", headers=self.headers, json={
            **analysis, "selected_columns": ["total_spend"],
        })
        self.assertEqual(execution.status_code, 200)
        with patch("routes.analysis_routes.get_ai_explanation", return_value=(None, "offline test")):
            insights = self.client.post("/analysis/generate-insights", headers=self.headers, json={
                "analysis_session_id": execution.get_json()["analysis_session_id"],
            })
        self.assertEqual(insights.status_code, 200)
        self.assertNotIn("Discard", insights.get_data(as_text=True))
        restored = self.apply(cleaned, {"excluded_columns": []}).get_json()
        self.assertEqual(restored["excluded_columns"], [])
        self.assertEqual(restored["column_names"], preview["columns"])

    def test_uniform_currency_offers_conversion_and_mean_is_correct(self):
        report = self.upload(make_csv(["SAR 120.50", "SAR 80.25", "", "SAR 45.10", "SAR 60.00"]))
        self.assertEqual(report["analysis_blocked_columns"], ["total_spend"])
        self.assertEqual(report["safe_currency_columns"], ["total_spend"])

        key = "total_spend (column 2)"
        response = self.apply(report, {
            "numeric_columns": [key],
            "format_decisions": {key: ["clean_currency"]},
            "strategies": {key: "mean"},
        })
        self.assertEqual(response.status_code, 200)
        # (120.50 + 80.25 + 45.10 + 60.00) / 4 = 76.4625, shown with two decimals
        self.assertEqual(self.saved_column(report["dataset_id"]), [120.5, 80.25, 76.46, 45.1, 60.0])
        self.assertEqual(response.get_json()["missing_values_by_column"], {})
        self.assertEqual(response.get_json()["analysis_blocked_columns"], [])

    def test_mean_without_conversion_is_rejected_with_visible_option_names(self):
        report = self.upload(make_csv(["SAR 120.50", "SAR 80.25", "", "SAR 45.10"]))
        response = self.apply(report, {"strategies": {"total_spend (column 2)": "mean"}})
        self.assertEqual(response.status_code, 400)
        message = response.get_json()["error"]
        self.assertIn("NaN", message)
        self.assertIn("Clean Currency & Separators", message)
        self.assertNotIn("Leave Missing", message)
        # The rejected request must not change the stored file
        self.assertEqual(self.saved_column(report["dataset_id"])[0], "SAR 120.50")

    def test_mixed_currencies_are_not_converted_and_nan_keeps_values_missing(self):
        report = self.upload(make_csv(["$120.50", "SAR 80.25", "", "€45.10", "60.00"]))
        self.assertEqual(report["analysis_blocked_columns"], ["total_spend"])
        self.assertEqual(report["safe_currency_columns"], [])

        key = "total_spend (column 2)"
        response = self.apply(report, {"strategies": {key: "normalize"}, "custom_values": {key: "NaN"}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["missing_values_by_column"], {key: 1})
        values = self.saved_column(report["dataset_id"])
        self.assertEqual(values[2], "NaN")
        self.assertEqual([values[0], values[1], values[3]], ["$120.50", "SAR 80.25", "€45.10"])

    def test_forced_currency_removal_on_mixed_values_is_rejected(self):
        report = self.upload(make_csv(["SAR 120.50", "USD 80.25", "", "45.10"]))
        key = "total_spend (column 2)"
        response = self.apply(report, {
            "numeric_columns": [key], "format_decisions": {key: ["clean_currency"]},
            "strategies": {key: "mean"},
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("same currency label", response.get_json()["error"])

    def test_consistently_labelled_amounts_can_be_cleaned_before_mean(self):
        report = self.upload(make_csv(["6400 SAR", "375 SAR", "1,800 SAR", "2,500.50 SAR", ""]))
        self.assertEqual(report["analysis_blocked_columns"], ["total_spend"])
        self.assertEqual(report["safe_currency_columns"], ["total_spend"])
        key = "total_spend (column 2)"
        response = self.apply(report, {
            "numeric_columns": [key], "format_decisions": {key: ["clean_currency"]},
            "strategies": {key: "mean"},
        })
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["analysis_blocked_columns"], [])
        self.assertEqual(self.saved_column(report["dataset_id"]), [6400, 375, 1800, 2500.5, 2768.88])

    def test_only_unsafe_measure_has_no_quick_examples_or_selectable_columns(self):
        report = self.upload("amount\n10 SAR\n12 USD\n14 SAR\n")
        self.assertEqual(report["analysis_blocked_columns"], ["amount"])
        path = f"/dataset/{report['dataset_id']}"
        response = self.client.get(path + "/quick-examples", headers=self.headers)
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["quick_examples"], [])
        response = self.client.post(path + "/select-columns", headers=self.headers,
                                    json={"selected_columns": ["amount"], "selected_goals": []})
        self.assertEqual(response.status_code, 400)

    def test_report_for_clean_single_issue_and_all_issue_datasets(self):
        clean = self.upload("name,score\nA,1\nB,2\nC,3\n")
        self.assertFalse(clean["has_issues"])

        only_missing = self.upload("name,score\nA,1\nB,\nC,3\n")
        self.assertEqual(only_missing["missing_values_by_column"], {"score (column 2)": 1})
        self.assertEqual(only_missing["invalid_formats"]["columns"], {})
        self.assertEqual(only_missing["duplicate_rows"]["total"], 0)

        all_three = self.upload("name,score\nA,1\nB,\nC,abc\nA,1\nD,4\nE,5\n")
        self.assertEqual(all_three["missing_values_by_column"], {"score (column 2)": 1})
        self.assertEqual(all_three["invalid_formats"]["columns"], {"score (column 2)": 1})
        self.assertEqual(all_three["duplicate_rows"]["total"], 1)


    def test_number_words_are_reported_and_converted(self):
        csv_text = "item,quantity\n" + "".join(f"i{n},{n}\n" for n in range(1, 120)) + "x,twelve\ny,Three\n"
        report = self.upload(csv_text)
        # Detected from all rows, even when the words are far beyond the preview
        self.assertEqual(report["word_number_columns"], {"quantity": {"original": "twelve", "number": 12}})

        key = "quantity (column 2)"
        response = self.apply(report, {"numeric_columns": [key],
                                       "format_decisions": {key: ["convert_words", "integer"]}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["invalid_formats"]["columns"], {})
        with self.app.app_context():
            dataset = db.session.get(Dataset, report["dataset_id"])
            values = read_saved_dataset(dataset.file_path)["quantity"].tolist()
        self.assertEqual(values[-2:], [12, 3])

class MissingValueRuleTests(unittest.TestCase):
    def test_final_release_missing_tokens_are_case_insensitive(self):
        tokens = ["", "null", "none", "na", "n/a", "nan", "-", "--", "unknown", "error"]
        for token in tokens:
            for variant in (token, token.upper(), f"  {token.title()}  "):
                self.assertTrue(is_missing_value(variant), variant)
        for value in ("0", "N/A value", "known", "zero"):
            self.assertFalse(is_missing_value(value), value)

    def test_threshold_flags_only_columns_above_twenty_percent(self):
        import pandas as pd
        dataframe = pd.DataFrame({
            "exactly_20": ["a", "b", "c", "d", None],
            "above_20": ["a", "b", "c", None, None],
        })
        result = calculate_missing_percentage(dataframe, detect_missing_values(dataframe))
        self.assertEqual(result["threshold"], 20)
        flagged = [item["column"] for item in result["exceeded_columns"]]
        self.assertEqual(flagged, ["above_20 (column 2)"])



class FallbackQuickExampleTests(unittest.TestCase):
    def test_fallback_prefers_money_measure_and_never_shares_days(self):
        import pandas as pd
        from services.ai_service import generate_fallback_quick_examples
        dataframe = pd.DataFrame({
            "order_date": pd.date_range("2025-01-01", periods=12, freq="MS").strftime("%Y-%m-%d"),
            "branch": ["Riyadh", "Jeddah", "Dammam"] * 4,
            "total_spend": [120.5, 80.0, 95.25, 130.0, 70.5, 99.0, 140.0, 60.0, 101.0, 150.0, 75.0, 98.0],
            "delivery_days": [1, 2, 3, 1, 2, 4, 1, 2, 3, 2, 1, 5],
        })
        examples = generate_fallback_quick_examples(dataframe=dataframe)
        self.assertTrue(1 <= len(examples) <= 3)
        for example in examples:
            self.assertNotIn("delivery_days", example["columns"], example)
        # Days cannot be added up into shares, even when they are the only measure
        days_only = dataframe.drop(columns=["total_spend", "order_date"])
        for example in generate_fallback_quick_examples(dataframe=days_only):
            self.assertNotEqual(example.get("visualization_type"), "stacked_proportional_bar")

class StartupWithoutGeminiKeyTests(unittest.TestCase):
    def test_ai_service_imports_and_falls_back_without_api_key(self):
        script = (
            "import services.ai_service as ai\n"
            "assert ai.client is None\n"
            "try:\n"
            "    ai.get_gemini_client()\n"
            "    raise SystemExit('expected an error')\n"
            "except RuntimeError as error:\n"
            "    assert 'GEMINI_API_KEY' in str(error)\n"
            "text, error = ai.get_ai_quick_examples('test prompt', timeout=2)\n"
            "assert text is None and error\n"
            "print('ok')\n"
        )
        environment = {**os.environ, "GEMINI_API_KEY": ""}
        with TemporaryDirectory() as folder:  # no .env file in this folder
            result = subprocess.run(
                [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(BACKEND_DIR)!r})\n{script}"],
                cwd=folder, env=environment, capture_output=True, text=True, timeout=120,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok", result.stdout)



def run_app_import(extra_environment):
    """Import app.py in a separate process (it connects to the database at import)."""
    script = (
        f"import sys; sys.path.insert(0, {str(BACKEND_DIR)!r})\n"
        "import app\n"
        "print('HOURS', app.app.config['JWT_ACCESS_TOKEN_EXPIRES'].total_seconds() / 3600)\n"
    )
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("JWT_SECRET_KEY", "DATABASE_URL", "JWT_ACCESS_TOKEN_HOURS")}
    environment.update({"GEMINI_API_KEY": "", **extra_environment})
    with TemporaryDirectory() as folder:
        return subprocess.run([sys.executable, "-c", script], cwd=folder, env=environment,
                              capture_output=True, text=True, timeout=120)


class AppConfigurationTests(unittest.TestCase):
    def test_missing_settings_stop_start_up_with_a_clear_message(self):
        result = run_app_import({})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Set JWT_SECRET_KEY and DATABASE_URL", result.stderr)

    def test_login_lifetime_defaults_to_eight_hours_and_can_be_changed(self):
        with TemporaryDirectory() as folder:
            settings = {"JWT_SECRET_KEY": "configuration-test-secret-key-32-bytes",
                        "DATABASE_URL": f"sqlite:///{folder}/config.db"}
            default_run = run_app_import(settings)
            self.assertEqual(default_run.returncode, 0, default_run.stderr)
            self.assertIn("HOURS 8.0", default_run.stdout)
            custom_run = run_app_import({**settings, "JWT_ACCESS_TOKEN_HOURS": "2"})
            self.assertIn("HOURS 2.0", custom_run.stdout)

class RequirementsTests(unittest.TestCase):
    def test_requirements_list_every_third_party_package(self):
        lines = (BACKEND_DIR / "requirements.txt").read_text().splitlines()
        packages = {line.split(">=")[0].split("<")[0].strip().lower()
                    for line in lines if line.strip() and not line.startswith("#")}
        expected = {"flask", "flask-jwt-extended", "flask-sqlalchemy", "python-dotenv", "psycopg2-binary",
                    "sqlalchemy", "pandas", "numpy", "openpyxl", "xlrd", "matplotlib", "pillow", "reportlab", "google-genai"}
        self.assertEqual(expected - packages, set())


if __name__ == "__main__":
    unittest.main()
