# Spec 08 — Processor Lambda

## Objetivo

Lambda disparada pelo SQS que orquestra o pipeline completo:
`OCRProvider.extract_text()` → `LLMProvider.classify()` → salva resultado no S3 → atualiza job no DynamoDB → publica no SNS.

**Regra central:** o processor não sabe qual provider está sendo usado — só conhece as interfaces.

## Pré-requisitos

- spec-02 (interfaces LLMProvider e OCRProvider)
- spec-03 (OllamaProvider implementado)
- spec-04 (ClaudeProvider implementado)
- spec-05 (OCR providers implementados)
- spec-06 (infraestrutura — SQS trigger, S3, DynamoDB, SNS)
- spec-07 (modelos Job, JobStatus)

## Estrutura de Arquivos

```
src/
  lambdas/
    processor/
      handler.py             # entry point Lambda (SQS trigger)
      pipeline.py            # orquestração OCR → LLM → save
      result_repository.py   # salvar resultado no S3 e DynamoDB
tests/
  unit/
    test_processor_pipeline.py
  integration/
    test_processor_integration.py
```

## Handler (src/lambdas/processor/handler.py)

```python
import json
import os

import boto3

from src.lambdas.processor.pipeline import process_document
from src.providers.factory import get_llm_provider, get_ocr_provider


def handler(event: dict, context: object) -> dict:
    llm_provider = get_llm_provider()
    ocr_provider = get_ocr_provider()

    results = []
    for record in event.get("Records", []):
        message = json.loads(record["body"])
        job_id = message["job_id"]
        s3_key = message["s3_key"]
        mime_type = message["mime_type"]

        try:
            process_document(
                job_id=job_id,
                s3_key=s3_key,
                mime_type=mime_type,
                llm_provider=llm_provider,
                ocr_provider=ocr_provider,
            )
            results.append({"job_id": job_id, "status": "ok"})
        except Exception as e:
            _mark_job_failed(job_id, str(e))
            results.append({"job_id": job_id, "status": "error", "error": str(e)})

    return {"processed": results}


def _mark_job_failed(job_id: str, error: str) -> None:
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(os.environ["DYNAMODB_JOBS_TABLE"])
    from datetime import datetime
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET #s = :s, error_message = :e, updated_at = :u",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={
            ":s": "failed",
            ":e": error,
            ":u": datetime.utcnow().isoformat(),
        },
    )
```

## Pipeline (src/lambdas/processor/pipeline.py)

```python
import json
import os
from datetime import datetime

import boto3

from src.providers.base import LLMProvider, OCRProvider


CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]

S3_DOCUMENTS_BUCKET = os.environ.get("S3_DOCUMENTS_BUCKET", "")
S3_RESULTS_BUCKET = os.environ.get("S3_RESULTS_BUCKET", "")
DYNAMODB_JOBS_TABLE = os.environ.get("DYNAMODB_JOBS_TABLE", "")
SNS_JOB_COMPLETE_TOPIC_ARN = os.environ.get("SNS_JOB_COMPLETE_TOPIC_ARN", "")


def process_document(
    job_id: str,
    s3_key: str,
    mime_type: str,
    llm_provider: LLMProvider,
    ocr_provider: OCRProvider,
) -> None:
    s3 = boto3.client("s3")
    dynamodb = boto3.resource("dynamodb")
    sns = boto3.client("sns")

    _update_job_status(dynamodb, job_id, "processing")

    # 1. Baixar documento do S3
    obj = s3.get_object(Bucket=S3_DOCUMENTS_BUCKET, Key=s3_key)
    document_bytes = obj["Body"].read()

    # 2. OCR
    ocr_result = ocr_provider.extract_text(document_bytes, mime_type)

    # 3. Classificação LLM
    classification = llm_provider.classify(ocr_result.text, CATEGORIES)

    # 4. Salvar resultado no S3 (prompt + resposta raw para auditoria)
    result_s3_key = f"results/{job_id}/classification.json"
    result_payload = {
        "job_id": job_id,
        "category": classification.category,
        "confidence": classification.confidence,
        "extracted_fields": classification.extracted_fields,
        "ocr_provider": ocr_result.provider,
        "llm_provider": classification.provider,
        "llm_model": classification.model,
        "cost_usd": str(classification.cost_usd + ocr_result.cost_usd),
        "raw_llm_response": classification.raw_response,
        "prompt_version": classification.prompt_version,
        "classified_at": datetime.utcnow().isoformat(),
    }
    s3.put_object(
        Bucket=S3_RESULTS_BUCKET,
        Key=result_s3_key,
        Body=json.dumps(result_payload),
        ContentType="application/json",
    )

    # 5. Atualizar job no DynamoDB
    table = dynamodb.Table(DYNAMODB_JOBS_TABLE)
    from decimal import Decimal
    total_cost = classification.cost_usd + ocr_result.cost_usd
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression=(
            "SET #s = :s, category = :cat, confidence = :conf, "
            "extracted_fields = :ef, ocr_provider = :ocr, "
            "llm_provider = :llm, llm_model = :model, "
            "cost_usd = :cost, result_s3_key = :rkey, updated_at = :u"
        ),
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={
            ":s": "completed",
            ":cat": classification.category,
            ":conf": str(classification.confidence),
            ":ef": classification.extracted_fields,
            ":ocr": ocr_result.provider,
            ":llm": classification.provider,
            ":model": classification.model,
            ":cost": str(total_cost),
            ":rkey": result_s3_key,
            ":u": datetime.utcnow().isoformat(),
        },
    )

    # 6. Publicar no SNS
    if SNS_JOB_COMPLETE_TOPIC_ARN:
        sns.publish(
            TopicArn=SNS_JOB_COMPLETE_TOPIC_ARN,
            Message=json.dumps({"job_id": job_id, "category": classification.category}),
            Subject="job-complete",
        )


def _update_job_status(dynamodb, job_id: str, status: str) -> None:
    table = dynamodb.Table(DYNAMODB_JOBS_TABLE)
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET #s = :s, updated_at = :u",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":s": status, ":u": datetime.utcnow().isoformat()},
    )
```

