# AI Document Classifier

API serverless que classifica documentos fiscais e jurídicos usando OCR + LLM, com suporte a dois providers de IA intercambiáveis: **Ollama** (local, gratuito) e **Claude** (Anthropic, produção). O diferencial é o relatório comparativo de custo e qualidade entre os dois providers — zero vs centavos por documento, visível em tempo real.

## O que faz

Você envia um PDF ou imagem. A API extrai o texto (OCR), classifica o documento (LLM) e retorna:

```json
{
  "job_id": "3f8a1c2e-...",
  "status": "completed",
  "category": "Nota Fiscal",
  "confidence": 0.94,
  "extracted_fields": {
    "numero": "000123456",
    "cnpj": "12.345.678/0001-99",
    "valor_total": "R$ 3.300,00"
  },
  "llm_provider": "claude-haiku-4-5",
  "cost_usd": "0.00015240",
  "cost_breakdown": {
    "ocr": "0.00150000",
    "llm": "0.00015240",
    "total": "0.00165240"
  }
}
```

Com Ollama, o campo `cost_usd` é `"0.00000000"`. O endpoint `GET /metrics` mostra os dois lado a lado.

## Arquitetura

```mermaid
flowchart TD
    Client([Cliente HTTP]) --> APIGW[API Gateway v2]

    subgraph AWS Lambda
        APIGW -->|POST /documents| UL[Upload Handler]
        APIGW -->|GET /jobs/\{id\}| QL[Query Handler]
        APIGW -->|GET /jobs| QL
        APIGW -->|GET /metrics| ML[Metrics Handler]
    end

    UL -->|1. armazena PDF| S3D[(S3 — documentos)]
    UL -->|2. cria job PENDING| DDB[(DynamoDB — jobs)]
    UL -->|3. enfileira| SQS[SQS]

    SQS -->|trigger| PL[Processor Lambda]

    subgraph Pipeline de Classificação
        PL --> OCR{OCR Provider}
        OCR -->|Textract| Textract[AWS Textract]
        OCR -->|mock| Mock[MockOCR]
        PL --> LLM{LLM Provider}
        LLM -->|ollama| Ollama[Ollama local]
        LLM -->|claude| Claude[Claude API]
    end

    PL -->|salva resultado| S3R[(S3 — resultados)]
    PL -->|atualiza job COMPLETED| DDB
    PL -->|notifica| SNS[SNS]

    QL --> DDB
    ML --> DDB

    style Ollama fill:#4CAF50,color:#fff
    style Claude fill:#7C3AED,color:#fff
    style Mock fill:#888,color:#fff
    style Textract fill:#FF9800,color:#fff
```

## Stack

| Camada | Tecnologia |
|--------|-----------|
| Linguagem | Python 3.12+ |
| Validação | Pydantic v2 |
| LLM local | Ollama (`llama3.2`) |
| LLM produção | Claude Haiku 4.5 / Sonnet 4.6 (escalada por confiança) |
| OCR produção | AWS Textract |
| Compute | AWS Lambda (3 funções) |
| Fila | AWS SQS |
| Banco | AWS DynamoDB |
| Storage | AWS S3 |
| Notificações | AWS SNS |
| API | AWS API Gateway v2 (HTTP API) |
| Infra como código | Terraform |
| Dev local | LocalStack + Docker Compose |
| Testes | Pytest + Moto |
| Lint | Ruff |
| CI/CD | GitHub Actions |

## Início rápido

### Pré-requisitos

- Docker e Docker Compose
- Python 3.12+
- `make`

### Subir o ambiente local

```bash
# Clonar e instalar dependências Python
git clone <repo>
cd ai-document-classifier
make setup

# Subir LocalStack + Ollama + API
make up

# Inicializar infra no LocalStack e baixar modelo Ollama
make seed
```

O `make seed` provisiona S3, DynamoDB, SQS e SNS no LocalStack e faz pull do modelo `llama3.2` no Ollama. Na primeira execução pode levar alguns minutos.

### Verificar que tudo está rodando

```bash
# API
curl http://localhost:8000/health

# LocalStack
curl http://localhost:4566/_localstack/health

# Ollama
curl http://localhost:11434/api/tags
```

## Uso da API

### Enviar um documento

```bash
curl -X POST http://localhost:8000/documents \
  -F "file=@nota_fiscal.pdf"
```

```json
{
  "job_id": "3f8a1c2e-4b5d-6e7f-8a9b-0c1d2e3f4a5b",
  "status": "pending",
  "filename": "nota_fiscal.pdf",
  "message": "Documento recebido. Processamento iniciado."
}
```

### Consultar resultado

```bash
curl http://localhost:8000/jobs/3f8a1c2e-4b5d-6e7f-8a9b-0c1d2e3f4a5b
```

```json
{
  "job_id": "3f8a1c2e-4b5d-6e7f-8a9b-0c1d2e3f4a5b",
  "status": "completed",
  "category": "Nota Fiscal",
  "confidence": 0.94,
  "extracted_fields": {
    "numero": "000123456",
    "cnpj": "12.345.678/0001-99",
    "valor_total": "R$ 3.300,00"
  },
  "llm_provider": "ollama",
  "cost_usd": "0.00000000"
}
```

### Listar jobs com filtros

```bash
# Filtrar por status e provider, com paginação
curl "http://localhost:8000/jobs?status=completed&provider=ollama&limit=20"
```

