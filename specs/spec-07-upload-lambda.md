# Spec 07 — Upload Lambda

## Objetivo

Lambda que recebe documentos via `multipart/form-data`, valida, salva no S3, cria job no DynamoDB
e enfileira no SQS para processamento assíncrono.
Exposta via `POST /documents` no API Gateway HTTP.

## Pré-requisitos

- spec-02 (modelos Pydantic — para o schema do job)
- spec-06 (infraestrutura — S3, DynamoDB, SQS existem)

## Estrutura de Arquivos

```
src/
  lambdas/
    upload_handler/
      handler.py             # entry point Lambda
      validator.py           # validação de arquivo (tipo, tamanho)
      job_repository.py      # operações DynamoDB para jobs
  models/
    job.py                   # modelo Job (Pydantic)
tests/
  unit/
    test_upload_handler.py
    test_upload_validator.py
```

## Modelos (src/models/job.py)

```python
from datetime import datetime
from decimal import Decimal
from enum import Enum
from uuid import uuid4
from pydantic import BaseModel, Field


class JobStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class Job(BaseModel):
    job_id: str = Field(default_factory=lambda: str(uuid4()))
    status: JobStatus = JobStatus.PENDING
    s3_key: str
    filename: str
    mime_type: str
    file_size_bytes: int
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

    # Preenchido pelo processor
    category: str | None = None
    confidence: float | None = None
    extracted_fields: dict[str, str] = Field(default_factory=dict)
    ocr_provider: str | None = None
    llm_provider: str | None = None
    llm_model: str | None = None
    cost_usd: Decimal | None = None
    result_s3_key: str | None = None
    error_message: str | None = None

    class Config:
        use_enum_values = True
        json_encoders = {
            Decimal: str,
            datetime: lambda v: v.isoformat(),
        }
```

## Handler (src/lambdas/upload_handler/handler.py)

```python
import json
import os
import uuid
from datetime import datetime

import boto3
from aws_lambda_powertools.utilities.data_classes import APIGatewayProxyEventV2

from src.lambdas.upload_handler.validator import validate_upload
from src.models.job import Job, JobStatus


S3_BUCKET = os.environ["S3_DOCUMENTS_BUCKET"]
DYNAMODB_TABLE = os.environ["DYNAMODB_JOBS_TABLE"]
SQS_QUEUE_URL = os.environ["SQS_PROCESSING_QUEUE_URL"]

s3 = boto3.client("s3")
dynamodb = boto3.resource("dynamodb")
sqs = boto3.client("sqs")


def handler(event: dict, context: object) -> dict:
    try:
        file_bytes, filename, mime_type = validate_upload(event)
    except ValueError as e:
        return {"statusCode": 400, "body": json.dumps({"error": str(e)})}

    job_id = str(uuid.uuid4())
    s3_key = f"raw-documents/{job_id}/{filename}"

    s3.put_object(Bucket=S3_BUCKET, Key=s3_key, Body=file_bytes, ContentType=mime_type)

    job = Job(
        job_id=job_id,
        s3_key=s3_key,
        filename=filename,
        mime_type=mime_type,
        file_size_bytes=len(file_bytes),
    )

    table = dynamodb.Table(DYNAMODB_TABLE)
    table.put_item(Item=json.loads(job.model_dump_json()))

    sqs.send_message(
        QueueUrl=SQS_QUEUE_URL,
        MessageBody=json.dumps({"job_id": job_id, "s3_key": s3_key, "mime_type": mime_type}),
    )

    return {
        "statusCode": 202,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({
            "job_id": job_id,
            "status": "pending",
            "message": "Documento recebido e em fila para processamento.",
        }),
    }
```

## Validação (src/lambdas/upload_handler/validator.py)

