from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
from unittest.mock import patch

import numpy as np
import pandas as pd
from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token
from openpyxl import Workbook, load_workbook

from routes import dataset_routes
from services.analysis_service import execute_descriptive_analysis
from services.analysis_service import prepare_analysis_data
from services.dataset_service import (
    CleaningValidationError,
    apply_missing_value_strategies,
    detect_invalid_column_formats,
    infer_dataset_column_types,
    read_saved_dataset,
    recommend_missing_value_strategy,
    standardize_numeric_formats,
    standardize_date_formats,
    validate_selected_columns,
)


class TestNumericCleaning(TestCase):
    def test_boolean_conventions_preserve_numeric_and_identifier_types(self):
        data = pd.DataFrame({
            "Approved": ["Yes", "false", 1, "0", "True", "no"],
            "is_active": [0, 1, 1, 0, 1, 0],
            "Quantity": [0, 1, 1, 0, 1, 0],
            "Customer ID": [0, 1, 1, 0, 1, 0],
        })
        self.assertEqual(list(infer_dataset_column_types(data).values()), [
            "boolean", "boolean", "numeric", "identifier",
        ])
        self.assertEqual(detect_invalid_column_formats(data)["total"], 0)

    def test_dates_report_ambiguity_invalidity_and_inconsistency(self):
        data = pd.DataFrame({"Date": ["2026-01-10", "2026-01-11", "Jan 15, 2026", "01/02/2026", "2026-02-30"]})
        report = detect_invalid_column_formats(data)
        self.assertEqual(report["issue_rows"]["Date (column 1)"], {
            3: "inconsistent", 4: "ambiguous", 5: "invalid",
        })
        pd.testing.assert_frame_equal(standardize_date_formats(data, ["Date"], {"Date": []}), data)
        cleaned = standardize_date_formats(data, ["Date"], {"Date": "iso"})
        self.assertEqual(cleaned["Date"].tolist()[-3:], ["2026-01-15", "01/02/2026", "2026-02-30"])
        self.assertTrue(pd.isna(prepare_analysis_data(data, ["Date"]).loc[3, "Date"]))

    def test_date_conversion_uses_source_evidence_not_target_order(self):
        data = pd.DataFrame({"Date": ["13/02/2026", "01/02/2026", "02/14/2026"]})
        self.assertEqual(standardize_date_formats(data, ["Date"], {"Date": "iso"})["Date"].tolist(),
                         ["2026-02-13", "01/02/2026", "2026-02-14"])
        self.assertEqual(standardize_date_formats(data.iloc[:2], ["Date"], {"Date": "us"})["Date"].tolist(),
                         ["02/13/2026", "02/01/2026"])
        with self.assertRaisesRegex(CleaningValidationError, "remain unambiguous"):
            standardize_date_formats(pd.DataFrame({"Date": ["2026-02-01", "2026-03-02"]}), ["Date"], {"Date": "eu"})

    def test_currency_removal_requires_consistent_labelled_values(self):
        consistent = pd.DataFrame({"Price": ["SAR 10.50", "12 sar", None]})
        pd.testing.assert_frame_equal(standardize_numeric_formats(consistent, ["Price"], {"Price": "decimal"}), consistent)
        result = standardize_numeric_formats(consistent, ["Price"], {"Price": "clean_currency"})
        self.assertEqual(result["Price"].tolist(), [10.5, 12, None])
        for values in (["USD 10", "SAR 12"], ["USD 10", "12"], ["USD 10", "USD 1,234"], ["1USD2", "USD 12"]):
            data = pd.DataFrame({"Price": values})
            with self.subTest(values=values), self.assertRaises(CleaningValidationError):
                standardize_numeric_formats(data, ["Price"], {"Price": "clean_currency"})

    def test_labelled_measures_are_preserved_and_unavailable_for_analysis(self):
        for values in (["USD 10", "SAR 20", "30"], ["10%", "20%", "30"], ["10 kg", "20 kg", "30"]):
            with self.subTest(values=values):
                data = pd.DataFrame({"Amount": values})
                pd.testing.assert_frame_equal(standardize_numeric_formats(data, [], {}), data)
                converted = standardize_numeric_formats(data, ["Amount"], {"Amount": "decimal"})
                self.assertEqual(converted["Amount"].tolist()[:2], values[:2])
                self.assertEqual(validate_selected_columns(data, ["Amount"])["blocked_columns"], ["Amount"])
                self.assertTrue(prepare_analysis_data(data, ["Amount"])["Amount"].isna().all())

    def test_decimal_keeps_precision(self):
        data = pd.DataFrame({"Amount": [1.005, "-2.555", "0.1234567890123456789"]})
        cleaned = standardize_numeric_formats(data, ["Amount"], {"Amount": "decimal"})
        self.assertEqual(cleaned["Amount"].tolist(), [1.005, -2.555, "0.1234567890123456789"])

    def test_integer_converts_whole_values_and_keeps_non_finite_values(self):
        data = pd.DataFrame({"Amount": ["10.0", "-28.0", np.inf, -np.inf, None]})
        cleaned = standardize_numeric_formats(data, ["Amount"], {"Amount": "integer"})
        self.assertEqual(cleaned["Amount"].tolist(), [10, -28, np.inf, -np.inf, None])
        self.assertIsInstance(cleaned["Amount"].iloc[0], int)

    def test_mean_preserves_the_unrounded_result_and_non_missing_cells(self):
        data = pd.DataFrame({"Amount": [1, 2, np.inf, -np.inf, None], "Note": ["", "", "", "", "n/a"]})
        cleaned = apply_missing_value_strategies(data, {"Amount (column 1)": "mean"})
        self.assertEqual(cleaned["Amount"].tolist(), [1, 2, np.inf, -np.inf, 1.5])
        self.assertEqual(cleaned["Note"].tolist(), data["Note"].tolist())
        self.assertTrue(pd.isna(data["Amount"].iloc[-1]))

    def test_median_preserves_the_unrounded_result(self):
        data = pd.DataFrame({"Amount": [1, 2, np.inf, -np.inf, None]})
        cleaned = apply_missing_value_strategies(data, {"Amount (column 1)": "median"})
        self.assertEqual(cleaned["Amount"].tolist(), [1, 2, np.inf, -np.inf, 1.5])

    def test_invalid_custom_values_are_rejected_for_each_typed_column(self):
        cases = [
            ("Amount", [10, 20, None], "Infinity"),
            ("Date", ["2026-01-01", "2026-01-02", None], "2026-02-30"),
            ("Approved", [True, False, None], "maybe"),
            ("Phone", ["0501234567", "0501234568", None], "abc"),
        ]
        for column, values, custom_value in cases:
            with self.subTest(column=column), self.assertRaises(CleaningValidationError):
                data = pd.DataFrame({column: values})
                apply_missing_value_strategies(
                    data, {f"{column} (column 1)": {"strategy": "custom", "value": custom_value}}
                )

    def test_phone_imputation_restriction_preserves_numeric_measurements(self):
        data = pd.DataFrame({"Contact Number": [0, 1, None], "Hotel Revenue": [10, 20, None]})
        recommendations = recommend_missing_value_strategy(data)
        self.assertEqual(recommendations["Contact Number (column 1)"]["available_options"], ["custom", "leave_missing"])
        self.assertEqual(recommendations["Hotel Revenue (column 2)"]["recommended_strategy"], "mean")
        with self.assertRaises(CleaningValidationError):
            apply_missing_value_strategies(data, {"Contact Number (column 1)": "mode"})


