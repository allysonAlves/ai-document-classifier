import base64

import pytest

from src.lambdas.upload_handler.validator import (
    MAX_FILE_SIZE_BYTES,
    validate_upload,
)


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


# --- happy path ---

def test_valid_pdf_returns_tuple():
    event = make_event(b"%PDF-1.4 content", "doc.pdf", "application/pdf")
    file_bytes, filename, mime_type = validate_upload(event)
    assert file_bytes == b"%PDF-1.4 content"
    assert filename == "doc.pdf"
    assert mime_type == "application/pdf"


def test_valid_jpeg_accepted():
    event = make_event(b"\xff\xd8\xff content", "photo.jpg", "image/jpeg")
    _, _, mime_type = validate_upload(event)
    assert mime_type == "image/jpeg"


def test_valid_png_accepted():
    event = make_event(b"\x89PNG content", "image.png", "image/png")
    _, _, mime_type = validate_upload(event)
    assert mime_type == "image/png"


# --- content-type errors ---

def test_wrong_content_type_raises():
    event = {"headers": {"content-type": "application/json"}, "body": "{}"}
    with pytest.raises(ValueError, match="multipart/form-data"):
        validate_upload(event)


def test_missing_content_type_raises():
    event = {"headers": {}, "body": ""}
    with pytest.raises(ValueError, match="multipart/form-data"):
        validate_upload(event)


def test_missing_headers_raises():
    event = {"body": ""}
    with pytest.raises(ValueError):
        validate_upload(event)


# --- arquivo grande ---

def test_file_too_large_raises():
    event = make_event(b"x" * (MAX_FILE_SIZE_BYTES + 1), "big.pdf", "application/pdf")
    with pytest.raises(ValueError, match="muito grande"):
        validate_upload(event)


def test_file_exactly_at_limit_accepted():
    event = make_event(b"x" * MAX_FILE_SIZE_BYTES, "doc.pdf", "application/pdf")
    file_bytes, _, _ = validate_upload(event)
    assert len(file_bytes) == MAX_FILE_SIZE_BYTES


# --- mime type não suportado ---

def test_unsupported_mime_type_raises():
    event = make_event(b"fake doc content", "doc.docx", "application/msword")
    with pytest.raises(ValueError, match="não suportado"):
        validate_upload(event)


def test_text_plain_not_accepted():
    event = make_event(b"texto", "doc.txt", "text/plain")
    with pytest.raises(ValueError, match="não suportado"):
        validate_upload(event)


def test_error_message_lists_allowed_types():
    event = make_event(b"fake", "doc.docx", "application/msword")
    with pytest.raises(ValueError, match="PDF"):
        validate_upload(event)


# --- body base64 decodificado corretamente ---

def test_base64_body_decoded():
    event = make_event(b"binary\x00\x01\x02 content", "doc.pdf", "application/pdf")
    file_bytes, _, _ = validate_upload(event)
    assert b"binary\x00\x01\x02" in file_bytes


def test_plain_string_body():
    boundary = "----TestBoundary"
    body_str = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="doc.pdf"\r\n'
        f"Content-Type: application/pdf\r\n\r\n"
        f"pdf content"
        f"\r\n--{boundary}--\r\n"
    )
    event = {
        "headers": {"content-type": f"multipart/form-data; boundary={boundary}"},
        "body": body_str,
        "isBase64Encoded": False,
    }
    file_bytes, filename, mime_type = validate_upload(event)
    assert file_bytes == b"pdf content"
    assert filename == "doc.pdf"
