from decimal import Decimal

import boto3

from src.providers.base import OCRProvider, OCRResult

TEXTRACT_COST_PER_PAGE = Decimal("0.0015")


class TextractOCRProvider(OCRProvider):
    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None):
        self._client = boto3.client(
            "textract",
            region_name=region,
            endpoint_url=endpoint_url,
        )

    def extract_text(self, document_bytes: bytes, mime_type: str) -> OCRResult:
        response = self._client.detect_document_text(
            Document={"Bytes": document_bytes}
        )
        blocks = response.get("Blocks", [])
        lines = [block["Text"] for block in blocks if block["BlockType"] == "LINE"]
        text = "\n".join(lines)
        page_count = sum(1 for b in blocks if b["BlockType"] == "PAGE") or 1
        cost = TEXTRACT_COST_PER_PAGE * page_count
        return OCRResult(
            text=text,
            page_count=page_count,
            provider=self.provider_name,
            cost_usd=cost,
        )

    @property
    def provider_name(self) -> str:
        return "textract"
