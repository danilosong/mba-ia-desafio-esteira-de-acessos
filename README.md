<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/hero-dark.svg">
    <img src="docs/assets/readme/hero-light.svg" alt="Esteira de acessos da Nimbus: do pedido do RH em texto livre aos acessos exatos da política, criados uma única vez, com aprovação do gestor para o que é sensível" width="100%">
  </picture>
</p>

<p align="center">
  <b>Admissões e desligamentos pedidos em português viram exatamente os acessos previstos na política.</b><br>
  O modelo lê o pedido, a política decide o acesso e o código garante que ele aconteça uma vez só,<br>
  com os quatro sistemas em paralelo, o gestor aprovando o que é sensível e uma trilha de auditoria por pedido.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/fluxo%20do%20avaliador-11%2F11%20OK-16a34a?style=flat-square" alt="Fluxo do avaliador: 11 de 11 passos OK">
  <img src="https://img.shields.io/badge/efeito%20duplicado-0-16a34a?style=flat-square" alt="Nenhum efeito duplicado">
  <img src="https://img.shields.io/badge/idioma-pt--BR-0ea5e9?style=flat-square" alt="Idioma: pt-BR">
  <br>
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/Google%20ADK-2.16.0-4285F4?style=flat-square&logo=google&logoColor=white" alt="Google ADK 2.16.0">
  <img src="https://img.shields.io/badge/Gemini-2.5%20Flash-8E75B2?style=flat-square&logo=googlegemini&logoColor=white" alt="Gemini 2.5 Flash">
  <img src="https://img.shields.io/badge/FastAPI-API-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/MCP-diretório-111827?style=flat-square" alt="MCP">
  <img src="https://img.shields.io/badge/SQLite-persistência-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite">
  <img src="https://img.shields.io/badge/uv-gerenciador-DE5FE9?style=flat-square&logo=uv&logoColor=white" alt="uv">
</p>

<p align="center">
  <a href="#por-que-existe">Por que existe</a> ·
  <a href="#como-funciona">Como funciona</a> ·
  <a href="#arquitetura">Arquitetura</a> ·
  <a href="#garantias">Garantias</a> ·
  <a href="#trilha-de-auditoria">Trilha</a> ·
  <a href="#contrato-da-api">API</a> ·
  <a href="#como-rodar">Como rodar</a> ·
  <a href="#validação">Validação</a>
</p>

<br>

<table>
  <tr>
    <td width="25%" valign="top">
      <h3>📜 A política decide</h3>
      A lista de acessos sai de <code>dados/politica.json</code>, aplicada em código. O modelo não tem nenhuma ferramenta que crie ou remova acesso.
    </td>
    <td width="25%" valign="top">
      <h3>🧑‍⚖️ Gestor no circuito</h3>
      Acesso sensível espera o gestor do time responder pela API. O resto é criado enquanto isso, e a espera sobrevive a um reinício.
    </td>
    <td width="25%" valign="top">
      <h3>🔁 Uma vez só</h3>
      Conferir antes de escrever, chave de idempotência e retentativa com backoff. Sistema fora do ar ou gravando e respondendo erro nunca vira acesso duplicado.
    </td>
    <td width="25%" valign="top">
      <h3>⚡ Quatro em paralelo</h3>
      E-mail, GitHub, chat e nuvem são atendidos em ramos paralelos do grafo, com junção antes de concluir.
    </td>
  </tr>
</table>

<br>

## Por que existe

Na Nimbus, toda admissão era uma maratona manual: conta de e-mail, times do GitHub, canais do chat e papéis na nuvem, um por um. No desligamento, a mesma maratona ao contrário, e o que passava despercebido virava ex-funcionário com acesso ativo.

A esteira automatiza isso com um agente que entende o pedido do RH escrito em português, dentro das duas condições da área de segurança:

- **O modelo lê, a política decide.** O agente só transforma o texto num pedido estruturado. Time, cargo e nível são conferidos no diretório pelo MCP, e os acessos saem da política.
- **Falha de sistema não vira acesso duplicado nem esquecido.** Os sistemas caem, demoram e às vezes gravam e respondem erro. Cada operação confere o estado real antes de escrever.
- **Dado faltante vira pergunta, não chute.** Se o pedido vem incompleto ou cita um time que não existe, o fluxo pergunta ao RH e não cria nada antes da resposta.

