import ast
import json
import pathlib
from decimal import Decimal
from unittest.mock import MagicMock, patch

from src.lambdas.processor.pipeline import CATEGORIES, process_document
from src.providers.base import ClassificationResult, OCRResult
from src.providers.fake import FakeLLMProvider, FakeOCRProvider


def make_s3_mock(doc_bytes: bytes = b"fake pdf content") -> MagicMock:
    s3 = MagicMock()
    s3.get_object.return_value = {"Body": MagicMock(read=lambda: doc_bytes)}
    return s3


def make_dynamo_mock() -> MagicMock:
    return MagicMock()


# --- happy path ---

@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_happy_path(mock_resource, mock_client):
    s3_mock = make_s3_mock()
    mock_client.return_value = s3_mock
    mock_resource.return_value = make_dynamo_mock()

    process_document(
        job_id="test-123",
        s3_key="raw-documents/test-123/doc.pdf",
        mime_type="application/pdf",
        llm_provider=FakeLLMProvider(),
        ocr_provider=FakeOCRProvider(),
    )

    assert s3_mock.put_object.called
    call_kwargs = s3_mock.put_object.call_args.kwargs
    assert call_kwargs["Key"] == "results/test-123/classification.json"


@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_result_s3_contains_raw_response(mock_resource, mock_client):
    s3_mock = make_s3_mock()
    mock_client.return_value = s3_mock
    mock_resource.return_value = make_dynamo_mock()

    process_document(
        job_id="audit-456",
        s3_key="raw-documents/audit-456/doc.pdf",
        mime_type="application/pdf",
        llm_provider=FakeLLMProvider(),
        ocr_provider=FakeOCRProvider(),
    )

    body = json.loads(s3_mock.put_object.call_args.kwargs["Body"])
    assert "raw_llm_response" in body
    assert body["raw_llm_response"] != ""


@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_result_s3_contains_all_fields(mock_resource, mock_client):
    s3_mock = make_s3_mock()
    mock_client.return_value = s3_mock
    mock_resource.return_value = make_dynamo_mock()

    process_document(
        job_id="full-789",
        s3_key="raw-documents/full-789/doc.pdf",
        mime_type="application/pdf",
        llm_provider=FakeLLMProvider(),
        ocr_provider=FakeOCRProvider(),
    )

    body = json.loads(s3_mock.put_object.call_args.kwargs["Body"])
    for field in ["job_id", "category", "confidence", "extracted_fields",
                  "ocr_provider", "llm_provider", "llm_model",
                  "cost_usd", "raw_llm_response", "prompt_version", "classified_at"]:
        assert field in body, f"Campo ausente no resultado S3: {field}"


# --- status transitions ---

@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_status_processing_then_completed(mock_resource, mock_client):
    s3_mock = make_s3_mock()
    mock_client.return_value = s3_mock
    dynamo_mock = make_dynamo_mock()
    mock_resource.return_value = dynamo_mock

    process_document(
        job_id="status-123",
        s3_key="raw-documents/status-123/doc.pdf",
        mime_type="application/pdf",
        llm_provider=FakeLLMProvider(),
        ocr_provider=FakeOCRProvider(),
    )

    table = dynamo_mock.Table.return_value
    update_calls = table.update_item.call_args_list

    # Primeiro update: processing
    first_values = update_calls[0].kwargs["ExpressionAttributeValues"]
    assert first_values[":s"] == "processing"

    # Último update: completed
    last_values = update_calls[-1].kwargs["ExpressionAttributeValues"]
    assert last_values[":s"] == "completed"


@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_dynamo_completed_has_all_result_fields(mock_resource, mock_client):
    s3_mock = make_s3_mock()
    mock_client.return_value = s3_mock
    dynamo_mock = make_dynamo_mock()
    mock_resource.return_value = dynamo_mock

    process_document(
        job_id="fields-123",
        s3_key="raw-documents/fields-123/doc.pdf",
        mime_type="application/pdf",
        llm_provider=FakeLLMProvider(),
        ocr_provider=FakeOCRProvider(),
    )

    table = dynamo_mock.Table.return_value
    last_call = table.update_item.call_args_list[-1]
    values = last_call.kwargs["ExpressionAttributeValues"]

    assert values[":s"] == "completed"
    assert ":cat" in values
    assert ":conf" in values
    assert ":cost" in values
    assert ":rkey" in values


# --- custo acumulado ---

@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_cost_is_llm_plus_ocr(mock_resource, mock_client):
    s3_mock = make_s3_mock()
    mock_client.return_value = s3_mock
    dynamo_mock = make_dynamo_mock()
    mock_resource.return_value = dynamo_mock

    llm_cost = Decimal("0.00250000")
    ocr_cost = Decimal("0.00150000")
    fake_llm = FakeLLMProvider(
        result=ClassificationResult(
            category="Nota Fiscal", confidence=0.9,
            provider="fake", model="fake-model",
            input_tokens=100, output_tokens=50,
            cost_usd=llm_cost, raw_response="{}", prompt_version="v1",
        )
    )
    fake_ocr = FakeOCRProvider.__new__(FakeOCRProvider)
    fake_ocr._text = "texto"

    original_extract = FakeOCRProvider.extract_text

    def patched_extract(self, doc_bytes, mime_type):
        return OCRResult(text="texto", page_count=1, provider="fake", cost_usd=ocr_cost)

    FakeOCRProvider.extract_text = patched_extract
    try:
        process_document(
            job_id="cost-123",
            s3_key="raw-documents/cost-123/doc.pdf",
            mime_type="application/pdf",
            llm_provider=fake_llm,
            ocr_provider=FakeOCRProvider(),
        )
    finally:
        FakeOCRProvider.extract_text = original_extract

    table = dynamo_mock.Table.return_value
    last_values = table.update_item.call_args_list[-1].kwargs["ExpressionAttributeValues"]
    assert last_values[":cost"] == str(llm_cost + ocr_cost)


