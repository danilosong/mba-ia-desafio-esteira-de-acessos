"""Execução personalizada do workflow: App + Runner + sessões em SQLite.

Uma chamada executa o workflow até ele concluir ou parar numa pausa humana
(RequestInput). A pausa vira a `pendencia` do pedido; a resposta volta ao
mesmo invocation_id como FunctionResponse de `adk_request_input`, que é como
um cliente fora do `adk web` retoma uma pausa pendente.
"""

import asyncio
import logging
import uuid
from typing import Any

from google.adk.apps import App
from google.adk.runners import Runner
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from google.genai import types

from esteira import armazenamento
from esteira.config import BANCO_SESSOES, NOME_APP, USUARIO
from esteira.trilha import TrilhaPlugin
from esteira.workflow import criar_workflow

logger = logging.getLogger("esteira.servico")

NOME_REQUEST_INPUT = "adk_request_input"


class PedidoNaoEncontrado(LookupError):
    pass


class PendenciaInexistente(LookupError):
    pass


class RespostaInvalida(ValueError):
    pass


class Esteira:
    def __init__(self) -> None:
        BANCO_SESSOES.parent.mkdir(parents=True, exist_ok=True)
        armazenamento.iniciar()
        self.sessoes = SqliteSessionService(db_path=str(BANCO_SESSOES))
        self.app = App(name=NOME_APP, root_agent=criar_workflow(), plugins=[TrilhaPlugin()])
        self.runner = Runner(app=self.app, session_service=self.sessoes)
        # O avaliador abre um pedido por vez; a trava evita corrida se isso mudar.
        self._trava = asyncio.Lock()

    async def fechar(self) -> None:
        await self.runner.close()

    # Visão pública do pedido (contrato da API)

    def visao(self, pedido_id: str) -> dict[str, Any]:
        registro = armazenamento.obter_pedido(pedido_id)
        if registro is None:
            raise PedidoNaoEncontrado(pedido_id)
        pendencia = registro["pendencia"]
        if pendencia is not None:
            pendencia = {k: v for k, v in pendencia.items() if k != "invocation_id"}
        return {
            "pedido_id": pedido_id,
            "situacao": registro["situacao"],
            "pendencia": pendencia,
            "pedido": registro["pedido"],
            "acessos": armazenamento.acessos_do_pedido(pedido_id),
        }

    # Operações

    async def abrir(self, texto: str) -> dict[str, Any]:
        pedido_id = str(uuid.uuid4())
        armazenamento.criar_pedido(pedido_id)
        await self.sessoes.create_session(
            app_name=NOME_APP, user_id=USUARIO, session_id=pedido_id, state={"pedido_id": pedido_id}
        )
        mensagem = types.Content(role="user", parts=[types.Part(text=texto)])
        await self._executar(pedido_id, mensagem, invocation_id=None)
        return self.visao(pedido_id)

    async def responder(self, pedido_id: str, pendencia_id: str, resposta: dict[str, Any]) -> dict[str, Any]:
        registro = armazenamento.obter_pedido(pedido_id)
        if registro is None:
            raise PedidoNaoEncontrado(pedido_id)
        pendencia = registro["pendencia"]
        if pendencia is None or pendencia.get("id") != pendencia_id:
            raise PendenciaInexistente(pendencia_id)
        conteudo = self._validar_resposta(pendencia, resposta)
        # Consome a pendência antes de retomar: uma segunda resposta igual recebe 409.
        if armazenamento.tomar_pendencia(pedido_id, pendencia_id) is None:
            raise PendenciaInexistente(pendencia_id)
        armazenamento.atualizar_pedido(pedido_id, situacao="em_andamento")
        mensagem = types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        id=pendencia_id, name=NOME_REQUEST_INPUT, response=conteudo
                    )
                )
            ],
        )
        await self._executar(pedido_id, mensagem, invocation_id=pendencia["invocation_id"])
        return self.visao(pedido_id)

    @staticmethod
    def _validar_resposta(pendencia: dict[str, Any], resposta: dict[str, Any]) -> dict[str, Any]:
        if pendencia["tipo"] == "aprovacao":
            if not isinstance(resposta.get("aprovado"), bool):
                raise RespostaInvalida('a resposta de aprovação é {"aprovado": true} ou {"aprovado": false}')
            return {"aprovado": resposta["aprovado"]}
        texto = resposta.get("texto")
        if not isinstance(texto, str) or not texto.strip():
            raise RespostaInvalida('a resposta a dado faltante é {"texto": "..."}')
        return {"texto": texto.strip()}

    async def _executar(self, pedido_id: str, mensagem: types.Content, invocation_id: str | None) -> None:
        pendencia: dict[str, Any] | None = None
        async with self._trava:
            try:
                async for evento in self.runner.run_async(
                    user_id=USUARIO, session_id=pedido_id, new_message=mensagem, invocation_id=invocation_id
                ):
                    nova = self._pendencia_do_evento(evento)
                    if nova is not None:
                        pendencia = nova
            except Exception as erro:
                logger.exception("pedido %s falhou", pedido_id)
                armazenamento.registrar_trilha(pedido_id, "pedido_falhou", {"erro": repr(erro)})
                armazenamento.atualizar_pedido(pedido_id, situacao="falhou", erro=repr(erro))
                return

        situacao = (armazenamento.obter_pedido(pedido_id) or {}).get("situacao")
        if pendencia is not None:
            armazenamento.atualizar_pedido(pedido_id, situacao="aguardando_resposta", pendencia=pendencia)
        elif situacao != "concluido":
            armazenamento.registrar_trilha(pedido_id, "pedido_falhou", {"erro": "workflow terminou sem concluir"})
            armazenamento.atualizar_pedido(pedido_id, situacao="falhou", erro="workflow terminou sem concluir")

    @staticmethod
    def _pendencia_do_evento(evento: Any) -> dict[str, Any] | None:
        if not evento.long_running_tool_ids:
            return None
        for chamada in evento.get_function_calls():
            if chamada.name != NOME_REQUEST_INPUT or chamada.id not in evento.long_running_tool_ids:
                continue
            args = chamada.args or {}
            payload = dict(args.get("payload") or {})
            tipo = payload.pop("tipo", "dado_faltante")
            pendencia = {"id": chamada.id, "tipo": tipo, "mensagem": args.get("message")}
            if tipo == "aprovacao":
                gestor = payload.get("gestor") or {}
                sensiveis = payload.get("acessos_sensiveis") or {}
                pendencia["gestor"] = gestor
                pendencia["acessos_sensiveis"] = [
                    {"sistema": "github", "recurso": t} for t in sensiveis.get("times_github", [])
                ] + [{"sistema": "chat", "recurso": c} for c in sensiveis.get("canais", [])] + [
                    {"sistema": "nuvem", "recurso": p} for p in sensiveis.get("papeis_nuvem", [])
                ]
            pendencia["invocation_id"] = evento.invocation_id
            return pendencia
        return None
