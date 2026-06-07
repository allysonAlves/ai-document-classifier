# Spec 02 — Provider Abstraction

## Objetivo

Definir as interfaces ABCs para `LLMProvider` e `OCRProvider`, os modelos Pydantic compartilhados,
e as fábricas que selecionam a implementação via variável de ambiente.
Esta é a spec mais importante — toda a lógica de negócio depende dessas interfaces.

## Pré-requisitos

- spec-01 (ambiente local) — para rodar testes de integração

## Estrutura de Arquivos

```
src/
  providers/
    __init__.py
    base.py              # interfaces ABCs + modelos Pydantic
    factory.py           # get_llm_provider() e get_ocr_provider()
    fake.py              # FakeLLMProvider e FakeOCRProvider (para testes)
tests/
  unit/
    test_provider_contracts.py   # garante que fake providers satisfazem contratos
    test_factory.py              # testa seleção por variável de ambiente
```

## Interfaces e Contratos

### Modelos Pydantic (src/providers/base.py)

```python
from decimal import Decimal
from pydantic import BaseModel, Field


class ClassificationResult(BaseModel):
    category: str
    confidence: float = Field(ge=0.0, le=1.0)
    extracted_fields: dict[str, str] = Field(default_factory=dict)
    provider: str                      # "ollama" | "claude-haiku" | "claude-sonnet"
    model: str                         # nome exato do modelo usado
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal = Field(decimal_places=8)
    raw_response: str                  # resposta raw do LLM para auditoria
    prompt_version: str                # versão do prompt usado (ex: "v1")

    class Config:
        json_encoders = {Decimal: str}


class OCRResult(BaseModel):
    text: str
    page_count: int
    provider: str                      # "textract" | "mock"
    cost_usd: Decimal = Field(decimal_places=8)

    class Config:
        json_encoders = {Decimal: str}
```

### Interface LLMProvider (src/providers/base.py)

```python
from abc import ABC, abstractmethod


class LLMProvider(ABC):
    @abstractmethod
    def classify(self, text: str, categories: list[str]) -> ClassificationResult:
        """
        Classifica o texto em uma das categorias fornecidas.
        Retorna ClassificationResult validado. Nunca retorna None.
        Se não conseguir classificar, retorna category="Outro" com confidence baixo.
        """
        ...

    @abstractmethod
    def calculate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        """Custo em USD para a quantidade de tokens. Retorna Decimal("0.00") para Ollama."""
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identificador único: "ollama", "claude-haiku", "claude-sonnet"."""
        ...
```

### Interface OCRProvider (src/providers/base.py)

```python
class OCRProvider(ABC):
    @abstractmethod
    def extract_text(self, document_bytes: bytes, mime_type: str) -> OCRResult:
        """
        Extrai texto de um documento (PDF ou imagem).
        mime_type: "application/pdf" | "image/jpeg" | "image/png"
        """
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Identificador único: "textract", "mock"."""
        ...
```

### Fábricas (src/providers/factory.py)

```python
import os
from src.providers.base import LLMProvider, OCRProvider


def get_llm_provider() -> LLMProvider:
    provider = os.environ.get("LLM_PROVIDER", "ollama")
    if provider == "claude":
        from src.providers.claude_provider import ClaudeProvider
        return ClaudeProvider(api_key=_get_required_env("ANTHROPIC_API_KEY"))
    if provider == "ollama":
        from src.providers.ollama_provider import OllamaProvider
        return OllamaProvider(
            base_url=os.environ.get("OLLAMA_URL", "http://ollama:11434"),
            model=os.environ.get("OLLAMA_MODEL", "llama3.2"),
        )
    raise ValueError(f"LLM_PROVIDER inválido: {provider!r}. Use 'ollama' ou 'claude'.")


def get_ocr_provider() -> OCRProvider:
    provider = os.environ.get("OCR_PROVIDER", "mock")
    if provider == "textract":
        from src.providers.textract_provider import TextractOCRProvider
        return TextractOCRProvider()
    if provider == "mock":
        from src.providers.mock_provider import MockOCRProvider
        fixtures_path = os.environ.get("FIXTURES_PATH", "tests/fixtures")
        return MockOCRProvider(fixtures_path=fixtures_path)
    raise ValueError(f"OCR_PROVIDER inválido: {provider!r}. Use 'textract' ou 'mock'.")


def _get_required_env(key: str) -> str:
    value = os.environ.get(key)
    if not value:
        raise EnvironmentError(f"Variável de ambiente obrigatória não definida: {key}")
    return value
```