> [!NOTE]
> Projeto acadêmico do MBA em IA (Full Cycle). Os sistemas da Nimbus (`nimbus/`), os dados (`dados/`) e os testes (`testes/`) são o mundo externo fornecido pelo desafio e não foram alterados. A solução não importa nada de `nimbus/`.

<br>

## Como funciona

```mermaid
flowchart LR
    A([Pedido do RH<br/>texto livre]) --> B[Agente Gemini<br/>pedido estruturado]
    B --> C{Conferência no<br/>diretório via MCP}
    C -- falta dado ou<br/>não existe --> Q[Pergunta ao RH]
    Q -. resposta .-> B
    C -- admissão --> P[Política em código<br/>imediatos · sensíveis]
    C -- desligamento --> U[Universo da política<br/>todos os times e canais]
    P --> S1[E-mail] & S2[GitHub] & S3[Chat] & S4[Nuvem]
    P --> G{Gestor aprova?}
    G -- sim --> SS[Cria sensíveis]
    G -- não --> SN[Segue sem eles]
    S1 & S2 & S3 & S4 & SS & SN --> J((Junção)) --> F([Concluído])
    U --> R1[E-mail] & R2[GitHub] & R3[Chat] & R4[Nuvem] --> J2((Junção)) --> F
```

- **Uma chamada, um desfecho.** `POST /pedidos` e `POST /respostas` devolvem quando o pedido conclui ou quando para esperando uma pessoa.
- **Pausa só onde precisa.** Enquanto o gestor não decide, os quatro sistemas já criaram os acessos não sensíveis.
- **Tudo explicado depois.** Cada pedido tem uma trilha com o pedido estruturado, as perguntas, as respostas, a decisão do gestor e cada chamada aos sistemas.

<br>

## Arquitetura

### O grafo do workflow

```mermaid
flowchart TB
    START([START]) --> receber_pedido
    receber_pedido --> interprete_pedido["interprete_pedido<br/><i>LlmAgent · Gemini · MCP</i>"]
    interprete_pedido --> validar_pedido{"validar_pedido<br/><i>MCP em código</i>"}
    validar_pedido -- perguntar --> perguntar_rh[["perguntar_rh<br/><i>RequestInput</i>"]]
    perguntar_rh --> receber_pedido

    validar_pedido -- admissao --> aplicar_politica
    aplicar_politica --> provisionar_email & provisionar_github & provisionar_chat & provisionar_nuvem
    aplicar_politica --> aprovacao_gestor[["aprovacao_gestor<br/><i>RequestInput</i>"]]
    aprovacao_gestor --> provisionar_sensiveis
    provisionar_email & provisionar_github & provisionar_chat & provisionar_nuvem & provisionar_sensiveis --> juncao_admissao((juncao_admissao))
    juncao_admissao --> concluir_admissao([concluir_admissao])

    validar_pedido -- desligamento --> planejar_revogacao
    planejar_revogacao --> revogar_email & revogar_github & revogar_chat & revogar_nuvem
    revogar_email & revogar_github & revogar_chat & revogar_nuvem --> juncao_desligamento((juncao_desligamento))
    juncao_desligamento --> concluir_desligamento([concluir_desligamento])
```

Só um nó usa o modelo (`interprete_pedido`). Todos os outros são nós de código, determinísticos.

### Nós e agentes

