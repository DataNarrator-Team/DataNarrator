"""Measure isolated Flask requests using synthetic CSV files and mock database access."""

import csv
from io import BytesIO, StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import Mock, patch

from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from routes import analysis_routes, dataset_routes
from services import ai_service


def measure(label, request, expected=200):
    start = perf_counter()
    response = request()
    result = response.get_json()
    assert response.status_code == expected, result
    print(f"PHASE8 {label}: {perf_counter() - start:.3f}s", flush=True)
    return result


def benchmark(size, folder):
    data = StringIO()
    writer = csv.writer(data)
    writer.writerow(["Order_ID", "Region", "Revenue", "Expenses", "Order_Date"])
    for row in range(size - 1):
        record = [
            f"{row:07d}", f"Region {row % 7}",
            "" if row % 11 == 0 else ("bad" if row % 79 == 0 else row + 15),
            row * 0.53 + 1, f"2025-{row % 12 + 1:02d}-{row % 28 + 1:02d}",
        ]
        writer.writerow(record)
    writer.writerow(record)

    app = Flask(__name__)
    app.config["JWT_SECRET_KEY"] = "isolated-benchmark-secret-at-least-32-bytes"
    JWTManager(app)
    app.register_blueprint(dataset_routes.dataset_bp)
    app.register_blueprint(analysis_routes.analysis_bp)
    with app.app_context():
        headers = {"Authorization": "Bearer " + create_access_token(identity="1")}

    client = app.test_client()
    db = SimpleNamespace(session=Mock())
    datasets = Mock(side_effect=lambda **fields: SimpleNamespace(id=1, **fields))
    analyses = Mock(side_effect=lambda **fields: SimpleNamespace(id=1, **fields))

    def save(file, _):
        path = str(Path(folder) / f"{size}.csv")
        file.save(path)
        return path

    def get_dataset(*args, **kwargs):
        return db.session.add.call_args_list[0].args[0]

    print(f"PHASE8 rows={size}")
    with (
        patch.multiple(dataset_routes, db=db, Dataset=datasets, save_uploaded_file=save, get_dataset_for_user=get_dataset),
        patch.multiple(analysis_routes, db=db, AnalysisSession=analyses, get_dataset_for_user=get_dataset),
        patch.object(ai_service, "get_ai_quick_examples", return_value=(None, "offline benchmark")),
    ):
        upload = measure("upload + three-category quality report", lambda: client.post(
            "/dataset/upload", headers=headers, data={"file": (BytesIO(data.getvalue().encode()), "sample.csv")},
        ), 201)
        assert upload["missing_values"] and upload["invalid_formats"]["total"] and upload["duplicate_rows"]["total"]
        measure("preview", lambda: client.get("/dataset/1/preview", headers=headers))
        measure("quick examples with offline provider", lambda: client.get("/dataset/1/quick-examples", headers=headers))
        measure("apply cleaning and revalidate", lambda: client.post("/dataset/1/apply-cleaning", headers=headers, json={
            "missing": {"strategies": {"Revenue (column 3)": "leave_missing"}},
            "duplicates": {"duplicate_rows": [size], "dataset_revision": upload["dataset_revision"]},
        }))
        columns = ["Region", "Expenses"]
        measure("validate columns", lambda: client.post(
            "/dataset/1/select-columns", headers=headers, json={"selected_columns": columns},
        ))
        measure("execute statistics and chart data", lambda: client.post("/analysis/execute", headers=headers, json={
            "dataset_id": 1, "analysis_type": "comparative", "selected_columns": columns,
            "selected_goals": [{"label": "Expenses by region", "columns": columns}], "defer_insights": True,
        }))
        analyses.query.filter_by.return_value.first.return_value = db.session.add.call_args.args[0]
        measure("chart switch data", lambda: client.post("/analysis/visualization", headers=headers, json={
            "analysis_session_id": 1, "chart_id": 1, "visualization_type": "horizontal_bar_chart",
        }))


if __name__ == "__main__":
    with TemporaryDirectory(prefix="datanarrator-phase8-") as folder:
        for rows in (300, 3000, 12000):
            benchmark(rows, folder)
