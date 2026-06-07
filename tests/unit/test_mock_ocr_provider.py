from decimal import Decimal

from src.providers.mock_provider import MockOCRProvider


def test_mock_returns_fixture_text(tmp_path):
    pdf_bytes = b"fake pdf content"
    (tmp_path / "doc.pdf").write_bytes(pdf_bytes)
    (tmp_path / "doc.txt").write_text("Texto da fixture para testes.")

    provider = MockOCRProvider(fixtures_path=str(tmp_path))
    result = provider.extract_text(pdf_bytes, "application/pdf")
    assert result.text == "Texto da fixture para testes."
    assert result.cost_usd == Decimal("0.00")
    assert result.provider == "mock"


def test_mock_returns_default_text_for_unknown_document():
    provider = MockOCRProvider(fixtures_path="/tmp/nonexistent")
    result = provider.extract_text(b"unknown bytes", "application/pdf")
    assert result.text != ""
    assert result.cost_usd == Decimal("0.00")


def test_mock_page_count_is_one():
    provider = MockOCRProvider(fixtures_path="/tmp/nonexistent")
    result = provider.extract_text(b"any", "application/pdf")
    assert result.page_count == 1


def test_mock_cost_always_zero(tmp_path):
    pdf_bytes = b"some pdf"
    (tmp_path / "doc.pdf").write_bytes(pdf_bytes)
    (tmp_path / "doc.txt").write_text("texto")
    provider = MockOCRProvider(fixtures_path=str(tmp_path))

    assert provider.extract_text(pdf_bytes, "application/pdf").cost_usd == Decimal("0.00")
    assert provider.extract_text(b"outra coisa", "application/pdf").cost_usd == Decimal("0.00")


def test_mock_fixture_hash_matches_pdf_bytes(tmp_path):
    pdf_bytes = b"conteudo especifico"
    (tmp_path / "doc.pdf").write_bytes(pdf_bytes)
    (tmp_path / "doc.txt").write_text("conteudo correto")

    provider = MockOCRProvider(fixtures_path=str(tmp_path))
    result = provider.extract_text(pdf_bytes, "application/pdf")
    assert result.text == "conteudo correto"


def test_mock_different_bytes_returns_default(tmp_path):
    (tmp_path / "doc.pdf").write_bytes(b"bytes originais")
    (tmp_path / "doc.txt").write_text("fixture text")

    provider = MockOCRProvider(fixtures_path=str(tmp_path))
    result = provider.extract_text(b"bytes diferentes", "application/pdf")
    assert result.text != "fixture text"


def test_mock_ignores_txt_without_matching_pdf(tmp_path):
    (tmp_path / "orphan.txt").write_text("texto sem PDF")
    provider = MockOCRProvider(fixtures_path=str(tmp_path))
    assert len(provider._fixtures) == 0


def test_mock_loads_multiple_fixtures(tmp_path):
    for name in ["a", "b", "c"]:
        (tmp_path / f"{name}.pdf").write_bytes(f"pdf {name}".encode())
        (tmp_path / f"{name}.txt").write_text(f"texto {name}")

    provider = MockOCRProvider(fixtures_path=str(tmp_path))
    assert len(provider._fixtures) == 3


def test_mock_default_text_is_non_empty_string():
    provider = MockOCRProvider(fixtures_path="/tmp/nonexistent")
    text = provider._default_text()
    assert isinstance(text, str)
    assert len(text) > 0


def test_mock_provider_name():
    assert MockOCRProvider().provider_name == "mock"


def test_mock_result_is_valid_pydantic(tmp_path):
    from src.providers.base import OCRResult
    provider = MockOCRProvider(fixtures_path=str(tmp_path))
    result = provider.extract_text(b"bytes", "application/pdf")
    assert isinstance(result, OCRResult)
    assert result.model_dump() is not None
