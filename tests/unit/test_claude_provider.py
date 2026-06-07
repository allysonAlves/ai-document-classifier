import json
from decimal import Decimal
from unittest.mock import MagicMock, patch

from src.providers.claude_provider import CONFIDENCE_ESCALATION_THRESHOLD, ClaudeProvider

CATEGORIES = ["Contrato", "Nota Fiscal", "Comprovante de Pagamento", "Identidade", "Extrato Bancário", "Outro"]


def make_provider(default_model: str = "claude-haiku-4-5") -> ClaudeProvider:
    with patch("anthropic.Anthropic"):
        provider = ClaudeProvider(api_key="fake-key", default_model=default_model)
    return provider


def make_message(category: str, confidence: float, fields: dict | None = None,
                 input_tokens: int = 100, output_tokens: int = 50) -> MagicMock:
    content = json.dumps({
        "category": category,
        "confidence": confidence,
        "extracted_fields": fields or {},
    })
    msg = MagicMock()
    msg.content[0].text = content
    msg.usage.input_tokens = input_tokens
    msg.usage.output_tokens = output_tokens
    return msg


# --- classify: happy path ---

def test_classify_high_confidence_no_escalation():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Nota Fiscal", 0.92)
    result = provider.classify("texto NF", CATEGORIES)
    assert result.category == "Nota Fiscal"
    assert result.confidence == 0.92
    assert "haiku" in result.model
    assert provider._client.messages.create.call_count == 1


def test_classify_stores_real_tokens():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Contrato", 0.88, input_tokens=500, output_tokens=80)
    result = provider.classify("texto", CATEGORIES)
    assert result.input_tokens == 500
    assert result.output_tokens == 80


def test_classify_raw_response_stored():
    provider = make_provider()
    raw = json.dumps({"category": "Contrato", "confidence": 0.8, "extracted_fields": {}})
    msg = MagicMock()
    msg.content[0].text = raw
    msg.usage.input_tokens = 100
    msg.usage.output_tokens = 50
    provider._client.messages.create.return_value = msg
    result = provider.classify("texto", CATEGORIES)
    assert result.raw_response == raw


def test_classify_prompt_version():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Outro", 0.5)
    result = provider.classify("texto", CATEGORIES)
    assert result.prompt_version == "v1"


# --- escalação haiku → sonnet ---

def test_classify_low_confidence_escalates_to_sonnet():
    provider = make_provider()
    haiku_msg = make_message("Nota Fiscal", 0.5)
    sonnet_msg = make_message("Nota Fiscal", 0.9)
    provider._client.messages.create.side_effect = [haiku_msg, sonnet_msg]
    result = provider.classify("texto", CATEGORIES)
    assert "sonnet" in result.model
    assert provider._client.messages.create.call_count == 2


def test_classify_escalation_calls_sonnet_model():
    provider = make_provider()
    haiku_msg = make_message("Contrato", 0.3)
    sonnet_msg = make_message("Contrato", 0.85)
    provider._client.messages.create.side_effect = [haiku_msg, sonnet_msg]
    provider.classify("texto", CATEGORIES)
    calls = provider._client.messages.create.call_args_list
    assert calls[0].kwargs["model"] == "claude-haiku-4-5"
    assert calls[1].kwargs["model"] == "claude-sonnet-4-6"


def test_classify_escalation_accumulates_cost():
    provider = make_provider()
    haiku_msg = make_message("Contrato", 0.4, input_tokens=1000, output_tokens=200)
    sonnet_msg = make_message("Contrato", 0.88, input_tokens=1000, output_tokens=200)
    provider._client.messages.create.side_effect = [haiku_msg, sonnet_msg]
    result = provider.classify("texto", CATEGORIES)
    haiku_cost = provider.calculate_cost(1000, 200, "claude-haiku-4-5")
    sonnet_cost = provider.calculate_cost(1000, 200, "claude-sonnet-4-6")
    assert result.cost_usd == haiku_cost + sonnet_cost


def test_classify_escalation_provider_field_contains_escalation_info():
    provider = make_provider()
    haiku_msg = make_message("Contrato", 0.4)
    sonnet_msg = make_message("Contrato", 0.88)
    provider._client.messages.create.side_effect = [haiku_msg, sonnet_msg]
    result = provider.classify("texto", CATEGORIES)
    assert "escalado" in result.provider


def test_classify_no_escalation_at_threshold():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Contrato", CONFIDENCE_ESCALATION_THRESHOLD)
    result = provider.classify("texto", CATEGORIES)
    assert "haiku" in result.model
    assert provider._client.messages.create.call_count == 1


def test_classify_no_escalation_if_default_is_sonnet():
    provider = make_provider(default_model="claude-sonnet-4-6")
    provider._client.messages.create.return_value = make_message("Contrato", 0.3)
    provider.classify("texto", CATEGORIES)
    assert provider._client.messages.create.call_count == 1


# --- categoria inválida → Outro ---

def test_classify_invalid_category_returns_outro():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Fatura", 0.8)
    result = provider.classify("texto", CATEGORIES)
    assert result.category == "Outro"


def test_classify_missing_category_key_returns_outro():
    provider = make_provider()
    msg = MagicMock()
    msg.content[0].text = json.dumps({"confidence": 0.7})
    msg.usage.input_tokens = 100
    msg.usage.output_tokens = 50
    provider._client.messages.create.return_value = msg
    result = provider.classify("texto", CATEGORIES)
    assert result.category == "Outro"


# --- respostas não-JSON ---

