"""End-to-end tests of the HTTP API (weather faked or served from bundled data)."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import weather
from app.routers import api
from app.schemas import GeocodeResult
from app.services import load_sample_generation


def _upload(client: TestClient, path: str, content: bytes, **data: Any) -> httpx.Response:
    return client.post(path, files={"file": ("gen.csv", content, "text/csv")}, data=data)


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_geocode(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        weather, "geocode", lambda q: [GeocodeResult(name="Lahore", country="Pakistan", latitude=31.5, longitude=74.3)]
    )
    response = client.get("/api/geocode", params={"q": "Lahore"})
    assert response.status_code == 200
    assert response.json()[0]["name"] == "Lahore"


def test_geocode_validates_query(client: TestClient) -> None:
    assert client.get("/api/geocode", params={"q": "x"}).status_code == 422


@pytest.mark.usefixtures("fake_forecast")
def test_forecast_returns_seven_ordered_days(client: TestClient) -> None:
    response = client.post("/api/forecast", json={"system": {"capacity_kwp": 4}})
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["days"]) == 7
    for day in body["days"]:
        assert 0 <= day["lower_kwh"] <= day["predicted_kwh"] <= day["upper_kwh"]
        assert day["icon"] == "sunny"
        assert 8 < day["physics_kwh"] < 30  # clear June-ish/December days for 4 kWp
    assert body["total_kwh"] == pytest.approx(sum(d["predicted_kwh"] for d in body["days"]), abs=0.1)


def test_forecast_rejects_invalid_system(client: TestClient) -> None:
    response = client.post("/api/forecast", json={"system": {"capacity_kwp": 0}})
    assert response.status_code == 422


def test_forecast_weather_down_returns_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*_: Any, **__: Any) -> None:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", boom)
    response = client.post("/api/forecast", json={"system": {"latitude": 10, "longitude": 10}})
    assert response.status_code == 503
    assert "weather service" in response.json()["detail"]


def test_unknown_model_returns_404(client: TestClient) -> None:
    response = client.get("/api/model/does-not-exist")
    assert response.status_code == 404


def test_sample_model_info(client: TestClient) -> None:
    body = client.get("/api/model/sample").json()
    assert body["source"] == "sample"
    assert body["n_train"] > body["n_test"] > 50
    assert body["train_end"] < body["test_start"]  # time-based split
    assert body["ml_metrics"]["r2"] > 0.6
    assert body["feature_importance"][0]["feature"] == "poa_kwh_m2"
    assert abs(sum(f["importance"] for f in body["feature_importance"]) - 1) < 0.01


def test_performance_flags_simulated_faults(client: TestClient, sample_upload_bytes: bytes) -> None:
    response = _upload(client, "/api/performance", sample_upload_bytes, threshold_pct="80")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["n_days"] == 61
    by_date = {d["date"]: d for d in body["days"]}
    # The sample file contains a simulated two-day inverter trip on 18–19 Oct 2025...
    for date in ("2025-10-18", "2025-10-19"):
        assert by_date[date]["severity"] == "fault"
        assert "Near-zero" in by_date[date]["reason"]
    # ...and a dirty-panel period in mid-November.
    november = [d for d in body["days"] if "2025-11-10" <= d["date"] <= "2025-11-19" and d["severity"] == "fault"]
    assert len(november) >= 4
    assert any("soiling" in d["reason"] for d in november)


def test_performance_threshold_changes_flags(client: TestClient, sample_upload_bytes: bytes) -> None:
    strict = _upload(client, "/api/performance", sample_upload_bytes, threshold_pct="95").json()
    loose = _upload(client, "/api/performance", sample_upload_bytes, threshold_pct="50").json()
    assert strict["summary"]["n_flagged"] > loose["summary"]["n_flagged"]


def test_performance_bad_csv_returns_422_with_rows(client: TestClient) -> None:
    response = _upload(client, "/api/performance", b"date,kwh\n2025-01-01,abc\n")
    assert response.status_code == 422
    assert response.json()["errors"][0].startswith("Row 2")


def test_performance_rejects_bad_system_json(client: TestClient, sample_upload_bytes: bytes) -> None:
    response = _upload(client, "/api/performance", sample_upload_bytes, system=json.dumps({"tilt_deg": 200}))
    assert response.status_code == 422
    assert "tilt_deg" in response.json()["detail"]


def test_performance_rejects_non_csv(client: TestClient) -> None:
    response = client.post("/api/performance", files={"file": ("photo.png", b"\x89PNG", "image/png")})
    assert response.status_code == 415


def test_train_short_history_calibrates(client: TestClient, sample_upload_bytes: bytes) -> None:
    response = _upload(client, "/api/model/train", sample_upload_bytes)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "calibrated"
    assert 0.5 <= body["calibration_factor"] <= 1.5
    # The new model id can be used for forecasts.
    assert client.get(f"/api/model/{body['model_id']}").status_code == 200


def test_train_long_history_retrains(client: TestClient) -> None:
    history = load_sample_generation().iloc[:240]  # Jan–Aug 2024: enough for a full retrain
    csv = "date,kwh\n" + "\n".join(f"{d},{k}" for d, k in history["actual_kwh"].items())
    response = _upload(client, "/api/model/train", csv.encode())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["mode"] == "trained"
    assert body["source"] == "user"
    assert body["n_test"] > 0


def test_train_too_little_data(client: TestClient) -> None:
    response = _upload(client, "/api/model/train", b"date,kwh\n2025-03-01,15\n2025-03-02,16\n")
    assert response.status_code == 422
    assert "at least" in response.json()["detail"]


def test_savings(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "reference_year", lambda: 2025)  # bundled weather year: no network
    response = client.post(
        "/api/savings",
        json={"import_rate_pkr": 60, "export_rate_pkr": 20, "self_consumption_pct": 50, "system_cost_pkr": 1_000_000},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["months"]) == 12
    assert 4000 < body["annual_generation_kwh"] < 7000  # ~1,100–1,700 kWh/kWp in Lahore
    month = body["months"][0]
    expected = month["self_consumed_kwh"] * 60 + month["exported_kwh"] * 20
    assert month["savings_pkr"] == pytest.approx(expected, abs=1)
    assert body["payback_years"] == pytest.approx(1_000_000 / body["annual_savings_pkr"], abs=0.1)


def test_sample_csv_download(client: TestClient) -> None:
    response = client.get("/api/sample/upload-csv")
    assert response.status_code == 200
    assert response.text.startswith("date,kwh")


def test_sample_history_download(client: TestClient) -> None:
    response = client.get("/api/sample/history-csv")
    assert response.status_code == 200
    assert response.text.startswith("date,kwh")
