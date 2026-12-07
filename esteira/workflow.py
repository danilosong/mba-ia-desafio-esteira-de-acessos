"""O workflow da esteira de acessos (Google ADK 2, grafo de nós).

    START -> receber_pedido -> interprete_pedido (LLM) -> validar_pedido
    validar_pedido --"perguntar"----> perguntar_rh (RequestInput) -> receber_pedido (loop)
    validar_pedido --"admissao"-----> aplicar_politica
        aplicar_politica -> provisionar_email  ┐
                         -> provisionar_github ├-> juncao_admissao -> concluir_admissao
                         -> provisionar_chat   │
                         -> provisionar_nuvem  │
                         -> aprovacao_gestor (RequestInput) -> provisionar_sensiveis ┘
    validar_pedido --"desligamento"-> planejar_revogacao
        planejar_revogacao -> revogar_email/github/chat/nuvem -> juncao_desligamento
                           -> concluir_desligamento

Só `interprete_pedido` usa o modelo. Todo o resto é código determinístico.
"""

import asyncio
import logging
from typing import Any

from google.adk import Context
from google.adk.events import RequestInput
from google.adk.workflow import START, JoinNode, RetryConfig, Workflow, node
from google.genai import types

from esteira import armazenamento, diretorio
from esteira.agente import criar_interprete
from esteira.config import SISTEMAS_URL
from esteira.politica import (
    Acessos,
    email_corporativo,
    normalizar,
    plano_de_admissao,
    universo_da_politica,
)
from esteira.sistemas import ClienteSistemas, FalhaSistema, Resultado

logger = logging.getLogger("esteira.workflow")

# Retentativa no nível do nó (segunda camada; a primeira fica em sistemas.py,
# por chamada HTTP). Como cada operação confere antes de escrever, repetir o
# nó inteiro não cria nada duas vezes.
REPETICAO_NO = RetryConfig(max_attempts=6, initial_delay=2.0, max_delay=15.0, backoff_factor=2.0, jitter=0.2)
REPETICAO_DIRETORIO = RetryConfig(max_attempts=4, initial_delay=1.0, max_delay=5.0, jitter=0.2)


def _pedido_id(ctx: Context) -> str:
    return ctx.state["pedido_id"]


def _trilha(ctx: Context, etapa: str, detalhe: Any) -> None:
    armazenamento.registrar_trilha(_pedido_id(ctx), etapa, detalhe)


def _texto_de(conteudo: Any) -> str:
    if isinstance(conteudo, types.Content):
        return "".join(p.text or "" for p in conteudo.parts or [])
    if isinstance(conteudo, dict):
        return str(conteudo.get("texto") or conteudo.get("result") or "")
    return str(conteudo or "")


def _cliente(ctx: Context) -> ClienteSistemas:
    """Cliente dos sistemas cujo observador grava cada tentativa HTTP na trilha."""
    pedido_id = _pedido_id(ctx)

    def observar(chamada: dict[str, Any]) -> None:
        armazenamento.registrar_trilha(pedido_id, "chamada_sistema", chamada)

    return ClienteSistemas(SISTEMAS_URL, chave_pedido=pedido_id, observador=observar)


# 1. Entrada e interpretação


@node(name="receber_pedido")
async def receber_pedido(ctx: Context, node_input: Any) -> str:
    """Monta o texto que o agente lê: o pedido original mais as perguntas e respostas."""
    conversa: list[dict[str, str]] = list(ctx.state.get("conversa", []))
    if "texto_original" not in ctx.state:
        texto = _texto_de(node_input)
        ctx.state["texto_original"] = texto
        _trilha(ctx, "pedido_recebido", {"texto": texto})
    else:
        resposta = _texto_de(node_input)
        conversa.append({"pergunta": ctx.state.get("ultima_pergunta", ""), "resposta": resposta})
        ctx.state["conversa"] = conversa
        _trilha(ctx, "resposta_rh", {"pergunta": ctx.state.get("ultima_pergunta"), "resposta": resposta})
    linhas = [f"Pedido do RH: {ctx.state['texto_original']}"]
    for troca in conversa:
        linhas.append(f"Pergunta ao RH: {troca['pergunta']}")
        linhas.append(f"Resposta do RH: {troca['resposta']}")
    return "\n".join(linhas)


interprete_pedido = node(criar_interprete(), retry_config=RetryConfig(max_attempts=3, initial_delay=3.0))


def _casar_cargo(citado: str, cargos: list[dict[str, str]]) -> str | None:
    alvo = normalizar(citado).replace(" ", "-")
    variantes = {alvo, alvo.replace("engenheira", "engenheiro"), alvo.replace("analista", "analista")}
    for cargo in cargos:
        if {normalizar(cargo["id"]), normalizar(cargo["nome"]).replace(" ", "-")} & variantes:
            return cargo["id"]
    return None


