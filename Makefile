VENV := .venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip

.PHONY: setup venv fixtures up down test test-unit test-integration lint format coverage seed

setup: venv fixtures

venv:
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip --quiet
	$(PIP) install -e ".[dev]"
	@echo "Venv criado em $(VENV). Ative com: source $(VENV)/bin/activate"

fixtures:
	$(PYTHON) scripts/generate_fixtures.py

up:
	docker compose up --build -d
	@echo ""
	@echo "Aguardando serviços ficarem prontos..."
	@docker compose wait api 2>/dev/null || true
	@echo ""
	@echo "Serviços disponíveis:"
	@echo "  API:        http://localhost:8000"
	@echo "  LocalStack: http://localhost:4566"
	@echo "  Ollama:     http://localhost:11434"

down:
	docker compose down -v

logs:
	docker compose logs -f

seed:
	bash scripts/seed_localstack.sh

test: test-unit

test-unit:
	$(PYTHON) -m pytest tests/unit/ -v

test-integration:
	$(PYTHON) -m pytest tests/integration/ -v -m integration

coverage:
	$(PYTHON) -m pytest tests/unit/ --cov=src --cov-report=term-missing --cov-report=html
	@echo ""
	@echo "Relatório HTML: htmlcov/index.html"

lint:
	$(VENV)/bin/ruff check src/ tests/
	$(VENV)/bin/ruff format --check src/ tests/

format:
	$(VENV)/bin/ruff format src/ tests/
	$(VENV)/bin/ruff check --fix src/ tests/
