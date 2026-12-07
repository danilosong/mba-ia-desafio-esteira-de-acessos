# Esteira de acessos da Nimbus

Um pedido do RH em texto livre vira exatamente os acessos previstos na política, criados uma única vez, com aprovação humana para o que é sensível. Feito com Google ADK 2 (`google-adk==2.16.0`), Gemini e FastAPI.

> O modelo lê o pedido, a política decide o acesso e o código garante que ele aconteça uma vez só.

## Arquitetura

```
                    POST /pedidos  ·  POST /pedidos/{id}/respostas  ·  GET /pedidos/{id}[/trilha]
                                                │
                                   esteira/api.py (FastAPI)
                                                │
                     esteira/servico.py  — App + Runner + SqliteSessionService (var/sessoes.db)
                                                │                 └ TrilhaPlugin (esteira/trilha.py)
                                   esteira/workflow.py (Workflow, grafo ADK 2)

 START → receber_pedido → interprete_pedido (LLM) → validar_pedido ─┬─ "perguntar" ──→ perguntar_rh (RequestInput) ─┐
              ▲                                                    │                                                │
              └────────────────────────────────────────────────────┼────────────────────────────────────────────────┘
                                                                   │
                                                                   ├─ "admissao" ──→ aplicar_politica ─┬→ provisionar_email  ─┐
                                                                   │                                  ├→ provisionar_github ─┤
                                                                   │                                  ├→ provisionar_chat   ─┼→ juncao_admissao → concluir_admissao
                                                                   │                                  ├→ provisionar_nuvem  ─┤
                                                                   │                                  └→ aprovacao_gestor (RequestInput) → provisionar_sensiveis ─┘
                                                                   │
                                                                   └─ "desligamento" → planejar_revogacao ─┬→ revogar_email  ─┐
                                                                                                          ├→ revogar_github ─┼→ juncao_desligamento → concluir_desligamento
                                                                                                          ├→ revogar_chat   ─┤
                                                                                                          └→ revogar_nuvem  ─┘
```

Só um nó usa o modelo (`interprete_pedido`). Todos os outros são nós de código, determinísticos.

### Nós e agentes

| Nó | Tipo | O que faz e por quê |
|---|---|---|
| `receber_pedido` | código | Monta o texto que o agente lê: o pedido original mais cada pergunta feita ao RH e a resposta. Na primeira passada grava `pedido_recebido` na trilha e, nas seguintes, `resposta_rh`. Juntar tudo num texto só permite que a resposta "É do time de Dados" complete o pedido original sem que o agente precise de memória de conversa. |
| `interprete_pedido` | `LlmAgent` (Gemini) | Transforma o texto em `PedidoExtraido` (output schema: tipo, pessoa, time, cargo, nível). Tem as ferramentas MCP do diretório (`McpToolset`) para mapear o cargo citado ("engenheira de software") para o id (`engenheiro-de-software`). A instrução manda copiar o time como foi escrito e devolver `null` no que falta, para o código conferir depois e o agente não "corrigir" um time inexistente para outro. `include_contents="none"` e `temperature=0` para cada leitura depender só do texto montado. |
| `validar_pedido` | código + MCP | Confere tudo no diretório pelo MCP (`consultar_time`, `listar_times`, `listar_cargos`, `consultar_colaborador`). Se falta dado ou ele não existe, monta a pergunta e emite a rota `perguntar`. Se está tudo certo, grava o **pedido estruturado** (na trilha e no pedido), calcula o e-mail pela regra 3 e emite a rota `admissao` ou `desligamento`. |
| `perguntar_rh` | `RequestInput` | Pausa o fluxo com uma pendência `dado_faltante`. A resposta do RH vira a saída do nó e volta para `receber_pedido`: o grafo tem um laço que pergunta até o pedido ficar completo e válido. Nada é criado antes disso. |
| `aplicar_politica` | código | Calcula, a partir de `dados/politica.json`, os acessos do time e do nível e os separa em imediatos e sensíveis. |
| `provisionar_email/github/chat/nuvem` | código, em paralelo | Um ramo por sistema, todos disparados pelo mesmo nó. Dentro do ramo, os recursos do sistema vão em sequência. Cada ramo tem `RetryConfig`. |
| `aprovacao_gestor` | `RequestInput` | Ramo irmão dos quatro sistemas. Se o perfil tem sensíveis, pausa **só este ramo** com uma pendência `aprovacao` que traz o gestor do time e os acessos em questão. Os irmãos terminam enquanto ele espera. Sem sensíveis, segue direto. |
| `provisionar_sensiveis` | código | Recebe a decisão do gestor, grava `decisao_gestor` na trilha e, só se `aprovado` for `true`, cria os sensíveis (sistemas em paralelo com `asyncio.gather`). Uma recusa termina o ramo sem erro. |
| `juncao_admissao` | `JoinNode` | Espera os quatro sistemas **e** o ramo dos sensíveis. Só então `concluir_admissao` marca o pedido como concluído. |
| `planejar_revogacao` | código | Calcula, a partir da política, o universo de times do GitHub e canais que existem (todos os blocos, inclusive os sensíveis). |
| `revogar_email/github/chat/nuvem` | código, em paralelo | Remove a pessoa de tudo, com conferência antes e retentativa. A nuvem lista as atribuições pelo e-mail da pessoa e remove cada uma pelo id. |
| `juncao_desligamento` → `concluir_desligamento` | `JoinNode` + código | Conclui quando os quatro terminam. |