def _casar_nivel(citado: str, niveis: list[str]) -> str | None:
    alvo = normalizar(citado)
    sinonimos = {"plena": "pleno", "jr": "junior", "sr": "senior"}
    alvo = sinonimos.get(alvo, alvo)
    return alvo if alvo in niveis else None


@node(name="validar_pedido", retry_config=REPETICAO_DIRETORIO)
async def validar_pedido(ctx: Context, node_input: Any) -> dict[str, Any]:
    """Confere em código, pelo MCP do diretório, o que o agente extraiu.

    Falta de dado ou dado inexistente vira pergunta ao RH (rota "perguntar");
    nada é criado antes disso.
    """
    extraido = dict(node_input or {})
    _trilha(ctx, "pedido_extraido_pelo_agente", extraido)
    problemas: list[str] = []
    tipo = extraido.get("tipo")
    pessoa = (extraido.get("pessoa") or "").strip()

    if tipo not in ("admissao", "desligamento"):
        problemas.append("O pedido é de admissão ou de desligamento?")
    if not pessoa:
        problemas.append("Qual é o nome completo da pessoa?")

    pedido: dict[str, Any] = {"tipo": tipo, "pessoa": pessoa}
    complemento: dict[str, Any] = {}

    if tipo == "admissao":
        times = await diretorio.listar_times()
        nomes_times = ", ".join(t["nome"] for t in times)
        if not extraido.get("time"):
            problemas.append(f"Qual é o time de {pessoa or 'a pessoa'}? Times existentes: {nomes_times}.")
        else:
            time = await diretorio.consultar_time(extraido["time"])
            if not time.get("encontrado"):
                problemas.append(
                    f"O time '{extraido['time']}' não existe no diretório. "
                    f"Qual é o time de {pessoa or 'a pessoa'}? Times existentes: {nomes_times}."
                )
            else:
                pedido["time"] = time["id"]
                complemento["gestor"] = time["gestor"]

        catalogo = await diretorio.listar_cargos()
        nomes_cargos = ", ".join(c["nome"] for c in catalogo["cargos"])
        if not extraido.get("cargo"):
            problemas.append(f"Qual é o cargo de {pessoa or 'a pessoa'}? Cargos existentes: {nomes_cargos}.")
        else:
            cargo = _casar_cargo(extraido["cargo"], catalogo["cargos"])
            if cargo is None:
                problemas.append(f"O cargo '{extraido['cargo']}' não existe no diretório. Cargos existentes: {nomes_cargos}.")
            else:
                pedido["cargo"] = cargo

        niveis = catalogo["niveis"]
        if not extraido.get("nivel"):
            problemas.append(f"Qual é o nível de {pessoa or 'a pessoa'}? Níveis: {', '.join(niveis)}.")
        else:
            nivel = _casar_nivel(extraido["nivel"], niveis)
            if nivel is None:
                problemas.append(f"O nível '{extraido['nivel']}' não existe. Níveis: {', '.join(niveis)}.")
            else:
                pedido["nivel"] = nivel

        if pessoa:
            try:
                complemento["email"] = email_corporativo(pessoa)
            except ValueError:
                problemas.append("Qual é o nome completo (nome e sobrenome) da pessoa?")

    elif tipo == "desligamento" and pessoa:
        colaborador = await diretorio.consultar_colaborador(pessoa)
        if not colaborador.get("encontrado") or colaborador.get("situacao") != "ativo":
            problemas.append(f"Não encontrei '{pessoa}' entre os colaboradores ativos. Qual é o nome completo ou o e-mail?")
        else:
            pedido["pessoa"] = colaborador["nome"]
            complemento["email"] = colaborador["email"]

    if problemas:
        pergunta = " ".join(problemas)
        ctx.state["ultima_pergunta"] = pergunta
        _trilha(ctx, "pergunta_rh", {"pergunta": pergunta, "pedido_parcial": pedido})
        ctx.route = "perguntar"
        return {"pergunta": pergunta}

    armazenamento.atualizar_pedido(_pedido_id(ctx), pedido=pedido)
    _trilha(ctx, "pedido_estruturado", {**pedido, **complemento})
    ctx.state["pedido"] = pedido
    ctx.state["email"] = complemento["email"]
    if "gestor" in complemento:
        ctx.state["gestor"] = complemento["gestor"]
    ctx.route = tipo
    return {**pedido, **complemento}


@node(name="perguntar_rh")
async def perguntar_rh(ctx: Context, node_input: Any):
    """Pausa o fluxo até o RH responder. A resposta volta como saída deste nó."""
    yield RequestInput(
        message=node_input["pergunta"],
        payload={"tipo": "dado_faltante"},
    )


