import json
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from src.providers.ollama_provider import OllamaProvider

CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]


def make_provider():
    return OllamaProvider(base_url="http://localhost:11434", model="llama3.2")


def mock_ollama_response(category: str, confidence: float, fields: dict | None = None):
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


# --- classify: happy path ---

@patch("src.providers.ollama_provider.httpx.post")
def test_classify_valid_response(mock_post):
    mock_post.return_value = mock_ollama_response("Nota Fiscal", 0.92, {"numero_nf": "000123"})
    result = make_provider().classify("Nota Fiscal NF-e...", CATEGORIES)
    assert result.category == "Nota Fiscal"
    assert result.confidence == 0.92
    assert result.extracted_fields["numero_nf"] == "000123"
    assert result.cost_usd == Decimal("0.00")
    assert result.provider == "ollama"
    assert result.model == "llama3.2"
    assert result.prompt_version == "v1"


@patch("src.providers.ollama_provider.httpx.post")
def test_classify_stores_raw_response(mock_post):
    raw = json.dumps({"category": "Contrato", "confidence": 0.8, "extracted_fields": {}})
    mock_post.return_value = MagicMock(
        raise_for_status=lambda: None,
        json=lambda: {"response": raw},
    )
    result = make_provider().classify("texto", CATEGORIES)
    assert result.raw_response == raw


# --- classify: categoria inválida → Outro ---

@patch("src.providers.ollama_provider.httpx.post")
def test_classify_invalid_category_returns_outro(mock_post):
    mock_post.return_value = mock_ollama_response("Fatura", 0.8)
    result = make_provider().classify("texto", CATEGORIES)
    assert result.category == "Outro"


@patch("src.providers.ollama_provider.httpx.post")
def test_classify_missing_category_key_returns_outro(mock_post):
    mock_post.return_value = MagicMock(
        raise_for_status=lambda: None,
        json=lambda: {"response": json.dumps({"confidence": 0.7})},
    )
    result = make_provider().classify("texto", CATEGORIES)
    assert result.category == "Outro"


# --- classify: respostas não-JSON ---

@patch("src.providers.ollama_provider.httpx.post")
def test_classify_non_json_returns_outro_zero_confidence(mock_post):
    mock_post.return_value = MagicMock(
        raise_for_status=lambda: None,
        json=lambda: {"response": "Desculpe, não consigo classificar isso."},
    )
    result = make_provider().classify("texto", CATEGORIES)
    assert result.category == "Outro"
    assert result.confidence == 0.0


@patch("src.providers.ollama_provider.httpx.post")
def test_classify_json_embedded_in_text(mock_post):
    embedded = 'Aqui está a classificação: {"category": "Contrato", "confidence": 0.85, "extracted_fields": {}} pronto.'
    mock_post.return_value = MagicMock(
        raise_for_status=lambda: None,
        json=lambda: {"response": embedded},
    )
    result = make_provider().classify("texto", CATEGORIES)
    assert result.category == "Contrato"
    assert result.confidence == 0.85


@patch("src.providers.ollama_provider.httpx.post")
def test_classify_partial_json_in_text_returns_outro(mock_post):
    mock_post.return_value = MagicMock(
        raise_for_status=lambda: None,
        json=lambda: {"response": "resposta com {chave: sem_aspas} inválida"},
    )
    result = make_provider().classify("texto", CATEGORIES)
    assert result.category == "Outro"


# --- classify: confidence clamping ---

@patch("src.providers.ollama_provider.httpx.post")
def test_classify_confidence_clamped_above_one(mock_post):
    mock_post.return_value = mock_ollama_response("Contrato", 1.5)
    result = make_provider().classify("texto", CATEGORIES)
    assert result.confidence == 1.0


@patch("src.providers.ollama_provider.httpx.post")
def test_classify_confidence_clamped_below_zero(mock_post):
    mock_post.return_value = mock_ollama_response("Contrato", -0.2)
    result = make_provider().classify("texto", CATEGORIES)
    assert result.confidence == 0.0


# --- classify: extracted_fields normalizados para str ---

@patch("src.providers.ollama_provider.httpx.post")
def test_classify_extracted_fields_coerced_to_str(mock_post):
    mock_post.return_value = mock_ollama_response(
        "Nota Fiscal", 0.9, {"valor_total": 3300.0, "numero": 123}
    )
    result = make_provider().classify("texto", CATEGORIES)
    assert result.extracted_fields["valor_total"] == "3300.0"
    assert result.extracted_fields["numero"] == "123"


# --- tokens e custo ---

@patch("src.providers.ollama_provider.httpx.post")
def test_classify_tokens_are_zero(mock_post):
    mock_post.return_value = mock_ollama_response("Outro", 0.5)
    result = make_provider().classify("texto", CATEGORIES)
    assert result.input_tokens == 0
    assert result.output_tokens == 0


def test_calculate_cost_always_zero():
    provider = make_provider()
    assert provider.calculate_cost(10_000, 5_000) == Decimal("0.00")
    assert provider.calculate_cost(0, 0) == Decimal("0.00")
    assert provider.calculate_cost(999_999, 999_999) == Decimal("0.00")


# --- provider_name ---

def test_provider_name():
    assert make_provider().provider_name == "ollama"


# --- prompt carregado de arquivo ---

def test_prompt_loaded_from_file():
    from pathlib import Path
    provider = make_provider()
    prompt_file = Path("prompts/classify_v1.txt")
    assert prompt_file.exists(), "prompts/classify_v1.txt deve existir"
    expected = prompt_file.read_text()
    assert provider._prompt_template == expected


@patch("src.providers.ollama_provider.httpx.post")
def test_prompt_contains_categories(mock_post):
    mock_post.return_value = mock_ollama_response("Outro", 0.1)
    make_provider().classify("texto", ["Cat A", "Cat B"])
    call_kwargs = mock_post.call_args.kwargs
    prompt_sent = call_kwargs["json"]["prompt"]
    assert "Cat A" in prompt_sent
    assert "Cat B" in prompt_sent


@patch("src.providers.ollama_provider.httpx.post")
def test_prompt_contains_document_text(mock_post):
    mock_post.return_value = mock_ollama_response("Outro", 0.1)
    make_provider().classify("TEXTO ÚNICO DO DOCUMENTO 12345", CATEGORIES)
    prompt_sent = mock_post.call_args.kwargs["json"]["prompt"]
    assert "TEXTO ÚNICO DO DOCUMENTO 12345" in prompt_sent


# --- retry só em HTTPStatusError ---

@patch("src.providers.ollama_provider.httpx.post")
def test_retry_on_http_status_error(mock_post):
    import httpx as _httpx
    error = _httpx.HTTPStatusError("500", request=MagicMock(), response=MagicMock(status_code=500))
    mock_post.side_effect = error
    with pytest.raises(_httpx.HTTPStatusError):
        make_provider().classify("texto", CATEGORIES)
    assert mock_post.call_count == 3


@patch("src.providers.ollama_provider.httpx.post")
def test_no_retry_on_json_parse_error(mock_post):
    mock_post.return_value = MagicMock(
        raise_for_status=lambda: None,
        json=lambda: {"response": "texto sem json"},
    )
    result = make_provider().classify("texto", CATEGORIES)
    # JSON inválido não retenta — retorna Outro imediatamente
    assert mock_post.call_count == 1
    assert result.category == "Outro"
