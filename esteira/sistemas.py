"""Cliente resiliente e seguro contra duplicações para os sistemas Nimbus."""

from __future__ import annotations

import asyncio
import inspect
import logging
import random
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from urllib.parse import quote

import httpx

logger = logging.getLogger("esteira.sistemas")


@dataclass
class Repeticao:
    max_tentativas: int = 8
    espera_inicial: float = 0.3
    fator: float = 2.0
    espera_maxima: float = 3.0


@dataclass
class Resultado:
    sistema: str
    recurso: str
    acao: str
    tentativas: int

    def como_dict(self) -> dict[str, Any]:
        return asdict(self)


class FalhaSistema(Exception):
    def __init__(self, sistema: str, recurso: str, ultimo_status: int | None):
        self.sistema = sistema
        self.recurso = recurso
        self.ultimo_status = ultimo_status
        super().__init__(f"{sistema}/{recurso}: tentativas esgotadas (status={ultimo_status})")


ObservadorChamada = Callable[[dict[str, Any]], Awaitable[None] | None]


class ClienteSistemas:
    def __init__(self, base_url: str, chave_pedido: str, observador: ObservadorChamada | None = None,
                 repeticao: Repeticao | None = None, timeout: float = 15.0):
        self.base_url = base_url.rstrip("/")
        self.chave_pedido = chave_pedido
        self.observador = observador
        self.repeticao = repeticao or Repeticao()
        self.timeout = timeout
        self._http: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "ClienteSistemas":
        self._http = httpx.AsyncClient(base_url=self.base_url, timeout=self.timeout)
        return self

    async def __aexit__(self, *_: Any) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    @staticmethod
    def _agora() -> str:
        return datetime.now(timezone.utc).isoformat(timespec="milliseconds")

    async def _chamada(self, sistema: str, operacao: str, metodo: str, caminho: str, alvo: str,
                       *, json: Any = None, headers: dict[str, str] | None = None,
                       retry_status: bool = True, max_tentativas: int | None = None,
                       ) -> tuple[httpx.Response | None, int, str | None]:
        if self._http is None:
            raise RuntimeError("use ClienteSistemas dentro de async with")
        ultimo_status: int | None = None
        limite = max_tentativas or self.repeticao.max_tentativas
        # "ambígua": uma tentativa anterior pode ter aplicado o efeito (504 do
        # modo grava_e_falha, timeout, conexão caída). Um 503 não aplica nada.
        ambigua = False
        for tentativa in range(1, limite + 1):
            inicio = self._agora()
            erro: str | None = None
            resposta: httpx.Response | None = None
            try:
                resposta = await self._http.request(metodo, caminho, json=json, headers=headers)
                ultimo_status = resposta.status_code
                repetivel = ultimo_status >= 500 and retry_status
                resultado = "repetir" if repetivel else "ok"
                if 400 <= ultimo_status < 500 and ultimo_status not in (404, 409):
                    resultado = "erro"
            except (httpx.TimeoutException, httpx.NetworkError, httpx.ProtocolError) as exc:
                erro = str(exc)
                repetivel = True
                resultado = "repetir"
            fim = self._agora()
            evento = {"sistema": sistema, "operacao": operacao, "metodo": metodo, "url": self.base_url + caminho,
                      "alvo": alvo, "status": ultimo_status if resposta is not None else None,
                      "resultado": resultado, "tentativa": tentativa, "inicio": inicio, "fim": fim, "erro": erro}
            logger.info("%s %s %s %s tentativa=%d status=%s resultado=%s", sistema, metodo, caminho,
                        alvo, tentativa, evento["status"], resultado)
            if self.observador is not None:
                observado = self.observador(evento)
                if inspect.isawaitable(observado):
                    await observado
            if resposta is not None and not repetivel:
                if resposta.status_code >= 400 and resposta.status_code not in (404, 409):
                    raise FalhaSistema(sistema, alvo, resposta.status_code)
                return resposta, tentativa, ambigua
            if erro is not None or (resposta is not None and resposta.status_code != 503):
                ambigua = True
            if tentativa < limite:
                base = min(self.repeticao.espera_inicial * self.repeticao.fator ** (tentativa - 1),
                           self.repeticao.espera_maxima)
                await asyncio.sleep(base * random.uniform(0.9, 1.1))
        raise FalhaSistema(sistema, alvo, ultimo_status)

    async def _ler(self, sistema: str, operacao: str, caminho: str, alvo: str) -> tuple[dict[str, Any], int]:
        resposta, n, _ = await self._chamada(sistema, operacao, "GET", caminho, alvo)
        assert resposta is not None
        if resposta.status_code != 200:
            raise FalhaSistema(sistema, alvo, resposta.status_code)
        return resposta.json(), n

    async def _escrever(self, sistema: str, operacao: str, metodo: str, caminho: str, alvo: str,
                        *, json: Any = None, headers: dict[str, str] | None = None,
                        retry_status: bool = True, max_tentativas: int | None = None) -> tuple[httpx.Response, int, bool]:
        resposta, n, ambigua = await self._chamada(sistema, operacao, metodo, caminho, alvo, json=json, headers=headers,
                                             retry_status=retry_status, max_tentativas=max_tentativas)
        assert resposta is not None
        return resposta, n, bool(ambigua)

    async def criar_email(self, email: str) -> Resultado:
        r, n, amb = await self._escrever("email", "criar_conta", "POST", "/email/contas", email, json={"email": email})
        # 409 depois de uma tentativa ambígua = foi a nossa tentativa que criou.
        return Resultado("email", "conta", "criado" if r.status_code == 201 or amb else "ja_existia", n)

    async def remover_email(self, email: str) -> Resultado:
        r, n, amb = await self._escrever("email", "remover_conta", "DELETE", f"/email/contas/{quote(email, safe='@.')}", email)
        return Resultado("email", "conta", "removido" if r.status_code == 204 or amb else "nao_encontrado", n)

    async def adicionar_github(self, time: str, email: str) -> Resultado:
        alvo = f"{time}:{email}"
        r, n, amb = await self._escrever("github", "adicionar_membro", "PUT", f"/github/times/{quote(time, safe='')}/membros/{quote(email, safe='@.')}", alvo)
        return Resultado("github", time, "ja_existia" if r.json().get("ja_era_membro") else "criado", n)

    async def remover_github(self, time: str, email: str) -> Resultado:
        alvo = f"{time}:{email}"
        # DELETE é idempotente no serviço; chamamos diretamente e usamos o GET anterior apenas para classificar.
        dados, leituras = await self._ler("github", "listar_membros", f"/github/times/{quote(time, safe='')}/membros", time)
        existia = email in dados.get("membros", [])
        await self._escrever("github", "remover_membro", "DELETE", f"/github/times/{quote(time, safe='')}/membros/{quote(email, safe='@.')}", alvo)
        return Resultado("github", time, "removido" if existia else "nao_encontrado", leituras)

    async def adicionar_canal(self, canal: str, email: str) -> Resultado:
        caminho = f"/chat/canais/{quote(canal, safe='')}/membros"
        estado, leituras = await self._ler("chat", "listar_membros", caminho, canal)
        if any(item.get("email") == email for item in estado.get("registros", [])):
            return Resultado("chat", canal, "ja_existia", leituras)
        key = f"{self.chave_pedido}:{canal}:{email}"
        r, n, amb = await self._escrever("chat", "adicionar_membro", "POST", caminho, f"{canal}:{email}",
                                    json={"email": email}, headers={"Idempotency-Key": key})
        # 200 com a mesma Idempotency-Key = registro gravado por uma tentativa nossa.
        return Resultado("chat", canal, "criado" if r.status_code == 201 or amb else "ja_existia", n + leituras)

    async def remover_canal(self, canal: str, email: str) -> Resultado:
        caminho = f"/chat/canais/{quote(canal, safe='')}/membros"
        estado, n = await self._ler("chat", "listar_membros", caminho, canal)
        existia = any(item.get("email") == email for item in estado.get("registros", []))
        await self._escrever("chat", "remover_membro", "DELETE", f"{caminho}/{quote(email, safe='@.')}", f"{canal}:{email}")
        return Resultado("chat", canal, "removido" if existia else "nao_encontrado", n)

    async def atribuir_papel(self, papel: str, email: str) -> Resultado:
        """Nuvem não tem idempotência: cada POST é tentado UMA vez e, se falhar de
        qualquer jeito (503, 504 que gravou, timeout), a próxima volta começa
        conferindo por GET. Nunca se repete um POST sem conferir antes."""
        alvo = f"{email}:{papel}"
        caminho = "/nuvem/papeis"
        ultimo_status: int | None = None
        houve_falha = False
        for volta in range(1, self.repeticao.max_tentativas + 1):
            dados, _ = await self._ler("nuvem", "listar_atribuicoes", f"{caminho}?email={quote(email, safe='@.')}", email)
            if any(a.get("papel") == papel for a in dados.get("atribuicoes", [])):
                # Após uma falha nossa, o registro encontrado é o que este pedido gravou.
                return Resultado("nuvem", papel, "criado" if houve_falha else "ja_existia", volta)
            try:
                await self._escrever("nuvem", "atribuir_papel", "POST", caminho, alvo,
                                     json={"email": email, "papel": papel}, retry_status=False, max_tentativas=1)
                return Resultado("nuvem", papel, "criado", volta)
            except FalhaSistema as exc:
                ultimo_status = exc.ultimo_status
                if ultimo_status is not None and 400 <= ultimo_status < 500:
                    raise
                houve_falha = True
            espera = min(self.repeticao.espera_inicial * self.repeticao.fator ** (volta - 1), self.repeticao.espera_maxima)
            await asyncio.sleep(espera * random.uniform(0.9, 1.1))
        raise FalhaSistema("nuvem", alvo, ultimo_status)

    async def remover_papeis(self, email: str) -> list[Resultado]:
        saida: list[Resultado] = []
        tentativas_por_id: dict[str, int] = {}
        total_tentativas = 0
        while True:
            dados, n = await self._ler("nuvem", "listar_atribuicoes", f"/nuvem/papeis?email={quote(email, safe='@.')}", email)
            total_tentativas += n
            atribuicoes = dados.get("atribuicoes", [])
            if not atribuicoes:
                return saida
            for atribuicao in atribuicoes:
                aid, papel = str(atribuicao["id"]), atribuicao["papel"]
                caminho = f"/nuvem/papeis/{quote(aid, safe='')}"
                try:
                    r, n, amb = await self._escrever("nuvem", "remover_atribuicao", "DELETE", caminho, aid)
                    total_tentativas += n
                    acao = "removido" if r.status_code == 204 or amb else "nao_encontrado"
                    saida.append(Resultado("nuvem", papel, acao, tentativas_por_id.get(aid, 0) + n))
                except FalhaSistema as exc:
                    tentativas_por_id[aid] = tentativas_por_id.get(aid, 0) + self.repeticao.max_tentativas
                    if exc.ultimo_status != 504:
                        raise

    async def remover_tudo_nuvem(self, email: str) -> list[Resultado]:
        return await self.remover_papeis(email)