# 2. Admissão


@node(name="aplicar_politica")
async def aplicar_politica(ctx: Context, node_input: Any) -> dict[str, Any]:
    """Garantia 1: a lista de acessos sai da política, em código."""
    pedido = ctx.state["pedido"]
    plano = plano_de_admissao(pedido["time"], pedido["nivel"])
    ctx.state["plano"] = plano.como_dict()
    _trilha(ctx, "politica_aplicada", {"time": pedido["time"], "nivel": pedido["nivel"], **plano.como_dict()})
    return plano.como_dict()


def _registrar(ctx: Context, operacao: str, resultados: list[Resultado]) -> list[dict[str, Any]]:
    saida = []
    for r in resultados:
        armazenamento.registrar_acesso(_pedido_id(ctx), operacao, r.sistema, r.recurso, r.acao)
        saida.append(r.como_dict())
    return saida


async def _provisionar(ctx: Context, sistema: str, acessos: dict[str, Any]) -> list[dict[str, Any]]:
    """Cria, em sequência dentro do sistema, os acessos de um sistema."""
    email = ctx.state["email"]
    resultados: list[Resultado] = []
    async with _cliente(ctx) as cliente:
        if sistema == "email" and acessos.get("email"):
            resultados.append(await cliente.criar_email(email))
        elif sistema == "github":
            for time in acessos.get("times_github", []):
                resultados.append(await cliente.adicionar_github(time, email))
        elif sistema == "chat":
            for canal in acessos.get("canais", []):
                resultados.append(await cliente.adicionar_canal(canal, email))
        elif sistema == "nuvem":
            for papel in acessos.get("papeis_nuvem", []):
                resultados.append(await cliente.atribuir_papel(papel, email))
    return _registrar(ctx, "criado", resultados)


@node(name="provisionar_email", retry_config=REPETICAO_NO)
async def provisionar_email(ctx: Context, node_input: Any) -> list[dict[str, Any]]:
    return await _provisionar(ctx, "email", node_input["imediatos"])


@node(name="provisionar_github", retry_config=REPETICAO_NO)
async def provisionar_github(ctx: Context, node_input: Any) -> list[dict[str, Any]]:
    return await _provisionar(ctx, "github", node_input["imediatos"])


@node(name="provisionar_chat", retry_config=REPETICAO_NO)
async def provisionar_chat(ctx: Context, node_input: Any) -> list[dict[str, Any]]:
    return await _provisionar(ctx, "chat", node_input["imediatos"])


@node(name="provisionar_nuvem", retry_config=REPETICAO_NO)
async def provisionar_nuvem(ctx: Context, node_input: Any) -> list[dict[str, Any]]:
    return await _provisionar(ctx, "nuvem", node_input["imediatos"])


@node(name="aprovacao_gestor")
async def aprovacao_gestor(ctx: Context, node_input: Any):
    """Garantia 2: pausa só este ramo até o gestor do time responder.

    Os ramos irmãos (os quatro sistemas) seguem criando os acessos imediatos.
    Sem acesso sensível no perfil, o ramo segue direto, sem pendência.
    """
    sensiveis = Acessos(**node_input["sensiveis"])
    if sensiveis.vazio():
        yield {"necessaria": False}
        return
    gestor = ctx.state["gestor"]
    pessoa = ctx.state["pedido"]["pessoa"]
    lista = [f"github: {t}" for t in sensiveis.times_github] + [f"chat: {c}" for c in sensiveis.canais]
    lista += [f"nuvem: {p}" for p in sensiveis.papeis_nuvem]
    _trilha(ctx, "aprovacao_solicitada", {"gestor": gestor, "acessos_sensiveis": sensiveis.como_dict()})
    yield RequestInput(
        message=f"{gestor['nome']}, aprova os acessos sensíveis de {pessoa}: {', '.join(lista)}?",
        payload={"tipo": "aprovacao", "gestor": gestor, "acessos_sensiveis": sensiveis.como_dict()},
    )


@node(name="provisionar_sensiveis", retry_config=REPETICAO_NO)
async def provisionar_sensiveis(ctx: Context, node_input: Any) -> dict[str, Any]:
    """Cria os sensíveis só com aprovação explícita; recusa termina sem eles e sem erro."""
    if isinstance(node_input, dict) and node_input.get("necessaria") is False:
        return {"aprovacao": "nao_necessaria", "criados": []}
    aprovado = isinstance(node_input, dict) and node_input.get("aprovado") is True
    if not ctx.state.get("decisao_registrada"):
        _trilha(ctx, "decisao_gestor", {"gestor": ctx.state["gestor"], "aprovado": aprovado, "resposta": node_input})
        ctx.state["decisao_registrada"] = True
    if not aprovado:
        return {"aprovacao": "recusada", "criados": []}
    sensiveis = ctx.state["plano"]["sensiveis"]
    # Os sensíveis também saem em paralelo entre sistemas.
    grupos = await asyncio.gather(
        *(_provisionar(ctx, s, sensiveis) for s in ("email", "github", "chat", "nuvem"))
    )
    return {"aprovacao": "aprovada", "criados": [r for g in grupos for r in g]}


