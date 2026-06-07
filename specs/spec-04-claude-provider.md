# Spec 04 — Claude Provider

## Objetivo

Implementar `ClaudeProvider` — provider de produção com cálculo de custo real por token.
Deve implementar exatamente a mesma interface que `OllamaProvider`, usando o mesmo prompt.
Diferencial: escalada automática haiku→sonnet quando confiança < 0.7.

## Pré-requisitos

- spec-02 (provider abstraction)
- spec-03 (prompt em `/prompts/classify_v1.txt` já existente)

## Estrutura de Arquivos

```
src/
  providers/
    claude_provider.py
tests/
  unit/
    test_claude_provider.py
  integration/
    test_claude_integration.py
```

## Implementação (src/providers/claude_provider.py)

```python
import json
import re
from decimal import Decimal
from pathlib import Path

import anthropic

from src.providers.base import ClassificationResult, LLMProvider


PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"
PROMPT_VERSION = "v1"

# Preços por 1M tokens em USD (claude-haiku-4-5 e claude-sonnet-4-6)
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

        # Escalada para sonnet se confiança baixa
        if result.confidence < CONFIDENCE_ESCALATION_THRESHOLD and self._default_model != "claude-sonnet-4-6":
            sonnet_result = self._classify_with_model(text, categories, "claude-sonnet-4-6")
            # Retorna sonnet mas registra custo total (haiku + sonnet)
            total_cost = result.cost_usd + sonnet_result.cost_usd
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
        return f"claude-{self._default_model}"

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
        try:
            data = json.loads(raw_response)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", raw_response, re.DOTALL)
            if match:
                data = json.loads(match.group())
            else:
                data = {"category": "Outro", "confidence": 0.0, "extracted_fields": {}}

        category = data.get("category", "Outro")
        if category not in categories:
            category = "Outro"

        confidence = float(data.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, confidence))

        return ClassificationResult(
            category=category,
            confidence=confidence,
            extracted_fields=data.get("extracted_fields", {}),
            provider=f"claude-{model}",
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost,
            raw_response=raw_response,
            prompt_version=PROMPT_VERSION,
        )
```

## Tabela de Preços (referência)

| Modelo | Input (por 1M tokens) | Output (por 1M tokens) |
|--------|----------------------|------------------------|
| claude-haiku-4-5 | $0.80 | $4.00 |
| claude-sonnet-4-6 | $3.00 | $15.00 |

Verificar preços atuais em: https://www.anthropic.com/pricing

## Critérios de Aceite

1. `ClaudeProvider.classify()` retorna `ClassificationResult` com mesmo schema que `OllamaProvider`
2. Com resposta de alta confiança (>= 0.7), usa apenas `claude-haiku-4-5`
3. Com resposta de baixa confiança (< 0.7), escalada para `claude-sonnet-4-6` e custo total inclui ambas as chamadas
4. `calculate_cost()` com 1000 tokens input + 200 tokens output para haiku = `Decimal("0.00000160")`
5. `provider_name` retorna `"claude-claude-haiku-4-5"` (ou conforme modelo configurado)
6. Sem `ANTHROPIC_API_KEY`, a fábrica lança `EnvironmentError` (coberto na spec-02)
7. Mesmo prompt (`classify_v1.txt`) usado — não prompt separado para Claude
8. `raw_response` e `input_tokens`/`output_tokens` preenchidos (não zero como Ollama)

## Casos de Teste

### Unitários (sem chamar a API real)

```python
# tests/unit/test_claude_provider.py
import json
import pytest
from decimal import Decimal
from unittest.mock import patch, MagicMock
from src.providers.claude_provider import ClaudeProvider, CONFIDENCE_ESCALATION_THRESHOLD


CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]


def make_provider():
    with patch("anthropic.Anthropic"):
        return ClaudeProvider(api_key="fake-key")


def mock_message(category: str, confidence: float, input_tokens: int = 500, output_tokens: int = 100):
    content = MagicMock()
    content.text = json.dumps({
        "category": category,
        "confidence": confidence,
        "extracted_fields": {"campo": "valor"},
    })
    usage = MagicMock(input_tokens=input_tokens, output_tokens=output_tokens)
    return MagicMock(content=[content], usage=usage)


def test_classify_high_confidence_uses_haiku_only():
    provider = make_provider()
    provider._client.messages.create.return_value = mock_message("Nota Fiscal", 0.92)
    result = provider.classify("texto", CATEGORIES)
    assert provider._client.messages.create.call_count == 1
    assert "haiku" in result.model


def test_classify_low_confidence_escalates_to_sonnet():
    provider = make_provider()
    haiku_response = mock_message("Outro", 0.4)
    sonnet_response = mock_message("Contrato", 0.85)
    provider._client.messages.create.side_effect = [haiku_response, sonnet_response]
    result = provider.classify("texto", CATEGORIES)
    assert provider._client.messages.create.call_count == 2
    assert "sonnet" in result.model
    # Custo deve incluir ambas as chamadas
    assert result.cost_usd > Decimal("0.00")


def test_calculate_cost_haiku():
    provider = make_provider()
    cost = provider.calculate_cost(1_000_000, 1_000_000, "claude-haiku-4-5")
    assert cost == Decimal("4.80")  # $0.80 input + $4.00 output


def test_calculate_cost_sonnet():
    provider = make_provider()
    cost = provider.calculate_cost(1_000_000, 1_000_000, "claude-sonnet-4-6")
    assert cost == Decimal("18.00")  # $3.00 input + $15.00 output


def test_calculate_cost_small_request():
    provider = make_provider()
    # 1000 input tokens + 200 output tokens em haiku
    cost = provider.calculate_cost(1000, 200, "claude-haiku-4-5")
    expected = Decimal("0.80") * Decimal("1000") / Decimal("1000000") + \
               Decimal("4.00") * Decimal("200") / Decimal("1000000")
    assert cost == expected.quantize(Decimal("0.00000001"))


def test_invalid_category_returns_outro():
    provider = make_provider()
    provider._client.messages.create.return_value = mock_message("Recibo", 0.9)
    result = provider.classify("texto", CATEGORIES)
    assert result.category == "Outro"
```

### Integração (requer ANTHROPIC_API_KEY real)

```python
# tests/integration/test_claude_integration.py
import os
import pytest
from src.providers.claude_provider import ClaudeProvider
from src.providers.base import ClassificationResult

CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]


@pytest.mark.integration
def test_claude_classifies_nota_fiscal(nota_fiscal_text):
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        pytest.skip("ANTHROPIC_API_KEY não configurada")
    provider = ClaudeProvider(api_key=api_key)
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert isinstance(result, ClassificationResult)
    assert result.category == "Nota Fiscal"
    assert result.confidence >= 0.7
    assert result.cost_usd > 0
    assert result.input_tokens > 0


@pytest.mark.integration
def test_claude_and_ollama_same_contract(nota_fiscal_text):
    """Ambos os providers devem retornar ClassificationResult com o mesmo schema."""
    import os
    from src.providers.ollama_provider import OllamaProvider
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        pytest.skip("ANTHROPIC_API_KEY não configurada")
    ollama = OllamaProvider(base_url="http://localhost:11434")
    claude = ClaudeProvider(api_key=api_key)
    ollama_result = ollama.classify(nota_fiscal_text, CATEGORIES)
    claude_result = claude.classify(nota_fiscal_text, CATEGORIES)
    # Mesmo schema — ambos devem ter os mesmos campos
    assert set(ollama_result.model_fields.keys()) == set(claude_result.model_fields.keys())
```
