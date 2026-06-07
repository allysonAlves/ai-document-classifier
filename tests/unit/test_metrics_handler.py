import json
from unittest.mock import patch

from src.lambdas.metrics_handler.handler import handler


def make_event(params: dict | None = None) -> dict:
    return {
        "queryStringParameters": params or {},
    }


def make_metrics_response(**overrides) -> dict:
    base = {
        "period": "last_30_days",
        "total_jobs": 0,
        "total_cost_usd": "0.00000000",
        "by_provider": {},
        "category_distribution": {},
        "cost_comparison": {
            "ollama_equivalent_cost": "0.00000000",
            "claude_equivalent_cost": "0.00000000",
            "savings_pct": "0.00",
            "note": "Usando Ollama, você teria economizado $0.00000000 neste período",
        },
    }
    base.update(overrides)
    return base


# --- critério 1: retorna 200 com schema completo ---

@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_returns_200(mock_agg):
    mock_agg.return_value = make_metrics_response()
    result = handler(make_event(), None)
    assert result["statusCode"] == 200


@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_response_has_required_keys(mock_agg):
    mock_agg.return_value = make_metrics_response()
    result = handler(make_event(), None)
    body = json.loads(result["body"])
    for key in ("period", "total_jobs", "total_cost_usd", "by_provider",
                 "category_distribution", "cost_comparison"):
        assert key in body


@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_content_type_header(mock_agg):
    mock_agg.return_value = make_metrics_response()
    result = handler(make_event(), None)
    assert result["headers"]["Content-Type"] == "application/json"


# --- critério 6: period_days=7 passa 7 ao aggregator ---

@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_passes_period_days(mock_agg):
    mock_agg.return_value = make_metrics_response(period="last_7_days")
    handler(make_event({"period_days": "7"}), None)
    mock_agg.assert_called_once_with(mock_agg.call_args.args[0], period_days=7)


@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_default_period_days_is_30(mock_agg):
    mock_agg.return_value = make_metrics_response()
    handler(make_event(), None)
    mock_agg.assert_called_once_with(mock_agg.call_args.args[0], period_days=30)


# --- critério 7: period_days=400 clampado para 365 ---

@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_period_days_clamped_to_365(mock_agg):
    mock_agg.return_value = make_metrics_response()
    handler(make_event({"period_days": "400"}), None)
    mock_agg.assert_called_once_with(mock_agg.call_args.args[0], period_days=365)


@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_period_days_clamped_to_min_1(mock_agg):
    mock_agg.return_value = make_metrics_response()
    handler(make_event({"period_days": "0"}), None)
    mock_agg.assert_called_once_with(mock_agg.call_args.args[0], period_days=1)


@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_period_days_365_exact(mock_agg):
    mock_agg.return_value = make_metrics_response()
    handler(make_event({"period_days": "365"}), None)
    mock_agg.assert_called_once_with(mock_agg.call_args.args[0], period_days=365)


# --- body é JSON válido ---

@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_body_is_valid_json(mock_agg):
    mock_agg.return_value = make_metrics_response()
    result = handler(make_event(), None)
    # não deve lançar exceção
    body = json.loads(result["body"])
    assert isinstance(body, dict)


# --- queryStringParameters ausente ou None ---

@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_no_query_params(mock_agg):
    mock_agg.return_value = make_metrics_response()
    result = handler({}, None)
    assert result["statusCode"] == 200


@patch("src.lambdas.metrics_handler.handler.aggregate_metrics")
def test_handler_null_query_params(mock_agg):
    mock_agg.return_value = make_metrics_response()
    result = handler({"queryStringParameters": None}, None)
    assert result["statusCode"] == 200