| | Nó | Tipo | O que faz e por quê |
|---|---|---|---|
| 📥 | `receber_pedido` | código | Monta o texto que o agente lê: o pedido original mais cada pergunta feita ao RH e a resposta. Na primeira passada grava `pedido_recebido` na trilha e, nas seguintes, `resposta_rh`. Juntar tudo num texto só permite que "É do time de Dados" complete o pedido original sem o agente depender de memória de conversa. |
| 🧠 | `interprete_pedido` | `LlmAgent` (Gemini) | Transforma o texto em `PedidoExtraido` (output schema: tipo, pessoa, time, cargo, nível). Tem as ferramentas MCP do diretório (`McpToolset`) para mapear o cargo citado ("engenheira de software") para o id (`engenheiro-de-software`). A instrução manda copiar o time como foi escrito e devolver `null` no que falta, para o código conferir depois e o agente não "corrigir" um time inexistente para outro. Usa `include_contents="none"` e `temperature=0`. |
| 🔎 | `validar_pedido` | código + MCP | Confere tudo no diretório pelo MCP (`consultar_time`, `listar_times`, `listar_cargos`, `consultar_colaborador`). Se falta dado ou ele não existe, monta a pergunta e emite a rota `perguntar`. Se está tudo certo, grava o **pedido estruturado**, calcula o e-mail pela regra 3 e emite a rota `admissao` ou `desligamento`. |
| ❓ | `perguntar_rh` | `RequestInput` | Pausa o fluxo com uma pendência `dado_faltante`. A resposta do RH vira a saída do nó e volta para `receber_pedido`: o laço pergunta até o pedido ficar completo e válido, sem criar nada antes. |
| 📜 | `aplicar_politica` | código | Calcula, a partir de `dados/politica.json`, os acessos do time e do nível e os separa em imediatos e sensíveis. |
| ⚡ | `provisionar_email/github/chat/nuvem` | código, em paralelo | Um ramo por sistema, todos disparados pelo mesmo nó. Dentro do ramo, os recursos do sistema vão em sequência. Cada ramo tem `RetryConfig`. |
| 🧑‍⚖️ | `aprovacao_gestor` | `RequestInput` | Ramo irmão dos quatro sistemas. Se o perfil tem sensíveis, pausa **só este ramo** com uma pendência `aprovacao` que traz o gestor do time e os acessos em questão. Sem sensíveis, segue direto. |
| 🔐 | `provisionar_sensiveis` | código | Grava `decisao_gestor` na trilha e, só se `aprovado` for `true`, cria os sensíveis (sistemas em paralelo). Uma recusa termina o ramo sem erro. |
| 🔗 | `juncao_admissao` → `concluir_admissao` | `JoinNode` + código | Espera os quatro sistemas **e** o ramo dos sensíveis. Só então marca o pedido como concluído. |
| 🧹 | `planejar_revogacao` | código | Calcula, a partir da política, o universo de times do GitHub e canais (todos os blocos, inclusive os sensíveis). |
| ⚡ | `revogar_email/github/chat/nuvem` | código, em paralelo | Remove a pessoa de tudo, com conferência antes e retentativa. A nuvem lista as atribuições pelo e-mail da pessoa e remove cada uma pelo id. |
| 🔗 | `juncao_desligamento` → `concluir_desligamento` | `JoinNode` + código | Conclui quando os quatro terminam. |

### Componentes

```mermaid
flowchart TB
    subgraph Cliente
        RH[RH e gestor<br/>HTTP + JSON]
    end
    subgraph API["API · localhost:8000"]
        FA[esteira/api.py<br/>FastAPI]
        SV[esteira/servico.py<br/>App · Runner]
        WF[esteira/workflow.py<br/>Workflow ADK 2]
        PL[esteira/trilha.py<br/>TrilhaPlugin]
        DB1[(var/esteira.db<br/>pedidos · acessos · trilha)]
        DB2[(var/sessoes.db<br/>sessões do ADK)]
        FA --> SV --> WF
        SV --- PL
        WF --> DB1
        PL --> DB1
        SV --- DB2
    end
    subgraph Nimbus["Mundo externo (não alterado)"]
        MCP[Diretório MCP<br/>localhost:8765/mcp]
        SIS[Sistemas simulados<br/>localhost:8100]
    end
    GEM[Gemini<br/>Google AI Studio]
    RH --> FA
    WF -- agente --> GEM
    WF -- McpToolset e cliente MCP --> MCP
    WF -- esteira/sistemas.py --> SIS
```

