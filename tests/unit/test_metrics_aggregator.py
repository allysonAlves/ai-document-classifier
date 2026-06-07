from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import MagicMock, patch

from src.lambdas.metrics_handler.aggregator import aggregate_metrics


def make_jobs(provider: str, cost: str, category: str, count: int = 1, latency_ms: int = 2000):
    return [
        {
            "status": "completed",
            "llm_provider": provider,
            "cost_usd": cost,
            "category": category,
            "created_at": datetime.now(UTC).isoformat(),
            "latency_ms": latency_ms,
        }
        for _ in range(count)
    ]


def mock_table(items: list) -> MagicMock:
    resource = MagicMock()
    resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    return resource


# --- critério 8: tabela vazia ---

@patch("boto3.resource")
def test_metrics_empty_returns_valid_structure(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    metrics = aggregate_metrics("test-table")
    assert metrics["total_jobs"] == 0
    assert "by_provider" in metrics
    assert "category_distribution" in metrics
    assert "cost_comparison" in metrics


@patch("boto3.resource")
def test_metrics_empty_total_cost_zero(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    metrics = aggregate_metrics("test-table")
    assert Decimal(metrics["total_cost_usd"]) == Decimal("0")


@patch("boto3.resource")
def test_metrics_empty_no_exception(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    metrics = aggregate_metrics("test-table")
    assert metrics["cost_comparison"]["savings_pct"] == "0.00"


# --- critério 3: custo Ollama sempre zero ---

@patch("boto3.resource")
def test_ollama_cost_is_zero(mock_resource):
    jobs = make_jobs("ollama", "0.00", "Nota Fiscal", count=5)
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert Decimal(metrics["by_provider"]["ollama"]["total_cost_usd"]) == Decimal("0")


# --- critério 2: stats separadas por provider ---

@patch("boto3.resource")
def test_by_provider_has_separate_stats(mock_resource):
    jobs = (
        make_jobs("ollama", "0.00", "Contrato", count=3) +
        make_jobs("claude-haiku-4-5", "0.00000240", "Nota Fiscal", count=2)
    )
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert "ollama" in metrics["by_provider"]
    assert "claude-haiku-4-5" in metrics["by_provider"]
    assert metrics["by_provider"]["ollama"]["total_jobs"] == 3
    assert metrics["by_provider"]["claude-haiku-4-5"]["total_jobs"] == 2


# --- critério 5: category_distribution agrega todos os providers ---

@patch("boto3.resource")
def test_category_distribution_aggregates_all_providers(mock_resource):
    jobs = (
        make_jobs("ollama", "0.00", "Contrato", count=3) +
        make_jobs("claude-haiku-4-5", "0.00001", "Contrato", count=2)
    )
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["category_distribution"]["Contrato"] == 5


@patch("boto3.resource")
def test_category_distribution_multiple_categories(mock_resource):
    jobs = (
        make_jobs("ollama", "0.00", "Nota Fiscal", count=4) +
        make_jobs("ollama", "0.00", "Contrato", count=2) +
        make_jobs("claude-haiku-4-5", "0.00001", "Nota Fiscal", count=1)
    )
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["category_distribution"]["Nota Fiscal"] == 5
    assert metrics["category_distribution"]["Contrato"] == 2


# --- critério 4: savings_pct 100% quando há ollama + claude ---

@patch("boto3.resource")
def test_savings_pct_100_when_ollama_and_claude_mixed(mock_resource):
    jobs = (
        make_jobs("ollama", "0.00", "Contrato", count=5) +
        make_jobs("claude-haiku-4-5", "0.00000240", "Contrato", count=2)
    )
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["cost_comparison"]["savings_pct"] == "100.00"


@patch("boto3.resource")
def test_savings_pct_zero_when_only_ollama(mock_resource):
    jobs = make_jobs("ollama", "0.00", "Contrato", count=5)
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["cost_comparison"]["savings_pct"] == "0.00"


@patch("boto3.resource")
def test_savings_pct_zero_when_only_claude(mock_resource):
    jobs = make_jobs("claude-haiku-4-5", "0.00000240", "Contrato", count=3)
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["cost_comparison"]["savings_pct"] == "0.00"


@patch("boto3.resource")
def test_claude_equivalent_cost_computed(mock_resource):
    jobs = (
        make_jobs("ollama", "0.00", "Contrato", count=2) +
        make_jobs("claude-haiku-4-5", "0.00000240", "Contrato", count=1)
    )
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    # claude_avg = 0.00000240, ollama_jobs = 2, hypothetical = 0.00000480
    assert Decimal(metrics["cost_comparison"]["claude_equivalent_cost"]) == Decimal("0.00000480")


# --- critério 9: latências p50/p95 ---

@patch("boto3.resource")
def test_latency_p50_p95_calculated_correctly(mock_resource):
    latencies = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
    jobs = [
        {
            "status": "completed",
            "llm_provider": "ollama",
            "cost_usd": "0.00",
            "category": "Outro",
            "created_at": datetime.now(UTC).isoformat(),
            "latency_ms": lat,
        }
        for lat in latencies
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    stats = metrics["by_provider"]["ollama"]
    # p50: sorted[10 // 2] = sorted[5] = 600
    assert stats["p50_latency_ms"] == 600
    # p95: sorted[int(10 * 0.95)] = sorted[9] = 1000
    assert stats["p95_latency_ms"] == 1000


@patch("boto3.resource")
def test_latency_zero_when_no_latency_data(mock_resource):
    jobs = [
        {
            "status": "completed",
            "llm_provider": "ollama",
            "cost_usd": "0.00",
            "category": "Outro",
            "created_at": datetime.now(UTC).isoformat(),
        }
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    stats = metrics["by_provider"]["ollama"]
    assert stats["avg_latency_ms"] == 0
    assert stats["p50_latency_ms"] == 0
    assert stats["p95_latency_ms"] == 0


@patch("boto3.resource")
def test_avg_latency_correct(mock_resource):
    jobs = [
        {
            "status": "completed",
            "llm_provider": "ollama",
            "cost_usd": "0.00",
            "category": "Outro",
            "created_at": datetime.now(UTC).isoformat(),
            "latency_ms": lat,
        }
        for lat in [1000, 2000, 3000]
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["by_provider"]["ollama"]["avg_latency_ms"] == 2000


# --- critério 6/7: period_days passado para scan ---

@patch("boto3.resource")
def test_scan_called_with_filter_expression(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    aggregate_metrics("test-table", period_days=7)
    mock_resource.return_value.Table.return_value.scan.assert_called_once()
    kwargs = mock_resource.return_value.Table.return_value.scan.call_args.kwargs
    assert "FilterExpression" in kwargs


# --- avg_cost_usd ---

@patch("boto3.resource")
def test_avg_cost_per_job(mock_resource):
    jobs = (
        make_jobs("claude-haiku-4-5", "0.00000200", "Outro", count=1) +
        make_jobs("claude-haiku-4-5", "0.00000400", "Outro", count=1)
    )
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    avg = Decimal(metrics["by_provider"]["claude-haiku-4-5"]["avg_cost_usd"])
    assert avg == Decimal("0.00000300")


# --- total_jobs ---

@patch("boto3.resource")
def test_total_jobs_sums_all_providers(mock_resource):
    jobs = (
        make_jobs("ollama", "0.00", "Contrato", count=3) +
        make_jobs("claude-haiku-4-5", "0.00000240", "Nota Fiscal", count=2)
    )
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["total_jobs"] == 5


# --- period field ---

@patch("boto3.resource")
def test_period_field_reflects_period_days(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    metrics = aggregate_metrics("test-table", period_days=7)
    assert metrics["period"] == "last_7_days"


@patch("boto3.resource")
def test_period_default_is_30_days(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    metrics = aggregate_metrics("test-table")
    assert metrics["period"] == "last_30_days"


# --- ollama_equivalent_cost sempre zero ---

@patch("boto3.resource")
def test_ollama_equivalent_cost_always_zero(mock_resource):
    jobs = make_jobs("ollama", "0.00", "Contrato", count=10)
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["cost_comparison"]["ollama_equivalent_cost"] == "0.00000000"
