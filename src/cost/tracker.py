from decimal import Decimal
from typing import TypedDict

from src.providers.base import ClassificationResult, OCRResult


class CostBreakdown(TypedDict):
    ocr: str
    llm: str
    total: str
    provider: str
    model: str


class CostTracker:
    @staticmethod
    def calculate(
        classification: ClassificationResult,
        ocr_result: OCRResult,
    ) -> CostBreakdown:
        total = classification.cost_usd + ocr_result.cost_usd
        return CostBreakdown(
            ocr=str(ocr_result.cost_usd),
            llm=str(classification.cost_usd),
            total=str(total),
            provider=classification.provider,
            model=classification.model,
        )

    @staticmethod
    def format_for_display(breakdown: CostBreakdown) -> str:
        total = Decimal(breakdown["total"])
        if total == Decimal("0"):
            return "$0.00 (Ollama — local, gratuito)"
        return f"${total:.8f} USD (OCR: ${breakdown['ocr']}, LLM: ${breakdown['llm']})"
