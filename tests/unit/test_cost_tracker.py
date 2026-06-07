from decimal import Decimal

from src.cost.tracker import CostBreakdown, CostTracker
from src.providers.base import ClassificationResult, OCRResult
from src.providers.fake import FakeLLMProvider, FakeOCRProvider


def make_ocr(cost: str = "0.00") -> OCRResult:
    return OCRResult(text="texto", page_count=1, provider="fake", cost_usd=Decimal(cost))


def make_classification(cost: str = "0.00", provider: str = "ollama", model: str = "llama3.2") -> ClassificationResult:
    return ClassificationResult(
        category="Nota Fiscal",
        confidence=0.9,
        provider=provider,
        model=model,
        input_tokens=100,
        output_tokens=50,
        cost_usd=Decimal(cost),
        raw_response="{}",
        prompt_version="v1",
    )


# --- calculate ---

def test_cost_zero_for_ollama():
    ocr = FakeOCRProvider().extract_text(b"", "application/pdf")
    llm = FakeLLMProvider().classify("", [])
    breakdown = CostTracker.calculate(llm, ocr)
    assert Decimal(breakdown["total"]) == Decimal("0.00")


def test_calculate_total_is_sum_of_llm_and_ocr():
    ocr = make_ocr("0.00150000")
    classification = make_classification("0.00000240")
    breakdown = CostTracker.calculate(classification, ocr)
    assert Decimal(breakdown["total"]) == Decimal("0.00150000") + Decimal("0.00000240")
    assert breakdown["total"] == str(Decimal("0.00150000") + Decimal("0.00000240"))


def test_calculate_breakdown_sum():
    breakdown = CostBreakdown(
        ocr="0.0015",
        llm="0.00000240",
        total="0.00150240",
        provider="claude-haiku",
        model="claude-haiku-4-5",
    )
    total = Decimal(breakdown["ocr"]) + Decimal(breakdown["llm"])
    assert total == Decimal(breakdown["total"])


def test_calculate_preserves_provider_and_model():
    ocr = make_ocr("0.00")
    classification = make_classification("0.00000240", provider="claude-haiku-4-5", model="claude-haiku-4-5")
    breakdown = CostTracker.calculate(classification, ocr)
    assert breakdown["provider"] == "claude-haiku-4-5"
    assert breakdown["model"] == "claude-haiku-4-5"


def test_calculate_ocr_field_matches_ocr_cost():
    ocr = make_ocr("0.00150000")
    classification = make_classification("0.00000240")
    breakdown = CostTracker.calculate(classification, ocr)
    assert breakdown["ocr"] == "0.00150000"
    assert breakdown["llm"] == "0.00000240"


def test_calculate_zero_ocr_and_zero_llm():
    ocr = make_ocr("0.00")
    classification = make_classification("0.00")
    breakdown = CostTracker.calculate(classification, ocr)
    assert Decimal(breakdown["total"]) == Decimal("0.00")


# --- format_for_display ---

def test_format_zero_cost_mentions_free():
    breakdown = CostBreakdown(
        ocr="0.00", llm="0.00", total="0.00", provider="ollama", model="llama3.2"
    )
    display = CostTracker.format_for_display(breakdown)
    assert "gratuito" in display.lower() or "$0.00" in display


def test_format_zero_cost_shows_dollar_zero():
    breakdown = CostBreakdown(
        ocr="0.00", llm="0.00", total="0.00", provider="ollama", model="llama3.2"
    )
    assert "$0.00" in CostTracker.format_for_display(breakdown)


def test_format_non_zero_shows_usd():
    breakdown = CostBreakdown(
        ocr="0.00150000", llm="0.00000240", total="0.00150240",
        provider="claude-haiku-4-5", model="claude-haiku-4-5",
    )
    display = CostTracker.format_for_display(breakdown)
    assert "USD" in display


def test_format_non_zero_shows_ocr_and_llm_components():
    breakdown = CostBreakdown(
        ocr="0.00150000", llm="0.00000240", total="0.00150240",
        provider="claude-haiku-4-5", model="claude-haiku-4-5",
    )
    display = CostTracker.format_for_display(breakdown)
    assert "OCR" in display
    assert "LLM" in display


def test_format_non_zero_eight_decimal_places():
    breakdown = CostBreakdown(
        ocr="0.00", llm="0.00000080", total="0.00000080",
        provider="claude-haiku-4-5", model="claude-haiku-4-5",
    )
    display = CostTracker.format_for_display(breakdown)
    # Should format total with 8 decimal places
    assert "0.00000080" in display


def test_format_total_zero_regardless_of_representation():
    """Decimal('0'), Decimal('0.00'), Decimal('0.000') são todos zero."""
    for total_str in ["0", "0.00", "0.0000"]:
        breakdown = CostBreakdown(
            ocr="0", llm="0", total=total_str, provider="ollama", model="llama3.2"
        )
        display = CostTracker.format_for_display(breakdown)
        assert "gratuito" in display.lower() or "$0.00" in display
