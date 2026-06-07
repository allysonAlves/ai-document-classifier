# Spec 11 — Metrics Lambda

## Objetivo

Lambda que expõe `GET /metrics` com métricas agregadas:
custo total, custo médio por provider, latência p50/p95, distribuição de categorias.
Este endpoint é o principal diferencial de portfólio — mostra Ollama vs Claude lado a lado.

## Pré-requisitos

- spec-09 (cost tracking — dados de custo no DynamoDB)
- spec-10 (jobs sendo consultados)

## Estrutura de Arquivos

```
src/
  lambdas/
    metrics_handler/
      handler.py             # GET /metrics
      aggregator.py          # agrega métricas do DynamoDB
tests/
  unit/
    test_metrics_handler.py
    test_metrics_aggregator.py
```

## Schema de Resposta da API

```json
{
  "period": "last_30_days",
  "total_jobs": 142,
  "total_cost_usd": "0.00342180",
  "by_provider": {
    "ollama": {
      "total_jobs": 120,
      "total_cost_usd": "0.00000000",
      "avg_cost_usd": "0.00000000",
      "avg_latency_ms": 3200,
      "p50_latency_ms": 2800,
      "p95_latency_ms": 6100,
      "categories": {
        "Nota Fiscal": 45,
        "Contrato": 32,
        "Comprovante de Pagamento": 28,
        "Identidade": 10,
        "Extrato Bancário": 3,
        "Outro": 2
      }
    },
    "claude-haiku-4-5": {
      "total_jobs": 22,
      "total_cost_usd": "0.00342180",
      "avg_cost_usd": "0.00015554",
      "avg_latency_ms": 1200,
      "p50_latency_ms": 1050,
      "p95_latency_ms": 2300,
      "categories": {
        "Nota Fiscal": 8,
        "Contrato": 7,
        "Comprovante de Pagamento": 5,
        "Outro": 2
      }
    }
  },
  "category_distribution": {
    "Nota Fiscal": 53,
    "Contrato": 39,
    "Comprovante de Pagamento": 33,
    "Identidade": 10,
    "Extrato Bancário": 3,
    "Outro": 4
  },
  "cost_comparison": {
    "ollama_equivalent_cost": "0.00000000",
    "claude_equivalent_cost": "0.02208820",
    "savings_pct": "100.00",
    "note": "Usando Ollama, você teria economizado $0.02208820 neste período"
  }
}
```

## Aggregator (src/lambdas/metrics_handler/aggregator.py)

```python
import statistics
from decimal import Decimal
from typing import Any
import boto3
from boto3.dynamodb.conditions import Attr


def aggregate_metrics(table_name: str, period_days: int = 30) -> dict[str, Any]:
    from datetime import datetime, timedelta
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(table_name)

    cutoff = (datetime.utcnow() - timedelta(days=period_days)).isoformat()
    response = table.scan(
        FilterExpression=Attr("status").eq("completed") & Attr("created_at").gte(cutoff)
    )
    jobs = response["Items"]

    by_provider: dict[str, dict] = {}
    for job in jobs:
        provider = job.get("llm_provider", "unknown")
        if provider not in by_provider:
            by_provider[provider] = {"costs": [], "latencies": [], "categories": {}}

        cost = Decimal(job.get("cost_usd", "0"))
        by_provider[provider]["costs"].append(cost)

        if job.get("latency_ms"):
            by_provider[provider]["latencies"].append(int(job["latency_ms"]))

        category = job.get("category", "Outro")
        by_provider[provider]["categories"][category] = \
            by_provider[provider]["categories"].get(category, 0) + 1

    provider_stats = {}
    for provider, data in by_provider.items():
        costs = data["costs"]
        latencies = data["latencies"]
        total_cost = sum(costs, Decimal("0"))
        avg_cost = total_cost / len(costs) if costs else Decimal("0")
        sorted_lat = sorted(latencies)
        provider_stats[provider] = {
            "total_jobs": len(costs),
            "total_cost_usd": str(total_cost.quantize(Decimal("0.00000001"))),
            "avg_cost_usd": str(avg_cost.quantize(Decimal("0.00000001"))),
            "avg_latency_ms": int(statistics.mean(latencies)) if latencies else 0,
            "p50_latency_ms": sorted_lat[len(sorted_lat) // 2] if sorted_lat else 0,
            "p95_latency_ms": sorted_lat[int(len(sorted_lat) * 0.95)] if sorted_lat else 0,
            "categories": data["categories"],
        }

    # Distribuição global de categorias
    all_categories: dict[str, int] = {}
    for data in by_provider.values():
        for cat, count in data["categories"].items():
            all_categories[cat] = all_categories.get(cat, 0) + count

    # Comparação de custo
    ollama_jobs = sum(
        len(d["costs"]) for p, d in by_provider.items() if "ollama" in p
    )
    claude_avg = next(
        (sum(d["costs"], Decimal("0")) / len(d["costs"])
         for p, d in by_provider.items()
         if "claude" in p and d["costs"]),
        Decimal("0"),
    )
    hypothetical_claude_cost = (claude_avg * ollama_jobs).quantize(Decimal("0.00000001"))
    savings_pct = "100.00" if hypothetical_claude_cost > 0 else "0.00"

    total_jobs = sum(len(d["costs"]) for d in by_provider.values())
    total_cost = sum(
        sum(d["costs"], Decimal("0")) for d in by_provider.values()
    )

    return {
        "period": f"last_{period_days}_days",
        "total_jobs": total_jobs,
        "total_cost_usd": str(total_cost.quantize(Decimal("0.00000001"))),
        "by_provider": provider_stats,
        "category_distribution": all_categories,
        "cost_comparison": {
            "ollama_equivalent_cost": "0.00000000",
            "claude_equivalent_cost": str(hypothetical_claude_cost),
            "savings_pct": savings_pct,
            "note": f"Usando Ollama, você teria economizado ${hypothetical_claude_cost} neste período",
        },
    }
```

