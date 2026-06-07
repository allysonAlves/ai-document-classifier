# Spec 01 — Local Dev Environment

## Objetivo

Ambiente de desenvolvimento completo rodando com `docker compose up`, sem nenhuma chave de API,
com respostas reais de IA via Ollama e emulação AWS via LocalStack.

## Pré-requisitos

- Docker e Docker Compose instalados
- Nenhuma outra spec (esta é a base)

## Estrutura de Arquivos

```
docker-compose.yml
docker-compose.override.yml        # variáveis de dev (não comitar secrets)
scripts/
  seed_localstack.sh               # cria buckets, tabelas e filas no LocalStack
  wait_for_ollama.sh               # aguarda modelo estar pronto
tests/
  fixtures/
    contrato_sample.pdf
    nota_fiscal_sample.pdf
    comprovante_pagamento_sample.pdf
    identidade_sample.pdf
    extrato_bancario_sample.pdf
    contrato_sample.txt             # texto extraído (usado pelo MockOCRProvider)
    nota_fiscal_sample.txt
    comprovante_pagamento_sample.txt
    identidade_sample.txt
    extrato_bancario_sample.txt
.env.example                        # template com todas as variáveis sem valores
```

## Serviços Docker Compose

### localstack
```yaml
image: localstack/localstack:3
environment:
  SERVICES: s3,dynamodb,sqs,sns
  DEFAULT_REGION: us-east-1
ports:
  - "4566:4566"
healthcheck:
  test: ["CMD", "curl", "-f", "http://localhost:4566/_localstack/health"]
  interval: 5s
  timeout: 3s
  retries: 10
```

### ollama
```yaml
image: ollama/ollama:latest
ports:
  - "11434:11434"
volumes:
  - ollama_data:/root/.ollama
healthcheck:
  test: ["CMD", "ollama", "list"]
  interval: 10s
  timeout: 5s
  retries: 12
  start_period: 30s
```

### ollama-init (pull do modelo)
```yaml
image: ollama/ollama:latest
depends_on:
  ollama:
    condition: service_healthy
entrypoint: ["ollama", "pull", "llama3.2"]
environment:
  OLLAMA_HOST: http://ollama:11434
```

### api (Lambda local via SAM ou servidor Flask simples)
```yaml
build: .
depends_on:
  localstack:
    condition: service_healthy
  ollama-init:
    condition: service_completed_successfully
environment:
  LLM_PROVIDER: ollama
  OCR_PROVIDER: mock
  OLLAMA_URL: http://ollama:11434
  AWS_ENDPOINT_URL: http://localstack:4566
  AWS_DEFAULT_REGION: us-east-1
  AWS_ACCESS_KEY_ID: test
  AWS_SECRET_ACCESS_KEY: test
```

## Script de Seed (scripts/seed_localstack.sh)

```bash
#!/bin/bash
set -e

ENDPOINT=http://localhost:4566
REGION=us-east-1

# S3 buckets
aws --endpoint-url=$ENDPOINT s3 mb s3://ai-doc-classifier-documents --region $REGION
aws --endpoint-url=$ENDPOINT s3 mb s3://ai-doc-classifier-results --region $REGION

# DynamoDB — jobs
aws --endpoint-url=$ENDPOINT dynamodb create-table \
  --table-name ai-doc-classifier-jobs \
  --attribute-definitions AttributeName=job_id,AttributeType=S \
  --key-schema AttributeName=job_id,KeyType=HASH \
  --billing-mode PAY_PER_REQUEST \
  --region $REGION

# SQS — processing queue
aws --endpoint-url=$ENDPOINT sqs create-queue \
  --queue-name ai-doc-classifier-processing \
  --region $REGION

# SNS — job complete
aws --endpoint-url=$ENDPOINT sns create-topic \
  --name ai-doc-classifier-job-complete \
  --region $REGION

echo "LocalStack seed concluído."
```