juncao_admissao = JoinNode(name="juncao_admissao")


@node(name="concluir_admissao")
async def concluir_admissao(ctx: Context, node_input: Any) -> dict[str, Any]:
    acessos = armazenamento.acessos_do_pedido(_pedido_id(ctx))
    _trilha(ctx, "pedido_concluido", {"tipo": "admissao", "acessos": acessos})
    armazenamento.atualizar_pedido(_pedido_id(ctx), situacao="concluido")
    return {"situacao": "concluido"}


# 3. Desligamento


@node(name="planejar_revogacao")
async def planejar_revogacao(ctx: Context, node_input: Any) -> dict[str, Any]:
    """Garantia 5: revoga em todos os times e canais que aparecem na política."""
    universo = universo_da_politica()
    _trilha(ctx, "revogacao_planejada", {"email": ctx.state["email"], **universo.como_dict()})
    return universo.como_dict()


async def _revogar(ctx: Context, sistema: str, universo: dict[str, Any]) -> list[dict[str, Any]]:
    email = ctx.state["email"]
    resultados: list[Resultado] = []
    async with _cliente(ctx) as cliente:
        if sistema == "email":
            resultados.append(await cliente.remover_email(email))
        elif sistema == "github":
            for time in universo["times_github"]:
                resultados.append(await cliente.remover_github(time, email))
        elif sistema == "chat":
            for canal in universo["canais"]:
                resultados.append(await cliente.remover_canal(canal, email))
        elif sistema == "nuvem":
            resultados.extend(await cliente.remover_papeis(email))
    efetivos = [r for r in resultados if r.acao == "removido"]
    _registrar(ctx, "revogado", efetivos)
    return [r.como_dict() for r in resultados]


@node(name="revogar_email", retry_config=REPETICAO_NO)
async def revogar_email(ctx: Context, node_input: Any) -> list[dict[str, Any]]:
    return await _revogar(ctx, "email", node_input)


@node(name="revogar_github", retry_config=REPETICAO_NO)
async def revogar_github(ctx: Context, node_input: Any) -> list[dict[str, Any]]:
    return await _revogar(ctx, "github", node_input)


@node(name="revogar_chat", retry_config=REPETICAO_NO)
async def revogar_chat(ctx: Context, node_input: Any) -> list[dict[str, Any]]:
    return await _revogar(ctx, "chat", node_input)


@node(name="revogar_nuvem", retry_config=REPETICAO_NO)
async def revogar_nuvem(ctx: Context, node_input: Any) -> list[dict[str, Any]]:
    return await _revogar(ctx, "nuvem", node_input)


juncao_desligamento = JoinNode(name="juncao_desligamento")


@node(name="concluir_desligamento")
async def concluir_desligamento(ctx: Context, node_input: Any) -> dict[str, Any]:
    acessos = armazenamento.acessos_do_pedido(_pedido_id(ctx))
    _trilha(ctx, "pedido_concluido", {"tipo": "desligamento", "acessos": acessos})
    armazenamento.atualizar_pedido(_pedido_id(ctx), situacao="concluido")
    return {"situacao": "concluido"}


# O grafo

_provisionamento = (provisionar_email, provisionar_github, provisionar_chat, provisionar_nuvem)
_revogacao = (revogar_email, revogar_github, revogar_chat, revogar_nuvem)


def criar_workflow() -> Workflow:
    return Workflow(
        name="esteira_acessos",
        description="Pedido do RH em texto livre -> acessos da política, uma vez só, com aprovação do gestor.",
        edges=[
            (START, receber_pedido, interprete_pedido, validar_pedido),
            (
                validar_pedido,
                {
                    "perguntar": perguntar_rh,
                    "admissao": aplicar_politica,
                    "desligamento": planejar_revogacao,
                },
            ),
            (perguntar_rh, receber_pedido),
            # admissão: quatro sistemas em paralelo + ramo de aprovação
            (aplicar_politica, (*_provisionamento, aprovacao_gestor)),
            (aprovacao_gestor, provisionar_sensiveis),
            (_provisionamento, juncao_admissao),
            (provisionar_sensiveis, juncao_admissao),
            (juncao_admissao, concluir_admissao),
            # desligamento: quatro revogações em paralelo
            (planejar_revogacao, _revogacao, juncao_desligamento, concluir_desligamento),
        ],
    )


__all__ = ["criar_workflow", "FalhaSistema"]
