import boto3
import pytest
import requests

LOCALSTACK_ENDPOINT = "http://localhost:4566"
OLLAMA_ENDPOINT = "http://localhost:11434"
API_ENDPOINT = "http://localhost:8000"


@pytest.mark.integration
def test_localstack_s3_buckets_exist():
    client = boto3.client(
        "s3",
        endpoint_url=LOCALSTACK_ENDPOINT,
        aws_access_key_id="test",
        aws_secret_access_key="test",
        region_name="us-east-1",
    )
    buckets = [b["Name"] for b in client.list_buckets()["Buckets"]]
    assert "ai-doc-classifier-documents" in buckets, f"Bucket documents não encontrado. Buckets: {buckets}"
    assert "ai-doc-classifier-results" in buckets, f"Bucket results não encontrado. Buckets: {buckets}"


@pytest.mark.integration
def test_localstack_dynamodb_table_exists():
    client = boto3.client(
        "dynamodb",
        endpoint_url=LOCALSTACK_ENDPOINT,
        aws_access_key_id="test",
        aws_secret_access_key="test",
        region_name="us-east-1",
    )
    tables = client.list_tables()["TableNames"]
    assert "ai-doc-classifier-jobs" in tables, f"Tabela jobs não encontrada. Tabelas: {tables}"


@pytest.mark.integration
def test_localstack_sqs_queue_exists():
    client = boto3.client(
        "sqs",
        endpoint_url=LOCALSTACK_ENDPOINT,
        aws_access_key_id="test",
        aws_secret_access_key="test",
        region_name="us-east-1",
    )
    response = client.list_queues(QueueNamePrefix="ai-doc-classifier")
    queues = response.get("QueueUrls", [])
    assert any("ai-doc-classifier-processing" in q for q in queues), \
        f"Fila SQS não encontrada. Filas: {queues}"


@pytest.mark.integration
def test_localstack_sns_topic_exists():
    client = boto3.client(
        "sns",
        endpoint_url=LOCALSTACK_ENDPOINT,
        aws_access_key_id="test",
        aws_secret_access_key="test",
        region_name="us-east-1",
    )
    response = client.list_topics()
    topics = [t["TopicArn"] for t in response.get("Topics", [])]
    assert any("ai-doc-classifier-job-complete" in t for t in topics), \
        f"Tópico SNS não encontrado. Tópicos: {topics}"


@pytest.mark.integration
def test_ollama_is_reachable():
    response = requests.get(f"{OLLAMA_ENDPOINT}/api/tags", timeout=10)
    assert response.status_code == 200, f"Ollama não respondeu. Status: {response.status_code}"


@pytest.mark.integration
def test_ollama_model_available():
    response = requests.get(f"{OLLAMA_ENDPOINT}/api/tags", timeout=10)
    models = [m["name"] for m in response.json().get("models", [])]
    assert any("llama3.2" in m for m in models), \
        f"Modelo llama3.2 não disponível. Modelos: {models}"


@pytest.mark.integration
def test_api_health():
    response = requests.get(f"{API_ENDPOINT}/health", timeout=10)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "llm_provider" in body
    assert "ocr_provider" in body


@pytest.mark.integration
def test_api_health_shows_ollama_provider():
    response = requests.get(f"{API_ENDPOINT}/health", timeout=10)
    body = response.json()
    assert body["llm_provider"] == "ollama", \
        f"Provider esperado: ollama. Recebido: {body['llm_provider']}"
