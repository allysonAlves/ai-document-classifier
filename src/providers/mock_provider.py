import hashlib
from decimal import Decimal
from pathlib import Path

from src.providers.base import OCRProvider, OCRResult


class MockOCRProvider(OCRProvider):
    """Retorna texto de arquivos .txt em fixtures_path, mapeados pelo hash MD5 do PDF correspondente."""

    def __init__(self, fixtures_path: str = "tests/fixtures"):
        self._fixtures_path = Path(fixtures_path)
        self._fixtures: dict[str, str] = self._load_fixtures()

    def extract_text(self, document_bytes: bytes, mime_type: str) -> OCRResult:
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
        fixtures = {}
        for txt_file in self._fixtures_path.glob("*.txt"):
            pdf_file = txt_file.with_suffix(".pdf")
            if pdf_file.exists():
                pdf_hash = hashlib.md5(pdf_file.read_bytes()).hexdigest()
                fixtures[pdf_hash] = txt_file.read_text(encoding="utf-8")
        return fixtures

    def _default_text(self) -> str:
        return (
            "DOCUMENTO DE EXEMPLO\n"
            "Este é um documento gerado pelo MockOCRProvider para testes.\n"
            "Conteúdo: serviços prestados, valor R$ 500,00, data 01/01/2026."
        )
