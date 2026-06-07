Itere o prompt de classificação para o caso: $ARGUMENTS

Processo:
1. Leia o prompt atual em /prompts/classify_v{N}.txt
2. Teste com ambos os providers (Ollama e Claude) usando os documentos em /tests/fixtures/
3. Mostre a resposta de cada provider
4. Identifique o problema específico com o caso descrito
5. Proponha uma versão melhorada do prompt
6. Teste a versão melhorada com ambos os providers
7. Compare resultados antes/depois

Salve a nova versão em /prompts/classify_v{N+1}.txt com comentário no topo explicando a mudança.

Regra: o prompt deve funcionar em Ollama e Claude — se só funciona em um, continuar iterando.
