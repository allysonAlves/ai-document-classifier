import json
import os
from datetime import UTC, datetime

import boto3

from src.providers.base import LLMProvider, OCRProvider

CATEGORIES = [
    "Contrato",
    "Nota Fiscal",
    "Comprovante de Pagamento",
    "Identidade",
    "Extrato Bancário",
    "Outro",
]

DOCUMENTS_BUCKET = os.environ.get("DOCUMENTS_BUCKET", "")
RESULTS_BUCKET = os.environ.get("RESULTS_BUCKET", "")
JOBS_TABLE = os.environ.get("JOBS_TABLE", "")
JOB_COMPLETE_TOPIC_ARN = os.environ.get("JOB_COMPLETE_TOPIC_ARN", "")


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
    obj = s3.get_object(Bucket=DOCUMENTS_BUCKET, Key=s3_key)
    document_bytes = obj["Body"].read()

    # 2. OCR
    ocr_result = ocr_provider.extract_text(document_bytes, mime_type)

    # 3. Classificação LLM
    classification = llm_provider.classify(ocr_result.text, CATEGORIES)

    # 4. Salvar resultado no S3 (para auditoria)
    result_s3_key = f"results/{job_id}/classification.json"
    total_cost = classification.cost_usd + ocr_result.cost_usd
    result_payload = {
        "job_id": job_id,
        "category": classification.category,
        "confidence": classification.confidence,
        "extracted_fields": classification.extracted_fields,
        "ocr_provider": ocr_result.provider,
        "llm_provider": classification.provider,
        "llm_model": classification.model,
        "cost_usd": str(total_cost),
        "raw_llm_response": classification.raw_response,
        "prompt_version": classification.prompt_version,
        "classified_at": datetime.now(UTC).isoformat(),
    }
    s3.put_object(
        Bucket=RESULTS_BUCKET,
        Key=result_s3_key,
        Body=json.dumps(result_payload),
        ContentType="application/json",
    )

    # 5. Atualizar job no DynamoDB com resultado completo
    table = dynamodb.Table(JOBS_TABLE)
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
            ":u": datetime.now(UTC).isoformat(),
        },
    )

    # 6. Publicar no SNS
    if JOB_COMPLETE_TOPIC_ARN:
        sns.publish(
            TopicArn=JOB_COMPLETE_TOPIC_ARN,
            Message=json.dumps({"job_id": job_id, "category": classification.category}),
            Subject="job-complete",
        )


def _update_job_status(dynamodb, job_id: str, status: str) -> None:
    table = dynamodb.Table(JOBS_TABLE)
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET #s = :s, updated_at = :u",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={
            ":s": status,
            ":u": datetime.now(UTC).isoformat(),
        },
    )
