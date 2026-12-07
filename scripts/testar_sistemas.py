#!/usr/bin/env python3
"""Teste de integração do cliente contra o simulador Nimbus em localhost:8100."""

from __future__ import annotations

import asyncio
import sys
from itertools import combinations
from urllib.parse import quote

import httpx

from esteira.sistemas import ClienteSistemas

BASE = "http://localhost:8100"


async def admin(client: httpx.AsyncClient, method: str, path: str, body=None):
    r = await client.request(method, path, json=body)
    r.raise_for_status()
    return r.json() if r.content else None


async def admissao(email: str, chave: str) -> None:
    async with ClienteSistemas(BASE, chave) as c:
        async def emails():
            return [await c.criar_email(email)]

        async def github():
            return [await c.adicionar_github("risco", email)]

        async def chat():
            return [await c.adicionar_canal(canal, email) for canal in ("geral", "avisos", "risco")]

        async def nuvem():
            return [await c.atribuir_papel(papel, email) for papel in
                    ("leitura-basica", "risco-leitura", "deploy-homolog")]

        await asyncio.gather(emails(), github(), chat(), nuvem())


async def desligamento(email: str, chave: str) -> None:
    async with ClienteSistemas(BASE, chave) as c:
        async def emails():
            return await c.remover_email(email)

        async def github():
            return [await c.remover_github(time, email) for time in ("pagamentos",)]

        async def chat():
            return [await c.remover_canal(canal, email) for canal in ("geral", "avisos", "pagamentos")]

        async def nuvem():
            return await c.remover_papeis(email)

        await asyncio.gather(emails(), github(), chat(), nuvem())


def assert_unico(registro):
    duplicados = [ch for ch in registro if ch.get("efeito") == "duplicado"]
    assert not duplicados, f"efeitos duplicados encontrados: {duplicados}"


def comparar(a, b):
    return a["inicio"] < b["fim"] and b["inicio"] < a["fim"]


def assert_sobreposicao(registro):
    escritos = [r for r in registro if r["sistema"] in {"email", "github", "chat", "nuvem"}
                and not r["operacao"].startswith("listar_")]
    assert any(x["sistema"] != y["sistema"] and comparar(x, y) for x, y in combinations(escritos, 2)), \
        "nenhuma sobreposição de chamadas entre sistemas"


def assert_admitido(estado, email):
    assert estado["email"] is True, estado
    assert estado["times_github"] == ["risco"], estado
    assert {x["canal"]: x["registros"] for x in estado["canais"]} == {"avisos": 1, "geral": 1, "risco": 1}, estado
    assert {x["papel"]: x["atribuicoes"] for x in estado["papeis_nuvem"]} == {
        "deploy-homolog": 1, "leitura-basica": 1, "risco-leitura": 1}, estado


async def main():
    async with httpx.AsyncClient(base_url=BASE, timeout=20) as http:
        await admin(http, "POST", "/admin/reset")
        await admissao("teste.um@nimbus.dev", "pedido-um")
        registro = await admin(http, "GET", "/admin/registro")
        assert_sobreposicao(registro)
        assert_admitido(await admin(http, "GET", "/admin/estado?email=teste.um@nimbus.dev"), "teste.um@nimbus.dev")
        assert_unico(registro)

        await admin(http, "POST", "/admin/falhas", {
            "chat": {"modo": "indisponivel", "vezes": 3},
            "nuvem": {"modo": "grava_e_falha", "vezes": 1}})
        await admissao("teste.dois@nimbus.dev", "pedido-dois")
        estado_dois = await admin(http, "GET", "/admin/estado?email=teste.dois@nimbus.dev")
        assert_admitido(estado_dois, "teste.dois@nimbus.dev")
        registro = await admin(http, "GET", "/admin/registro")
        assert_unico(registro)

        await admin(http, "POST", "/admin/falhas", {
            "email": {"modo": "grava_e_falha", "vezes": 1},
            "chat": {"modo": "grava_e_falha", "vezes": 1},
            "github": {"modo": "indisponivel", "vezes": 2}})
        await admissao("teste.tres@nimbus.dev", "pedido-tres")
        estado_tres = await admin(http, "GET", "/admin/estado?email=teste.tres@nimbus.dev")
        assert_admitido(estado_tres, "teste.tres@nimbus.dev")
        assert_unico(await admin(http, "GET", "/admin/registro"))

        antes = await admin(http, "GET", "/admin/estado?email=teste.dois@nimbus.dev")
        await admissao("teste.dois@nimbus.dev", "pedido-dois")
        depois = await admin(http, "GET", "/admin/estado?email=teste.dois@nimbus.dev")
        assert antes == depois, (antes, depois)
        assert_unico(await admin(http, "GET", "/admin/registro"))

        priscila_antes = await admin(http, "GET", "/admin/estado?email=priscila.alencar@nimbus.dev")
        await admin(http, "POST", "/admin/falhas", {
            "email": {"modo": "indisponivel", "vezes": 2},
            "nuvem": {"modo": "grava_e_falha", "vezes": 1}})
        await desligamento("marcos.vieira@nimbus.dev", "desligamento-marcos")
        marcos = await admin(http, "GET", "/admin/estado?email=marcos.vieira@nimbus.dev")
        assert marcos == {"email": False, "times_github": [], "canais": [], "papeis_nuvem": []}, marcos
        priscila_depois = await admin(http, "GET", "/admin/estado?email=priscila.alencar@nimbus.dev")
        assert priscila_antes == priscila_depois, (priscila_antes, priscila_depois)
        assert_unico(await admin(http, "GET", "/admin/registro"))

    print("PASS: admissão paralela, retries sem duplicação, reexecução idempotente e desligamento íntegro")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(f"FAIL: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
