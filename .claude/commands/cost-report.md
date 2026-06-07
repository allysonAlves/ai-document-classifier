Gere um relatório de custo estimado para o volume: $ARGUMENTS documentos/mês

Calcule para dois cenários:
1. 100% Ollama (local) — custo de infraestrutura apenas
2. 100% Claude Haiku — custo de IA + infraestrutura

Para cada cenário, faça o breakdown por serviço AWS:
- Lambda (invocações + GB-segundos)
- S3 (armazenamento + requisições)
- DynamoDB (read/write units)
- SQS (mensagens)
- API Gateway (requisições)
- Textract (páginas processadas) — se OCR_PROVIDER=textract
- Anthropic API (tokens input/output) — se LLM_PROVIDER=claude

Premissas:
- Documento médio: 2 páginas, ~1500 tokens de texto extraído
- Resposta LLM média: ~200 tokens
- Retenção no S3: 90 dias
- Região: us-east-1

Mostre o custo total, o custo por documento e a diferença percentual entre os cenários.