```json
{
  "jobs": [...],
  "count": 20,
  "next_token": "eyJqb2JfaWQiOiAiYWJjIn0="
}
```

### Relatório de métricas comparativas

```bash
curl "http://localhost:8000/metrics?period_days=30"
```

```json
{
  "period": "last_30_days",
  "total_jobs": 142,
  "total_cost_usd": "0.00342180",
  "by_provider": {
    "ollama": {
      "total_jobs": 120,
      "total_cost_usd": "0.00000000",
      "avg_cost_usd": "0.00000000",
      "avg_latency_ms": 3200,
      "p50_latency_ms": 2800,
      "p95_latency_ms": 6100,
      "categories": {
        "Nota Fiscal": 45,
        "Contrato": 32,
        "Comprovante de Pagamento": 28
      }
    },
    "claude-haiku-4-5": {
      "total_jobs": 22,
      "total_cost_usd": "0.00342180",
      "avg_cost_usd": "0.00015554",
      "avg_latency_ms": 1200,
      "p50_latency_ms": 1050,
      "p95_latency_ms": 2300,
      "categories": {
        "Nota Fiscal": 8,
        "Contrato": 7,
        "Comprovante de Pagamento": 5
      }
    }
  },
  "cost_comparison": {
    "ollama_equivalent_cost": "0.00000000",
    "claude_equivalent_cost": "0.02208820",
    "savings_pct": "100.00",
    "note": "Usando Ollama, você teria economizado $0.02208820 neste período"
  }
}
```

## Categorias suportadas

- Contrato
- Nota Fiscal
- Comprovante de Pagamento
- Identidade
- Extrato Bancário
- Outro

## Desenvolvimento

### Variáveis de ambiente relevantes

| Variável | Padrão | Opções |
|----------|--------|--------|
| `LLM_PROVIDER` | `ollama` | `ollama`, `claude` |
| `OCR_PROVIDER` | `mock` | `mock`, `textract` |
| `ANTHROPIC_API_KEY` | — | Obrigatório se `LLM_PROVIDER=claude` |
| `OLLAMA_URL` | `http://ollama:11434` | URL do servidor Ollama |

### Trocar de provider sem reiniciar

```bash
# Usar Claude em vez de Ollama
LLM_PROVIDER=claude ANTHROPIC_API_KEY=sk-ant-... python -m src.app

# Usar Textract em vez do mock
OCR_PROVIDER=textract python -m src.app
```

### Escalada automática de modelo

O `ClaudeProvider` começa com `claude-haiku-4-5` (mais barato). Se a confiança na classificação for menor que 0.7, ele automaticamente reprocessa com `claude-sonnet-4-6` e registra o custo extra. O campo `llm_provider` no resultado indica se houve escalada: `"claude-sonnet-4-6 (escalado de claude-haiku-4-5)"`.

## Testes

```bash
# Testes unitários (sem Docker, sem credenciais AWS)
make test

# Com cobertura
make coverage
# → Relatório HTML em htmlcov/index.html

# Apenas lint
make lint

# Testes de integração (requer make up antes)
make test-integration
```

```
223 testes unitários
96% de cobertura em src/providers/ e src/lambdas/
```

Os testes unitários usam `FakeLLMProvider` e `FakeOCRProvider` — nenhuma chamada de rede real. AWS é mockada com Moto.

## Deploy na AWS

> **Atenção:** o deploy gera custos reais. Execute `terraform destroy` imediatamente após o uso.

O deploy é feito via GitHub Actions com aprovação manual antes do `apply`:

1. Vá em **Actions → Deploy → Run workflow**
2. Selecione `environment` (staging ou production) e `llm_provider`
3. Aguarde o Terraform Plan ser gerado e aprovado
4. O Apply só executa após aprovação manual (configurada em Settings → Environments)

### Configurar secrets no GitHub

| Secret | Descrição |
|--------|-----------|
| `AWS_ACCESS_KEY_ID` | Credencial AWS |
| `AWS_SECRET_ACCESS_KEY` | Credencial AWS |
| `ANTHROPIC_API_KEY` | Só necessário com `llm_provider=claude` |

### Deploy manual

```bash
cd terraform/

terraform init
terraform plan -var="use_localstack=false" -var="llm_provider=ollama"
# Revisar o plano antes de continuar
terraform apply
```

## Decisões de design

**Provider pattern como núcleo** — `LLMProvider` e `OCRProvider` são ABCs. O Processor Lambda não sabe qual implementação está rodando, o que permite trocar de Ollama para Claude mudando uma variável de ambiente e sem alterar código de negócio.

**Custo como feature de primeira classe** — todo job registra custo no DynamoDB, incluindo `$0.00` para Ollama. O endpoint `/metrics` existe especificamente para tornar a diferença de custo/qualidade visível e mensurável.

**Escalada por confiança** — usar sempre o modelo mais caro seria simples; usar sempre o mais barato comprometeria qualidade. A escalada automática haiku→sonnet quando `confidence < 0.7` equilibra os dois objetivos e registra o custo adicional separadamente.

**Testabilidade sem infra** — `FakeLLMProvider` e `FakeOCRProvider` são implementações determinísticas que retornam resultados fixos. Permitem 223 testes unitários sem Docker, Ollama, ou credenciais AWS.