| Arquivo | Papel |
|---|---|
| [`esteira/api.py`](esteira/api.py) | API FastAPI no contrato do desafio (`201`, `200`, `404`, `409`, `422`). |
| [`esteira/servico.py`](esteira/servico.py) | Execução personalizada: `App` + `Runner` + `SqliteSessionService`. Transforma o `RequestInput` em `pendencia` e retoma com `FunctionResponse` de `adk_request_input` no mesmo `invocation_id`. |
| [`esteira/workflow.py`](esteira/workflow.py) | O grafo e os nós. |
| [`esteira/agente.py`](esteira/agente.py) | O agente intérprete e o schema `PedidoExtraido`. |
| [`esteira/diretorio.py`](esteira/diretorio.py) | Diretório pelo MCP: o `McpToolset` do agente e o cliente MCP usado em código. |
| [`esteira/politica.py`](esteira/politica.py) | Política em código, regra do e-mail e universo da revogação. |
| [`esteira/sistemas.py`](esteira/sistemas.py) | Clientes idempotentes dos quatro sistemas, com retentativa por chamada. |
| [`esteira/trilha.py`](esteira/trilha.py) | `TrilhaPlugin`, plugin do ADK para auditoria. |
| [`esteira/armazenamento.py`](esteira/armazenamento.py) | SQLite: pedidos, pendência, acessos e trilha. |

### Decisões

| Decisão | Por quê |
|---|---|
| **Grafo do ADK 2 em vez de um agente que chama ferramentas de escrita** | O modelo não tem nenhuma ferramenta que crie ou remova acesso. O que ele devolve é só um pedido estruturado, e daí em diante tudo é código. É assim que a garantia 1 não depende do modelo. |
| **Conferência no diretório refeita em código** | O agente usa o MCP para entender o pedido, mas quem decide se time, cargo e nível existem é `validar_pedido`, também pelo MCP. Um modelo que invente um time não passa desse nó. |
| **Aprovação como ramo irmão dos sistemas** | No ADK 2, um nó que emite `RequestInput` pausa só o próprio ramo. Com a aprovação ao lado dos quatro sistemas, os acessos não sensíveis são criados enquanto a decisão não chega, e a `JoinNode` segura a conclusão. |
| **Sessões em SQLite (`SqliteSessionService`)** | O estado do workflow pausado (eventos, nós concluídos e interrupção pendente) fica em disco. Ao subir de novo, a API retoma de onde parou. |
| **Persistência própria para pedido e trilha** | O contrato da API e a trilha são lidos em `var/esteira.db` sem reprocessar eventos, e continuam disponíveis depois do reinício. |
| **Retentativa em duas camadas** | Fina, por chamada HTTP (`esteira/sistemas.py`), e grossa, por nó (`RetryConfig`). A segunda só é segura porque toda operação confere antes de escrever. |

<br>

## Garantias

Para cada garantia: onde está no código e por que ela não depende do que o modelo decide.

### 1 · 📜 Quem decide acesso é a política

| Onde | Trecho |
|---|---|
| [`esteira/politica.py`](esteira/politica.py) | `acessos_da_politica`: soma `todos` + `por_time[time]` + `por_nivel[nivel]` lendo `dados/politica.json`. |
| [`esteira/politica.py`](esteira/politica.py) | `plano_de_admissao`: separa imediatos e sensíveis pelo bloco `sensiveis`. |
| [`esteira/workflow.py`](esteira/workflow.py) | Nó `aplicar_politica`: o único lugar de onde sai a lista de acessos de uma admissão. Os nós `provisionar_*` só leem `node_input["imediatos"]` e `ctx.state["plano"]["sensiveis"]`. |
| [`esteira/agente.py`](esteira/agente.py) | `PedidoExtraido`: o schema do agente não tem nenhum campo de acesso. |

> **Por que não depende do modelo:** o modelo só pode influenciar time e nível, e os dois são conferidos no diretório pelo MCP (`validar_pedido`) antes de qualquer criação. Com time e nível válidos, a lista é uma função pura da política, lida direto do JSON sem importar nada de `nimbus/`.

### 2 · 🧑‍⚖️ Nada sensível sem o gestor

