import os

from src.providers.base import LLMProvider, OCRProvider


def get_llm_provider() -> LLMProvider:
    provider = os.environ.get("LLM_PROVIDER", "ollama")
    if provider == "claude":
        from src.providers.claude_provider import ClaudeProvider
        return ClaudeProvider(api_key=_get_required_env("ANTHROPIC_API_KEY"))
    if provider == "ollama":
        from src.providers.ollama_provider import OllamaProvider
        return OllamaProvider(
            base_url=os.environ.get("OLLAMA_URL", "http://ollama:11434"),
            model=os.environ.get("OLLAMA_MODEL", "llama3.2"),
        )
    raise ValueError(f"LLM_PROVIDER inválido: {provider!r}. Use 'ollama' ou 'claude'.")


def get_ocr_provider() -> OCRProvider:
    provider = os.environ.get("OCR_PROVIDER", "mock")
    if provider == "textract":
        from src.providers.textract_provider import TextractOCRProvider
        return TextractOCRProvider()
    if provider == "mock":
        from src.providers.mock_provider import MockOCRProvider
        fixtures_path = os.environ.get("FIXTURES_PATH", "tests/fixtures")
        return MockOCRProvider(fixtures_path=fixtures_path)
    raise ValueError(f"OCR_PROVIDER inválido: {provider!r}. Use 'textract' ou 'mock'.")


def _get_required_env(key: str) -> str:
    value = os.environ.get(key, "").strip()
    if not value:
        raise OSError(f"Variável de ambiente obrigatória não definida: {key}")
    return value
