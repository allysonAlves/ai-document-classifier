# Spec 13 — CI/CD (GitHub Actions)

## Objetivo

Pipeline de CI/CD no GitHub Actions:
`lint (Ruff)` → `testes unitários` → `build do artefato Lambda` → `deploy Terraform` (apenas com aprovação manual).

## Pré-requisitos

- spec-12 (suite de testes completa)
- spec-06 (Terraform configurado)
- Repositório no GitHub com secrets configurados

## Estrutura de Arquivos

```
.github/
  workflows/
    ci.yml               # lint + testes (em todo PR e push)
    deploy.yml           # deploy para AWS (manual, com aprovação)
  CODEOWNERS             # opcional — quem aprova PRs
.ruff.toml               # ou configuração em pyproject.toml
```

## Workflow de CI (.github/workflows/ci.yml)

```yaml
name: CI

on:
  push:
    branches: [main, "feature/**"]
  pull_request:
    branches: [main]

jobs:
  lint:
    name: Lint (Ruff)
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/ruff-action@v1
        with:
          args: "check src/ tests/"
      - uses: astral-sh/ruff-action@v1
        with:
          args: "format --check src/ tests/"

  test:
    name: Unit Tests
    runs-on: ubuntu-latest
    needs: lint
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip

      - name: Install dependencies
        run: pip install -e ".[dev]"

      - name: Run unit tests
        run: pytest tests/unit/ -v --tb=short --junitxml=test-results.xml

      - name: Upload test results
        uses: actions/upload-artifact@v4
        if: always()
        with:
          name: test-results
          path: test-results.xml

  coverage:
    name: Coverage Check
    runs-on: ubuntu-latest
    needs: test
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
      - run: pip install -e ".[dev]"
      - name: Check coverage >= 80%
        run: |
          pytest tests/unit/ --cov=src --cov-fail-under=80 \
            --cov-report=term-missing --no-header -q
```

## Workflow de Deploy (.github/workflows/deploy.yml)

```yaml
name: Deploy

on:
  workflow_dispatch:
    inputs:
      environment:
        description: "Ambiente de deploy"
        required: true
        type: choice
        options: [staging, production]
      llm_provider:
        description: "Provider de IA"
        required: true
        type: choice
        default: ollama
        options: [ollama, claude]

jobs:
  plan:
    name: Terraform Plan
    runs-on: ubuntu-latest
    environment: ${{ github.event.inputs.environment }}
    steps:
      - uses: actions/checkout@v4

      - uses: hashicorp/setup-terraform@v3
        with:
          terraform_version: "1.8"

      - name: Configure AWS credentials
        uses: aws-actions/configure-aws-credentials@v4
        with:
          aws-access-key-id: ${{ secrets.AWS_ACCESS_KEY_ID }}
          aws-secret-access-key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
          aws-region: us-east-1

      - name: Terraform Init
        working-directory: terraform/
        run: terraform init

      - name: Terraform Format Check
        working-directory: terraform/
        run: terraform fmt -check

      - name: Terraform Validate
        working-directory: terraform/
        run: terraform validate

      - name: Terraform Plan
        working-directory: terraform/
        run: |
          terraform plan \
            -var="use_localstack=false" \
            -var="environment=${{ github.event.inputs.environment }}" \
            -var="llm_provider=${{ github.event.inputs.llm_provider }}" \
            -out=tfplan
        env:
          TF_VAR_anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}

      - name: Upload plan artifact
        uses: actions/upload-artifact@v4
        with:
          name: tfplan-${{ github.event.inputs.environment }}
          path: terraform/tfplan

  apply:
    name: Terraform Apply (Aprovação Manual)
    runs-on: ubuntu-latest
    needs: plan
    environment:
      name: ${{ github.event.inputs.environment }}
      # Requer aprovação manual configurada no GitHub: Settings → Environments
    steps:
      - uses: actions/checkout@v4

      - uses: hashicorp/setup-terraform@v3
        with:
          terraform_version: "1.8"

      - name: Configure AWS credentials
        uses: aws-actions/configure-aws-credentials@v4
        with:
          aws-access-key-id: ${{ secrets.AWS_ACCESS_KEY_ID }}
          aws-secret-access-key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}
          aws-region: us-east-1

      - name: Download plan
        uses: actions/download-artifact@v4
        with:
          name: tfplan-${{ github.event.inputs.environment }}
          path: terraform/

      - name: Terraform Apply
        working-directory: terraform/
        run: terraform apply tfplan
        env:
          TF_VAR_anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}

      - name: Show outputs
        working-directory: terraform/
        run: terraform output
```

## Secrets Necessários no GitHub

| Secret | Descrição | Quando necessário |
|--------|-----------|-------------------|
| `AWS_ACCESS_KEY_ID` | Credencial AWS para Terraform | Deploy |
| `AWS_SECRET_ACCESS_KEY` | Credencial AWS para Terraform | Deploy |
| `ANTHROPIC_API_KEY` | API Key Claude | Deploy com `llm_provider=claude` |

## Ambientes GitHub (Settings → Environments)

- **staging**: sem aprovação obrigatória (deploy automático após plan)
- **production**: aprovação obrigatória por pelo menos 1 reviewer

## Critérios de Aceite

1. Push em qualquer branch dispara `lint` + `unit tests`
2. PR para `main` bloqueia merge se lint ou testes falham
3. Deploy só disponível via `workflow_dispatch` (manual)
4. Step de `apply` requer aprovação manual (configurado no GitHub Environment)
5. Cobertura de testes < 80% falha o CI
6. `terraform fmt -check` falha o CI se houver arquivos mal formatados
7. Secrets nunca aparecem nos logs (usar `${{ secrets.X }}`, não `echo`)
8. Após deploy bem-sucedido, `terraform output` é exibido no log

## Configuração de Branch Protection (README instrução)

Após criar o repositório, configurar em Settings → Branches → main:
- Require status checks: `lint`, `test`, `coverage`
- Require branches to be up to date before merging
- Do not allow bypassing the above settings
