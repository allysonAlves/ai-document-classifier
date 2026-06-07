# Project Definition: AI Document Classifier API

## Visão Geral

API serverless que recebe documentos (PDF, imagem), extrai texto via OCR e classifica automaticamente
usando LLM. O diferencial arquitetural é uma camada de abstração de provider de IA com duas
implementações: Ollama (local, gratuito) e Claude API (produção). Inclui rastreamento de custo
por request e infraestrutura completa em Terraform.

**Repositório sugerido:** `ai-doc-classifier`

## Objetivo de Portfolio

Demonstra as duas skills mais valorizadas agora: IA generativa + cloud serverless.
O diferencial é o **provider pattern para LLMs** — abstração que permite trocar o modelo sem
mudar a lógica de negócio, padrão usado em sistemas enterprise que precisam de flexibilidade
entre provedores. Também mostra maturidade: saber quando usar modelo local vs API paga.

## Estratégia de Deploy e Custo

**Custo de manter no ar: $0/mês.**

O projeto usa Ollama como provider local — respostas de IA reais, sem mock, sem API key, sem custo.

| `LLM_PROVIDER` | `OCR_PROVIDER` | Custo | Quando usar |
|----------------|----------------|-------|-------------|
| `ollama` | `mock` | $0 | Desenvolvimento e demo padrão |
| `ollama` | `textract` | ~$0.01/100 pág | Testar OCR real sem custo de IA |
| `claude` | `textract` | real | Gravação do demo de produção |

**Estratégia de demo:**
- Desenvolvimento e testes: Ollama + LocalStack (custo zero, respostas reais de IA)
- Qualquer pessoa clona e roda com `docker compose up` sem nenhuma chave de API
- Demo gravado para o README: trocar para `LLM_PROVIDER=claude` uma vez, gravar vídeo, `terraform destroy`

## Tech Stack

- **Runtime:** Python 3.12 (Lambda)
- **OCR:** AWS Textract (prod) ou provider mock (dev)
- **IA local:** Ollama com modelo `llama3.2` ou `mistral` — sem custo, sem conta
- **IA produção:** Claude API (Anthropic) — claude-haiku-4-5 por padrão
- **Abstração:** `LLMProvider` (interface) com `OllamaProvider` e `ClaudeProvider`
- **Storage:** S3 (documentos + resultados)
- **Banco:** DynamoDB (histórico de classificações + métricas de custo)
- **API:** API Gateway HTTP
- **Autenticação:** API Key via API Gateway
- **Emulação local:** LocalStack (S3, DynamoDB, SQS, SNS)
- **IaC:** Terraform (variável `use_localstack` para alternar dev/prod)
- **Observabilidade:** CloudWatch Logs + métricas customizadas (custo/request, latência por etapa)
- **CI/CD:** GitHub Actions
- **Testes:** Pytest + Moto (mock AWS)

## Arquitetura

```
[Cliente]
    → [API Gateway HTTP]
        → [Lambda: upload-handler] → [S3: raw-documents/]
                                   → [DynamoDB: job criado]
                                   → [SQS: processing-queue]

[SQS: processing-queue]
    → [Lambda: processor]
        → [OCRProvider.extract_text()]   ← TextractOCRProvider | MockOCRProvider
        → [LLMProvider.classify()]       ← OllamaProvider | ClaudeProvider
        → [S3: results/]
        → [DynamoDB: job atualizado]     (status, provider usado, custo, latência)
        → [SNS: job-complete]

[Lambda: query-handler]   ← GET /jobs/{id} e GET /jobs
[Lambda: metrics-handler] ← GET /metrics (custo, latência, distribuição por provider)
```

## Provider Pattern (núcleo arquitetural)