class TestCleaningRequest(TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "data.csv"
        self.dataset = SimpleNamespace(id=1, file_name="data.csv", file_path=str(self.path))
        app = Flask(__name__)
        app.config.update(TESTING=True, JWT_SECRET_KEY="local-tests-only-cleaning-secret")
        JWTManager(app)
        app.register_blueprint(dataset_routes.dataset_bp)
        with app.app_context():
            self.headers = {"Authorization": f"Bearer {create_access_token(identity='1')}"}
        self.client = app.test_client()

    def apply(self, payload):
        with patch.object(dataset_routes, "get_dataset_for_user", return_value=self.dataset):
            with patch.object(dataset_routes, "db") as database:
                response = self.client.post("/dataset/1/apply-cleaning", json=payload, headers=self.headers)
                if response.status_code == 400:
                    database.session.commit.assert_not_called()
        return response

    def test_duplicate_selection_rejects_stale_and_invalid_requests(self):
        self.path.write_text("Value,Item\n10,A\n10,A\n10,A\n10,A\n20,B\n")
        revision = dataset_routes.dataset_revision(str(self.path))
        for rows in ([1], [99], [2, 99], ["2"], [True]):
            self.assert_rejected_without_saving({"duplicate_rows": rows, "dataset_revision": revision}, "duplicate")
        response = self.apply({"duplicate_rows": [3], "dataset_revision": revision})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["cleaning_counts"]["duplicates_removed"], 1)
        self.assertEqual([row["original_row"] for row in response.get_json()["duplicate_rows"]["duplicate_rows"]], [1, 1])
        self.path = Path(self.dataset.file_path)
        self.assert_rejected_without_saving({"duplicate_rows": [3], "dataset_revision": revision}, "changed")
        with patch.object(dataset_routes, "get_dataset_for_user", return_value=self.dataset):
            stale = self.client.post("/dataset/1/purge-duplicates", json={
                "duplicate_rows": [3], "dataset_revision": revision,
            }, headers=self.headers)
        self.assertEqual(stale.status_code, 400)

    def test_selected_duplicate_copies_do_not_affect_mean_or_median(self):
        for strategy in ("mean", "median"):
            with self.subTest(strategy=strategy):
                self.dataset.file_path = str(self.path)
                self.path.write_text("Amount,Item\n10,A\n10,A\n20,B\n,C\n")
                response = self.apply({
                    "duplicate_rows": [2],
                    "dataset_revision": dataset_routes.dataset_revision(str(self.path)),
                    "strategies": {"Amount (column 1)": strategy},
                })
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.preview_rows()[-1]["Amount"], 15)

    def test_apply_reports_new_duplicates_and_uses_saved_quality_report(self):
        self.path.write_text("Amount,Item,Status\n10,A,no\n,A,no\n20,B,n/a\n10,C,yes\n")
        response = self.apply({
            "strategies": {"Amount (column 1)": "median", "Status (column 3)": "leave_missing"},
            "quality_report": {"rows": 4, "missing_values_by_column": {}},
        })
        self.assertEqual(response.status_code, 200)
        report = response.get_json()["quality_report"]
        self.assertEqual(report["missing_values_by_column"], {"Status (column 3)": 1})
        self.assertEqual(report["issue_percentages"]["Status (column 3)"], 25)
        duplicates = report["duplicate_rows"]["duplicate_rows"]
        self.assertEqual([(row["row"], row["original_row"], row["newly_created"]) for row in duplicates], [(2, 1, True)])
        self.assertEqual(len(self.preview_rows()), 4)
        self.assertEqual(self.preview_rows()[2]["Status"], "n/a")

    def test_preview_reuses_inspection_only_for_unchanged_saved_file(self):
        self.path.write_text("Age,Item\n21,A\n22,B\n,C\n")
        response = self.apply({"strategies": {"Age (column 1)": "mean"}})
        self.assertEqual(response.status_code, 200)
        with patch.object(dataset_routes, "detect_invalid_column_formats", wraps=dataset_routes.detect_invalid_column_formats) as inspect_formats:
            self.assertEqual(self.preview_rows()[-1]["Age"], 21.5)
            inspect_formats.assert_not_called()
            Path(self.dataset.file_path).write_text("Age,Item\n21,A\n22,B\ninvalid,C\n,Another row\n")
            self.assertEqual(len(self.preview_rows()), 4)
            inspect_formats.assert_called_once()

    def assert_rejected_without_saving(self, payload, message):
        original_bytes = self.path.read_bytes()
        response = self.apply(payload)
        self.assertEqual(response.status_code, 400)
        self.assertIn(message, response.get_json()["error"])
        self.assertEqual(self.dataset.file_path, str(self.path))
        self.assertEqual(self.path.read_bytes(), original_bytes)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        return response.get_json()

    def test_fractional_integer_conversion_saves_on_first_request(self):
        self.path.write_text("Amount\n1.005\n-2.555\n", encoding="utf-8")
        payload = {"numeric_columns": ["Amount"], "format_decisions": {"Amount": "integer"}}
        self.assertEqual(self.apply(payload).status_code, 200)
        self.assertEqual(read_saved_dataset(self.dataset.file_path)["Amount"].tolist(), [1, -3])

    def test_xlsx_identifiers_keep_stored_zeros_through_upload_and_cleaning(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["Customer ID", "Phone", "Amount", "Reference", "Order ID"])
        sheet.append(["0007", "0501234567", 12.5, "0091", 7])
        sheet.append([None, "0501234568", 25.5, "0092", 8])
        sheet["E2"].number_format = "0000"
        upload = BytesIO()
        workbook.save(upload)
        workbook.close()
        upload.seek(0)

        with patch.object(dataset_routes, "save_uploaded_file", side_effect=lambda file, _: self.save_upload(file)):
            with patch.object(dataset_routes, "db") as database:
                database.session.add.side_effect = lambda dataset: setattr(dataset, "id", 1)
                response = self.client.post(
                    "/dataset/upload", data={"file": (upload, "data.xlsx")}, headers=self.headers
                )
        self.assertEqual(response.status_code, 201)
        rows = self.preview_rows()
        self.assertEqual(rows[0], {
            "Customer ID": "0007", "Phone": "0501234567", "Amount": 12.5,
            "Reference": "0091", "Order ID": "7",
        })

        response = self.apply({"strategies": {"Customer ID (column 1)": {"strategy": "custom", "value": "0008"}}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["Customer ID"] for row in self.preview_rows()], ["0007", "0008"])
        saved = read_saved_dataset(self.dataset.file_path)
        self.assertEqual(saved["Phone"].tolist(), ["0501234567", "0501234568"])
        self.assertTrue(pd.api.types.is_numeric_dtype(saved["Amount"]))

    def save_upload(self, file):
        self.path = self.path.with_suffix(".xlsx")
        file.save(self.path)
        self.dataset.file_path = str(self.path)
        self.dataset.file_name = file.filename
        return str(self.path)

    def preview_rows(self):
        with patch.object(dataset_routes, "get_dataset_for_user", return_value=self.dataset):
            response = self.client.get("/dataset/1/preview", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        return response.get_json()["rows"]

    @skipUnless(find_spec("xlrd"), "Pandas' optional XLS reader is unavailable")
    def test_xls_cleaning_saves_xlsx_for_preview_and_analysis(self):
        # A minimal BIFF2 workbook with real text and numeric cell records.
        def record(opcode, data=b""):
            return pack("<HH", opcode, len(data)) + data

        def label(row, column, text):
            return record(4, pack("<HH3xB", row, column, len(text)) + text)

        self.path = self.path.with_suffix(".xls")
        self.dataset.file_path = str(self.path)
        self.dataset.file_name = self.path.name
        self.path.write_bytes(b"".join([
            record(9, pack("<HH", 7, 16)),
            label(0, 0, b"Customer ID"), label(0, 1, b"Amount"),
            label(1, 0, b"0007"), record(3, pack("<HH3xd", 1, 1, 12.5)),
            label(2, 0, b"0008"), record(3, pack("<HH3xd", 2, 1, 25.5)),
            label(3, 0, b"0009"), record(10),
        ]))
        self.assertEqual(self.preview_rows()[0]["Customer ID"], "0007")
        response = self.apply({"strategies": {"Amount (column 2)": "mean"}})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.path.exists())
        self.assertEqual(Path(self.dataset.file_path).suffix, ".xlsx")
        self.assertEqual(self.preview_rows()[-1], {"Customer ID": "0009", "Amount": 19})
        saved = read_saved_dataset(self.dataset.file_path)
        analysis = execute_descriptive_analysis(saved, ["Amount"])
        self.assertEqual(analysis["numerical_summary"]["Amount"]["mean"], 19)

    def test_failed_save_and_failed_commit_preserve_original_file(self):
        original = b"Amount,Item\n12.5,A\n25.5,B\n,C\n"
        self.path.write_bytes(original)

        def fail_after_partial_save(_dataframe, path, *_args):
            Path(path).write_bytes(b"partial")
            raise OSError("disk full")

        payload = {"strategies": {"Amount (column 1)": "mean"}}
        with patch.object(dataset_routes, "save_cleaned_dataset", side_effect=fail_after_partial_save):
            self.assertEqual(self.apply(payload).status_code, 500)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.dataset.file_path, str(self.path))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

        with patch.object(dataset_routes, "get_dataset_for_user", return_value=self.dataset):
            with patch.object(dataset_routes, "db") as database:
                database.session.commit.side_effect = RuntimeError("commit failed")
                response = self.client.post("/dataset/1/apply-cleaning", json=payload, headers=self.headers)
                database.session.rollback.assert_called_once()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.dataset.file_path, str(self.path))
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_old_file_cleanup_failure_keeps_committed_file_readable(self):
        self.path.write_text("Amount,Item\n12.5,A\n25.5,B\n,C\n", encoding="utf-8")
        with patch.object(dataset_routes.os, "remove", side_effect=PermissionError("old file locked")) as remove:
            with self.assertLogs(level="WARNING"):
                response = self.apply({"strategies": {"Amount (column 1)": "mean"}})
            remove.assert_called_once_with(str(self.path))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.path.exists())
        self.assertNotEqual(self.dataset.file_path, str(self.path))
        self.assertEqual(self.preview_rows()[-1]["Amount"], 19)

    def test_invalid_custom_and_unsupported_strategies_do_not_save_changes(self):
        self.path.write_text("Amount,Item\n1,A\n2,B\n,C\n", encoding="utf-8")
        for strategy, message in [
            ("drop_rows", "Unsupported cleaning strategy"),
            ({"strategy": "drop_rows"}, "Unsupported cleaning strategy"),
            ({"strategy": "custom", "value": "bad"}, "Enter a finite number"),
        ]:
            with self.subTest(strategy=strategy):
                self.assert_rejected_without_saving({"strategies": {"Amount (column 1)": strategy}}, message)

    def test_mean_requires_at_least_one_finite_number(self):
        self.path.write_text("Amount,Item\ninf,A\n-inf,B\n,C\n", encoding="utf-8")
        self.assert_rejected_without_saving({"strategies": {"Amount (column 1)": "mean"}}, "no valid finite numbers")

    def test_decimal_and_mean_keep_precision_after_save_and_reload(self):
        self.path.write_text("Amount,Item\n1.005,A\n2.555,B\n,C\n", encoding="utf-8")
        response = self.apply({
            "numeric_columns": ["Amount"],
            "format_decisions": {"Amount": "decimal"},
            "strategies": {"Amount (column 1)": "mean"},
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(read_saved_dataset(self.dataset.file_path)["Amount"].tolist(), [1.005, 2.555, 1.78])

    def test_decimal_imputation_uses_observed_precision_in_saved_file_and_preview(self):
        for strategy, values, expected in [
            ("mean", ["27.0", "22.0", "30.0"], "26.3"),
            ("mean", ["44.0"] + ["45.0"] * 78, "45.0"),
            ("median", ["27.0", "22.0"], "24.5"),
            ("mean", ["1.005", "25.75"], "13.377"),
            ("median", ["1.005", "25.75"], "13.377"),
        ]:
            with self.subTest(strategy=strategy, values=values):
                self.dataset.file_path = str(self.path)
                rows = [f"{value},Item {i}" for i, value in enumerate(values)]
                self.path.write_text("Amount ,Item\n" + "\n".join(rows) + "\n,Missing\n", encoding="utf-8")
                response = self.apply({
                    "numeric_columns": ["Amount  (column 1)"],
                    "format_decisions": {"Amount ": ["decimal"]},
                    "strategies": {"Amount  (column 1)": strategy},
                })
                self.assertEqual(response.status_code, 200)
                saved_rows = Path(self.dataset.file_path).read_text().splitlines()
                self.assertEqual(saved_rows[1:], rows + [f"{expected},Missing"])
                with patch.object(dataset_routes, "get_dataset_for_user", return_value=self.dataset):
                    preview = self.client.get("/dataset/1/preview", headers=self.headers)
                self.assertEqual(preview.status_code, 200)
                self.assertEqual(
                    [row["Amount "] for row in preview.get_json()["rows"]],
                    [float(value) for value in values] + [float(expected)],
                )

    def test_imputation_without_conversion_rounds_only_the_new_values(self):
        for strategy, values, expected in [
            ("mean", ["21", "22", "24"], "22.3"),
            ("median", ["21", "22"], "21.5"),
            ("mean", ["44.442981", "44.442983"], "44.442982"),
            ("median", ["1.005", "25.75"], "13.377"),
        ]:
            with self.subTest(strategy=strategy, values=values):
                self.dataset.file_path = str(self.path)
                rows = [f"{value},Item {i}" for i, value in enumerate(values)]
                self.path.write_text("Amount ,Item\n" + "\n".join(rows) + "\n,Missing\n", encoding="utf-8")
                response = self.apply({
                    "numeric_columns": [],
                    "format_decisions": {"Amount ": []},
                    "strategies": {"Amount  (column 1)": strategy},
                })
                self.assertEqual(response.status_code, 200)
                saved_rows = Path(self.dataset.file_path).read_text().splitlines()[1:]
                self.assertEqual(saved_rows[-1], f"{expected},Missing")
                self.assertEqual(
                    [row["Amount "] for row in self.preview_rows()],
                    [float(value) for value in values] + [float(expected)],
                )

    def test_decimal_imputation_uses_precision_before_format_conversion(self):
        self.path.write_text("Amount,Item\n1.2500,A\n2,B\n3,C\ninvalid,D\n,E\n", encoding="utf-8")
        response = self.apply({
            "numeric_columns": ["Amount (column 1)"],
            "format_decisions": {"Amount": ["decimal"]},
            "strategies": {"Amount (column 1)": "mean"},
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Path(self.dataset.file_path).read_text().splitlines()[-1], "2.0833,E")
        self.assertEqual(float(self.preview_rows()[-1]["Amount"]), 2.0833)

    def test_leave_missing_and_decimal_agree_with_saved_csv_and_preview(self):
        self.path.write_text(
            "Quantity,Amount,Customer ID,Units\n44,25.75,0012,10\n45,1.005,0013,11\n,,,12\n",
            encoding="utf-8",
        )
        response = self.apply({
            "numeric_columns": ["Quantity (column 1)", "Amount (column 2)"],
            "format_decisions": {"Quantity": "decimal", "Amount": "decimal"},
            "strategies": {
                "Quantity (column 1)": {"strategy": "custom", "value": "44"},
                "Amount (column 2)": "leave_missing",
                "Customer ID (column 3)": "leave_missing",
            },
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Path(self.dataset.file_path).read_text().splitlines()[1:], [
            "44.0,25.75,0012,10",
            "45.0,1.005,0013,11",
            "44.0,,,12",
        ])
        with patch.object(dataset_routes, "get_dataset_for_user", return_value=self.dataset):
            preview = self.client.get("/dataset/1/preview", headers=self.headers)
        self.assertEqual(preview.status_code, 200)
        rows = preview.get_json()["rows"]
        self.assertIsInstance(rows[0]["Quantity"], float)
        self.assertIsInstance(rows[2]["Quantity"], float)
        self.assertEqual([row["Amount"] for row in rows], [25.75, 1.005, None])
        self.assertIsNone(rows[2]["Customer ID"])
        self.assertIsInstance(rows[0]["Units"], int)

    def test_decimal_uses_numeric_cells_with_decimal_display_in_saved_workbook(self):
        self.path = self.path.with_suffix(".xlsx")
        self.dataset.file_path = str(self.path)
        pd.DataFrame({"Amount": [44, 25.75, 1.005, None], "Units": [10, 11, 12, 13]}).to_excel(self.path, index=False)
        response = self.apply({
            "numeric_columns": ["Amount"],
            "format_decisions": {"Amount": "decimal"},
            "strategies": {"Amount (column 1)": {"strategy": "custom", "value": "44"}},
        })
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(self.dataset.file_path)
        self.addCleanup(workbook.close)
        sheet = workbook.active
        self.assertEqual([sheet[f"A{row}"].value for row in range(2, 6)], [44, 25.75, 1.005, 44])
        self.assertEqual(sheet["A2"].number_format, "0.0")
        self.assertEqual(sheet["A5"].number_format, "0.0")
        self.assertEqual(sheet["B2"].number_format, "General")

    def test_leave_missing_control_value_cannot_be_saved_as_a_custom_fill(self):
        self.path.write_text("Label,Item\nEast,A\nWest,B\n,C\n", encoding="utf-8")
        self.assert_rejected_without_saving({
            "strategies": {"Label (column 1)": {"strategy": "custom", "value": "leave_missing"}},
        }, "Select Leave Missing")

    def test_mean_and_median_only_round_for_explicit_integer_conversion(self):
        for strategy in ("mean", "median"):
            for target in ("integer", "decimal", None):
                with self.subTest(strategy=strategy, target=target):
                    self.path.write_text("Age,Quantity,Item\n21,2,A\n22,3,B\n,,C\n", encoding="utf-8")
                    self.dataset.file_path = str(self.path)
                    response = self.apply({
                        "numeric_columns": ["Age (column 1)", "Quantity (column 2)"] if target else [],
                        "format_decisions": {"Age": [target], "Quantity": [target]} if target else {},
                        "strategies": {"Age (column 1)": strategy, "Quantity (column 2)": strategy},
                    })
                    self.assertEqual(response.status_code, 200)
                    saved = read_saved_dataset(self.dataset.file_path)
                    expected = [22, 2] if target == "integer" else [21.5, 2.5]
                    self.assertEqual(saved[["Age", "Quantity"]].iloc[-1].tolist(), expected)
                    self.assertEqual(response.get_json()["quality_report"]["invalid_formats"]["total"], 0)

    def test_integer_imputation_after_rounding_observations_to_zero_and_one(self):
        self.path.write_text("Amount,Item\n0.2,A\n0.8,B\n,C\n", encoding="utf-8")
        response = self.apply({
            "numeric_columns": ["Amount"],
            "format_decisions": {"Amount": "integer"},
            "strategies": {"Amount (column 1)": "median"},
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Path(self.dataset.file_path).read_text().splitlines()[1:], ["0,A", "1,B", "0,C"])

    def test_identifier_and_phone_only_accept_missing_or_custom(self):
        self.path.write_text("Customer ID,Phone,Item\n0012,0501234567,A\n0013,0501234568,B\n,,C\n", encoding="utf-8")
        for column in ("Customer ID (column 1)", "Phone (column 2)"):
            for strategy in ("mean", "median", "mode"):
                with self.subTest(column=column, strategy=strategy):
                    self.assert_rejected_without_saving(
                        {"strategies": {column: strategy}}, "only supports leaving values missing"
                    )
        response = self.apply({
            "strategies": {
                "Customer ID (column 1)": {"strategy": "custom", "value": "0007"},
                "Phone (column 2)": {"strategy": "custom", "value": "0500000001"},
            },
        })
        self.assertEqual(response.status_code, 200)
        saved = read_saved_dataset(self.dataset.file_path)
        self.assertEqual(saved.iloc[-1].tolist(), ["0007", "0500000001", "C"])
