from decimal import Decimal
from unittest.mock import MagicMock, patch

from src.providers.textract_provider import TEXTRACT_COST_PER_PAGE, TextractOCRProvider


def make_textract_response(lines: list[str], page_count: int = 1) -> dict:
    blocks = [{"BlockType": "PAGE", "Text": ""} for _ in range(page_count)]
    blocks += [{"BlockType": "LINE", "Text": line} for line in lines]
    return {"Blocks": blocks}


@patch("boto3.client")
def test_textract_extracts_lines(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = make_textract_response(
        ["NOTA FISCAL", "Valor: R$ 100,00"], page_count=1
    )
    result = TextractOCRProvider().extract_text(b"pdf bytes", "application/pdf")
    assert "NOTA FISCAL" in result.text
    assert "Valor: R$ 100,00" in result.text


@patch("boto3.client")
def test_textract_lines_joined_with_newline(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = make_textract_response(["linha1", "linha2"])
    result = TextractOCRProvider().extract_text(b"pdf", "application/pdf")
    assert result.text == "linha1\nlinha2"


@patch("boto3.client")
def test_textract_page_count_one(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = make_textract_response(["texto"], page_count=1)
    result = TextractOCRProvider().extract_text(b"pdf", "application/pdf")
    assert result.page_count == 1
    assert result.cost_usd == Decimal("0.0015")


@patch("boto3.client")
def test_textract_cost_per_page(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = make_textract_response(["texto"], page_count=3)
    result = TextractOCRProvider().extract_text(b"pdf", "application/pdf")
    assert result.page_count == 3
    assert result.cost_usd == Decimal("0.0045")


@patch("boto3.client")
def test_textract_ignores_non_line_blocks(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = {
        "Blocks": [
            {"BlockType": "PAGE", "Text": ""},
            {"BlockType": "LINE", "Text": "texto real"},
            {"BlockType": "WORD", "Text": "texto"},
            {"BlockType": "TABLE", "Text": ""},
        ]
    }
    result = TextractOCRProvider().extract_text(b"pdf", "application/pdf")
    assert result.text == "texto real"


@patch("boto3.client")
def test_textract_empty_blocks_defaults_to_one_page(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = {"Blocks": []}
    result = TextractOCRProvider().extract_text(b"pdf", "application/pdf")
    assert result.page_count == 1
    assert result.cost_usd == TEXTRACT_COST_PER_PAGE


@patch("boto3.client")
def test_textract_empty_text_when_no_lines(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = {
        "Blocks": [{"BlockType": "PAGE", "Text": ""}]
    }
    result = TextractOCRProvider().extract_text(b"pdf", "application/pdf")
    assert result.text == ""


@patch("boto3.client")
def test_textract_provider_name(mock_boto):
    mock_boto.return_value = MagicMock()
    assert TextractOCRProvider().provider_name == "textract"


@patch("boto3.client")
def test_textract_passes_bytes_to_api(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = make_textract_response([])
    pdf_bytes = b"conteudo do pdf"
    TextractOCRProvider().extract_text(pdf_bytes, "application/pdf")
    call_kwargs = client.detect_document_text.call_args.kwargs
    assert call_kwargs["Document"]["Bytes"] == pdf_bytes


@patch("boto3.client")
def test_textract_uses_endpoint_url(mock_boto):
    mock_boto.return_value = MagicMock()
    TextractOCRProvider(endpoint_url="http://localhost:4566")
    mock_boto.assert_called_once_with(
        "textract",
        region_name="us-east-1",
        endpoint_url="http://localhost:4566",
    )


@patch("boto3.client")
def test_textract_result_is_valid_pydantic(mock_boto):
    from src.providers.base import OCRResult
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = make_textract_response(["texto"])
    result = TextractOCRProvider().extract_text(b"pdf", "application/pdf")
    assert isinstance(result, OCRResult)
    assert result.model_dump() is not None