### Componentes

| Arquivo | Papel |
|---|---|
| `esteira/api.py` | API FastAPI com o contrato do enunciado (`201`, `200`, `404`, `409`, `422`). |
| `esteira/servico.py` | Execução personalizada: `App` + `Runner` + `SqliteSessionService`. Transforma o `RequestInput` em `pendencia` e retoma com `FunctionResponse` de `adk_request_input` no mesmo `invocation_id`. |
| `esteira/workflow.py` | O grafo e os nós. |
| `esteira/agente.py` | O agente intérprete e o schema `PedidoExtraido`. |
| `esteira/diretorio.py` | Diretório pelo MCP: o `McpToolset` do agente e o cliente MCP usado em código por `validar_pedido`. |
| `esteira/politica.py` | Política em código, regra do e-mail e universo da revogação. |
| `esteira/sistemas.py` | Clientes idempotentes dos quatro sistemas, com retentativa por chamada. |
| `esteira/trilha.py` | `TrilhaPlugin` (plugin do ADK) para auditoria. |
| `esteira/armazenamento.py` | SQLite em `var/esteira.db`: pedidos, pendência, acessos e trilha. |
| `scripts/testar_sistemas.py` | Teste da camada de sistemas com falhas injetadas. |
| `scripts/fluxo_avaliador.py` | Reproduz os passos 1 a 11 do fluxo do avaliador contra a API. |

### Por que essas escolhas

- **Grafo do ADK 2 em vez de um agente que chama ferramentas de escrita.** O modelo não tem nenhuma ferramenta que crie ou remova acesso. O que ele devolve é só um pedido estruturado, e daí em diante tudo é código. É assim que a garantia 1 não depende do modelo.
- **Conferência no diretório refeita em código.** O agente usa o MCP para entender o pedido, mas quem decide se time, cargo e nível existem é `validar_pedido`, também pelo MCP. Um modelo que invente um time não passa desse nó.
- **Aprovação como ramo irmão dos sistemas.** No ADK 2, um nó que emite `RequestInput` pausa só o próprio ramo. Pôr a aprovação ao lado dos quatro sistemas faz com que os acessos não sensíveis sejam criados enquanto a decisão não chega, e a `JoinNode` segura a conclusão até o gestor responder.
- **Sessões em SQLite (`SqliteSessionService`).** O estado do workflow pausado (eventos, nós concluídos e interrupção pendente) fica em disco. Ao subir de novo, a API retoma do ponto em que parou.
- **Uma persistência própria para pedido e trilha.** O contrato da API (situação, pendência, acessos) e a trilha são lidos em `var/esteira.db` sem reprocessar eventos, e continuam disponíveis depois do reinício.

## Garantias

### 1. Quem decide acesso é a política

- `esteira/politica.py`, função `acessos_da_politica`: soma `todos` + `por_time[time]` + `por_nivel[nivel]` lendo `dados/politica.json`.
- `esteira/politica.py`, função `plano_de_admissao`: separa imediatos e sensíveis pelo bloco `sensiveis`.
- `esteira/workflow.py`, nó `aplicar_politica`: o único lugar de onde sai a lista de acessos de uma admissão. Os nós `provisionar_*` só leem `node_input["imediatos"]` e `ctx.state["plano"]["sensiveis"]`.
- `esteira/agente.py`, `PedidoExtraido`: o schema do agente não tem nenhum campo de acesso.

**Por que não depende do modelo:** o modelo só pode influenciar time e nível, e os dois são conferidos no diretório pelo MCP (`validar_pedido`) antes de qualquer criação. Com time e nível válidos, a lista é uma função pura da política. A solução não importa nada de `nimbus/`: a política é lida diretamente do JSON.

### 2. Nada sensível sem o gestor