## Handler (src/lambdas/metrics_handler/handler.py)

```python
import json
import os
from src.lambdas.metrics_handler.aggregator import aggregate_metrics


DYNAMODB_TABLE = os.environ["DYNAMODB_JOBS_TABLE"]


def handler(event: dict, context: object) -> dict:
    params = event.get("queryStringParameters") or {}
    period_days = int(params.get("period_days", 30))
    period_days = max(1, min(365, period_days))  # clamp 1–365

    metrics = aggregate_metrics(DYNAMODB_TABLE, period_days=period_days)
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(metrics, default=str),
    }
```

## Critérios de Aceite

1. `GET /metrics` retorna `200` com schema completo
2. `by_provider` contém stats separadas para cada provider que processou jobs
3. Custo total Ollama é sempre `"0.00000000"`
4. `cost_comparison.savings_pct` é `"100.00"` quando todos os jobs usaram Ollama
5. `category_distribution` agrega todas as categorias de todos os providers
6. `GET /metrics?period_days=7` retorna apenas os últimos 7 dias
7. `GET /metrics?period_days=400` retorna no máximo 365 dias
8. Com DynamoDB vazio, retorna estrutura válida com zeros (não lança exceção)
9. Latências p50/p95 calculadas corretamente

## Casos de Teste

### Unitários

```python
# tests/unit/test_metrics_aggregator.py
from decimal import Decimal
from unittest.mock import patch, MagicMock
from src.lambdas.metrics_handler.aggregator import aggregate_metrics


def make_jobs(provider: str, cost: str, category: str, count: int = 1):
    from datetime import datetime
    return [
        {
            "status": "completed",
            "llm_provider": provider,
            "cost_usd": cost,
            "category": category,
            "created_at": datetime.utcnow().isoformat(),
            "latency_ms": 2000,
        }
        for _ in range(count)
    ]


@patch("boto3.resource")
def test_metrics_empty_returns_valid_structure(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    metrics = aggregate_metrics("test-table")
    assert metrics["total_jobs"] == 0
    assert "by_provider" in metrics
    assert "category_distribution" in metrics
    assert "cost_comparison" in metrics


@patch("boto3.resource")
def test_ollama_cost_is_zero(mock_resource):
    jobs = make_jobs("ollama", "0.00", "Nota Fiscal", count=5)
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert Decimal(metrics["by_provider"]["ollama"]["total_cost_usd"]) == Decimal("0")


@patch("boto3.resource")
def test_category_distribution_aggregates_all_providers(mock_resource):
    jobs = (
        make_jobs("ollama", "0.00", "Contrato", count=3) +
        make_jobs("claude-haiku-4-5", "0.00001", "Contrato", count=2)
    )
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": jobs}
    metrics = aggregate_metrics("test-table")
    assert metrics["category_distribution"]["Contrato"] == 5
```
