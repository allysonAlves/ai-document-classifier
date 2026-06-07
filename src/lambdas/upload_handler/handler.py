import json
import logging
import os
import uuid

import boto3

from src.lambdas.upload_handler.job_repository import JobRepository
from src.lambdas.upload_handler.validator import validate_upload
from src.models.job import Job

logger = logging.getLogger(__name__)

DOCUMENTS_BUCKET = os.environ.get("DOCUMENTS_BUCKET", "")
JOBS_TABLE = os.environ.get("JOBS_TABLE", "")
PROCESSING_QUEUE_URL = os.environ.get("PROCESSING_QUEUE_URL", "")

s3_client = boto3.client("s3")
dynamodb_resource = boto3.resource("dynamodb")
sqs_client = boto3.client("sqs")


def handler(event: dict, context: object) -> dict:
    try:
        file_bytes, filename, mime_type = validate_upload(event)
    except ValueError as e:
        return {"statusCode": 400, "body": json.dumps({"error": str(e)})}

    try:
        job_id = str(uuid.uuid4())
        s3_key = f"raw-documents/{job_id}/{filename}"

        s3_client.put_object(
            Bucket=DOCUMENTS_BUCKET,
            Key=s3_key,
            Body=file_bytes,
            ContentType=mime_type,
        )

        job = Job(
            job_id=job_id,
            s3_key=s3_key,
            filename=filename,
            mime_type=mime_type,
            file_size_bytes=len(file_bytes),
        )

        repo = JobRepository(dynamodb_resource.Table(JOBS_TABLE))
        repo.create(job)

        sqs_client.send_message(
            QueueUrl=PROCESSING_QUEUE_URL,
            MessageBody=json.dumps({"job_id": job_id, "s3_key": s3_key, "mime_type": mime_type}),
        )

    except Exception as e:
        logger.error("Erro ao processar upload: %s", e, exc_info=True)
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"error": "Erro interno ao processar o documento"}),
        }

    return {
        "statusCode": 202,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({
            "job_id": job_id,
            "status": "pending",
            "message": "Documento recebido e em fila para processamento.",
        }),
    }