```python
import base64
from typing import Literal


ALLOWED_MIME_TYPES = {"application/pdf", "image/jpeg", "image/png"}
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10MB


def validate_upload(event: dict) -> tuple[bytes, str, str]:
    """
    Extrai e valida o arquivo do evento API Gateway.
    Retorna (file_bytes, filename, mime_type).
    Lança ValueError com mensagem descritiva em caso de erro.
    """
    body = event.get("body", "")
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body)
    else:
        body = body.encode() if isinstance(body, str) else body

    content_type = event.get("headers", {}).get("content-type", "")
    if "multipart/form-data" not in content_type:
        raise ValueError("Content-Type deve ser multipart/form-data")

    # Parse multipart simples
    file_bytes, filename, mime_type = _parse_multipart(body, content_type)

    if not file_bytes:
        raise ValueError("Nenhum arquivo encontrado no request")

    if mime_type not in ALLOWED_MIME_TYPES:
        raise ValueError(f"Tipo de arquivo não suportado: {mime_type}. Use: PDF, JPEG ou PNG")

    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise ValueError(f"Arquivo muito grande: {len(file_bytes)} bytes. Máximo: {MAX_FILE_SIZE_BYTES}")

    if len(file_bytes) == 0:
        raise ValueError("Arquivo vazio")

    return file_bytes, filename, mime_type


def _parse_multipart(body: bytes, content_type: str) -> tuple[bytes, str, str]:
    """Extrai arquivo do body multipart/form-data."""
    import email
    from email import policy

    boundary = content_type.split("boundary=")[-1].strip()
    msg = email.message_from_bytes(
        b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body,
        policy=policy.HTTP,
    )
    for part in msg.walk():
        disposition = part.get_content_disposition()
        if disposition == "attachment" or part.get_param("filename", header="content-disposition"):
            filename = part.get_filename() or "document"
            mime_type = part.get_content_type()
            return part.get_payload(decode=True), filename, mime_type
    return b"", "", ""
```

## Critérios de Aceite

1. `POST /documents` com PDF válido retorna `202` com `job_id` e `status: "pending"`
2. Arquivo salvo no S3 em `raw-documents/{job_id}/{filename}`
3. Job criado no DynamoDB com `status: "pending"` e todos os campos obrigatórios
4. Mensagem enfileirada no SQS com `job_id`, `s3_key` e `mime_type`
5. `POST /documents` com `Content-Type` errado retorna `400` com mensagem de erro
6. `POST /documents` com arquivo > 10MB retorna `400`
7. `POST /documents` com MIME type não suportado (ex: `.docx`) retorna `400`
8. `POST /documents` com arquivo vazio retorna `400`
9. Erros AWS (S3, DynamoDB, SQS) retornam `500` — não expõem stack trace

## Casos de Teste

### Unitários

```python
# tests/unit/test_upload_handler.py
import json
import pytest
from unittest.mock import patch, MagicMock
from src.lambdas.upload_handler.handler import handler


def make_event(file_bytes: bytes, filename: str, mime_type: str) -> dict:
    import base64
    boundary = "----TestBoundary"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {mime_type}\r\n\r\n"
    ).encode() + file_bytes + f"\r\n--{boundary}--\r\n".encode()
    return {
        "headers": {"content-type": f"multipart/form-data; boundary={boundary}"},
        "body": base64.b64encode(body).decode(),
        "isBase64Encoded": True,
    }


@patch("boto3.client")
@patch("boto3.resource")
def test_upload_valid_pdf_returns_202(mock_resource, mock_client):
    mock_resource.return_value.Table.return_value.put_item = MagicMock()
    mock_client.return_value.put_object = MagicMock()
    mock_client.return_value.send_message = MagicMock()

    event = make_event(b"%PDF-1.4 fake", "doc.pdf", "application/pdf")
    result = handler(event, None)
    assert result["statusCode"] == 202
    body = json.loads(result["body"])
    assert "job_id" in body
    assert body["status"] == "pending"


def test_upload_wrong_content_type_returns_400():
    event = {"headers": {"content-type": "application/json"}, "body": "{}"}
    result = handler(event, None)
    assert result["statusCode"] == 400


# tests/unit/test_upload_validator.py
import pytest
from src.lambdas.upload_handler.validator import validate_upload, MAX_FILE_SIZE_BYTES


def test_file_too_large():
    event = make_event_with_bytes(b"x" * (MAX_FILE_SIZE_BYTES + 1), "big.pdf", "application/pdf")
    with pytest.raises(ValueError, match="muito grande"):
        validate_upload(event)


def test_unsupported_mime_type():
    event = make_event_with_bytes(b"fake doc", "doc.docx", "application/msword")
    with pytest.raises(ValueError, match="não suportado"):
        validate_upload(event)
```
