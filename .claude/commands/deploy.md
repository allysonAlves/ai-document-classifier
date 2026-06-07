Faça o deploy completo via Terraform apontando para AWS real (use_localstack=false).

IMPORTANTE: este comando gera custo real na AWS. Confirmar explicitamente antes do apply.

Ordem de execução:
1. `terraform fmt` — formatar arquivos
2. `terraform validate` — validar configuração
3. `terraform plan -var="use_localstack=false"` — mostrar o que será criado
4. PARAR e mostrar o plan completo ao usuário
5. Perguntar: "Confirma o deploy? (sim/não)"
6. Se confirmado: `terraform apply -var="use_localstack=false" -auto-approve`
7. Após apply: mostrar outputs (API URL, etc.)

Pós-deploy para gravação do demo:
- Configurar LLM_PROVIDER=claude e ANTHROPIC_API_KEY
- Executar /compare-providers para gravar comparação real
- Após gravar o vídeo: `terraform destroy -var="use_localstack=false" -auto-approve`

NUNCA pular a etapa de confirmação.
NUNCA fazer apply sem mostrar o plan antes.