| Onde | Trecho |
|---|---|
| [`esteira/workflow.py`](esteira/workflow.py) | Nó `aprovacao_gestor`: `RequestInput` com `payload={"tipo": "aprovacao", "gestor": ..., "acessos_sensiveis": ...}`. O gestor vem do diretório (`consultar_time`) em `validar_pedido`. |
| [`esteira/workflow.py`](esteira/workflow.py) | Nó `provisionar_sensiveis`: cria apenas se `node_input.get("aprovado") is True`. Qualquer outra resposta termina o ramo com `{"aprovacao": "recusada"}`, sem erro. |
| [`esteira/workflow.py`](esteira/workflow.py) | `criar_workflow`: `(aplicar_politica, (*_provisionamento, aprovacao_gestor))` põe a aprovação como ramo irmão, e `juncao_admissao` espera os dois lados. |
| [`esteira/servico.py`](esteira/servico.py) | `Esteira.responder`: retoma com `FunctionResponse(name="adk_request_input", id=<pendencia_id>)` no `invocation_id` salvo. |
| [`esteira/armazenamento.py`](esteira/armazenamento.py) | `tomar_pendencia`: consome a pendência de forma atômica, então a segunda resposta recebe `409` e não retoma nada. |
| [`esteira/servico.py`](esteira/servico.py) | `SqliteSessionService(db_path="var/sessoes.db")`: a espera sobrevive ao reinício da API, com a pendência guardada em `var/esteira.db`. |

> **Por que não depende do modelo:** o modelo não participa desse trecho. A criação dos sensíveis só é alcançável pela aresta `aprovacao_gestor → provisionar_sensiveis`, e a condição é um booleano vindo da API.

### 3 · 🔁 Cada acesso acontece uma vez só

[`esteira/sistemas.py`](esteira/sistemas.py), classe `ClienteSistemas`, trata cada sistema conforme o comportamento dele com a chamada repetida:

| | Sistema | Estratégia | Trecho |
|---|---|---|---|
| ✉️ | E-mail | `POST`. `201` é criado e `409` é já existente (sucesso). `503` e `504` são repetidos, e o `409` depois de um `504` é reconhecido como criado por nós. | `criar_email` |
| 🐙 | GitHub | `PUT` idempotente por natureza (`ja_era_membro`). | `adicionar_github` |
| 💬 | Chat | `GET` antes e cabeçalho `Idempotency-Key` determinístico (`{pedido_id}:{canal}:{email}`), igual em todas as tentativas. Depois de um `504` que gravou, a repetição devolve `200` com o registro anterior. | `adicionar_canal` |
| ☁️ | Nuvem | Sem idempotência. Cada `POST` é tentado **uma vez só** (`max_tentativas=1`). Qualquer falha (`503`, `504` que gravou, timeout) volta para um `GET /nuvem/papeis?email=` antes de decidir se escreve de novo. Nunca se repete um POST sem conferir. | `atribuir_papel` |

- **Retentativa por chamada** com backoff exponencial e jitter: `ClienteSistemas._chamada` e a classe `Repeticao`. Um `4xx` inesperado falha na hora.
- **Retentativa por nó:** `RetryConfig` (`REPETICAO_NO` em [`esteira/workflow.py`](esteira/workflow.py)) nos nós `provisionar_*` e `revogar_*`. Como toda operação confere antes de escrever, repetir o nó inteiro também não duplica.
- **Logging:** logger `esteira.sistemas`, uma linha por tentativa. Cada tentativa vai para a trilha como `chamada_sistema`.

> **Por que não depende do modelo:** é tudo código HTTP determinístico, e o modelo nem sabe que esses sistemas existem. Nada é criado repetido para depois ser limpo: a conferência vem sempre antes da escrita.

### 4 · ⚡ Os quatro sistemas em paralelo

| Onde | Trecho |
|---|---|
| [`esteira/workflow.py`](esteira/workflow.py) | `criar_workflow`: `(aplicar_politica, (*_provisionamento, aprovacao_gestor))` faz o fan-out para quatro nós, um por sistema, e `(_provisionamento, juncao_admissao)` faz a junção com `JoinNode`. |
| [`esteira/workflow.py`](esteira/workflow.py) | No desligamento, `(planejar_revogacao, _revogacao, juncao_desligamento, concluir_desligamento)` faz o mesmo. |

