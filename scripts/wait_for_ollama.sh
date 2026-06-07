#!/bin/bash
set -e

OLLAMA_URL=${OLLAMA_URL:-http://localhost:11434}
MODEL=${OLLAMA_MODEL:-llama3.2}
MAX_WAIT=300
ELAPSED=0

echo "Aguardando Ollama ficar pronto em ${OLLAMA_URL}..."

until curl -sf "${OLLAMA_URL}/api/tags" > /dev/null; do
  if [ "${ELAPSED}" -ge "${MAX_WAIT}" ]; then
    echo "Timeout: Ollama não respondeu em ${MAX_WAIT}s"
    exit 1
  fi
  sleep 5
  ELAPSED=$((ELAPSED + 5))
  echo "  Aguardando... (${ELAPSED}s)"
done

echo "Ollama está pronto. Verificando modelo ${MODEL}..."

MODELS=$(curl -sf "${OLLAMA_URL}/api/tags" | python3 -c "import sys,json; models=json.load(sys.stdin)['models']; print(' '.join(m['name'] for m in models))" 2>/dev/null || echo "")

if echo "${MODELS}" | grep -q "${MODEL}"; then
  echo "Modelo ${MODEL} disponível."
else
  echo "Modelo ${MODEL} não encontrado. Fazendo pull..."
  OLLAMA_HOST="${OLLAMA_URL}" ollama pull "${MODEL}"
  echo "Pull concluído."
fi
