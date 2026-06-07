# Spec 10 — Query Lambda

## Objetivo

Lambda que expõe dois endpoints de leitura:
- `GET /jobs/{id}` — busca um job específico
- `GET /jobs` — lista jobs com filtros opcionais e paginação

## Pré-requisitos

- spec-07 (modelo Job e DynamoDB schema)
- spec-08 (jobs sendo criados pelo processor)

## Estrutura de Arquivos

```
src/
  lambdas/
    query_handler/
      handler.py             # entry point — roteamento GET /jobs e GET /jobs/{id}
      job_repository.py      # leitura do DynamoDB
tests/
  unit/
    test_query_handler.py
  integration/
    test_query_integration.py
```

## Handler (src/lambdas/query_handler/handler.py)

```python
import json
import os
from urllib.parse import unquote

import boto3
from boto3.dynamodb.conditions import Attr, Key


DYNAMODB_TABLE = os.environ["DYNAMODB_JOBS_TABLE"]
PAGE_SIZE_DEFAULT = 20
PAGE_SIZE_MAX = 100


def handler(event: dict, context: object) -> dict:
    path = event.get("rawPath", "")
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")

    if method != "GET":
        return _error(405, "Método não permitido")

    # GET /jobs/{id}
    if "/jobs/" in path:
        job_id = unquote(path.split("/jobs/")[-1].strip("/"))
        return get_job(job_id)

    # GET /jobs
    if path.endswith("/jobs") or path.endswith("/jobs/"):
        params = event.get("queryStringParameters") or {}
        return list_jobs(params)

    return _error(404, "Rota não encontrada")


def get_job(job_id: str) -> dict:
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(DYNAMODB_TABLE)
    response = table.get_item(Key={"job_id": job_id})
    item = response.get("Item")
    if not item:
        return _error(404, f"Job não encontrado: {job_id}")
    return _ok(item)


def list_jobs(params: dict) -> dict:
    """
    Filtros suportados (query string):
    - status: pending | processing | completed | failed
    - provider: ollama | claude-haiku-4-5 | claude-sonnet-4-6
    - category: Contrato | Nota Fiscal | ...
    - limit: int (padrão 20, máximo 100)
    - next_token: string (paginação — LastEvaluatedKey encodado em base64)
    """
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(DYNAMODB_TABLE)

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
        import base64
        last_key = json.loads(base64.b64decode(params["next_token"]))
        scan_kwargs["ExclusiveStartKey"] = last_key

    response = table.scan(**scan_kwargs)
    items = response.get("Items", [])
    last_key = response.get("LastEvaluatedKey")

    result: dict = {"jobs": items, "count": len(items)}
    if last_key:
        import base64
        result["next_token"] = base64.b64encode(json.dumps(last_key).encode()).decode()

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
```

## Critérios de Aceite

1. `GET /jobs/{id}` com job existente retorna `200` com todos os campos do job
2. `GET /jobs/{id}` com job inexistente retorna `404` com mensagem de erro
3. `GET /jobs` sem filtros retorna lista paginada (máximo 20 por padrão)
4. `GET /jobs?status=completed` retorna apenas jobs com `status=completed`
5. `GET /jobs?provider=ollama` retorna apenas jobs processados pelo Ollama
6. `GET /jobs?category=Nota+Fiscal` retorna apenas jobs da categoria
7. `GET /jobs?limit=50` retorna até 50 jobs
8. `GET /jobs?limit=200` retorna no máximo 100 (limite máximo)
9. Resposta inclui `next_token` quando há mais páginas
10. `GET /jobs?next_token=<token>` retorna a próxima página corretamente
11. Combinação de filtros funciona: `GET /jobs?status=completed&provider=ollama`

## Casos de Teste

### Unitários

```python
# tests/unit/test_query_handler.py
import json
import pytest
from unittest.mock import patch, MagicMock
from src.lambdas.query_handler.handler import handler


def make_event(path: str, params: dict = None) -> dict:
    return {
        "rawPath": path,
        "requestContext": {"http": {"method": "GET"}},
        "queryStringParameters": params or {},
    }


@patch("boto3.resource")
def test_get_job_found(mock_resource):
    table = MagicMock()
    table.get_item.return_value = {"Item": {"job_id": "abc123", "status": "completed"}}
    mock_resource.return_value.Table.return_value = table

    result = handler(make_event("/jobs/abc123"), None)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["job_id"] == "abc123"


@patch("boto3.resource")
def test_get_job_not_found(mock_resource):
    table = MagicMock()
    table.get_item.return_value = {}
    mock_resource.return_value.Table.return_value = table

    result = handler(make_event("/jobs/nonexistent"), None)
    assert result["statusCode"] == 404


@patch("boto3.resource")
def test_list_jobs_default_limit(mock_resource):
    table = MagicMock()
    table.scan.return_value = {"Items": [{"job_id": f"job{i}"} for i in range(5)]}
    mock_resource.return_value.Table.return_value = table

    result = handler(make_event("/jobs"), None)
    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert body["count"] == 5
    assert "jobs" in body


@patch("boto3.resource")
def test_list_jobs_limit_capped_at_100(mock_resource):
    table = MagicMock()
    table.scan.return_value = {"Items": []}
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"limit": "500"}), None)
    call_kwargs = table.scan.call_args.kwargs
    assert call_kwargs["Limit"] == 100


@patch("boto3.resource")
def test_list_jobs_with_status_filter(mock_resource):
    table = MagicMock()
    table.scan.return_value = {"Items": []}
    mock_resource.return_value.Table.return_value = table

    handler(make_event("/jobs", {"status": "completed"}), None)
    call_kwargs = table.scan.call_args.kwargs
    assert "FilterExpression" in call_kwargs


def test_wrong_method_returns_405():
    event = {
        "rawPath": "/jobs",
        "requestContext": {"http": {"method": "POST"}},
        "queryStringParameters": {},
    }
    result = handler(event, None)
    assert result["statusCode"] == 405
```
