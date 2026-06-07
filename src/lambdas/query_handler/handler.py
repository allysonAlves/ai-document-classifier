import json
import os
from urllib.parse import unquote

import boto3
from boto3.dynamodb.conditions import Attr

from src.lambdas.query_handler.job_repository import JobRepository

JOBS_TABLE = os.environ.get("JOBS_TABLE", "")
PAGE_SIZE_DEFAULT = 20
PAGE_SIZE_MAX = 100


def handler(event: dict, context: object) -> dict:
    path = event.get("rawPath", "")
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")

    if method != "GET":
        return _error(405, "Método não permitido")

    if "/jobs/" in path:
        job_id = unquote(path.split("/jobs/")[-1].strip("/"))
        return get_job(job_id)

    if path.endswith("/jobs") or path.endswith("/jobs/"):
        params = event.get("queryStringParameters") or {}
        return list_jobs(params)

    return _error(404, "Rota não encontrada")


def get_job(job_id: str) -> dict:
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(JOBS_TABLE)
    repo = JobRepository(table)
    item = repo.get(job_id)
    if not item:
        return _error(404, f"Job não encontrado: {job_id}")
    return _ok(item)


def list_jobs(params: dict) -> dict:
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(JOBS_TABLE)
    repo = JobRepository(table)

    limit = min(int(params.get("limit", PAGE_SIZE_DEFAULT)), PAGE_SIZE_MAX)
    filter_expr = None

    if params.get("status"):
        f = Attr("status").eq(params["status"])
        filter_expr = f if filter_expr is None else filter_expr & f

    if params.get("provider"):
        f = Attr("llm_provider").eq(params["provider"])
        filter_expr = f if filter_expr is None else filter_expr & f

    if params.get("category"):
        f = Attr("category").eq(params["category"])
        filter_expr = f if filter_expr is None else filter_expr & f

    scan_kwargs: dict = {"Limit": limit}
    if filter_expr is not None:
        scan_kwargs["FilterExpression"] = filter_expr

    if params.get("next_token"):
        scan_kwargs["ExclusiveStartKey"] = JobRepository.decode_next_token(params["next_token"])

    items, last_key = repo.list(scan_kwargs)

    result: dict = {"jobs": items, "count": len(items)}
    if last_key:
        result["next_token"] = JobRepository.encode_next_token(last_key)

    return _ok(result)


def _ok(data: dict) -> dict:
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(data, default=str),
    }


def _error(status: int, message: str) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"error": message}),
    }
