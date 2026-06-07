from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.providers.base import ClassificationResult, OCRResult
from src.providers.fake import FakeLLMProvider, FakeOCRProvider


def test_classification_result_rejects_confidence_above_one():
    with pytest.raises(ValidationError):
        ClassificationResult(
            category="Contrato",
            confidence=1.5,
            extracted_fields={},
            provider="fake",
            model="fake",
            input_tokens=0,
            output_tokens=0,
            cost_usd=Decimal("0"),
            raw_response="",
            prompt_version="v1",
        )


def test_classification_result_rejects_confidence_below_zero():
    with pytest.raises(ValidationError):
        ClassificationResult(
            category="Contrato",
            confidence=-0.1,
            extracted_fields={},
            provider="fake",
            model="fake",
            input_tokens=0,
            output_tokens=0,
            cost_usd=Decimal("0"),
            raw_response="",
            prompt_version="v1",
        )


def test_classification_result_accepts_boundary_confidence_values():
    for value in (0.0, 1.0):
        result = ClassificationResult(
            category="Outro",
            confidence=value,
            provider="fake",
            model="fake",
            input_tokens=0,
            output_tokens=0,
            cost_usd=Decimal("0"),
            raw_response="",
            prompt_version="v1",
        )
        assert result.confidence == value


def test_classification_result_cost_serializes_as_string():
    import json
    result = FakeLLMProvider().classify("texto", ["Contrato"])
    parsed = json.loads(result.model_dump_json())
    assert isinstance(parsed["cost_usd"], str), f"cost_usd deve ser string, não {type(parsed['cost_usd'])}"


def test_ocr_result_cost_serializes_as_string():
    import json
    result = FakeOCRProvider().extract_text(b"bytes", "application/pdf")
    parsed = json.loads(result.model_dump_json())
    assert isinstance(parsed["cost_usd"], str), f"cost_usd deve ser string, não {type(parsed['cost_usd'])}"


def test_classification_result_extracted_fields_defaults_to_empty():
    result = ClassificationResult(
        category="Outro",
        confidence=0.5,
        provider="fake",
        model="fake",
        input_tokens=0,
        output_tokens=0,
        cost_usd=Decimal("0"),
        raw_response="",
        prompt_version="v1",
    )
    assert result.extracted_fields == {}


def test_fake_llm_provider_returns_classification_result():
    provider = FakeLLMProvider()
    result = provider.classify("qualquer texto", ["Contrato", "Outro"])
    assert isinstance(result, ClassificationResult)
    assert result.provider == "fake"
    assert result.confidence >= 0.0
    assert result.confidence <= 1.0


def test_fake_llm_provider_custom_result():
    custom = ClassificationResult(
        category="Contrato",
        confidence=0.99,
        provider="fake",
        model="fake",
        input_tokens=10,
        output_tokens=5,
        cost_usd=Decimal("0"),
        raw_response="{}",
        prompt_version="v1",
    )
    provider = FakeLLMProvider(result=custom)
    result = provider.classify("texto", ["Contrato"])
    assert result.category == "Contrato"
    assert result.confidence == 0.99


def test_fake_llm_provider_calculate_cost_is_zero():
    provider = FakeLLMProvider()
    assert provider.calculate_cost(999999, 999999) == Decimal("0.00")


def test_fake_llm_provider_name():
    assert FakeLLMProvider().provider_name == "fake"


def test_fake_llm_provider_result_category_in_provided_categories():
    provider = FakeLLMProvider()
    result = provider.classify("texto", ["Contrato", "Extrato Bancário"])
    assert result.category in ["Contrato", "Extrato Bancário"]


def test_fake_llm_provider_uses_default_result_when_category_matches():
    provider = FakeLLMProvider()
    result = provider.classify("texto", ["Nota Fiscal", "Contrato"])
    assert result.category == "Nota Fiscal"


def test_fake_llm_provider_adapts_to_single_category():
    provider = FakeLLMProvider()
    result = provider.classify("texto", ["Identidade"])
    assert result.category == "Identidade"


def test_fake_ocr_provider_returns_ocr_result():
    provider = FakeOCRProvider()
    result = provider.extract_text(b"fake bytes", "application/pdf")
    assert isinstance(result, OCRResult)
    assert result.text != ""
    assert result.page_count == 1
    assert result.cost_usd == Decimal("0.00")


def test_fake_ocr_provider_custom_text():
    provider = FakeOCRProvider(text="Texto personalizado para teste.")
    result = provider.extract_text(b"any", "image/jpeg")
    assert result.text == "Texto personalizado para teste."


def test_fake_ocr_provider_name():
    assert FakeOCRProvider().provider_name == "fake"
