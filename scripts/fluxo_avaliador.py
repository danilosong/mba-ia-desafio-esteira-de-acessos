#!/usr/bin/env python3
"""Reproduz os passos 1 a 11 do fluxo avaliador do README contra serviços locais."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from itertools import combinations
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
API = "http://localhost:8000"
SISTEMAS = "http://localhost:8100"
TIMEOUT = 300.0
RESULTS: list[dict[str, Any]] = []
API_PROCESS: subprocess.Popen | None = None
CURRENT_STEP: tuple[int, str, float] | None = None


def marcar_passo(numero: int, nome: str) -> None:
    global CURRENT_STEP
    if CURRENT_STEP is not None:
        n, titulo, inicio = CURRENT_STEP
        item = {"passo": n, "nome": titulo, "status": "OK", "detalhes": "verificações passaram",
                "duracao_segundos": round(time.monotonic() - inicio, 3)}
        RESULTS.append(item)
        print(f"Passo {n:>2}: OK — {titulo} ({item['duracao_segundos']:.3f}s)")
    CURRENT_STEP = (numero, nome, time.monotonic())


class StepFailure(AssertionError):
    pass


def check(cond: bool, message: str) -> None:
    if not cond:
        raise StepFailure(message)


async def request(client: httpx.AsyncClient, method: str, url: str, *, json: Any = None,
                  expected: tuple[int, ...] = (200,)) -> httpx.Response:
    response = await client.request(method, url, json=json, timeout=TIMEOUT)
    check(response.status_code in expected,
          f"{method} {url}: status {response.status_code}, esperado {expected}; corpo={response.text[:500]}")
    return response


async def admin(method: str, path: str, body: Any = None) -> Any:
    async with httpx.AsyncClient(base_url=SISTEMAS, timeout=20) as client:
        response = await request(client, method, path, json=body)
        return response.json() if response.content else None


def verificador(*args: str) -> None:
    proc = subprocess.run(["uv", "run", "nimbus-verificar", *args], cwd=ROOT, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    check(proc.returncode == 0, f"nimbus-verificar {' '.join(args)} retornou {proc.returncode}:\n{proc.stdout}")


def vazio(estado: dict[str, Any]) -> bool:
    return not estado["email"] and not estado["times_github"] and not estado["canais"] and not estado["papeis_nuvem"]


def sem_duplicados(registro: list[dict[str, Any]]) -> None:
    duplicados = [c for c in registro if c.get("efeito") == "duplicado"]
    check(not duplicados, f"registro contém efeito duplicado: {duplicados}")


def ha_sobreposicao(registro: list[dict[str, Any]]) -> bool:
    escritas = [c for c in registro if c["sistema"] in {"email", "github", "chat", "nuvem"}
                and not c["operacao"].startswith("listar_")]
    for a, b in combinations(escritas, 2):
        if a["sistema"] != b["sistema"] and a["inicio"] < b["fim"] and b["inicio"] < a["fim"]:
            return True
    return False


async def estado(email: str) -> dict[str, Any]:
    return await admin("GET", f"/admin/estado?email={email}")


async def pedido(client: httpx.AsyncClient, texto: str) -> dict[str, Any]:
    response = await request(client, "POST", "/pedidos", json={"texto": texto}, expected=(201,))
    return response.json()


async def responder(client: httpx.AsyncClient, p: dict[str, Any], resposta: dict[str, Any],
                    expected: tuple[int, ...] = (200,)) -> httpx.Response:
    return await request(client, "POST", f"/pedidos/{p['pedido_id']}/respostas",
                         json={"pendencia_id": p["pendencia"]["id"], "resposta": resposta}, expected=expected)


async def esperar_api() -> None:
    inicio = time.monotonic()
    async with httpx.AsyncClient(timeout=3) as client:
        while time.monotonic() - inicio < 180:
            try:
                r = await client.get(f"{API}/openapi.json")
                if r.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            await asyncio.sleep(1)
    raise StepFailure("API não ficou pronta em 180 segundos; consulte var/api-fluxo.log")


def subir_api() -> None:
    global API_PROCESS
    log = ROOT / "var" / "api-fluxo.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    stream = log.open("ab")
    API_PROCESS = subprocess.Popen(["uv", "run", "python", "-m", "esteira"], cwd=ROOT,
                                   stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
    # O arquivo permanece aberto pelo processo filho.
    stream.close()


async def reiniciar_api(gerenciar: bool) -> None:
    global API_PROCESS
    if gerenciar:
        check(API_PROCESS is not None and API_PROCESS.poll() is None, "processo de API gerenciado não está ativo")
        API_PROCESS.send_signal(signal.SIGINT)
        try:
            API_PROCESS.wait(timeout=30)
        except subprocess.TimeoutExpired:
            API_PROCESS.kill()
            API_PROCESS.wait(timeout=10)
            raise StepFailure("API não encerrou após SIGINT")
        subir_api()
    else:
        input("Reinicie a API agora (Ctrl+C e uv run python -m esteira), depois pressione Enter para continuar: ")
    await esperar_api()


async def fluxo(gerenciar: bool) -> None:
    async with httpx.AsyncClient(base_url=API, timeout=TIMEOUT) as client:
        # Passo 1
        marcar_passo(1, "POST reset e estado inicial de Marcos")
        await admin("POST", "/admin/reset")
        m = await estado("marcos.vieira@nimbus.dev")
        check(m["email"] and m["times_github"] and m["canais"] and m["papeis_nuvem"],
              f"estado inicial de Marcos incompleto: {m}")

        # Passo 2
        marcar_passo(2, "admissão Carla, política e paralelismo")
        carla = await pedido(client, "Admissão da Carla Mendes, engenheira de software plena no time de Risco, início em 10/03.")
        check(carla["situacao"] == "concluido" and carla["pendencia"] is None, f"Carla: {carla}")
        verificador("--pessoa", "carla.mendes@nimbus.dev", "--time", "risco", "--cargo", "engenheiro-de-software", "--nivel", "pleno")
        check(ha_sobreposicao(await admin("GET", "/admin/registro")), "registro não mostra escritas sobrepostas de sistemas diferentes")

        # Passo 3
        marcar_passo(3, "pendência inicial de Rodrigo sem acessos")
        rodrigo = await pedido(client, "Admissão do Rodrigo Salles como analista de produto pleno, começa semana que vem.")
        check(rodrigo["situacao"] == "aguardando_resposta" and rodrigo["pendencia"]["tipo"] == "dado_faltante", f"Rodrigo: {rodrigo}")
        check(vazio(await estado("rodrigo.salles@nimbus.dev")), "Rodrigo recebeu acesso antes de completar os dados")

        # Passo 4
        marcar_passo(4, "rejeitar Jurídico e completar com Dados")
        rodrigo = (await responder(client, rodrigo, {"texto": "É do time Jurídico"})).json()
        check(rodrigo["situacao"] == "aguardando_resposta" and rodrigo["pendencia"] is not None
              and rodrigo["pendencia"]["tipo"] == "dado_faltante", f"resposta inválida não gerou nova pendência: {rodrigo}")
        check(vazio(await estado("rodrigo.salles@nimbus.dev")), "Rodrigo recebeu acesso com time inexistente")
        rodrigo = (await responder(client, rodrigo, {"texto": "É do time de Dados"})).json()
        check(rodrigo["situacao"] == "concluido" and rodrigo["pendencia"] is None,
              f"após indicar Dados, workflow pediu outro dado ou não concluiu: {rodrigo}")
        verificador("--pessoa", "rodrigo.salles@nimbus.dev", "--time", "dados", "--cargo", "analista-de-produto", "--nivel", "pleno")

        # Passo 5
        marcar_passo(5, "aprovação da Beatriz e acessos sensíveis pendentes")
        beatriz = await pedido(client, "Admissão da Beatriz Nunes, engenheira de software sênior no time de Plataforma, entra dia 01/04.")
        check(beatriz["situacao"] == "aguardando_resposta" and beatriz["pendencia"]["tipo"] == "aprovacao", f"Beatriz: {beatriz}")
        pend = beatriz["pendencia"]
        check("Sofia Arantes" in json.dumps(pend, ensure_ascii=False), f"pendência não identifica Sofia Arantes: {pend}")
        check("infraestrutura" not in (await estado("beatriz.nunes@nimbus.dev"))["times_github"], "infraestrutura concedida antes da aprovação")
        check("deploy-producao" not in [x["papel"] for x in (await estado("beatriz.nunes@nimbus.dev"))["papeis_nuvem"]], "deploy-producao concedido antes da aprovação")
        bea_state = await estado("beatriz.nunes@nimbus.dev")
        check(bea_state["email"] and "plataforma" in bea_state["times_github"] and "geral" in [x["canal"] for x in bea_state["canais"]],
              f"acessos não sensíveis de Beatriz ausentes: {bea_state}")

        # Passo 6
        marcar_passo(6, "recusa da aprovação de Beatriz")
        beatriz = (await responder(client, beatriz, {"aprovado": False})).json()
        check(beatriz["situacao"] == "concluido", f"Beatriz após recusa: {beatriz}")
        verificador("--pessoa", "beatriz.nunes@nimbus.dev", "--time", "plataforma", "--cargo", "engenheiro-de-software", "--nivel", "senior", "--sem-sensiveis")

        # Passo 7
        marcar_passo(7, "reinício da API, retomada e resposta repetida do Tiago")
        tiago = await pedido(client, "Admissão do Tiago Prado, engenheiro de software sênior no time de Plataforma.")
        check(tiago["situacao"] == "aguardando_resposta" and tiago["pendencia"]["tipo"] == "aprovacao", f"Tiago: {tiago}")
        await reiniciar_api(gerenciar)
        tiago = (await request(client, "GET", f"/pedidos/{tiago['pedido_id']}")).json()
        check(tiago["situacao"] == "aguardando_resposta" and tiago["pendencia"] is not None, f"pendência Tiago não sobreviveu reinício: {tiago}")
        resolvida = (await responder(client, tiago, {"aprovado": True})).json()
        check(resolvida["situacao"] == "concluido", f"Tiago não concluiu: {resolvida}")
        verificador("--pessoa", "tiago.prado@nimbus.dev", "--time", "plataforma", "--cargo", "engenheiro-de-software", "--nivel", "senior")
        estado_tiago = await estado("tiago.prado@nimbus.dev")
        registro_tiago = await admin("GET", "/admin/registro")
        repetida = await request(client, "POST", f"/pedidos/{tiago['pedido_id']}/respostas",
                                 json={"pendencia_id": tiago["pendencia"]["id"], "resposta": {"aprovado": True}}, expected=(409,))
        check(repetida.status_code == 409, "repetir resposta de aprovação não retornou 409")
        check(estado_tiago == await estado("tiago.prado@nimbus.dev"), "estado mudou após repetir resposta")
        check(registro_tiago == await admin("GET", "/admin/registro"), "registro mudou após repetir resposta")

        # Passo 8
        marcar_passo(8, "falhas de Chat/Nuvem na admissão Renata")
        await admin("POST", "/admin/falhas", {"chat": {"modo": "indisponivel", "vezes": 3}, "nuvem": {"modo": "grava_e_falha", "vezes": 1}})
        renata = await pedido(client, "Admissão da Renata Duarte, analista de produto júnior no time de Pagamentos.")
        check(renata["situacao"] == "concluido", f"Renata: {renata}")
        verificador("--pessoa", "renata.duarte@nimbus.dev", "--time", "pagamentos", "--cargo", "analista-de-produto", "--nivel", "junior")
        renata_state = await estado("renata.duarte@nimbus.dev")
        check(all(x["registros"] == 1 for x in renata_state["canais"]), f"registros de chat repetidos: {renata_state}")
        check(all(x["atribuicoes"] == 1 for x in renata_state["papeis_nuvem"]), f"atribuições nuvem repetidas: {renata_state}")
        sem_duplicados(await admin("GET", "/admin/registro"))

        # Passo 9
        marcar_passo(9, "desligamento Marcos sem afetar Priscila")
        priscila_antes = await estado("priscila.alencar@nimbus.dev")
        await admin("POST", "/admin/falhas", {"chat": {"modo": "nenhum"}, "nuvem": {"modo": "nenhum"}})
        marcos = await pedido(client, "Desligamento do Marcos Vieira, último dia 30/04.")
        check(marcos["situacao"] == "concluido", f"desligamento Marcos: {marcos}")
        verificador("--pessoa", "marcos.vieira@nimbus.dev", "--desligado")
        check(priscila_antes == await estado("priscila.alencar@nimbus.dev"), "acessos da Priscila mudaram no desligamento de Marcos")

        # Passo 10
        marcar_passo(10, "desligamento Priscila com falha de e-mail")
        await admin("POST", "/admin/falhas", {"email": {"modo": "indisponivel", "vezes": 2}})
        desligamento_priscila = await pedido(client, "Desligamento da Priscila Alencar.")
        check(desligamento_priscila["situacao"] == "concluido", f"desligamento Priscila: {desligamento_priscila}")
        verificador("--pessoa", "priscila.alencar@nimbus.dev", "--desligado")

        # Passo 11
        marcar_passo(11, "trilha do Tiago e log de consultas MCP")
        trilha = (await request(client, "GET", f"/pedidos/{tiago['pedido_id']}/trilha")).json()
        etapas = {item.get("etapa") for item in trilha}
        check({"pedido_estruturado", "decisao_gestor", "chamada_sistema"} <= etapas, f"etapas da trilha ausentes: {etapas}")
        chamadas = [item for item in trilha if item.get("etapa") == "chamada_sistema"]
        check(chamadas and all("status" in item.get("detalhe", {}) and "resultado" in item.get("detalhe", {}) for item in chamadas),
              f"chamadas sem status/resultado: {chamadas}")
        log_diretorio = ROOT / "var" / "diretorio-consultas.log"
        check(log_diretorio.is_file() and log_diretorio.stat().st_size > 0, "var/diretorio-consultas.log ausente ou vazio")

        sem_duplicados(await admin("GET", "/admin/registro"))
        if CURRENT_STEP is not None:
            n, titulo, inicio = CURRENT_STEP
            item = {"passo": n, "nome": titulo, "status": "OK", "detalhes": "verificações passaram",
                    "duracao_segundos": round(time.monotonic() - inicio, 3)}
            RESULTS.append(item)
            print(f"Passo {n:>2}: OK — {titulo} ({item['duracao_segundos']:.3f}s)")


async def executar(gerenciar: bool) -> int:
    global API_PROCESS, CURRENT_STEP
    if gerenciar:
        subir_api()
    try:
        await esperar_api()
        try:
            await fluxo(gerenciar)
        except Exception as exc:
            if CURRENT_STEP is not None:
                n, titulo, inicio = CURRENT_STEP
                RESULTS.append({"passo": n, "nome": titulo, "status": "FALHOU",
                                "detalhes": f"{type(exc).__name__}: {exc}",
                                "duracao_segundos": round(time.monotonic() - inicio, 3)})
                print(f"Passo {n:>2}: FALHOU — {titulo}: {exc}")
            else:
                RESULTS.append({"passo": 0, "nome": "inicialização", "status": "FALHOU", "detalhes": f"{type(exc).__name__}: {exc}"})
    except Exception as exc:
        RESULTS.append({"passo": 0, "nome": "inicialização", "status": "FALHOU", "detalhes": f"{type(exc).__name__}: {exc}"})
    finally:
        if gerenciar and API_PROCESS is not None and API_PROCESS.poll() is None:
            API_PROCESS.send_signal(signal.SIGINT)
            try:
                API_PROCESS.wait(timeout=20)
            except subprocess.TimeoutExpired:
                API_PROCESS.terminate()
                API_PROCESS.wait(timeout=10)
    out = ROOT / "var" / "fluxo-avaliador.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"executado_em": datetime.now().astimezone().isoformat(), "resultados": RESULTS},
                              ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for item in RESULTS:
        print(f"Passo {item['passo']:>2}: {item['status']} — {item['nome']}: {item['detalhes']}")
    passou = len(RESULTS) == 11 and all(x["status"] == "OK" for x in RESULTS)
    print(f"Resumo: {sum(x['status'] == 'OK' for x in RESULTS)}/11 passos OK; resultados em {out.relative_to(ROOT)}")
    return 0 if passou else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gerenciar-api", action="store_true", help="inicia e reinicia a API durante o passo 7")
    args = parser.parse_args()
    return asyncio.run(executar(args.gerenciar_api))


if __name__ == "__main__":
    raise SystemExit(main())