# --- SNS ---

@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_publishes_sns_when_topic_set(mock_resource, mock_client, monkeypatch):
    import src.lambdas.processor.pipeline as pipeline_module
    monkeypatch.setattr(pipeline_module, "JOB_COMPLETE_TOPIC_ARN", "arn:aws:sns:us-east-1:000000000000:test-topic")

    s3_mock = make_s3_mock()
    mock_client.return_value = s3_mock
    mock_resource.return_value = make_dynamo_mock()

    process_document(
        job_id="sns-123",
        s3_key="raw-documents/sns-123/doc.pdf",
        mime_type="application/pdf",
        llm_provider=FakeLLMProvider(),
        ocr_provider=FakeOCRProvider(),
    )

    s3_mock.publish.assert_called_once()
    msg = json.loads(s3_mock.publish.call_args.kwargs["Message"])
    assert msg["job_id"] == "sns-123"
    assert "category" in msg


@patch("boto3.client")
@patch("boto3.resource")
def test_pipeline_skips_sns_when_no_topic(mock_resource, mock_client, monkeypatch):
    import src.lambdas.processor.pipeline as pipeline_module
    monkeypatch.setattr(pipeline_module, "JOB_COMPLETE_TOPIC_ARN", "")

    s3_mock = make_s3_mock()
    mock_client.return_value = s3_mock
    mock_resource.return_value = make_dynamo_mock()

    process_document(
        job_id="nosns-123",
        s3_key="raw-documents/nosns-123/doc.pdf",
        mime_type="application/pdf",
        llm_provider=FakeLLMProvider(),
        ocr_provider=FakeOCRProvider(),
    )

    s3_mock.publish.assert_not_called()


# --- handler: batch e erro ---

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
    assert "S3 unavailable" in result["processed"][0]["error"]


@patch("boto3.client")
@patch("boto3.resource")
def test_handler_processes_batch(mock_resource, mock_client):
    from src.lambdas.processor.handler import handler

    mock_client.return_value = make_s3_mock()
    mock_resource.return_value = make_dynamo_mock()

    event = {
        "Records": [
            {"body": json.dumps({"job_id": f"job-{i}", "s3_key": f"raw/{i}/doc.pdf", "mime_type": "application/pdf"})}
            for i in range(3)
        ]
    }

    with patch("src.providers.factory.get_llm_provider", return_value=FakeLLMProvider()), \
         patch("src.providers.factory.get_ocr_provider", return_value=FakeOCRProvider()):
        result = handler(event, None)

    assert len(result["processed"]) == 3
    assert all(r["status"] == "ok" for r in result["processed"])


@patch("boto3.client")
@patch("boto3.resource")
def test_handler_returns_ok_per_record(mock_resource, mock_client):
    from src.lambdas.processor.handler import handler

    mock_client.return_value = make_s3_mock()
    mock_resource.return_value = make_dynamo_mock()

    event = {
        "Records": [
            {"body": json.dumps({"job_id": "single-1", "s3_key": "raw/single-1/doc.pdf", "mime_type": "application/pdf"})}
        ]
    }

    with patch("src.providers.factory.get_llm_provider", return_value=FakeLLMProvider()), \
         patch("src.providers.factory.get_ocr_provider", return_value=FakeOCRProvider()):
        result = handler(event, None)

    assert result["processed"][0]["job_id"] == "single-1"
    assert result["processed"][0]["status"] == "ok"


@patch("boto3.client")
@patch("boto3.resource")
def test_handler_empty_records(mock_resource, mock_client):
    from src.lambdas.processor.handler import handler

    with patch("src.providers.factory.get_llm_provider", return_value=FakeLLMProvider()), \
         patch("src.providers.factory.get_ocr_provider", return_value=FakeOCRProvider()):
        result = handler({"Records": []}, None)

    assert result == {"processed": []}


# --- critério 1: pipeline não importa providers concretos ---

def test_processor_does_not_import_concrete_providers():
    """Garante que pipeline.py não importa implementações concretas."""
    source = pathlib.Path("src/lambdas/processor/pipeline.py").read_text()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert "ollama_provider" not in node.module, "pipeline importa OllamaProvider diretamente"
            assert "claude_provider" not in node.module, "pipeline importa ClaudeProvider diretamente"
            assert "textract_provider" not in node.module, "pipeline importa TextractOCRProvider diretamente"
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "ollama_provider" not in alias.name
                assert "claude_provider" not in alias.name


def test_pipeline_categories_list_is_non_empty():
    assert len(CATEGORIES) > 0
    assert "Outro" in CATEGORIES
