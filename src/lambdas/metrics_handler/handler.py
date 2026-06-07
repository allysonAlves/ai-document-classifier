import json
import os

from src.lambdas.metrics_handler.aggregator import aggregate_metrics

JOBS_TABLE = os.environ.get("JOBS_TABLE", "")


def handler(event: dict, context: object) -> dict:
    params = event.get("queryStringParameters") or {}
    period_days = int(params.get("period_days", 30))
    period_days = max(1, min(365, period_days))

    metrics = aggregate_metrics(JOBS_TABLE, period_days=period_days)
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(metrics, default=str),
    }
