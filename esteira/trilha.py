"""Plugin de auditoria: grava na trilha o que acontece dentro do Runner.

Complementa o que os nós de código gravam explicitamente (pedido estruturado,
política, decisão do gestor e cada chamada aos sistemas). O plugin enxerga:
- as ferramentas MCP que o agente chama no diretório;
- cada pendência aberta (RequestInput) e cada resposta humana recebida;
- a saída de cada nó do workflow;
- erros de modelo, de ferramenta e de execução.

Limitação conhecida (ver README): a saída do agente não chega ao plugin como
saída de nó, por isso o pedido extraído é gravado pelo nó `validar_pedido`.
"""

import logging
from typing import Any

from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext

from esteira import armazenamento

logger = logging.getLogger("esteira.trilha")

_NOME_REQUEST_INPUT = "adk_request_input"


def _pedido_de(contexto: Any) -> str | None:
    try:
        return contexto.session.state.get("pedido_id")
    except AttributeError:
        return None


def _resumir(valor: Any, limite: int = 2000) -> Any:
    texto = repr(valor)
    return valor if len(texto) <= limite else texto[:limite] + "..."


class TrilhaPlugin(BasePlugin):
    def __init__(self) -> None:
        super().__init__(name="trilha_auditoria")

    def _gravar(self, pedido_id: str | None, etapa: str, detalhe: Any) -> None:
        if not pedido_id:
            return
        try:
            armazenamento.registrar_trilha(pedido_id, etapa, detalhe)
        except Exception:  # a auditoria nunca derruba o fluxo, mas fica no log
            logger.exception("falha ao gravar trilha %s", etapa)

    async def on_user_message_callback(self, *, invocation_context: InvocationContext, user_message):
        pedido_id = _pedido_de(invocation_context)
        for parte in (user_message.parts or []) if user_message else []:
            resposta = parte.function_response
            if resposta is not None and resposta.name == _NOME_REQUEST_INPUT:
                self._gravar(pedido_id, "pendencia_respondida", {"id": resposta.id, "resposta": resposta.response})
        return None

    async def before_tool_callback(self, *, tool: BaseTool, tool_args: dict[str, Any], tool_context: ToolContext):
        self._gravar(_pedido_de(tool_context), "agente_consulta_diretorio", {"ferramenta": tool.name, "argumentos": tool_args})
        return None

    async def after_tool_callback(
        self, *, tool: BaseTool, tool_args: dict[str, Any], tool_context: ToolContext, result: dict
    ):
        self._gravar(
            _pedido_de(tool_context),
            "agente_resultado_diretorio",
            {"ferramenta": tool.name, "resultado": _resumir(result)},
        )
        return None

    async def on_tool_error_callback(self, *, tool: BaseTool, tool_args: dict[str, Any], tool_context: ToolContext, error: Exception):
        self._gravar(_pedido_de(tool_context), "erro_ferramenta", {"ferramenta": tool.name, "erro": str(error)})
        return None

    async def on_model_error_callback(self, *, callback_context, llm_request, error: Exception):
        self._gravar(_pedido_de(callback_context), "erro_modelo", {"erro": str(error)})
        return None

    async def on_event_callback(self, *, invocation_context: InvocationContext, event: Event):
        pedido_id = _pedido_de(invocation_context)
        for chamada in event.get_function_calls():
            if chamada.name == _NOME_REQUEST_INPUT:
                args = chamada.args or {}
                self._gravar(
                    pedido_id,
                    "pendencia_aberta",
                    {"id": chamada.id, "mensagem": args.get("message"), "payload": args.get("payload")},
                )
        if event.output is not None and event.node_info and event.node_info.path:
            self._gravar(pedido_id, "no_concluido", {"no": event.node_info.path, "saida": _resumir(event.output)})
        return None
