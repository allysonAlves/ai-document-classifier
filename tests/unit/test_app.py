import json
from unittest.mock import patch

import pytest

from src.app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def lambda_response(status: int, body: dict) -> dict:
    return {"statusCode": status, "body": json.dumps(body), "headers": {}}


# --- /health ---

def test_health_returns_200(client):
    resp = client.get("/health")
    assert resp.status_code == 200


def test_health_body_has_status_ok(client):
    resp = client.get("/health")
    assert resp.get_json()["status"] == "ok"


def test_health_shows_llm_provider(client, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "claude")
    resp = client.get("/health")
    assert resp.get_json()["llm_provider"] == "claude"


def test_health_shows_ocr_provider(client, monkeypatch):
    monkeypatch.setenv("OCR_PROVIDER", "textract")
    resp = client.get("/health")
    assert resp.get_json()["ocr_provider"] == "textract"


def test_health_defaults_when_no_env(client, monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OCR_PROVIDER", raising=False)
    body = client.get("/health").get_json()
    assert body["llm_provider"] == "ollama"
    assert body["ocr_provider"] == "mock"


# --- POST /docs/upload ---

@patch("src.lambdas.upload_handler.handler.handler")
def test_upload_delegates_to_lambda(mock_handler, client):
    mock_handler.return_value = lambda_response(202, {"job_id": "abc123"})
    client.post("/docs/upload", data=b"bytes", content_type="application/pdf")
    assert mock_handler.called


@patch("src.lambdas.upload_handler.handler.handler")
def test_upload_returns_lambda_status_code(mock_handler, client):
    mock_handler.return_value = lambda_response(202, {"job_id": "abc123"})
    resp = client.post("/docs/upload", data=b"bytes", content_type="application/pdf")
    assert resp.status_code == 202


@patch("src.lambdas.upload_handler.handler.handler")
def test_upload_returns_lambda_body(mock_handler, client):
    mock_handler.return_value = lambda_response(202, {"job_id": "abc123"})
    resp = client.post("/docs/upload", data=b"bytes", content_type="application/pdf")
    assert resp.get_json()["job_id"] == "abc123"


@patch("src.lambdas.upload_handler.handler.handler")
def test_upload_passes_base64_encoded_body(mock_handler, client):
    mock_handler.return_value = lambda_response(202, {})
    client.post("/docs/upload", data=b"pdf-content", content_type="application/pdf")
    event = mock_handler.call_args[0][0]
    assert event["isBase64Encoded"] is True
    assert event["body"]  # não vazio


@patch("src.lambdas.upload_handler.handler.handler")
def test_upload_error_propagates_status(mock_handler, client):
    mock_handler.return_value = lambda_response(400, {"error": "Arquivo inválido"})
    resp = client.post("/docs/upload", data=b"", content_type="application/pdf")
    assert resp.status_code == 400


# --- GET /jobs/<job_id> ---

@patch("src.lambdas.query_handler.handler.handler")
def test_get_job_delegates_to_lambda(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"job_id": "xyz"})
    client.get("/jobs/xyz")
    assert mock_handler.called


@patch("src.lambdas.query_handler.handler.handler")
def test_get_job_passes_job_id_in_path(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"job_id": "xyz"})
    client.get("/jobs/xyz")
    event = mock_handler.call_args[0][0]
    assert "xyz" in event["rawPath"]


@patch("src.lambdas.query_handler.handler.handler")
def test_get_job_returns_200(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"job_id": "xyz"})
    resp = client.get("/jobs/xyz")
    assert resp.status_code == 200


@patch("src.lambdas.query_handler.handler.handler")
def test_get_job_not_found_returns_404(mock_handler, client):
    mock_handler.return_value = lambda_response(404, {"error": "não encontrado"})
    resp = client.get("/jobs/nope")
    assert resp.status_code == 404


# --- GET /jobs ---

@patch("src.lambdas.query_handler.handler.handler")
def test_list_jobs_returns_200(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"jobs": [], "count": 0})
    resp = client.get("/jobs")
    assert resp.status_code == 200


@patch("src.lambdas.query_handler.handler.handler")
def test_list_jobs_passes_query_params(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"jobs": [], "count": 0})
    client.get("/jobs?status=completed&provider=ollama")
    event = mock_handler.call_args[0][0]
    assert event["queryStringParameters"].get("status") == "completed"
    assert event["queryStringParameters"].get("provider") == "ollama"


@patch("src.lambdas.query_handler.handler.handler")
def test_list_jobs_rawpath_is_jobs(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"jobs": [], "count": 0})
    client.get("/jobs")
    event = mock_handler.call_args[0][0]
    assert event["rawPath"] == "/jobs"


# --- GET /metrics ---

@patch("src.lambdas.metrics_handler.handler.handler")
def test_metrics_returns_200(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"total_jobs": 0})
    resp = client.get("/metrics")
    assert resp.status_code == 200


@patch("src.lambdas.metrics_handler.handler.handler")
def test_metrics_passes_period_days_param(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"total_jobs": 0})
    client.get("/metrics?period_days=7")
    event = mock_handler.call_args[0][0]
    assert event["queryStringParameters"].get("period_days") == "7"


@patch("src.lambdas.metrics_handler.handler.handler")
def test_metrics_content_type_is_json(mock_handler, client):
    mock_handler.return_value = lambda_response(200, {"total_jobs": 0})
    resp = client.get("/metrics")
    assert "application/json" in resp.content_type
