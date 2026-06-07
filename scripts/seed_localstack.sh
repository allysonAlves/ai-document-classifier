#!/bin/bash
set -e

ENDPOINT=${AWS_ENDPOINT_URL:-http://localhost:4566}
REGION=${AWS_DEFAULT_REGION:-us-east-1}

echo "Aguardando LocalStack ficar pronto..."
until curl -sf "${ENDPOINT}/_localstack/health" > /dev/null; do
  sleep 2
done

echo "Criando recursos no LocalStack (${ENDPOINT})..."

# S3 — documentos e resultados
aws --endpoint-url="${ENDPOINT}" s3 mb s3://ai-doc-classifier-documents --region "${REGION}" 2>/dev/null || true
aws --endpoint-url="${ENDPOINT}" s3 mb s3://ai-doc-classifier-results   --region "${REGION}" 2>/dev/null || true

# DynamoDB — tabela de jobs
aws --endpoint-url="${ENDPOINT}" dynamodb create-table \
  --table-name ai-doc-classifier-jobs \
  --attribute-definitions \
    AttributeName=job_id,AttributeType=S \
    AttributeName=status,AttributeType=S \
    AttributeName=created_at,AttributeType=S \
  --key-schema AttributeName=job_id,KeyType=HASH \
  --global-secondary-indexes '[
    {
      "IndexName": "status-created-index",
      "KeySchema": [
        {"AttributeName": "status", "KeyType": "HASH"},
        {"AttributeName": "created_at", "KeyType": "RANGE"}
      ],
      "Projection": {"ProjectionType": "ALL"}
    }
  ]' \
  --billing-mode PAY_PER_REQUEST \
  --region "${REGION}" 2>/dev/null || true

# SQS — fila de processamento
aws --endpoint-url="${ENDPOINT}" sqs create-queue \
  --queue-name ai-doc-classifier-processing \
  --region "${REGION}" 2>/dev/null || true

# SNS — tópico de job completo
aws --endpoint-url="${ENDPOINT}" sns create-topic \
  --name ai-doc-classifier-job-complete \
  --region "${REGION}" 2>/dev/null || true

echo ""
echo "Recursos criados com sucesso:"
echo "  S3:       ai-doc-classifier-documents"
echo "  S3:       ai-doc-classifier-results"
echo "  DynamoDB: ai-doc-classifier-jobs"
echo "  SQS:      ai-doc-classifier-processing"
echo "  SNS:      ai-doc-classifier-job-complete"
