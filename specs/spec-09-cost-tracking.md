# Spec 09 — Cost Tracking

## Objetivo

Registrar custo por request no DynamoDB, incluindo `$0.00` para Ollama.
Gerar relatório comparativo Ollama vs Claude — o diferencial visual do projeto.

## Pré-requisitos

- spec-07 (modelo Job com campo `cost_usd`)
- spec-08 (processor salva custo no DynamoDB)

## Estrutura de Arquivos

```
src/
  cost/
    __init__.py
    tracker.py             # CostTracker — agrega e formata custos
    report.py              # gera relatório comparativo
tests/
  unit/
    test_cost_tracker.py
    test_cost_report.py
```

## Schema de Custo no DynamoDB

O campo `cost_usd` no item Job armazena o custo total (OCR + LLM) como string decimal.
Para rastreamento detalhado, o item tem campos adicionais:

```python
# Adicionado ao modelo Job (spec-07)
class Job(BaseModel):
    # ... campos existentes ...
    cost_usd: Decimal | None = None                  # custo total
    cost_breakdown: dict[str, str] = Field(          # custo por componente
        default_factory=dict
    )
    # Ex: {"ocr": "0.0015", "llm_haiku": "0.00000240", "llm_sonnet": "0.00004500"}
```

## CostTracker (src/cost/tracker.py)

```python
from decimal import Decimal
from typing import TypedDict

from src.providers.base import ClassificationResult, OCRResult


class CostBreakdown(TypedDict):
    ocr: str
    llm: str
    total: str
    provider: str
    model: str


class CostTracker:
    @staticmethod
    def calculate(
        classification: ClassificationResult,
        ocr_result: OCRResult,
    ) -> CostBreakdown:
        total = classification.cost_usd + ocr_result.cost_usd
        return CostBreakdown(
            ocr=str(ocr_result.cost_usd),
            llm=str(classification.cost_usd),
            total=str(total),
            provider=classification.provider,
            model=classification.model,
        )

    @staticmethod
    def format_for_display(breakdown: CostBreakdown) -> str:
        total = Decimal(breakdown["total"])
        if total == Decimal("0.00"):
            return "$0.00 (Ollama — local, gratuito)"
        return f"${total:.8f} USD (OCR: ${breakdown['ocr']}, LLM: ${breakdown['llm']})"
```

## Relatório Comparativo (src/cost/report.py)

```python
from decimal import Decimal
from typing import TypedDict
import boto3
import os
from boto3.dynamodb.conditions import Attr


class ProviderStats(TypedDict):
    total_jobs: int
    total_cost_usd: str
    avg_cost_usd: str
    categories: dict[str, int]


class CostReport(TypedDict):
    period_start: str
    period_end: str
    by_provider: dict[str, ProviderStats]
    total_jobs: int
    total_cost_usd: str
    savings_vs_claude: str          # quanto foi economizado usando Ollama


def generate_cost_report(
    table_name: str,
    period_start: str | None = None,
    period_end: str | None = None,
) -> CostReport:
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(table_name)

    # Scan dos jobs completados
    filter_exp = Attr("status").eq("completed")
    if period_start:
        filter_exp &= Attr("created_at").gte(period_start)
    if period_end:
        filter_exp &= Attr("created_at").lte(period_end)

    response = table.scan(FilterExpression=filter_exp)
    jobs = response["Items"]

    # Agrupa por provider
    by_provider: dict[str, dict] = {}
    for job in jobs:
        provider = job.get("llm_provider", "unknown")
        cost = Decimal(job.get("cost_usd", "0"))
        category = job.get("category", "Outro")

        if provider not in by_provider:
            by_provider[provider] = {"jobs": [], "costs": [], "categories": {}}

        by_provider[provider]["jobs"].append(job)
        by_provider[provider]["costs"].append(cost)
        by_provider[provider]["categories"][category] = \
            by_provider[provider]["categories"].get(category, 0) + 1

    # Calcula estatísticas
    stats: dict[str, ProviderStats] = {}
    for provider, data in by_provider.items():
        costs = data["costs"]
        total = sum(costs, Decimal("0"))
        avg = total / len(costs) if costs else Decimal("0")
        stats[provider] = ProviderStats(
            total_jobs=len(data["jobs"]),
            total_cost_usd=str(total),
            avg_cost_usd=str(avg.quantize(Decimal("0.00000001"))),
            categories=data["categories"],
        )

    # Calcula economia (custo real - custo Ollama = economia)
    ollama_jobs = sum(s["total_jobs"] for p, s in stats.items() if "ollama" in p)
    claude_avg = next(
        (Decimal(s["avg_cost_usd"]) for p, s in stats.items() if "claude" in p),
        Decimal("0"),
    )
    savings = (claude_avg * ollama_jobs).quantize(Decimal("0.00000001"))

    total_jobs = sum(s["total_jobs"] for s in stats.values())
    total_cost = sum(Decimal(s["total_cost_usd"]) for s in stats.values())

    return CostReport(
        period_start=period_start or "all",
        period_end=period_end or "all",
        by_provider=stats,
        total_jobs=total_jobs,
        total_cost_usd=str(total_cost),
        savings_vs_claude=str(savings),
    )
```

## Critérios de Aceite

1. Jobs com `llm_provider=ollama` têm `cost_usd="0.00"` (ou `"0.0000000000"`) no DynamoDB
2. Jobs com `llm_provider=claude-haiku-4-5` têm `cost_usd > "0"` no DynamoDB
3. `CostTracker.format_for_display()` com custo zero retorna string com "gratuito"
4. `generate_cost_report()` agrupa corretamente por provider
5. `savings_vs_claude` calculado corretamente: `claude_avg * ollama_job_count`
6. Relatório funciona com DynamoDB vazio (zero jobs) sem exceção
7. `cost_usd` armazenado como string decimal, não float — sem perda de precisão

## Casos de Teste

### Unitários

```python
# tests/unit/test_cost_tracker.py
from decimal import Decimal
import pytest
from src.cost.tracker import CostTracker
from src.providers.fake import FakeLLMProvider, FakeOCRProvider


def test_cost_zero_for_ollama():
    ocr = FakeOCRProvider().extract_text(b"", "application/pdf")
    llm = FakeLLMProvider().classify("", [])
    breakdown = CostTracker.calculate(llm, ocr)
    assert Decimal(breakdown["total"]) == Decimal("0.00")


def test_format_zero_cost_mentions_free():
    from src.cost.tracker import CostBreakdown
    breakdown = CostBreakdown(ocr="0.00", llm="0.00", total="0.00", provider="ollama", model="llama3.2")
    display = CostTracker.format_for_display(breakdown)
    assert "gratuito" in display.lower() or "$0.00" in display


def test_cost_breakdown_sum():
    from src.cost.tracker import CostBreakdown
    breakdown = CostBreakdown(
        ocr="0.0015", llm="0.00000240", total="0.00150240", provider="claude-haiku", model="claude-haiku-4-5"
    )
    total = Decimal(breakdown["ocr"]) + Decimal(breakdown["llm"])
    assert total == Decimal(breakdown["total"])


# tests/unit/test_cost_report.py
from decimal import Decimal
from unittest.mock import patch, MagicMock
from src.cost.report import generate_cost_report


def make_mock_table(items: list[dict]):
    table = MagicMock()
    table.scan.return_value = {"Items": items}
    return table


@patch("boto3.resource")
def test_report_empty_table(mock_resource):
    mock_resource.return_value.Table.return_value.scan.return_value = {"Items": []}
    report = generate_cost_report("test-table")
    assert report["total_jobs"] == 0
    assert report["total_cost_usd"] == "0"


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
```
