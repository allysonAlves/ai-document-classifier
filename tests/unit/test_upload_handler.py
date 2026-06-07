import base64
import json
from unittest.mock import MagicMock, patch

CATEGORIES_BOUNDARY = "----TestBoundary"


def make_event(file_bytes: bytes, filename: str, mime_type: str) -> dict:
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


def _patched_handler():
    """Retorna o handler com os três clientes boto3 patcheados."""
    s3_mock = MagicMock()
    dynamo_mock = MagicMock()
    sqs_mock = MagicMock()
    return s3_mock, dynamo_mock, sqs_mock


# --- 202: upload válido ---

@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_valid_pdf_returns_202(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"%PDF-1.4 fake content", "doc.pdf", "application/pdf")
    result = handler(event, None)
    assert result["statusCode"] == 202


@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_returns_job_id_and_pending_status(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"%PDF-1.4 fake content", "doc.pdf", "application/pdf")
    result = handler(event, None)
    body = json.loads(result["body"])
    assert "job_id" in body
    assert body["status"] == "pending"
    assert "message" in body


@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_saves_file_to_s3(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"%PDF-1.4 content", "invoice.pdf", "application/pdf")
    handler(event, None)
    mock_s3.put_object.assert_called_once()
    call_kwargs = mock_s3.put_object.call_args.kwargs
    assert call_kwargs["ContentType"] == "application/pdf"
    assert "invoice.pdf" in call_kwargs["Key"]


@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_s3_key_contains_job_id(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"content", "doc.pdf", "application/pdf")
    result = handler(event, None)
    job_id = json.loads(result["body"])["job_id"]
    call_kwargs = mock_s3.put_object.call_args.kwargs
    assert job_id in call_kwargs["Key"]
    assert call_kwargs["Key"].startswith("raw-documents/")


@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_creates_dynamo_job(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"content", "doc.pdf", "application/pdf")
    handler(event, None)
    mock_dynamo.Table.return_value.put_item.assert_called_once()
    item = mock_dynamo.Table.return_value.put_item.call_args.kwargs["Item"]
    assert item["status"] == "pending"
    assert "job_id" in item
    assert "s3_key" in item


@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_enqueues_sqs_message(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"content", "doc.pdf", "application/pdf")
    result = handler(event, None)
    mock_sqs.send_message.assert_called_once()
    msg_body = json.loads(mock_sqs.send_message.call_args.kwargs["MessageBody"])
    job_id = json.loads(result["body"])["job_id"]
    assert msg_body["job_id"] == job_id
    assert "s3_key" in msg_body
    assert msg_body["mime_type"] == "application/pdf"


@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_jpeg_returns_202(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"\xff\xd8\xff fake jpeg", "photo.jpg", "image/jpeg")
    result = handler(event, None)
    assert result["statusCode"] == 202


@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_png_returns_202(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"\x89PNG fake png", "image.png", "image/png")
    result = handler(event, None)
    assert result["statusCode"] == 202


# --- 400: validação ---

def test_upload_wrong_content_type_returns_400():
    from src.lambdas.upload_handler.handler import handler
    event = {"headers": {"content-type": "application/json"}, "body": "{}"}
    result = handler(event, None)
    assert result["statusCode"] == 400
    assert "error" in json.loads(result["body"])


def test_upload_missing_content_type_returns_400():
    from src.lambdas.upload_handler.handler import handler
    event = {"headers": {}, "body": ""}
    result = handler(event, None)
    assert result["statusCode"] == 400


# --- 500: erro AWS ---

@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_s3_error_returns_500(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    mock_s3.put_object.side_effect = Exception("S3 connection error")
    event = make_event(b"content", "doc.pdf", "application/pdf")
    result = handler(event, None)
    assert result["statusCode"] == 500
    body = json.loads(result["body"])
    assert "error" in body
    assert "connection error" not in body["error"].lower()


@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_dynamo_error_returns_500(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    mock_dynamo.Table.return_value.put_item.side_effect = Exception("DynamoDB error")
    event = make_event(b"content", "doc.pdf", "application/pdf")
    result = handler(event, None)
    assert result["statusCode"] == 500


# --- response headers ---

@patch("src.lambdas.upload_handler.handler.sqs_client")
@patch("src.lambdas.upload_handler.handler.dynamodb_resource")
@patch("src.lambdas.upload_handler.handler.s3_client")
def test_upload_response_has_content_type_header(mock_s3, mock_dynamo, mock_sqs):
    from src.lambdas.upload_handler.handler import handler
    event = make_event(b"content", "doc.pdf", "application/pdf")
    result = handler(event, None)
    assert result["headers"]["Content-Type"] == "application/json"
