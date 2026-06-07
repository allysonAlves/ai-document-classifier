Gere uma spec técnica detalhada para a feature: $ARGUMENTS

Inclua:
- Objetivo e contexto no projeto
- Pré-requisitos (outras specs que devem estar implementadas)
- Estrutura de arquivos esperada (caminhos completos)
- Interfaces e contratos (ABC, Pydantic models, TypedDict) com tipagem completa
- Critérios de aceite (lista numerada, verificável)
- Casos de teste obrigatórios (unitários e de integração separados)

Baseie-se no CLAUDE.md e na arquitetura definida no project-definition.

Regras:
- Interfaces ABCs nunca devem vazar detalhes de implementação
- Todo novo modelo Pydantic deve ter exemplo de uso
- Casos de teste devem usar FakeLLMProvider e FakeOCRProvider, nunca mocks diretos
