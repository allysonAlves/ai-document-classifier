# Spec 05 — OCR Providers (Mock e Textract)

## Objetivo

Implementar `MockOCRProvider` (retorna texto de fixtures para dev/testes) e `TextractOCRProvider`
(chama AWS Textract real para produção). Ambos implementam a interface `OCRProvider` da spec-02.

## Pré-requisitos

- spec-02 (provider abstraction — `OCRProvider` e `OCRResult` definidos)
- spec-01 (fixtures em `tests/fixtures/*.txt` existentes)

## Estrutura de Arquivos

```
src/
  providers/
    mock_provider.py           # MockOCRProvider
    textract_provider.py       # TextractOCRProvider
tests/
  unit/
    test_mock_ocr_provider.py
    test_textract_ocr_provider.py
```

## Implementação

### MockOCRProvider (src/providers/mock_provider.py)

```python
from decimal import Decimal
from pathlib import Path

from src.providers.base import OCRProvider, OCRResult


class MockOCRProvider(OCRProvider):
    """
    Retorna texto de arquivos .txt em fixtures_path.
    Mapeamento: hash MD5 dos bytes → arquivo de fixture.
    Fallback: retorna texto genérico se não encontrar fixture.
    """

    def __init__(self, fixtures_path: str = "tests/fixtures"):
        self._fixtures_path = Path(fixtures_path)
        self._fixtures: dict[str, str] = self._load_fixtures()

    def extract_text(self, document_bytes: bytes, mime_type: str) -> OCRResult:
        import hashlib
        doc_hash = hashlib.md5(document_bytes).hexdigest()
        text = self._fixtures.get(doc_hash, self._default_text())
        return OCRResult(
            text=text,
            page_count=1,
            provider=self.provider_name,
            cost_usd=Decimal("0.00"),
        )

    @property
    def provider_name(self) -> str:
        return "mock"

    def _load_fixtures(self) -> dict[str, str]:
        """Carrega fixtures mapeando hash do PDF → conteúdo do .txt correspondente."""
        fixtures = {}
        for txt_file in self._fixtures_path.glob("*.txt"):
            pdf_file = txt_file.with_suffix(".pdf")
            if pdf_file.exists():
                pdf_hash = __import__("hashlib").md5(pdf_file.read_bytes()).hexdigest()
                fixtures[pdf_hash] = txt_file.read_text(encoding="utf-8")
        return fixtures

    def _default_text(self) -> str:
        return (
            "DOCUMENTO DE EXEMPLO\n"
            "Este é um documento gerado pelo MockOCRProvider para testes.\n"
            "Conteúdo: serviços prestados, valor R$ 500,00, data 01/01/2026."
        )
```

### TextractOCRProvider (src/providers/textract_provider.py)

```python
import boto3
from decimal import Decimal

from src.providers.base import OCRProvider, OCRResult

# Custo do Textract: $1.50 por 1000 páginas (primeiras 1M/mês grátis)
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
        lines = [
            block["Text"]
            for block in blocks
            if block["BlockType"] == "LINE"
        ]
        text = "\n".join(lines)

        # Conta páginas (para PDFs, Textract retorna blocos PAGE)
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
```

## Critérios de Aceite

1. `MockOCRProvider` retorna texto da fixture correspondente quando o PDF existe em `fixtures_path`
2. `MockOCRProvider` retorna texto genérico (não lança exceção) quando PDF não tem fixture correspondente
3. `MockOCRProvider.cost_usd` é sempre `Decimal("0.00")`
4. `TextractOCRProvider` extrai corretamente blocos `LINE` da resposta Textract
5. `TextractOCRProvider` calcula custo: 1 página = `Decimal("0.0015")`, 3 páginas = `Decimal("0.0045")`
6. Ambos satisfazem completamente a interface `OCRProvider`
7. `TextractOCRProvider` funciona com LocalStack (`endpoint_url` configurável)

## Casos de Teste

### Unitários

```python
# tests/unit/test_mock_ocr_provider.py
import hashlib
import pytest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch, MagicMock
from src.providers.mock_provider import MockOCRProvider


def test_mock_returns_fixture_text(tmp_path):
    # Cria PDF e TXT fictícios
    pdf_bytes = b"fake pdf content"
    pdf_file = tmp_path / "doc.pdf"
    txt_file = tmp_path / "doc.txt"
    pdf_file.write_bytes(pdf_bytes)
    txt_file.write_text("Texto da fixture para testes.")

    provider = MockOCRProvider(fixtures_path=str(tmp_path))
    result = provider.extract_text(pdf_bytes, "application/pdf")
    assert result.text == "Texto da fixture para testes."
    assert result.cost_usd == Decimal("0.00")
    assert result.provider == "mock"


def test_mock_returns_default_text_for_unknown_document():
    provider = MockOCRProvider(fixtures_path="/tmp/nonexistent")
    result = provider.extract_text(b"unknown bytes", "application/pdf")
    assert result.text != ""
    assert result.cost_usd == Decimal("0.00")


def test_mock_page_count_is_one():
    provider = MockOCRProvider(fixtures_path="/tmp/nonexistent")
    result = provider.extract_text(b"any", "application/pdf")
    assert result.page_count == 1


# tests/unit/test_textract_ocr_provider.py
from decimal import Decimal
from unittest.mock import patch, MagicMock
from src.providers.textract_provider import TextractOCRProvider


def make_textract_response(lines: list[str], page_count: int = 1):
    blocks = [{"BlockType": "PAGE", "Text": ""}] * page_count
    blocks += [{"BlockType": "LINE", "Text": line} for line in lines]
    return {"Blocks": blocks}


@patch("boto3.client")
def test_textract_extracts_lines(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = make_textract_response(
        ["NOTA FISCAL", "Valor: R$ 100,00"], page_count=1
    )
    provider = TextractOCRProvider()
    result = provider.extract_text(b"pdf bytes", "application/pdf")
    assert "NOTA FISCAL" in result.text
    assert "Valor: R$ 100,00" in result.text
    assert result.page_count == 1
    assert result.cost_usd == Decimal("0.0015")


@patch("boto3.client")
def test_textract_cost_per_page(mock_boto):
    client = MagicMock()
    mock_boto.return_value = client
    client.detect_document_text.return_value = make_textract_response(["texto"], page_count=3)
    provider = TextractOCRProvider()
    result = provider.extract_text(b"pdf", "application/pdf")
    assert result.cost_usd == Decimal("0.0045")
```
