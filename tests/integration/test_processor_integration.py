import json

import boto3
import pytest
from moto import mock_aws

from src.lambdas.processor.handler import handler
from src.lambdas.processor.pipeline import CATEGORIES, process_document
from src.providers.fake import FakeLLMProvider, FakeOCRProvider

REGION = "us-east-1"
DOCUMENTS_BUCKET = "test-documents"
RESULTS_BUCKET = "test-results"
JOBS_TABLE = "test-jobs"
TOPIC_NAME = "test-job-complete"


@pytest.fixture(autouse=True)
def aws_env(monkeypatch):
    monkeypatch.setenv("DOCUMENTS_BUCKET", DOCUMENTS_BUCKET)
    monkeypatch.setenv("RESULTS_BUCKET", RESULTS_BUCKET)
    monkeypatch.setenv("JOBS_TABLE", JOBS_TABLE)
    monkeypatch.setenv("AWS_DEFAULT_REGION", REGION)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")


@pytest.fixture()
def aws_resources():
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        dynamodb = boto3.resource("dynamodb", region_name=REGION)
        sns = boto3.client("sns", region_name=REGION)

        s3.create_bucket(Bucket=DOCUMENTS_BUCKET)
        s3.create_bucket(Bucket=RESULTS_BUCKET)

        table = dynamodb.create_table(
            TableName=JOBS_TABLE,
            KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        table.wait_until_exists()

        topic = sns.create_topic(Name=TOPIC_NAME)
        topic_arn = topic["TopicArn"]

        yield {"s3": s3, "dynamodb": dynamodb, "table": table, "topic_arn": topic_arn}


@pytest.mark.integration
def test_pipeline_full_flow_with_fake_providers(aws_resources):
    s3 = aws_resources["s3"]
    table = aws_resources["table"]

    job_id = "integ-test-001"
    s3_key = f"raw-documents/{job_id}/doc.pdf"
    s3.put_object(Bucket=DOCUMENTS_BUCKET, Key=s3_key, Body=b"%PDF-1.4 fake content")

    table.put_item(Item={"job_id": job_id, "status": "pending"})

    import src.lambdas.processor.pipeline as pipeline_module
    original_docs = pipeline_module.DOCUMENTS_BUCKET
    original_results = pipeline_module.RESULTS_BUCKET
    original_jobs = pipeline_module.JOBS_TABLE
    original_sns = pipeline_module.JOB_COMPLETE_TOPIC_ARN

    pipeline_module.DOCUMENTS_BUCKET = DOCUMENTS_BUCKET
    pipeline_module.RESULTS_BUCKET = RESULTS_BUCKET
    pipeline_module.JOBS_TABLE = JOBS_TABLE
    pipeline_module.JOB_COMPLETE_TOPIC_ARN = aws_resources["topic_arn"]

    try:
        process_document(
            job_id=job_id,
            s3_key=s3_key,
            mime_type="application/pdf",
            llm_provider=FakeLLMProvider(),
            ocr_provider=FakeOCRProvider(),
        )
    finally:
        pipeline_module.DOCUMENTS_BUCKET = original_docs
        pipeline_module.RESULTS_BUCKET = original_results
        pipeline_module.JOBS_TABLE = original_jobs
        pipeline_module.JOB_COMPLETE_TOPIC_ARN = original_sns

    # Resultado no S3
    result_obj = s3.get_object(Bucket=RESULTS_BUCKET, Key=f"results/{job_id}/classification.json")
    result = json.loads(result_obj["Body"].read())
    assert result["category"] in CATEGORIES
    assert "raw_llm_response" in result
    assert result["cost_usd"] == "0.00"

    # Status no DynamoDB
    item = table.get_item(Key={"job_id": job_id})["Item"]
    assert item["status"] == "completed"
    assert "category" in item
    assert "cost_usd" in item


@pytest.mark.integration
def test_pipeline_handler_batch_processing(aws_resources):
    s3 = aws_resources["s3"]
    table = aws_resources["table"]

    job_ids = ["batch-001", "batch-002", "batch-003"]
    for job_id in job_ids:
        s3_key = f"raw-documents/{job_id}/doc.pdf"
        s3.put_object(Bucket=DOCUMENTS_BUCKET, Key=s3_key, Body=b"fake pdf")
        table.put_item(Item={"job_id": job_id, "status": "pending"})

    import src.lambdas.processor.pipeline as pipeline_module
    pipeline_module.DOCUMENTS_BUCKET = DOCUMENTS_BUCKET
    pipeline_module.RESULTS_BUCKET = RESULTS_BUCKET
    pipeline_module.JOBS_TABLE = JOBS_TABLE
    pipeline_module.JOB_COMPLETE_TOPIC_ARN = ""

    event = {
        "Records": [
            {
                "body": json.dumps({
                    "job_id": job_id,
                    "s3_key": f"raw-documents/{job_id}/doc.pdf",
                    "mime_type": "application/pdf",
                })
            }
            for job_id in job_ids
        ]
    }

    from unittest.mock import patch
    with patch("src.providers.factory.get_llm_provider", return_value=FakeLLMProvider()), \
         patch("src.providers.factory.get_ocr_provider", return_value=FakeOCRProvider()):
        result = handler(event, None)

    assert len(result["processed"]) == 3
    assert all(r["status"] == "ok" for r in result["processed"])

    for job_id in job_ids:
        item = table.get_item(Key={"job_id": job_id})["Item"]
        assert item["status"] == "completed"