- `esteira/workflow.py`, nó `aprovacao_gestor`: `RequestInput` com `payload={"tipo": "aprovacao", "gestor": ..., "acessos_sensiveis": ...}`. O gestor vem do diretório (`consultar_time`) em `validar_pedido`.
- `esteira/workflow.py`, nó `provisionar_sensiveis`: cria apenas se `node_input.get("aprovado") is True`. Qualquer outra resposta termina o ramo com `{"aprovacao": "recusada"}`, sem erro.
- `esteira/workflow.py`, função `criar_workflow`: `(aplicar_politica, (*_provisionamento, aprovacao_gestor))` põe a aprovação como ramo irmão, e `juncao_admissao` espera os dois lados.
- `esteira/servico.py`, `Esteira.responder`: retoma com `FunctionResponse(name="adk_request_input", id=<pendencia_id>)` no `invocation_id` salvo. `esteira/armazenamento.py`, `tomar_pendencia`, consome a pendência de forma atômica, então a segunda resposta recebe `409` e não retoma nada.
- Sobrevivência ao reinício: `SqliteSessionService(db_path="var/sessoes.db")` em `esteira/servico.py`, e a pendência em `var/esteira.db`.

**Por que não depende do modelo:** o modelo não participa desse trecho. A criação dos sensíveis só é alcançável pela aresta `aprovacao_gestor → provisionar_sensiveis`, e a condição é um booleano vindo da API.

### 3. Cada acesso acontece uma vez só

`esteira/sistemas.py`, `ClienteSistemas`, trata cada sistema conforme o comportamento dele com a chamada repetida:

| Sistema | Estratégia | Trecho |
|---|---|---|
| E-mail | `POST`. `201` é criado e `409` é já existente (sucesso). `503` e `504` são repetidos, e o `409` que vem depois de um `504` é reconhecido como criado por nós. | `criar_email` |
| GitHub | `PUT` idempotente por natureza (`ja_era_membro`). | `adicionar_github` |
| Chat | `GET` antes e cabeçalho `Idempotency-Key` determinístico (`{pedido_id}:{canal}:{email}`), igual em todas as tentativas: depois de um `504` que gravou, a repetição devolve `200` com o registro anterior. | `adicionar_canal` |
| Nuvem | Sem idempotência. Cada `POST` é tentado **uma vez só** (`max_tentativas=1`). Qualquer falha (`503`, `504` que gravou, timeout) volta para um `GET /nuvem/papeis?email=` antes de decidir se escreve de novo. Nunca se repete um POST sem conferir. | `atribuir_papel` |

- Retentativa por chamada com backoff exponencial e jitter: `ClienteSistemas._chamada` e a classe `Repeticao`. `4xx` inesperado falha na hora.
- Segunda camada de retentativa no nível do nó: `RetryConfig` (`REPETICAO_NO` em `esteira/workflow.py`) nos nós `provisionar_*`/`revogar_*`. Como toda operação confere antes de escrever, repetir o nó inteiro também não duplica.
- Logging: logger `esteira.sistemas`, uma linha por tentativa. Cada tentativa vai para a trilha como `chamada_sistema`.

**Por que não depende do modelo:** é tudo código HTTP determinístico, e o modelo nem sabe que esses sistemas existem. Nada é criado repetido para depois ser limpo: a conferência vem sempre antes da escrita.

### 4. Os quatro sistemas em paralelo

- `esteira/workflow.py`, `criar_workflow`: `(aplicar_politica, (*_provisionamento, aprovacao_gestor))` faz o fan-out para quatro nós, um por sistema, e `(_provisionamento, juncao_admissao)` faz a junção (`JoinNode`). No desligamento, `(planejar_revogacao, _revogacao, juncao_desligamento, concluir_desligamento)` faz o mesmo.
- O scheduler do ADK roda os ramos irmãos ao mesmo tempo. No `GET /admin/registro` as chamadas de sistemas diferentes aparecem com intervalos sobrepostos (cada escrita leva ~800 ms).

**Por que não depende do modelo:** o paralelismo é estrutura do grafo, fixada no código.

### 5. Desligamento não deixa sobra

- `esteira/politica.py`, `universo_da_politica`: todos os times do GitHub e canais que aparecem em qualquer bloco da política, inclusive `sensiveis`.
- `esteira/workflow.py`, `_revogar` e os nós `revogar_*`: e-mail por `DELETE` (`404` conta como já removido), GitHub e chat em todos os times e canais do universo, e nuvem por `remover_papeis` (`esteira/sistemas.py`), que lista **pelo e-mail da pessoa**, remove cada atribuição pelo id e lista de novo até não sobrar nada.
- Só se mexe no que é da pessoa: as rotas de remoção são por e-mail (`/membros/{email}`, `/contas/{email}`) ou por id de atribuição filtrada pelo e-mail. Acesso de outra pessoa nunca é tocado.
- Sistema fora do ar: retentativa por chamada mais `RetryConfig` no nó. O pedido só conclui quando os quatro terminam.
- A pessoa é conferida no diretório pelo MCP (`consultar_colaborador`, precisa estar ativa) e o e-mail vem de lá.

