from decimal import Decimal
from typing import TypedDict

import boto3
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
    savings_vs_claude: str


def generate_cost_report(
    table_name: str,
    period_start: str | None = None,
    period_end: str | None = None,
) -> CostReport:
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(table_name)

    filter_exp = Attr("status").eq("completed")
    if period_start:
        filter_exp &= Attr("created_at").gte(period_start)
    if period_end:
        filter_exp &= Attr("created_at").lte(period_end)

    response = table.scan(FilterExpression=filter_exp)
    jobs = response["Items"]

    by_provider: dict[str, dict] = {}
    for job in jobs:
        provider = job.get("llm_provider", "unknown")
        cost = Decimal(str(job.get("cost_usd", "0")))
        category = job.get("category", "Outro")

        if provider not in by_provider:
            by_provider[provider] = {"jobs": [], "costs": [], "categories": {}}

        by_provider[provider]["jobs"].append(job)
        by_provider[provider]["costs"].append(cost)
        by_provider[provider]["categories"][category] = (
            by_provider[provider]["categories"].get(category, 0) + 1
        )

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

    ollama_jobs = sum(s["total_jobs"] for p, s in stats.items() if "ollama" in p)
    claude_avg = next(
        (Decimal(s["avg_cost_usd"]) for p, s in stats.items() if "claude" in p),
        Decimal("0"),
    )
    savings = (claude_avg * ollama_jobs).quantize(Decimal("0.00000001"))

    total_jobs = sum(s["total_jobs"] for s in stats.values())
    total_cost = sum((Decimal(s["total_cost_usd"]) for s in stats.values()), Decimal("0"))

    return CostReport(
        period_start=period_start or "all",
        period_end=period_end or "all",
        by_provider=stats,
        total_jobs=total_jobs,
        total_cost_usd=str(total_cost),
        savings_vs_claude=str(savings),
    )
