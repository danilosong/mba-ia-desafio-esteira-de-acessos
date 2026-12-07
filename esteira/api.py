"""API HTTP da esteira de acessos (contrato do enunciado)."""

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from esteira import armazenamento
from esteira.servico import Esteira, PedidoNaoEncontrado, PendenciaInexistente, RespostaInvalida


class NovoPedido(BaseModel):
    texto: str = Field(min_length=1)


class Resposta(BaseModel):
    pendencia_id: str
    resposta: dict[str, Any]


@asynccontextmanager
async def ciclo_de_vida(app: FastAPI):
    app.state.esteira = Esteira()
    yield
    await app.state.esteira.fechar()


app = FastAPI(title="Esteira de acessos da Nimbus", lifespan=ciclo_de_vida)


def _esteira(request: Request) -> Esteira:
    return request.app.state.esteira


@app.exception_handler(PedidoNaoEncontrado)
async def _nao_encontrado(_: Request, erro: PedidoNaoEncontrado) -> JSONResponse:
    return JSONResponse(status_code=404, content={"erro": "pedido não encontrado", "pedido_id": str(erro)})


@app.exception_handler(PendenciaInexistente)
async def _sem_pendencia(_: Request, erro: PendenciaInexistente) -> JSONResponse:
    return JSONResponse(status_code=409, content={"erro": "não existe pendência com esse id nesse pedido"})


@app.exception_handler(RespostaInvalida)
async def _resposta_invalida(_: Request, erro: RespostaInvalida) -> JSONResponse:
    return JSONResponse(status_code=422, content={"erro": str(erro)})


@app.exception_handler(RequestValidationError)
async def _requisicao_invalida(_: Request, erro: RequestValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"erro": "requisição inválida", "detalhes": erro.errors()})


@app.post("/pedidos", status_code=201)
async def abrir_pedido(corpo: NovoPedido, request: Request) -> dict[str, Any]:
    return await _esteira(request).abrir(corpo.texto)


@app.post("/pedidos/{pedido_id}/respostas")
async def responder_pendencia(pedido_id: str, corpo: Resposta, request: Request) -> dict[str, Any]:
    return await _esteira(request).responder(pedido_id, corpo.pendencia_id, corpo.resposta)


@app.get("/pedidos/{pedido_id}")
async def consultar_pedido(pedido_id: str, request: Request) -> dict[str, Any]:
    return _esteira(request).visao(pedido_id)


@app.get("/pedidos/{pedido_id}/trilha")
async def consultar_trilha(pedido_id: str, request: Request) -> list[dict[str, Any]]:
    _esteira(request).visao(pedido_id)  # 404 se não existir
    return armazenamento.trilha_do_pedido(pedido_id)


def main() -> None:
    import uvicorn

    from esteira.config import API_HOST, API_PORTA

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    uvicorn.run(app, host=API_HOST, port=API_PORTA)
