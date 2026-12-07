"""Persistência da esteira em SQLite: pedidos, pendências, acessos e trilha.

Fica em `var/esteira.db`, separado das sessões do ADK (`var/sessoes.db`).
Tudo aqui sobrevive a um reinício da API.
"""

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from esteira.config import BANCO_ESTEIRA

_trava = threading.Lock()

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS pedidos (
    pedido_id     TEXT PRIMARY KEY,
    criado_em     TEXT NOT NULL,
    situacao      TEXT NOT NULL,
    pedido        TEXT,
    pendencia     TEXT,
    invocation_id TEXT,
    erro          TEXT
);
CREATE TABLE IF NOT EXISTS acessos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id TEXT NOT NULL,
    operacao  TEXT NOT NULL,   -- criado | revogado
    sistema   TEXT NOT NULL,
    recurso   TEXT NOT NULL,
    resultado TEXT NOT NULL,   -- acao devolvida pelo sistema
    horario   TEXT NOT NULL,
    UNIQUE (pedido_id, operacao, sistema, recurso)
);
CREATE TABLE IF NOT EXISTS trilha (
    seq       INTEGER PRIMARY KEY AUTOINCREMENT,
    pedido_id TEXT NOT NULL,
    horario   TEXT NOT NULL,
    etapa     TEXT NOT NULL,
    detalhe   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS trilha_pedido ON trilha (pedido_id, seq);
"""


def agora() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


@contextmanager
def _conexao() -> Iterator[sqlite3.Connection]:
    BANCO_ESTEIRA.parent.mkdir(parents=True, exist_ok=True)
    with _trava:
        conexao = sqlite3.connect(BANCO_ESTEIRA)
        conexao.row_factory = sqlite3.Row
        try:
            yield conexao
            conexao.commit()
        finally:
            conexao.close()


def iniciar() -> None:
    with _conexao() as c:
        c.executescript(_ESQUEMA)


def _json(valor: Any) -> str | None:
    return None if valor is None else json.dumps(valor, ensure_ascii=False, default=str)


# Pedidos


def criar_pedido(pedido_id: str) -> None:
    with _conexao() as c:
        c.execute(
            "INSERT INTO pedidos (pedido_id, criado_em, situacao) VALUES (?, ?, 'em_andamento')",
            (pedido_id, agora()),
        )


def obter_pedido(pedido_id: str) -> dict[str, Any] | None:
    with _conexao() as c:
        linha = c.execute("SELECT * FROM pedidos WHERE pedido_id = ?", (pedido_id,)).fetchone()
    if linha is None:
        return None
    pedido = dict(linha)
    pedido["pedido"] = json.loads(pedido["pedido"]) if pedido["pedido"] else None
    pedido["pendencia"] = json.loads(pedido["pendencia"]) if pedido["pendencia"] else None
    return pedido


def atualizar_pedido(pedido_id: str, **campos: Any) -> None:
    permitidos = {"situacao", "pedido", "pendencia", "invocation_id", "erro"}
    if not set(campos) <= permitidos:
        raise ValueError(f"campos inválidos: {set(campos) - permitidos}")
    valores = [_json(v) if k in ("pedido", "pendencia") else v for k, v in campos.items()]
    atribuicoes = ", ".join(f"{k} = ?" for k in campos)
    with _conexao() as c:
        c.execute(f"UPDATE pedidos SET {atribuicoes} WHERE pedido_id = ?", (*valores, pedido_id))


def tomar_pendencia(pedido_id: str, pendencia_id: str) -> dict[str, Any] | None:
    """Consome a pendência de forma atômica: só um chamador consegue respondê-la."""
    with _conexao() as c:
        linha = c.execute("SELECT pendencia FROM pedidos WHERE pedido_id = ?", (pedido_id,)).fetchone()
        if linha is None or not linha["pendencia"]:
            return None
        pendencia = json.loads(linha["pendencia"])
        if pendencia.get("id") != pendencia_id:
            return None
        c.execute("UPDATE pedidos SET pendencia = NULL WHERE pedido_id = ?", (pedido_id,))
    return pendencia


# Acessos


def registrar_acesso(pedido_id: str, operacao: str, sistema: str, recurso: str, resultado: str) -> None:
    with _conexao() as c:
        c.execute(
            "INSERT OR REPLACE INTO acessos (pedido_id, operacao, sistema, recurso, resultado, horario)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (pedido_id, operacao, sistema, recurso, resultado, agora()),
        )


def acessos_do_pedido(pedido_id: str) -> dict[str, list[dict[str, Any]]]:
    with _conexao() as c:
        linhas = c.execute(
            "SELECT operacao, sistema, recurso, resultado FROM acessos WHERE pedido_id = ? ORDER BY id",
            (pedido_id,),
        ).fetchall()
    saida: dict[str, list[dict[str, Any]]] = {"criados": [], "revogados": []}
    for linha in linhas:
        chave = "criados" if linha["operacao"] == "criado" else "revogados"
        saida[chave].append({"sistema": linha["sistema"], "recurso": linha["recurso"], "resultado": linha["resultado"]})
    return saida


# Trilha


def registrar_trilha(pedido_id: str, etapa: str, detalhe: Any) -> None:
    with _conexao() as c:
        c.execute(
            "INSERT INTO trilha (pedido_id, horario, etapa, detalhe) VALUES (?, ?, ?, ?)",
            (pedido_id, agora(), etapa, _json(detalhe)),
        )


def trilha_do_pedido(pedido_id: str) -> list[dict[str, Any]]:
    with _conexao() as c:
        linhas = c.execute(
            "SELECT seq, horario, etapa, detalhe FROM trilha WHERE pedido_id = ? ORDER BY seq", (pedido_id,)
        ).fetchall()
    return [
        {"seq": l["seq"], "horario": l["horario"], "etapa": l["etapa"], "detalhe": json.loads(l["detalhe"])}
        for l in linhas
    ]
