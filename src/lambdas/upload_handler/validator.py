import base64
import email
from email import policy

ALLOWED_MIME_TYPES = {"application/pdf", "image/jpeg", "image/png"}
MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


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

    file_bytes, filename, mime_type = _parse_multipart(body, content_type)

    if not file_bytes:
        raise ValueError("Nenhum arquivo encontrado no request")

    if len(file_bytes) == 0:
        raise ValueError("Arquivo vazio")

    if mime_type not in ALLOWED_MIME_TYPES:
        raise ValueError(f"Tipo de arquivo não suportado: {mime_type}. Use: PDF, JPEG ou PNG")

    if len(file_bytes) > MAX_FILE_SIZE_BYTES:
        raise ValueError(f"Arquivo muito grande: {len(file_bytes)} bytes. Máximo: {MAX_FILE_SIZE_BYTES}")

    return file_bytes, filename, mime_type


def _parse_multipart(body: bytes, content_type: str) -> tuple[bytes, str, str]:
    """Extrai o primeiro arquivo do body multipart/form-data."""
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
