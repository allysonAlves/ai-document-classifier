import json
import re
from decimal import Decimal
from pathlib import Path

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from src.providers.base import ClassificationResult, LLMProvider

PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"
PROMPT_VERSION = "v1"


class OllamaProvider(LLMProvider):
    def __init__(self, base_url: str, model: str = "llama3.2"):
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._prompt_template = (PROMPTS_DIR / f"classify_{PROMPT_VERSION}.txt").read_text()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=1, max=10),
        retry=retry_if_exception_type(httpx.HTTPStatusError),
        reraise=True,
    )
    def classify(self, text: str, categories: list[str]) -> ClassificationResult:
        prompt = self._build_prompt(text, categories)
        response = httpx.post(
            f"{self._base_url}/api/generate",
            json={"model": self._model, "prompt": prompt, "stream": False, "format": "json"},
            timeout=120.0,
        )
        response.raise_for_status()
        raw = response.json()
        return self._parse_response(raw["response"], categories)

    def calculate_cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        return Decimal("0.00")

    @property
    def provider_name(self) -> str:
        return "ollama"

    def _build_prompt(self, text: str, categories: list[str]) -> str:
        return self._prompt_template.format(
            categories=", ".join(categories),
            document_text=text,
        )

    def _parse_response(self, raw_response: str, categories: list[str]) -> ClassificationResult:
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
            provider=self.provider_name,
            model=self._model,
            input_tokens=0,
            output_tokens=0,
            cost_usd=Decimal("0.00"),
            raw_response=raw_response,
            prompt_version=PROMPT_VERSION,
        )

    @staticmethod
    def _parse_json(text: str) -> dict:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
        # Tenta extrair JSON embutido em texto extra do modelo
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass
        return {"category": "Outro", "confidence": 0.0, "extracted_fields": {}}
