import json
from datetime import UTC, datetime

import boto3
import pytest
from moto import mock_aws

from src.lambdas.query_handler.handler import handler

REGION = "us-east-1"
JOBS_TABLE = "test-jobs-query"


@pytest.fixture(autouse=True)
def aws_env(monkeypatch):
    monkeypatch.setenv("JOBS_TABLE", JOBS_TABLE)
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")

    import src.lambdas.query_handler.handler as handler_module
    handler_module.JOBS_TABLE = JOBS_TABLE
    yield
    handler_module.JOBS_TABLE = ""


@pytest.fixture()
def dynamo_table():
    with mock_aws():
        dynamodb = boto3.resource("dynamodb", region_name=REGION)
        table = dynamodb.create_table(
            TableName=JOBS_TABLE,
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        table.wait_until_exists()
        yield table


def make_event(path: str, params: dict | None = None) -> dict:
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": "GET"}},
        "queryStringParameters": params or {},
    }


def seed_job(table, job_id: str, status: str = "completed", provider: str = "ollama",
             category: str = "Nota Fiscal") -> dict:
    item = {
        "job_id": job_id,
        "status": status,
        "llm_provider": provider,
        "category": category,
        "created_at": datetime.now(UTC).isoformat(),
        "cost_usd": "0.00",
    }
    table.put_item(Item=item)
    return item


@pytest.mark.integration
def test_get_job_exists(dynamo_table):
    seed_job(dynamo_table, "integ-job-001")
    result = handler(make_event("/jobs/integ-job-001"), None)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["job_id"] == "integ-job-001"


@pytest.mark.integration
def test_get_job_not_found(dynamo_table):
    result = handler(make_event("/jobs/does-not-exist"), None)
    assert result["statusCode"] == 404


@pytest.mark.integration
def test_list_jobs_returns_all(dynamo_table):
    for i in range(3):
        seed_job(dynamo_table, f"list-job-{i:03}")
    result = handler(make_event("/jobs"), None)
    body = json.loads(result["body"])
    assert body["count"] == 3
    assert len(body["jobs"]) == 3


@pytest.mark.integration
def test_list_jobs_status_filter(dynamo_table):
    seed_job(dynamo_table, "pending-1", status="pending")
    seed_job(dynamo_table, "completed-1", status="completed")
    seed_job(dynamo_table, "completed-2", status="completed")

    result = handler(make_event("/jobs", {"status": "completed"}), None)
    body = json.loads(result["body"])
    assert all(j["status"] == "completed" for j in body["jobs"])
    assert body["count"] == 2


@pytest.mark.integration
def test_list_jobs_provider_filter(dynamo_table):
    seed_job(dynamo_table, "ollama-1", provider="ollama")
    seed_job(dynamo_table, "claude-1", provider="claude-haiku-4-5")

    result = handler(make_event("/jobs", {"provider": "ollama"}), None)
    body = json.loads(result["body"])
    assert all(j["llm_provider"] == "ollama" for j in body["jobs"])


@pytest.mark.integration
def test_list_jobs_category_filter(dynamo_table):
    seed_job(dynamo_table, "nf-1", category="Nota Fiscal")
    seed_job(dynamo_table, "ct-1", category="Contrato")

    result = handler(make_event("/jobs", {"category": "Nota Fiscal"}), None)
    body = json.loads(result["body"])
    assert all(j["category"] == "Nota Fiscal" for j in body["jobs"])


@pytest.mark.integration
def test_list_jobs_combined_filters(dynamo_table):
    seed_job(dynamo_table, "match-1", status="completed", provider="ollama")
    seed_job(dynamo_table, "no-match-1", status="pending", provider="ollama")
    seed_job(dynamo_table, "no-match-2", status="completed", provider="claude-haiku-4-5")

    result = handler(make_event("/jobs", {"status": "completed", "provider": "ollama"}), None)
    body = json.loads(result["body"])
    assert body["count"] == 1
    assert body["jobs"][0]["job_id"] == "match-1"
