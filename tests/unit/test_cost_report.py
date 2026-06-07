from decimal import Decimal
from unittest.mock import MagicMock, patch

from src.cost.report import generate_cost_report


def make_mock_resource(items: list[dict]) -> MagicMock:
    resource = MagicMock()
    resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    return resource


# --- empty table ---

@patch("boto3.resource")
def test_report_empty_table(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    report = generate_cost_report("test-table")
    assert report["total_jobs"] == 0
    assert report["total_cost_usd"] == "0"
    assert report["by_provider"] == {}


@patch("boto3.resource")
def test_report_empty_table_no_exception(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    report = generate_cost_report("test-table")
    assert "savings_vs_claude" in report
    assert Decimal(report["savings_vs_claude"]) == Decimal("0")


# --- grouping ---

@patch("boto3.resource")
def test_report_groups_by_provider(mock_resource):
    items = [
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Contrato"},
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Nota Fiscal"},
        {"status": "completed", "llm_provider": "claude-haiku-4-5", "cost_usd": "0.00000240", "category": "Contrato"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    assert "ollama" in report["by_provider"]
    assert report["by_provider"]["ollama"]["total_jobs"] == 2
    assert report["by_provider"]["claude-haiku-4-5"]["total_jobs"] == 1
    assert report["total_jobs"] == 3


@patch("boto3.resource")
def test_report_categories_counted_per_provider(mock_resource):
    items = [
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Contrato"},
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Contrato"},
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Nota Fiscal"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    cats = report["by_provider"]["ollama"]["categories"]
    assert cats["Contrato"] == 2
    assert cats["Nota Fiscal"] == 1


@patch("boto3.resource")
def test_report_total_cost_is_sum_across_providers(mock_resource):
    items = [
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Outro"},
        {"status": "completed", "llm_provider": "claude-haiku-4-5", "cost_usd": "0.00000240", "category": "Outro"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    assert Decimal(report["total_cost_usd"]) == Decimal("0.00") + Decimal("0.00000240")


# --- custos por provider ---

@patch("boto3.resource")
def test_report_ollama_total_cost_zero(mock_resource):
    items = [
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Outro"},
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Outro"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    assert Decimal(report["by_provider"]["ollama"]["total_cost_usd"]) == Decimal("0")


@patch("boto3.resource")
def test_report_avg_cost_per_job(mock_resource):
    items = [
        {"status": "completed", "llm_provider": "claude-haiku-4-5", "cost_usd": "0.00000200", "category": "Outro"},
        {"status": "completed", "llm_provider": "claude-haiku-4-5", "cost_usd": "0.00000400", "category": "Outro"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    avg = Decimal(report["by_provider"]["claude-haiku-4-5"]["avg_cost_usd"])
    assert avg == Decimal("0.00000300")


# --- savings ---

@patch("boto3.resource")
def test_report_savings_is_claude_avg_times_ollama_count(mock_resource):
    """savings = claude_avg_cost × número de jobs Ollama."""
    items = [
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Outro"},
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Outro"},
        {"status": "completed", "llm_provider": "claude-haiku-4-5", "cost_usd": "0.00000240", "category": "Outro"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    claude_avg = Decimal(report["by_provider"]["claude-haiku-4-5"]["avg_cost_usd"])
    ollama_count = report["by_provider"]["ollama"]["total_jobs"]
    expected = (claude_avg * ollama_count).quantize(Decimal("0.00000001"))
    assert Decimal(report["savings_vs_claude"]) == expected


@patch("boto3.resource")
def test_report_savings_zero_when_no_claude_jobs(mock_resource):
    items = [
        {"status": "completed", "llm_provider": "ollama", "cost_usd": "0.00", "category": "Outro"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    assert Decimal(report["savings_vs_claude"]) == Decimal("0")


@patch("boto3.resource")
def test_report_savings_zero_when_no_ollama_jobs(mock_resource):
    items = [
        {"status": "completed", "llm_provider": "claude-haiku-4-5", "cost_usd": "0.00000240", "category": "Outro"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    assert Decimal(report["savings_vs_claude"]) == Decimal("0")


# --- período ---

@patch("boto3.resource")
def test_report_period_defaults_to_all(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    report = generate_cost_report("test-table")
    assert report["period_start"] == "all"
    assert report["period_end"] == "all"


@patch("boto3.resource")
def test_report_period_stored_in_result(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    report = generate_cost_report("test-table", period_start="2026-01-01", period_end="2026-06-30")
    assert report["period_start"] == "2026-01-01"
    assert report["period_end"] == "2026-06-30"


@patch("boto3.resource")
def test_report_scan_called_once(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    generate_cost_report("test-table")
    mock_resource.return_value.Table.return_value.scan.assert_called_once()


@patch("boto3.resource")
def test_report_missing_cost_usd_defaults_to_zero(mock_resource):
    """Jobs sem cost_usd no DynamoDB não devem causar erro."""
    items = [
        {"status": "completed", "llm_provider": "ollama", "category": "Outro"},
    ]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    assert Decimal(report["by_provider"]["ollama"]["total_cost_usd"]) == Decimal("0")


@patch("boto3.resource")
def test_report_missing_provider_uses_unknown(mock_resource):
    items = [{"status": "completed", "cost_usd": "0.00", "category": "Outro"}]
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": items}
    report = generate_cost_report("test-table")
    assert "unknown" in report["by_provider"]
