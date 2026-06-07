import json
import re
from decimal import Decimal
from pathlib import Path

import anthropic

from src.providers.base import ClassificationResult, LLMProvider

PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"
PROMPT_VERSION = "v1"

PRICING = {
    "claude-haiku-4-5": {
        "input_per_million": Decimal("0.80"),
        "output_per_million": Decimal("4.00"),
    },
    "claude-sonnet-4-6": {
        "input_per_million": Decimal("3.00"),
        "output_per_million": Decimal("15.00"),
    },
}

CONFIDENCE_ESCALATION_THRESHOLD = 0.7


class ClaudeProvider(LLMProvider):
    def __init__(self, api_key: str, default_model: str = "claude-haiku-4-5"):
        self._client = anthropic.Anthropic(api_key=api_key)
        self._default_model = default_model
        self._prompt_template = (PROMPTS_DIR / f"classify_{PROMPT_VERSION}.txt").read_text()

    def classify(self, text: str, categories: list[str]) -> ClassificationResult:
        result = self._classify_with_model(text, categories, self._default_model)

        if result.confidence < CONFIDENCE_ESCALATION_THRESHOLD and self._default_model != "claude-sonnet-4-6":
            sonnet_result = self._classify_with_model(text, categories, "claude-sonnet-4-6")
            total_cost = (result.cost_usd + sonnet_result.cost_usd).quantize(Decimal("0.00000001"))
            return sonnet_result.model_copy(update={
                "cost_usd": total_cost,
                "provider": f"claude-sonnet-4-6 (escalado de {self._default_model})",
            })

        return result

    def calculate_cost(self, input_tokens: int, output_tokens: int, model: str | None = None) -> Decimal:
        model = model or self._default_model
        pricing = PRICING.get(model, PRICING["claude-haiku-4-5"])
        input_cost = Decimal(input_tokens) * pricing["input_per_million"] / Decimal(1_000_000)
        output_cost = Decimal(output_tokens) * pricing["output_per_million"] / Decimal(1_000_000)
        return (input_cost + output_cost).quantize(Decimal("0.00000001"))

    @property
    def provider_name(self) -> str:
        return self._default_model

    def _classify_with_model(self, text: str, categories: list[str], model: str) -> ClassificationResult:
        prompt = self._build_prompt(text, categories)
        message = self._client.messages.create(
            model=model,
            max_tokens=512,
            messages=[{"role": "user", "content": prompt}],
        )
        raw_response = message.content[0].text
        input_tokens = message.usage.input_tokens
        output_tokens = message.usage.output_tokens
        cost = self.calculate_cost(input_tokens, output_tokens, model)
        return self._parse_response(raw_response, categories, model, input_tokens, output_tokens, cost)

    def _build_prompt(self, text: str, categories: list[str]) -> str:
        return self._prompt_template.format(
            categories=", ".join(categories),
            document_text=text,
        )

    def _parse_response(
        self,
        raw_response: str,
        categories: list[str],
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost: Decimal,
    ) -> ClassificationResult:
        data = self._parse_json(raw_response)

        category = data.get("category", "Outro")
        if category not in categories:
            category = "Outro"

        confidence = float(data.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, confidence))

        extracted = {str(k): str(v) for k, v in data.get("extracted_fields", {}).items()}

        return ClassificationResult(
            category=category,
            confidence=confidence,
            extracted_fields=extracted,
            provider=model,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            raw_response=raw_response,
            prompt_version=PROMPT_VERSION,
        )

    @staticmethod
    def _parse_json(text: str) -> dict:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass
        return {"category": "Outro", "confidence": 0.0, "extracted_fields": {}}