def test_classify_non_json_returns_outro_zero_confidence():
    provider = make_provider()
    msg = MagicMock()
    msg.content[0].text = "Desculpe, não consigo classificar isso."
    msg.usage.input_tokens = 100
    msg.usage.output_tokens = 20
    provider._client.messages.create.return_value = msg
    result = provider.classify("texto", CATEGORIES)
    assert result.category == "Outro"
    assert result.confidence == 0.0


def test_classify_json_embedded_in_text():
    provider = make_provider()
    msg = MagicMock()
    msg.content[0].text = 'Claro! {"category": "Contrato", "confidence": 0.85, "extracted_fields": {}} Pronto.'
    msg.usage.input_tokens = 100
    msg.usage.output_tokens = 50
    provider._client.messages.create.return_value = msg
    result = provider.classify("texto", CATEGORIES)
    assert result.category == "Contrato"
    assert result.confidence == 0.85


def test_classify_partial_json_returns_outro():
    provider = make_provider()
    msg = MagicMock()
    msg.content[0].text = "resposta com {chave: sem_aspas} inválida"
    msg.usage.input_tokens = 100
    msg.usage.output_tokens = 20
    provider._client.messages.create.return_value = msg
    result = provider.classify("texto", CATEGORIES)
    assert result.category == "Outro"


# --- confidence clamping ---

def test_classify_confidence_clamped_above_one():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Contrato", 1.5)
    result = provider.classify("texto", CATEGORIES)
    assert result.confidence == 1.0


def test_classify_confidence_clamped_below_zero():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Contrato", -0.2)
    result = provider.classify("texto", CATEGORIES)
    assert result.confidence == 0.0


# --- extracted_fields normalizados para str ---

def test_classify_extracted_fields_coerced_to_str():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message(
        "Nota Fiscal", 0.9, {"valor_total": 3300.0, "numero": 123}
    )
    result = provider.classify("texto", CATEGORIES)
    assert result.extracted_fields["valor_total"] == "3300.0"
    assert result.extracted_fields["numero"] == "123"


# --- custo ---

def test_calculate_cost_haiku_criterion_4():
    """1000 input + 200 output para haiku: (1000*0.80 + 200*4.00) / 1M = 0.00160000"""
    provider = make_provider()
    cost = provider.calculate_cost(1000, 200, "claude-haiku-4-5")
    assert cost == Decimal("0.00160000")


def test_calculate_cost_sonnet():
    provider = make_provider()
    cost = provider.calculate_cost(1000, 200, "claude-sonnet-4-6")
    expected = (Decimal("3.00") * 1000 / Decimal(1_000_000) +
                Decimal("15.00") * 200 / Decimal(1_000_000)).quantize(Decimal("0.00000001"))
    assert cost == expected


def test_calculate_cost_defaults_to_default_model():
    provider = make_provider(default_model="claude-haiku-4-5")
    cost_explicit = provider.calculate_cost(500, 100, "claude-haiku-4-5")
    cost_default = provider.calculate_cost(500, 100)
    assert cost_explicit == cost_default


def test_calculate_cost_unknown_model_falls_back_to_haiku():
    provider = make_provider()
    cost = provider.calculate_cost(1000, 200, "claude-unknown-9-9")
    assert cost == provider.calculate_cost(1000, 200, "claude-haiku-4-5")


def test_calculate_cost_non_zero():
    provider = make_provider()
    assert provider.calculate_cost(1000, 500) > Decimal("0.00")


def test_classify_cost_in_result():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Nota Fiscal", 0.9, input_tokens=1000, output_tokens=200)
    result = provider.classify("texto", CATEGORIES)
    expected = provider.calculate_cost(1000, 200, "claude-haiku-4-5")
    assert result.cost_usd == expected


# --- provider_name ---

def test_provider_name_haiku():
    assert make_provider().provider_name == "claude-haiku-4-5"


def test_provider_name_sonnet():
    assert make_provider("claude-sonnet-4-6").provider_name == "claude-sonnet-4-6"


def test_provider_name_no_double_prefix():
    name = make_provider().provider_name
    assert not name.startswith("claude-claude-")


# --- prompt carregado de arquivo ---

def test_prompt_loaded_from_file():
    from pathlib import Path
    provider = make_provider()
    prompt_file = Path("prompts/classify_v1.txt")
    assert prompt_file.exists(), "prompts/classify_v1.txt deve existir"
    assert provider._prompt_template == prompt_file.read_text()


def test_prompt_contains_categories():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Outro", 0.1)
    provider.classify("texto", ["Cat A", "Cat B"])
    prompt_sent = provider._client.messages.create.call_args.kwargs["messages"][0]["content"]
    assert "Cat A" in prompt_sent
    assert "Cat B" in prompt_sent


def test_prompt_contains_document_text():
    provider = make_provider()
    provider._client.messages.create.return_value = make_message("Outro", 0.1)
    provider.classify("TEXTO ÚNICO DO DOCUMENTO 12345", CATEGORIES)
    prompt_sent = provider._client.messages.create.call_args.kwargs["messages"][0]["content"]
    assert "TEXTO ÚNICO DO DOCUMENTO 12345" in prompt_sent


# --- _parse_json estático ---

def test_parse_json_valid_json():
    data = ClaudeProvider._parse_json('{"category": "X", "confidence": 0.5, "extracted_fields": {}}')
    assert data["category"] == "X"


def test_parse_json_embedded():
    data = ClaudeProvider._parse_json('texto antes {"category": "X"} texto depois')
    assert data["category"] == "X"


def test_parse_json_invalid_returns_fallback():
    data = ClaudeProvider._parse_json("isso não é json nenhum")
    assert data == {"category": "Outro", "confidence": 0.0, "extracted_fields": {}}