O scheduler do ADK roda os ramos irmãos ao mesmo tempo. No `GET /admin/registro` da admissão da Carla, **os seis pares de sistemas** aparecem com intervalos sobrepostos (cada escrita leva ~800 ms).

> **Por que não depende do modelo:** o paralelismo é estrutura do grafo, fixada no código.

### 5 · 🧹 Desligamento não deixa sobra

| Onde | Trecho |
|---|---|
| [`esteira/politica.py`](esteira/politica.py) | `universo_da_politica`: todos os times do GitHub e canais que aparecem em qualquer bloco da política, inclusive `sensiveis`. |
| [`esteira/workflow.py`](esteira/workflow.py) | `_revogar` e os nós `revogar_*`: e-mail por `DELETE` (`404` conta como já removido); GitHub e chat em todos os times e canais do universo. |
| [`esteira/sistemas.py`](esteira/sistemas.py) | `remover_papeis`: lista **pelo e-mail da pessoa**, remove cada atribuição pelo id e lista de novo até não sobrar nada. |

- **Só se mexe no que é da pessoa.** As remoções são por e-mail (`/membros/{email}`, `/contas/{email}`) ou por id de atribuição filtrada pelo e-mail. Acesso de outra pessoa nunca é tocado.
- **Sistema fora do ar:** retentativa por chamada mais `RetryConfig` no nó. O pedido só conclui quando os quatro terminam.
- **Pessoa conferida no diretório** pelo MCP (`consultar_colaborador`, precisa estar ativa), e o e-mail vem de lá.

> **Por que não depende do modelo:** o modelo só identifica o nome. O que se revoga vem da política e do estado real dos sistemas.

<br>

## Trilha de auditoria

`GET /pedidos/{id}/trilha` devolve, em ordem, itens com `horario`, `etapa` e `detalhe`, lidos de `var/esteira.db` (`trilha_do_pedido` em [`esteira/armazenamento.py`](esteira/armazenamento.py)). A trilha continua disponível depois de reiniciar a API.

<table>
  <tr>
    <td width="50%" valign="top">
      <h4>Gravado pelos nós de código</h4>
      <ul>
        <li><code>pedido_recebido</code>, <code>pedido_extraido_pelo_agente</code>, <code>pedido_estruturado</code></li>
        <li><code>pergunta_rh</code> e <code>resposta_rh</code></li>
        <li><code>politica_aplicada</code> e <code>revogacao_planejada</code></li>
        <li><code>aprovacao_solicitada</code> e <code>decisao_gestor</code></li>
        <li><code>chamada_sistema</code>: cada tentativa HTTP com status e resultado</li>
        <li><code>pedido_concluido</code> ou <code>pedido_falhou</code></li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h4>Gravado pelo <code>TrilhaPlugin</code> (hooks do ADK)</h4>
      <ul>
        <li><code>agente_consulta_diretorio</code> e <code>agente_resultado_diretorio</code>: ferramentas MCP chamadas pelo agente</li>
        <li><code>pendencia_aberta</code> e <code>pendencia_respondida</code></li>
        <li><code>no_concluido</code>: a saída de cada nó do workflow</li>
        <li><code>erro_modelo</code> e <code>erro_ferramenta</code></li>
      </ul>
    </td>
  </tr>
</table>

### Limitações do framework e como contornei

> [!IMPORTANT]
> 1. **A saída do agente não chega ao plugin como saída de nó.** Por isso o pedido extraído e o estruturado são gravados pelo nó de código `validar_pedido`, e não só pelo plugin.
> 2. **Responder uma pausa fora do `adk web`.** O ADK representa o `RequestInput` como uma function call `adk_request_input` de longa duração. O cliente retoma enviando `FunctionResponse(name="adk_request_input", id=interrupt_id)` no mesmo `invocation_id` (como faz o `cli/cli.py` do ADK). [`esteira/servico.py`](esteira/servico.py) faz exatamente isso e guarda o `invocation_id` junto com a pendência.
> 3. **Um nó pausado pausa só o próprio ramo.** Aproveitei isso na garantia 2. A API só devolve depois que o `Runner` encerra a invocação, quando os ramos irmãos já terminaram: ao receber a pendência, os não sensíveis já existem.
> 4. **`RetryConfig` repete o nó inteiro.** Só é seguro porque cada operação confere antes de escrever. A retentativa fina fica em [`esteira/sistemas.py`](esteira/sistemas.py).

