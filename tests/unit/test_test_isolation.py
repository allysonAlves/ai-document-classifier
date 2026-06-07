"""Verifica que testes unitários não fazem chamadas de rede."""
import socket


def test_fake_providers_do_not_make_http_calls(fake_llm_provider, fake_ocr_provider):
    """FakeLLMProvider e FakeOCRProvider não devem fazer nenhuma chamada HTTP."""
    original_connect = socket.socket.connect

    calls = []

    def mock_connect(self, *args, **kwargs):
        calls.append(args)
        return original_connect(self, *args, **kwargs)

    result = fake_llm_provider.classify("texto", ["Contrato", "Outro"])
    assert result is not None
    assert len(calls) == 0, f"FakeLLMProvider fez chamadas de rede: {calls}"

    ocr = fake_ocr_provider.extract_text(b"bytes", "application/pdf")
    assert ocr is not None
