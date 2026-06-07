from decimal import Decimal

from src.providers.base import ClassificationResult, LLMProvider, OCRProvider, OCRResult


class FakeLLMProvider(LLMProvider):
    """Provider determinístico para testes unitários. Não faz chamadas de rede."""

    def __init__(self, result: ClassificationResult | None = None):
        self._result = result or ClassificationResult(
            category="Nota Fiscal",
            confidence=0.95,
            extracted_fields={"numero": "000123", "valor_total": "R$ 100,00"},
            provider="fake",
            model="fake-model",
            input_tokens=100,
            output_tokens=50,
            cost_usd=Decimal("0.00"),
            raw_response='{"category": "Nota Fiscal", "confidence": 0.95}',
            prompt_version="v1",
        )

    def classify(self, text: str, categories: list[str]) -> ClassificationResult:
        if categories and self._result.category not in categories:
            return self._result.model_copy(update={"category": categories[0]})
        return self._result

    def calculate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        return Decimal("0.00")

    @property
    def provider_name(self) -> str:
        return "fake"


class FakeOCRProvider(OCRProvider):
    """Provider determinístico para testes unitários. Não faz chamadas de rede."""

    def __init__(self, text: str = "Texto extraído de exemplo para testes."):
        self._text = text

    def extract_text(self, document_bytes: bytes, mime_type: str) -> OCRResult:
        return OCRResult(
            text=self._text,
            page_count=1,
            provider="fake",
            cost_usd=Decimal("0.00"),
        )

    @property
    def provider_name(self) -> str:
        return "fake"
