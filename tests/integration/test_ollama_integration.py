import pytest

from src.providers.base import ClassificationResult
from src.providers.ollama_provider import OllamaProvider

CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]
OLLAMA_URL = "http://localhost:11434"


@pytest.mark.integration
def test_ollama_classifies_nota_fiscal(nota_fiscal_text):
    provider = OllamaProvider(base_url=OLLAMA_URL)
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert isinstance(result, ClassificationResult)
    assert result.category == "Nota Fiscal"
    assert result.confidence >= 0.5


@pytest.mark.integration
def test_ollama_classifies_contrato(contrato_text):
    provider = OllamaProvider(base_url=OLLAMA_URL)
    result = provider.classify(contrato_text, CATEGORIES)
    assert isinstance(result, ClassificationResult)
    assert result.category == "Contrato"
    assert result.confidence >= 0.5


@pytest.mark.integration
def test_ollama_result_is_valid_pydantic(nota_fiscal_text):
    provider = OllamaProvider(base_url=OLLAMA_URL)
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert result.model_dump() is not None
    assert result.category in CATEGORIES
    assert 0.0 <= result.confidence <= 1.0


@pytest.mark.integration
def test_ollama_cost_is_zero(nota_fiscal_text):
    from decimal import Decimal
    provider = OllamaProvider(base_url=OLLAMA_URL)
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert result.cost_usd == Decimal("0.00")


@pytest.mark.integration
def test_ollama_extracted_fields_are_strings(nota_fiscal_text):
    provider = OllamaProvider(base_url=OLLAMA_URL)
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    for k, v in result.extracted_fields.items():
        assert isinstance(k, str), f"Chave não é string: {k!r}"
        assert isinstance(v, str), f"Valor não é string para '{k}': {v!r}"


@pytest.mark.integration
def test_ollama_raw_response_stored(nota_fiscal_text):
    provider = OllamaProvider(base_url=OLLAMA_URL)
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert result.raw_response != ""


@pytest.mark.integration
def test_ollama_and_fake_same_contract(nota_fiscal_text):
    """OllamaProvider e FakeLLMProvider devem retornar ClassificationResult com os mesmos campos."""
    from src.providers.fake import FakeLLMProvider
    ollama_result = OllamaProvider(base_url=OLLAMA_URL).classify(nota_fiscal_text, CATEGORIES)
    fake_result = FakeLLMProvider().classify(nota_fiscal_text, CATEGORIES)
    assert set(ollama_result.model_fields.keys()) == set(fake_result.model_fields.keys())
