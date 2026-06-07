# Spec 12 — Test Suite

## Objetivo

Configurar o projeto de testes completo: Pytest + Moto para AWS, fixtures compartilhadas,
separação clara entre testes unitários (sem IO) e de integração (infra real necessária).

## Pré-requisitos

- Todas as specs anteriores implementadas

## Estrutura de Arquivos

```
tests/
  conftest.py                    # fixtures Pytest compartilhadas
  fixtures/                      # documentos de exemplo (spec-01)
  unit/
    __init__.py
    test_provider_contracts.py   # spec-02
    test_factory.py              # spec-02
    test_ollama_provider.py      # spec-03
    test_claude_provider.py      # spec-04
    test_mock_ocr_provider.py    # spec-05
    test_textract_ocr_provider.py # spec-05
    test_upload_handler.py       # spec-07
    test_upload_validator.py     # spec-07
    test_processor_pipeline.py   # spec-08
    test_cost_tracker.py         # spec-09
    test_cost_report.py          # spec-09
    test_query_handler.py        # spec-10
    test_metrics_aggregator.py   # spec-11
  integration/
    __init__.py
    test_local_env.py            # spec-01
    test_ollama_integration.py   # spec-03
    test_claude_integration.py   # spec-04
    test_processor_integration.py # spec-08
    test_query_integration.py    # spec-10
pytest.ini
pyproject.toml                   # dependências e configuração
```

## Configuração (pytest.ini)

```ini
[pytest]
testpaths = tests
python_files = test_*.py
python_classes = Test*
python_functions = test_*
markers =
    integration: testes que requerem infraestrutura real (LocalStack, Ollama, AWS)
    slow: testes que demoram mais de 5 segundos
addopts = -v --tb=short -m "not integration"
```

## Fixtures Compartilhadas (tests/conftest.py)

```python
import os
import pathlib
import pytest
import boto3
from moto import mock_aws
from src.providers.fake import FakeLLMProvider, FakeOCRProvider


FIXTURES_DIR = pathlib.Path(__file__).parent / "fixtures"


@pytest.fixture
def fake_llm_provider():
    return FakeLLMProvider()


@pytest.fixture
def fake_ocr_provider():
    return FakeOCRProvider()


@pytest.fixture
def nota_fiscal_text():
    path = FIXTURES_DIR / "nota_fiscal_sample.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return (
        "NOTA FISCAL ELETRÔNICA Número: 000123456 "
        "CNPJ: 12.345.678/0001-99 Valor Total: R$ 3.300,00"
    )


@pytest.fixture
def contrato_text():
    path = FIXTURES_DIR / "contrato_sample.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    return "CONTRATO DE PRESTAÇÃO DE SERVIÇOS entre as partes A e B, valor R$ 10.000,00."


@pytest.fixture(scope="function")
def aws_credentials():
    os.environ["AWS_ACCESS_KEY_ID"] = "testing"
    os.environ["AWS_SECRET_ACCESS_KEY"] = "testing"
    os.environ["AWS_SECURITY_TOKEN"] = "testing"
    os.environ["AWS_SESSION_TOKEN"] = "testing"
    os.environ["AWS_DEFAULT_REGION"] = "us-east-1"


@pytest.fixture(scope="function")
def mock_s3(aws_credentials):
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="test-documents")
        client.create_bucket(Bucket="test-results")
        yield client


@pytest.fixture(scope="function")
def mock_dynamodb(aws_credentials):
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName="test-jobs",
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
        yield boto3.resource("dynamodb", region_name="us-east-1").Table("test-jobs")


@pytest.fixture(scope="function")
def mock_sqs(aws_credentials):
    with mock_aws():
        client = boto3.client("sqs", region_name="us-east-1")
        queue = client.create_queue(QueueName="test-processing")
        yield client, queue["QueueUrl"]
```

## pyproject.toml

```toml
[project]
name = "ai-document-classifier"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "anthropic>=0.40.0",
    "httpx>=0.27.0",
    "tenacity>=8.2.0",
    "pydantic>=2.5.0",
    "boto3>=1.34.0",
    "aws-lambda-powertools>=2.34.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
    "pytest-cov>=5.0.0",
    "moto[s3,dynamodb,sqs,sns,textract]>=5.0.0",
    "ruff>=0.4.0",
]

[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "W", "I", "N", "UP"]

[tool.pytest.ini_options]
testpaths = ["tests"]
markers = [
    "integration: requer infraestrutura real (LocalStack, Ollama ou AWS)",
    "slow: testes lentos (> 5s)",
]
addopts = "-v --tb=short -m 'not integration'"
```

## Makefile (comandos de teste)

```makefile
.PHONY: test test-unit test-integration lint coverage

test-unit:
	pytest tests/unit/ -v

test-integration:
	pytest tests/integration/ -v -m integration

test: test-unit

lint:
	ruff check src/ tests/
	ruff format --check src/ tests/

coverage:
	pytest tests/unit/ --cov=src --cov-report=term-missing --cov-report=html
	@echo "Relatório HTML em htmlcov/index.html"

format:
	ruff format src/ tests/
	ruff check --fix src/ tests/
```

## Critérios de Aceite

1. `pytest tests/unit/` executa sem nenhum erro e sem precisar de Docker, Ollama ou AWS real
2. `pytest -m integration` executa com LocalStack e Ollama rodando (spec-01)
3. Cobertura de testes unitários >= 80% em `src/providers/` e `src/lambdas/`
4. Todos os testes de providers usam `FakeLLMProvider`/`FakeOCRProvider` — nenhuma chamada HTTP real
5. Fixtures Moto funcionam corretamente — sem vazamento entre testes
6. `ruff check` passa sem erros em `src/` e `tests/`
7. Testes marcados com `@pytest.mark.integration` são excluídos do run padrão

## Casos de Teste — Meta (testes sobre os testes)

```python
# tests/unit/test_test_isolation.py
"""Verifica que testes unitários não fazem chamadas de rede."""
import pytest


def test_fake_providers_do_not_make_http_calls(fake_llm_provider, fake_ocr_provider):
    """FakeLLMProvider e FakeOCRProvider não devem fazer nenhuma chamada HTTP."""
    import socket
    original_connect = socket.socket.connect

    calls = []
    def mock_connect(self, *args, **kwargs):
        calls.append(args)
        return original_connect(self, *args, **kwargs)

    result = fake_llm_provider.classify("texto", ["Contrato", "Outro"])
    assert result is not None
    assert len(calls) == 0, f"FakeLLMProvider fez chamadas de rede: {calls}"

    ocr = fake_ocr_provider.extract_text(b"bytes", "application/pdf")
    assert ocr is not None
```
