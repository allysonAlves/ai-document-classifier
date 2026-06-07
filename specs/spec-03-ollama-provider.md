# Spec 03 — Ollama Provider

## Objetivo

Implementar `OllamaProvider` — provider local, gratuito, sem conta, sem API key.
Usa o modelo `llama3.2` (ou configurável) via API HTTP do Ollama.
Deve produzir exatamente o mesmo `ClassificationResult` que `ClaudeProvider`.

## Pré-requisitos

- spec-02 (provider abstraction) — interfaces e modelos definidos

## Estrutura de Arquivos

```
src/
  providers/
    ollama_provider.py
prompts/
  classify_v1.txt          # prompt de classificação (mesmo para Ollama e Claude)
tests/
  unit/
    test_ollama_provider.py
  integration/
    test_ollama_integration.py
```

## Implementação (src/providers/ollama_provider.py)

```python
import json
import re
from decimal import Decimal
from pathlib import Path

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

from src.providers.base import ClassificationResult, LLMProvider


PROMPTS_DIR = Path(__file__).parent.parent.parent / "prompts"
PROMPT_VERSION = "v1"


class OllamaProvider(LLMProvider):
    def __init__(self, base_url: str, model: str = "llama3.2"):
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._prompt_template = (PROMPTS_DIR / f"classify_{PROMPT_VERSION}.txt").read_text()

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10))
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
        try:
            data = json.loads(raw_response)
        except json.JSONDecodeError:
            # Tenta extrair JSON do texto se o modelo incluiu texto extra
            match = re.search(r"\{.*\}", raw_response, re.DOTALL)
            if match:
                data = json.loads(match.group())
            else:
                data = {"category": "Outro", "confidence": 0.0, "extracted_fields": {}}

        category = data.get("category", "Outro")
        if category not in categories:
            category = "Outro"

        confidence = float(data.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, confidence))  # clamp

        return ClassificationResult(
            category=category,
            confidence=confidence,
            extracted_fields=data.get("extracted_fields", {}),
            provider=self.provider_name,
            model=self._model,
            input_tokens=0,       # Ollama não retorna contagem de tokens na resposta /generate
            output_tokens=0,
            cost_usd=Decimal("0.00"),
            raw_response=raw_response,
            prompt_version=PROMPT_VERSION,
        )
```

## Prompt de Classificação (prompts/classify_v1.txt)

```
Você é um classificador de documentos. Analise o documento abaixo e classifique-o.

CATEGORIAS DISPONÍVEIS:
{categories}

DOCUMENTO:
{document_text}

Responda SOMENTE com um JSON válido no seguinte formato:
{{
  "category": "<categoria exata da lista acima>",
  "confidence": <número entre 0.0 e 1.0>,
  "extracted_fields": {{
    "<campo relevante>": "<valor extraído>"
  }}
}}

REGRAS:
- Use exatamente uma das categorias listadas
- Se não tiver certeza (confidence < 0.5), use "Outro"
- extracted_fields deve conter os campos mais relevantes para a categoria identificada
- Não inclua nenhum texto fora do JSON
```

## Campos Extraídos por Categoria

O prompt instrui o LLM a extrair campos relevantes. Exemplos esperados:

| Categoria | Campos típicos em extracted_fields |
|-----------|-------------------------------------|
| Nota Fiscal | numero_nf, data_emissao, valor_total, cnpj_emitente |
| Contrato | partes, objeto, valor, data_assinatura, vigencia |
| Comprovante de Pagamento | valor, data, destinatario, tipo_pagamento |
| Identidade | nome, cpf_ou_rg, data_nascimento |
| Extrato Bancário | banco, periodo, saldo_final, numero_conta |
| Outro | (vazio ou melhor esforço) |

## Critérios de Aceite

1. `OllamaProvider.classify()` retorna `ClassificationResult` válido (Pydantic não lança exceção)
2. `classify()` com resposta JSON válida do Ollama retorna `category` da lista fornecida
3. `classify()` com resposta JSON contendo categoria inválida retorna `category="Outro"`
4. `classify()` com resposta não-JSON tenta extrair JSON inline; se falhar, retorna `category="Outro"` com `confidence=0.0`
5. `calculate_cost()` sempre retorna `Decimal("0.00")` independente dos tokens
6. `provider_name` retorna `"ollama"`
7. Retry automático em caso de falha HTTP (até 3 tentativas com backoff exponencial)
8. O prompt lido de `/prompts/classify_v1.txt` — não hardcoded no código

## Casos de Teste

### Unitários

```python
# tests/unit/test_ollama_provider.py
import json
import pytest
from decimal import Decimal
from unittest.mock import patch, MagicMock
from src.providers.ollama_provider import OllamaProvider


CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]


def make_provider():
    return OllamaProvider(base_url="http://localhost:11434", model="llama3.2")


def mock_ollama_response(category: str, confidence: float, fields: dict = None):
    return MagicMock(
        status_code=200,
        raise_for_status=lambda: None,
        json=lambda: {
            "response": json.dumps({
                "category": category,
                "confidence": confidence,
                "extracted_fields": fields or {},
            })
        },
    )


@patch("httpx.post")
def test_classify_valid_response(mock_post):
    mock_post.return_value = mock_ollama_response("Nota Fiscal", 0.92, {"numero_nf": "000123"})
    provider = make_provider()
    result = provider.classify("Nota Fiscal NF-e...", CATEGORIES)
    assert result.category == "Nota Fiscal"
    assert result.confidence == 0.92
    assert result.extracted_fields["numero_nf"] == "000123"
    assert result.cost_usd == Decimal("0.00")
    assert result.provider == "ollama"


@patch("httpx.post")
def test_classify_invalid_category_returns_outro(mock_post):
    mock_post.return_value = mock_ollama_response("Fatura", 0.8)
    provider = make_provider()
    result = provider.classify("texto", CATEGORIES)
    assert result.category == "Outro"


@patch("httpx.post")
def test_classify_non_json_response_returns_outro(mock_post):
    mock_post.return_value = MagicMock(
        status_code=200,
        raise_for_status=lambda: None,
        json=lambda: {"response": "Desculpe, não consigo classificar isso."},
    )
    provider = make_provider()
    result = provider.classify("texto", CATEGORIES)
    assert result.category == "Outro"
    assert result.confidence == 0.0


def test_calculate_cost_always_zero():
    provider = make_provider()
    assert provider.calculate_cost(10000, 5000) == Decimal("0.00")
    assert provider.calculate_cost(0, 0) == Decimal("0.00")


def test_provider_name():
    assert make_provider().provider_name == "ollama"
```

### Integração (requer Ollama rodando com llama3.2)

```python
# tests/integration/test_ollama_integration.py
import pytest
from src.providers.ollama_provider import OllamaProvider
from src.providers.base import ClassificationResult

CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]


@pytest.mark.integration
def test_ollama_classifies_nota_fiscal(nota_fiscal_text):
    provider = OllamaProvider(base_url="http://localhost:11434")
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    assert isinstance(result, ClassificationResult)
    assert result.category == "Nota Fiscal"
    assert result.confidence >= 0.5


@pytest.mark.integration
def test_ollama_returns_valid_pydantic(nota_fiscal_text):
    provider = OllamaProvider(base_url="http://localhost:11434")
    result = provider.classify(nota_fiscal_text, CATEGORIES)
    # Se Pydantic não lançou exceção ao criar, está válido
    assert result.model_dump() is not None
```
