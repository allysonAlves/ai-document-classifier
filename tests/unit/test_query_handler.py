import base64
import json
from unittest.mock import MagicMock, patch

from src.lambdas.query_handler.handler import (
    PAGE_SIZE_DEFAULT,
    PAGE_SIZE_MAX,
    handler,
)


def make_event(path: str, params: dict | None = None, method: str = "GET") -> dict:
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
        "queryStringParameters": params or {},
    }


def make_table_mock(item: dict | None = None, items: list | None = None, last_key: dict | None = None) -> MagicMock:
    table = MagicMock()
    if item is not None:
        table.get_item.return_value = {"Item": item}
    else:
        table.get_item.return_value = {}
    scan_response = {"Items": items or []}
    if last_key:
        scan_response["LastEvaluatedKey"] = last_key
    table.scan.return_value = scan_response
    return table


# --- GET /jobs/{id} ---

@patch("boto3.resource")
def test_get_job_found(mock_resource):
    table = make_table_mock(item={"job_id": "abc123", "status": "completed"})
    mock_resource.return_value.Table.return_value = table

    result = handler(make_event("/jobs/abc123"), None)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["job_id"] == "abc123"


@patch("boto3.resource")
def test_get_job_returns_all_fields(mock_resource):
    job = {
        "job_id": "xyz", "status": "completed", "category": "Nota Fiscal",
        "confidence": "0.92", "cost_usd": "0.00000240",
    }
    table = make_table_mock(item=job)
    mock_resource.return_value.Table.return_value = table

    body = json.loads(handler(make_event("/jobs/xyz"), None)["body"])
    for key in job:
        assert key in body


@patch("boto3.resource")
def test_get_job_not_found(mock_resource):
    table = make_table_mock()
    mock_resource.return_value.Table.return_value = table

    result = handler(make_event("/jobs/nonexistent"), None)
    assert result["statusCode"] == 404
    assert "error" in json.loads(result["body"])


@patch("boto3.resource")
def test_get_job_not_found_message_contains_id(mock_resource):
    table = make_table_mock()
    mock_resource.return_value.Table.return_value = table

    result = handler(make_event("/jobs/missing-id"), None)
    body = json.loads(result["body"])
    assert "missing-id" in body["error"]


@patch("boto3.resource")
def test_get_job_url_encoded_id(mock_resource):
    table = make_table_mock(item={"job_id": "job id with spaces"})
    mock_resource.return_value.Table.return_value = table

    result = handler(make_event("/jobs/job%20id%20with%20spaces"), None)
    assert result["statusCode"] == 200


@patch("boto3.resource")
def test_get_job_calls_dynamo_with_correct_key(mock_resource):
    table = make_table_mock(item={"job_id": "key-123"})
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs/key-123"), None)
    table.get_item.assert_called_once_with(Key={"job_id": "key-123"})


# --- GET /jobs (list) ---

@patch("boto3.resource")
def test_list_jobs_default_limit(mock_resource):
    table = make_table_mock(items=[{"job_id": f"job{i}"} for i in range(5)])
    mock_resource.return_value.Table.return_value = table

    result = handler(make_event("/jobs"), None)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["count"] == 5
    assert "jobs" in body


@patch("boto3.resource")
def test_list_jobs_uses_default_page_size(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs"), None)
    assert table.scan.call_args.kwargs["Limit"] == PAGE_SIZE_DEFAULT


@patch("boto3.resource")
def test_list_jobs_limit_respected(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"limit": "50"}), None)
    assert table.scan.call_args.kwargs["Limit"] == 50


@patch("boto3.resource")
def test_list_jobs_limit_capped_at_100(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"limit": "500"}), None)
    assert table.scan.call_args.kwargs["Limit"] == PAGE_SIZE_MAX


@patch("boto3.resource")
def test_list_jobs_limit_exactly_max(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"limit": "100"}), None)
    assert table.scan.call_args.kwargs["Limit"] == 100


# --- filtros ---

@patch("boto3.resource")
def test_list_jobs_with_status_filter(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"status": "completed"}), None)
    assert "FilterExpression" in table.scan.call_args.kwargs


@patch("boto3.resource")
def test_list_jobs_with_provider_filter(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"provider": "ollama"}), None)
    assert "FilterExpression" in table.scan.call_args.kwargs


@patch("boto3.resource")
def test_list_jobs_with_category_filter(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"category": "Nota Fiscal"}), None)
    assert "FilterExpression" in table.scan.call_args.kwargs


@patch("boto3.resource")
def test_list_jobs_combined_filters(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"status": "completed", "provider": "ollama"}), None)
    assert "FilterExpression" in table.scan.call_args.kwargs


@patch("boto3.resource")
def test_list_jobs_no_filter_when_no_params(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs"), None)
    assert "FilterExpression" not in table.scan.call_args.kwargs


# --- paginação ---

@patch("boto3.resource")
def test_list_jobs_includes_next_token_when_more_pages(mock_resource):
    last_key = {"job_id": "last-job"}
    table = make_table_mock(items=[{"job_id": "job1"}], last_key=last_key)
    mock_resource.return_value.Table.return_value = table

    body = json.loads(handler(make_event("/jobs"), None)["body"])
    assert "next_token" in body


@patch("boto3.resource")
def test_list_jobs_no_next_token_when_last_page(mock_resource):
    table = make_table_mock(items=[{"job_id": "job1"}])
    mock_resource.return_value.Table.return_value = table

    body = json.loads(handler(make_event("/jobs"), None)["body"])
    assert "next_token" not in body


@patch("boto3.resource")
def test_list_jobs_next_token_is_base64(mock_resource):
    last_key = {"job_id": "cursor-job"}
    table = make_table_mock(items=[], last_key=last_key)
    mock_resource.return_value.Table.return_value = table

    body = json.loads(handler(make_event("/jobs"), None)["body"])
    token = body["next_token"]
    # deve ser base64 decodificável
    decoded = json.loads(base64.b64decode(token))
    assert decoded == last_key


@patch("boto3.resource")
def test_list_jobs_uses_next_token_as_exclusive_start(mock_resource):
    table = make_table_mock(items=[])
    mock_resource.return_value.Table.return_value = table

    last_key = {"job_id": "start-from-here"}
    token = base64.b64encode(json.dumps(last_key).encode()).decode()

    handler(make_event("/jobs", {"next_token": token}), None)
    assert table.scan.call_args.kwargs["ExclusiveStartKey"] == last_key


# --- roteamento ---

def test_wrong_method_returns_405():
    result = handler(make_event("/jobs", method="POST"), None)
    assert result["statusCode"] == 405


def test_wrong_method_delete_returns_405():
    result = handler(make_event("/jobs/abc123", method="DELETE"), None)
    assert result["statusCode"] == 405


def test_unknown_route_returns_404():
    result = handler(make_event("/unknown-path"), None)
    assert result["statusCode"] == 404


def test_response_has_content_type_header():
    result = handler(make_event("/jobs/abc", method="DELETE"), None)
    assert result["headers"]["Content-Type"] == "application/json"


# --- serialização ---

@patch("boto3.resource")
def test_decimal_fields_serialized_as_string(mock_resource):
    from decimal import Decimal
    table = make_table_mock(item={"job_id": "dec-1", "cost_usd": Decimal("0.00000240")})
    mock_resource.return_value.Table.return_value = table

    body = json.loads(handler(make_event("/jobs/dec-1"), None)["body"])
    assert isinstance(body["cost_usd"], str)