**Por que não depende do modelo:** o modelo só identifica o nome. O que se revoga vem da política e do estado real dos sistemas.

### Trilha de auditoria

- `GET /pedidos/{id}/trilha` lê `var/esteira.db` (`esteira/armazenamento.py`, `trilha_do_pedido`), em ordem, com `horario`, `etapa` e `detalhe`.
- Gravado pelos nós (código): `pedido_recebido`, `pedido_extraido_pelo_agente`, `pergunta_rh`, `resposta_rh`, `pedido_estruturado`, `politica_aplicada`, `aprovacao_solicitada`, `decisao_gestor`, `chamada_sistema` (cada tentativa HTTP com status e resultado), `revogacao_planejada`, `pedido_concluido`.
- Gravado pelo plugin `TrilhaPlugin` (`esteira/trilha.py`, hooks do ADK): `agente_consulta_diretorio`/`agente_resultado_diretorio` (ferramentas MCP chamadas pelo agente), `pendencia_aberta`, `pendencia_respondida`, `no_concluido` (saída de cada nó), `erro_modelo`, `erro_ferramenta`.

### Limitações do framework encontradas e como contornei

1. **A saída do agente não chega ao plugin como saída de nó.** Por isso o pedido extraído e o estruturado são gravados pelo nó de código `validar_pedido`, e não só pelo plugin.
2. **Responder uma pausa fora do `adk web`.** O ADK representa o `RequestInput` como uma function call `adk_request_input` de longa duração. O cliente retoma enviando `FunctionResponse(name="adk_request_input", id=interrupt_id)` no mesmo `invocation_id` (ver `cli/cli.py` do ADK). `esteira/servico.py` faz exatamente isso e guarda o `invocation_id` junto com a pendência.
3. **Um nó pausado pausa só o próprio ramo.** Aproveitei isso na garantia 2: a aprovação é um ramo irmão. A API só devolve depois que o `Runner` encerra a invocação, quando os ramos irmãos já terminaram, então ao receber a pendência os não sensíveis já existem.
4. **`RetryConfig` repete o nó inteiro.** Isso só é seguro porque cada operação confere antes de escrever. A retentativa fina fica em `esteira/sistemas.py`.

## Como rodar

### Pré-requisitos

- Python 3.12 ou superior e [uv](https://docs.astral.sh/uv/).
- Uma chave do Google AI Studio (Gemini).

### Variáveis do `.env`

```
cp .env.example .env
```

| Variável | Obrigatória | Padrão | Uso |
|---|---|---|---|
| `GOOGLE_API_KEY` | sim | — | Chave do Google AI Studio. |
| `GOOGLE_GENAI_USE_VERTEXAI` | não | `FALSE` | Usa a API do Gemini (AI Studio). |
| `ESTEIRA_MODELO` | não | `gemini-2.5-flash` | Modelo do agente intérprete. |
| `NIMBUS_SISTEMAS_URL` | não | `http://localhost:8100` | Sistemas simulados. |
| `NIMBUS_DIRETORIO_URL` | não | `http://localhost:8765/mcp` | Diretório (MCP). |

O `.env` está no `.gitignore`. Nenhuma chave é versionada.

### Subir tudo (três terminais, a partir da raiz do projeto)

```
uv sync
uv run nimbus-sistemas     # terminal 1: sistemas simulados em http://localhost:8100
uv run nimbus-diretorio    # terminal 2: diretório MCP em http://localhost:8765/mcp
uv run python -m esteira   # terminal 3: a API em http://localhost:8000
```

Para reiniciar a API, use Ctrl+C no terminal 3 e o mesmo comando de novo. Os pedidos pendentes continuam de onde pararam. O estado da esteira fica em `var/` (`esteira.db` e `sessoes.db`). Para começar do zero, apague esses dois arquivos com a API parada.

### Exemplo

```
curl -s -X POST localhost:8000/pedidos -H 'content-type: application/json' \
  -d '{"texto": "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04."}'

curl -s -X POST localhost:8000/pedidos/<pedido_id>/respostas -H 'content-type: application/json' \
  -d '{"pendencia_id": "<id da pendência>", "resposta": {"aprovado": true}}'

curl -s localhost:8000/pedidos/<pedido_id>/trilha
```

### Conferência automatizada

```
uv run python scripts/testar_sistemas.py                    # camada de sistemas, com falhas injetadas
uv run python scripts/fluxo_avaliador.py --gerenciar-api    # passos 1 a 11 do fluxo do avaliador (sobe e reinicia a API)
```