## Variáveis de Ambiente (.env.example)

```bash
# Provider de IA: ollama (padrão, gratuito) | claude (produção, requer API key)
LLM_PROVIDER=ollama

# Provider de OCR: mock (padrão, usa fixtures) | textract (requer credenciais AWS)
OCR_PROVIDER=mock

# Ollama
OLLAMA_URL=http://ollama:11434
OLLAMA_MODEL=llama3.2

# Claude (só necessário se LLM_PROVIDER=claude)
# ANTHROPIC_API_KEY=

# AWS (LocalStack em dev)
AWS_ENDPOINT_URL=http://localstack:4566
AWS_DEFAULT_REGION=us-east-1
AWS_ACCESS_KEY_ID=test
AWS_SECRET_ACCESS_KEY=test

# Recursos AWS
S3_DOCUMENTS_BUCKET=ai-doc-classifier-documents
S3_RESULTS_BUCKET=ai-doc-classifier-results
DYNAMODB_JOBS_TABLE=ai-doc-classifier-jobs
SQS_PROCESSING_QUEUE_URL=http://localstack:4566/000000000000/ai-doc-classifier-processing
SNS_JOB_COMPLETE_TOPIC_ARN=arn:aws:sns:us-east-1:000000000000:ai-doc-classifier-job-complete
```

## Fixtures de Texto (exemplo: tests/fixtures/nota_fiscal_sample.txt)

Arquivos `.txt` contêm o texto que o `MockOCRProvider` retorna para o PDF correspondente.
Devem conter texto realista suficiente para que o LLM classifique corretamente.

Exemplo para `nota_fiscal_sample.txt`:
```
NOTA FISCAL ELETRÔNICA
Número: 000123456
Data de Emissão: 05/06/2026

EMITENTE
Razão Social: Tech Solutions LTDA
CNPJ: 12.345.678/0001-99

DESTINATÁRIO
Nome: João Silva
CPF: 123.456.789-00

PRODUTOS/SERVIÇOS
1. Serviço de Consultoria em TI - R$ 2.500,00
2. Licença de Software - R$ 800,00

TOTAL: R$ 3.300,00
FORMA DE PAGAMENTO: PIX
```

## Critérios de Aceite

1. `docker compose up` sobe todos os serviços sem erro
2. Após subir, `ollama list` dentro do container mostra `llama3.2` disponível
3. `scripts/seed_localstack.sh` executa sem erro e cria todos os recursos
4. O serviço `api` está acessível em `http://localhost:8000/health` com status 200
5. `docker compose up` funciona do zero (sem estado anterior) — incluindo pull do modelo
6. `.env.example` contém todas as variáveis necessárias com valores de exemplo para dev
7. Todos os arquivos de fixture existem com conteúdo realista

## Casos de Teste

### Unitários (não aplicável nesta spec — infraestrutura)

### Integração (requer Docker Compose rodando)

```python
# tests/integration/test_local_env.py
import pytest
import boto3
import requests

@pytest.mark.integration
def test_localstack_s3_accessible():
    client = boto3.client("s3", endpoint_url="http://localhost:4566")
    buckets = [b["Name"] for b in client.list_buckets()["Buckets"]]
    assert "ai-doc-classifier-documents" in buckets
    assert "ai-doc-classifier-results" in buckets

@pytest.mark.integration
def test_localstack_dynamodb_accessible():
    client = boto3.client("dynamodb", endpoint_url="http://localhost:4566")
    tables = client.list_tables()["TableNames"]
    assert "ai-doc-classifier-jobs" in tables

@pytest.mark.integration
def test_ollama_model_available():
    response = requests.get("http://localhost:11434/api/tags")
    models = [m["name"] for m in response.json()["models"]]
    assert any("llama3.2" in m for m in models)

@pytest.mark.integration
def test_api_health():
    response = requests.get("http://localhost:8000/health")
    assert response.status_code == 200
```
