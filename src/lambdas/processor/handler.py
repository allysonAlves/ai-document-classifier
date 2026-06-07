import json
import logging
import os
from datetime import UTC, datetime

import boto3

from src.lambdas.processor.pipeline import process_document
from src.providers import factory as _factory

logger = logging.getLogger(__name__)

JOBS_TABLE = os.environ.get("JOBS_TABLE", "")


def handler(event: dict, context: object) -> dict:
    llm_provider = _factory.get_llm_provider()
    ocr_provider = _factory.get_ocr_provider()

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
            logger.error("Falha ao processar job %s: %s", job_id, e, exc_info=True)
            _mark_job_failed(job_id, str(e))
            results.append({"job_id": job_id, "status": "error", "error": str(e)})

    return {"processed": results}


def _mark_job_failed(job_id: str, error: str) -> None:
    dynamodb = boto3.resource("dynamodb")
    table = dynamodb.Table(JOBS_TABLE)
    table.update_item(
        Key={"job_id": job_id},
        UpdateExpression="SET #s = :s, error_message = :e, updated_at = :u",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={
            ":s": "failed",
            ":e": error,
            ":u": datetime.now(UTC).isoformat(),
        },
    )
