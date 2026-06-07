# AI Document Classifier — Claude Code Hints

## Provider Pattern (regra central)

- O núcleo do projeto é o provider pattern: `LLMProvider` e `OCRProvider` são interfaces ABCs — nunca usar implementações diretamente na lógica de negócio
- A lógica de negócio (processor lambda) não sabe qual provider está sendo usado — só conhece as interfaces
- `OllamaProvider` e `ClaudeProvider` devem produzir o mesmo `ClassificationResult` — mesma interface, mesmo prompt
- O mesmo padrão se aplica ao OCR: `OCRProvider` com `TextractOCRProvider` e `MockOCRProvider`

## Custo como Feature

- Custo é uma feature de primeira classe: todo request registra custo no DynamoDB, incluindo `$0.00` para Ollama
- O relatório comparativo Ollama vs Claude é o diferencial visual do projeto — não esconder a diferença de qualidade/custo
- `ClaudeProvider` implementa escalada haiku→sonnet por confiança e registra custo extra separadamente

## Prompts e Validação

- Prompts do LLM ficam em `/prompts/` como `.txt` versionados — nunca hardcoded no código
- Respostas de ambos os providers são validadas com Pydantic antes de salvar no DynamoDB/S3
- O prompt de classificação é idêntico para Ollama e Claude — a diferença de qualidade deve ser visível e documentada

## Testes

- Testes unitários usam `FakeLLMProvider` e `FakeOCRProvider` — nunca mockar Ollama ou Claude diretamente
- Integração real (Ollama ou Claude) só em testes `@pytest.mark.integration`
- Testes AWS usam Moto (mock) — nunca apontar para AWS real em testes unitários

## Configuração de Ambiente

- `LLM_PROVIDER=ollama` é o padrão — Claude exige configuração explícita e `ANTHROPIC_API_KEY`
- `OCR_PROVIDER=mock` é o padrão — Textract exige configuração explícita e credenciais AWS reais
- Ollama no Docker Compose: pull do modelo no startup via healthcheck (pode demorar na primeira vez)
- LocalStack emula S3, DynamoDB, SQS, SNS em desenvolvimento — variável `use_localstack=true` no Terraform

## Infraestrutura

- NUNCA fazer `terraform apply` sem confirmação explícita — gera custo real na AWS
- Usar o comando `/deploy` (`.claude/commands/deploy.md`) para o fluxo completo com confirmação
- Após gravar o demo com `LLM_PROVIDER=claude`, executar `terraform destroy` imediatamente
- IAM roles seguem princípio do menor privilégio — cada Lambda tem sua própria role

## Modelos Claude

- Provider padrão: `claude-haiku-4-5` (baixo custo)
- Escalada automática para `claude-sonnet-4-6` quando confiança < 0.7
- Nunca usar Opus para classificação de documentos — custo/benefício não justifica