### Fake Providers para Testes (src/providers/fake.py)

```python
from decimal import Decimal
from src.providers.base import LLMProvider, OCRProvider, ClassificationResult, OCRResult


class FakeLLMProvider(LLMProvider):
    """Provider determinístico para testes unitários."""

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
        return self._result

    def calculate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        return Decimal("0.00")

    @property
    def provider_name(self) -> str:
        return "fake"


class FakeOCRProvider(OCRProvider):
    """Provider determinístico para testes unitários."""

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
```

## Critérios de Aceite

1. `ClassificationResult` e `OCRResult` validam com Pydantic e rejeitam dados inválidos (ex: confidence > 1.0)
2. `get_llm_provider()` com `LLM_PROVIDER=ollama` retorna `OllamaProvider` (verificar com `isinstance`)
3. `get_llm_provider()` com `LLM_PROVIDER=claude` sem `ANTHROPIC_API_KEY` lança `EnvironmentError`
4. `get_llm_provider()` com `LLM_PROVIDER=invalido` lança `ValueError` com mensagem descritiva
5. `FakeLLMProvider` satisfaz completamente a interface `LLMProvider`
6. `FakeOCRProvider` satisfaz completamente a interface `OCRProvider`
7. Nenhum arquivo de lógica de negócio (`processor.py` etc.) importa diretamente `OllamaProvider` ou `ClaudeProvider`
8. `ClassificationResult.cost_usd` serializa para string JSON (não float) — precisão monetária

## Casos de Teste

### Unitários

```python
# tests/unit/test_provider_contracts.py
import pytest
from decimal import Decimal
from pydantic import ValidationError
from src.providers.base import ClassificationResult, OCRResult
from src.providers.fake import FakeLLMProvider, FakeOCRProvider


def test_classification_result_validates_confidence_bounds():
    with pytest.raises(ValidationError):
        ClassificationResult(
            category="Contrato", confidence=1.5,  # > 1.0, inválido
            extracted_fields={}, provider="fake", model="fake",
            input_tokens=0, output_tokens=0, cost_usd=Decimal("0"),
            raw_response="", prompt_version="v1",
        )

def test_classification_result_cost_serializes_as_string():
    result = FakeLLMProvider().classify("texto", ["Contrato"])
    data = result.model_dump_json()
    assert '"cost_usd": "' in data  # deve ser string, não número

def test_fake_llm_provider_implements_interface():
    provider = FakeLLMProvider()
    result = provider.classify("qualquer texto", ["Contrato", "Outro"])
    assert isinstance(result, ClassificationResult)
    assert result.provider == "fake"

def test_fake_ocr_provider_implements_interface():
    provider = FakeOCRProvider()
    result = provider.extract_text(b"fake bytes", "application/pdf")
    assert isinstance(result, OCRResult)
    assert result.text != ""


# tests/unit/test_factory.py
import os
import pytest
from unittest.mock import patch
from src.providers.factory import get_llm_provider, get_ocr_provider
from src.providers.ollama_provider import OllamaProvider
from src.providers.mock_provider import MockOCRProvider


def test_get_llm_provider_defaults_to_ollama():
    with patch.dict(os.environ, {"LLM_PROVIDER": "ollama"}):
        provider = get_llm_provider()
    assert isinstance(provider, OllamaProvider)

def test_get_llm_provider_claude_requires_api_key():
    with patch.dict(os.environ, {"LLM_PROVIDER": "claude"}, clear=True):
        os.environ.pop("ANTHROPIC_API_KEY", None)
        with pytest.raises(EnvironmentError, match="ANTHROPIC_API_KEY"):
            get_llm_provider()

def test_get_llm_provider_invalid_raises_value_error():
    with patch.dict(os.environ, {"LLM_PROVIDER": "openai"}):
        with pytest.raises(ValueError, match="LLM_PROVIDER inválido"):
            get_llm_provider()

def test_get_ocr_provider_defaults_to_mock():
    with patch.dict(os.environ, {"OCR_PROVIDER": "mock"}):
        provider = get_ocr_provider()
    assert isinstance(provider, MockOCRProvider)
```
