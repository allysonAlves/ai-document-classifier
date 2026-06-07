from abc import ABC, abstractmethod
from decimal import Decimal

from pydantic import BaseModel, Field


class ClassificationResult(BaseModel):
    category: str
    confidence: float = Field(ge=0.0, le=1.0)
    extracted_fields: dict[str, str] = Field(default_factory=dict)
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal = Field(decimal_places=8)
    raw_response: str
    prompt_version: str


class OCRResult(BaseModel):
    text: str
    page_count: int
    provider: str
    cost_usd: Decimal = Field(decimal_places=8)


class LLMProvider(ABC):
    @abstractmethod
    def classify(self, text: str, categories: list[str]) -> ClassificationResult:
        """Classifica o texto em uma das categorias. Nunca retorna None."""
        ...

    @abstractmethod
    def calculate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        """Custo em USD. Retorna Decimal('0.00') para providers locais.

        IMPORTANTE: nunca passe um float diretamente para Decimal — use
        Decimal(str(valor)) ou calcule direto com Decimal para evitar
        erros de precisão que violam o limite de 8 casas decimais do ClassificationResult.
        """
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identificador único do provider."""
        ...


class OCRProvider(ABC):
    @abstractmethod
    def extract_text(self, document_bytes: bytes, mime_type: str) -> OCRResult:
        """Extrai texto de PDF ou imagem."""
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identificador único do provider."""
        ...