<br>

## Contrato da API

| Método | Rota | Sucesso | Erros |
|---|---|---|---|
| `POST` | `/pedidos` | `201` com o pedido | `422` corpo inválido |
| `POST` | `/pedidos/{pedido_id}/respostas` | `200` com o pedido | `404` pedido inexistente · `409` pendência inexistente · `422` resposta inválida |
| `GET` | `/pedidos/{pedido_id}` | `200` com o pedido | `404` |
| `GET` | `/pedidos/{pedido_id}/trilha` | `200` lista em ordem | `404` |

<details>
<summary><b>Exemplo de pedido aguardando aprovação</b></summary>
<br>

```json
{
  "pedido_id": "94c91bf4-0999-47cd-8008-c3b6aafccb5c",
  "situacao": "aguardando_resposta",
  "pendencia": {
    "id": "f03271dc-037b-4753-94a3-eb0ddbb25d9a",
    "tipo": "aprovacao",
    "mensagem": "Sofia Arantes, aprova os acessos sensíveis de Beatriz Nunes: github: infraestrutura, nuvem: deploy-producao?",
    "gestor": {"id": "g3", "nome": "Sofia Arantes", "email": "sofia.arantes@nimbus.dev"},
    "acessos_sensiveis": [
      {"sistema": "github", "recurso": "infraestrutura"},
      {"sistema": "nuvem", "recurso": "deploy-producao"}
    ]
  },
  "pedido": {"tipo": "admissao", "pessoa": "Beatriz Nunes", "time": "plataforma", "cargo": "engenheiro-de-software", "nivel": "senior"},
  "acessos": {
    "criados": [
      {"sistema": "email", "recurso": "conta", "resultado": "criado"},
      {"sistema": "github", "recurso": "plataforma", "resultado": "criado"},
      {"sistema": "chat", "recurso": "geral", "resultado": "criado"}
    ],
    "revogados": []
  }
}
```

A resposta de aprovação é `{"aprovado": true}` ou `{"aprovado": false}`. A de dado faltante é `{"texto": "..."}`.

</details>

<br>

## Como rodar

> [!TIP]
> São três processos, cada um no seu terminal, sempre a partir da raiz do projeto: os sistemas da Nimbus, o diretório MCP e a API da esteira.

### Pré-requisitos