```python
# Interface comum — a lógica de negócio só conhece isso
class LLMProvider(ABC):
    @abstractmethod
    def classify(self, text: str, categories: list[str]) -> ClassificationResult:
        ...

    @abstractmethod
    def cost_per_request(self, input_tokens: int, output_tokens: int) -> Decimal:
        ...

# Implementações
class OllamaProvider(LLMProvider):   # local, $0.00/request
    ...

class ClaudeProvider(LLMProvider):   # produção, custo real por token
    ...

# Seleção via variável de ambiente
def get_llm_provider() -> LLMProvider:
    provider = os.environ.get("LLM_PROVIDER", "ollama")
    if provider == "claude":
        return ClaudeProvider(api_key=get_secret("ANTHROPIC_API_KEY"))
    return OllamaProvider(base_url=os.environ.get("OLLAMA_URL", "http://ollama:11434"))
```

O mesmo padrão se aplica para OCR: `OCRProvider` com `TextractOCRProvider` e `MockOCRProvider`.

## Categorias de Classificação (exemplo)

O prompt do LLM classifica documentos em categorias configuráveis via DynamoDB:
- Contrato | Nota Fiscal | Comprovante de Pagamento | Identidade | Extrato Bancário | Outro

Campos extraídos variam por categoria (configurável, não hardcoded).
O mesmo prompt funciona em Ollama e Claude — diferença está só na qualidade e no custo.

## Features por Spec

1. **spec-01-local-dev** — Docker Compose: LocalStack + Ollama (com pull automático do modelo) + script de seed + documentos de exemplo em `/tests/fixtures/`
2. **spec-02-provider-abstraction** — Interfaces `LLMProvider` e `OCRProvider`, fábrica por variável de ambiente, testes unitários com provider fake
3. **spec-03-ollama-provider** — `OllamaProvider`: prompt de classificação, parsing do JSON, retry, custo fixo $0.00
4. **spec-04-claude-provider** — `ClaudeProvider`: mesmo contrato, escalada haiku→sonnet por confiança, cálculo de custo por token
5. **spec-05-mock-ocr-provider** — `MockOCRProvider` retorna texto de fixtures; `TextractOCRProvider` chama Textract real
6. **spec-06-infra-base** — Terraform: S3, DynamoDB, SQS, SNS, IAM roles, API Gateway (variável `use_localstack`)
7. **spec-07-upload-lambda** — Recebe multipart/form-data, valida arquivo, salva no S3, cria job no DynamoDB, enfileira no SQS
8. **spec-08-processor-lambda** — Orquestra `OCRProvider` → `LLMProvider` → salva resultado; registra provider usado e custo
9. **spec-09-cost-tracking** — Cálculo de custo por request por provider, armazenado no DynamoDB; relatório comparativo Ollama vs Claude
10. **spec-10-query-lambda** — GET /jobs/{id}, GET /jobs com filtros (por provider, por categoria, por status) e paginação
11. **spec-11-metrics-lambda** — Métricas: custo total, custo médio/request por provider, latência p50/p95, distribuição de categorias
12. **spec-12-tests** — Testes unitários com providers fake + Moto; integração marcada com `@pytest.mark.integration`
13. **spec-13-cicd** — GitHub Actions: lint (Ruff) → testes unitários → deploy Terraform apenas com aprovação manual

## Prompt Engineering

O prompt de classificação deve ser idêntico para ambos os providers — a diferença de qualidade
entre Ollama e Claude deve ser visível e documentada, não escondida:

- **Estruturado:** retornar JSON `{ "category": str, "confidence": float, "extracted_fields": dict }`
- **Resiliente:** instrução explícita para retornar `"Outro"` quando confiança < 0.5
- **Escalada (só Claude):** se confiança < 0.7 com haiku, reprocessar com sonnet e registrar custo extra
- **Auditável:** salvar prompt exato + resposta raw no S3 para debugging e comparação de providers

## Configuração Claude Code (.claude/)