## Critérios de Aceite

1. O processor não importa `OllamaProvider` nem `ClaudeProvider` — apenas as interfaces
2. Com FakeLLMProvider e FakeOCRProvider, o pipeline completo executa sem erro
3. Status do job atualizado corretamente: `pending` → `processing` → `completed`
4. Em caso de erro, status vai para `failed` com `error_message` preenchido
5. Resultado salvo no S3 em `results/{job_id}/classification.json` contém `raw_llm_response`
6. `cost_usd` no DynamoDB é a soma do custo LLM + custo OCR
7. Mensagem SNS publicada após classificação bem-sucedida
8. Processor processa múltiplos records do SQS em um único evento (batch)

## Casos de Teste

### Unitários

```python
# tests/unit/test_processor_pipeline.py
import json
import pytest
from decimal import Decimal
from unittest.mock import patch, MagicMock, call
from src.lambdas.processor.pipeline import process_document
from src.providers.fake import FakeLLMProvider, FakeOCRProvider
from src.providers.base import ClassificationResult, OCRResult


@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_happy_path(mock_resource, mock_client):
    # Setup mocks
    s3_mock = MagicMock()
    s3_mock.get_object.return_value = {"Body": MagicMock(read=lambda: b"fake pdf")}
    mock_client.return_value = s3_mock

    dynamodb_mock = MagicMock()
    mock_resource.return_value = dynamodb_mock

    process_document(
        job_id="test-123",
        s3_key="raw-documents/test-123/doc.pdf",
        mime_type="application/pdf",
        llm_provider=FakeLLMProvider(),
        ocr_provider=FakeOCRProvider(),
    )

    # Verifica que S3 recebeu o resultado
    assert s3_mock.put_object.called
    call_kwargs = s3_mock.put_object.call_args.kwargs
    assert call_kwargs["Key"] == "results/test-123/classification.json"

    # Verifica que DynamoDB foi atualizado com status completed
    table = dynamodb_mock.Table.return_value
    update_call = table.update_item.call_args_list[-1]
    assert ":s" in update_call.kwargs["ExpressionAttributeValues"]
    assert update_call.kwargs["ExpressionAttributeValues"][":s"] == "completed"


@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_marks_failed_on_error(mock_resource, mock_client):
    from src.lambdas.processor.handler import handler

    s3_mock = MagicMock()
    s3_mock.get_object.side_effect = Exception("S3 unavailable")
    mock_client.return_value = s3_mock
    mock_resource.return_value = MagicMock()

    event = {
        "Records": [
            {"body": json.dumps({"job_id": "fail-123", "s3_key": "x", "mime_type": "application/pdf"})}
        ]
    }

    with patch("src.providers.factory.get_llm_provider", return_value=FakeLLMProvider()), \
         patch("src.providers.factory.get_ocr_provider", return_value=FakeOCRProvider()):
        result = handler(event, None)

    assert result["processed"][0]["status"] == "error"


def test_processor_does_not_import_concrete_providers():
    """Garante que o processor não importa implementações concretas."""
    import ast
    import pathlib
    source = pathlib.Path("src/lambdas/processor/pipeline.py").read_text()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert "ollama_provider" not in node.module
                assert "claude_provider" not in node.module
                assert "textract_provider" not in node.module
```
