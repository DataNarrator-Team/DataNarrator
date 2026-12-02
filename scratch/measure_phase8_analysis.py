"""Time analysis eligibility and explanation with synthetic data and the configured Gemini model."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
from flask import Flask
from flask_jwt_extended import JWTManager, create_access_token

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from routes import analysis_routes, dataset_routes
from services import ai_service


def run(folder):
    rows = np.arange(12575)
    frame = pd.DataFrame({
        "Order_ID": [f"{row:08d}" for row in rows],
        "Region": [f"Region {row % 7}" for row in rows],
        "Product": [f"Product {row % 17}" for row in rows],
        "Channel": [f"Channel {row % 3}" for row in rows],
        "Order_Date": pd.Timestamp("2023-01-01") + pd.to_timedelta(rows % 860, unit="D"),
        "Revenue": 10 + rows * 0.359,
        "Costs": 6 + rows * 0.18,
        "Quantity": rows % 25 + 1,
        "Discount": rows % 10 / 100,
        "Tax": rows * 0.029,
        "Margin": rows * 0.179 + 4,
    })
    path = str(Path(folder) / "synthetic.csv")
    frame.to_csv(path, index=False)
    app = Flask(__name__)
    app.config["JWT_SECRET_KEY"] = "phase8-isolated-benchmark-32-byte-key"
    JWTManager(app)
    app.register_blueprint(analysis_routes.analysis_bp)
    app.register_blueprint(dataset_routes.dataset_bp)
    with app.app_context():
        headers = {"Authorization": f"Bearer {create_access_token(identity='1')}"}
    client = app.test_client()
    dataset = SimpleNamespace(id=1, file_path=path, file_name="synthetic.csv")
    database = SimpleNamespace(session=Mock())
    model = Mock(side_effect=lambda **fields: SimpleNamespace(id=1, **fields))
    original_provider = ai_service.generate_content_with_deadline
    provider_seconds = []

    def timed_provider(*args, **kwargs):
        start = perf_counter()
        try:
            return original_provider(*args, **kwargs)
        finally:
            provider_seconds.append(perf_counter() - start)

    def measure(label, url, payload):
        provider_seconds.clear()
        start = perf_counter()
        response = client.post(url, json=payload, headers=headers)
        elapsed = perf_counter() - start
        result = response.get_json()
        assert response.status_code == 200, result
        source = result.get("explanation_source") or result.get("recommendation_source") or "-"
        print(f"PHASE8 {label}: total={elapsed:.3f}s Gemini={sum(provider_seconds):.3f}s "
              f"local={elapsed - sum(provider_seconds):.3f}s calls={len(provider_seconds)} source={source}", flush=True)
        return result

    columns = ["Region", "Revenue", "Order_Date", "Costs"]
    goals = [{"label": "Average Revenue by Region", "columns": ["Region", "Revenue"], "analysis_type": "comparison"}]
    payload = {"dataset_id": 1, "selected_columns": columns, "selected_goals": goals}
    report, _ = dataset_routes.inspect_dataset_dataframe(dataset_routes.read_saved_dataset(path))
    dataset_routes.remember_inspection(path, report)
    with (
        patch.multiple(analysis_routes, db=database, AnalysisSession=model, get_dataset_for_user=Mock(return_value=dataset)),
        patch.object(dataset_routes, "get_dataset_for_user", return_value=dataset),
        patch.object(ai_service, "generate_content_with_deadline", side_effect=timed_provider),
    ):
        for label, selected_goals in (("Manual eligibility", []), ("Quick Example eligibility", goals)):
            eligibility = measure(label, "/dataset/1/select-columns", {
                "selected_columns": columns, "selected_goals": selected_goals,
            })
            if "compatible_analysis_types" in eligibility:
                print(f"PHASE8 {label} options: {eligibility['compatible_analysis_types']}")
        measure("AI recommendation", "/analysis/ai-recommend", payload)
        measure("Storyboard execution", "/analysis/execute", {
            **payload, "analysis_type": "comparative", "defer_insights": True,
        })
        database.session.query.return_value.filter_by.return_value.first.return_value = database.session.add.call_args.args[0]
        measure("Explanation", "/analysis/generate-insights", {"analysis_session_id": 1})


if __name__ == "__main__":
    with TemporaryDirectory(prefix="datanarrator-analysis-") as folder:
        run(folder)
