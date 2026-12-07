"""Cliente do diretório da Nimbus, sempre pelo servidor MCP.

O agente usa o diretório como ferramenta (McpToolset em `agente.py`) e o
workflow confere o pedido extraído aqui, em código, também pelo MCP. Nunca se
lê o arquivo de dados do diretório diretamente.
"""

import json
import logging
from typing import Any

from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StreamableHTTPConnectionParams
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from esteira.config import DIRETORIO_MCP_URL

logger = logging.getLogger("esteira.diretorio")

FERRAMENTAS_DO_AGENTE = ["listar_times", "listar_cargos", "consultar_time", "consultar_colaborador"]


def toolset_do_diretorio() -> McpToolset:
    """Ferramentas MCP do diretório expostas ao agente intérprete (somente leitura)."""
    return McpToolset(
        connection_params=StreamableHTTPConnectionParams(url=DIRETORIO_MCP_URL, timeout=10.0),
        tool_filter=FERRAMENTAS_DO_AGENTE,
    )


class ErroDiretorio(RuntimeError):
    pass


async def chamar(ferramenta: str, **argumentos: Any) -> dict[str, Any]:
    """Chama uma ferramenta do servidor MCP do diretório e devolve o resultado em dict."""
    try:
        async with streamablehttp_client(DIRETORIO_MCP_URL) as (leitura, escrita, _):
            async with ClientSession(leitura, escrita) as sessao:
                await sessao.initialize()
                resultado = await sessao.call_tool(ferramenta, argumentos)
    except Exception as erro:  # noqa: BLE001 - qualquer falha de transporte vira ErroDiretorio
        raise ErroDiretorio(f"falha ao consultar o diretório ({ferramenta}): {erro}") from erro
    if resultado.isError:
        raise ErroDiretorio(f"o diretório recusou {ferramenta}: {resultado.content}")
    if resultado.structuredContent is not None:
        dados = resultado.structuredContent
        # FastMCP embrulha retornos não-objeto em {"result": ...}
        return dados.get("result", dados) if set(dados) == {"result"} else dados
    texto = "".join(getattr(parte, "text", "") for parte in resultado.content)
    return json.loads(texto)


async def consultar_time(nome_ou_id: str) -> dict[str, Any]:
    return await chamar("consultar_time", nome_ou_id=nome_ou_id)


async def listar_times() -> list[dict[str, Any]]:
    return (await chamar("listar_times"))["times"]


async def listar_cargos() -> dict[str, Any]:
    return await chamar("listar_cargos")


async def consultar_colaborador(nome_ou_email: str) -> dict[str, Any]:
    return await chamar("consultar_colaborador", nome_ou_email=nome_ou_email)
