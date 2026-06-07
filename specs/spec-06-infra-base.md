# Spec 06 — Infraestrutura Base (Terraform)

## Objetivo

Provisionar todos os recursos AWS necessários com Terraform, suportando dois modos:
- `use_localstack=true` — aponta para LocalStack (dev, custo zero)
- `use_localstack=false` — aponta para AWS real (produção)

## Pré-requisitos

- spec-01 (LocalStack rodando localmente)
- Terraform >= 1.5 instalado
- AWS CLI configurada (para modo produção)

## Estrutura de Arquivos

```
terraform/
  main.tf                  # provider e configuração global
  variables.tf             # todas as variáveis com defaults
  outputs.tf               # outputs: API URL, ARNs, nomes de recursos
  s3.tf                    # buckets S3
  dynamodb.tf              # tabela de jobs
  sqs.tf                   # fila de processamento
  sns.tf                   # tópico job-complete
  iam.tf                   # roles e policies para cada Lambda
  lambda.tf                # funções Lambda (zip deployment)
  api_gateway.tf           # HTTP API + rotas
  cloudwatch.tf            # log groups e métricas customizadas
```

## Recursos por Arquivo

### main.tf

```hcl
terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

locals {
  endpoint_url = var.use_localstack ? "http://localhost:4566" : null
}

provider "aws" {
  region                      = var.aws_region
  access_key                  = var.use_localstack ? "test" : null
  secret_key                  = var.use_localstack ? "test" : null
  skip_credentials_validation = var.use_localstack
  skip_metadata_api_check     = var.use_localstack
  skip_requesting_account_id  = var.use_localstack

  dynamic "endpoints" {
    for_each = var.use_localstack ? [1] : []
    content {
      s3       = "http://localhost:4566"
      dynamodb = "http://localhost:4566"
      sqs      = "http://localhost:4566"
      sns      = "http://localhost:4566"
      lambda   = "http://localhost:4566"
      iam      = "http://localhost:4566"
      apigatewayv2 = "http://localhost:4566"
    }
  }
}
```

### variables.tf

```hcl
variable "use_localstack" {
  type        = bool
  default     = true
  description = "Se true, aponta para LocalStack. Se false, aponta para AWS real."
}

variable "aws_region" {
  type    = string
  default = "us-east-1"
}

variable "project_name" {
  type    = string
  default = "ai-doc-classifier"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "llm_provider" {
  type    = string
  default = "ollama"
}

variable "ocr_provider" {
  type    = string
  default = "mock"
}

variable "ollama_url" {
  type    = string
  default = "http://ollama:11434"
}
```

### s3.tf

```hcl
resource "aws_s3_bucket" "documents" {
  bucket = "${var.project_name}-documents-${var.environment}"
}

resource "aws_s3_bucket" "results" {
  bucket = "${var.project_name}-results-${var.environment}"
}

resource "aws_s3_bucket_lifecycle_configuration" "results" {
  bucket = aws_s3_bucket.results.id
  rule {
    id     = "expire-old-results"
    status = "Enabled"
    expiration { days = 90 }
    filter { prefix = "results/" }
  }
}
```

### dynamodb.tf

```hcl
resource "aws_dynamodb_table" "jobs" {
  name         = "${var.project_name}-jobs-${var.environment}"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "job_id"

  attribute {
    name = "job_id"
    type = "S"
  }

  attribute {
    name = "created_at"
    type = "S"
  }

  attribute {
    name = "status"
    type = "S"
  }

  global_secondary_index {
    name            = "status-created-index"
    hash_key        = "status"
    range_key       = "created_at"
    projection_type = "ALL"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}
```

### iam.tf — Princípio do Menor Privilégio

Cada Lambda tem sua própria role com apenas as permissões necessárias:

```hcl
# Role para upload-handler
resource "aws_iam_role" "upload_handler" {
  name = "${var.project_name}-upload-handler-${var.environment}"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy" "upload_handler" {
  role = aws_iam_role.upload_handler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:PutObject"], Resource = "${aws_s3_bucket.documents.arn}/*" },
      { Effect = "Allow", Action = ["dynamodb:PutItem"], Resource = aws_dynamodb_table.jobs.arn },
      { Effect = "Allow", Action = ["sqs:SendMessage"], Resource = aws_sqs_queue.processing.arn },
    ]
  })
}

# Role para processor (OCR + LLM + escrita de resultados)
resource "aws_iam_role" "processor" {
  name = "${var.project_name}-processor-${var.environment}"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume_role.json
}

resource "aws_iam_role_policy" "processor" {
  role = aws_iam_role.processor.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["s3:GetObject"], Resource = "${aws_s3_bucket.documents.arn}/*" },
      { Effect = "Allow", Action = ["s3:PutObject"], Resource = "${aws_s3_bucket.results.arn}/*" },
      { Effect = "Allow", Action = ["dynamodb:UpdateItem", "dynamodb:GetItem"], Resource = aws_dynamodb_table.jobs.arn },
      { Effect = "Allow", Action = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"], Resource = aws_sqs_queue.processing.arn },
      { Effect = "Allow", Action = ["sns:Publish"], Resource = aws_sns_topic.job_complete.arn },
      { Effect = "Allow", Action = ["textract:DetectDocumentText"], Resource = "*" },
      { Effect = "Allow", Action = ["secretsmanager:GetSecretValue"], Resource = "arn:aws:secretsmanager:*:*:secret:${var.project_name}/*" },
    ]
  })
}
```

### outputs.tf

```hcl
output "api_url" {
  value = aws_apigatewayv2_stage.default.invoke_url
}

output "documents_bucket" {
  value = aws_s3_bucket.documents.bucket
}

output "results_bucket" {
  value = aws_s3_bucket.results.bucket
}

output "jobs_table" {
  value = aws_dynamodb_table.jobs.name
}

output "processing_queue_url" {
  value = aws_sqs_queue.processing.url
}
```

## Critérios de Aceite

1. `terraform validate` passa sem erros
2. `terraform plan -var="use_localstack=true"` não mostra erros de configuração
3. Com LocalStack rodando: `terraform apply -var="use_localstack=true"` cria todos os recursos sem erro
4. Recursos criados no LocalStack: 2 buckets S3, 1 tabela DynamoDB, 1 fila SQS, 1 tópico SNS
5. Cada Lambda tem role própria com políticas de menor privilégio (sem `*` em actions)
6. `terraform destroy` remove todos os recursos sem erro
7. Trocar `use_localstack=false` não requer mudanças em outros arquivos `.tf`
8. `outputs.tf` exporta API URL após apply

## Casos de Teste (validação Terraform)

```bash
# Não são testes Pytest — são validações via CLI

# 1. Formatação
terraform fmt -check

# 2. Validação de sintaxe
terraform validate

# 3. Plan sem erros (LocalStack)
terraform plan -var="use_localstack=true" -out=tfplan

# 4. Verificar que não há recursos com permissões excessivas
# (checar manualmente que nenhum Statement tem Resource="*" exceto Textract)
```
