import os
from decimal import Decimal

import pytest

from src.providers.base import ClassificationResult
from src.providers.claude_provider import ClaudeProvider

CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]


@pytest.fixture(scope="module")
def provider():
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not api_key:
        pytest.skip("ANTHROPIC_API_KEY não definida — pulando testes de integração Claude")
    return ClaudeProvider(api_key=api_key)


@pytest.mark.integration
def test_claude_classifies_nota_fiscal(provider, nota_fiscal_text):
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert isinstance(result, ClassificationResult)
    assert result.category == "Nota Fiscal"
    assert result.confidence >= 0.5


@pytest.mark.integration
def test_claude_classifies_contrato(provider, contrato_text):
    result = provider.classify(contrato_text, CATEGORIES)
    assert isinstance(result, ClassificationResult)
    assert result.category == "Contrato"
    assert result.confidence >= 0.5


@pytest.mark.integration
def test_claude_result_is_valid_pydantic(provider, nota_fiscal_text):
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert result.model_dump() is not None
    assert result.category in CATEGORIES
    assert 0.0 <= result.confidence <= 1.0


@pytest.mark.integration
def test_claude_cost_is_non_zero(provider, nota_fiscal_text):
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert result.cost_usd > Decimal("0.00")


@pytest.mark.integration
def test_claude_tokens_are_non_zero(provider, nota_fiscal_text):
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert result.input_tokens > 0
    assert result.output_tokens > 0


@pytest.mark.integration
def test_claude_extracted_fields_are_strings(provider, nota_fiscal_text):
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    for k, v in result.extracted_fields.items():
        assert isinstance(k, str), f"Chave não é string: {k!r}"
        assert isinstance(v, str), f"Valor não é string para '{k}': {v!r}"


@pytest.mark.integration
def test_claude_raw_response_stored(provider, nota_fiscal_text):
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert result.raw_response != ""


@pytest.mark.integration
def test_claude_and_fake_same_contract(provider, nota_fiscal_text):
    from src.providers.fake import FakeLLMProvider
    claude_result = provider.classify(nota_fiscal_text, CATEGORIES)
    fake_result = FakeLLMProvider().classify(nota_fiscal_text, CATEGORIES)
    assert set(claude_result.model_fields.keys()) == set(fake_result.model_fields.keys())


@pytest.mark.integration
def test_claude_cost_matches_calculate_cost(provider, nota_fiscal_text):
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    expected = provider.calculate_cost(result.input_tokens, result.output_tokens, result.model)
    assert result.cost_usd >= expected