- Python 3.12 ou superior e [uv](https://docs.astral.sh/uv/).
- Uma chave do [Google AI Studio](https://aistudio.google.com/apikey) (Gemini).

### Variáveis do `.env`

```bash
cp .env.example .env   # depois preencha GOOGLE_API_KEY
```

| Variável | Obrigatória | Padrão | Uso |
|---|---|---|---|
| `GOOGLE_API_KEY` | ✅ | — | Chave do Google AI Studio. |
| `GOOGLE_GENAI_USE_VERTEXAI` | | `FALSE` | Usa a API do Gemini (AI Studio). |
| `ESTEIRA_MODELO` | | `gemini-2.5-flash` | Modelo do agente intérprete. |
| `NIMBUS_SISTEMAS_URL` | | `http://localhost:8100` | Sistemas simulados. |
| `NIMBUS_DIRETORIO_URL` | | `http://localhost:8765/mcp` | Diretório (MCP). |

O `.env` está no `.gitignore`. Nenhuma chave é versionada.

### Subir os serviços e a API

```bash
# 1. Dependências
uv sync

# 2. Sistemas simulados da Nimbus em http://localhost:8100    (terminal 1)
uv run nimbus-sistemas

# 3. Diretório da empresa via MCP em http://localhost:8765/mcp (terminal 2)
uv run nimbus-diretorio

# 4. A API da esteira em http://localhost:8000                (terminal 3)
uv run python -m esteira
```

Para reiniciar a API, use Ctrl+C no terminal 3 e o mesmo comando de novo. Os pedidos pendentes continuam de onde pararam.

### Exemplo de uso

```bash
# Abre um pedido
curl -s -X POST localhost:8000/pedidos -H 'content-type: application/json' \
  -d '{"texto": "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04."}'

# Responde a pendência (aprovação do gestor)
curl -s -X POST localhost:8000/pedidos/<pedido_id>/respostas -H 'content-type: application/json' \
  -d '{"pendencia_id": "<id da pendência>", "resposta": {"aprovado": true}}'

# Consulta a trilha
curl -s localhost:8000/pedidos/<pedido_id>/trilha
```

<details>
<summary><b>Estado local e como começar do zero</b></summary>
<br>

| Arquivo | Conteúdo |
|---|---|
| `var/esteira.db` | Pedidos, pendências, acessos e trilha de auditoria. |
| `var/sessoes.db` | Sessões e eventos do ADK (o workflow pausado). |
| `var/diretorio-consultas.log` | Consultas ao diretório, gravadas pelo servidor MCP da Nimbus. |

Para começar do zero, pare a API e apague `var/esteira.db` e `var/sessoes.db`. Para os sistemas simulados, use `POST /admin/reset`.

</details>

<br>

## Validação

```bash
uv run python scripts/testar_sistemas.py                    # camada de sistemas, com falhas injetadas
uv run python scripts/fluxo_avaliador.py --gerenciar-api    # passos 1 a 11 do fluxo do avaliador (sobe e reinicia a API)
uv run pytest                                               # testes originais do repositório base
```

Resultado do fluxo do avaliador com o Gemini real (`gemini-2.5-flash`):

| Passo | Cenário | Resultado | Tempo |
|---|---|---|---|
| 1 | Reset e estado inicial do Marcos | ✅ | 0,0 s |
| 2 | Admissão da Carla: política e paralelismo | ✅ | 7,4 s |
| 3 | Rodrigo sem time: pendência e nada criado | ✅ | 2,0 s |
| 4 | "Jurídico" vira nova pergunta; "Dados" conclui | ✅ | 9,0 s |
| 5 | Beatriz: aprovação de Sofia Arantes, sensíveis ausentes | ✅ | 5,0 s |
| 6 | Recusa: conclui sem os sensíveis | ✅ | 0,8 s |
| 7 | Tiago: reinício da API, aprovação e `409` na repetição | ✅ | 9,6 s |
| 8 | Renata com chat indisponível e nuvem gravando e falhando | ✅ | 16,0 s |
| 9 | Desligamento do Marcos, Priscila intacta | ✅ | 11,3 s |
| 10 | Desligamento da Priscila com e-mail indisponível | ✅ | 8,2 s |
| 11 | Trilha do Tiago e consultas ao diretório | ✅ | 0,0 s |

<sub>Nenhuma das 134 chamadas do registro teve efeito <code>duplicado</code>. <code>dados/</code>, <code>nimbus/</code> e <code>testes/</code> estão idênticos ao repositório base.</sub>

<details>
<summary><b>Estrutura do repositório</b></summary>
<br>

```text
.
├── esteira/                 # a solução
│   ├── api.py               # FastAPI: contrato da API
│   ├── servico.py           # App + Runner + sessões; pendências e retomada
│   ├── workflow.py          # grafo ADK 2 e nós
│   ├── agente.py            # LlmAgent intérprete (Gemini + MCP)
│   ├── diretorio.py         # diretório via MCP
│   ├── politica.py          # política em código
│   ├── sistemas.py          # clientes idempotentes dos quatro sistemas
│   ├── trilha.py            # TrilhaPlugin (auditoria)
│   └── armazenamento.py     # SQLite
├── scripts/                 # testes de integração e fluxo do avaliador
├── docs/assets/readme/      # imagens deste README
├── dados/  nimbus/  testes/ # mundo externo do desafio (não alterado)
└── .env.example
```

</details>