### CLAUDE.md — hints para o projeto
```
- O núcleo do projeto é o provider pattern: LLMProvider e OCRProvider são interfaces, nunca usar implementações diretamente
- A lógica de negócio (processor lambda) não sabe qual provider está sendo usado
- OllamaProvider e ClaudeProvider devem produzir o mesmo ClassificationResult — mesma interface, mesmo prompt
- Custo é uma feature: todo request registra custo no DynamoDB, incluindo $0.00 para Ollama
- Prompts do LLM ficam em /prompts/ como .txt versionados — nunca hardcoded
- Respostas de ambos os providers são validadas com Pydantic antes de salvar
- Testes unitários usam FakeLLMProvider e FakeOCRProvider, nunca mockar Ollama ou Claude diretamente
- Integração real (Ollama ou Claude) só em testes @pytest.mark.integration
- LLM_PROVIDER=ollama é o padrão — Claude exige configuração explícita e ANTHROPIC_API_KEY
- Ollama no Docker Compose: pull do modelo no startup via healthcheck (pode demorar na primeira vez)
- NUNCA fazer terraform apply sem confirmação explícita — gera custo real na AWS
```

### Comandos customizados em .claude/commands/

**generate-spec.md**
```
Gere uma spec técnica detalhada para a feature: $ARGUMENTS
Inclua: descrição, critérios de aceite, estrutura de arquivos, interfaces/contratos, casos de teste obrigatórios.
Baseie-se no CLAUDE.md e na arquitetura definida no project-definition.
```

**compare-providers.md**
```
Execute o mesmo documento com OllamaProvider e ClaudeProvider e compare os resultados.
Documente: categoria retornada, confiança, campos extraídos, latência e custo de cada provider.
Use os documentos de exemplo em /tests/fixtures/.
```

**iterate-prompt.md**
```
Itere o prompt de classificação para o caso: $ARGUMENTS
Teste com ambos os providers (Ollama e Claude) usando os documentos em /tests/fixtures/
Mostre a resposta de cada provider, o problema identificado e a versão melhorada do prompt.
Salve a nova versão em /prompts/ com sufixo de versão.
```

**cost-report.md**
```
Gere um relatório de custo estimado para o volume: $ARGUMENTS documentos/mês
Calcule para dois cenários: 100% Ollama (local) e 100% Claude Haiku.
Considere também: Textract, DynamoDB, S3, API Gateway, Lambda.
Mostre o breakdown e a diferença entre os cenários.
```

**deploy.md**
```
Faça o deploy completo via Terraform apontando para AWS real (use_localstack=false).
Ordem: terraform fmt → terraform validate → terraform plan → confirmar com usuário → terraform apply
IMPORTANTE: gera custo real. Confirmar explicitamente antes do apply.
Após gravar o demo com LLM_PROVIDER=claude, executar: terraform destroy.
```

## Skills Built-in do Claude Code recomendadas

| Skill | Quando usar |
|-------|------------|
| `/init` | Primeira coisa — gera CLAUDE.md com o provider pattern como restrição central |
| `/code-review` | Após spec-02 (abstração) — garantir que o processor lambda não vaza detalhes de provider |
| `/security-review` | Após spec-06 (IAM roles) e spec-07 (upload externo) — obrigatório |
| `/verify` | Após spec-03 e spec-04 para confirmar que ambos os providers retornam o mesmo contrato |
| `/run` | Para subir Docker Compose (LocalStack + Ollama) e testar sem custo |

## Prompt para Geração das Specs

```
Leia o project-definition.md deste projeto.
Gere todas as specs listadas em "Features por Spec" como arquivos separados em /specs/
Cada spec deve conter: objetivo, pré-requisitos, estrutura de arquivos esperada,
interfaces Pydantic/TypedDict/ABC, critérios de aceite e casos de teste obrigatórios.

Atenção especial:
- spec-02 (provider abstraction): definir as interfaces ABC completas com tipagem, incluindo ClassificationResult
- spec-03 e spec-04 (Ollama e Claude): ambos implementam exatamente a mesma interface — mostrar lado a lado
- spec-09 (cost tracking): o relatório comparativo entre providers é o diferencial visual do projeto

Comece pela spec-01-local-dev.
```
