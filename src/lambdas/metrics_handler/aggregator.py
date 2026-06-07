import statistics
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr


def aggregate_metrics(table_name: str, period_days: int = 30) -> dict[str, Any]:
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(table_name)

    cutoff = (datetime.now(UTC) - timedelta(days=period_days)).isoformat()
    response = table.scan(
        FilterExpression=Attr("status").eq("completed") & Attr("created_at").gte(cutoff)
    )
    jobs = response["Items"]

    by_provider: dict[str, dict] = {}
    for job in jobs:
        provider = job.get("llm_provider", "unknown")
        if provider not in by_provider:
            by_provider[provider] = {"costs": [], "latencies": [], "categories": {}}

        cost = Decimal(str(job.get("cost_usd", "0")))
        by_provider[provider]["costs"].append(cost)

        if job.get("latency_ms"):
            by_provider[provider]["latencies"].append(int(job["latency_ms"]))

        category = job.get("category", "Outro")
        by_provider[provider]["categories"][category] = (
            by_provider[provider]["categories"].get(category, 0) + 1
        )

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

    all_categories: dict[str, int] = {}
    for data in by_provider.values():
        for cat, count in data["categories"].items():
            all_categories[cat] = all_categories.get(cat, 0) + count

    ollama_jobs = sum(len(d["costs"]) for p, d in by_provider.items() if "ollama" in p)
    claude_avg = next(
        (
            sum(d["costs"], Decimal("0")) / len(d["costs"])
            for p, d in by_provider.items()
            if "claude" in p and d["costs"]
        ),
        Decimal("0"),
    )
    hypothetical_claude_cost = (claude_avg * ollama_jobs).quantize(Decimal("0.00000001"))
    savings_pct = "100.00" if hypothetical_claude_cost > 0 else "0.00"

    total_jobs = sum(len(d["costs"]) for d in by_provider.values())
    total_cost = sum(
        (sum(d["costs"], Decimal("0")) for d in by_provider.values()),
        Decimal("0"),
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
