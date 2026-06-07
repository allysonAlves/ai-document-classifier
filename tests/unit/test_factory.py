import os
from unittest.mock import patch

import pytest

from src.providers.factory import get_llm_provider, get_ocr_provider
from src.providers.mock_provider import MockOCRProvider
from src.providers.ollama_provider import OllamaProvider


def test_get_llm_provider_defaults_to_ollama():
    with patch.dict(os.environ, {"LLM_PROVIDER": "ollama"}):
        provider = get_llm_provider()
    assert isinstance(provider, OllamaProvider)


def test_get_llm_provider_ollama_uses_env_url():
    with patch.dict(os.environ, {"LLM_PROVIDER": "ollama", "OLLAMA_URL": "http://custom:11434"}):
        provider = get_llm_provider()
    assert isinstance(provider, OllamaProvider)
    assert provider._base_url == "http://custom:11434"


def test_get_llm_provider_ollama_uses_env_model():
    with patch.dict(os.environ, {"LLM_PROVIDER": "ollama", "OLLAMA_MODEL": "mistral"}):
        provider = get_llm_provider()
    assert provider._model == "mistral"


def test_get_llm_provider_claude_requires_api_key():
    env = {"LLM_PROVIDER": "claude"}
    with patch.dict(os.environ, env, clear=True):
        with pytest.raises(EnvironmentError, match="ANTHROPIC_API_KEY"):
            get_llm_provider()


def test_get_llm_provider_invalid_raises_value_error():
    with patch.dict(os.environ, {"LLM_PROVIDER": "openai"}):
        with pytest.raises(ValueError, match="LLM_PROVIDER inválido"):
            get_llm_provider()


def test_get_llm_provider_invalid_error_mentions_valid_options():
    with patch.dict(os.environ, {"LLM_PROVIDER": "gpt4"}):
        with pytest.raises(ValueError, match="ollama"):
            get_llm_provider()


def test_get_ocr_provider_defaults_to_mock():
    with patch.dict(os.environ, {"OCR_PROVIDER": "mock"}):
        provider = get_ocr_provider()
    assert isinstance(provider, MockOCRProvider)


def test_get_ocr_provider_mock_uses_fixtures_path():
    with patch.dict(os.environ, {"OCR_PROVIDER": "mock", "FIXTURES_PATH": "/custom/fixtures"}):
        provider = get_ocr_provider()
    assert str(provider._fixtures_path) == "/custom/fixtures"


def test_get_ocr_provider_invalid_raises_value_error():
    with patch.dict(os.environ, {"OCR_PROVIDER": "tesseract"}):
        with pytest.raises(ValueError, match="OCR_PROVIDER inválido"):
            get_ocr_provider()


def test_get_llm_provider_claude_whitespace_key_raises():
    env = {"LLM_PROVIDER": "claude", "ANTHROPIC_API_KEY": "   "}
    with patch.dict(os.environ, env, clear=True):
        with pytest.raises(EnvironmentError, match="ANTHROPIC_API_KEY"):
            get_llm_provider()
